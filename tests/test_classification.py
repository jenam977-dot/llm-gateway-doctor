"""Error-classification edge cases: 429 quota vs rate-limit, 404
model-not-found vs generic not-found, and timeout vs network vs server.

These pin the distinctions a gateway operator acts on differently:
quota means check billing, rate-limit means slow down; a model-specific
404 means fix the model name, a bare 404 means fix the base URL; a 408
means the gateway/provider was too slow, a network error (status None)
means the gateway could not be reached at all. Space-phrase variants
("model not found", "quota exceeded") wrapped in other statuses classify
the same as their underscore codes, and a quota-classified 429 is never
retried (only rate-limit 429s are).
"""

from llm_gateway_doctor import core
from llm_gateway_doctor.core import classify_error


def test_classify_429_quota_vs_rate_limit():
    # Bare / rate-limit-worded 429s are rate limits, not quota.
    assert classify_error(429).startswith("rate limited")
    assert classify_error(429, "Too Many Requests").startswith("rate limited")
    body = '{"error":{"code":"rate_limit_exceeded","message":"Rate limit reached"}}'
    assert classify_error(429, body).startswith("rate limited")
    # Quota-worded 429s are quota, even without the insufficient_quota code.
    body = "You exceeded your current quota, please check your plan and billing details"
    assert classify_error(429, body).startswith("quota exhausted")
    # The explicit code wins over rate-limit wording in the same body.
    body = '{"error":{"type":"insufficient_quota","message":"quota exceeded; rate limit"}}'
    assert classify_error(429, body).startswith("quota exhausted")


def test_classify_quota_wrapped_and_auth_guard():
    # Gateways wrap provider quota errors in other statuses; the explicit
    # insufficient_quota signal is honoured regardless of the wrapper.
    assert classify_error(400, '{"error":{"code":"insufficient_quota"}}').startswith("quota")
    assert classify_error(502, '{"error":"insufficient_quota"}').startswith("quota")
    # A bare "quota" mention outside a 429 does not override auth: the
    # generic word is only trusted on a 429 (see test above).
    assert classify_error(401, "quota").startswith("auth error")
    assert classify_error(403).startswith("auth error")
    # Precedence: no-provider is checked before quota, so a body carrying
    # both signals reports the routing problem first.
    assert classify_error(429, "no_providers_configured insufficient_quota").startswith(
        "no provider")


def test_classify_404_model_not_found_vs_generic():
    # Model-specific signals name the model as the problem...
    assert classify_error(404, "model_not_found").startswith("model not found")
    assert classify_error(404, "The model `nope` does not exist").startswith(
        "model not found")
    # ...case-insensitively, and when wrapped in a non-404 status.
    assert classify_error(404, "MODEL_NOT_FOUND").startswith("model not found")
    assert classify_error(400, '{"error":{"code":"model_not_found"}}').startswith(
        "model not found")
    assert classify_error(502, "model_not_found").startswith("model not found")
    # A bare/generic 404 points at the base URL instead: same status,
    # different next step, so it must not claim the model is missing.
    assert classify_error(404) == "not found: check base URL/model"
    assert classify_error(404, "<html>404 Not Found</html>") == (
        "not found: check base URL/model")


def test_classify_timeout_vs_network_vs_server():
    # 408 is a request timeout: gateway/provider too slow.
    assert classify_error(408).startswith("request timeout")
    assert classify_error(408, "Request Timeout").startswith("request timeout")
    # An upstream 504 is a server error, not a client-side timeout.
    assert classify_error(504, "Gateway Timeout").startswith(
        "provider/gateway server error")
    # Status None means no HTTP response at all: DNS, TLS, refused, or a
    # socket timeout all classify as network, whatever the OS message.
    for body in ("", "timed out", "[Errno 111] Connection refused",
                 "<urlopen error [Errno -2] Name or service not known>",
                 "SSL: CERTIFICATE_VERIFY_FAILED"):
        assert classify_error(None, body).startswith("network error"), body


def test_classification_surfaces_in_check_results(monkeypatch):
    # A quota 429 on chat reaches the result detail, not just the unit.
    def fake(url, api_key=None, payload=None, timeout=30):
        if url.endswith("/models"):
            return 200, '{"data":[{"id":"auto"}]}', 5.0
        return 429, '{"error":{"type":"insufficient_quota"}}', 5.0

    monkeypatch.setattr(core, "_request", fake)
    chat = core.check_gateway("https://gw.example/v1", model="auto")[-1]
    assert not chat.ok and chat.status == 429
    assert chat.detail.startswith("quota exhausted")

    # An unreachable gateway reports status None + network detail.
    monkeypatch.setattr(core, "_request",
                        lambda *a, **k: (None, "[Errno 111] Connection refused", 5.0))
    models = core.check_gateway("https://gw.example/v1")[0]
    assert not models.ok and models.status is None
    assert models.detail.startswith("network error")


def test_retries_timeout_network_rate_limit_not_404(monkeypatch):
    # Transient classes (408 timeout, network, 429 rate-limit) are retried
    # and can recover; a 404 model-not-found is final on the first attempt.
    ok_models = (200, '{"data":[{"id":"auto"}]}', 1.0)
    for transient in ((408, "Request Timeout", 1.0),
                      (None, "timed out", 1.0),
                      (429, "rate_limit_exceeded", 1.0)):
        seq = [transient, ok_models]
        monkeypatch.setattr(core, "_request", lambda *a, **k: seq.pop(0))
        results = core.check_gateway("https://gw.example/v1", retries=2, retry_delay=0)
        assert results[0].ok and results[0].attempts == 2, transient

    calls = {"n": 0}

    def not_found(*a, **k):
        calls["n"] += 1
        return 404, "model_not_found", 1.0

    monkeypatch.setattr(core, "_request", not_found)
    results = core.check_gateway("https://gw.example/v1", retries=3, retry_delay=0)
    assert calls["n"] == 1 and results[0].attempts == 1
    assert results[0].detail.startswith("model not found")


def test_classify_space_phrase_variants_wrapped():
    # "model not found" with spaces classifies like model_not_found,
    # wrapped in a non-404 status, on a 404, and case-insensitively.
    assert classify_error(400, '{"error":"model not found"}').startswith(
        "model not found")
    assert classify_error(502, "Model Not Found: nope").startswith(
        "model not found")
    assert classify_error(404, "model not found").startswith("model not found")
    # "quota exceeded" / "insufficient quota" with spaces classify like
    # insufficient_quota, wrapped in a non-429 status too.
    assert classify_error(400, '{"error":"quota exceeded"}').startswith(
        "quota exhausted")
    assert classify_error(502, "Quota Exceeded").startswith("quota exhausted")
    assert classify_error(400, "insufficient quota").startswith(
        "quota exhausted")
    # The exact phrases are required: a bare "not found" or bare "quota"
    # outside their home statuses does not trigger either class.
    assert classify_error(400, "not found") == "HTTP 400"
    assert classify_error(400, "quota") == "HTTP 400"
    assert classify_error(401, "quota").startswith("auth error")


def test_quota_429_not_retried_rate_limit_is(monkeypatch):
    # Quota-classified 429s are final on the first attempt, however the
    # quota signal is worded; retrying cannot restore credits.
    for body in ('{"error":{"type":"insufficient_quota"}}',
                 "quota exceeded",
                 "You exceeded your current quota, please check billing"):
        calls = {"n": 0}

        def quota(*a, **k):
            calls["n"] += 1
            return 429, body, 1.0

        monkeypatch.setattr(core, "_request", quota)
        results = core.check_gateway("https://gw.example/v1", retries=3,
                                     retry_delay=0)
        assert calls["n"] == 1 and results[0].attempts == 1, body
        assert results[0].detail.startswith("quota exhausted"), body

    # A rate-limit 429 is still retried and can recover.
    seq = [(429, "rate_limit_exceeded", 1.0),
           (200, '{"data":[{"id":"auto"}]}', 1.0)]
    monkeypatch.setattr(core, "_request", lambda *a, **k: seq.pop(0))
    results = core.check_gateway("https://gw.example/v1", retries=2,
                                 retry_delay=0)
    assert results[0].ok and results[0].attempts == 2

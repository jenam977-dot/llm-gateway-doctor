import json

from llm_gateway_doctor import core
from llm_gateway_doctor.core import CheckResult, classify_error, parse_model_ids, render, summarise


def test_classify():
    assert "auth" in classify_error(401)
    assert "rate" in classify_error(429)
    assert "server" in classify_error(503)
    assert "network" in classify_error(None)
    assert "no provider" in classify_error(400, '{"error":"no_providers_configured"}')
    assert "model not found" in classify_error(404, "model_not_found")
    assert "quota" in classify_error(429, "insufficient_quota")


def test_render_and_summary():
    out = render([CheckResult("models", True, 200, 12.3, "5 models")])
    assert out.startswith("PASS models")
    assert "OK 1/1" in out
    payload = json.loads(render([CheckResult("models", False, 401, 1.0, "auth")], as_json=True))
    assert payload["ok"] is False and payload["summary"]["failed"] == 1
    assert summarise([])["ok"] is False


def test_parse_model_ids():
    assert parse_model_ids('{"data":[{"id":"auto"},{"id":"gpt-x"},{}]}') == ["auto", "gpt-x"]
    assert parse_model_ids("not json") == []


def test_check_gateway_multi_model(monkeypatch):
    calls = []

    def fake(url, api_key=None, payload=None, timeout=30):
        calls.append(url)
        if url.endswith("/models"):
            return 200, '{"data":[{"id":"auto"},{"id":"fast"}]}', 10.0
        return 200, '{"choices":[{"message":{"content":"OK"}}]}', 20.0

    monkeypatch.setattr(core, "_request", fake)
    results = core.check_gateway("https://gw.example/v1/", models=["auto,fast", "auto"])
    names = [r.name for r in results]
    assert names == ["models", "catalog:auto", "catalog:fast", "chat:auto", "chat:fast"]
    assert all(r.ok for r in results)


def test_catalog_missing_model_fails(monkeypatch):
    def fake(url, api_key=None, payload=None, timeout=30):
        if url.endswith("/models"):
            return 200, '{"data":[{"id":"auto"}]}', 5.0
        return 404, "model_not_found", 5.0

    monkeypatch.setattr(core, "_request", fake)
    results = core.check_gateway("https://gw.example/v1", model="nope")
    assert [r.ok for r in results] == [True, False, False]


def test_retries_transient_only(monkeypatch):
    seq = [(503, "err", 1.0), (200, '{"data":[{"id":"auto"}]}', 1.0)]
    monkeypatch.setattr(core, "_request", lambda *a, **k: seq.pop(0))
    results = core.check_gateway("https://gw.example/v1", retries=2, retry_delay=0)
    assert results[0].ok and results[0].attempts == 2
    # auth errors are not retried
    calls = {"n": 0}

    def auth(*a, **k):
        calls["n"] += 1
        return 401, "bad key", 1.0

    monkeypatch.setattr(core, "_request", auth)
    results = core.check_gateway("https://gw.example/v1", retries=3, retry_delay=0)
    assert calls["n"] == 1 and not results[0].ok


def test_parse_sse_stream():
    lines = ['data: {"choices":[{"delta":{"content":"O"}}]}',
             'data: {"choices":[{"delta":{"content":"K"}}]}', 'data: [DONE]', '']
    assert core.parse_sse_stream(lines) == (2, "OK", True)
    assert core.parse_sse_stream(["data: not-json"]) == (0, "", False)


def test_streaming_and_embeddings(monkeypatch):
    monkeypatch.setattr(core, "_stream_request", lambda *a, **k: (
        200, ['data: {"choices":[{"delta":{"content":"OK"}}]}', 'data: [DONE]'], 120.0, 300.0))
    r = core.check_streaming("https://gw.example/v1", model="auto")
    assert r.ok and "ttft=120ms" in r.detail
    monkeypatch.setattr(core, "_request", lambda *a, **k: (
        200, '{"data":[{"embedding":[0.1,0.2,0.3]}]}', 9.0))
    r = core.check_embeddings("https://gw.example/v1", model="emb")
    assert r.ok and r.detail == "dim=3"
    monkeypatch.setattr(core, "_request", lambda *a, **k: (404, "model_not_found", 1.0))
    assert not core.check_embeddings("https://gw.example/v1", model="nope").ok


def test_markdown_report():
    md = core.render_markdown([CheckResult("models", True, 200, 1.0, "5 models")])
    assert "| models | PASS | 200 |" in md and "1/1" in md

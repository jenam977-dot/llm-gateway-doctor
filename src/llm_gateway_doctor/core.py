from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass


@dataclass
class CheckResult:
    name: str
    ok: bool
    status: int | None
    latency_ms: float
    detail: str
    attempts: int = 1
    endpoint: str = ""  # config endpoint name; "" for single-gateway runs


def _is_quota_error(status: int | None, body: str = "") -> bool:
    """True when the body classifies as quota (not a plain rate limit).

    The explicit code and the exact space phrases are honoured whatever
    status wraps them; the bare word "quota" is only trusted on a 429,
    so e.g. a 401 mentioning quota still classifies as an auth error.
    """
    text = (body or "").lower()
    return ("insufficient_quota" in text or "insufficient quota" in text
            or "quota exceeded" in text
            or ("quota" in text and status == 429))


def classify_error(status: int | None, body: str = "") -> str:
    """Turn an HTTP status/body into a plain-English next step."""
    text = (body or "").lower()
    # Body signals first: gateways often wrap provider errors in 400/502.
    if "no_providers" in text or "no eligible" in text or "no provider" in text:
        return "no provider configured for model: check provider keys/routing for this model"
    if _is_quota_error(status, body):
        return "quota exhausted: check billing/credits for the provider key"
    if "model_not_found" in text or "model not found" in text or "does not exist" in text:
        return "model not found: check the model name against /models"
    if status is None:
        return "network error: check DNS, TLS, firewall and that the gateway is running"
    if status in (401, 403):
        return "auth error: check API key"
    if status == 404:
        return "not found: check base URL/model"
    if status == 408:
        return "request timeout: gateway or provider too slow, raise --timeout or check provider"
    if status == 429:
        return "rate limited: slow down, add keys, or check provider limits"
    if status >= 500:
        return "provider/gateway server error: check gateway logs and provider status"
    return f"HTTP {status}"


def _request(url, api_key=None, payload=None, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "llm-gateway-doctor/0.4.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=data, headers=headers)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            return r.status, body, (time.perf_counter() - start) * 1000
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), (time.perf_counter() - start) * 1000
    except Exception as e:  # DNS, TLS, timeout, connection refused...
        return None, str(e), (time.perf_counter() - start) * 1000


def _request_with_retries(url, api_key=None, payload=None, timeout=30, retries=0, retry_delay=1.0, _sleep=time.sleep):
    """Retry only transient failures (network, 408, 5xx, rate-limit 429).

    A quota-classified 429 is final: retrying cannot restore credits.
    Returns attempts used.
    """
    attempts = 0
    while True:
        attempts += 1
        status, body, ms = _request(url, api_key, payload, timeout)
        transient = (status is None or status == 408
                     or (status is not None and status >= 500)
                     or (status == 429 and not _is_quota_error(status, body)))
        if not transient or attempts > retries:
            return status, body, ms, attempts
        _sleep(retry_delay * attempts)


def parse_model_ids(body: str) -> list[str]:
    try:
        data = json.loads(body).get("data", [])
    except Exception:
        return []
    return [str(m.get("id")) for m in data if isinstance(m, dict) and m.get("id")]


def check_gateway(base_url, api_key=None, model=None, timeout=30, models=None,
                  retries=0, retry_delay=1.0, check_catalog=True):
    """Check /models, optionally that requested models exist, then chat each model.

    `model` (single, backwards compatible) and `models` (iterable) are merged,
    de-duplicated, order preserved.
    """
    base = base_url.rstrip("/")
    wanted: list[str] = []
    for m in ([model] if model else []) + list(models or []):
        for part in str(m).split(","):
            part = part.strip()
            if part and part not in wanted:
                wanted.append(part)

    results: list[CheckResult] = []
    status, body, ms, attempts = _request_with_retries(
        f"{base}/models", api_key, timeout=timeout, retries=retries, retry_delay=retry_delay)
    ids = parse_model_ids(body) if status == 200 else []
    if status == 200:
        detail = f"{len(ids)} models" if ids else "200 but no model ids in response"
        results.append(CheckResult("models", bool(ids), status, round(ms, 1), detail, attempts))
    else:
        results.append(CheckResult("models", False, status, round(ms, 1),
                                   classify_error(status, body), attempts))

    if check_catalog and wanted and status == 200 and ids:
        for m in wanted:
            present = m in ids
            results.append(CheckResult(
                f"catalog:{m}", present, status, 0.0,
                "listed in /models" if present else "NOT listed in /models: chat may still route, check spelling"))

    for m in wanted:
        payload = {"model": m,
                   "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
                   "max_tokens": 5}
        status, body, ms, attempts = _request_with_retries(
            f"{base}/chat/completions", api_key, payload, timeout, retries, retry_delay)
        ok = status == 200
        detail = "completion ok" if ok else classify_error(status, body)
        if ok:
            try:
                content = json.loads(body)["choices"][0]["message"]["content"]
                detail = f"completion ok: {str(content).strip()[:40]!r}"
            except Exception:
                detail = "completion ok (unparsed body)"
        results.append(CheckResult(f"chat:{m}", ok, status, round(ms, 1), detail, attempts))
    return results


def summarise(results) -> dict:
    passed = sum(1 for r in results if r.ok)
    lat = [r.latency_ms for r in results if r.latency_ms]
    return {"passed": passed, "failed": len(results) - passed, "total": len(results),
            "ok": passed == len(results) and bool(results),
            "max_latency_ms": round(max(lat), 1) if lat else 0.0}


def render(results, as_json=False):
    if as_json:
        return json.dumps({"ok": summarise(results)["ok"], "summary": summarise(results),
                           "checks": [asdict(r) for r in results]}, indent=2)
    lines = [f"{'PASS' if r.ok else 'FAIL'} {f'{r.endpoint}/' if r.endpoint else ''}{r.name} status={r.status} {r.latency_ms}ms"
             f"{f' attempts={r.attempts}' if r.attempts > 1 else ''} {r.detail}" for r in results]
    s = summarise(results)
    lines.append(f"{'OK' if s['ok'] else 'FAILED'} {s['passed']}/{s['total']} checks passed"
                 f" (slowest {s['max_latency_ms']}ms)")
    return "\n".join(lines)


def parse_sse_stream(lines):
    """Parse OpenAI-style SSE lines -> (chunks, text, done). Pure, testable."""
    chunks, text, done = 0, [], False
    for line in lines:
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            done = True
            continue
        try:
            obj = json.loads(data)
            delta = obj["choices"][0].get("delta", {})
            content = delta.get("content") or ""
        except Exception:
            continue
        chunks += 1
        if content:
            text.append(content)
    return chunks, "".join(text), done


def _stream_request(url, api_key=None, payload=None, timeout=30):
    """POST with stream=true; measure time-to-first-token. Returns (status, body_or_lines, ttft_ms, total_ms)."""
    data = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream",
               "User-Agent": "llm-gateway-doctor/0.4.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=data, headers=headers)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            lines, ttft = [], None
            for raw in r:
                line = raw.decode("utf-8", "replace")
                lines.append(line)
                if ttft is None and line.strip().startswith("data:") and "[DONE]" not in line:
                    ttft = (time.perf_counter() - start) * 1000
            total = (time.perf_counter() - start) * 1000
            return r.status, lines, (ttft if ttft is not None else total), total
    except urllib.error.HTTPError as e:
        total = (time.perf_counter() - start) * 1000
        return e.code, e.read().decode("utf-8", "replace"), total, total
    except Exception as e:
        total = (time.perf_counter() - start) * 1000
        return None, str(e), total, total


def check_streaming(base_url, api_key=None, model=None, timeout=30):
    """Streaming chat check: SSE chunks, [DONE], TTFT in detail."""
    base = base_url.rstrip("/")
    payload = {"model": model, "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
               "max_tokens": 16, "stream": True}
    status, body, ttft, total = _stream_request(f"{base}/chat/completions", api_key, payload, timeout)
    if status != 200 or isinstance(body, str):
        return CheckResult(f"stream:{model}", False, status, round(total, 1),
                           classify_error(status, body if isinstance(body, str) else ""))
    chunks, text, done = parse_sse_stream(body)
    ok = chunks > 0 and done
    detail = f"{chunks} chunks, ttft={ttft:.0f}ms, text={text.strip()[:40]!r}" + ("" if done else ", missing [DONE]")
    return CheckResult(f"stream:{model}", ok, status, round(total, 1), detail)


def check_embeddings(base_url, api_key=None, model=None, timeout=30, retries=0, retry_delay=1.0):
    """Embeddings check: vector present, dimension reported, values numeric."""
    base = base_url.rstrip("/")
    payload = {"model": model, "input": "llm-gateway-doctor health check"}
    status, body, ms, attempts = _request_with_retries(
        f"{base}/embeddings", api_key, payload, timeout, retries, retry_delay)
    if status != 200:
        return CheckResult(f"embeddings:{model}", False, status, round(ms, 1),
                           classify_error(status, body), attempts)
    try:
        vec = json.loads(body)["data"][0]["embedding"]
        ok = isinstance(vec, list) and len(vec) > 0 and all(isinstance(x, (int, float)) for x in vec[:8])
        detail = f"dim={len(vec)}" if ok else "embedding missing/not numeric"
    except Exception:
        ok, detail = False, "200 but no embedding vector in response"
    return CheckResult(f"embeddings:{model}", ok, status, round(ms, 1), detail, attempts)


def render_markdown(results, title="LLM Gateway Doctor report"):
    s = summarise(results)
    multi = any(r.endpoint for r in results)
    header = "| Endpoint | Check | Result | Status | Latency | Detail |" if multi else \
        "| Check | Result | Status | Latency | Detail |"
    sep = "|---|---|---|---|---|---|" if multi else "|---|---|---|---|---|"
    lines = [f"# {title}", "",
             f"**{'OK' if s['ok'] else 'FAILED'}** — {s['passed']}/{s['total']} checks passed, "
             f"slowest {s['max_latency_ms']}ms", "", header, sep]
    for r in results:
        detail = str(r.detail).replace("|", "\\|")
        cells = ([r.endpoint] if multi else []) + \
            [r.name, "PASS" if r.ok else "FAIL", str(r.status), f"{r.latency_ms}ms", detail]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def percentile(values, pct: float) -> float:
    """Linear-interpolation percentile (numpy default method). Empty -> 0.0."""
    vals = sorted(values)
    if not vals:
        return 0.0
    if len(vals) == 1:
        return float(vals[0])
    rank = (pct / 100.0) * (len(vals) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (rank - lo)


def latency_stats(values) -> dict:
    """count/min/mean/p50/p95/p99/max for a latency sample list (ms)."""
    vals = [float(v) for v in values]
    if not vals:
        return {"count": 0, "min_ms": 0.0, "mean_ms": 0.0, "p50_ms": 0.0,
                "p95_ms": 0.0, "p99_ms": 0.0, "max_ms": 0.0}
    r = lambda x: round(x, 1)
    return {"count": len(vals), "min_ms": r(min(vals)),
            "mean_ms": r(sum(vals) / len(vals)),
            "p50_ms": r(percentile(vals, 50)), "p95_ms": r(percentile(vals, 95)),
            "p99_ms": r(percentile(vals, 99)), "max_ms": r(max(vals))}


def watch_summary(rounds_results) -> dict:
    """Aggregate watch rounds -> per-check latency percentiles + success rate.

    Keyed by ``endpoint/name`` (or just ``name``). Zero-latency checks
    (catalogue lookups) count toward success rate but not latency stats,
    since they make no request of their own.
    """
    lat: dict[str, list[float]] = {}
    ok: dict[str, list[bool]] = {}
    for results in rounds_results:
        for r in results:
            key = f"{r.endpoint}/{r.name}" if r.endpoint else r.name
            ok.setdefault(key, []).append(bool(r.ok))
            if r.latency_ms:
                lat.setdefault(key, []).append(r.latency_ms)
    out = {}
    for key in ok:
        stats = latency_stats(lat.get(key, []))
        stats["rounds"] = len(ok[key])
        stats["success_rate"] = round(sum(ok[key]) / len(ok[key]), 4)
        out[key] = stats
    return out


def render_watch_summary(summary: dict) -> str:
    lines = ["watch summary (latency across rounds):"]
    for key, s in summary.items():
        lines.append(
            f"  {key} rounds={s['rounds']} success={s['success_rate']:.0%} "
            f"p50={s['p50_ms']}ms p95={s['p95_ms']}ms p99={s['p99_ms']}ms "
            f"max={s['max_ms']}ms")
    return "\n".join(lines)

from __future__ import annotations
import json, time, urllib.request, urllib.error
from dataclasses import dataclass, asdict

@dataclass
class CheckResult:
    name: str
    ok: bool
    status: int | None
    latency_ms: float
    detail: str

def classify_error(status: int | None, body: str = "") -> str:
    text = body.lower()
    if status is None: return "network error"
    if status in (401,403): return "auth error: check API key"
    if status == 404: return "not found: check base URL/model"
    if status == 429: return "rate limited"
    if status >= 500: return "provider/gateway server error"
    if "no_providers" in text or "no eligible" in text: return "no provider configured for model"
    return f"HTTP {status}"

def _request(url, api_key=None, payload=None, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type":"application/json", **({"Authorization":f"Bearer {api_key}"} if api_key else {})})
    start=time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body=r.read().decode("utf-8","replace")
            return r.status, body, (time.perf_counter()-start)*1000
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8","replace"), (time.perf_counter()-start)*1000
    except Exception as e:
        return None, str(e), (time.perf_counter()-start)*1000

def check_gateway(base_url: str, api_key: str | None = None, model: str | None = None, timeout: float = 30) -> list[CheckResult]:
    base=base_url.rstrip("/")
    results=[]
    status, body, ms=_request(f"{base}/models", api_key, timeout=timeout)
    count=None
    if status==200:
        try: count=len(json.loads(body).get("data",[]))
        except Exception: pass
    results.append(CheckResult("models", status==200, status, round(ms,1), f"{count} models" if count is not None else classify_error(status,body)))
    if model:
        status, body, ms=_request(f"{base}/chat/completions", api_key, {"model":model,"messages":[{"role":"user","content":"Reply with exactly: OK"}],"max_tokens":5}, timeout)
        ok=status==200
        detail="completion ok" if ok else classify_error(status,body)
        results.append(CheckResult(f"chat:{model}", ok, status, round(ms,1), detail))
    return results

def render(results, as_json=False):
    if as_json: return json.dumps([asdict(r) for r in results], indent=2)
    return "\n".join(f"{'PASS' if r.ok else 'FAIL'} {r.name} status={r.status} {r.latency_ms}ms {r.detail}" for r in results)

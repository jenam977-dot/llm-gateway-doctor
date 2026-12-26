"""Append-only per-check latency history (JSON Lines) and its summary.

``--history FILE`` appends one JSON object per check, per round::

    {"timestamp": "2026-12-26T05:30:00Z", "endpoint": "prod",
     "check": "chat:auto", "model": "auto", "ok": true,
     "status": 200, "latency_ms": 4210.9, "attempts": 1}

``endpoint`` is the config endpoint name, or the base URL for a
single-gateway run. ``model`` is null for checks with no model (the
``/models`` catalogue check). API keys and check detail text are never
written. The file is only ever appended to, so cron/watch runs can share
one history across days.

``--history-summary FILE`` reads that file back and aggregates per
endpoint + model + check kind (chat/stream/embeddings latencies for the
same model are not mixed). Zero-latency checks (catalogue lookups, which
make no request of their own) count toward count/success but not toward
the latency percentiles, matching the watch summary.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .core import percentile


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def split_check(name: str):
    """'chat:llama3:8b' -> ('chat', 'llama3:8b'); 'models' -> ('models', None)."""
    kind, sep, model = str(name).partition(":")
    return kind, (model if sep else None)


def history_entry(result, endpoint: str, timestamp: str | None = None) -> dict:
    _kind, model = split_check(result.name)
    return {
        "timestamp": timestamp or _utc_now(),
        "endpoint": endpoint,
        "check": result.name,
        "model": model,
        "ok": bool(result.ok),
        "status": result.status,
        "latency_ms": result.latency_ms,
        "attempts": result.attempts,
    }


def append_history(path, results, endpoint: str, timestamp: str | None = None) -> int:
    """Append one JSON line per check to ``path``; returns lines written.

    All checks from one round share a timestamp. Raises OSError if the
    file cannot be opened (e.g. missing parent directory) — callers fail
    loudly rather than silently losing history.
    """
    ts = timestamp or _utc_now()
    lines = [json.dumps(history_entry(r, endpoint, ts)) for r in results]
    with open(path, "a", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")
    return len(lines)


def read_history(path):
    """Parse a history file -> (entries, skipped).

    Blank lines are ignored. Lines that are not JSON objects are counted
    as skipped instead of aborting the summary, so a partial last line
    from a killed cron run does not destroy the whole report.
    Raises OSError if the file cannot be read.
    """
    entries, skipped = [], 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                skipped += 1
                continue
            if not isinstance(obj, dict):
                skipped += 1
                continue
            entries.append(obj)
    return entries, skipped


def _entry_ok(entry) -> bool:
    if "ok" in entry:
        return bool(entry["ok"])
    return entry.get("status") == 200


def _entry_latency(entry):
    for key in ("latency_ms", "latency"):
        value = entry.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def history_summary(entries) -> dict:
    """Aggregate history entries per endpoint/model/check.

    Returns {key: {endpoint, model, check, count, successes,
    success_rate, p50_ms, p95_ms}} where key is ``endpoint/check`` (or
    just ``check`` when the endpoint is empty) and p50/p95 are None when
    no entry in the group carried a (non-zero) latency.
    """
    groups: dict[str, dict] = {}
    for entry in entries:
        check = str(entry.get("check") or "")
        kind, derived_model = split_check(check)
        model = entry.get("model", derived_model)
        endpoint = str(entry.get("endpoint") or "")
        key = f"{endpoint}/{check}" if endpoint else check
        group = groups.setdefault(key, {
            "endpoint": endpoint, "model": model, "check": check, "kind": kind,
            "count": 0, "successes": 0, "_latencies": [],
        })
        group["count"] += 1
        group["successes"] += 1 if _entry_ok(entry) else 0
        latency = _entry_latency(entry)
        if latency:
            group["_latencies"].append(latency)
    out = {}
    for key in sorted(groups):
        group = groups[key]
        latencies = group.pop("_latencies")
        group["success_rate"] = round(group["successes"] / group["count"], 4)
        group["p50_ms"] = round(percentile(latencies, 50), 1) if latencies else None
        group["p95_ms"] = round(percentile(latencies, 95), 1) if latencies else None
        out[key] = group
    return out


def render_history_summary(summary: dict, entries: int, skipped: int = 0) -> str:
    if not summary:
        return "history summary: no entries"
    lines = [f"history summary ({entries} entries"
             + (f", {skipped} malformed lines skipped" if skipped else "") + "):"]
    for key, s in summary.items():
        p50 = f"{s['p50_ms']}ms" if s["p50_ms"] is not None else "-"
        p95 = f"{s['p95_ms']}ms" if s["p95_ms"] is not None else "-"
        lines.append(
            f"  {key} model={s['model'] if s['model'] is not None else '-'} "
            f"count={s['count']} success={s['successes']}/{s['count']} "
            f"({s['success_rate']:.0%}) p50={p50} p95={p95}")
    return "\n".join(lines)

# JSON output schema

`--json` output is stable for CI, cron and dashboards. Fields are only ever
added, never renamed or removed, within a major version.

## Single run (`--json`)

```json
{
  "ok": true,
  "summary": {"passed": 3, "failed": 0, "total": 3, "ok": true, "max_latency_ms": 4210.9},
  "checks": [
    {"name": "models", "ok": true, "status": 200, "latency_ms": 812.4,
     "detail": "5130 models", "attempts": 1, "endpoint": "prod"}
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `ok` | bool | True only when every check passed (and at least one ran) |
| `summary.passed` / `failed` / `total` | int | Check counts |
| `summary.max_latency_ms` | float | Slowest check that made a request |
| `checks[].name` | string | `models`, `catalog:<model>`, `chat:<model>`, `stream:<model>`, `embeddings:<model>` |
| `checks[].ok` | bool | This check passed |
| `checks[].status` | int \| null | HTTP status; `null` = network error (DNS/TLS/timeout/refused) |
| `checks[].latency_ms` | float | Request time; `0.0` for catalogue checks (no own request) |
| `checks[].detail` | string | Human-readable result / plain-English next step |
| `checks[].attempts` | int | Requests made, including retries |
| `checks[].endpoint` | string | Config endpoint name; `""` for single `--base-url` runs |

## Watch mode (`--watch SECONDS --json`)

NDJSON: one line per round, then one final summary line.

```json
{"round": 1, "ok": true, "summary": {"passed": 3, "failed": 0, "total": 3, "ok": true, "max_latency_ms": 900.0}}
{"watch_summary": {"prod/chat:auto": {"count": 10, "min_ms": 800.0, "mean_ms": 1200.0,
  "p50_ms": 1100.0, "p95_ms": 2100.0, "p99_ms": 2400.0, "max_ms": 2500.0,
  "rounds": 10, "success_rate": 0.9}}, "rounds": 10}
```

`watch_summary` is keyed by `endpoint/name` (or just `name` without a
config). Percentiles use linear interpolation (the numpy default method).
Catalogue checks count toward `rounds`/`success_rate` but have
`count: 0` latency samples, since they make no request of their own.
`success_rate` is a fraction in `[0, 1]`, rounded to 4 decimals.

The same summary prints as text at the end of a non-JSON watch run.

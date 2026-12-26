# LLM Gateway Doctor

[![CI](https://github.com/jenam977-dot/llm-gateway-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/jenam977-dot/llm-gateway-doctor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/llm-gateway-doctor.svg)](https://pypi.org/project/llm-gateway-doctor/)

Health-check any OpenAI-compatible LLM gateway from the terminal: model
catalogue, whether your models are actually listed, chat completion, latency,
retries for transient failures, and plain-English error classification
(auth / rate limit / quota / no provider / model not found / server / network).

Built from operating a self-hosted multi-provider gateway routing thousands of
models, where "is it down, or is it just this model/key?" is the daily question.
Zero runtime dependencies — Python 3.10+ standard library only.

## Install

```bash
pip install llm-gateway-doctor
```

Or run without installing permanently:

```bash
pipx run llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto
```

From source: `git clone https://github.com/jenam977-dot/llm-gateway-doctor && cd llm-gateway-doctor && pip install .`

## Use

```bash
export OPENAI_API_KEY=...            # key for YOUR gateway; never commit it
llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto
llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto --model fast --retries 2
llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto --stream  # SSE + TTFT
llm-gateway-doctor --base-url https://your-gateway.example/v1 --embedding-model text-embedding-3-small
llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto --watch 60 --json  # NDJSON rounds
llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto --report report.md
llm-gateway-doctor --base-url https://your-gateway.example/v1 --json   # for CI / cron
LLM_GATEWAY_BASE_URL=https://your-gateway.example/v1 llm-gateway-doctor --model auto
llm-gateway-doctor --config gateways.json            # several gateways, one run
llm-gateway-doctor --config gateways.json --endpoint prod --watch 60  # + p50/p95/p99
llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto --history history.jsonl
llm-gateway-doctor --history-summary history.jsonl   # per-model count/success/p50/p95
```

Example output:

```text
PASS models status=200 812.4ms 5130 models
PASS catalog:auto status=200 0.0ms listed in /models
PASS chat:auto status=200 4210.9ms completion ok: 'OK'
OK 3/3 checks passed (slowest 4210.9ms)
```

A failure tells you the next step, not just a status code:

```text
FAIL models status=401 640.1ms auth error: check API key
FAILED 0/1 checks passed (slowest 640.1ms)
```

## Latency history

`--history FILE` appends one JSON line per check (per watch round too), so
cron runs build a long-term record instead of a single snapshot:

```json
{"timestamp": "2026-12-26T05:30:00Z", "endpoint": "prod", "check": "chat:auto", "model": "auto", "ok": true, "status": 200, "latency_ms": 4210.9, "attempts": 1}
```

`endpoint` is the config endpoint name, or the base URL for a single-gateway
run; `model` is `null` for the `/models` check. API keys and response detail
are never written. The file is created if missing and only ever appended to.

`--history-summary FILE` reads it back — no gateway needed — and prints
per-model aggregates (grouped by endpoint + model + check kind, so chat,
streaming and embeddings latencies for one model are not mixed; zero-latency
catalogue checks count toward count/success, not percentiles):

```text
history summary (128 entries):
  prod/chat:auto model=auto count=64 success=61/64 (95%) p50=3900.0ms p95=8200.0ms
```

Add `--json` for a machine-readable summary. Combined with `--base-url` or
`--config`, checks run first (appending with `--history` if given) and the
summary prints afterwards. Malformed lines (e.g. a partial write from a
killed cron run) are skipped and counted, not fatal.

Exit code `0` when all checks pass, `1` otherwise — CI and cron friendly.
See [examples/](examples/) for cron, GitHub Actions and Docker usage,
[docs/CONFIG.md](docs/CONFIG.md) for multi-gateway config files,
[docs/JSON_SCHEMA.md](docs/JSON_SCHEMA.md) for the stable `--json` format, and
[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for what each error means.

## Options

| Flag | Meaning |
|---|---|
| `--base-url` | Gateway base URL ending in `/v1` (or env `LLM_GATEWAY_BASE_URL`) |
| `--config FILE` | JSON/TOML config with multiple named endpoints (keys via `api_key_env` only) |
| `--endpoint NAME` | With `--config`, run only this endpoint; repeatable |
| `--model` | Chat-test a model; repeatable, comma-separated allowed |
| `--api-key-env` | Env var holding the API key (default `OPENAI_API_KEY`) |
| `--timeout` | Per-request timeout seconds (default 30) |
| `--retries` / `--retry-delay` | Retry transient failures (network/408/rate-limit 429/5xx; quota 429 never) |
| `--no-catalog-check` | Skip checking models are listed in `/models` |
| `--stream` | Streaming SSE check: chunks, `[DONE]`, time-to-first-token |
| `--embedding-model` | Embeddings check: vector presence, dimension, numeric |
| `--watch SECONDS` / `--watch-count N` | Repeat rounds (NDJSON with `--json`); ends with per-check p50/p95/p99 latency + success rate |
| `--report FILE` | Write a Markdown health report |
| `--history FILE` | Append one JSON line per check (timestamp/endpoint/model/status/latency) |
| `--history-summary FILE` | Per-model count/success/p50/p95 from a `--history` file (read-only alone; `--json` supported) |
| `--json` | Machine-readable output with summary |
| `--version` | Print version |

## Develop

```bash
pip install -e . pytest
pytest -q
```

MIT licensed. Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

Read the write-up: [Is your LLM gateway down, or is it just the model?](https://dev.to/jenam977dot/is-your-llm-gateway-down-or-is-it-just-the-model-a-tiny-health-check-cli-5570) (dev.to).

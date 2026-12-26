# Changelog

## 0.4.0 - 2026-12-26
- Config file (`--config FILE`, JSON or TOML): check multiple named gateways in one run, shared `defaults`, per-endpoint models/embeddings/stream/timeout/retries, `--endpoint NAME` selection. Keys only via `api_key_env` — a literal `api_key` in the file is refused; unknown keys and duplicate names fail loudly. CLI flags override config when explicitly given. See docs/CONFIG.md.
- Watch mode now ends with a per-check latency summary: rounds, success rate, p50/p95/p99/max (linear interpolation); NDJSON final `watch_summary` line with `--json`.
- JSON output documented as a stable schema (docs/JSON_SCHEMA.md); checks gained an additive `endpoint` field.
- Example configs (examples/gateways.json/.toml); tests expanded from 9 to 17.

## 0.3.0 - 2026-12-26
- Streaming check (`--stream`): SSE chunk count, [DONE] verification, time-to-first-token.
- Embeddings check (`--embedding-model`): vector presence, dimension, numeric values.
- Watch mode (`--watch SECONDS [--watch-count N]`): repeated rounds, NDJSON summaries with `--json`.
- Markdown report (`--report FILE`) for sharing health results.
- PyPI trusted-publishing workflow (`.github/workflows/publish.yml`) on GitHub Release; package build + twine check verified.
- Tests expanded to 9 (SSE parsing, streaming, embeddings, report).

## 0.2.0 - 2026-12-26
- Multiple models per run (`--model` repeatable / comma-separated), de-duplicated.
- Catalogue check: requested models must be listed in `/models` (`--no-catalog-check` to skip).
- `--retries`/`--retry-delay` for transient failures only (network/408/429/5xx); auth errors never retried.
- Richer error classification: quota, model-not-found, no-provider wrapped in 400/502 bodies.
- Summary line + JSON summary (`ok`, passed/failed, slowest latency); `--version`; base URL from env.
- Examples (cron, GitHub Actions, Docker), troubleshooting guide, issue/PR templates.
- Test suite expanded: classification, catalogue, multi-model, retry behaviour.

## 0.1.0 - 2026-12-26
- Initial release: models + chat checks, latency, error classification, JSON output, CI-friendly exit codes.

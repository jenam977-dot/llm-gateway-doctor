# Changelog

## 0.5.0 - 2026-12-26
- Latency history file (`--history FILE`): appends one JSON line per check with UTC timestamp, endpoint (config name or base URL), check, model, ok, status, `latency_ms` and attempts; never writes keys or response detail. Appends every watch round; unwritable path fails before any request.
- History summary (`--history-summary FILE`): per-model count, successes/rate and p50/p95 latency (grouped by endpoint + model + check kind; zero-latency catalogue checks excluded from percentiles), text or `--json`. Alone it only reads the file; with `--base-url`/`--config` checks run first. Malformed lines are skipped and counted.
- Scheduled-check examples guide (docs/EXAMPLES.md): cron, systemd service+timer, GitHub Actions and Docker setups combining `--config` with `--history`, including history persistence/rotation notes per scheduler.
- Error-classification edge cases pinned by tests (tests/test_classification.py): 429 quota vs rate-limit (incl. quota wording without the `insufficient_quota` code, and that code wrapped in 400/502), 404 model-not-found vs generic not-found, 408 timeout vs network (status `None`) vs upstream 504, plus retry behaviour per class (408/network/rate-limit 429 retried, 404 final).
- Space-phrase variants now recognised in wrapped errors: `"model not found"` classifies like `model_not_found` (including on a bare 404, which previously gave the generic base-URL message), and `"quota exceeded"` / `"insufficient quota"` classify like `insufficient_quota` whatever status wraps them. Exact phrases only — a bare `"not found"` or bare `"quota"` outside its home status still does not trigger either class (a 401 mentioning quota remains an auth error).
- Quota-classified 429s are no longer retried: `--retries` now retries only rate-limit 429s (plus network/408/5xx as before), since retrying cannot restore exhausted credits.
- CI fix: TOML config test now skips on Python 3.10 (stdlib `tomllib` is 3.11+); JSON config and error-path tests still run on every version.
- Tests expanded from 17 to 33 (history entries/append, summary percentiles, malformed lines, CLI append/summary/error paths, classification edge cases incl. space phrases and quota-429 no-retry).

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

# Changelog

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

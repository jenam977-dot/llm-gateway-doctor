# Changelog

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

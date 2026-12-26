# Troubleshooting: what each result means

| Result | Likely cause | Next step |
|---|---|---|
| `auth error` (401/403) | Wrong/missing key, or key not valid for this gateway | Check the env var named by `--api-key-env`; test the same key with curl |
| `no provider configured for model` | Gateway has no usable provider key/route for that model | Add/refresh provider keys in the gateway; try another model |
| `model not found` / `NOT listed in /models` | Typo, or model removed/renamed upstream | Compare with the catalogue output; pick a listed id |
| `rate limited` (429) | Provider or gateway limit hit | Slow down, add keys, use `--retries` with delay |
| `quota exhausted` | Provider credits/billing empty | Top up or switch provider key |
| `provider/gateway server error` (5xx) | Upstream outage or gateway crash | Check gateway logs + provider status; retry later |
| `network error` | DNS/TLS/firewall, gateway process down | Check the host is up and the URL/port are right |
| `200 but no model ids` | Base URL points at something that is not an OpenAI-compatible `/v1` | Fix `--base-url` (usually must end in `/v1`) |
| Chat passes, catalogue fails | Gateway routes aliases not listed in `/models` | Use `--no-catalog-check` if the alias is intentional |

Tip: run once with `--json` and save the output in CI artifacts — the summary
block (`ok`, passed/failed, slowest latency) is stable for dashboards.

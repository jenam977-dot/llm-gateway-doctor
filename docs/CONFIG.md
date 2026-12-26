# Config file: check several gateways in one run

`--config FILE` replaces `--base-url`. The file is JSON (`.json`) or TOML
(`.toml`, Python 3.11+). See [examples/gateways.json](../examples/gateways.json)
and [examples/gateways.toml](../examples/gateways.toml).

```bash
llm-gateway-doctor --config gateways.json
llm-gateway-doctor --config gateways.json --endpoint prod      # one endpoint
llm-gateway-doctor --config gateways.json --watch 60 --json    # NDJSON + percentiles
llm-gateway-doctor --config gateways.json --report report.md
```

## Format

```json
{
  "defaults": {"timeout": 30, "retries": 1, "retry_delay": 2},
  "endpoints": [
    {"name": "prod",  "base_url": "https://gw.example/v1",
     "models": ["auto", "fast"], "api_key_env": "PROD_GATEWAY_KEY", "stream": true},
    {"name": "local", "base_url": "http://localhost:11434/v1",
     "models": ["llama3"], "check_catalog": false}
  ]
}
```

| Key | Where | Meaning |
|---|---|---|
| `defaults` | top level | Values inherited by every endpoint (any endpoint key except `name`/`base_url`) |
| `endpoints` | top level | Non-empty list; names must be unique — they label checks (`prod/chat:auto`) |
| `name` | endpoint | Label in output; defaults to `endpoint-1`, `endpoint-2`, … |
| `base_url` | endpoint | Required; gateway base URL, usually ending in `/v1` |
| `models` / `embedding_models` | endpoint | String or list; comma-separated allowed |
| `api_key_env` | endpoint | **Name** of the env var holding the key (default `OPENAI_API_KEY`) |
| `timeout` / `retries` / `retry_delay` | endpoint | Same meaning as the CLI flags |
| `stream` / `check_catalog` | endpoint | Booleans, same meaning as `--stream` / `--no-catalog-check` |

Rules enforced at load time (exit code 2 with a plain-English message):
unknown keys are rejected (typos fail loudly instead of being ignored),
duplicate endpoint names are rejected, and a literal `api_key` in the file
is refused — configs get committed to git, keys must stay in environment
variables named by `api_key_env`.

## Precedence

CLI flag (when explicitly given) > endpoint value > `defaults` > built-in
default. `--model` / `--embedding-model` on the command line override every
selected endpoint's model list, which is handy for a one-off probe:
`llm-gateway-doctor --config gateways.json --model new-model`.

Exit code is `0` only when every check on every selected endpoint passes.

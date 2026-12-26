# Examples

- [cron.sh](cron.sh) — check every 5 minutes, log only failures.
- [github-actions.yml](github-actions.yml) — fail a workflow when the gateway is unhealthy.
- [Dockerfile](Dockerfile) — tiny container for a monitoring host.
- [gateways.json](gateways.json) / [gateways.toml](gateways.toml) — multi-gateway config for `--config` (see [docs/CONFIG.md](../docs/CONFIG.md)).

All examples read the key from an environment variable. Never hard-code keys.

# Examples: scheduled health checks with `--config` and `--history`

Copy-paste setups for running llm-gateway-doctor on a schedule — cron,
systemd, GitHub Actions, and Docker — checking several gateways from one
config file and building a long-term latency history.

> **Release status (read this first).** `--config` shipped in **0.4.0**, so
> `pip install llm-gateway-doctor` is enough for the config examples.
> `--history` and `--history-summary` are **unreleased local work** at the
> time of writing (see the `Unreleased` section of
> [CHANGELOG.md](../CHANGELOG.md)): they are not in the 0.4.0 PyPI package.
> Any example below that uses `--history` needs a from-source install until
> the next release:
>
> ```bash
> git clone https://github.com/jenam977-dot/llm-gateway-doctor
> cd llm-gateway-doctor && pip install .
> ```
>
> Once a release containing history is published, the same examples work
> unchanged with `pip install llm-gateway-doctor`.

## The two pieces every example uses

**1. A config file** (`gateways.json`) naming each gateway. Keys are never
written in the file — only the *name* of the environment variable holding
each key (`api_key_env`). A literal `api_key` in the file is refused at load
time, so this file is safe to commit. Full format: [CONFIG.md](CONFIG.md);
ready-made copies: [examples/gateways.json](../examples/gateways.json) and
[examples/gateways.toml](../examples/gateways.toml).

```json
{
  "defaults": {"timeout": 30, "retries": 1, "retry_delay": 2},
  "endpoints": [
    {"name": "prod",  "base_url": "https://your-gateway.example/v1",
     "models": ["auto", "fast"], "api_key_env": "PROD_GATEWAY_KEY",
     "stream": true},
    {"name": "local", "base_url": "http://localhost:11434/v1",
     "models": ["llama3"], "api_key_env": "LOCAL_GATEWAY_KEY",
     "check_catalog": false}
  ]
}
```

**2. A history file** (`history.jsonl`). `--history FILE` appends one JSON
line per check — UTC timestamp, endpoint name, check, model, ok, status,
`latency_ms`, attempts — and creates the file if missing. API keys and
response detail are never written. Read it back any time, with no gateway
needed:

```bash
llm-gateway-doctor --history-summary history.jsonl
# history summary (128 entries):
#   prod/chat:auto model=auto count=64 success=61/64 (95%) p50=3900.0ms p95=8200.0ms
llm-gateway-doctor --history-summary history.jsonl --json   # machine-readable
```

Exit code is `0` when every check on every selected endpoint passes and `1`
otherwise, which is what makes all four schedulers below able to alert on
failure. (A bad config or unwritable history path fails before any request
is sent, with exit code `2` and a plain-English message.)

---

## 1. cron

Check every 5 minutes, append to history, log only failures. Keys live in a
private env file, not in the crontab:

```bash
# ~/.config/llm-gateway-doctor/env  (chmod 600)
PROD_GATEWAY_KEY=...
LOCAL_GATEWAY_KEY=...
```

```cron
# crontab -e
*/5 * * * * set -a; . $HOME/.config/llm-gateway-doctor/env; set +a; flock -n /tmp/llm-gateway-doctor.lock llm-gateway-doctor --config $HOME/.config/llm-gateway-doctor/gateways.json --history $HOME/.local/share/llm-gateway-doctor/history.jsonl --json >> $HOME/.local/share/llm-gateway-doctor/checks.log 2>&1
```

Notes:

- Create the directories first (`mkdir -p ~/.local/share/llm-gateway-doctor`):
  `--history` creates the file, not its parent directory, and fails loudly
  if it cannot append.
- `flock -n` prevents two runs appending to the history at once if a check
  ever runs longer than the interval (the skipped run simply does not
  happen). On macOS, where `flock` is absent, drop it and keep the interval
  comfortably longer than a check round.
- Prefer silence on success? Wrap it like
  [examples/cron.sh](../examples/cron.sh), which logs only failures with a
  timestamp — add `--config … --history …` to that command line.
- Weekly summary into the same log (Mondays 09:00):

```cron
0 9 * * 1 llm-gateway-doctor --history-summary $HOME/.local/share/llm-gateway-doctor/history.jsonl >> $HOME/.local/share/llm-gateway-doctor/checks.log 2>&1
```

- The history file is append-only and never rotated by the tool. Rotate it
  yourself if it grows (e.g. monthly `mv history.jsonl history-2026-12.jsonl`);
  `--history-summary` works on any rotated file, and malformed/partial lines
  are skipped and counted rather than aborting the summary.

Single gateway, no config file:

```cron
*/5 * * * * OPENAI_API_KEY=... llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto --retries 2 --history $HOME/history.jsonl --json
```

(Prefer the env-file form above — a key typed into the crontab is visible to
anyone who can read it.)

## 2. systemd (service + timer)

A oneshot service plus a timer is the cron equivalent with journal logging
and no overlapping runs (systemd will not start a second instance of a
service that is already running).

`/etc/llm-gateway-doctor/env` (root-owned, `chmod 600`):

```ini
PROD_GATEWAY_KEY=...
LOCAL_GATEWAY_KEY=...
```

`/etc/systemd/system/llm-gateway-doctor.service`:

```ini
[Unit]
Description=LLM gateway health check
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=gateway-doctor
EnvironmentFile=/etc/llm-gateway-doctor/env
ExecStart=/usr/local/bin/llm-gateway-doctor \
  --config /etc/llm-gateway-doctor/gateways.json \
  --history /var/lib/llm-gateway-doctor/history.jsonl \
  --json
StateDirectory=llm-gateway-doctor
```

`/etc/systemd/system/llm-gateway-doctor.timer`:

```ini
[Unit]
Description=Run LLM gateway health check every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
sudo useradd --system --no-create-home gateway-doctor   # or reuse an existing user
sudo install -d /etc/llm-gateway-doctor
sudo cp gateways.json /etc/llm-gateway-doctor/
sudo systemctl daemon-reload
sudo systemctl enable --now llm-gateway-doctor.timer
systemctl list-timers llm-gateway-doctor.timer
journalctl -u llm-gateway-doctor.service -f     # JSON result per run
```

Notes:

- `StateDirectory=` creates `/var/lib/llm-gateway-doctor` owned by the
  service user, so `--history` can append there. The history survives
  reboots and package upgrades; back it up like any other state file.
- A failed check makes the service exit `1`, so `systemctl status
  llm-gateway-doctor` shows the failure and `OnFailure=` units / monitoring
  that watches failed units will fire. Add e.g.
  `OnFailure=notify-admin@%n.service` under `[Unit]` if you have such a unit.
- Weekly summary, same pattern — a second oneshot + timer running
  `llm-gateway-doctor --history-summary /var/lib/llm-gateway-doctor/history.jsonl`
  with `OnCalendar=Mon 09:00`.
- User-level variant: drop `User=`/`StateDirectory=`, put units in
  `~/.config/systemd/user/`, use `%h` paths
  (`--history %h/.local/share/llm-gateway-doctor/history.jsonl`), and enable
  with `systemctl --user enable --now llm-gateway-doctor.timer`
  (plus `loginctl enable-linger` if it must run while logged out).

## 3. GitHub Actions

Fail a scheduled workflow when a gateway is unhealthy. Commit
`gateways.json` (it contains no keys) and store each key as a repository
secret named to match its `api_key_env`.

`.github/workflows/gateway-health.yml`:

```yaml
name: gateway-health
on:
  schedule: [{cron: "*/30 * * * *"}]   # GitHub cron is UTC; minimum interval 5 min
  workflow_dispatch:
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      # --config only:  pip install llm-gateway-doctor
      # --history is unreleased, so install from source until it ships:
      - run: pip install git+https://github.com/jenam977-dot/llm-gateway-doctor
      - name: Check gateways
        env:
          PROD_GATEWAY_KEY: ${{ secrets.PROD_GATEWAY_KEY }}
          LOCAL_GATEWAY_KEY: ${{ secrets.LOCAL_GATEWAY_KEY }}
        run: >
          llm-gateway-doctor --config gateways.json
          --history history.jsonl --json
      - name: History summary
        if: always()
        run: llm-gateway-doctor --history-summary history.jsonl
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: gateway-history-${{ github.run_id }}
          path: history.jsonl
```

Notes:

- Runners are ephemeral, so `history.jsonl` starts empty every run: the
  artifact above preserves each run's lines, but it does **not** accumulate
  into a long-term history by itself. For a rolling history in Actions,
  restore/save the file with `actions/cache` (key it by date and use
  `restore-keys` to fetch the latest), or commit it back from the workflow.
  For a true long-term record, cron/systemd/Docker on a persistent host is
  the better fit; Actions is best as an independent outside-in check.
- The check step fails the job (exit `1`) when any endpoint is unhealthy;
  `if: always()` keeps the summary/artifact steps running so you can see
  which check failed. Remove `--json` if you prefer the human-readable
  PASS/FAIL lines in the job log.
- Check one endpoint only: add `--endpoint prod` (repeatable).
- A minimal single-gateway version lives in
  [examples/github-actions.yml](../examples/github-actions.yml).

## 4. Docker

The repo's [examples/Dockerfile](../examples/Dockerfile) builds a tiny image
with the CLI as entrypoint. Mount the config read-only and a volume for the
history so it persists across container runs:

```bash
docker build -t llm-gateway-doctor -f examples/Dockerfile .
docker volume create gateway-doctor-history
docker run --rm \
  -e PROD_GATEWAY_KEY -e LOCAL_GATEWAY_KEY \
  -v "$PWD/gateways.json:/config/gateways.json:ro" \
  -v gateway-doctor-history:/data \
  llm-gateway-doctor \
  --config /config/gateways.json --history /data/history.jsonl --json
echo "exit code: $?"   # 0 = all healthy, 1 = something failed
```

Read the accumulated history back through the same volume:

```bash
docker run --rm -v gateway-doctor-history:/data \
  llm-gateway-doctor --history-summary /data/history.jsonl
```

Schedule it from the host with cron/systemd exactly as in sections 1–2,
replacing the command with the `docker run` line above, or run it
continuously with watch mode (one history line per check per round):

```bash
docker run -d --name gateway-doctor --restart unless-stopped \
  -e PROD_GATEWAY_KEY -e LOCAL_GATEWAY_KEY \
  -v "$PWD/gateways.json:/config/gateways.json:ro" \
  -v gateway-doctor-history:/data \
  llm-gateway-doctor \
  --config /config/gateways.json --history /data/history.jsonl \
  --watch 300 --json
docker logs -f gateway-doctor   # one NDJSON round summary every 5 minutes
```

Docker Compose equivalent:

```yaml
services:
  gateway-doctor:
    build:
      context: .
      dockerfile: examples/Dockerfile
    restart: unless-stopped
    environment:
      PROD_GATEWAY_KEY: ${PROD_GATEWAY_KEY}
      LOCAL_GATEWAY_KEY: ${LOCAL_GATEWAY_KEY}
    volumes:
      - ./gateways.json:/config/gateways.json:ro
      - gateway-doctor-history:/data
    command: >
      --config /config/gateways.json --history /data/history.jsonl
      --watch 300 --json
volumes:
  gateway-doctor-history:
```

Notes:

- `-e PROD_GATEWAY_KEY` (no value) passes the variable through from your
  shell/host environment — the key never lands in the image, the config, or
  the history file.
- Checking a gateway on the Docker host itself (e.g. the `local` endpoint at
  `http://localhost:11434/v1`)? Inside the container `localhost` is the
  container, not the host. Use `http://host.docker.internal:11434/v1` in
  that endpoint's `base_url` (add
  `--add-host=host.docker.internal:host-gateway` on Linux), or run with
  `--network host` and keep `localhost`.
- Until `--history` is released, build the image from a source checkout as
  above (the Dockerfile installs the checked-out code). A
  `pip install llm-gateway-doctor` image gets `--config` today and history
  once it ships.

## Which one should I use?

| Setup | Best for | History persists? |
|---|---|---|
| cron | Simplest persistent host | Yes, local file |
| systemd timer | Linux server, journal + failure units | Yes, `/var/lib` |
| GitHub Actions | Outside-in check, no host to maintain | No (artifact/cache only) |
| Docker `--watch` | Monitoring host/container platform | Yes, with a volume |

See also: [CONFIG.md](CONFIG.md) (config format and precedence),
[JSON_SCHEMA.md](JSON_SCHEMA.md) (the `--json` output),
[TROUBLESHOOTING.md](TROUBLESHOOTING.md) (what each failure means), and
[examples/](../examples/) (the runnable files these snippets are based on).

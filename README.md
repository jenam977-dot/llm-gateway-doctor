# LLM Gateway Doctor

Health-check any OpenAI-compatible LLM gateway from the terminal: model catalogue, chat completion, latency, and plain-English error classification (auth, rate limit, no provider, server error).

Built from operating a self-hosted multi-provider gateway routing thousands of models, where "is it down, or is it just this model/key?" is the daily question.

## Install
```bash
pip install .
```

## Use
```bash
export OPENAI_API_KEY=...
llm-gateway-doctor --base-url https://your-gateway.example/v1 --model auto
llm-gateway-doctor --base-url https://your-gateway.example/v1 --json
```
Exit code 0 when all checks pass, 1 otherwise — CI and cron friendly. No third-party dependencies.

## Develop
```bash
pip install -e . pytest
pytest
```
MIT licensed. Contributions welcome — see CONTRIBUTING.md.

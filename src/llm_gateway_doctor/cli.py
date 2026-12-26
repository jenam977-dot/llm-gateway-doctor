import argparse
import os
import sys

from . import __version__
from .core import check_embeddings, check_gateway, check_streaming, render, render_markdown, summarise
import json
import time


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="llm-gateway-doctor",
        description="Health-check an OpenAI-compatible LLM gateway: catalogue, "
                    "model presence, chat completion, latency, plain-English errors.")
    p.add_argument("--base-url", default=os.environ.get("LLM_GATEWAY_BASE_URL"),
                   help="e.g. https://llm.example.com/v1 (or env LLM_GATEWAY_BASE_URL)")
    p.add_argument("--model", action="append", default=[],
                   help="chat-test this model; repeatable, comma-separated allowed")
    p.add_argument("--api-key-env", default="OPENAI_API_KEY", help="env var holding API key")
    p.add_argument("--timeout", type=float, default=30)
    p.add_argument("--retries", type=int, default=0,
                   help="retry transient failures (network/408/429/5xx) this many times")
    p.add_argument("--retry-delay", type=float, default=1.0, help="base seconds between retries")
    p.add_argument("--no-catalog-check", action="store_true",
                   help="skip checking requested models are listed in /models")
    p.add_argument("--json", action="store_true", help="machine-readable output for CI/cron")
    p.add_argument("--stream", action="store_true", help="also run a streaming (SSE) chat check per model, with TTFT")
    p.add_argument("--embedding-model", action="append", default=[], help="embeddings-test this model; repeatable")
    p.add_argument("--watch", type=float, default=0, metavar="SECONDS", help="repeat checks every N seconds (0 = once)")
    p.add_argument("--watch-count", type=int, default=0, help="stop after N watch rounds (0 = until Ctrl-C)")
    p.add_argument("--report", metavar="FILE", help="write a Markdown report to FILE (last round)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = p.parse_args(argv)
    if not a.base_url:
        p.error("--base-url is required (or set LLM_GATEWAY_BASE_URL)")
    key = os.environ.get(a.api_key_env)
    models = []
    for m in a.model:
        models += [x.strip() for x in str(m).split(",") if x.strip()]
    def one_round():
        results = check_gateway(a.base_url, key, timeout=a.timeout, models=a.model,
                                retries=max(0, a.retries), retry_delay=max(0.0, a.retry_delay),
                                check_catalog=not a.no_catalog_check)
        if a.stream:
            results += [check_streaming(a.base_url, key, m, a.timeout) for m in models]
        for em in a.embedding_model:
            results.append(check_embeddings(a.base_url, key, em, a.timeout,
                                            max(0, a.retries), max(0.0, a.retry_delay)))
        return results
    rounds, results = 0, []
    try:
        while True:
            rounds += 1
            results = one_round()
            if a.watch and a.json:
                print(json.dumps({"round": rounds, "ok": summarise(results)["ok"],
                                  "summary": summarise(results)}), flush=True)
            else:
                print(render(results, a.json), flush=True)
            if not a.watch or (a.watch_count and rounds >= a.watch_count):
                break
            time.sleep(a.watch)
    except KeyboardInterrupt:
        pass
    if a.report and results:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(render_markdown(results))
    return 0 if results and all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())

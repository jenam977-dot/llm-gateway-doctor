import argparse
import os
import sys

from . import __version__
from .core import check_gateway, render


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
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = p.parse_args(argv)
    if not a.base_url:
        p.error("--base-url is required (or set LLM_GATEWAY_BASE_URL)")
    results = check_gateway(a.base_url, os.environ.get(a.api_key_env), timeout=a.timeout,
                            models=a.model, retries=max(0, a.retries),
                            retry_delay=max(0.0, a.retry_delay),
                            check_catalog=not a.no_catalog_check)
    print(render(results, a.json))
    return 0 if results and all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())

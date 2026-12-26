import argparse
import json
import os
import sys
import time

from . import __version__
from .config import ConfigError, Endpoint, load_config
from .core import (check_embeddings, check_gateway, check_streaming, render,
                   render_markdown, render_watch_summary, summarise,
                   watch_summary)
from .history import (append_history, history_summary, read_history,
                      render_history_summary)


def _split(values):
    out = []
    for v in values or []:
        out += [x.strip() for x in str(v).split(",") if x.strip()]
    return out


def _run_endpoint(ep: Endpoint):
    key = os.environ.get(ep.api_key_env)
    results = check_gateway(ep.base_url, key, timeout=ep.timeout, models=ep.models,
                            retries=max(0, ep.retries),
                            retry_delay=max(0.0, ep.retry_delay),
                            check_catalog=ep.check_catalog)
    if ep.stream:
        results += [check_streaming(ep.base_url, key, m, ep.timeout) for m in ep.models]
    for em in ep.embedding_models:
        results.append(check_embeddings(ep.base_url, key, em, ep.timeout,
                                        max(0, ep.retries), max(0.0, ep.retry_delay)))
    return results


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="llm-gateway-doctor",
        description="Health-check an OpenAI-compatible LLM gateway: catalogue, "
                    "model presence, chat completion, latency, plain-English errors.")
    p.add_argument("--base-url", default=None,
                   help="e.g. https://llm.example.com/v1 (or env LLM_GATEWAY_BASE_URL)")
    p.add_argument("--config", metavar="FILE",
                   help="JSON/TOML config with multiple named endpoints "
                        "(see docs/CONFIG.md); alternative to --base-url")
    p.add_argument("--endpoint", action="append", default=[], metavar="NAME",
                   help="with --config, only run this endpoint; repeatable")
    p.add_argument("--model", action="append", default=[],
                   help="chat-test this model; repeatable, comma-separated allowed. "
                        "With --config, overrides every endpoint's models")
    p.add_argument("--api-key-env", default=None,
                   help="env var holding API key (default OPENAI_API_KEY)")
    p.add_argument("--timeout", type=float, default=None)
    p.add_argument("--retries", type=int, default=None,
                   help="retry transient failures (network/408/rate-limit 429/5xx; quota 429 never) this many times")
    p.add_argument("--retry-delay", type=float, default=None,
                   help="base seconds between retries")
    p.add_argument("--no-catalog-check", action="store_true", default=None,
                   help="skip checking requested models are listed in /models")
    p.add_argument("--json", action="store_true", help="machine-readable output for CI/cron")
    p.add_argument("--stream", action=argparse.BooleanOptionalAction, default=None,
                   help="also run a streaming (SSE) chat check per model, with TTFT")
    p.add_argument("--embedding-model", action="append", default=[],
                   help="embeddings-test this model; repeatable")
    p.add_argument("--watch", type=float, default=0, metavar="SECONDS",
                   help="repeat checks every N seconds (0 = once); ends with a "
                        "per-check latency percentile summary")
    p.add_argument("--watch-count", type=int, default=0,
                   help="stop after N watch rounds (0 = until Ctrl-C)")
    p.add_argument("--report", metavar="FILE", help="write a Markdown report to FILE (last round)")
    p.add_argument("--history", metavar="FILE",
                   help="append one JSON line per check (timestamp/endpoint/model/"
                        "status/latency) to FILE; creates it if missing")
    p.add_argument("--history-summary", metavar="FILE",
                   help="print per-model count/success/p50/p95 from a --history FILE; "
                        "alone it only reads the file, with --base-url/--config it "
                        "runs checks first, then summarises")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = p.parse_args(argv)

    if a.config and a.base_url:
        p.error("--config and --base-url are alternatives; use one")
    if a.endpoint and not a.config:
        p.error("--endpoint only makes sense with --config")

    def print_history_summary():
        try:
            entries, skipped = read_history(a.history_summary)
        except OSError as e:
            p.error(f"--history-summary: cannot read {a.history_summary}: {e.strerror or e}")
        summary = history_summary(entries)
        if a.json:
            print(json.dumps({"history_summary": summary, "entries": len(entries),
                              "skipped": skipped}), flush=True)
        else:
            print(render_history_summary(summary, len(entries), skipped), flush=True)

    # Summary-only: no explicit gateway on the command line, so just read
    # the history file. (LLM_GATEWAY_BASE_URL alone does not turn a summary
    # into a check run.) With --base-url/--config, checks run first and the
    # summary prints afterwards, including anything --history just appended.
    if a.history_summary and not a.config and not a.base_url:
        if a.history:
            p.error("--history needs --base-url or --config; "
                    "--history-summary alone only reads the file")
        print_history_summary()
        return 0

    if a.config:
        try:
            endpoints = load_config(a.config)
        except ConfigError as e:
            p.error(str(e))
        if a.endpoint:
            known = {e.name for e in endpoints}
            unknown = [n for n in a.endpoint if n not in known]
            if unknown:
                p.error(f"unknown endpoint(s) {unknown}; config defines {sorted(known)}")
            endpoints = [e for e in endpoints if e.name in set(a.endpoint)]
        multi = len(endpoints) > 1 or bool(a.endpoint)
    else:
        base_url = a.base_url or os.environ.get("LLM_GATEWAY_BASE_URL")
        if not base_url:
            p.error("--base-url is required (or set LLM_GATEWAY_BASE_URL, or use --config)")
        endpoints = [Endpoint(name="", base_url=base_url)]
        multi = False

    # CLI flags override config/defaults only when explicitly given.
    for ep in endpoints:
        if a.model:
            ep.models = _split(a.model)
        if a.embedding_model:
            ep.embedding_models = _split(a.embedding_model)
        if a.api_key_env:
            ep.api_key_env = a.api_key_env
        if a.timeout is not None:
            ep.timeout = a.timeout
        if a.retries is not None:
            ep.retries = a.retries
        if a.retry_delay is not None:
            ep.retry_delay = a.retry_delay
        if a.stream is not None:
            ep.stream = a.stream
        if a.no_catalog_check:
            ep.check_catalog = False

    if a.history:
        # Fail before spending requests if the history file is unwritable.
        try:
            with open(a.history, "a", encoding="utf-8"):
                pass
        except OSError as e:
            p.error(f"--history: cannot append to {a.history}: {e.strerror or e}")

    def one_round():
        results = []
        for ep in endpoints:
            ep_results = _run_endpoint(ep)
            if multi or a.config:
                for r in ep_results:
                    r.endpoint = ep.name
            if a.history:
                # Endpoint label: config name, else the base URL, so two
                # single-gateway histories stay distinguishable per model.
                append_history(a.history, ep_results, ep.name or ep.base_url)
            results += ep_results
        return results

    rounds, results, history = 0, [], []
    try:
        while True:
            rounds += 1
            results = one_round()
            history.append(results)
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
    if a.watch and history:
        summary = watch_summary(history)
        if a.json:
            print(json.dumps({"watch_summary": summary, "rounds": len(history)}), flush=True)
        else:
            print(render_watch_summary(summary), flush=True)
    if a.report and results:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(render_markdown(results))
    if a.history_summary:
        print_history_summary()
    return 0 if results and all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())

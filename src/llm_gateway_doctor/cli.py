import argparse, os, sys
from .core import check_gateway, render
def main(argv=None):
    p=argparse.ArgumentParser(prog="llm-gateway-doctor", description="Health-check an OpenAI-compatible LLM gateway")
    p.add_argument("--base-url", required=True, help="e.g. https://llm.example.com/v1")
    p.add_argument("--model", help="also test a chat completion with this model")
    p.add_argument("--api-key-env", default="OPENAI_API_KEY", help="env var holding API key")
    p.add_argument("--timeout", type=float, default=30)
    p.add_argument("--json", action="store_true")
    a=p.parse_args(argv)
    results=check_gateway(a.base_url, os.environ.get(a.api_key_env), a.model, a.timeout)
    print(render(results, a.json))
    return 0 if all(r.ok for r in results) else 1
if __name__=="__main__": sys.exit(main())

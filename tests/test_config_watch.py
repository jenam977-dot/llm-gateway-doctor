import json
import sys

import pytest

from llm_gateway_doctor import cli, core
from llm_gateway_doctor.config import ConfigError, load_config, parse_config
from llm_gateway_doctor.core import CheckResult, latency_stats, percentile, watch_summary


def test_parse_config_defaults_and_overrides():
    eps = parse_config({
        "defaults": {"timeout": 10, "retries": 1, "models": ["auto"]},
        "endpoints": [
            {"name": "prod", "base_url": "https://gw.example/v1", "api_key_env": "PROD_KEY"},
            {"name": "local", "base_url": "http://localhost:11434/v1",
             "models": "llama3, mistral", "timeout": 5, "stream": True},
        ]})
    assert [e.name for e in eps] == ["prod", "local"]
    assert eps[0].models == ["auto"] and eps[0].timeout == 10 and eps[0].retries == 1
    assert eps[1].models == ["llama3", "mistral"] and eps[1].timeout == 5 and eps[1].stream


def test_parse_config_rejects_bad_input():
    bad = [
        {},                                                   # no endpoints
        {"endpoints": []},                                    # empty
        {"endpoints": [{"name": "x"}]},                       # no base_url
        {"endpoints": [{"base_url": "https://a/v1", "bogus": 1}]},   # unknown key
        {"endpoints": [{"base_url": "https://a/v1", "api_key": "sk-x"}]},  # secret in file
        {"endpoints": [{"name": "d", "base_url": "https://a/v1"},
                       {"name": "d", "base_url": "https://b/v1"}]},  # duplicate names
        {"endpoints": [{"base_url": "https://a/v1", "timeout": 0}]},
        {"endpoints": [{"base_url": "https://a/v1", "stream": "yes"}]},
        {"defaults": {"name": "x"}, "endpoints": [{"base_url": "https://a/v1"}]},
    ]
    for cfg in bad:
        with pytest.raises(ConfigError):
            parse_config(cfg)


def test_load_config_json(tmp_path):
    j = tmp_path / "gw.json"
    j.write_text(json.dumps({"endpoints": [{"name": "a", "base_url": "https://a/v1"}]}))
    assert load_config(j)[0].name == "a"


@pytest.mark.skipif(sys.version_info < (3, 11),
                    reason="TOML config needs Python 3.11+ (stdlib tomllib)")
def test_load_config_toml(tmp_path):
    t = tmp_path / "gw.toml"
    t.write_text('[[endpoints]]\nname = "b"\nbase_url = "https://b/v1"\nmodels = ["auto"]\n')
    assert load_config(t)[0].models == ["auto"]


def test_load_config_errors(tmp_path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.json")
    bad = tmp_path / "gw.yaml"
    bad.write_text("endpoints: []")
    with pytest.raises(ConfigError):
        load_config(bad)


def test_percentile_and_latency_stats():
    vals = [10, 20, 30, 40, 100]
    assert percentile(vals, 50) == 30
    assert percentile(vals, 0) == 10 and percentile(vals, 100) == 100
    assert percentile([], 95) == 0.0 and percentile([7], 99) == 7
    s = latency_stats(vals)
    assert s["count"] == 5 and s["mean_ms"] == 40.0 and s["max_ms"] == 100.0
    assert s["p95_ms"] == 88.0  # linear interpolation, not nearest-rank
    assert latency_stats([])["count"] == 0


def test_watch_summary_success_and_catalog_excluded_from_latency():
    rounds = [
        [CheckResult("models", True, 200, 100.0, "", endpoint="prod"),
         CheckResult("catalog:auto", True, 200, 0.0, "", endpoint="prod")],
        [CheckResult("models", False, 503, 300.0, "", endpoint="prod"),
         CheckResult("catalog:auto", True, 200, 0.0, "", endpoint="prod")],
    ]
    s = watch_summary(rounds)
    assert s["prod/models"]["rounds"] == 2
    assert s["prod/models"]["success_rate"] == 0.5
    assert s["prod/models"]["p50_ms"] == 200.0
    assert s["prod/catalog:auto"]["count"] == 0  # no request of its own
    assert s["prod/catalog:auto"]["success_rate"] == 1.0


def _fake_request_factory(calls):
    def fake(url, api_key=None, payload=None, timeout=30):
        calls.append((url, api_key))
        if url.endswith("/models"):
            return 200, '{"data":[{"id":"auto"}]}', 10.0
        return 200, '{"choices":[{"message":{"content":"OK"}}]}', 20.0
    return fake


def test_cli_config_multi_endpoint(monkeypatch, tmp_path, capsys):
    calls = []
    monkeypatch.setattr(core, "_request", _fake_request_factory(calls))
    monkeypatch.setenv("PROD_KEY", "prod-secret")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cfg = tmp_path / "gw.json"
    cfg.write_text(json.dumps({"endpoints": [
        {"name": "prod", "base_url": "https://prod.example/v1",
         "models": ["auto"], "api_key_env": "PROD_KEY"},
        {"name": "local", "base_url": "http://localhost:9/v1", "models": ["auto"]},
    ]}))
    assert cli.main(["--config", str(cfg)]) == 0
    out = capsys.readouterr().out
    assert "PASS prod/models" in out and "PASS local/chat:auto" in out
    assert ("https://prod.example/v1/models", "prod-secret") in calls
    assert ("http://localhost:9/v1/models", None) in calls
    # --endpoint selects one; unknown name is a usage error (exit 2)
    assert cli.main(["--config", str(cfg), "--endpoint", "local"]) == 0
    assert "prod/" not in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        cli.main(["--config", str(cfg), "--endpoint", "nope"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit):
        cli.main(["--config", str(cfg), "--base-url", "https://x/v1"])


def test_cli_watch_percentile_summary(monkeypatch, capsys):
    monkeypatch.setattr(core, "_request", _fake_request_factory([]))
    rc = cli.main(["--base-url", "https://gw.example/v1", "--model", "auto",
                   "--watch", "0.01", "--watch-count", "3", "--json"])
    assert rc == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.strip().splitlines()]
    assert [x["round"] for x in lines[:3]] == [1, 2, 3]
    final = lines[-1]
    assert final["rounds"] == 3
    assert final["watch_summary"]["chat:auto"]["p50_ms"] == 20.0
    assert final["watch_summary"]["models"]["success_rate"] == 1.0


def test_cli_single_endpoint_unchanged(monkeypatch, capsys):
    monkeypatch.setattr(core, "_request", _fake_request_factory([]))
    assert cli.main(["--base-url", "https://gw.example/v1", "--model", "auto", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["checks"][0]["endpoint"] == ""  # additive field, documented

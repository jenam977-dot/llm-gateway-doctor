import json

import pytest

from llm_gateway_doctor import cli, core
from llm_gateway_doctor.core import CheckResult
from llm_gateway_doctor.history import (append_history, history_entry,
                                        history_summary, read_history,
                                        render_history_summary, split_check)


def test_split_check_and_entry_fields():
    assert split_check("chat:llama3:8b") == ("chat", "llama3:8b")
    assert split_check("models") == ("models", None)
    entry = history_entry(CheckResult("chat:auto", True, 200, 123.4, "ok", attempts=2),
                          "prod", timestamp="2026-12-26T05:30:00Z")
    assert entry == {"timestamp": "2026-12-26T05:30:00Z", "endpoint": "prod",
                     "check": "chat:auto", "model": "auto", "ok": True,
                     "status": 200, "latency_ms": 123.4, "attempts": 2}
    # no-model check: model is null, detail text is never stored
    entry = history_entry(CheckResult("models", False, None, 5.0, "secret detail"), "https://gw/v1")
    assert entry["model"] is None and entry["status"] is None
    assert "detail" not in entry


def test_append_history_appends_json_lines(tmp_path):
    path = tmp_path / "history.jsonl"
    results = [CheckResult("models", True, 200, 10.0, "2 models"),
               CheckResult("chat:auto", True, 200, 100.0, "ok")]
    assert append_history(path, results, "prod", timestamp="2026-12-26T05:30:00Z") == 2
    assert append_history(path, results, "prod", timestamp="2026-12-26T05:31:00Z") == 2
    lines = path.read_text().strip().splitlines()
    assert len(lines) == 4  # appended, not overwritten
    entries = [json.loads(x) for x in lines]
    assert [e["check"] for e in entries] == ["models", "chat:auto"] * 2
    assert {e["timestamp"] for e in entries} == {
        "2026-12-26T05:30:00Z", "2026-12-26T05:31:00Z"}  # one timestamp per round
    with pytest.raises(OSError):
        append_history(tmp_path / "missing-dir" / "h.jsonl", results, "prod")


def test_history_summary_per_model_percentiles():
    entries = (
        [{"endpoint": "prod", "check": "chat:auto", "model": "auto", "ok": True,
          "status": 200, "latency_ms": ms} for ms in (100, 200, 300, 400, 1000)]
        + [{"endpoint": "prod", "check": "chat:auto", "model": "auto", "ok": False,
            "status": 503, "latency_ms": 500}]
        + [{"endpoint": "prod", "check": "stream:auto", "model": "auto", "ok": True,
            "status": 200, "latency_ms": 900}]  # same model, different check kind
        + [{"endpoint": "prod", "check": "catalog:auto", "model": "auto", "ok": True,
            "status": 200, "latency_ms": 0.0}]  # zero latency: count only
        + [{"endpoint": "local", "check": "chat:auto", "model": "auto", "ok": True,
            "status": 200, "latency_ms": 50}]
    )
    s = history_summary(entries)
    chat = s["prod/chat:auto"]
    assert chat["model"] == "auto" and chat["count"] == 6
    assert chat["successes"] == 5 and chat["success_rate"] == round(5 / 6, 4)
    assert chat["p50_ms"] == 350.0  # median of 100..1000 sample, interpolated
    assert chat["p95_ms"] == 875.0
    assert s["prod/stream:auto"]["count"] == 1  # not mixed into chat
    assert s["prod/catalog:auto"]["p50_ms"] is None
    assert s["local/chat:auto"]["p50_ms"] == 50.0  # endpoints kept apart
    text = render_history_summary(s, len(entries))
    assert "prod/chat:auto model=auto count=6 success=5/6 (83%) p50=350.0ms p95=875.0ms" in text
    assert render_history_summary({}, 0) == "history summary: no entries"


def test_read_history_skips_malformed(tmp_path):
    path = tmp_path / "h.jsonl"
    path.write_text("\n".join([
        json.dumps({"check": "chat:auto", "ok": True, "status": 200, "latency_ms": 10}),
        "",  # blank lines ignored, not counted
        "not json {",  # e.g. partial line from a killed cron run
        json.dumps(["not", "an", "object"]),
        json.dumps({"check": "chat:auto", "status": 503, "latency": 30}),  # ok/latency derived
    ]) + "\n")
    entries, skipped = read_history(path)
    assert len(entries) == 2 and skipped == 2
    s = history_summary(entries)
    assert s["chat:auto"]["count"] == 2 and s["chat:auto"]["successes"] == 1
    assert s["chat:auto"]["model"] == "auto"  # derived from check name
    assert s["chat:auto"]["p50_ms"] == 20.0
    with pytest.raises(OSError):
        read_history(tmp_path / "missing.jsonl")


def _fake_request(url, api_key=None, payload=None, timeout=30):
    if url.endswith("/models"):
        return 200, '{"data":[{"id":"auto"}]}', 10.0
    return 200, '{"choices":[{"message":{"content":"OK"}}]}', 20.0


def test_cli_history_append_and_summary_only(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(core, "_request", _fake_request)
    hist = tmp_path / "history.jsonl"
    for _ in range(2):  # two separate runs append to the same file
        assert cli.main(["--base-url", "https://gw.example/v1", "--model", "auto",
                         "--history", str(hist)]) == 0
    capsys.readouterr()
    entries = [json.loads(x) for x in hist.read_text().strip().splitlines()]
    assert len(entries) == 6  # models + catalog:auto + chat:auto, twice
    assert {e["endpoint"] for e in entries} == {"https://gw.example/v1"}
    assert [e["model"] for e in entries] == [None, "auto", "auto"] * 2
    assert all(e["timestamp"].endswith("Z") for e in entries)
    # summary alone: no gateway needed, read-only, exit 0
    assert cli.main(["--history-summary", str(hist)]) == 0
    out = capsys.readouterr().out
    assert "history summary (6 entries)" in out
    assert "chat:auto model=auto count=2 success=2/2 (100%) p50=20.0ms p95=20.0ms" in out
    # --json summary
    assert cli.main(["--history-summary", str(hist), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["entries"] == 6 and payload["skipped"] == 0
    assert payload["history_summary"]["https://gw.example/v1/chat:auto"]["p95_ms"] == 20.0


def test_cli_history_errors_and_run_then_summary(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(core, "_request", _fake_request)
    hist = tmp_path / "history.jsonl"
    # run + append + summarise in one invocation (summary includes the new round)
    assert cli.main(["--base-url", "https://gw.example/v1", "--model", "auto",
                     "--history", str(hist), "--history-summary", str(hist)]) == 0
    out = capsys.readouterr().out
    assert "OK 3/3" in out and "history summary (3 entries)" in out
    # missing summary file and unwritable history path are usage errors (exit 2)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--history-summary", str(tmp_path / "missing.jsonl")])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        cli.main(["--base-url", "https://gw.example/v1",
                  "--history", str(tmp_path / "no-dir" / "h.jsonl")])
    assert exc.value.code == 2
    with pytest.raises(SystemExit):  # --history without a gateway
        cli.main(["--history", str(hist), "--history-summary", str(hist)])
    # watch rounds each append
    assert cli.main(["--base-url", "https://gw.example/v1", "--model", "auto",
                     "--watch", "0.01", "--watch-count", "2",
                     "--history", str(hist)]) == 0
    capsys.readouterr()
    assert len(hist.read_text().strip().splitlines()) == 3 + 2 * 3

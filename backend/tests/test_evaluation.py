import json
import sys
from collections import Counter
from unittest.mock import Mock

import pytest

from backend.app.reporting.bedrock import Inference
from backend.app.reporting.contracts import Extraction
from backend.app.reporting.examples import fixture
from scripts import evaluate_ai, verify_bedrock
from scripts.evaluate_ai import dataset, evaluate


def test_dataset_and_measures():
    rows = dataset()
    assert Counter(row["expected"]["original_language"] for row in rows) == {
        "English": 10,
        "Hindi": 10,
        "Hinglish": 10,
    }
    assert len({r["id"] for r in rows}) == 30
    row = next(r for r in rows if r["id"] == 2)
    good = Extraction(
        **row["expected"], evidence={k: row["text"] for k in row["expected"]}
    ).model_dump_json()
    wrong = Extraction(
        people_count=3,
        vulnerability_factors=["children", "elderly"],
        evidence={"people_count": "Two", "vulnerability_factors": "children"},
    ).model_dump_json()
    calls = [
        Inference("mock", content=good, latency_ms=10, input_tokens=12, output_tokens=15),
        Inference("mock", content=wrong, latency_ms=20),
        Inference("mock", content="broken", latency_ms=30),
    ]
    result = evaluate([row] * 3, calls)["summary"]
    assert result["people_count_accuracy"] == result["children_count_accuracy"] == 1 / 3
    assert result["schema_validity"] == 2 / 3 and result["missing_information_accuracy"] == 1 / 3
    assert result["vulnerability_precision"] == 0.75 and result["vulnerability_recall"] == 0.5
    assert result["vulnerability_f1"] == pytest.approx(0.6)
    assert result["unsupported_generation_rate"] == pytest.approx(2 / 10)
    assert result["mean_latency_ms"] == 20 and result["p95_latency_ms"] == 30
    assert result["input_tokens"] == 12 and result["output_tokens"] == 15
    assert result["field_accuracy"] > 1 / 3
    failed = evaluate([row], [Inference("mock", error="timeout")])["summary"]
    assert failed["vulnerability_precision"] is None and failed["mean_latency_ms"] is None


@pytest.mark.parametrize("command", [evaluate_ai, verify_bedrock])
def test_scripts_require_explicit_opt_in(monkeypatch, command):
    forbidden = Mock(side_effect=AssertionError("Unexpected paid call"))
    monkeypatch.setattr(command, "invoke", forbidden)
    monkeypatch.setattr(sys, "argv", ["command"])
    with pytest.raises(SystemExit) as exit_info:
        command.main()
    assert exit_info.value.code == 2 and not forbidden.called


def test_subset_files_and_usage(monkeypatch, tmp_path):
    rows = dataset()
    fake = Mock(return_value=Inference("bedrock", content="invalid", latency_ms=5, input_tokens=3))
    monkeypatch.setattr(evaluate_ai, "sleep", Mock())
    monkeypatch.setattr(evaluate_ai, "DATA", tmp_path)
    monkeypatch.setattr(evaluate_ai, "dataset", lambda: rows)
    monkeypatch.setattr(evaluate_ai, "invoke", fake)
    monkeypatch.setattr(sys, "argv", ["command", "--live", "--limit", "2"])
    evaluate_ai.main()
    assert fake.call_count == 2
    result = json.loads(next(tmp_path.rglob("*.json")).read_text(encoding="utf-8"))
    assert result["summary"]["input_tokens"] == 6 and result["summary"]["schema_validity"] == 0
    assert len(next(tmp_path.rglob("*.csv")).read_text().splitlines()) == 3


@pytest.fixture
def runner(tmp_path, monkeypatch):
    rows = dataset()
    fake = Mock()
    pause = Mock()
    monkeypatch.setattr(evaluate_ai, "sleep", pause)
    monkeypatch.setattr(evaluate_ai, "DATA", tmp_path)
    monkeypatch.setattr(evaluate_ai, "dataset", lambda: rows)
    monkeypatch.setattr(evaluate_ai, "invoke", fake)
    monkeypatch.setenv("BEDROCK_CALLS_PER_MINUTE", "3")

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["command", "--live", *args])
        code = evaluate_ai.main()
        (path,) = tmp_path.rglob("*.json")
        return code, path, json.loads(path.read_text())

    return run, fake, pause


def good(row):
    # Reviewed synthetic fixtures carry explicit evidence and inferred count markers.
    return Inference("bedrock", content=fixture(row["text"]).model_dump_json())


def test_saved_failure_continues_and_counts(runner, capsys):
    run, fake, _ = runner
    rows = evaluate_ai.dataset()
    fake.side_effect = [
        Inference(
            "bedrock",
            error="invalid_extraction",
            diagnostic="unrecognized facts",
            stop_reason="tool_use",
            latency_ms=5011.23,
            input_tokens=611,
            output_tokens=28,
        ),
        Inference("bedrock", content="invalid JSON"),
        good(rows[2]),
    ]
    code, _, result = run()
    assert code == 1 and result["status"] == "complete"
    assert result["reports"][0]["diagnostic"] == "unrecognized facts"
    assert result["reports"][1]["error"] == "invalid_extraction"
    assert result["reports"][2]["valid"]
    summary = result["summary"]
    assert summary["failed"] == 2 and summary["attempted"] == 3
    assert summary["schema_validity"] == summary["field_accuracy"] == 1 / 3
    assert summary["vulnerability_recall"] == 3 / 4
    assert summary["output_tokens"] == 28
    assert "[3/3]" in capsys.readouterr().out


def test_backoff_and_partial_results(runner):
    run, fake, pause = runner
    fake.return_value = Inference("bedrock", error="throttled")
    code, _, result = run("--delay", "25")
    assert code and result["status"] == "stopped"
    assert fake.call_count == 3 and result["summary"]["attempted"] == 1
    assert result["reports"][0]["attempts"] == 3
    assert [c.args[0] for c in pause.call_args_list] == [25, 50]


def test_resume_after_interrupt(runner):
    run, fake, pause = runner
    rows = evaluate_ai.dataset()
    fake.side_effect = [good(rows[0]), KeyboardInterrupt()]
    code, path, partial = run()
    assert code == 130 and partial["status"] == "interrupted"
    assert partial["summary"]["attempted"] == 1
    assert len(path.with_suffix(".csv").read_text().splitlines()) == 2
    fake.side_effect = [good(rows[1]), good(rows[2])]
    code, _, result = run("--resume", str(path))
    assert code == 0 and result["summary"]["schema_validity"] == 1
    assert [d["id"] for d in result["reports"]] == [1, 11, 21]
    assert fake.call_count == 4 and all(c.args[0] >= 20 for c in pause.call_args_list)
    with pytest.raises(SystemExit):
        run("--resume", str(path), "--limit", "2")
    assert fake.call_count == 4


def test_auth_stops_without_retries(runner):
    run, fake, _ = runner
    fake.return_value = Inference("bedrock", error="authentication_failed")
    code, _, result = run()
    assert code and fake.call_count == 1 and result["status"] == "stopped"


def test_transient_recovery(runner):
    run, fake, _ = runner
    fake.side_effect = [
        Inference("bedrock", error="timeout", latency_ms=100),
        good(evaluate_ai.dataset()[0]),
    ]
    code, _, result = run("--limit", "1")
    assert code == 0 and result["summary"]["requests"] == 2
    assert result["summary"]["attempted"] == 1 and result["reports"][0]["retry_errors"] == "timeout"

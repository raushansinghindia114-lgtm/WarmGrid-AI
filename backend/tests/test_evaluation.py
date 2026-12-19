import json
import sys
from collections import Counter
from unittest.mock import Mock

import pytest

from backend.app.reporting.bedrock import Inference
from backend.app.reporting.contracts import Extraction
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

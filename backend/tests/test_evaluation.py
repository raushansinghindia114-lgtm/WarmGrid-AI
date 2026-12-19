import json
import sys
from collections import Counter
from unittest.mock import Mock

import pytest
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    NoCredentialsError,
    ReadTimeoutError,
)

from backend.app.reporting import bedrock
from backend.app.reporting.bedrock import Inference
from backend.app.reporting.contracts import Extraction
from backend.app.reporting.examples import fixture
from scripts import evaluate_ai, export_ai_metrics, verify_bedrock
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
    details = evaluate([row] * 3, calls)["reports"]
    assert details[0]["mismatched_fields"] == ""
    assert "people_count" in details[1]["mismatched_fields"].split(",")
    assert details[2]["semantic_outcome"] == "EXTRACTION_ERROR"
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


@pytest.fixture
def offline(runner, monkeypatch):
    run, _, pause = runner
    client = Mock()
    monkeypatch.setattr(bedrock, "runtime", lambda _, *, timeouts: client)
    monkeypatch.setattr(evaluate_ai, "invoke", bedrock.invoke)
    monkeypatch.setenv("AWS_REGION", "ap-southeast-2")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "amazon.nova-micro-v1:0")
    return run, client.converse, pause


def response(payload):
    return {
        "stopReason": "tool_use",
        "usage": {"inputTokens": 8, "outputTokens": 3},
        "output": {
            "message": {"content": [{"toolUse": {"name": "record_facts", "input": payload}}]}
        },
    }


def test_full_offline_converse_run(offline, monkeypatch):
    run, converse, _ = offline
    rows = evaluate_ai.dataset()
    monkeypatch.setattr(export_ai_metrics, "dataset", evaluate_ai.dataset)
    # Exercise the actual tool adapter, including malformed and ungrounded results.
    replies = [
        response({"language": row["expected"]["original_language"], "group": row["text"]})
        for row in rows
    ]
    replies[0] = response("malformed tool arguments")
    replies[1] = response({"language": "Hindi", "landmark": "unsupported span"})
    replies[2] = response({"language": "Hinglish", "group": "2 bachche aur unke parents"})
    converse.side_effect = replies
    code, path, result = run("--limit", "30", "--retries", "1")
    assert code == 1 and result["status"] == "complete"
    assert result["max_invocations"] == 60 and result["delay_seconds"] == 20
    assert result["inference_config"] == converse.call_args.kwargs["inferenceConfig"]
    summary = result["summary"]
    assert summary["model_invocations"] == summary["attempted"] == converse.call_count == 30
    assert summary["validated"] + summary["failed"] == 30
    assert 0 < summary["validated"] < 30 and summary["skipped"] == 0
    assert summary["schema_validity"] == summary["validated"] / 30
    assert summary["input_tokens"] == 240 and summary["output_tokens"] == 90
    assert result["reports"][0]["error"] == "unexpected_tool"
    assert result["reports"][1]["diagnostic"] == "unsupported evidence"
    assert result["reports"][2]["valid"]
    assert len(path.with_suffix(".csv").read_text().splitlines()) == 31
    assert result["pipeline"] == "7.3"
    assert result["supplementary"]["ordinary_attempted"] == 21
    assert result["supplementary"]["clarification_expected"] == 10
    assert all(row["text"] not in path.read_text() for row in rows)
    for lang in ("English", "Hindi", "Hinglish"):
        group = result["by_language"][lang]
        members = [d for d in result["reports"] if d["language"] == lang]
        assert group["requested"] == group["attempted"] == len(members) == 10
        assert group["field_accuracy"] == sum(d["fields_correct"] for d in members) / 120
        assert group["schema_validity"] == sum(d["valid"] for d in members) / 10
    run("--resume", str(path))
    assert converse.call_count == 30
    # Plain mock responses have no service receipt and cannot populate Analytics.
    with pytest.raises(ValueError):
        export_ai_metrics.aggregate(result)
    for detail in result["reports"]:
        detail.update(service_response=True, diagnostic="sensitive", raw="private")
    result["summary"]["unexpected"] = "private"
    payload = export_ai_metrics.aggregate(result)
    assert set(payload) == {"Overall", "Hindi", "English", "Hinglish"}
    assert payload["Overall"]["failed"] == summary["failed"]
    assert payload["Overall"]["semantic_accuracy"] == result["supplementary"]["semantic_accuracy"]
    assert payload["Hindi"]["ordinary_attempted"] == 7
    legacy = export_ai_metrics.aggregate({**result, "pipeline": "7.2"})
    assert "semantic_accuracy" not in legacy["Overall"]
    assert legacy["Overall"]["schema_validity"] == summary["schema_validity"]
    assert "sensitive" not in json.dumps(payload) and "private" not in json.dumps(payload)
    result["status"] = "stopped"
    with pytest.raises(ValueError):
        export_ai_metrics.aggregate(result)


def test_real_adapter_retry_budget_and_partial_usage(offline):
    run, converse, pause = offline
    converse.side_effect = [
        ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse"),
        EndpointConnectionError(endpoint_url="private"),
        response({"language": "English", "landmark": "bus station"}),
        ClientError({"Error": {"Code": "ExpiredTokenException"}}, "Converse"),
    ]
    code, path, result = run("--delay", "30")
    assert code and result["status"] == "stopped"
    assert [c.args[0] for c in pause.call_args_list] == [30, 60, 30]
    assert "private" not in path.read_text()
    summary = result["summary"]
    assert summary["validated"] == summary["failed"] == summary["skipped"] == 1
    assert summary["attempted"] == 2 and summary["model_invocations"] == 4
    assert summary["input_tokens"] == 8 and summary["input_tokens_attempts"] == 1
    assert result["by_language"]["Hinglish"]["schema_validity"] is None
    assert result["by_language"]["Hinglish"]["skipped"] == 1
    assert result["by_language"]["Hindi"]["schema_validity"] == 0
    with pytest.raises(SystemExit):
        run("--resume", str(path), "--retries", "0")
    assert converse.call_count == 4


def test_interrupt_during_dispatch_does_not_reissue(offline):
    run, converse, _ = offline
    converse.side_effect = [KeyboardInterrupt(), response({"language": "Hindi"})]
    code, path, result = run("--limit", "2")
    assert code == 130 and result["summary"]["unknown_attempts"] == 1
    assert result["reports"][0]["error"] == "outcome_unknown"
    _, _, resumed = run("--resume", str(path))
    assert [d["id"] for d in resumed["reports"]] == [1, 11]
    assert resumed["summary"]["model_invocations"] == 1
    assert resumed["summary"]["unknown_attempts"] == 1
    assert converse.call_count == 2
    assert (
        converse.call_args_list[0].kwargs["messages"]
        != converse.call_args_list[1].kwargs["messages"]
    )


def test_setup_failure_does_not_count_as_converse(offline, monkeypatch):
    run, converse, _ = offline
    monkeypatch.setattr(bedrock, "runtime", Mock(side_effect=NoCredentialsError()))
    _, path, result = run("--limit", "1")
    assert result["status"] == "stopped" and not converse.called
    assert result["summary"]["model_invocations"] == 0
    assert result["reports"][0]["error"] == "authentication_failed"
    assert run("--resume", str(path))[2]["status"] == "stopped"
    assert not converse.called


def test_nearest_rank_includes_failed_latencies():
    rows = dataset()
    result = evaluate(
        rows, [Inference("mock", error="invalid_extraction", latency_ms=i) for i in range(1, 31)]
    )
    assert result["summary"]["mean_latency_ms"] == 15.5
    assert result["summary"]["p95_latency_ms"] == 29
    assert result["summary"]["vulnerability_recall"] == 0
    assert result["summary"]["vulnerability_precision"] is None
    assert result["summary"]["missing_information_accuracy"] == 0


def test_correction_shares_checkpoint_and_retry_budget(offline):
    run, converse, pause = offline
    bad = response({"language": "English", "landmark": "private invented landmark"})
    converse.side_effect = [bad, bad]
    _, path, result = run("--limit", "1", "--correct", "--retries", "2")
    assert converse.call_count == result["summary"]["model_invocations"] == 2
    assert result["summary"]["input_tokens"] == 16 and result["summary"]["output_tokens"] == 6
    assert result["reports"][0]["retry_diagnostics"] == "landmark:unsupported evidence"
    assert "private invented" not in path.read_text()
    pause.assert_called_once_with(20)
    run("--resume", str(path))
    assert converse.call_count == 2


def test_timeout_profiles_and_diagnostics(runner, monkeypatch):
    run, _, _ = runner
    session = Mock()
    monkeypatch.setattr(bedrock.boto3, "Session", session)
    monkeypatch.setattr(evaluate_ai, "invoke", bedrock.invoke)
    bedrock.runtime(evaluate_ai.Settings(_env_file=None))
    client = session.return_value.client
    config = client.call_args.kwargs["config"]
    assert (config.connect_timeout, config.read_timeout) == (2, 11)
    client.return_value.converse.side_effect = [
        ConnectTimeoutError(endpoint_url="private"),
        ReadTimeoutError(endpoint_url="private"),
        ClientError({"Error": {"Code": "ModelTimeoutException"}}, "Converse"),
        response({"language": "Hindi", "group": "दो बुजुर्ग"}),
    ]
    _, path, result = run("--limit", "2", "--retries", "1")
    for call in client.call_args_list[1:]:
        config = call.kwargs["config"]
        assert (config.connect_timeout, config.read_timeout) == (10, 30)
        assert config.retries["total_max_attempts"] == 1
    first, second = result["reports"]
    assert first["diagnostic"] == "read_timeout" and "connect_timeout" in first["retry_diagnostics"]
    assert "model_timeout" in second["retry_diagnostics"] and second["valid"]
    assert result["status"] == "complete" and result["summary"]["failed"] == 1
    assert result["summary"]["model_invocations"] == 4 and "private" not in path.read_text()


def test_consecutive_timeouts_and_legacy_resume(runner):
    run, fake, _ = runner
    timeout = Inference("bedrock", error="timeout")
    fake.side_effect = [timeout, timeout, KeyboardInterrupt()]
    _, path, partial = run("--limit", "8", "--retries", "1")
    partial.pop("timeout_policy")
    partial["status"] = "stopped"
    path.write_text(json.dumps(partial))
    fake.side_effect = [timeout, timeout, good(evaluate_ai.dataset()[2]), *([timeout] * 6)]
    _, _, result = run("--resume", str(path))
    assert result["reports"][:1] == partial["reports"]
    assert result["timeout_policy"]["from_report_index"] == 1
    assert result["status"] == "stopped" and result["summary"]["attempted"] == 6
    assert result["summary"]["failed"] == 5 and result["summary"]["model_invocations"] == 11
    fake.side_effect = [Inference("bedrock", error="access_denied")]
    _, _, stopped = run("--resume", str(path))
    assert stopped["summary"]["attempted"] == 7 and stopped["status"] == "stopped"


def test_checkpoint_lock_retries_only_rename(runner, monkeypatch):
    run, fake, pause = runner
    fake.return_value = good(evaluate_ai.dataset()[0])
    replace = evaluate_ai.Path.replace
    blocked = False

    def locked_once(temp, target):
        nonlocal blocked
        if fake.called and not blocked:
            blocked = True
            raise PermissionError
        return replace(temp, target)

    monkeypatch.setattr(evaluate_ai.Path, "replace", locked_once)
    code, _, result = run("--limit", "1")
    assert code == 0 and fake.call_count == result["summary"]["model_invocations"] == 1
    pause.assert_called_once_with(0.1)

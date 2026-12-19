"""Evaluate isolated synthetic reports against genuine Converse output only."""

import argparse
import csv
import json
import os
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import mean
from time import monotonic, sleep
from typing import get_args

from backend.app.config import Settings
from backend.app.models import now
from backend.app.reporting.bedrock import (
    INFERENCE_CONFIG,
    SYSTEM,
    Inference,
    correction_for,
    invoke,
    tool_config,
    validate_output,
)
from backend.app.reporting.contracts import Facts, Language, missing
from backend.app.reporting.outcomes import outcome
from scripts.semantic_metrics import EXPECTED, LABELS, breakdown

DATA = Path(__file__).resolve().parents[1] / "data"


def dataset():
    rows = [
        json.loads(line)
        for line in (DATA / "synthetic_reports.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    if len(rows) != 30 or {r["id"] for r in rows} != LABELS.keys():
        raise ValueError("Expected 30 distinct synthetic reports")
    for row in rows:
        if row["source"] != "SIMULATED":
            raise ValueError("Only synthetic data allowed")
        Facts.model_validate(row["expected"])
    # First three calls cover all three languages.
    return sorted(rows, key=lambda row: (row["id"] - 1) % 10)


def ratio(a, b):
    return a / b if b else None


def values(value):
    if value is None:
        return set()
    return set(value) if isinstance(value, list) else {value}


def evaluate(rows: list[dict], calls: list[Inference]) -> dict:
    details = []
    for row, call in zip(rows, calls, strict=True):
        gold = Facts.model_validate(row["expected"])
        pred = None
        diagnostic = call.diagnostic
        if not call.error:
            try:
                pred = validate_output(call.content, row["text"])
            except (TypeError, ValueError, RecursionError):
                diagnostic = diagnostic or "invalid output"
        expected = set(gold.vulnerability_factors or [])
        predicted = set(pred.vulnerability_factors or []) if pred else set()
        claims = unsupported = 0
        correct = 0
        if pred:
            for key in Facts.model_fields:
                actual = values(getattr(pred, key))
                target = values(getattr(gold, key))
                claims += len(actual)
                unsupported += len(actual - target)
                correct += actual == target
        error = call.error or (None if pred else "invalid_extraction")
        details.append(
            {
                "id": row["id"],
                "language": gold.original_language,
                "valid": pred is not None,
                "semantic_outcome": outcome(pred, error, diagnostic),
                "expected_outcome": EXPECTED[LABELS[row["id"]]],
                "mismatched_fields": ",".join(
                    key
                    for key in Facts.model_fields
                    if pred and values(getattr(pred, key)) != values(getattr(gold, key))
                ),
                "diagnostic": diagnostic,
                "validation_field": call.validation_field,
                "span_keys": call.span_keys,
                "tp": len(expected & predicted),
                "fp": len(predicted - expected),
                "fn": len(expected - predicted),
                "claims": claims,
                "unsupported": unsupported,
                "stop_reason": call.stop_reason,
                "attempts": call.attempts,
                "service_response": call.service_response,
                "error": error,
                "people_correct": bool(pred and pred.people_count == gold.people_count),
                "children_correct": bool(pred and pred.children_count == gold.children_count),
                "fields_correct": correct,
                "missing_correct": bool(
                    pred and set(missing(pred, None)) == set(row["missing_fields"])
                ),
                "latency_ms": call.latency_ms,
                "input_tokens": call.input_tokens,
                "output_tokens": call.output_tokens,
            }
        )
    return summarize(details, rows)


def summarize(details, rows):
    requested = Counter(row["expected"]["original_language"] for row in rows)
    return {
        "summary": metrics(details, len(rows)),
        "by_language": {
            lang: metrics([d for d in details if d["language"] == lang], requested[lang])
            for lang in get_args(Language.__value__)
        },
        "reports": details,
    }


def metrics(details, requested):
    n = len(details)
    times = sorted(d["latency_ms"] for d in details if d["latency_ms"] is not None)

    def total(key):
        return sum(item[key] for item in details)

    tp, fp, fn = total("tp"), total("fp"), total("fn")
    summary = {
        "requested": requested,
        "skipped": requested - n,
        "validated": total("valid"),
        "requests": total("attempts"),
        "model_invocations": total("attempts"),
        "unknown_attempts": sum(d.get("unknown_attempts", 0) for d in details),
        "failed": n - total("valid"),
        "attempted": n,
        "schema_validity": ratio(total("valid"), n),
        "people_count_accuracy": ratio(total("people_correct"), n),
        "children_count_accuracy": ratio(total("children_correct"), n),
        "field_accuracy": ratio(total("fields_correct"), n * len(Facts.model_fields)),
        "vulnerability_precision": ratio(tp, tp + fp),
        "vulnerability_recall": ratio(tp, tp + fn),
        "vulnerability_f1": ratio(2 * tp, 2 * tp + fp + fn),
        "missing_information_accuracy": ratio(total("missing_correct"), n),
        "unsupported_generation_rate": ratio(total("unsupported"), total("claims")),
        "timed_reports": len(times),
        "mean_latency_ms": mean(times) if times else None,
        "p95_latency_ms": times[ceil(0.95 * len(times)) - 1] if times else None,
    }
    for key in ("input_tokens", "output_tokens"):
        counts = [item[key] for item in details if item[key] is not None]
        summary[key] = sum(counts) if counts else None
        summary[key + "_reported"] = len(counts)
        summary[key + "_attempts"] = sum(
            d.get(key + "_attempts", int(d[key] is not None)) for d in details
        )
    return summary


EVALUATION_TIMEOUTS = (10, 30)
ATTEMPT_SECONDS = sum(EVALUATION_TIMEOUTS)
TIMEOUT_LIMIT = 3
TRANSIENT = {"throttled", "timeout", "service_unavailable"}
SYSTEMIC = (TRANSIENT - {"timeout"}) | {
    "access_denied",
    "authentication_failed",
    "model_unavailable",
    "incompatible_model",
    "bedrock_unavailable",
    "bedrock_error",
    "quota_exceeded",
}


def scored(row, history, *, unknown=False):
    # A dispatch without a durable response must never be replayed automatically.
    final = Inference("bedrock", error="outcome_unknown", attempts=0) if unknown else history[-1]
    detail = evaluate([row], [final])["reports"][0]
    detail["attempts"] = sum(c.attempts for c in history)
    detail["unknown_attempts"] = int(unknown)
    retries = history if unknown else history[:-1]
    detail["retry_errors"] = ",".join(c.error for c in retries)
    detail["retry_diagnostics"] = ";".join(
        f"{c.validation_field or 'output'}:{c.diagnostic or c.error}" for c in retries
    )
    for field in ("input_tokens", "output_tokens", "latency_ms"):
        reported = [getattr(c, field) for c in history if getattr(c, field) is not None]
        detail[field] = sum(reported) if reported else None
        if field != "latency_ms":
            detail[field + "_attempts"] = len(reported)
    if unknown:
        detail["latency_ms"] = None
    return detail


def run_report(row, settings, delay, retries, checkpoint, correct=False):
    history = []
    feedback = ""
    # Allow two 40s calls plus a 30s delay, or three calls plus 30s/60s backoff.
    deadline = monotonic() + (220 if retries == 2 else 120)

    def before_call():
        checkpoint(scored(row, history, unknown=True))

    for index in range(retries + 1):
        if index:
            wait = delay * 2 ** (index - 1)
            if monotonic() + wait + ATTEMPT_SECONDS > deadline:
                break
            sleep(wait)
            if monotonic() + ATTEMPT_SECONDS > deadline:
                break
        call = invoke(
            row["text"],
            settings,
            before_call=before_call,
            correction=feedback,
            timeouts=EVALUATION_TIMEOUTS,
        )
        history.append(call)
        detail = scored(row, history)
        if feedback or index == retries:
            break
        feedback = correction_for(call) if correct else ""
        if not feedback and call.error not in TRANSIENT:
            break
        checkpoint(detail)
    return detail


@contextmanager
def evaluation_lock(folder, parser):
    # OS locks are released on process exit, including after a crash.
    with (folder / ".runner.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            parser.error("Cannot lock evaluations. Check for another active runner.")
        yield


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def replace_checkpoint(temp: Path, target: Path):
    # A Windows reader may briefly block atomic replacement. Retry only the rename.
    for pause in (0.1, 0.2, 0.4, 0.8):
        try:
            return temp.replace(target)
        except PermissionError:
            sleep(pause)
    return temp.replace(target)


def save(path, metadata, details, status, rows):
    result = summarize(details, rows)
    result["supplementary"] = breakdown(details, semantic=True)
    result.update(metadata, status=status, evaluated_at=now().isoformat())
    # JSON is the authoritative checkpoint. CSV can be regenerated on resume.
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(result, indent=2), encoding="utf-8")
    replace_checkpoint(temp, path)
    if details:
        temp = path.with_suffix(".csv.tmp")
        with temp.open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(details[0]))
            writer.writeheader()
            writer.writerows(details)
        replace_checkpoint(temp, path.with_suffix(".csv"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", required=True, help="Authorize paid model evaluation"
    )
    parser.add_argument("--limit", type=int, choices=range(1, 31))
    parser.add_argument("--delay", type=float, help="Minimum seconds between requests")
    parser.add_argument(
        "--retries",
        type=int,
        choices=range(3),
        help="Total extra attempts per report, including corrections",
    )
    parser.add_argument(
        "--correct",
        action="store_true",
        default=None,
        help="Allow one output correction within the retry budget",
    )
    parser.add_argument("--resume", type=Path, help="JSON checkpoint or printed path prefix")
    args = parser.parse_args()
    if args.delay is not None and not 0 <= args.delay <= 3600:
        parser.error("Delay must be between 0 and 3600 seconds")
    folder = DATA / "evaluations"
    folder.mkdir(exist_ok=True)
    with evaluation_lock(folder, parser):
        return run(args, parser, folder)


def run(args, parser, folder):
    settings = Settings()
    previous = {}
    if args.resume:
        path = args.resume.with_suffix(".json").resolve()
        if path.parent != folder.resolve() or not path.is_file():
            parser.error("Select an existing JSON checkpoint in data/evaluations")
        previous = json.loads(path.read_text(encoding="utf-8"))
    else:
        path = folder / now().strftime("%Y%m%dT%H%M%S%fZ.json")
    limit = args.limit or previous.get("requested", 3)
    if type(limit) is not int or not 1 <= limit <= 30:
        parser.error("Invalid checkpoint limit")
    rows = dataset()[:limit]
    retries = args.retries if args.retries is not None else previous.get("retries", 2)
    interval = args.delay if args.delay is not None else previous.get("delay_seconds", 0)
    if type(retries) is not int or retries not in range(3) or not 0 <= interval <= 3600:
        parser.error("Invalid checkpoint retry or delay settings")
    delay = max(interval, 60 / settings.bedrock_calls_per_minute)
    correct = args.correct if args.correct is not None else previous.get("correction", False)
    if type(correct) is not bool or (correct and retries == 0):
        parser.error("Correction requires a nonzero retry budget")
    metadata = {
        "provider": "bedrock",
        "model_id": settings.bedrock_model_id,
        "region": settings.aws_region,
        "requested": limit,
        "source": "SIMULATED",
        "version": 3,
        "dataset_sha256": fingerprint(rows),
        "prompt_sha256": fingerprint([SYSTEM, tool_config()]),
        "inference_config": INFERENCE_CONFIG,
        "delay_seconds": delay,
        "calls_per_minute": settings.bedrock_calls_per_minute,
        "retries": retries,
        "correction": correct,
        "pipeline": "7.3",
        "labels_sha256": fingerprint([LABELS, EXPECTED]),
        "max_invocations": limit * (1 + retries),
    }
    details = previous.get("reports", [])
    if args.resume and (
        any(previous.get(k) != v for k, v in metadata.items())
        or "reports" not in previous
        or previous.get("summary", {}).get("attempted") != len(details)
        or [d["id"] for d in details] != [r["id"] for r in rows[: len(details)]]
    ):
        parser.error("Incompatible checkpoint. Check version, configuration, dataset and limit.")
    print(f"Checkpoint: {path}", flush=True)
    print(f"Maximum Converse calls including retries: {metadata['max_invocations']}", flush=True)
    print(
        f"Remaining reports: {limit - len(details)}. At most {(limit - len(details)) * (1 + retries)} more calls.",
        flush=True,
    )
    if len(details) == limit and previous["status"] in {"complete", "stopped"}:
        print(previous["status"], json.dumps(previous["summary"]))
        print("By language", json.dumps(previous["by_language"]))
        return int(any(not item["valid"] for item in details))
    # Phase 7.3 checkpoints have no network policy. Keep their rows unchanged.
    metadata["timeout_policy"] = {
        "connect_seconds": EVALUATION_TIMEOUTS[0],
        "read_seconds": EVALUATION_TIMEOUTS[1],
        "consecutive_reports": TIMEOUT_LIMIT,
        "from_report_index": previous.get("timeout_policy", {}).get(
            "from_report_index", len(details)
        ),
    }
    status = "complete" if len(details) == limit else "running"
    save(path, metadata, details, status, rows)
    pending = None

    def checkpoint(item):
        nonlocal pending
        pending = item
        save(path, metadata, [*details, item], "running", rows)

    try:
        for row in rows[len(details) :]:
            if details:
                sleep(delay)
            item = run_report(row, settings, delay, retries, checkpoint, correct)
            details.append(item)
            pending = None
            timeout_streak = len(details) >= TIMEOUT_LIMIT and all(
                d["error"] == "timeout" for d in details[-TIMEOUT_LIMIT:]
            )
            stop = item["error"] in SYSTEMIC or (timeout_streak and len(details) < limit)
            status = "stopped" if stop else ("complete" if len(details) == limit else "running")
            save(path, metadata, details, status, rows)
            status_label = item["error"] or "valid"
            print(
                f"[{len(details)}/{limit}] report {row['id']} {status_label} {item['semantic_outcome']} "
                f"{item['validation_field'] or ''} {item['diagnostic'] or ''} attempts={item['attempts']}",
                flush=True,
            )
            if stop:
                if timeout_streak:
                    print("Stopped after three consecutive reports ended in timeout.", flush=True)
                break
    except KeyboardInterrupt:
        if pending and (not details or details[-1]["id"] != pending["id"]):
            details.append(pending)
        status = "interrupted"
    result = save(path, metadata, details, status, rows)
    print(status, json.dumps(result["summary"]))
    print("Supplementary", json.dumps(result["supplementary"]))
    print("By language", json.dumps(result["by_language"]))
    if status == "interrupted":
        return 130
    return int(status != "complete" or any(not item["valid"] for item in details))


if __name__ == "__main__":
    raise SystemExit(main())

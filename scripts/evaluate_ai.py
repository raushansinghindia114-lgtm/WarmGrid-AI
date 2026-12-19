"""Evaluate isolated synthetic reports against genuine Converse output only."""

import argparse
import csv
import json
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import mean
from time import sleep

from backend.app.config import Settings
from backend.app.models import now
from backend.app.reporting.bedrock import Inference, invoke, validate_output
from backend.app.reporting.contracts import Facts, missing

DATA = Path(__file__).resolve().parents[1] / "data"


def dataset():
    rows = [
        json.loads(line)
        for line in (DATA / "synthetic_reports.jsonl").read_text(encoding="utf-8").splitlines()
    ]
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
            except (TypeError, ValueError):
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
        details.append(
            {
                "id": row["id"],
                "language": gold.original_language,
                "valid": pred is not None,
                "diagnostic": diagnostic,
                "span_keys": call.span_keys,
                "tp": len(expected & predicted),
                "fp": len(predicted - expected),
                "fn": len(expected - predicted),
                "claims": claims,
                "unsupported": unsupported,
                "stop_reason": call.stop_reason,
                "attempts": call.attempts,
                "error": call.error or (None if pred else "invalid_extraction"),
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
    return summarize(details)


def summarize(details):
    n = len(details)
    times = sorted(d["latency_ms"] for d in details if d["latency_ms"] is not None)

    def total(key):
        return sum(item[key] for item in details)

    tp, fp, fn = total("tp"), total("fp"), total("fn")
    summary = {
        "requests": total("attempts"),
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
        "mean_latency_ms": mean(times) if times else None,
        "p95_latency_ms": times[ceil(0.95 * len(times)) - 1] if times else None,
    }
    for key in ("input_tokens", "output_tokens"):
        counts = [item[key] for item in details if item[key] is not None]
        summary[key] = sum(counts) if counts else None
        summary[key + "_reported"] = len(counts)
    return {"summary": summary, "reports": details}


# Failed extractions count as completed reports. Retry only transient service failures.
TRANSIENT = {"throttled", "timeout", "service_unavailable"}
SYSTEMIC = TRANSIENT | {
    "access_denied",
    "authentication_failed",
    "model_unavailable",
    "incompatible_model",
    "bedrock_unavailable",
    "bedrock_error",
    "quota_exceeded",
}


def run_report(row, settings, delay, retries):
    history = []
    for index in range(retries + 1):
        if index:
            sleep(delay * 2 ** (index - 1))
        call = invoke(row["text"], settings)
        history.append(call)
        if call.error not in TRANSIENT:
            break
    detail = evaluate([row], [call])["reports"][0]
    detail["attempts"] = sum(c.attempts for c in history)
    detail["retry_errors"] = ",".join(c.error for c in history[:-1])
    for field in ("input_tokens", "output_tokens", "latency_ms"):
        reported = [getattr(c, field) for c in history if getattr(c, field) is not None]
        detail[field] = sum(reported) if reported else None
    return detail


def save(path, metadata, details, status):
    result = summarize(details)
    result.update(metadata, status=status, evaluated_at=now().isoformat())
    # JSON is the authoritative checkpoint. CSV can be regenerated on resume.
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(result, indent=2), encoding="utf-8")
    temp.replace(path)
    if details:
        temp = path.with_suffix(".csv.tmp")
        with temp.open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(details[0]))
            writer.writeheader()
            writer.writerows(details)
        temp.replace(path.with_suffix(".csv"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", required=True, help="Authorize paid model evaluation"
    )
    parser.add_argument("--limit", type=int, choices=range(1, 31))
    parser.add_argument("--delay", type=float, default=0, help="Minimum seconds between requests")
    parser.add_argument(
        "--retries",
        type=int,
        choices=range(3),
        default=2,
        help="Extra transient attempts per report",
    )
    parser.add_argument("--resume", type=Path, help="JSON checkpoint or printed path prefix")
    args = parser.parse_args()
    if not 0 <= args.delay <= 3600:
        parser.error("Delay must be between 0 and 3600 seconds")
    settings = Settings()
    delay = max(args.delay, 60 / settings.bedrock_calls_per_minute)
    folder = DATA / "evaluations"
    folder.mkdir(exist_ok=True)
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
    metadata = {
        "provider": "bedrock",
        "model_id": settings.bedrock_model_id,
        "region": settings.aws_region,
        "requested": limit,
        "source": "SIMULATED",
        "version": 2,
        "dataset_sha256": sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
    }
    details = previous.get("reports", [])
    if args.resume and (
        any(previous.get(k) != v for k, v in metadata.items())
        or [d["id"] for d in details] != [r["id"] for r in rows[: len(details)]]
    ):
        parser.error("Incompatible checkpoint. Check version, model, region, dataset and limit.")
    print(f"Checkpoint: {path}", flush=True)
    if len(details) == limit:
        print(previous["status"], json.dumps(previous["summary"]))
        return int(any(not item["valid"] for item in details))
    status = "running"
    save(path, metadata, details, status)
    try:
        for row in rows[len(details) :]:
            if details:
                sleep(delay)
            item = run_report(row, settings, delay, args.retries)
            details.append(item)
            stop = item["error"] in SYSTEMIC
            status = "stopped" if stop else ("complete" if len(details) == limit else "running")
            save(path, metadata, details, status)
            outcome = item["error"] or "valid"
            print(
                f"[{len(details)}/{limit}] report {row['id']} {outcome} "
                f"{item['diagnostic'] or ''} attempts={item['attempts']}",
                flush=True,
            )
            if stop:
                break
    except KeyboardInterrupt:
        status = "interrupted"
    result = save(path, metadata, details, status)
    print(status, json.dumps(result["summary"]))
    if status == "interrupted":
        return 130
    return int(status != "complete" or any(not item["valid"] for item in details))


if __name__ == "__main__":
    raise SystemExit(main())

"""Evaluate isolated synthetic reports against genuine Converse output only."""

import argparse
import csv
import json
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
    tp = fp = fn = unsupported = claims = 0
    details = []
    for row, call in zip(rows, calls, strict=True):
        gold = Facts.model_validate(row["expected"])
        pred = None
        if not call.error:
            try:
                pred = validate_output(call.content, row["text"])
            except (TypeError, ValueError):
                pass
        expected = set(gold.vulnerability_factors or [])
        predicted = set(pred.vulnerability_factors or []) if pred else set()
        tp += len(expected & predicted)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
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
                "diagnostic": call.diagnostic,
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
    n = len(details)
    times = sorted(c.latency_ms for c in calls if c.latency_ms is not None)

    def total(key):
        return sum(item[key] for item in details)

    summary = {
        "attempted": n,
        "schema_validity": ratio(total("valid"), n),
        "people_count_accuracy": ratio(total("people_correct"), n),
        "children_count_accuracy": ratio(total("children_correct"), n),
        "field_accuracy": ratio(total("fields_correct"), n * len(Facts.model_fields)),
        "vulnerability_precision": ratio(tp, tp + fp),
        "vulnerability_recall": ratio(tp, tp + fn),
        "vulnerability_f1": ratio(2 * tp, 2 * tp + fp + fn),
        "missing_information_accuracy": ratio(total("missing_correct"), n),
        "unsupported_generation_rate": ratio(unsupported, claims),
        "mean_latency_ms": mean(times) if times else None,
        "p95_latency_ms": times[ceil(0.95 * len(times)) - 1] if times else None,
    }
    for key in ("input_tokens", "output_tokens"):
        counts = [item[key] for item in details if item[key] is not None]
        summary[key] = sum(counts) if counts else None
        summary[key + "_reported"] = len(counts)
    return {"summary": summary, "reports": details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", required=True, help="Authorize paid model evaluation"
    )
    parser.add_argument("--limit", type=int, default=3, choices=range(1, 31))
    args = parser.parse_args()
    settings = Settings()
    rows = dataset()[: args.limit]
    calls = []
    for row in rows:
        if calls:
            sleep(60 / settings.bedrock_calls_per_minute)
        call = invoke(row["text"], settings)
        calls.append(call)
        if call.error and call.error != "unexpected_output":
            break
    result = evaluate(rows[: len(calls)], calls)
    result.update(
        provider="bedrock",
        model_id=settings.bedrock_model_id,
        region=settings.aws_region,
        requested=args.limit,
        source="SIMULATED",
        evaluated_at=now().isoformat(),
    )
    folder = DATA / "evaluations"
    folder.mkdir(exist_ok=True)
    prefix = folder / now().strftime("%Y%m%dT%H%M%S%fZ")
    prefix.with_suffix(".json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    with prefix.with_suffix(".csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=list(result["reports"][0]))
        writer.writeheader()
        writer.writerows(result["reports"])
    print(json.dumps(result["summary"]))
    print(prefix)
    return int(any(not item["valid"] for item in result["reports"]))


if __name__ == "__main__":
    raise SystemExit(main())

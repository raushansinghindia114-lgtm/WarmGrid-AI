"""Offline, explicit publication of aggregate scores from a reviewed live checkpoint."""

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path

from scripts.evaluate_ai import DATA, dataset, fingerprint, summarize
from scripts.semantic_metrics import EXPECTED, LABELS, breakdown

TARGET = DATA.parent / "frontend" / "src" / "bedrock-metrics.json"


def aggregate(result):
    rows = dataset()
    details = result["reports"]
    pipeline = result.get("pipeline")
    semantic = pipeline == "7.3"
    if (
        result["version"] != 3
        or pipeline not in {None, "7.2", "7.3"}
        or (semantic and result.get("labels_sha256") != fingerprint([LABELS, EXPECTED]))
        or result["status"] != "complete"
        or result["provider"] != "bedrock"
        or result["model_id"] != "amazon.nova-micro-v1:0"
        or result["region"] != "ap-southeast-2"
        or result["source"] != "SIMULATED"
        or result["requested"] != len(rows)
        or result["dataset_sha256"] != fingerprint(rows)
        or len(details) != len(rows)
        or not any(d["service_response"] is True for d in details)
    ):
        raise ValueError("Require a complete live Sydney Nova Micro run")
    for row, detail in zip(rows, details, strict=True):
        if (
            detail["id"] != row["id"]
            or detail["language"] != row["expected"]["original_language"]
            or detail["unknown_attempts"] != 0
            or not 1 <= detail["attempts"] <= 3
            or (detail["valid"] and detail["service_response"] is not True)
        ):
            raise ValueError("Unverified or incompatible report")

    scores = summarize(details, rows)
    # Never copy arbitrary fields, model output, diagnostics or identifiers.
    output = {"Overall": scores["summary"], **scores["by_language"]}
    timestamp = datetime.fromisoformat(result["evaluated_at"])
    if timestamp.tzinfo is None:
        raise ValueError("Require an evaluation timestamp with timezone")
    for name, group in output.items():
        subset = details if name == "Overall" else [d for d in details if d["language"] == name]
        group.update(breakdown(subset, semantic=semantic))
        group["evaluated_at_ms"] = int(timestamp.astimezone(UTC).timestamp() * 1000)
        group["pipeline_minor"] = {"7.2": 2, "7.3": 3}.get(pipeline)
        if any(
            value is not None and (type(value) not in (float, int) or not math.isfinite(value))
            for value in group.values()
        ):
            raise ValueError("Invalid numeric aggregate")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    path = args.checkpoint.resolve()
    if path.parent != (DATA / "evaluations").resolve() or path.suffix != ".json":
        parser.error("Choose a reviewed JSON checkpoint under data/evaluations")
    try:
        metrics = aggregate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, TypeError, ValueError, KeyError, OverflowError):
        parser.error("Cannot export this run. Check the live checkpoint and dataset.")
    TARGET.write_text(json.dumps(metrics, indent=2, allow_nan=False), encoding="utf-8")
    print("Aggregate metrics ready for the next local frontend build.")


if __name__ == "__main__":
    main()

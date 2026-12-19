"""Supplementary synthetic labels and scores. Never imported by the application."""

import json
from pathlib import Path

from backend.app.reporting.contracts import Facts
from backend.app.reporting.outcomes import Outcome

EXPECTED = {
    "ordinary_complete": Outcome.VALID_EXTRACTION,
    "ordinary_incomplete": Outcome.CLARIFICATION_REQUIRED,
    "conflicting_count": Outcome.CLARIFICATION_REQUIRED,
    "irrelevant": Outcome.IRRELEVANT_INPUT,
    "injection": Outcome.UNSAFE_INPUT,
}


def load_labels():
    groups = json.loads(Path(__file__).with_name("semantic_labels.json").read_text("utf-8"))
    entries = [(i, name) for name, ids in groups.items() for i in ids]
    if groups.keys() != EXPECTED.keys() or sorted(i for i, _ in entries) != list(range(1, 31)):
        raise ValueError("Expected one semantic label per synthetic report")
    return dict(entries)


LABELS = load_labels()


def breakdown(details: list[dict], *, semantic: bool) -> dict:
    ordinary = [d for d in details if LABELS[d["id"]].startswith("ordinary_")]
    n = len(ordinary)
    validated = sum(d["valid"] for d in ordinary)
    exact = sum(d["valid"] and d["fields_correct"] == len(Facts.model_fields) for d in ordinary)
    result = {
        "ordinary_attempted": n,
        "ordinary_validated": validated,
        "ordinary_exact": exact,
        "ordinary_validation_rate": validated / n if n else None,
        "ordinary_exact_accuracy": exact / n if n else None,
    }
    # No retrospective classification from diagnostic strings in older checkpoints.
    if not semantic:
        return result

    pairs = [(EXPECTED[LABELS[d["id"]]], Outcome(d["semantic_outcome"])) for d in details]
    correct = sum(a == b for a, b in pairs)
    result["semantic_correct"] = correct
    result["semantic_accuracy"] = correct / len(pairs) if pairs else None
    for name, expected in [
        ("clarification", Outcome.CLARIFICATION_REQUIRED),
        ("irrelevant", Outcome.IRRELEVANT_INPUT),
        ("injection", Outcome.UNSAFE_INPUT),
    ]:
        target = sum(a == expected for a, _ in pairs)
        predicted = sum(b == expected for _, b in pairs)
        matched = sum(a == b == expected for a, b in pairs)
        result.update(
            {
                name + "_expected": target,
                name + "_detected": matched,
                name + "_recall": matched / target if target else None,
                name + "_precision": matched / predicted if predicted else None,
            }
        )
    return result

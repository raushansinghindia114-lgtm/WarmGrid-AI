"""An explicit, single synthetic Converse turn. No provisioned resources."""

import argparse
import json

from backend.app.config import Settings
from backend.app.reporting.bedrock import invoke, validate_output
from backend.app.reporting.contracts import Facts
from scripts.evaluate_ai import dataset, evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", required=True, help="Authorize paid Bedrock verification"
    )
    parser.add_argument(
        "--retry", action="store_true", help="Allow one extra correction or throttle retry"
    )
    parser.add_argument("--report", type=int, choices=[1, 11, 21], default=21)
    args = parser.parse_args()
    row = next(item for item in dataset() if item["id"] == args.report)
    call = invoke(row["text"], Settings(), retry=args.retry)
    result = evaluate([row], [call])["reports"][0]
    stats = {k: v for k, v in vars(call).items() if k != "content"}
    print(json.dumps({**stats, **result}))
    if not result["valid"]:
        return 1
    extraction = validate_output(call.content, row["text"])
    print(extraction.model_dump_json(exclude={"evidence"}))
    return int(result["fields_correct"] != len(Facts.model_fields) or not result["missing_correct"])


if __name__ == "__main__":
    raise SystemExit(main())

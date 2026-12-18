"""An explicit, single synthetic Converse turn. No provisioned resources."""

import argparse
import json

from backend.app.config import Settings
from backend.app.reporting.bedrock import invoke, validate_output
from backend.app.reporting.examples import SAMPLE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", required=True, help="Authorize paid Bedrock verification"
    )
    parser.parse_args()
    call = invoke(SAMPLE, Settings())
    content = call.content
    call.content = None
    print(json.dumps(vars(call)))
    if call.error:
        return 1
    try:
        extraction = validate_output(content, SAMPLE)
    except (ValueError, TypeError):
        print("Converse responded but extraction validation failed.")
        return 1
    ok = (
        extraction.people_count == 4
        and extraction.children_count == 2
        and extraction.adults_count == 2
        and "blankets" in (extraction.required_facilities or [])
        and bool(extraction.location_text)
    )
    print(json.dumps({"schema_valid": True, "sample_matches": ok}))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

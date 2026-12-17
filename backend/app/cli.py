"""Run from the repository root with python -m backend.app.cli init or seed."""

import argparse
import json
import sys

from botocore.exceptions import BotoCoreError, ClientError

from .config import Settings
from .database import connect, initialize
from .repository import Store
from .seed import seed


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage WarmGrid DynamoDB Local")
    parser.add_argument("command", choices=["init", "seed"])
    args = parser.parse_args()
    try:
        table = connect(Settings())
        if args.command == "init":
            initialize(table)
            print(json.dumps({"ready": table.name}))
        else:
            print(json.dumps(seed(Store(table))))
    except (BotoCoreError, ClientError, RuntimeError) as exc:
        print(f"{type(exc).__name__}: check DynamoDB Local and table schema.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

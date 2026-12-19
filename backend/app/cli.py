"""Run from the repository root with python -m backend.app.cli init or seed."""

import argparse
import json
import sys
from uuid import uuid4

from botocore.exceptions import BotoCoreError, ClientError

from .config import Settings
from .database import connect, initialize
from .models import Shelter, now
from .repository import Store
from .seed import fixtures, seed


def reset_simulation(settings: Settings) -> dict:
    """Rotate to a fresh simulation. Never truncate or mutate the previous table."""
    if settings.warmgrid_env == "production":
        raise RuntimeError("Simulation reset disabled")
    # Revalidate the loopback restriction even for copied settings.
    config = Settings.model_validate(
        {
            **settings.model_dump(),
            "dynamodb_table": f"warmgrid-simulation-{uuid4().hex}",
        }
    )
    table = connect(config)
    initialize(table)
    return {"table": table.name, **seed(Store(table), observed_at=now())}


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage WarmGrid DynamoDB Local")
    parser.add_argument(
        "command", choices=["init", "seed", "refresh-simulation", "reset-simulation"]
    )
    args = parser.parse_args()
    try:
        if args.command == "reset-simulation":
            print(json.dumps(reset_simulation(Settings())))
            return 0
        settings = Settings()
        if settings.warmgrid_env == "production":
            raise RuntimeError("Local commands disabled in production")
        table = connect(settings)
        if args.command == "init":
            initialize(table)
            print(json.dumps({"ready": table.name}))
        elif args.command == "seed":
            print(json.dumps(seed(Store(table), observed_at=now())))
        else:
            repo = Store(table).shelters
            ids = {s.id for s in fixtures() if isinstance(s, Shelter)}
            refreshed = 0
            for shelter, revision in repo.snapshots():
                if shelter.id in ids:
                    shelter.last_updated = now()
                    repo.replace(shelter, revision)
                    refreshed += 1
            print(json.dumps({"simulated_shelters_refreshed": refreshed}))
    except (BotoCoreError, ClientError, RuntimeError) as exc:
        print(
            f"{type(exc).__name__}: check DynamoDB Local and table schema.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

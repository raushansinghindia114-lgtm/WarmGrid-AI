"""Run Playwright against a uniquely seeded, disposable local database."""

import os
import subprocess
import sys
from uuid import uuid4

from backend.app.config import Settings
from backend.app.database import connect, initialize
from backend.app.models import now
from backend.app.repository import Store
from backend.app.seed import seed


def main():
    if Settings().warmgrid_env == "production":
        raise RuntimeError("Browser tests require local development.")
    name = f"warmgrid-e2e-{uuid4().hex}"
    env = dict(
        os.environ,
        WARMGRID_ENV="test",
        DYNAMODB_TABLE=name,
        AI_MODE="mock",
        WEATHER_MODE="simulated",
        AWS_REGION="ap-southeast-2",
        VITE_API_BASE_URL="/api/v1",
        WARMGRID_PYTHON=sys.executable,
    )
    table = connect(Settings(dynamodb_table=name, aws_region="ap-southeast-2"))
    initialize(table)
    try:
        seed(Store(table), observed_at=now())
        return subprocess.run(
            ["node", "node_modules/@playwright/test/cli.js", "test", *sys.argv[1:]],
            cwd="frontend",
            env=env,
            check=False,
        ).returncode
    finally:
        table.delete()


if __name__ == "__main__":
    sys.exit(main())

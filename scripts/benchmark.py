"""Run with python -m scripts.benchmark [--demo]. No database required."""

import argparse
import csv
import json
import os
import platform
from pathlib import Path
from typing import get_args

import ortools

from backend.app.config import Settings
from backend.app.engine import Metrics
from backend.app.scenarios import Scenario, compare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("data/benchmarks"))
    args = parser.parse_args()
    settings = Settings(
        _env_file=None,
        solver_seed=42,
        solver_workers=1,
        solver_deterministic=True,
        solver_timeout_seconds=2,
        max_distance_km=20,
        max_age_hours=24,
    )
    if args.demo:
        print(compare("adversarial", 2, settings).model_dump_json(indent=2))
        return
    meta = {
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "os": platform.platform(),
        "python": platform.python_version(),
        "ortools": ortools.__version__,
        "seed": settings.solver_seed,
        "workers": 1,
        "timeout_s": settings.solver_timeout_seconds,
        "max_distance_km": settings.max_distance_km,
        "data_source": "SIMULATED",
    }
    rows = []
    for count in (50, 100, 500, 1000):
        for scenario in get_args(Scenario.__value__):
            result = compare(scenario, count, settings)
            for run in (result.greedy, result.optimized):
                rows.append(
                    {
                        "scenario": scenario,
                        "strategy": run.strategy,
                        **run.model_dump(include=set(Metrics.model_fields)),
                    }
                )
            print(
                scenario,
                count,
                result.greedy.allocated_people,
                result.optimized.allocated_people,
                result.optimized.solver_status,
                flush=True,
            )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "results.json").write_text(
        json.dumps({"config": meta, "results": rows}, indent=2) + "\n", encoding="utf-8"
    )
    with (args.output / "results.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()

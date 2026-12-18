"""Isolated, simulated workloads. Does not open a database connection."""

from datetime import timedelta
from random import Random
from typing import Literal
from uuid import UUID

from .config import Settings
from .eligibility import _arc
from .engine import Plan, plan
from .models import AssistanceRequest, Model, Priority, Shelter
from .seed import EPOCH

type Scenario = Literal[
    "normal",
    "high_demand",
    "limited_capacity",
    "accessibility",
    "large_families",
    "uneven",
    "adversarial",
]


class Comparison(Model):
    data_source: Literal["SIMULATED"] = "SIMULATED"
    scenario: str
    greedy: Plan
    optimized: Plan


def adversarial(count: int = 2):
    """Repeat independent A/B pairs, isolated by a mandatory service area."""
    requests, shelters = [], []
    for k in range(count // 2):
        for offset, beds in enumerate((4, 2)):
            i = 2 * k + offset
            tag = [f"area-{k}"]
            shelters.append(
                Shelter(
                    id=UUID(int=10001 + i),
                    name=f"Shelter {'AB'[offset]} {k + 1}",
                    address="Simulated",
                    latitude=28.6,
                    longitude=77.2 + 0.02 * offset,
                    total_capacity=beds,
                    available_capacity=beds,
                    facilities=tag,
                    last_updated=EPOCH,
                )
            )
            t = EPOCH - timedelta(minutes=count - i)
            requests.append(
                AssistanceRequest(
                    id=UUID(int=i + 1),
                    description=f"Group {i + 1}",
                    status="REVIEWED",
                    priority="MEDIUM",
                    people_count=2 if not offset else 4,
                    latitude=28.6,
                    longitude=77.201,
                    required_facilities=tag,
                    created_at=t,
                    updated_at=t,
                )
            )
    return requests, shelters


def workload(scenario: Scenario, count: int, seed: int):
    if scenario == "adversarial":
        return adversarial(count)
    rng = Random(seed)
    requests, shelters = [], []
    n = 12
    spread = 0.03 if scenario == "uneven" else 0.18
    for i in range(count):
        created = EPOCH - timedelta(minutes=count - i)
        requests.append(
            AssistanceRequest(
                id=UUID(int=i + 1),
                description="Simulated",
                priority=rng.choice(list(Priority)),
                status="REVIEWED",
                people_count=rng.randint(5, 10)
                if scenario == "large_families"
                else rng.randint(1, 5),
                latitude=28.63 + rng.uniform(-spread, spread),
                longitude=77.18 + rng.uniform(-spread, spread),
                required_accessibility=["step-free"]
                if scenario == "accessibility" and i % 2
                else [],
                created_at=created,
                updated_at=created,
            )
        )
    ratio = {"high_demand": 0.65, "limited_capacity": 0.35}.get(scenario, 1.1)
    beds = round(sum(r.people_count for r in requests) * ratio / n)
    for j in range(n):
        shelters.append(
            Shelter(
                id=UUID(int=10001 + j),
                name=f"Simulated {j + 1}",
                address="Demo",
                latitude=28.63 + rng.uniform(-0.18, 0.18),
                longitude=77.18 + rng.uniform(-0.18, 0.18),
                accessibility=["step-free"] if j % 3 == 0 else [],
                available_capacity=beds,
                total_capacity=beds,
                last_updated=EPOCH,
            )
        )
    return requests, shelters


def compare(scenario: Scenario, count: int, settings: Settings) -> Comparison:
    requests, shelters = workload(scenario, count, settings.solver_seed)
    _arc.cache_clear()
    baseline = plan(requests, shelters, "greedy", settings, at=EPOCH)
    _arc.cache_clear()
    return Comparison(
        scenario=scenario,
        greedy=baseline,
        optimized=plan(requests, shelters, "optimized", settings, at=EPOCH),
    )

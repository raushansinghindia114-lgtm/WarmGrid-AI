"""Deterministic teaching fixtures. All coordinates and identities are synthetic."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from random import Random
from uuid import NAMESPACE_URL, uuid5

from .errors import Duplicate
from .models import (
    Allocation,
    AssistanceRequest,
    RequestStatus,
    Shelter,
    ShelterStatus,
    Volunteer,
)
from .reporting.contracts import Facts
from .reporting.priority import assess
from .reporting.weather import Weather
from .repository import Store

# Approximate neighborhood anchors, never shelter locations.
AREAS = [
    ("Rohini", 28.72, 77.11),
    ("Narela", 28.84, 77.10),
    ("Bawana", 28.80, 77.04),
    ("Pitampura", 28.70, 77.14),
    ("Shalimar Bagh", 28.72, 77.16),
    ("Model Town", 28.71, 77.19),
    ("Burari", 28.75, 77.20),
    ("Civil Lines", 28.68, 77.22),
    ("Kashmere Gate", 28.67, 77.23),
    ("Seelampur", 28.67, 77.27),
    ("Shahdara", 28.68, 77.29),
    ("Vivek Vihar", 28.67, 77.32),
    ("Laxmi Nagar", 28.63, 77.28),
    ("Mayur Vihar", 28.61, 77.30),
    ("Daryaganj", 28.64, 77.24),
    ("Karol Bagh", 28.65, 77.19),
    ("Patel Nagar", 28.65, 77.16),
    ("Rajouri Garden", 28.65, 77.12),
    ("Paschim Vihar", 28.67, 77.09),
    ("Janakpuri", 28.62, 77.08),
    ("Dwarka", 28.58, 77.05),
    ("Najafgarh", 28.61, 76.99),
    ("Palam", 28.59, 77.09),
    ("Vasant Kunj", 28.52, 77.16),
    ("Mehrauli", 28.52, 77.18),
    ("Saket", 28.52, 77.21),
    ("Hauz Khas", 28.55, 77.21),
    ("Lajpat Nagar", 28.57, 77.24),
    ("Okhla", 28.55, 77.28),
    ("Badarpur", 28.50, 77.30),
]
EPOCH = datetime(2026, 1, 10, 12, tzinfo=UTC)


def fixture_id(kind: str, i: int):
    return uuid5(NAMESPACE_URL, f"warmgrid:simulated:v1:{kind}:{i}")


# Fictional inputs, scored by the same deterministic policy as reviewed reports.
SCENARIOS = [
    (
        "Family with children outdoors",
        ["children", "cold", "no_shelter", "no_blankets"],
    ),
    (
        "Older person seeking step-free shelter",
        ["elderly", "accessibility", "no_shelter"],
    ),
    ("Temporary overnight shelter requested", ["no_shelter"]),
    ("Group outside without warm clothing", ["cold", "no_warm_clothing", "no_shelter"]),
    (
        "Older adults without blankets outdoors",
        ["elderly", "cold", "no_blankets", "no_shelter"],
    ),
    ("Family requesting blankets", ["children", "no_blankets", "no_shelter"]),
    ("Accessible entrance needed", ["accessibility", "no_shelter"]),
    (
        "Outdoor exposure, no warm clothing or blankets",
        ["cold", "no_shelter", "no_warm_clothing", "no_blankets"],
    ),
]


def fixtures(reference: datetime = EPOCH):
    rng = Random(42)

    def position(i):
        _, lat, lon = AREAS[i % len(AREAS)]
        return {
            "latitude": round(lat + rng.uniform(-0.009, 0.009), 4),
            "longitude": round(lon + rng.uniform(-0.009, 0.009), 4),
        }

    for i, (area, _, _) in enumerate(AREAS):
        capacity = rng.choice([30, 50, 75, 100, 150, 200])
        yield Shelter(
            id=fixture_id("shelter", i),
            **position(i),
            name=f"Simulated {area} Winter Centre",
            address=f"Demo Block {i + 1}, {area}, Delhi",
            total_capacity=capacity,
            available_capacity=0 if i % 7 == 0 else rng.randint(6, capacity),
            status=ShelterStatus.CLOSED if i in (10, 20) else ShelterStatus.OPEN,
            accessibility=["step-free", "accessible toilet"] if i % 2 else ["stairs"],
            facilities=["blankets", "water"] + (["meals"] if i % 3 else ["heating"]),
            last_updated=reference,
        )
    # Keep the four oldest critical examples distinct without changing queue order.
    waits = Random(65)
    for i in range(50):
        minutes = waits.choice([5, 12, 22, 35, 60, 90, 135, 180, 240]) + waits.randrange(5)
        ts = reference - timedelta(minutes=minutes)
        description, factors = SCENARIOS[i % len(SCENARIOS)]
        facts = Facts(vulnerability_factors=factors, waiting_minutes=minutes)
        priority = assess(facts, Weather(mode="off"))["suggested_priority"]
        yield AssistanceRequest(
            id=fixture_id("request", i),
            **position(i),
            people_count=max(2 if "children" in factors or i % 8 == 4 else 1, rng.randint(1, 5)),
            description=f"Simulated · {description} near {AREAS[i % len(AREAS)][0]}",
            vulnerability_factors=factors,
            required_accessibility=["step-free"] if "accessibility" in factors else [],
            required_facilities=["blankets"] if "no_blankets" in factors else [],
            priority=priority,
            status=(
                RequestStatus.REVIEWED
                if i < 10
                else RequestStatus.UNALLOCATED
                if i < 15
                else RequestStatus.PENDING
            ),
            created_at=ts,
            updated_at=ts + timedelta(minutes=2 if i < 15 else 0),
        )
    for i in range(20):
        yield Volunteer(
            id=fixture_id("volunteer", i),
            **position(i * 7),
            name=f"Simulated volunteer {i + 1:02d}",
            availability=i % 5 != 0,
            max_assignments=2,
            active_assignments=i % 3,
        )
    # Hand-authored review examples only. No ranking or assignment algorithm.
    for i, (shelter, volunteer, distance) in enumerate(
        [(1, 1, 14.1), (3, 3, 19.3), (5, 4, 21.5), (9, 6, 15.0), (11, 7, 17.9)]
    ):
        yield Allocation(
            id=fixture_id("proposal", i),
            request_id=fixture_id("request", i),
            shelter_id=fixture_id("shelter", shelter),
            volunteer_id=fixture_id("volunteer", volunteer),
            distance_km=distance,
            created_at=reference - timedelta(seconds=30 + i * 15),
        )


def seed(store: Store, *, observed_at: datetime | None = None) -> dict:
    repositories = {
        Shelter: store.shelters,
        Volunteer: store.volunteers,
        AssistanceRequest: store.requests,
        Allocation: store.allocations,
    }
    created = Counter()
    skipped = 0
    for record in fixtures(observed_at or EPOCH):
        try:
            repositories[type(record)].create(record)
            created[type(record).__name__] += 1
        except Duplicate:
            skipped += 1
    return {"data_source": "SIMULATED", "created": dict(created), "skipped": skipped}

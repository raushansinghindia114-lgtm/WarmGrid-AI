from datetime import timedelta
from itertools import product
from math import inf, nan
from uuid import UUID

import pytest
from app.config import Settings
from app.eligibility import Reason, check_pair, haversine
from app.engine import Problem, plan
from app.models import Priority, RequestStatus
from app.scenarios import adversarial, compare
from app.seed import EPOCH


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        max_distance_km=20,
        max_age_hours=24,
        solver_timeout_seconds=3,
        solver_deterministic=True,
        solver_seed=42,
    )


def test_great_circle_distance():
    assert haversine(0, 0, 0, 0) == 0
    assert haversine(0, 0, 0, 1) == pytest.approx(111.195, abs=0.001)
    assert haversine(0, 179, 0, -179) == pytest.approx(222.39, abs=0.001)
    assert haversine(90, 0, -90, 0) == pytest.approx(20015.1, abs=0.1)


@pytest.mark.parametrize(
    "lat,lon",
    [
        (None, 1),
        (0, None),
        (91, 0),
        (-91, 0),
        (0, 181),
        (0, -181),
        (False, 0),
        (0, "123"),
        (inf, 0),
        (0, nan),
    ],
)
def test_bad_coordinates(lat, lon):
    with pytest.raises(ValueError):
        haversine(0, 0, lat, lon)


@pytest.mark.parametrize(
    "update,reason",
    [
        ({"status": "CLOSED"}, Reason.SHELTER_CLOSED),
        ({"status": "FULL", "available_capacity": 0}, Reason.INSUFFICIENT_CAPACITY),
        ({"available_capacity": 1}, Reason.INSUFFICIENT_CAPACITY),
        ({"last_updated": EPOCH - timedelta(days=2)}, Reason.STALE_DATA),
        ({"last_updated": None}, Reason.STALE_DATA),
        ({"latitude": None}, Reason.MISSING_LOCATION),
        ({"longitude": 70}, Reason.DISTANCE_EXCEEDED),
        ({"facilities": None}, Reason.MISSING_FACILITIES),
    ],
)
def test_reasons(settings, update, reason):
    requests, shelters = adversarial()
    shelter = shelters[0].model_copy(update=update)
    assert reason in check_pair(requests[0], shelter, settings, EPOCH)[1]


@pytest.mark.parametrize("strategy", ["greedy", "optimized"])
def test_filters_and_family_integrity(strategy, settings):
    requests, shelters = adversarial()
    r = requests[1]
    r.required_accessibility = ["Step-free"]
    result = plan([r], shelters, strategy, settings, at=EPOCH)
    assert not result.assignments
    assert Reason.ACCESSIBILITY_UNAVAILABLE in result.unallocated_requests[0].reasons
    shelters[0].accessibility = ["step-free"]
    result = plan([r], shelters, strategy, settings, at=EPOCH)
    assert result.assignments[0].people_count == 4
    assert result.remaining_capacities[shelters[0].id] == 0
    assert shelters[0].available_capacity == 4
    for s in shelters:
        s.available_capacity = 2
    assert plan([r], shelters, strategy, settings, at=EPOCH).allocated_people == 0


@pytest.mark.parametrize("strategy", ["greedy", "optimized"])
def test_empty_and_protected(strategy, settings):
    assert plan([], [], strategy, settings).allocated_people == 0
    requests, shelters = adversarial()
    requests[1].status = RequestStatus.PENDING
    assert plan(requests, [], strategy, settings).unallocated_requests[0].reasons == [
        Reason.NO_SHELTERS
    ]
    result = plan(requests, shelters, strategy, settings, at=EPOCH, confirmed={requests[0].id})
    assert not result.assignments
    assert [r.reasons[0] for r in result.unallocated_requests] == [
        Reason.ALREADY_ALLOCATED,
        Reason.INVALID_REQUEST_STATUS,
    ]


def test_priorities_before_people_and_people_before_distance(settings):
    requests, shelters = adversarial()
    requests[0].priority = Priority.HIGH
    for strategy in ["greedy", "optimized"]:
        assert plan(requests, shelters[:1], strategy, settings, at=EPOCH).allocated_people == 2
    requests[0].priority = Priority.MEDIUM
    requests[1].longitude += 0.04
    assert plan(requests, shelters[:1], "optimized", settings, at=EPOCH).allocated_people == 4


def test_wait_and_stable_ties(settings):
    requests, shelters = adversarial()
    requests[1].people_count = 2
    shelters[0].available_capacity = 2
    shelters[1].longitude = shelters[0].longitude
    requests[0].id = UUID(int=9)
    for strategy in ["greedy", "optimized"]:
        result = plan(requests, shelters[:1], strategy, settings, at=EPOCH)
        assert result.assignments[0].request_id == requests[0].id
        result = plan(requests[:1], shelters[::-1], strategy, settings, at=EPOCH)
        assert result.assignments[0].shelter_id == shelters[0].id
    requests[0].longitude += 0.01
    result = plan(requests, shelters[:1], "optimized", settings, at=EPOCH)
    assert result.assignments[0].request_id == requests[1].id


def test_demo(settings):
    result = compare("adversarial", 2, settings)
    assert result.greedy.allocated_people == 2
    assert result.greedy.unallocated_people == 4
    assert result.optimized.allocated_people == 6
    assert result.optimized.optimality_proven and not result.optimized.fallback_used
    assert [a.shelter_id.int for a in result.optimized.assignments] == [10002, 10001]


def test_timeout(settings):
    settings.solver_timeout_seconds = 1e-12
    result = compare("adversarial", 2, settings)
    assert result.optimized.assignments == result.greedy.assignments
    assert result.optimized.fallback_used and not result.optimized.optimality_proven
    assert result.optimized.solver_status == "UNKNOWN"


def test_unproven_solution_is_compared_to_greedy(settings, monkeypatch):
    from ortools.sat.python import cp_model

    solve = cp_model.CpSolver.solve

    def unproven(self, model):
        status = solve(self, model)
        return cp_model.FEASIBLE if status == cp_model.OPTIMAL else status

    monkeypatch.setattr(cp_model.CpSolver, "solve", unproven)
    result = compare("adversarial", 2, settings)
    assert result.optimized.allocated_people >= result.greedy.allocated_people
    assert result.optimized.solver_status == "FEASIBLE"
    assert not result.optimized.optimality_proven


def test_against_exhaustive_search(settings):
    requests, shelters = adversarial(6)
    for r in requests:
        r.required_facilities = []
    requests[2].priority = Priority.CRITICAL
    requests[3].priority = Priority.HIGH
    shelters = shelters[:3]
    p = Problem(requests, shelters, settings, EPOCH, set())
    scores = []
    for indices in product(*[[-1, *row] for row in p.edges]):
        if all(
            sum(p.requests[i].people_count for i, k in enumerate(indices) if k == j) <= c
            for j, c in enumerate(p.capacities)
        ):
            scores.append(p.score({i: k for i, k in enumerate(indices) if k >= 0}))
    result = plan(requests, shelters, "optimized", settings, at=EPOCH)
    chosen = {a.request_id: a.shelter_id for a in result.assignments}
    assert result.optimality_proven
    assert max(scores) == p.score(
        {
            i: j
            for i, r in enumerate(p.requests)
            for j, s in enumerate(p.shelters)
            if chosen.get(r.id) == s.id
        }
    )

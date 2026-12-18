"""Real DynamoDB Local only. Force two sessions to finish reading before either writes."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from app.config import Settings
from app.database import connect, initialize
from app.errors import DomainError
from app.main import app
from app.models import AssistanceRequest, Shelter
from app.proposals import PreviewInput, preview
from app.reporting.contracts import Review
from app.reporting.review import approve
from app.reporting.weather import WeatherService
from app.repository import Store
from app.reservations import Approval, Confirmation, cancel, confirm
from app.services import dashboard
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(
    os.getenv("WARMGRID_TEST_LOCAL") != "1",
    reason="set WARMGRID_TEST_LOCAL=1 for loopback DynamoDB",
)


@pytest.fixture
def local():
    settings = Settings(dynamodb_table=f"warmgrid-race-{uuid4().hex}")
    table = connect(settings)
    initialize(table)
    try:
        yield Store(table), settings
    finally:
        table.delete()


def race(settings, operation):
    barrier = Barrier(2, timeout=15)

    def worker(i):
        db = Store(connect(settings))
        write = db.commit

        def synchronized(*args):
            barrier.wait()
            write(*args)

        db.commit = synchronized
        try:
            return operation(db, i)
        except DomainError as exc:
            assert exc.status == 409
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(worker, [0, 1]))


@pytest.mark.parametrize(
    "case", ["last_bed", "same_request", "same_key", "same_proposal", "cancel"]
)
def test_transactions(local, case, shelter_data, position):
    db, settings = local
    db.shelters.create(Shelter(**(shelter_data | {"available_capacity": 1})))
    requests = [
        db.requests.create(
            AssistanceRequest(
                **position, status="REVIEWED", description="Simulation", people_count=1
            )
        )
        for _ in range(2)
    ]
    reviewer = uuid4()

    def make_body(i):
        row = requests[i if case == "last_bed" else 0]
        result = preview(db, PreviewInput(request_ids=[row.id]), settings)
        return Confirmation(
            proposal_id=result.proposal_id, reviewer_id=reviewer, human_approved=True
        )

    bodies = [make_body(0)]
    if case == "same_request":
        # A new equally close shelter wins the UUID tie. The two transactions
        # now compete only on the request, with independent shelter revisions.
        db.shelters.create(Shelter(**(shelter_data | {"id": UUID(int=1), "available_capacity": 1})))
    bodies.append(make_body(1))
    if case == "same_request":
        assert len({db.proposals.get(b.proposal_id).pairs[0].shelter_id for b in bodies}) == 2
    if case == "same_proposal":
        bodies[1] = bodies[0]
    if case == "cancel":
        allocation = confirm(db, bodies[0], "first", settings).allocations[0]
        approval = Approval(reviewer_id=reviewer, human_approved=True)
        results = race(
            settings,
            lambda session, i: cancel(session, allocation.id, approval, str(i)),
        )
    elif case == "same_key":
        results = race(settings, lambda session, i: confirm(session, bodies[0], "retry", settings))
        assert results[0] == results[1]
    else:
        results = race(settings, lambda session, i: confirm(session, bodies[i], str(i), settings))
    assert sum(r is not None for r in results) == (2 if case == "same_key" else 1)
    saved = list(db.shelters.records())
    assert all(
        row.available_capacity >= 0 and row.available_capacity + row.reserved_capacity == 1
        for row in saved
    )
    reserved = sum(row.reserved_capacity for row in saved)
    assert reserved == (0 if case == "cancel" else 1)
    assert len(list(db.allocations.records())) == 1
    summary = dashboard(db)
    assert (
        summary.total_capacity
        == summary.occupied_capacity + summary.available_capacity + summary.unavailable_capacity
    )
    assert 0 <= summary.reserved_capacity <= summary.occupied_capacity
    assert len(list(db.events.records())) == (2 if case == "cancel" else 1)
    assert sum(r.status == "ALLOCATED" for r in db.requests.records()) == reserved


def test_concurrent_subsets_do_not_restore_consumed_pairs(local, shelter_data, position):
    db, settings = local
    for _ in range(3):
        db.shelters.create(Shelter(**(shelter_data | {"available_capacity": 1})))
        db.requests.create(
            AssistanceRequest(
                **position, description="Simulation", people_count=1, status="REVIEWED"
            )
        )
    plan = preview(db, PreviewInput(strategy="greedy"), settings)
    bodies = [
        Confirmation(
            proposal_id=plan.proposal_id,
            reviewer_id=uuid4(),
            human_approved=True,
            request_ids=[assignment.request_id],
        )
        for assignment in plan.assignments
    ]
    confirm(db, bodies.pop(), "initial", settings)
    # Both transactions see PARTIALLY_CONFIRMED and touch disjoint resources.
    results = race(settings, lambda session, i: confirm(session, bodies[i], str(i), settings))
    assert results.count(None) == 1
    pending = bodies[results.index(None)]
    remaining = db.proposals.get(plan.proposal_id)
    assert [p.request_id for p in remaining.pairs] == pending.request_ids
    confirm(db, pending, "retry", settings)
    assert len(list(db.allocations.records())) == len(list(db.events.records())) == 3


def test_confirmation_after_process_restart(local, shelter_data, position):
    db, settings = local
    db.shelters.create(Shelter(**shelter_data))
    db.requests.create(
        AssistanceRequest(**position, description="Simulation", people_count=1, status="REVIEWED")
    )

    def post_in_fresh_app(action, body):
        # Exit the interpreter after every call. Only DynamoDB survives.
        script = """
import sys
from app.main import app
from fastapi.testclient import TestClient

with TestClient(app) as client:
    response = client.post('/api/v1/allocations/' + sys.argv[1], content=sys.stdin.read(),
                           headers={'Content-Type': 'application/json', 'Idempotency-Key': 'test'})
    response.raise_for_status()
    print(response.text)
"""
        result = subprocess.run(
            [sys.executable, "-c", script, action],
            check=False,
            cwd=Path(__file__).resolve().parents[1],
            env={
                **os.environ,
                "DYNAMODB_TABLE": settings.dynamodb_table,
                "DYNAMODB_ENDPOINT_URL": settings.dynamodb_endpoint_url,
            },
            input=json.dumps(body),
            capture_output=True,
            text=True,
            timeout=45,
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    proposal = post_in_fresh_app("preview", {"strategy": "greedy"})
    body = {
        "proposal_id": proposal["proposal_id"],
        "reviewer_id": str(uuid4()),
        "human_approved": True,
    }
    outcome = post_in_fresh_app("confirm", body)
    assert outcome["allocations"][0]["status"] == "APPROVED"
    assert post_in_fresh_app("confirm", body) == outcome
    assert len(list(db.allocations.records())) == len(list(db.events.records())) == 1


def test_proposal_lost_during_commit_aborts_reservation(local, shelter_data, position, monkeypatch):
    db, settings = local
    shelter = db.shelters.create(Shelter(**shelter_data))
    row = db.requests.create(
        AssistanceRequest(**position, description="Simulation", people_count=1, status="REVIEWED")
    )
    proposal = preview(db, PreviewInput(), settings)
    body = Confirmation(proposal_id=proposal.proposal_id, reviewer_id=uuid4(), human_approved=True)
    key = {"kind": "Proposal", "id": str(body.proposal_id)}
    client = db.table.meta.client
    transact = client.transact_write_items

    def clean_up_first(**kwargs):
        db.table.delete_item(Key=key)
        return transact(**kwargs)

    monkeypatch.setattr(client, "transact_write_items", clean_up_first)
    with pytest.raises(DomainError) as error:
        confirm(db, body, "cleanup", settings)
    assert error.value.status == 409
    assert "Item" not in db.table.get_item(Key=key)
    assert db.shelters.read(shelter.id)[0] == shelter
    assert db.requests.read(row.id)[0] == row
    assert db.table.scan()["Count"] == 2


@pytest.mark.parametrize("identical_key", [True, False])
def test_simultaneous_report_approval(local, position, identical_key):
    db, settings = local
    settings.weather_mode = "off"
    body = Review(
        report_id=uuid4(),
        facts={"people_count": 2, "location_text": "Demo"},
        coordinates={**position, "confirmed": True},
        priority="MEDIUM",
        citizen_confirmed=True,
        human_approved=True,
    )
    results = race(
        settings,
        lambda session, i: approve(
            body,
            "shared" if identical_key else str(i),
            session,
            settings,
            WeatherService(),
        ),
    )
    assert results.count(None) == (0 if identical_key else 1)
    if identical_key:
        assert results[0] == results[1]
    assert len(list(db.requests.records())) == len(list(db.events.records())) == 1
    assert db.table.scan()["Count"] == 3


@pytest.mark.parametrize("scenario", ["last-bed", "stale"])
def test_demo_isolated(local, scenario, monkeypatch):
    db, settings = local
    settings.warmgrid_env = "test"
    monkeypatch.setitem(app.state._state, "settings", settings)
    with TestClient(app, client=("127.0.0.1", 5000)) as client:
        path = "/api/v1/demo/transactions/" + scenario
        res = client.post(path)
        assert res.status_code == 200
        data = res.json()
        assert data["simulation_mode"]
        results = [a["result"] for a in data["attempts"]]
        if scenario == "last-bed":
            assert sorted(results) == ["APPROVED", "conflict"]
            assert data["confirmed"] == 1 and data["shelters"][0]["available_capacity"] == 0
        else:
            assert results == ["stale_proposal"] and not data["confirmed"]
            assert (
                data["revised"]["assignments"][0]["shelter_id"] != data["attempts"][0]["shelter_id"]
            )
            review = {
                "proposal_id": data["revised"]["proposal_id"],
                "action": "approve",
            }
            assert client.post(path, json=review).status_code == 422
            assert client.post(path, json={**review, "human_approved": 1}).status_code == 422
            review["human_approved"] = True
            result = client.post(path, json=review).json()
            assert result["confirmed"] == 1
            assert sum(s["available_capacity"] for s in result["shelters"]) == 0
            assert client.post(path, json=review).json() == result
            assert client.post(path, json={**review, "action": "reset"}).is_success
        assert not db.table.scan()["Items"]
        settings.warmgrid_env = "production"
        assert client.post(path).status_code == 403

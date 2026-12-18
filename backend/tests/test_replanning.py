from datetime import timedelta
from uuid import uuid4

import pytest
from app.cli import reset_simulation
from app.config import Settings
from app.errors import DomainError
from app.models import AssistanceRequest, Shelter, ShelterPatch, now
from app.proposals import PreviewInput, preview
from app.replanning import Previous, ReplanInput, replan
from app.reservations import Approval, Confirmation, cancel, confirm
from app.seed import fixtures, seed
from app.services import dashboard, edit_shelter
from pydantic import ValidationError


def balance(store):
    s = dashboard(store)
    assert s.total_capacity == s.occupied_capacity + s.available_capacity + s.unavailable_capacity
    assert 0 <= s.reserved_capacity <= s.occupied_capacity
    assert min(s.available_capacity, s.unavailable_capacity) >= 0
    return s


def test_seed_time_inventory_and_needs(store):
    reference = now()
    seed(store, observed_at=reference)
    s = balance(store)
    assert (s.occupied_capacity, s.unavailable_capacity, s.available_capacity) == (
        1716,
        57,
        1487,
    )
    rows = list(store.requests.records())
    assert all(
        reference - timedelta(hours=5) < r.created_at <= r.updated_at <= reference for r in rows
    )
    assert any(r.priority == "CRITICAL" for r in rows)
    assert all(r.vulnerability_factors for r in rows if r.priority == "CRITICAL")
    assert list(fixtures(reference)) == list(fixtures(reference))
    assert all(
        a.created_at >= store.requests.read(a.request_id)[0].updated_at
        for a in store.allocations.records()
    )


def test_reset_guard(monkeypatch):
    monkeypatch.setattr("app.cli.connect", lambda _: pytest.fail("must refuse before connecting"))
    with pytest.raises(RuntimeError):
        reset_simulation(Settings(warmgrid_env="production"))
    with pytest.raises(ValidationError):
        reset_simulation(
            Settings().model_copy(update={"dynamodb_endpoint_url": "https://example.org"})
        )


@pytest.fixture
def family(store, shelter_data, position):
    settings = Settings(max_distance_km=5)
    row = store.requests.create(
        AssistanceRequest(
            **position,
            description="Synthetic family",
            people_count=3,
            required_facilities=["blankets"],
            required_accessibility=["step-free"],
            status="REVIEWED",
        )
    )
    a = store.shelters.create(
        Shelter(**shelter_data, facilities=["blankets"], accessibility=["step-free"])
    )
    b = store.shelters.create(
        a.model_copy(update={"id": uuid4(), "longitude": 77.21, "name": "Alternative"})
    )
    old = preview(store, PreviewInput(), settings)
    assert old.assignments[0].shelter_id == a.id
    body = ReplanInput(
        previous_proposal_id=old.proposal_id,
        previous=[Previous(request_id=row.id, shelter_id=a.id, distance_km=0)],
    )
    return settings, row, a, b, body


def approval(proposal):
    return Confirmation(proposal_id=proposal, reviewer_id=uuid4(), human_approved=True)


@pytest.mark.parametrize(
    "patch,reason",
    [
        ({"status": "CLOSED"}, "SHELTER_CLOSED"),
        ({"available_capacity": 2}, "INSUFFICIENT_CAPACITY"),
        ({"available_capacity": 0}, "INSUFFICIENT_CAPACITY"),
        ({"facilities": []}, "MISSING_FACILITIES"),
        ({"accessibility": []}, "ACCESSIBILITY_UNAVAILABLE"),
        ({"last_updated": now() - timedelta(days=2)}, "STALE_DATA"),
    ],
)
def test_family_replan_requires_fresh_human_decision(store, family, patch, reason):
    settings, _row, a, b, body = family
    current, rev = store.shelters.read(a.id)
    store.shelters.replace(Shelter.model_validate(current.model_dump() | patch), rev)
    with pytest.raises(DomainError):
        confirm(store, approval(body.previous_proposal_id), "original", settings)
    before = balance(store)
    result = replan(store, body, "same", settings)
    assert result == replan(store, body, "same", settings)
    assert result.changes[0].conflict_reason == reason
    assert result.changes[0].suggested_shelter_id == b.id
    assert result.human_approval_required and result.proposal.allocated_people == 3
    assert balance(store) == before
    assert not list(store.allocations.records())
    reserved = confirm(
        store, approval(result.replacement_proposal_id), "approve", settings
    ).allocations[0]
    assert balance(store).reserved_capacity == 3
    assert reserved.shelter_id == b.id
    assert not replan(store, body, "again", settings).proposal.assignments
    assert balance(store).reserved_capacity == 3
    edit_shelter(store, b.id, ShelterPatch(status="CLOSED"))
    balance(store)
    cancel(
        store,
        reserved.id,
        Approval(reviewer_id=uuid4(), human_approved=True),
        "release",
    )
    assert balance(store).unavailable_capacity == before.unavailable_capacity + 3
    edit_shelter(store, b.id, ShelterPatch(status="OPEN"))
    assert balance(store).available_capacity == before.available_capacity


@pytest.mark.parametrize(
    "patch", [{"longitude": 78.0}, {"accessibility": []}, {"available_capacity": 2}]
)
def test_no_eligible_alternative(store, family, patch):
    settings, row, a, b, body = family
    edit_shelter(store, a.id, ShelterPatch(status="CLOSED"))
    edit_shelter(store, b.id, ShelterPatch(**patch))
    result = replan(store, body, "none", settings)
    assert result.replacement_proposal_id is None
    assert (
        result.proposal.unallocated_people == 3 and result.proposal.unallocated_requests[0].reasons
    )
    assert store.requests.read(row.id)[0].status == "REVIEWED"


@pytest.mark.parametrize("deleted", [True, False])
def test_expiry_and_cleanup(store, family, deleted):
    settings, _row, a, _b, body = family
    key = {"kind": "Proposal", "id": str(body.previous_proposal_id)}
    if deleted:
        store.table.delete_item(Key=key)
    else:
        store.table.update_item(
            Key=key,
            UpdateExpression="SET expires_at = :t",
            ExpressionAttributeValues={":t": 1},
        )
    with pytest.raises(DomainError):
        confirm(store, approval(body.previous_proposal_id), "old", settings)
    result = replan(store, body, "new", settings)
    assert result.changes[0].conflict_reason == ("UNAVAILABLE" if deleted else "EXPIRED")
    assert result.replacement_proposal_id != body.previous_proposal_id
    assert result.proposal.assignments[0].shelter_id == a.id


@pytest.mark.anyio
async def test_competing_reservation(client, store, family):
    settings, row, a, b, body = family
    other = store.requests.create(row.model_copy(update={"id": uuid4()}))
    proposal = preview(store, PreviewInput(request_ids=[other.id]), settings)
    confirm(store, approval(proposal.proposal_id), "winner", settings)
    with pytest.raises(DomainError):
        confirm(store, approval(body.previous_proposal_id), "loser", settings)
    headers = {"Idempotency-Key": "case"}
    payload = body.model_dump(mode="json")
    result = await client.post("allocations/replan", headers=headers, json=payload)
    assert result.status_code == 200
    assert result.json()["changes"][0]["suggested_shelter_id"] == str(b.id)
    assert store.requests.read(other.id)[0].assigned_shelter_id == a.id
    assert balance(store).reserved_capacity == 3
    payload["previous"][0]["distance_km"] = 2
    assert (
        await client.post("allocations/replan", headers=headers, json=payload)
    ).status_code == 409

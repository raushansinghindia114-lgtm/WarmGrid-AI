"""Proposal data minimization, cleanup and fail-closed approval behavior."""

import json
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from app.database import initialize
from app.errors import Duplicate
from app.models import AssistanceRequest, Shelter, now
from app.proposal_repository import MAX_PAIRS, MAX_PAIRS_BYTES, Pair, Snapshot
from app.proposals import PreviewInput
from botocore.exceptions import EndpointConnectionError
from pydantic import ValidationError

KEY = {"Idempotency-Key": "test"}
APPROVAL = {"reviewer_id": str(UUID(int=1)), "human_approved": True}


@pytest.fixture
async def proposal(client, store, shelter_data, position):
    store.shelters.create(Shelter(**shelter_data))
    store.requests.create(
        AssistanceRequest(**position, description="Simulation", people_count=1, status="REVIEWED")
    )
    response = await client.post("allocations/preview", json={"strategy": "greedy"})
    assert response.status_code == 200
    return {"kind": "Proposal", "id": response.json()["proposal_id"]}


def test_init_validates_ttl_policy(store, monkeypatch):
    table = store.table
    initialize(table)
    client = table.meta.client
    ttl = client.describe_time_to_live(TableName=table.name)["TimeToLiveDescription"]
    assert ttl == {"TimeToLiveStatus": "ENABLED", "AttributeName": "expires_at"}
    monkeypatch.setattr(
        client,
        "describe_time_to_live",
        lambda **kw: {"TimeToLiveDescription": {**ttl, "AttributeName": "other"}},
    )
    with pytest.raises(RuntimeError, match="TTL"):
        initialize(table)


def test_largest_proposal_round_trips_and_rejects_duplicates(store):
    at = now()
    pairs = tuple(
        Pair(
            request_id=uuid4(),
            request_revision=uuid4(),
            shelter_id=uuid4(),
            shelter_revision=uuid4(),
        )
        for _ in range(MAX_PAIRS)
    )
    snapshot = Snapshot(
        id=uuid4(),
        strategy="greedy",
        created_at=at,
        expires_at=int(at.timestamp()) + 600,
        status="PENDING",
        pairs=pairs,
    )
    store.proposals.create(snapshot)
    assert store.proposals.get(snapshot.id) == snapshot
    assert len(store.table.scan()["Items"][0]["pairs"].encode()) <= MAX_PAIRS_BYTES
    with pytest.raises(Duplicate):
        store.proposals.create(snapshot)
    with pytest.raises(ValidationError):
        Snapshot.model_validate({**snapshot.model_dump(), "pairs": pairs + pairs[:1]})
    with pytest.raises(ValidationError):
        PreviewInput(request_ids=[uuid4() for _ in range(MAX_PAIRS + 1)])


@pytest.mark.anyio
async def test_minimal_snapshot_and_receipt_survives_cleanup(store, proposal, client):
    row = store.table.get_item(Key=proposal)["Item"]
    assert set(row) == {"kind", "id", "created_at", "expires_at", "strategy", "status", "pairs"}
    assert row["status"] == "PENDING" and row["strategy"] == "greedy"
    assert isinstance(row["expires_at"], Decimal)
    (pair,) = json.loads(row["pairs"])
    assert set(pair) == {"request_id", "shelter_id", "request_revision", "shelter_revision"}
    body = {**APPROVAL, "proposal_id": proposal["id"]}
    approved = await client.post("allocations/confirm", headers=KEY, json=body)
    assert approved.status_code == 200
    consumed = store.table.get_item(Key=proposal)["Item"]
    assert consumed == {**row, "status": "CONFIRMED", "pairs": "[]"}
    store.table.delete_item(Key=proposal)
    before = store.table.scan()["Items"]
    retry = await client.post("allocations/confirm", headers=KEY, json=body)
    assert retry.json() == approved.json()
    other = await client.post(
        "allocations/confirm", headers={"Idempotency-Key": "other"}, json=body
    )
    assert other.status_code == 409
    assert (await client.post("allocations/preview", json={})).status_code == 200
    assert before == [row for row in store.table.scan()["Items"] if row["kind"] != "Proposal"]


@pytest.mark.anyio
@pytest.mark.parametrize("case", ["expired", "expires_during_approval", "missing", "corrupt"])
async def test_unusable_proposal_does_not_reserve(case, store, client, proposal, monkeypatch):
    snapshot = store.proposals.get(UUID(proposal["id"]))
    if case == "missing":
        store.table.delete_item(Key=proposal)
    elif case == "corrupt":
        row = store.table.get_item(Key=proposal)["Item"]
        store.table.put_item(Item={**row, "expires_at": str(row["expires_at"])})
    else:
        # Simulate a retained TTL item exactly at the deadline, including a slow approval.
        times = iter([snapshot.created_at] if case == "expires_during_approval" else [])
        monkeypatch.setattr("app.proposal_repository.now", lambda: next(times, snapshot.expiry))
    before = store.table.scan()["Items"]
    response = await client.post(
        "allocations/confirm", headers=KEY, json={**APPROVAL, "proposal_id": proposal["id"]}
    )
    assert response.status_code == (503 if case == "corrupt" else 409)
    assert store.table.scan()["Items"] == before


@pytest.mark.anyio
@pytest.mark.parametrize("operation", ["put_item", "get_item"])
async def test_proposal_database_outage(operation, store, client, proposal, monkeypatch):
    original = getattr(store.table, operation)

    def offline(**kwargs):
        record = kwargs.get("Item") or kwargs["Key"]
        if record["kind"] == "Proposal":
            raise EndpointConnectionError(endpoint_url="private-host")
        return original(**kwargs)

    monkeypatch.setattr(store.table, operation, offline)
    before = store.table.scan()["Items"]
    if operation == "put_item":
        response = await client.post("allocations/preview", json={})
    else:
        response = await client.post(
            "allocations/confirm", headers=KEY, json={**APPROVAL, "proposal_id": proposal["id"]}
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert "private-host" not in response.text
    assert store.table.scan()["Items"] == before


@pytest.mark.anyio
async def test_oversize_encoding_rejected_before_write(store, client, proposal, monkeypatch):
    monkeypatch.setattr("app.proposal_repository.MAX_PAIRS_BYTES", 1)
    before = store.table.scan()["Items"]
    response = await client.post("allocations/preview", json={})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "proposal_too_large"
    assert store.table.scan()["Items"] == before

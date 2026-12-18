from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from app.models import AssistanceRequest, Shelter, now
from botocore.exceptions import EndpointConnectionError

pytestmark = pytest.mark.anyio
KEY = {"Idempotency-Key": "confirm-1"}
APPROVAL = {"reviewer_id": str(UUID(int=500)), "human_approved": True}


def arrange(store, shelter_data, n=1):
    shelter = store.shelters.create(Shelter(**shelter_data))
    requests = [
        store.requests.create(
            AssistanceRequest(
                latitude=shelter.latitude,
                longitude=shelter.longitude,
                description="Group",
                people_count=1,
                status="REVIEWED",
            )
        )
        for _ in range(n)
    ]
    return shelter, requests


async def preview(client):
    response = await client.post("allocations/preview", json={})
    assert response.status_code == 200
    return {**APPROVAL, "proposal_id": response.json()["proposal_id"]}


async def test_preview_only_writes_metadata_and_invalid_inputs_do_not_mutate(
    client, store, shelter_data
):
    _, requests = arrange(store, shelter_data)
    before = store.table.scan()["Items"]
    body = await preview(client)
    after = store.table.scan()["Items"]
    assert before == [row for row in after if row["kind"] != "Proposal"]
    (proposal,) = [row for row in after if row["kind"] == "Proposal"]
    assert proposal["id"] == body["proposal_id"] and proposal["status"] == "PENDING"
    assert (await client.post("allocations/confirm", json=body)).status_code == 422
    for change in [
        {"human_approved": False},
        {"human_approved": 1},
        {"distance_km": 1},
        {"people_count": 1},
        {"request_ids": [str(uuid4())]},
        {"request_ids": [str(requests[0].id)] * 2},
    ]:
        response = await client.post("allocations/confirm", headers=KEY, json=body | change)
        assert response.status_code == 422
    assert after == store.table.scan()["Items"]


@pytest.mark.parametrize("strategy", ["greedy", "optimized"])
async def test_confirm_cancel_idempotency_and_capacity(strategy, client, store, shelter_data):
    s, _requests = arrange(store, shelter_data, 3)
    response = await client.post("allocations/preview", json={"strategy": strategy})
    assert response.json()["allocated_people"] == 3
    body = {**APPROVAL, "proposal_id": response.json()["proposal_id"]}
    result = await client.post("allocations/confirm", headers=KEY, json=body)
    assert result.status_code == 200
    assert (
        await client.post("allocations/confirm", headers=KEY, json=body)
    ).json() == result.json()
    assert (
        await client.post(
            "allocations/confirm", headers=KEY, json=body | {"proposal_id": str(uuid4())}
        )
    ).status_code == 409
    assert (
        await client.post("allocations/confirm", headers={"Idempotency-Key": "new"}, json=body)
    ).status_code == 409
    assert store.shelters.read(s.id)[0].available_capacity == 0
    assert len(list(store.events.records())) == 3
    assert (await client.get("allocations/metrics")).json()["reserved_people"] == 3
    assert (
        await client.patch(f"shelters/{s.id}", json={"available_capacity": 5})
    ).status_code == 422
    assert (await client.post("allocations/preview", json={})).json()["total_requests"] == 0
    single = result.json()["allocations"][0]
    url = "allocations/" + single["id"]
    assert (await client.get(url)).json() == single
    status_url = f"requests/{single['request_id']}/status"
    assert (await client.patch(status_url, json={"status": "CANCELLED"})).status_code == 409
    headers = {"Idempotency-Key": "cancel-1"}
    cancelled = await client.post(url + "/cancel", headers=headers, json=APPROVAL)
    assert cancelled.json()["allocations"][0]["status"] == "CANCELLED"
    assert (
        await client.post(url + "/cancel", headers=headers, json=APPROVAL)
    ).json() == cancelled.json()
    assert (
        await client.post(url + "/cancel", headers={"Idempotency-Key": "cancel-2"}, json=APPROVAL)
    ).status_code == 409
    assert (
        await client.post("allocations/confirm", headers=KEY, json=body)
    ).json() == result.json()
    assert store.shelters.read(s.id)[0].available_capacity == 1
    assert store.shelters.read(s.id)[0].reserved_capacity == 2
    assert len(list(store.allocations.records())) == 3
    assert len(list(store.events.records())) == 4


@pytest.mark.parametrize("mutation", ["shelter", "request", "timeout", "deleted"])
async def test_stale_entire_batch_rolls_back(mutation, store, client, shelter_data, monkeypatch):
    s, rows = arrange(store, shelter_data, 2)
    body = await preview(client)
    if mutation == "shelter":
        await client.patch(f"shelters/{s.id}", json={"available_capacity": 1})
    if mutation == "request":
        await client.patch(f"requests/{rows[-1].id}/status", json={"status": "UNALLOCATED"})
    if mutation == "timeout":
        monkeypatch.setattr("app.proposal_repository.now", lambda: now() + timedelta(days=2))
    if mutation == "deleted":
        store.requests.delete(rows[-1].id, store.requests.read(rows[-1].id)[1])
    response = await client.post("allocations/confirm", headers=KEY, json=body)
    assert response.status_code == 409
    assert store.shelters.read(s.id)[0].reserved_capacity == 0
    assert not list(store.allocations.records())
    assert store.requests.read(rows[0].id)[0].allocation_id is None


@pytest.mark.parametrize("lost_response", [False, True])
async def test_retry_database_interruption(lost_response, store, client, shelter_data, monkeypatch):
    s, _ = arrange(store, shelter_data)
    body = await preview(client)
    commit = store.commit

    def failure(*args):
        if lost_response:
            commit(*args)
        raise EndpointConnectionError(endpoint_url="unavailable")

    monkeypatch.setattr(store, "commit", failure)
    assert (await client.post("allocations/confirm", headers=KEY, json=body)).status_code == 503
    assert store.shelters.read(s.id)[0].available_capacity == (2 if lost_response else 3)
    monkeypatch.setattr(store, "commit", commit)
    assert (await client.post("allocations/confirm", headers=KEY, json=body)).status_code == 200
    assert store.shelters.read(s.id)[0].available_capacity == 2
    assert len(list(store.events.records())) == 1


async def test_revalidate_age_and_requirements(store, client, shelter_data, monkeypatch):
    s, _rows = arrange(store, shelter_data)
    body = await preview(client)
    monkeypatch.setattr("app.reservations.now", lambda: now() + timedelta(days=3))
    assert (await client.post("allocations/confirm", headers=KEY, json=body)).status_code == 409
    assert store.shelters.read(s.id)[0].reserved_capacity == 0


async def test_local_demo_is_bounded(client, store):
    result = await client.post("benchmarks/run", json={})
    assert result.json()["greedy"]["allocated_people"] == 2
    assert result.json()["optimized"]["allocated_people"] == 6
    assert (await client.post("benchmarks/run", json={"count": 1000})).status_code == 422
    assert not store.table.scan()["Items"]


async def test_selection_limit_and_single_atomic_batch(client, store, shelter_data):
    shelter, requests = arrange(
        store, shelter_data | {"total_capacity": 21, "available_capacity": 21}, 21
    )
    body = await preview(client)
    response = await client.post("allocations/confirm", headers=KEY, json=body)
    assert response.status_code == 422
    assert store.shelters.read(shelter.id)[0].available_capacity == 21
    body["request_ids"] = [str(r.id) for r in requests[:20]]
    response = await client.post("allocations/confirm", headers=KEY, json=body)
    assert response.status_code == 200
    assert len(response.json()["allocations"]) == 20
    assert store.shelters.read(shelter.id)[0].available_capacity == 1
    assert store.requests.read(requests[-1].id)[0].status == "REVIEWED"
    remaining = store.proposals.get(UUID(body["proposal_id"]))
    assert remaining.status == "PARTIALLY_CONFIRMED"
    assert [pair.request_id for pair in remaining.pairs] == [requests[-1].id]
    # A different key cannot replay the consumed subset, silently approve the
    # remainder, or reuse the original shelter revision after capacity changed.
    for ids in (body["request_ids"], None, [str(requests[-1].id)]):
        conflict = await client.post(
            "allocations/confirm",
            headers={"Idempotency-Key": "new"},
            json=body | {"request_ids": ids},
        )
        assert conflict.status_code == 409
    assert store.proposals.get(remaining.id) == remaining
    assert store.shelters.read(shelter.id)[0].available_capacity == 1


async def test_cancellation_preserves_closed_status(client, store, shelter_data):
    shelter, _ = arrange(store, shelter_data)
    result = await client.post("allocations/confirm", headers=KEY, json=await preview(client))
    allocation_id = result.json()["allocations"][0]["id"]
    await client.patch(f"shelters/{shelter.id}", json={"status": "CLOSED"})
    response = await client.post(
        f"allocations/{allocation_id}/cancel", headers={"Idempotency-Key": "release"}, json=APPROVAL
    )
    assert response.status_code == 200
    updated = store.shelters.read(shelter.id)[0]
    assert updated.status == "CLOSED" and updated.available_capacity == shelter.available_capacity

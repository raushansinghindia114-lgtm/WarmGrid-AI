from uuid import uuid4

import pytest
from app.models import Allocation, AssistanceRequest, Shelter, Volunteer
from botocore.exceptions import EndpointConnectionError

pytestmark = pytest.mark.anyio


async def test_health_and_openapi(client):
    assert (await client.get("health")).json() == {"status": "ok"}
    spec = (await client.get("http://test/openapi.json")).json()
    assert "/health" in spec["paths"]
    operations = {
        path.removeprefix("/api/v1/"): set(methods)
        for path, methods in spec["paths"].items()
        if path.startswith("/api/v1/")
    }
    assert operations == {
        "ai/analyze-report": {"post"},
        "ai/confirm-report": {"post"},
        "ai/status": {"get"},
        "ai/metrics": {"get"},
        "demo/analyze-report": {"post"},
        "demo/transactions/{scenario}": {"post"},
        "weather": {"get"},
        "priority/assess": {"post"},
        "health": {"get"},
        "dashboard/summary": {"get"},
        "allocations": {"get"},
        "allocations/preview": {"post"},
        "allocations/replan": {"post"},
        "allocations/confirm": {"post"},
        "allocations/{id}/cancel": {"post"},
        "allocations/{id}": {"get"},
        "allocations/metrics": {"get"},
        "benchmarks/run": {"post"},
        "shelters": {"get", "post"},
        "shelters/{id}": {"get", "patch"},
        "requests": {"get", "post"},
        "requests/{id}": {"get"},
        "requests/{id}/status": {"patch"},
        "volunteers": {"get", "post"},
        "volunteers/{id}": {"patch"},
    }
    assert "409" in spec["paths"]["/api/v1/shelters"]["post"]["responses"]


async def test_shelters_and_conflicts(client, shelter_data):
    response = await client.post("shelters", json=shelter_data)
    assert response.status_code == 201
    row = response.json()
    assert row["data_source"] == "SIMULATED"
    assert (await client.post("shelters", json=row)).status_code == 409
    path = f"shelters/{row['id']}"
    assert (await client.get(path)).json() == row
    for invalid in [{"total_capacity": 1}, {}, {"id": row["id"]}, {"address": None}]:
        assert (await client.patch(path, json=invalid)).status_code == 422
    assert (await client.patch(path, json={"available_capacity": 0})).json()["status"] == "FULL"
    assert len((await client.get("shelters?status=FULL")).json()["items"]) == 1
    assert (await client.patch(path, json={"available_capacity": 1})).json()["status"] == "OPEN"


async def test_volunteers_and_summary(client, position, shelter_data):
    first = await client.post("volunteers", json={**position, "name": "Test A"})
    assert first.status_code == 201
    path = f"volunteers/{first.json()['id']}"
    assert (await client.patch(path, json={"active_assignments": 2})).status_code == 422
    assert (await client.patch(path, json={"availability": False})).status_code == 200
    await client.post("volunteers", json={**position, "name": "Test B", "active_assignments": 1})
    assert len((await client.get("volunteers?availability=false")).json()["items"]) == 1
    await client.post("shelters", json=shelter_data)
    await client.post("shelters", json={**shelter_data, "status": "CLOSED"})
    summary = (await client.get("dashboard/summary")).json()
    assert (summary["total_volunteers"], summary["available_volunteers"]) == (2, 0)
    assert (summary["total_capacity"], summary["available_capacity"]) == (10, 3)


async def test_pagination_and_filters(client, position):
    ids = set()
    for priority in ["HIGH", "LOW", "HIGH", "CRITICAL", "HIGH", "HIGH", "HIGH"]:
        data = {
            **position,
            "priority": priority,
            "description": "Simulated",
            "people_count": 2,
        }
        result = await client.post("requests", json=data)
        assert result.status_code == 201
        if priority == "HIGH":
            ids.add(result.json()["id"])
    params = {"status": "PENDING", "priority": "HIGH", "limit": 2}
    seen = []
    for size in [2, 2, 1]:
        body = (await client.get("requests", params=params)).json()
        assert len(body["items"]) == size
        seen.extend(row["id"] for row in body["items"])
        params["cursor"] = body["next_cursor"]
    assert params["cursor"] is None
    assert seen == sorted(ids)
    for query in ["limit=101", "limit=0", "cursor=broken", "status=INVALID"]:
        assert (await client.get(f"requests?{query}")).status_code == 422


async def test_status_changes_and_terminal_states(client, position):
    base = {**position, "description": "Demo", "people_count": 1}
    bad = await client.post("requests", json={**base, "status": "COMPLETED"})
    assert bad.status_code == 422
    row = (await client.post("requests", json=base)).json()
    path = f"requests/{row['id']}"
    assert (await client.get(path)).json() == row
    invalid = await client.patch(path + "/status", json={"status": "COMPLETED"})
    assert invalid.status_code == 409 and invalid.json()["error"]["code"] == "invalid_transition"
    for status in ["REVIEWED", "UNALLOCATED", "REVIEWED", "CANCELLED"]:
        assert (await client.patch(path + "/status", json={"status": status})).json()[
            "status"
        ] == status
    assert (await client.patch(path + "/status", json={"status": "REVIEWED"})).status_code == 409


async def test_approval_and_completion(client, store, position, shelter_data):
    req = store.requests.create(
        AssistanceRequest(**position, people_count=2, description="Simulated", status="REVIEWED")
    )
    shelter = store.shelters.create(Shelter(**shelter_data))
    volunteer = store.volunteers.create(Volunteer(**position, name="Example", availability=False))
    proposal = store.allocations.create(
        Allocation(
            request_id=req.id,
            shelter_id=shelter.id,
            volunteer_id=volunteer.id,
            distance_km=1.25,
        )
    )
    url = f"requests/{req.id}/status"
    body = {"status": "ALLOCATED", "allocation_id": str(proposal.id)}
    assert (await client.patch(url, json=body)).status_code == 422
    body["human_approved"] = True
    assert (await client.patch(url, json=body)).status_code == 409
    await client.patch(f"volunteers/{volunteer.id}", json={"availability": True})
    await client.patch(f"shelters/{shelter.id}", json={"available_capacity": 1})
    assert (await client.patch(url, json=body)).json()["error"]["code"] == "capacity"
    assert not list(store.events.records())
    await client.patch(f"shelters/{shelter.id}", json={"available_capacity": 2})
    approved = await client.patch(url, json=body)
    assert approved.status_code == 200
    assert approved.json()["assigned_volunteer_id"] == str(volunteer.id)
    assert approved.json()["assigned_shelter_id"] == str(shelter.id)
    assert (await client.patch(url, json=body)).status_code == 409
    result = await client.get(f"allocations?status=APPROVED&request_id={req.id}")
    assert result.json()["items"][0]["id"] == str(proposal.id)
    # Phase 3 requires the old recommendation route to reserve beds as well.
    assert store.shelters.read(shelter.id)[0].available_capacity == 0
    assert store.shelters.read(shelter.id)[0].reserved_capacity == 2
    for status in ["IN_PROGRESS", "COMPLETED"]:
        assert (await client.patch(url, json={"status": status})).status_code == 200
    assert store.shelters.read(shelter.id)[0].available_capacity == 2
    assert (await client.patch(url, json={"status": "CANCELLED"})).status_code == 409
    assert len(list(store.events.records())) == 3


async def test_missing_records(client):
    for endpoint in ["shelters", "requests"]:
        missing = await client.get(f"{endpoint}/{uuid4()}")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
    assert (await client.patch(f"volunteers/{uuid4()}", json={"name": "Demo"})).status_code == 404


async def test_database_failure_is_sanitized(client, store, monkeypatch):
    def offline(**kwargs):
        raise EndpointConnectionError(endpoint_url="private-endpoint")

    monkeypatch.setattr(store.table, "get_item", offline)
    error = await client.get(f"shelters/{uuid4()}")
    assert error.status_code == 503
    assert error.json()["error"]["code"] == "database_unavailable"
    assert "private-endpoint" not in error.text
    assert (await client.get("health")).status_code == 200
    store.table.delete()
    assert (await client.get("requests")).status_code == 503

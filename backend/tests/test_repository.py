from uuid import uuid4

import pytest
from app.config import Settings
from app.database import connect, initialize
from app.errors import Conflict, DomainError, Duplicate
from app.models import AuditEvent, EventType, Shelter
from app.seed import fixtures, seed
from app.services import dashboard


def test_local_connection_needs_no_configured_profile(monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "warmgrid-absent-test-profile")
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    table = connect(Settings(_env_file=None, dynamodb_endpoint_url="http://127.0.0.1:8001"))
    assert table.meta.client.meta.region_name == "us-west-2"
    assert table.meta.client.meta.endpoint_url == "http://127.0.0.1:8001"


def test_corrupt_payload_is_a_database_error(store, shelter_data):
    row = store.shelters.create(Shelter(**shelter_data))
    store.table.put_item(Item={**store.shelters.key(row.id), "payload": "{}"})
    with pytest.raises(DomainError) as caught:
        store.shelters.read(row.id)
    assert caught.value.status == 503


def test_crud_duplicate_stale_updates_and_delete(store, shelter_data):
    initialize(store.table)
    shelter = Shelter(**shelter_data)
    repo = store.shelters
    repo.create(shelter)
    with pytest.raises(Duplicate):
        repo.create(shelter)

    saved, version = repo.read(shelter.id)
    assert saved == shelter
    updated = saved.model_copy(update={"available_capacity": 2})
    repo.replace(updated, version)
    with pytest.raises(Conflict):
        repo.replace(saved, version)
    with pytest.raises(Conflict):
        repo.delete(saved.id, version)
    value, latest = repo.read(saved.id)
    assert value.available_capacity == 2
    repo.delete(saved.id, latest)
    with pytest.raises(DomainError, match="not found"):
        repo.read(saved.id)


def test_conditional_transaction_does_not_leave_audit_entry(store, shelter_data):
    shelter = store.shelters.create(Shelter(**shelter_data))
    event = AuditEvent(entity_id=shelter.id, event_type=EventType.STATUS_CHANGED)
    with pytest.raises(Conflict):
        store.transition([(shelter, str(uuid4()))], event, [])
    assert not list(store.events.records())


def test_reproducible_seed_and_summary(store):
    assert list(fixtures()) == list(fixtures())
    assert seed(store)["skipped"] == 0
    assert seed(store)["skipped"] == 105
    result = dashboard(store)
    assert (result.total_shelters, result.total_requests, result.total_volunteers) == (30, 50, 20)
    assert (result.total_capacity, result.available_capacity, result.full_shelters) == (
        3260,
        1487,
        5,
    )
    assert (result.available_volunteers, result.recommendations) == (11, 5)
    assert result.requests_by_status["PENDING"] == 35
    assert result.requests_by_status["COMPLETED"] == 0
    assert len(list(store.requests.records(page_size=4))) == 50
    assert len(list(store.volunteers.records(state=False, page_size=2))) == 4

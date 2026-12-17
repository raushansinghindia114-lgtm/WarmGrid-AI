from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.config import Settings
from app.models import Allocation, AssistanceRequest, Shelter, Volunteer
from pydantic import ValidationError


@pytest.mark.parametrize(
    "changes",
    [
        {"latitude": 91},
        {"longitude": -181},
        {"latitude": True},
        {"total_capacity": 0},
        {"available_capacity": -1},
        {"available_capacity": 6},
        {"name": " "},
        {"id": "bad"},
        {"status": "FULL"},
        {"status": "BAD"},
        {"data_source": "DUSIB"},
        {"last_updated": "2026-01-01T01:00:00"},
    ],
)
def test_invalid_shelter(shelter_data, changes):
    with pytest.raises(ValidationError):
        Shelter(**(shelter_data | changes))


def test_normalization(shelter_data):
    shelter = Shelter(**shelter_data, last_updated="2026-01-10T06:30:00+05:30")
    assert shelter.last_updated == datetime(2026, 1, 10, 1, tzinfo=UTC)
    assert shelter.last_updated.tzinfo is UTC


@pytest.mark.parametrize(
    "changes",
    [
        {"people_count": 0},
        {"people_count": True},
        {"priority": "unknown"},
        {"status": "ALLOCATED"},
        {"assigned_shelter_id": uuid4()},
        {"created_at": "2026-04-02T00:00:00Z", "updated_at": "2026-04-01T00:00:00Z"},
    ],
)
def test_invalid_request(position, changes):
    with pytest.raises(ValidationError):
        AssistanceRequest(**(position | {"description": "Demo", "people_count": 1} | changes))


def test_invalid_workload_and_distance(position):
    with pytest.raises(ValidationError):
        Volunteer(**position, name="Demo", active_assignments=3, max_assignments=2)
    with pytest.raises(ValidationError):
        Allocation(request_id=uuid4(), volunteer_id=uuid4(), shelter_id=uuid4(), distance_km=-1)


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://dynamodb.us-east-1.amazonaws.com",
        "http://127.0.0.1:8001@example.org",
        "http://localhost:0",
        "http://localhost:99999",
        "",
    ],
)
def test_nonlocal_or_invalid_endpoint_rejected(endpoint):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, dynamodb_endpoint_url=endpoint)

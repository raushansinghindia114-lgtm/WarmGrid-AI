import boto3
import httpx
import pytest
from app.database import initialize
from app.main import app
from app.repository import Store
from app.routes import get_store
from moto import mock_aws


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def store(monkeypatch):
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_PROFILE", raising=False)
    with mock_aws():
        table = boto3.resource("dynamodb", region_name="us-east-1").Table("warmgrid-tests")
        initialize(table)
        yield Store(table)


@pytest.fixture
async def client(store):
    app.dependency_overrides[get_store] = lambda: store
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
        ) as api:
            yield api
    finally:
        app.dependency_overrides.pop(get_store, None)


@pytest.fixture
def position():
    return {"latitude": 28.61, "longitude": 77.20}


@pytest.fixture
def shelter_data(position):
    return {
        **position,
        "name": "Demo",
        "address": "Simulated",
        "total_capacity": 5,
        "available_capacity": 3,
    }

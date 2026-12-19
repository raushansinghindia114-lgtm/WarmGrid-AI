"""Verify the public boundary without real SDK credentials or network calls."""

import importlib.util
from unittest.mock import Mock

import pytest
from app.config import Settings
from app.database import connect
from app.routes import get_store
from fastapi.testclient import TestClient

ORIGIN = "https://demo.example.org"


def public(**kwargs):
    return Settings(
        _env_file=None,
        **{
            "warmgrid_env": "production",
            "dynamodb_table": "warmgrid-public-synthetic",
            "cors_allowed_origins": [ORIGIN],
            "ai_mode": "mock",
            "weather_mode": "off",
            **kwargs,
        },
    )


@pytest.mark.parametrize(
    "change",
    [
        {"aws_region": "us-east-1"},
        {"dynamodb_table": "warmgrid-local"},
        {"dynamodb_endpoint_url": "http://127.0.0.1:8001"},
        {"ai_mode": "live"},
        {"weather_mode": "live"},
        {"cors_allowed_origins": ["*"]},
        {"cors_allowed_origins": []},
        {"warmgrid_env": "test"},
    ],
)
def test_invalid_settings_never_open_sdk(monkeypatch, change):
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_PROFILE", raising=False)
    monkeypatch.setattr(
        "app.database.boto3.Session", lambda **kw: pytest.fail("SDK opened")
    )
    with pytest.raises(ValueError):
        connect(public(**change))


def test_cloud_uses_role_and_no_endpoint(monkeypatch):
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_PROFILE", raising=False)
    session = Mock()
    monkeypatch.setattr("app.database.boto3.Session", session)
    connect(public(aws_region="ap-southeast-2"))
    session.assert_called_once_with(region_name="ap-southeast-2")
    args = session.return_value.resource.call_args.kwargs
    assert "endpoint_url" not in args and args["config"].ignore_configured_endpoint_urls


def test_public_server(monkeypatch, store, shelter_data):
    from app.models import Shelter

    settings = public(aws_region="ap-southeast-2")
    monkeypatch.setattr("app.config.Settings", lambda: settings)
    spec = importlib.util.find_spec("app.main")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = module.app
    app.dependency_overrides[get_store] = lambda: store
    site = store.shelters.create(Shelter(**shelter_data))
    with TestClient(app, base_url="https://api.example.org/api/v1/") as client:
        assert client.get("shelters").json()["items"][0]["id"] == str(site.id)
        assert client.get("ai/status").json()["database"] == "public"
        assert client.get("https://api.example.org/openapi.json").status_code == 404
        assert (
            client.patch(
                f"shelters/{site.id}", json={"available_capacity": 0}
            ).status_code
            == 403
        )
        for path in (
            "ai/analyze-report",
            "ai/confirm-report",
            "requests",
            "volunteers",
            "shelters",
            "allocations/preview",
            "allocations/confirm",
            "allocations/replan",
            "allocations/1/cancel",
            "demo/transactions/stale",
            "demo/transactions/last-bed",
            "benchmarks/run",
        ):
            assert client.post(path, json={}).status_code == 403
        assert (
            "access-control-allow-origin"
            not in client.get(
                "health", headers={"origin": "https://elsewhere.example.org"}
            ).headers
        )
        headers = {"origin": ORIGIN, "access-control-request-method": "POST"}
        demo = "demo/analyze-report"
        assert (
            client.options(demo, headers=headers).headers["access-control-allow-origin"]
            == ORIGIN
        )
        assert client.post(demo, content=b"x" * 131073).status_code == 413
        invalid = client.post(demo, json={"private-field": "private-text"})
        assert invalid.status_code == 422 and "private" not in invalid.text
        assert client.post(demo, json={"scenario": "A"}).json()["provider"] == "mock"
        settings.enable_demo = False
        assert client.post(demo, json={"scenario": "A"}).status_code == 403
        assert store.shelters.read(site.id)[0] == site
        assert store.table.scan()["Count"] == 1

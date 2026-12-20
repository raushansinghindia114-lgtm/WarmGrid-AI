import time
from uuid import uuid4

from app.main import app
from fastapi.testclient import TestClient


def test_public_session(store, monkeypatch):
    settings = app.state.settings.model_copy(
        update={
            "warmgrid_env": "production",
            "ai_mode": "mock",
            "weather_mode": "simulated",
            "enable_demo": True,
        }
    )
    monkeypatch.setattr(app.state, "settings", settings)
    monkeypatch.setattr("app.routes.connect", lambda config: store.table)
    token = f"{int(time.time())}.{uuid4().hex}"
    headers = {"X-WarmGrid-Session": token}
    with TestClient(app, base_url="https://test/api/v1/", headers=headers) as c:

        def summary():
            return c.get("dashboard/summary").json()

        assert c.get("ai/status").json()["database"] == "sandbox"
        assert c.post("shelters", json={}).status_code == 403
        initial = summary()
        assert initial["total_requests"] == 50
        plan = c.post("allocations/preview", json={}).json()
        match = plan["assignments"][0]
        assert initial == summary()
        approval = {"human_approved": True, "reviewer_id": str(uuid4())}
        confirm = {
            **approval,
            "proposal_id": plan["proposal_id"],
            "request_ids": [match["request_id"]],
        }
        key = {"Idempotency-Key": "example"}

        def reserve():
            return c.post("allocations/confirm", json=confirm, headers=key)

        c.headers["X-WarmGrid-Session"] = f"{int(time.time())}.{uuid4().hex}"
        assert reserve().status_code == 409
        c.headers.update(headers)
        result = reserve()
        assert result.status_code == 200, result.text
        assert reserve().json() == result.json()
        booking = result.json()["allocations"][0]
        assert (
            summary()["available_capacity"]
            == initial["available_capacity"] - match["people_count"]
        )
        assert c.get("requests/" + match["request_id"]).json()["status"] == "ALLOCATED"
        c.headers["X-WarmGrid-Session"] = f"{int(time.time())}.{uuid4().hex}"
        assert initial == summary()
        c.headers.update(headers)
        url = "allocations/" + booking["id"] + "/cancel"
        assert c.post(
            url, json=approval, headers={"Idempotency-Key": "release"}
        ).is_success
        assert summary()["available_capacity"] == initial["available_capacity"]
        c.headers["X-WarmGrid-Session"] = f"{int(time.time()) - 7201}.{uuid4().hex}"
        assert c.get("requests").status_code == 410
        items = store.table.scan()["Items"]
        assert items and all(
            i["kind"].startswith("Sim#") and "expires_at" in i and "bucket" not in i
            for i in items
        )

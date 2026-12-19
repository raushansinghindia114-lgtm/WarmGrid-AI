"""Local AWS runtime emulator check. Never use the cloud SDK endpoint."""

import json
import os
import subprocess
from contextlib import contextmanager
from time import perf_counter, sleep
from uuid import uuid4

import requests

from backend.app.config import Settings
from backend.app.database import connect, initialize
from backend.app.models import AssistanceRequest, now
from backend.app.reporting.examples import SAMPLE
from backend.app.repository import Store
from backend.app.seed import seed

ORIGIN = "https://demo.example.org"
API = "/api/v1/"
URL = "http://127.0.0.1:9000/2015-03-31/functions/function/invocations"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


@contextmanager
def runtime(table):
    env = {
        "WARMGRID_ENV": "test",
        "DYNAMODB_ENDPOINT_URL": "http://dynamodb:8000",
        "DYNAMODB_TABLE": table,
        "AWS_REGION": "ap-southeast-2",
        "AI_MODE": "mock",
        "WEATHER_MODE": "off",
        "CORS_ALLOWED_ORIGINS": json.dumps([ORIGIN]),
    }
    container = docker(
        "run",
        "--rm",
        "-d",
        "--platform",
        "linux/amd64",
        "--read-only",
        "--tmpfs",
        "/tmp",
        "--network",
        os.getenv("WARMGRID_NETWORK", "wh_default"),
        "-p",
        "127.0.0.1:9000:8080",
        *(f"--env={key}={value}" for key, value in env.items()),
        "warmgrid-api:phase7",
    )
    try:
        sleep(1)
        yield container
    finally:
        docker("stop", "-t", "1", container)


def invoke(route, body=None, status=200, method=None, key=None):
    path, _, query = route.partition("?")
    headers = {"origin": ORIGIN, "content-type": "application/json"}
    if key:
        headers["idempotency-key"] = key
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": query,
        "headers": headers,
        "isBase64Encoded": False,
        "requestContext": {
            "stage": "$default",
            "http": {
                "path": path,
                "method": method or ("GET" if body is None else "POST"),
                "sourceIp": "127.0.0.1",
                "protocol": "HTTP/1.1",
            },
        },
        "body": None if body is None else json.dumps(body),
    }
    start = perf_counter()
    with requests.Session() as session:
        session.trust_env = False
        result = session.post(URL, json=event, timeout=45, allow_redirects=False).json()
    print(
        path,
        result.get("statusCode"),
        round(1000 * (perf_counter() - start), 1),
        "ms",
        flush=True,
    )
    assert result.get("statusCode") == status, (
        result.get("errorType") or result.get("body", "")[:150]
    )
    assert result["headers"]["access-control-allow-origin"] == ORIGIN
    return json.loads(result["body"])


def check(table):
    store = Store(table)
    seed(store, observed_at=now())
    ids = [
        str(
            store.requests.create(
                AssistanceRequest(
                    description="Synthetic",
                    latitude=28.61,
                    longitude=77.2,
                    people_count=1,
                    status="REVIEWED",
                )
            ).id
        )
        for _ in range(100)
    ]
    with runtime(table.name):
        assert invoke("/health")["status"] == "ok"
        for _ in range(3):
            invoke(API + "health")
        invoke(API + "dashboard/summary")
        sites = invoke(API + "shelters?limit=2")["items"]
        assert len(sites) == 2
        assert invoke(API + "shelters/" + sites[0]["id"]) == sites[0]
        invoke(API + "shelters/bad", status=422)
        invoke(API + "shelters/" + str(uuid4()), status=404)
        report = invoke(API + "ai/analyze-report", {"text": SAMPLE})
        assert (
            report["provider"] == "mock" and report["extraction"]["people_count"] == 4
        )
        assert (
            invoke(API + "weather?latitude=28&longitude=77&confirmed=true")["reason"]
            == "disabled"
        )
        for batch in [ids, ids[:1]]:
            plan = invoke(API + "allocations/preview", {"request_ids": batch})
            print(len(batch), "requests, engine ms", plan["execution_time_ms"])
            assert plan["allocated_people"] == len(batch)
        match = plan["assignments"][0]
        site = API + "shelters/" + match["shelter_id"]
        before = invoke(site)["available_capacity"]
    approval = {"reviewer_id": str(uuid4()), "human_approved": True}
    confirm = {**approval, "proposal_id": plan["proposal_id"]}
    with runtime(table.name) as container:
        invoke("/health")
        path = API + "allocations/confirm"
        reservation = invoke(path, confirm, key="confirm")
        assert invoke(path, confirm, key="confirm") == reservation
        assert invoke(site)["available_capacity"] == before - 1
        cancel = API + "allocations/" + reservation["allocations"][0]["id"] + "/cancel"
        invoke(cancel, approval, key="cancel")
        assert invoke(site)["available_capacity"] == before
        stale = invoke(API + "allocations/preview", {"request_ids": ids[1:2]})
        row = stale["assignments"][0]
        invoke(
            API + "shelters/" + row["shelter_id"], {"status": "CLOSED"}, method="PATCH"
        )
        invoke(
            path, {**approval, "proposal_id": stale["proposal_id"]}, 409, key="stale"
        )
        revised = invoke(
            API + "allocations/replan",
            {
                "previous_proposal_id": stale["proposal_id"],
                "previous": [
                    {k: row[k] for k in ("request_id", "shelter_id", "distance_km")}
                ],
            },
            key="replan",
        )
        assert revised["changes"][0]["conflict_reason"] == "SHELTER_CLOSED"
        print(docker("stats", "--no-stream", "--format", "{{.MemUsage}}", container))


def main():
    settings = Settings(
        _env_file=None,
        warmgrid_env="test",
        dynamodb_table="warmgrid-rie-" + uuid4().hex,
        dynamodb_endpoint_url="http://127.0.0.1:8001",
        ai_mode="mock",
        weather_mode="off",
    )
    table = connect(settings)
    initialize(table)
    try:
        check(table)
    finally:
        table.delete()


if __name__ == "__main__":
    main()

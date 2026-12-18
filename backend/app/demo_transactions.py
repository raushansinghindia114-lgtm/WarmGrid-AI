"""Bounded local demonstrations using a fresh, private DynamoDB Local table."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BoundedSemaphore
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Request

from .config import Settings
from .database import connect, initialize
from .errors import DomainError
from .models import AssistanceRequest, Shelter, ShelterPatch
from .proposals import PreviewInput, preview
from .reporting.api import local_only
from .repository import Store
from .reservations import Confirmation, confirm
from .services import edit_shelter

router = APIRouter()
slot = BoundedSemaphore(1)


def attempt(store: Store, proposal, settings: Settings):
    body = Confirmation(proposal_id=proposal.proposal_id, reviewer_id=uuid4(), human_approved=True)
    (pair,) = proposal.assignments
    try:
        outcome = confirm(store, body, str(uuid4()), settings)
        result = outcome.allocations[0].status
    except DomainError as exc:
        if exc.status != 409:
            raise
        result = exc.code
    return {"request_id": pair.request_id, "shelter_id": pair.shelter_id, "result": result}


def run(store: Store, settings: Settings, stale: bool):
    point = {"latitude": 28.6, "longitude": 77.2}
    first = store.shelters.create(
        Shelter(
            **point, name="Shelter A", address="Simulation", total_capacity=1, available_capacity=1
        )
    )
    if stale:
        store.shelters.create(
            Shelter(
                **(point | {"longitude": 77.201}),
                name="Shelter B",
                address="Simulation",
                total_capacity=1,
                available_capacity=1,
            )
        )
    proposals = []
    for _ in range(1 if stale else 2):
        row = store.requests.create(
            AssistanceRequest(**point, description="Simulation", people_count=1, status="REVIEWED")
        )
        proposals.append(
            preview(store, PreviewInput(strategy="greedy", request_ids=[row.id]), settings)
        )
    if stale:
        edit_shelter(store, first.id, ShelterPatch(status="CLOSED", available_capacity=0))
        attempts = [attempt(store, proposals[0], settings)]
        revised = preview(store, PreviewInput(strategy="greedy"), settings)
    else:
        barrier = Barrier(2, timeout=10)

        class RacingStore(Store):
            def commit(self, *args, **kwargs):
                barrier.wait()
                super().commit(*args, **kwargs)

        def compete(proposal):
            return attempt(RacingStore(connect(settings)), proposal, settings)

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(pool.map(compete, proposals))
        revised = None
    return {
        "simulation_mode": True,
        "attempts": attempts,
        "revised": revised,
        "shelters": list(store.shelters.records()),
        "confirmed": len(list(store.allocations.records())),
    }


@router.post("/api/v1/demo/transactions/{scenario}", tags=["Isolated demonstrations"])
def transaction_demo(scenario: Literal["last-bed", "stale"], request: Request):
    """Run a real race or stale approval exclusively on disposable loopback storage."""
    local_only(request)
    if not slot.acquire(blocking=False):
        raise DomainError("busy", "Another transaction demo is running.", 429)
    try:
        settings = request.app.state.settings.model_copy(
            update={"dynamodb_table": f"warmgrid-demo-{uuid4().hex}"}
        )
        table = connect(settings)
        initialize(table)
        try:
            return run(Store(table), settings, scenario == "stale")
        finally:
            table.delete()
    finally:
        slot.release()

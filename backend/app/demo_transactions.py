"""Bounded local demonstrations using a fresh, private DynamoDB Local table."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BoundedSemaphore, Timer
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import StrictBool

from .config import Settings
from .database import connect, initialize
from .errors import DomainError
from .models import AssistanceRequest, Model, Shelter, ShelterPatch
from .proposals import PreviewInput, preview
from .replanning import Previous, ReplanInput, replan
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
    return {
        "request_id": pair.request_id,
        "shelter_id": pair.shelter_id,
        "result": result,
    }


def run(store: Store, settings: Settings, stale: bool):
    point = {"latitude": 28.6, "longitude": 77.2}
    first = store.shelters.create(
        Shelter(
            **point,
            name="Shelter A",
            address="Simulation",
            total_capacity=1,
            available_capacity=1,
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
        original = proposals[0]
        pair = original.assignments[0]
        comparison = replan(
            store,
            ReplanInput(
                previous_proposal_id=original.proposal_id,
                previous=[
                    Previous(
                        request_id=pair.request_id,
                        shelter_id=pair.shelter_id,
                        distance_km=pair.distance_km,
                    )
                ],
            ),
            str(uuid4()),
            settings,
        )
        revised = comparison.proposal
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
        "original": proposals[0] if stale else None,
        "replanning_ms": comparison.replanning_ms if stale else None,
        "shelters": list(store.shelters.records()),
        "confirmed": len(list(store.allocations.records())),
    }


# Only the isolated lab keeps one temporary table open per local worker.
# Never derive a table name from client input.
pending: tuple[UUID, Settings] | None = None


class DemoAction(Model):
    action: Literal["start", "approve", "reset"] = "start"
    proposal_id: UUID | None = None
    human_approved: StrictBool | None = None


def discard(expected: UUID | None = None):
    global pending
    if pending and (expected is None or expected == pending[0]):
        connect(pending[1]).delete()
        pending = None


def expire(expected: UUID):
    with slot:
        discard(expected)


@router.post("/api/v1/demo/transactions/{scenario}", tags=["Isolated demonstrations"])
def transaction_demo(
    scenario: Literal["last-bed", "stale"],
    request: Request,
    body: DemoAction | None = None,
):
    """Race or deliberately invalidate a proposal on disposable loopback storage."""
    global pending
    local_only(request)
    body = body or DemoAction()
    if not slot.acquire(blocking=False):
        raise DomainError("busy", "Another transaction demo is running.", 429)
    try:
        if body.action != "start":
            if scenario != "stale" or not pending or body.proposal_id != pending[0]:
                raise DomainError("expired", "This demonstration ended. Start another simulation.")
            proposal_id, settings = pending
            if body.action == "reset":
                discard(proposal_id)
                return {"reset": True}
            if body.human_approved is not True:
                raise DomainError("approval_required", "Confirm the replacement first.", 422)
            store = Store(connect(settings))
            approval = Confirmation(
                proposal_id=proposal_id, reviewer_id=proposal_id, human_approved=True
            )
            result = confirm(store, approval, str(proposal_id), settings)
            return {
                "confirmed": len(result.allocations),
                "shelters": list(store.shelters.records()),
            }
        stale = scenario == "stale"
        if stale:
            discard()
        settings = request.app.state.settings.model_copy(
            update={"dynamodb_table": f"warmgrid-demo-{uuid4().hex}"}
        )
        table = connect(settings)
        initialize(table)
        try:
            result = run(Store(table), settings, stale)
            if stale and result["revised"].assignments:
                proposal_id = result["revised"].proposal_id
                timer = Timer(settings.proposal_ttl_seconds, expire, args=(proposal_id,))
                timer.daemon = True
                timer.start()
                pending = (proposal_id, settings)
            return result
        finally:
            if not pending or pending[1] != settings:
                table.delete()
    finally:
        slot.release()

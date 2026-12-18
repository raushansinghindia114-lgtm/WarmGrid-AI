"""Authoritative approval, release and durable idempotency for the local simulation."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field, StrictBool, model_validator

from .config import Settings
from .eligibility import Reason, check_pair
from .errors import DomainError
from .models import (
    Allocation,
    AllocationStatus,
    AssistanceRequest,
    AuditEvent,
    EventType,
    Model,
    Record,
    RequestStatus,
    Shelter,
    ShelterStatus,
    now,
)
from .proposal_repository import Snapshot
from .repository import Repository, Store


class Approval(Model):
    reviewer_id: UUID
    human_approved: StrictBool

    @model_validator(mode="after")
    def explicit(self):
        if not self.human_approved:
            raise ValueError("Human approval required")
        return self


class Confirmation(Approval):
    proposal_id: UUID
    request_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=20)


class Outcome(Model):
    data_source: Literal["SIMULATED"] = "SIMULATED"
    allocations: list[Allocation]


class Receipt(Record):
    fingerprint: str
    result: Outcome


@dataclass
class ReservationBatch:
    changes: list[tuple[Record, str]]
    creates: list[Record]
    allocations: list[Allocation]
    snapshot: Snapshot | None = None


def once(
    store: Store, action: str, key: str, body: Approval, operation: Callable[[], ReservationBatch]
) -> Outcome:
    """A receipt shares the atomic write with the operation it describes."""
    receipt_id = uuid5(NAMESPACE_URL, f"warmgrid/{body.reviewer_id}/{key}")
    fingerprint = sha256((action + body.model_dump_json()).encode()).hexdigest()
    repo = Repository(store.table, Receipt)

    def replay():
        try:
            receipt, _ = repo.read(receipt_id)
        except DomainError as exc:
            if exc.status == 404:
                return None
            raise
        if receipt.fingerprint != fingerprint:
            raise DomainError("key_reused", "Idempotency key already used with different input.")
        return receipt.result

    prior = replay()
    if prior:
        return prior
    try:
        batch = operation()
        result = Outcome(allocations=batch.allocations)
        batch.creates.append(Receipt(id=receipt_id, fingerprint=fingerprint, result=result))
        proposal = None
        if batch.snapshot is not None:
            proposal = (batch.snapshot, {a.request_id for a in batch.allocations})
        store.commit(batch.changes, batch.creates, [], proposal)
        return result
    except DomainError as exc:
        # A concurrent identical call may have committed between read and write.
        if exc.status == 409:
            prior = replay()
            if prior:
                return prior
        raise


def reserve(
    request: AssistanceRequest,
    shelter: Shelter,
    settings: Settings,
    allocation: Allocation | None = None,
    proposal_id: UUID | None = None,
    reviewer_id: UUID | None = None,
):
    """Apply one validated placement to transaction-local copies."""
    at = now()
    distance, reasons = check_pair(request, shelter, settings, at)
    if reasons:
        code = "capacity" if Reason.INSUFFICIENT_CAPACITY in reasons else "ineligible"
        raise DomainError(code, ", ".join(reasons))
    if allocation is None:
        allocation = Allocation(
            request_id=request.id,
            shelter_id=shelter.id,
            distance_km=distance,
            proposal_id=proposal_id,
        )
    elif (
        allocation.request_id != request.id
        or allocation.shelter_id != shelter.id
        or allocation.status != AllocationStatus.RECOMMENDED
    ):
        raise DomainError("invalid_recommendation", "Invalid recommendation.")

    allocation.status = AllocationStatus.APPROVED
    allocation.distance_km = distance
    allocation.reserved_people = request.people_count
    shelter.available_capacity -= request.people_count
    shelter.reserved_capacity += request.people_count
    if shelter.available_capacity == 0:
        shelter.status = ShelterStatus.FULL
    updated = AssistanceRequest.model_validate(
        {
            **request.model_dump(),
            "updated_at": at,
            "status": RequestStatus.ALLOCATED,
            "assigned_shelter_id": shelter.id,
            "assigned_volunteer_id": allocation.volunteer_id,
            "allocation_id": allocation.id,
        }
    )
    event = AuditEvent(
        entity_id=request.id,
        event_type=EventType.ALLOCATION_APPROVED,
        metadata={
            "allocation_id": str(allocation.id),
            "people": request.people_count,
            "reviewer_id": str(reviewer_id) if reviewer_id else "legacy-simulation",
            "proposal_id": str(proposal_id) if proposal_id else None,
        },
    )
    return updated, allocation, event


def confirm(store: Store, body: Confirmation, key: str, settings: Settings) -> Outcome:
    def prepare():
        snapshot = store.proposals.get(body.proposal_id)
        ids = set(body.request_ids or [])
        # An implicit "all" must never silently approve a smaller batch.
        if snapshot.status == "PARTIALLY_CONFIRMED" and (
            not ids or not ids.issubset(p.request_id for p in snapshot.pairs)
        ):
            raise DomainError(
                "stale_proposal", "Select only outstanding requests or preview again."
            )
        pairs = [p for p in snapshot.pairs if not ids or p.request_id in ids]
        if not 1 <= len(pairs) <= 20 or body.request_ids and len(pairs) != len(body.request_ids):
            raise DomainError(
                "invalid_selection", "Choose 1 to 20 distinct proposed requests.", 422
            )
        reserved = {
            a.request_id
            for a in store.allocations.records()
            if a.status == AllocationStatus.APPROVED
        }
        changes, creates, allocations = [], [], []
        inventory = {}
        for pair in pairs:
            if pair.request_id in reserved:
                raise DomainError("already_allocated", "Request already allocated.")
            request, request_rev = read_current(
                store.requests, pair.request_id, pair.request_revision
            )
            if pair.shelter_id not in inventory:
                inventory[pair.shelter_id] = read_current(
                    store.shelters, pair.shelter_id, pair.shelter_revision
                )
            shelter, _ = inventory[pair.shelter_id]
            updated, allocation, event = reserve(
                request,
                shelter,
                settings,
                proposal_id=body.proposal_id,
                reviewer_id=body.reviewer_id,
            )
            changes.append((updated, request_rev))
            creates.extend([allocation, event])
            allocations.append(allocation)
        changes.extend(inventory.values())
        return ReservationBatch(changes, creates, allocations, snapshot)

    return once(store, "confirm", key, body, prepare)


def read_current(repo: Repository, id: UUID, revision: UUID):
    try:
        record, current = repo.read(id)
    except DomainError as exc:
        if exc.status != 404:
            raise
    else:
        if current == str(revision):
            return record, current
    raise DomainError("stale_proposal", "Resources changed. Preview again.")


def release(
    store: Store, allocation_id: UUID, *, complete: bool = False, reviewer_id: UUID | None = None
):
    allocation, av = store.allocations.read(allocation_id)
    if allocation.status != AllocationStatus.APPROVED or not allocation.reserved_people:
        raise DomainError("not_active", "No active bed reservation.")
    request, rv = store.requests.read(allocation.request_id)
    shelter, sv = store.shelters.read(allocation.shelter_id)
    beds = allocation.reserved_people
    if (
        request.allocation_id != allocation_id
        or request.assigned_shelter_id != shelter.id
        or request.status not in (RequestStatus.ALLOCATED, RequestStatus.IN_PROGRESS)
        or (complete and request.status != RequestStatus.IN_PROGRESS)
        or request.people_count != beds
        or shelter.reserved_capacity < beds
    ):
        raise DomainError("reservation_mismatch", "Cannot release this reservation.")
    shelter.reserved_capacity -= beds
    shelter.available_capacity += beds
    if shelter.status == ShelterStatus.FULL:
        shelter.status = ShelterStatus.OPEN
    allocation.status = AllocationStatus.COMPLETED if complete else AllocationStatus.CANCELLED
    request.status = RequestStatus.COMPLETED if complete else RequestStatus.CANCELLED
    request.updated_at = now()
    event = AuditEvent(
        entity_id=request.id,
        event_type=EventType.ALLOCATION_COMPLETED if complete else EventType.ALLOCATION_CANCELLED,
        metadata={
            "allocation_id": str(allocation_id),
            "people": beds,
            "reviewer_id": str(reviewer_id) if reviewer_id else None,
        },
    )
    return ReservationBatch([(request, rv), (allocation, av), (shelter, sv)], [event], [allocation])


def cancel(store: Store, id: UUID, body: Approval, key: str) -> Outcome:
    return once(
        store, f"cancel/{id}", key, body, lambda: release(store, id, reviewer_id=body.reviewer_id)
    )

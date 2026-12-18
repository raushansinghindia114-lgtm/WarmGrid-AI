from collections import Counter
from uuid import UUID

from .config import Settings
from .errors import DomainError
from .models import (
    AllocationStatus,
    AssistanceRequest,
    AuditEvent,
    Dashboard,
    EventType,
    Shelter,
    ShelterPatch,
    ShelterStatus,
    StatusChange,
    Volunteer,
    VolunteerPatch,
    now,
)
from .models import RequestStatus as State
from .repository import Store
from .reservations import release, reserve

TRANSITIONS = {
    State.PENDING: {State.REVIEWED, State.CANCELLED},
    State.REVIEWED: {State.ALLOCATED, State.UNALLOCATED, State.CANCELLED},
    State.UNALLOCATED: {State.REVIEWED, State.CANCELLED},
    State.ALLOCATED: {State.IN_PROGRESS, State.CANCELLED},
    State.IN_PROGRESS: {State.COMPLETED, State.CANCELLED},
    State.CANCELLED: set(),
    State.COMPLETED: set(),
}


def edit_shelter(store: Store, id: UUID, patch: ShelterPatch) -> Shelter:
    old, revision = store.shelters.read(id)
    changes = patch.model_dump(exclude_unset=True)
    if old.status == ShelterStatus.FULL and changes.get("available_capacity", 0) > 0:
        changes.setdefault("status", ShelterStatus.OPEN)
    updated = Shelter.model_validate({**old.model_dump(), **changes, "last_updated": now()})
    return store.shelters.replace(updated, revision)


def edit_volunteer(store: Store, id: UUID, patch: VolunteerPatch) -> Volunteer:
    old, revision = store.volunteers.read(id)
    updated = Volunteer.model_validate({**old.model_dump(), **patch.model_dump(exclude_unset=True)})
    return store.volunteers.replace(updated, revision)


def available(volunteer: Volunteer) -> bool:
    return volunteer.availability and volunteer.active_assignments < volunteer.max_assignments


def validate_transition(request: AssistanceRequest, change: StatusChange) -> None:
    if change.status not in TRANSITIONS[request.status]:
        raise DomainError(
            "invalid_transition",
            f"Cannot move from {request.status} to {change.status}.",
        )


def change_status(
    store: Store, id: UUID, change: StatusChange, settings: Settings
) -> AssistanceRequest:
    request, revision = store.requests.read(id)
    validate_transition(request, change)

    if request.allocation_id:
        if change.status == State.CANCELLED:
            raise DomainError("use_cancellation", "Cancel through the reservation endpoint.")
        if change.status == State.COMPLETED:
            batch = release(store, request.allocation_id, complete=True)
            store.commit(batch.changes, batch.creates, [])
            return batch.changes[0][0]

    if change.status == State.ALLOCATED:
        # Backward-compatible review of Phase 2 hand-authored recommendations.
        proposal, version = store.allocations.read(change.allocation_id)
        if (
            proposal.request_id != id
            or proposal.status != AllocationStatus.RECOMMENDED
            or not proposal.volunteer_id
            or any(
                a.status == AllocationStatus.APPROVED
                for a in store.allocations.records(request_id=id)
            )
        ):
            raise DomainError("invalid_recommendation", "Invalid recommendation.")
        shelter, sv = store.shelters.read(proposal.shelter_id)
        volunteer, vv = store.volunteers.read(proposal.volunteer_id)
        if not available(volunteer):
            raise DomainError("unavailable", "Volunteer cannot accept this request.")
        updated, proposal, event = reserve(request, shelter, settings, allocation=proposal)
        store.transition(
            [(updated, revision), (proposal, version), (shelter, sv)],
            event,
            [(volunteer, vv)],
        )
        return updated

    updated, event = status_update(request, change)
    store.transition([(updated, revision)], event, [])
    return updated


def status_update(
    request: AssistanceRequest, change: StatusChange
) -> tuple[AssistanceRequest, AuditEvent]:
    """Prepare a simple status change after transition and reservation checks."""
    event = AuditEvent(
        entity_id=request.id,
        event_type=EventType.STATUS_CHANGED,
        metadata={"from": request.status.value, "to": change.status.value},
    )
    updated = AssistanceRequest.model_validate(
        {**request.model_dump(), "status": change.status, "updated_at": event.timestamp}
    )
    return updated, event


def dashboard(store: Store) -> Dashboard:
    shelters = list(store.shelters.records())
    volunteers = list(store.volunteers.records())
    counts = Counter(r.status for r in store.requests.records())
    return Dashboard(
        total_shelters=len(shelters),
        total_capacity=sum(s.total_capacity for s in shelters),
        available_capacity=sum(s.open_beds for s in shelters),
        unavailable_capacity=sum(s.unavailable_beds for s in shelters),
        occupied_capacity=sum(s.occupied_beds for s in shelters),
        reserved_capacity=sum(s.reserved_capacity for s in shelters),
        full_shelters=sum(s.status == ShelterStatus.FULL for s in shelters),
        total_requests=counts.total(),
        requests_by_status={state: counts[state] for state in State},
        total_volunteers=len(volunteers),
        available_volunteers=sum(available(v) for v in volunteers),
        recommendations=sum(
            a.status == AllocationStatus.RECOMMENDED for a in store.allocations.records()
        ),
    )

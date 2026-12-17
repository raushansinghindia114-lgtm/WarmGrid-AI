from collections import Counter
from uuid import UUID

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


def change_status(store: Store, id: UUID, change: StatusChange) -> AssistanceRequest:
    request, revision = store.requests.read(id)
    if change.status not in TRANSITIONS[request.status]:
        raise DomainError(
            "invalid_transition", f"Cannot move from {request.status} to {change.status}."
        )

    updates = []
    checks = []
    fields = request.model_dump()
    event = AuditEvent(
        entity_id=id,
        event_type=EventType.STATUS_CHANGED,
        metadata={"from": request.status.value, "to": change.status.value},
    )
    if change.status == State.ALLOCATED:
        proposal, version = store.allocations.read(change.allocation_id)
        if proposal.request_id != id or proposal.status != AllocationStatus.RECOMMENDED:
            raise DomainError(
                "invalid_recommendation", "Recommendation is not valid for this request."
            )
        shelter, shelter_rev = store.shelters.read(proposal.shelter_id)
        volunteer, volunteer_rev = store.volunteers.read(proposal.volunteer_id)
        if (
            shelter.status != ShelterStatus.OPEN
            or shelter.available_capacity < request.people_count
        ):
            raise DomainError("capacity", "Shelter cannot accommodate this group.")
        if not available(volunteer):
            raise DomainError("unavailable", "Volunteer cannot accept this request.")
        # Record human review only. There is no reservation or dispatch in this phase.
        checks.extend([(shelter, shelter_rev), (volunteer, volunteer_rev)])
        fields.update(assigned_shelter_id=shelter.id, assigned_volunteer_id=volunteer.id)
        proposal.status = AllocationStatus.APPROVED
        updates.append((proposal, version))
        event.event_type = EventType.ALLOCATION_APPROVED
        event.metadata["allocation_id"] = str(proposal.id)

    updated = AssistanceRequest.model_validate(
        {
            **fields,
            "status": change.status,
            "updated_at": event.timestamp,
        }
    )
    updates.append((updated, revision))
    store.transition(updates, event, checks)
    return updated


def dashboard(store: Store) -> Dashboard:
    shelters = list(store.shelters.records())
    volunteers = list(store.volunteers.records())
    counts = Counter(r.status for r in store.requests.records())
    return Dashboard(
        total_shelters=len(shelters),
        total_capacity=sum(s.total_capacity for s in shelters),
        available_capacity=sum(
            s.available_capacity for s in shelters if s.status == ShelterStatus.OPEN
        ),
        full_shelters=sum(s.status == ShelterStatus.FULL for s in shelters),
        total_requests=counts.total(),
        requests_by_status={state: counts[state] for state in State},
        total_volunteers=len(volunteers),
        available_volunteers=sum(available(v) for v in volunteers),
        recommendations=sum(
            a.status == AllocationStatus.RECOMMENDED for a in store.allocations.records()
        ),
    )

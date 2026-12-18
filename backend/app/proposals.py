"""Build an explainable plan and persist only its expiring confirmation metadata."""

from uuid import UUID, uuid4

from pydantic import Field

from .config import Settings
from .engine import Plan, plan
from .errors import DomainError
from .models import AllocationStatus, Model, RequestStatus, Strategy, Timestamp, now
from .proposal_repository import MAX_PAIRS, Pair, Snapshot
from .repository import Store


class PreviewInput(Model):
    strategy: Strategy = "optimized"
    request_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=MAX_PAIRS)


class Preview(Plan):
    proposal_id: UUID
    expires_at: Timestamp


def preview(store: Store, body: PreviewInput, settings: Settings) -> Preview:
    result, snapshot, _, _, _ = build_preview(store, body, settings)
    store.proposals.create(snapshot)
    return result


def build_preview(store: Store, body: PreviewInput, settings: Settings):
    """Use the same versioned inputs for the plan, comparison and confirmation."""
    ids = set(body.request_ids or [])
    if len(ids) != len(body.request_ids or []):
        raise DomainError("duplicate_request", "Supply unique request IDs.", 422)
    requests = {
        r.id: (r, v)
        for r, v in store.requests.snapshots()
        if (r.id in ids if ids else r.status == RequestStatus.REVIEWED)
    }
    if ids - requests.keys():
        raise DomainError("not_found", "One or more requests were not found.", 404)
    shelters = {s.id: (s, v) for s, v in store.shelters.snapshots()}
    if len(requests) > MAX_PAIRS or len(shelters) > 1000 or len(requests) * len(shelters) > 60000:
        raise DomainError("workload_limit", "Reduce the number of requests or shelters.", 422)
    active = {
        a.request_id for a in store.allocations.records() if a.status == AllocationStatus.APPROVED
    }
    result = plan(
        [r for r, _ in requests.values()],
        [s for s, _ in shelters.values()],
        body.strategy,
        settings,
        confirmed=active,
    )
    created = now().replace(microsecond=0)
    snapshot = Snapshot(
        id=uuid4(),
        created_at=created,
        expires_at=int(created.timestamp()) + settings.proposal_ttl_seconds,
        strategy=body.strategy,
        status="PENDING",
        pairs=tuple(
            Pair(
                request_id=a.request_id,
                request_revision=requests[a.request_id][1],
                shelter_id=a.shelter_id,
                shelter_revision=shelters[a.shelter_id][1],
            )
            for a in result.assignments
        ),
    )
    response = Preview(**result.model_dump(), proposal_id=snapshot.id, expires_at=snapshot.expiry)
    return response, snapshot, requests, shelters, active

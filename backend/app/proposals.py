"""A bounded, single-process preview book. No database writes or bed holds."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Lock
from uuid import UUID, uuid4

from pydantic import Field

from .config import Settings
from .engine import Plan, Strategy, plan
from .errors import DomainError
from .models import AllocationStatus, Model, RequestStatus, Timestamp, now
from .repository import Store


class PreviewInput(Model):
    strategy: Strategy = "optimized"
    request_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=1000)


class Preview(Plan):
    proposal_id: UUID
    expires_at: Timestamp


@dataclass(frozen=True)
class Pair:
    request_id: UUID
    request_revision: str
    shelter_id: UUID
    shelter_revision: str


@dataclass(frozen=True)
class Snapshot:
    expires_at: datetime
    pairs: tuple[Pair, ...]


class Proposals:
    def __init__(self):
        self._entries: dict[UUID, Snapshot] = {}
        self._lock = Lock()

    def get(self, proposal_id: UUID) -> Snapshot:
        with self._lock:
            proposal = self._entries.get(proposal_id)
        if not proposal or proposal.expires_at <= now():
            raise DomainError("stale_proposal", "Proposal expired or unavailable. Preview again.")
        return proposal

    def preview(self, store: Store, body: PreviewInput, settings: Settings) -> Preview:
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
        if len(requests) > 1000 or len(shelters) > 1000 or len(requests) * len(shelters) > 60000:
            raise DomainError("workload_limit", "Reduce the number of requests or shelters.", 422)
        active = {
            a.request_id
            for a in store.allocations.records()
            if a.status == AllocationStatus.APPROVED
        }
        result = plan(
            [r for r, _ in requests.values()],
            [s for s, _ in shelters.values()],
            body.strategy,
            settings,
            confirmed=active,
        )
        pairs = tuple(
            Pair(a.request_id, requests[a.request_id][1], a.shelter_id, shelters[a.shelter_id][1])
            for a in result.assignments
        )
        proposal_id = uuid4()
        expiry = now() + timedelta(seconds=settings.proposal_ttl_seconds)
        with self._lock:
            if len(self._entries) >= 256:
                del self._entries[next(iter(self._entries))]
            self._entries[proposal_id] = Snapshot(expiry, pairs)
        return Preview(**result.model_dump(), proposal_id=proposal_id, expires_at=expiry)

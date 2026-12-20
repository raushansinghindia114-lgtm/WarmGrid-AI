"""Re-evaluate one rejected batch without reserving or releasing any beds."""

from hashlib import sha256
from time import perf_counter
from typing import Literal
from uuid import UUID

from boto3.dynamodb.conditions import Attr
from pydantic import Field

from .config import Settings
from .eligibility import check_pair
from .errors import DomainError
from .models import Model, now
from .proposal_repository import proposal_item
from .proposals import Preview, PreviewInput, build_preview
from .repository import Store, transaction_condition
from .sandbox import scoped_item


class Previous(Model):
    request_id: UUID
    shelter_id: UUID
    distance_km: float = Field(ge=0, le=20016)


class ReplanInput(Model):
    previous_proposal_id: UUID
    # Display history only. TTL can remove the snapshot before a client gets its 409.
    previous: list[Previous] = Field(min_length=1, max_length=20)


class Change(Model):
    request_id: UUID
    people_count: int
    previous_shelter_id: UUID
    previous_distance_km: float
    previous_available: int | None
    suggested_shelter_id: UUID | None
    updated_distance_km: float | None
    available_capacity: int | None
    conflict_reason: str
    explanation: str


class ReplanResult(Model):
    previous_proposal_id: UUID
    replacement_proposal_id: UUID | None
    affected_request_ids: list[UUID]
    changes: list[Change]
    proposal: Preview
    replanning_ms: float
    human_approval_required: Literal[True] = True


MESSAGES = {
    "ALREADY_ALLOCATED": "This group already has a reservation. It stays in place.",
    "INVALID_REQUEST_STATUS": "This request is no longer awaiting placement.",
    "SHELTER_CLOSED": "This shelter has closed.",
    "INSUFFICIENT_CAPACITY": "There are too few beds for the whole group.",
    "STALE_DATA": "The inventory observation is out of date.",
    "MISSING_FACILITIES": "A required facility is no longer available.",
    "MISSING_LOCATION": "The location could not be verified.",
    "ACCESSIBILITY_UNAVAILABLE": "Required access is no longer available.",
    "DISTANCE_EXCEEDED": "The shelter exceeds the allowed distance.",
    "EXPIRED": "The previous proposal expired.",
    "UNAVAILABLE": "The earlier proposal is no longer available.",
    "REMOVED": "The previous shelter is unavailable.",
    "CHANGED": "The inventory or request changed after preview.",
    "BATCH": "The previous batch could not be confirmed.",
}


def replan(store: Store, body: ReplanInput, key: str, settings: Settings) -> ReplanResult:
    started = perf_counter()
    ids = [p.request_id for p in body.previous]
    if len(set(ids)) != len(ids):
        raise DomainError("invalid_selection", "Select each group once.", 422)
    table = store.table
    client = table.meta.client
    receipt = {"kind": "Replan", "id": sha256(key.encode()).hexdigest()}
    digest = sha256(body.model_dump_json().encode()).hexdigest()

    def replay():
        row = table.get_item(Key=receipt, ConsistentRead=True).get("Item")
        if row is None:
            return None
        if row["fingerprint"] != digest:
            raise DomainError("key_reused", "Use a new key for a different comparison.")
        return ReplanResult.model_validate_json(row["response"])

    if prior := replay():
        return prior
    old = store.proposals.lookup(body.previous_proposal_id)
    pairs = {p.request_id: p for p in old.pairs} if old else {}
    if old and any(
        p.request_id not in pairs or pairs[p.request_id].shelter_id != p.shelter_id
        for p in body.previous
    ):
        raise DomainError("invalid_selection", "Review the remaining groups and preview again.")
    plan, snapshot, requests, shelters, active = build_preview(
        store, PreviewInput(request_ids=ids), settings
    )
    at = now()
    alternatives = {a.request_id: a for a in plan.assignments}
    changes = []
    for before in body.previous:
        row, revision = requests[before.request_id]
        pair = pairs.get(row.id)
        site, version = shelters.get(before.shelter_id, (None, None))
        if not site:
            reason = "REMOVED"
        else:
            _, reasons = check_pair(row, site, settings, at, row.id in active)
            if reasons:
                reason = reasons[0].value
            elif not old:
                reason = "UNAVAILABLE"
            elif old.expires_at <= at.timestamp():
                reason = "EXPIRED"
            elif str(pair.request_revision) != revision or str(pair.shelter_revision) != version:
                reason = "CHANGED"
            else:
                reason = "BATCH"
        after = alternatives.get(row.id)
        changes.append(
            Change(
                request_id=row.id,
                people_count=row.people_count,
                previous_shelter_id=before.shelter_id,
                previous_distance_km=before.distance_km,
                previous_available=site.open_beds if site else None,
                suggested_shelter_id=after.shelter_id if after else None,
                updated_distance_km=after.distance_km if after else None,
                available_capacity=shelters[after.shelter_id][0].open_beds if after else None,
                conflict_reason=reason,
                explanation=MESSAGES[reason],
            )
        )
    result = ReplanResult(
        previous_proposal_id=body.previous_proposal_id,
        replacement_proposal_id=plan.proposal_id if plan.assignments else None,
        affected_request_ids=ids,
        changes=changes,
        proposal=plan,
        replanning_ms=round((perf_counter() - started) * 1000, 2),
    )
    # Only the winner of a duplicate race publishes a proposal. Its short-lived
    # response receipt contains no incident text, coordinates or reviewer data.
    items = [
        {
            **receipt,
            "fingerprint": digest,
            "response": result.model_dump_json(),
            "expires_at": snapshot.expires_at + 3600,
        }
    ]
    if plan.assignments:
        items.append(proposal_item(snapshot))
    try:
        client.transact_write_items(
            TransactItems=[
                {
                    "Put": {
                        "TableName": table.name,
                        "Item": scoped_item(table, item),
                        **transaction_condition(Attr("id").not_exists()),
                    }
                }
                for item in items
            ]
        )
    except client.exceptions.TransactionCanceledException as exc:
        if prior := replay():
            return prior
        raise DomainError("conflict", "Comparison interrupted. Recompute when ready.") from exc
    return result

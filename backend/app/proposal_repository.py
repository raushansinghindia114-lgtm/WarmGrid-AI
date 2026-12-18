"""Shared proposal metadata. No inventory, personal data or solver output is copied."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from boto3.dynamodb.conditions import Attr
from pydantic import Field, TypeAdapter

from .errors import DomainError, Duplicate
from .models import Model, Strategy, Timestamp, now

MAX_PAIRS = 1000
# The only variable-sized attribute is a JSON string. Leave ample room for keys
# and the bounded scalar attributes below DynamoDB's 400 KiB item limit.
MAX_PAIRS_BYTES = 320 * 1024


class Pair(Model):
    request_id: UUID
    request_revision: UUID
    shelter_id: UUID
    shelter_revision: UUID


class Snapshot(Model):
    id: UUID
    strategy: Strategy
    created_at: Timestamp
    expires_at: int
    status: Literal["PENDING", "PARTIALLY_CONFIRMED", "CONFIRMED"]
    pairs: tuple[Pair, ...] = Field(max_length=MAX_PAIRS)

    @property
    def expiry(self) -> datetime:
        return datetime.fromtimestamp(self.expires_at, UTC)


_pairs = TypeAdapter(tuple[Pair, ...])


def _encode(pairs: tuple[Pair, ...]) -> str:
    encoded = _pairs.dump_json(pairs)
    if len(encoded) > MAX_PAIRS_BYTES:
        raise DomainError("proposal_too_large", "Preview fewer requests.", 422)
    return encoded.decode()


def proposal_item(snapshot: Snapshot) -> dict:
    return {
        "kind": "Proposal",
        **snapshot.model_dump(mode="json", exclude={"pairs"}),
        "pairs": _encode(snapshot.pairs),
    }


class ProposalRepository:
    def __init__(self, table):
        self.table = table

    def create(self, snapshot: Snapshot) -> None:
        try:
            self.table.put_item(
                Item=proposal_item(snapshot), ConditionExpression=Attr("id").not_exists()
            )
        except self.table.meta.client.exceptions.ConditionalCheckFailedException as exc:
            raise Duplicate() from exc

    def lookup(self, proposal_id: UUID) -> Snapshot | None:
        """Historical lookup for comparison only. Never authorizes a reservation."""
        key = {"kind": "Proposal", "id": str(proposal_id)}
        row = self.table.get_item(Key=key, ConsistentRead=True).get("Item")
        if not row:
            return None
        try:
            if not isinstance(row["expires_at"], (int, Decimal)):
                raise TypeError("TTL must be numeric")
            snapshot = Snapshot.model_validate(
                {
                    "id": row["id"],
                    "strategy": row["strategy"],
                    "status": row["status"],
                    "created_at": row["created_at"],
                    "expires_at": row["expires_at"],
                    "pairs": _pairs.validate_json(row["pairs"]),
                }
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise DomainError("invalid_record", "Invalid stored proposal.", 503) from exc
        return snapshot

    def get(self, proposal_id: UUID) -> Snapshot:
        snapshot = self.lookup(proposal_id)
        if not snapshot:
            raise DomainError("stale_proposal", "Proposal unavailable. Preview again.")
        if snapshot.expires_at <= now().timestamp():
            raise DomainError("stale_proposal", "Proposal expired. Preview again.")
        if snapshot.status == "CONFIRMED":
            raise DomainError("already_confirmed", "Proposal already confirmed.")
        return snapshot

    @staticmethod
    def consumption(snapshot: Snapshot, selected: set[UUID]):
        """Return a conditional replacement for the reservation transaction only."""
        checked_at = int(now().timestamp())
        if snapshot.expires_at <= checked_at:
            raise DomainError("stale_proposal", "Proposal expired. Preview again.")
        remaining = tuple(p for p in snapshot.pairs if p.request_id not in selected)
        if not selected or len(snapshot.pairs) - len(remaining) != len(selected):
            raise DomainError("stale_proposal", "Selection is no longer available.")
        updated = snapshot.model_copy(
            update={
                "pairs": remaining,
                "status": "PARTIALLY_CONFIRMED" if remaining else "CONFIRMED",
            }
        )
        # The remaining pairs are the optimistic version. Compare them even when
        # two concurrent subset approvals would both leave PARTIALLY_CONFIRMED.
        condition = (
            Attr("status").eq(snapshot.status)
            & Attr("pairs").eq(_encode(snapshot.pairs))
            & Attr("expires_at").eq(snapshot.expires_at)
            & Attr("expires_at").gt(checked_at)
        )
        return proposal_item(updated), condition

"""One DynamoDB repository for each record type. Revisions stay private."""

from collections.abc import Iterator
from itertools import islice
from uuid import UUID, uuid4

from boto3.dynamodb.conditions import Attr, ConditionExpressionBuilder, Key
from pydantic import ValidationError

from .errors import Conflict, DomainError, Duplicate
from .models import (
    Allocation,
    AssistanceRequest,
    AuditEvent,
    Page,
    Record,
    Shelter,
    Volunteer,
)
from .proposal_repository import ProposalRepository, Snapshot
from .sandbox import SessionTable, scoped_item, scoped_key, version_check


def item_for(record: Record) -> dict:
    kind = type(record).__name__
    item = {
        "kind": kind,
        "id": str(record.id),
        "revision": str(uuid4()),
        "payload": record.model_dump_json(),
    }
    if isinstance(record, Volunteer):
        item["bucket"] = f"{kind}#{record.availability}"
    elif isinstance(record, (Shelter, AssistanceRequest, Allocation)):
        item["bucket"] = f"{kind}#{record.status}"
    return item


class Repository[T: Record]:
    def __init__(self, table, model: type[T]):
        self.table = table
        self.client = table.meta.client
        self.model = model
        self.kind = model.__name__

    def key(self, record_id: UUID) -> dict:
        return {"kind": self.kind, "id": str(record_id)}

    def decode(self, item: dict) -> T:
        try:
            record = self.model.model_validate_json(item["payload"])
            if item["id"] != str(record.id) or not item["revision"]:
                raise ValueError("Mismatched record")
            return record
        except (KeyError, ValueError, ValidationError) as exc:
            raise DomainError("invalid_record", "Stored record failed validation.", 503) from exc

    def read(self, record_id: UUID) -> tuple[T, str]:
        result = self.table.get_item(Key=self.key(record_id), ConsistentRead=True)
        if "Item" not in result:
            raise DomainError("not_found", f"{self.kind} not found.", 404)
        item = result["Item"]
        return self.decode(item), item["revision"]

    def create(self, record: T) -> T:
        try:
            self.table.put_item(Item=item_for(record), ConditionExpression=Attr("id").not_exists())
        except self.client.exceptions.ConditionalCheckFailedException as exc:
            raise Duplicate() from exc
        return record

    def replace(self, record: T, revision: str) -> T:
        try:
            self.table.put_item(
                Item=item_for(record), ConditionExpression=version_check(self.table, record, revision)
            )
        except self.client.exceptions.ConditionalCheckFailedException as exc:
            raise Conflict() from exc
        return record

    def delete(self, record_id: UUID, revision: str) -> None:
        try:
            self.table.delete_item(
                Key=self.key(record_id), ConditionExpression=Attr("revision").eq(revision)
            )
        except self.client.exceptions.ConditionalCheckFailedException as exc:
            raise Conflict() from exc

    def snapshots(
        self, *, state=None, cursor: UUID | None = None, page_size: int = 100, **filters
    ) -> Iterator[tuple[T, str]]:
        if isinstance(self.table, SessionTable):
            for item in self.table.rows(self.kind):
                if cursor and item["id"] <= str(cursor):
                    continue
                row = self.decode(item)
                if state is not None and getattr(row, "status", getattr(row, "availability", None)) != state:
                    continue
                if all(v is None or getattr(row, k) == v for k, v in filters.items()):
                    yield row, item["revision"]
            return
        options = {"TableName": self.table.name}
        if state is None:
            condition = Key("kind").eq(self.kind)
            options["ConsistentRead"] = True
        else:
            condition = Key("bucket").eq(f"{self.kind}#{state}")
            options["IndexName"] = "by_state"
        if cursor is not None:
            condition &= Key("id").gt(str(cursor))

        pages = self.client.get_paginator("query").paginate(
            **options, KeyConditionExpression=condition, PaginationConfig={"PageSize": page_size}
        )
        for page in pages:
            for item in page["Items"]:
                row = self.decode(item)
                if all(v is None or getattr(row, k) == v for k, v in filters.items()):
                    yield row, item["revision"]

    def records(self, **filters) -> Iterator[T]:
        for row, _ in self.snapshots(**filters):
            yield row

    def page(self, limit: int, cursor: UUID | None, **filters) -> Page[T]:
        rows = self.records(cursor=cursor, page_size=limit + 1, **filters)
        batch = list(islice(rows, limit + 1))
        next_id = batch[limit - 1].id if len(batch) > limit else None
        return Page[self.model](items=batch[:limit], next_cursor=next_id)


def transaction_condition(condition) -> dict:
    # Transaction items have independent expression namespaces.
    expression = ConditionExpressionBuilder().build_expression(condition)
    result = {
        "ConditionExpression": expression.condition_expression,
        "ExpressionAttributeNames": expression.attribute_name_placeholders,
    }
    if expression.attribute_value_placeholders:
        result["ExpressionAttributeValues"] = expression.attribute_value_placeholders
    return result


class Store:
    def __init__(self, table):
        self.table = table
        self.shelters = Repository(table, Shelter)
        self.requests = Repository(table, AssistanceRequest)
        self.volunteers = Repository(table, Volunteer)
        self.allocations = Repository(table, Allocation)
        self.events = Repository(table, AuditEvent)
        self.proposals = ProposalRepository(table)

    def transition(
        self, updates: list[tuple[Record, str]], event: AuditEvent, checks: list[tuple[Record, str]]
    ) -> None:
        """Commit status and audit together, checking all read revisions."""
        self.commit(updates, [event], checks)

    def commit(
        self,
        updates: list[tuple[Record, str]],
        creates: list[Record],
        checks: list[tuple[Record, str]],
        proposal: tuple[Snapshot, set[UUID]] | None = None,
    ) -> None:
        """Check versions and absent keys inside the same atomic transaction."""
        operations = []
        for record, revision in updates:
            operations.append(
                {
                    "Put": {
                        "TableName": self.table.name,
                        "Item": scoped_item(self.table, item_for(record)),
                        **transaction_condition(version_check(self.table, record, revision)),
                    }
                }
            )
        for record, revision in checks:
            operations.append(
                {
                    "ConditionCheck": {
                        "TableName": self.table.name,
                        "Key": scoped_key(self.table, {"kind": type(record).__name__, "id": str(record.id)}),
                        **transaction_condition(version_check(self.table, record, revision)),
                    }
                }
            )
        for record in creates:
            operations.append(
                {
                    "Put": {
                        "TableName": self.table.name,
                        "Item": scoped_item(self.table, item_for(record)),
                        **transaction_condition(Attr("id").not_exists()),
                    }
                }
            )
        if proposal is not None:
            item, condition = self.proposals.consumption(*proposal)
            operations.append(
                {
                    "Put": {
                        "TableName": self.table.name,
                        "Item": scoped_item(self.table, item),
                        **transaction_condition(condition),
                    }
                }
            )
        client = self.table.meta.client
        try:
            client.transact_write_items(TransactItems=operations)
        except client.exceptions.TransactionCanceledException as exc:
            if any(
                reason.get("Code") in {"ConditionalCheckFailed", "TransactionConflict"}
                for reason in exc.response.get("CancellationReasons", [])
            ):
                raise Conflict() from exc
            raise

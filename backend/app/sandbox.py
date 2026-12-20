"""Copy-on-write synthetic session. Only opaque, expiring partitions can be mutated."""

import re
from datetime import UTC, datetime
from hashlib import sha256
from time import time
from uuid import NAMESPACE_URL, uuid5

from boto3.dynamodb.conditions import Attr

from .errors import DomainError

LIFETIME = 7200
HEADER = "X-WarmGrid-Session"


def session_token(request):
    token = request.headers.get(HEADER)
    if token is None:
        return None
    if not re.fullmatch(r"[0-9]{10}\.[0-9a-f]{32}", token):
        raise DomainError("bad_session", "Invalid simulation session.", 400)
    age = time() - int(token[:10])
    if age < -60 or age >= LIFETIME:
        raise DomainError(
            "expired_session", "Session expired. Reload to start again.", 410
        )
    return token


class SessionTable:
    def __init__(self, table, token):
        from .seed import fixtures

        self.table = table
        self.name = table.name
        self.meta = table.meta
        self.prefix = "Sim#" + sha256(token.encode()).hexdigest() + "#"
        start = int(token[:10])
        self.expires = start + LIFETIME
        self.base = {}
        for row in fixtures(datetime.fromtimestamp(start, UTC)):
            key = (type(row).__name__, str(row.id))
            self.base[key] = {
                "id": key[1],
                "revision": str(uuid5(NAMESPACE_URL, self.prefix + key[1])),
                "payload": row.model_dump_json(),
            }

    def get_item(self, *, Key, **kwargs):
        result = self.table.get_item(Key=scoped_key(self, Key), **kwargs)
        if "Item" not in result:
            original = self.base.get((Key["kind"], Key["id"]))
            if original:
                return {"Item": original}
        return result

    def put_item(self, *, Item, **kwargs):
        return self.table.put_item(Item=scoped_item(self, Item), **kwargs)

    def rows(self, kind):
        from boto3.dynamodb.conditions import Key

        rows = {i: row for (k, i), row in self.base.items() if k == kind}
        pages = self.meta.client.get_paginator("query").paginate(
            TableName=self.name,
            ConsistentRead=True,
            KeyConditionExpression=Key("kind").eq(self.prefix + kind),
        )
        for page in pages:
            rows.update((item["id"], item) for item in page["Items"])
        return sorted(rows.values(), key=lambda r: r["id"])


def scoped_key(table, key):
    if isinstance(table, SessionTable):
        return {**key, "kind": table.prefix + key["kind"]}
    return key


def scoped_item(table, item):
    if not isinstance(table, SessionTable):
        return item
    result = scoped_key(table, item)
    result.pop(
        "bucket", None
    )  # Never mix browser sessions into the shared state index.
    result["expires_at"] = min(table.expires, item.get("expires_at", table.expires))
    return result


def version_check(table, record, revision):
    if isinstance(table, SessionTable):
        original = table.base.get((type(record).__name__, str(record.id)))
        if original and original["revision"] == revision:
            return Attr("id").not_exists()
    return Attr("revision").eq(revision)

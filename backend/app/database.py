"""Explicit cloud or emulator connection and idempotent schema management."""

import secrets

import boto3
from botocore.config import Config
from botocore.session import Session

from .config import Settings


def connect(settings: Settings):
    settings.validate_runtime()
    if settings.warmgrid_env == "production":
        return (
            boto3.Session(region_name=settings.aws_region)
            .resource(
                "dynamodb",
                config=Config(
                    connect_timeout=2,
                    read_timeout=4,
                    retries={"mode": "standard", "total_max_attempts": 2},
                    ignore_configured_endpoint_urls=True,
                ),
            )
            .Table(settings.dynamodb_table)
        )

    # DynamoDB Local still checks signature format. Never send real credentials
    # to an emulator or require an AWS login to use the shared local database.
    session = Session(profile=settings.aws_profile)
    # Supply an empty, in-memory profile if the local user has no AWS config.
    session.full_config["profiles"].setdefault(settings.aws_profile, {})
    sdk = boto3.Session(
        botocore_session=session,
        region_name=settings.aws_region,
        aws_access_key_id=secrets.token_hex(10),
        aws_secret_access_key=secrets.token_hex(20),
    )
    return sdk.resource(
        "dynamodb",
        endpoint_url=settings.dynamodb_endpoint_url,
        config=Config(
            connect_timeout=2,
            read_timeout=5,
            retries={"total_max_attempts": 2},
            proxies={},
            ignore_configured_endpoint_urls=True,
        ),
    ).Table(settings.dynamodb_table)


def key_schema(partition: str) -> list[dict]:
    return [
        {"AttributeName": partition, "KeyType": "HASH"},
        {"AttributeName": "id", "KeyType": "RANGE"},
    ]


def initialize(table) -> None:
    if table.name.startswith("warmgrid-public-"):
        raise RuntimeError("Use infrastructure provisioning for public tables")
    client = table.meta.client
    try:
        client.create_table(
            TableName=table.name,
            AttributeDefinitions=[
                {"AttributeName": name, "AttributeType": "S"}
                for name in ("kind", "id", "bucket")
            ],
            KeySchema=key_schema("kind"),
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "by_state",
                    "KeySchema": key_schema("bucket"),
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
    except client.exceptions.ResourceInUseException:
        pass
    client.get_waiter("table_exists").wait(
        TableName=table.name, WaiterConfig={"Delay": 1, "MaxAttempts": 30}
    )
    schema = client.describe_table(TableName=table.name)["Table"]
    indexes = {g["IndexName"]: g for g in schema.get("GlobalSecondaryIndexes", [])}
    state = indexes.get("by_state", {})
    if (
        schema["KeySchema"] != key_schema("kind")
        or state.get("KeySchema") != key_schema("bucket")
        or state.get("Projection", {}).get("ProjectionType") != "ALL"
    ):
        raise RuntimeError("Incompatible WarmGrid schema. Select a new DYNAMODB_TABLE.")
    ensure_proposal_ttl(table)


def ensure_proposal_ttl(table) -> None:
    """Enable TTL on fresh and existing tables without changing another TTL policy."""
    client = table.meta.client
    description = client.describe_time_to_live(TableName=table.name)[
        "TimeToLiveDescription"
    ]
    status = description["TimeToLiveStatus"]
    if status == "DISABLED":
        client.update_time_to_live(
            TableName=table.name,
            TimeToLiveSpecification={"AttributeName": "expires_at", "Enabled": True},
        )
    elif (
        status not in {"ENABLED", "ENABLING"}
        or description.get("AttributeName") != "expires_at"
    ):
        raise RuntimeError(
            "Incompatible DynamoDB TTL configuration. Expected expires_at."
        )

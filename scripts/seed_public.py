"""One-time operator import for the approved Sydney synthetic demonstration."""

import argparse
from collections import Counter

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.config import Config

from backend.app.repository import item_for
from backend.app.seed import fixtures

TABLE = "warmgrid-public-synthetic"
STACK = "warmgrid-public"


def populate(table, reference):
    records = list(fixtures(reference))
    items = [item_for(record) for record in records]
    counts = Counter(item["kind"] for item in items)
    if counts != {"Shelter": 30, "Volunteer": 20, "Allocation": 5, "AssistanceRequest": 50}:
        raise ValueError("Unexpected synthetic fixture inventory")
    target = {(item["kind"], item["id"]): item["payload"] for item in items}

    def inventory():
        response = table.scan(ConsistentRead=True)
        if "LastEvaluatedKey" in response:
            raise ValueError("Unexpected table size")
        return {(row["kind"], row["id"]): row["payload"] for row in response["Items"]}

    before = inventory()
    if not before.items() <= target.items():
        raise ValueError("Existing inventory differs. Refusing to import.")
    for item in items:
        if (item["kind"], item["id"]) not in before:
            table.put_item(Item=item, ConditionExpression=Attr("id").not_exists())
    if inventory() != target:
        raise ValueError("Inventory did not match reviewed fixtures")
    print(dict(counts), "inserted", len(items) - len(before))
    sites = [r for r in records if hasattr(r, "total_capacity")]
    print(
        "Available",
        sum(r.available_capacity for r in sites),
        "total",
        sum(r.total_capacity for r in sites),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-project", required=True)
    args = parser.parse_args()
    session = boto3.Session(profile_name="warmgrid", region_name="ap-southeast-2")
    config = Config(
        ignore_configured_endpoint_urls=True, retries={"mode": "standard", "max_attempts": 6}
    )
    if (
        session.client("sts", config=config).get_caller_identity()["Account"]
        != args.confirm_project
    ):
        parser.error("Unexpected project")
    cf = session.client("cloudformation", config=config)
    stack = cf.describe_stacks(StackName=STACK)["Stacks"][0]
    resource = cf.describe_stack_resource(StackName=STACK, LogicalResourceId="Inventory")
    if (
        stack["StackStatus"] not in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}
        or resource["StackResourceDetail"]["PhysicalResourceId"] != TABLE
    ):
        parser.error("Unexpected deployment")
    table = session.resource("dynamodb", config=config).Table(TABLE)
    populate(table, stack["CreationTime"])


if __name__ == "__main__":
    main()

"""Real DynamoDB Local only. Force two sessions to finish reading before either writes."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from app.config import Settings
from app.database import connect, initialize
from app.errors import DomainError
from app.models import AssistanceRequest, Shelter
from app.proposals import PreviewInput, Proposals
from app.repository import Store
from app.reservations import Approval, Confirmation, cancel, confirm

pytestmark = pytest.mark.skipif(
    os.getenv("WARMGRID_TEST_LOCAL") != "1",
    reason="set WARMGRID_TEST_LOCAL=1 for loopback DynamoDB",
)


@pytest.fixture
def local():
    settings = Settings(dynamodb_table=f"warmgrid-race-{uuid4().hex}")
    table = connect(settings)
    initialize(table)
    try:
        yield Store(table), settings
    finally:
        table.delete()


def race(settings, operation):
    barrier = Barrier(2, timeout=15)

    def worker(i):
        db = Store(connect(settings))
        write = db.commit

        def synchronized(*args):
            barrier.wait()
            write(*args)

        db.commit = synchronized
        try:
            return operation(db, i)
        except DomainError as exc:
            assert exc.status == 409
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(worker, [0, 1]))


@pytest.mark.parametrize("case", ["last_bed", "same_request", "same_key", "cancel"])
def test_transactions(local, case, shelter_data, position):
    db, settings = local
    db.shelters.create(Shelter(**(shelter_data | {"available_capacity": 1})))
    requests = [
        db.requests.create(
            AssistanceRequest(
                **position, status="REVIEWED", description="Simulation", people_count=1
            )
        )
        for _ in range(2)
    ]
    book = Proposals()
    reviewer = uuid4()

    def make_body(i):
        row = requests[i if case == "last_bed" else 0]
        preview = book.preview(db, PreviewInput(request_ids=[row.id]), settings)
        return Confirmation(
            proposal_id=preview.proposal_id, reviewer_id=reviewer, human_approved=True
        )

    bodies = [make_body(0)]
    if case == "same_request":
        # A new equally close shelter wins the UUID tie. The two transactions
        # now compete only on the request, with independent shelter revisions.
        db.shelters.create(Shelter(**(shelter_data | {"id": UUID(int=1), "available_capacity": 1})))
    bodies.append(make_body(1))
    if case == "same_request":
        assert len({book.get(b.proposal_id).pairs[0].shelter_id for b in bodies}) == 2
    if case == "cancel":
        allocation = confirm(db, book, bodies[0], "first", settings).allocations[0]
        approval = Approval(reviewer_id=reviewer, human_approved=True)
        results = race(
            settings, lambda session, i: cancel(session, allocation.id, approval, str(i))
        )
    elif case == "same_key":
        results = race(
            settings, lambda session, i: confirm(session, book, bodies[0], "retry", settings)
        )
        assert results[0] == results[1]
    else:
        results = race(
            settings, lambda session, i: confirm(session, book, bodies[i], str(i), settings)
        )
    assert sum(r is not None for r in results) == (2 if case == "same_key" else 1)
    saved = list(db.shelters.records())
    assert all(
        row.available_capacity >= 0 and row.available_capacity + row.reserved_capacity == 1
        for row in saved
    )
    reserved = sum(row.reserved_capacity for row in saved)
    assert reserved == (0 if case == "cancel" else 1)
    assert len(list(db.allocations.records())) == 1
    assert len(list(db.events.records())) == (2 if case == "cancel" else 1)
    assert sum(r.status == "ALLOCATED" for r in db.requests.records()) == reserved

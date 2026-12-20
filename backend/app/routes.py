from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel

from . import services
from .database import connect
from .errors import DomainError
from .models import (
    Allocation,
    AllocationStatus,
    AssistanceRequest,
    Dashboard,
    Model,
    NewRequest,
    Page,
    Priority,
    RequestStatus,
    Shelter,
    ShelterPatch,
    ShelterStatus,
    StatusChange,
    Volunteer,
    VolunteerPatch,
)
from .proposals import Preview, PreviewInput, preview
from .replanning import ReplanInput, ReplanResult, replan
from .repository import Store
from .reservations import Approval, Confirmation, Outcome, cancel, confirm
from .scenarios import Comparison, Scenario, compare


class ErrorDetail(BaseModel):
    code: str
    message: str
    fields: list[str] = []


class ErrorResponse(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


router = APIRouter(
    prefix="/api/v1",
    responses={
        404: {"model": ErrorResponse, "description": "Record not found"},
        409: {"model": ErrorResponse, "description": "Conflict or illegal transition"},
        422: {"model": ErrorResponse, "description": "Invalid data"},
        503: {"model": ErrorResponse, "description": "Database unavailable"},
    },
)


def get_store(request: Request) -> Store:
    # Keep the resource request-scoped so concurrent requests never share it.
    from .sandbox import SessionTable

    table = connect(request.app.state.settings)
    token = getattr(request.state, "simulation", None)
    return Store(SessionTable(table, token) if token else table)


Database = Annotated[Store, Depends(get_store)]
Limit = Annotated[int, Query(ge=1, le=100, description="Maximum items per page")]
Cursor = Annotated[UUID | None, Query(description="Previous next_cursor with the same filters")]


@router.get("/health", tags=["Health"])
def health() -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse()


@router.get("/shelters", tags=["Shelters"])
def list_shelters(
    db: Database,
    status: ShelterStatus | None = None,
    limit: Limit = 25,
    cursor: Cursor = None,
) -> Page[Shelter]:
    return db.shelters.page(limit, cursor, state=status)


@router.get("/shelters/{id}", tags=["Shelters"])
def get_shelter(id: UUID, db: Database) -> Shelter:
    return db.shelters.read(id)[0]


@router.post("/shelters", status_code=201, tags=["Shelters"])
def create_shelter(body: Shelter, db: Database) -> Shelter:
    """Add a simulated shelter. A repeated UUID yields a conflict."""
    if body.reserved_capacity:
        raise DomainError("reserved_capacity", "Reservations must be confirmed separately.", 422)
    return db.shelters.create(body)


@router.patch("/shelters/{id}", tags=["Shelters"])
def update_shelter(id: UUID, body: ShelterPatch, db: Database) -> Shelter:
    from .sandbox import SessionTable

    if isinstance(db.table, SessionTable) and body.model_fields_set - {"status", "available_capacity"}:
        raise DomainError("inventory_only", "Only simulated inventory edits are allowed.", 403)
    return services.edit_shelter(db, id, body)


@router.get("/requests", tags=["Requests"])
def list_requests(
    db: Database,
    status: RequestStatus | None = None,
    priority: Priority | None = None,
    limit: Limit = 25,
    cursor: Cursor = None,
) -> Page[AssistanceRequest]:
    return db.requests.page(limit, cursor, state=status, priority=priority)


@router.get("/requests/{id}", tags=["Requests"])
def get_request(id: UUID, db: Database) -> AssistanceRequest:
    return db.requests.read(id)[0]


@router.post("/requests", status_code=201, tags=["Requests"])
def create_request(body: NewRequest, db: Database) -> AssistanceRequest:
    """Create a pending simulated request without assignment privileges."""
    return db.requests.create(AssistanceRequest(**body.model_dump()))


@router.patch("/requests/{id}/status", tags=["Requests"])
def update_status(
    id: UUID, body: StatusChange, db: Database, request: Request
) -> AssistanceRequest:
    """ALLOCATED requires a matching recommendation and explicit human_approved=true."""
    return services.change_status(db, id, body, request.app.state.settings)


@router.get("/volunteers", tags=["Volunteers"])
def list_volunteers(
    db: Database,
    availability: bool | None = None,
    limit: Limit = 25,
    cursor: Cursor = None,
) -> Page[Volunteer]:
    return db.volunteers.page(limit, cursor, state=availability)


@router.post("/volunteers", status_code=201, tags=["Volunteers"])
def create_volunteer(body: Volunteer, db: Database) -> Volunteer:
    return db.volunteers.create(body)


@router.patch("/volunteers/{id}", tags=["Volunteers"])
def update_volunteer(id: UUID, body: VolunteerPatch, db: Database) -> Volunteer:
    return services.edit_volunteer(db, id, body)


@router.get("/allocations", tags=["Allocations"])
def list_allocations(
    db: Database,
    status: AllocationStatus | None = None,
    request_id: UUID | None = None,
    shelter_id: UUID | None = None,
    volunteer_id: UUID | None = None,
    limit: Limit = 25,
    cursor: Cursor = None,
) -> Page[Allocation]:
    """Read simulated recommendations and their review outcomes."""
    return db.allocations.page(
        limit,
        cursor,
        state=status,
        request_id=request_id,
        shelter_id=shelter_id,
        volunteer_id=volunteer_id,
    )


@router.get("/dashboard/summary", tags=["Dashboard"])
def summary(db: Database) -> Dashboard:
    """Summarize simulated inventory, open places, requests and volunteer workload."""
    return services.dashboard(db)


benchmark_slot = BoundedSemaphore(1)
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_.:-]{1,128}$")
]


@router.post("/allocations/preview", tags=["Allocations"])
def preview_allocations(body: PreviewInput, db: Database, request: Request) -> Preview:
    """Store a short-lived proposal without changing inventory or reserving beds."""
    return preview(db, body, request.app.state.settings)


@router.post("/allocations/replan", tags=["Allocations"])
def replan_allocations(
    body: ReplanInput, db: Database, key: IdempotencyKey, request: Request
) -> ReplanResult:
    """Recheck one conflicted batch. No reservations are made or released."""
    return replan(db, body, key, request.app.state.settings)


@router.post("/allocations/confirm", tags=["Allocations"])
def confirm_allocations(
    body: Confirmation, db: Database, key: IdempotencyKey, request: Request
) -> Outcome:
    """Confirm up to 20 placements atomically. Retry with the same key and body.

    Specify outstanding request IDs after partial approval. Preview again on expiry
    or changed inventory.
    """
    return confirm(db, body, key, request.app.state.settings)


@router.post("/allocations/{id}/cancel", tags=["Allocations"])
def cancel_allocation(id: UUID, body: Approval, db: Database, key: IdempotencyKey) -> Outcome:
    """Release an approved simulation reservation exactly once."""
    return cancel(db, id, body, key)


class AllocationMetrics(Model):
    data_source: Literal["SIMULATED"] = "SIMULATED"
    active_reservations: int
    reserved_people: int
    average_distance_km: float
    total_person_distance_km: float
    by_status: dict[AllocationStatus, int]


@router.get("/allocations/metrics", tags=["Allocations"])
def allocation_metrics(db: Database) -> AllocationMetrics:
    """Count lifecycle outcomes and aggregate active simulated reservations."""
    rows = list(db.allocations.records())
    active = [a for a in rows if a.status == AllocationStatus.APPROVED and a.reserved_people]
    return AllocationMetrics(
        active_reservations=len(active),
        reserved_people=sum(a.reserved_people for a in active),
        average_distance_km=sum(a.distance_km for a in active) / max(len(active), 1),
        total_person_distance_km=sum(a.reserved_people * a.distance_km for a in active),
        by_status={state: sum(a.status == state for a in rows) for state in AllocationStatus},
    )


@router.get("/allocations/{id}", tags=["Allocations"])
def get_allocation(id: UUID, db: Database) -> Allocation:
    return db.allocations.read(id)[0]


class BenchmarkInput(Model):
    scenario: Scenario = "adversarial"
    count: Literal[2, 50, 100] = 2


@router.post("/benchmarks/run", tags=["Benchmark"])
def run_benchmark(body: BenchmarkInput, request: Request) -> Comparison:
    """Local synthetic comparison only. Defaults to the six-person demo."""
    settings = request.app.state.settings
    if (
        settings.warmgrid_env == "production"
        or not request.client
        or request.client.host not in {"127.0.0.1", "::1", "localhost"}
    ):
        raise DomainError("local_only", "Benchmark requires a local development client.", 403)
    if not benchmark_slot.acquire(blocking=False):
        raise DomainError("busy", "Benchmark already running.", 429)
    try:
        return compare(
            body.scenario,
            body.count,
            settings.model_copy(
                update={
                    "solver_timeout_seconds": min(2, settings.solver_timeout_seconds),
                    "solver_deterministic": True,
                    "max_distance_km": 20,
                }
            ),
        )
    finally:
        benchmark_slot.release()

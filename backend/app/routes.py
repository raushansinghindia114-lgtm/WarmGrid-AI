from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from . import services
from .database import connect
from .models import (
    Allocation,
    AllocationStatus,
    AssistanceRequest,
    Dashboard,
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
from .repository import Store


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
    return Store(connect(request.app.state.settings))


Database = Annotated[Store, Depends(get_store)]
Limit = Annotated[int, Query(ge=1, le=100, description="Maximum items per page")]
Cursor = Annotated[UUID | None, Query(description="Previous next_cursor with the same filters")]


@router.get("/health", tags=["Health"])
def health() -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse()


@router.get("/shelters", tags=["Shelters"])
def list_shelters(
    db: Database, status: ShelterStatus | None = None, limit: Limit = 25, cursor: Cursor = None
) -> Page[Shelter]:
    return db.shelters.page(limit, cursor, state=status)


@router.get("/shelters/{id}", tags=["Shelters"])
def get_shelter(id: UUID, db: Database) -> Shelter:
    return db.shelters.read(id)[0]


@router.post("/shelters", status_code=201, tags=["Shelters"])
def create_shelter(body: Shelter, db: Database) -> Shelter:
    """Add a simulated shelter. A repeated UUID yields a conflict."""
    return db.shelters.create(body)


@router.patch("/shelters/{id}", tags=["Shelters"])
def update_shelter(id: UUID, body: ShelterPatch, db: Database) -> Shelter:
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
def update_status(id: UUID, body: StatusChange, db: Database) -> AssistanceRequest:
    """ALLOCATED requires a matching recommendation and explicit human_approved=true."""
    return services.change_status(db, id, body)


@router.get("/volunteers", tags=["Volunteers"])
def list_volunteers(
    db: Database, availability: bool | None = None, limit: Limit = 25, cursor: Cursor = None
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

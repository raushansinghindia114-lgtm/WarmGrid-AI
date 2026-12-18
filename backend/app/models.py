"""Public contracts and the invariants shared by HTTP, fixtures and persistence."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictBool,
    model_validator,
)


def now() -> datetime:
    return datetime.now(UTC)


type Strategy = Literal["greedy", "optimized"]
Timestamp = Annotated[AwareDatetime, AfterValidator(lambda d: d.astimezone(UTC))]
Latitude = Annotated[float, Field(ge=-90, le=90, strict=True)]
Longitude = Annotated[float, Field(ge=-180, le=180, strict=True)]
Label = Annotated[str, Field(min_length=1, max_length=150)]
Labels = Annotated[list[Label], Field(max_length=40)]
Count = Annotated[int, Field(ge=0, le=1_000_000, strict=True)]
Positive = Annotated[int, Field(gt=0, le=1_000_000, strict=True)]


class ShelterStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    FULL = "FULL"


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RequestStatus(StrEnum):
    PENDING = "PENDING"
    REVIEWED = "REVIEWED"
    ALLOCATED = "ALLOCATED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    UNALLOCATED = "UNALLOCATED"
    CANCELLED = "CANCELLED"


class AllocationStatus(StrEnum):
    RECOMMENDED = "RECOMMENDED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class EventType(StrEnum):
    STATUS_CHANGED = "STATUS_CHANGED"
    ALLOCATION_APPROVED = "ALLOCATION_APPROVED"
    ALLOCATION_CANCELLED = "ALLOCATION_CANCELLED"
    ALLOCATION_COMPLETED = "ALLOCATION_COMPLETED"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Record(Model):
    id: UUID = Field(default_factory=uuid4)
    data_source: Literal["SIMULATED"] = "SIMULATED"


class Located(Record):
    latitude: Latitude
    longitude: Longitude


class Shelter(Located):
    name: Label
    address: Annotated[str, Field(min_length=1, max_length=500)]
    total_capacity: Positive
    available_capacity: Count
    reserved_capacity: Count = 0
    accessibility: Labels = Field(default_factory=list)
    facilities: Labels = Field(default_factory=list)
    status: ShelterStatus = ShelterStatus.OPEN
    last_updated: Timestamp = Field(default_factory=now)

    @property
    def open_beds(self) -> int:
        return self.available_capacity if self.status == ShelterStatus.OPEN else 0

    @property
    def occupied_beds(self) -> int:
        """Includes existing reservations, which already reduce physical free beds."""
        return self.total_capacity - self.available_capacity

    @property
    def unavailable_beds(self) -> int:
        return self.available_capacity - self.open_beds

    @model_validator(mode="after")
    def validate_capacity(self) -> Self:
        if self.available_capacity + self.reserved_capacity > self.total_capacity:
            raise ValueError("Available capacity exceeds total capacity")
        if self.status == ShelterStatus.FULL and self.available_capacity:
            raise ValueError("A full shelter must have zero available capacity")
        if self.status == ShelterStatus.OPEN and not self.available_capacity:
            self.status = ShelterStatus.FULL
        return self


class NewRequest(Located):
    description: Annotated[str, Field(min_length=1, max_length=2000)]
    people_count: Positive
    vulnerability_factors: Labels = Field(default_factory=list)
    required_accessibility: Labels = Field(default_factory=list)
    required_facilities: Labels = Field(default_factory=list)
    priority: Priority = Priority.MEDIUM


class AssistanceRequest(NewRequest):
    status: RequestStatus = RequestStatus.PENDING
    assigned_shelter_id: UUID | None = None
    assigned_volunteer_id: UUID | None = None
    allocation_id: UUID | None = None
    created_at: Timestamp = Field(default_factory=now)
    updated_at: Timestamp = Field(default_factory=now)

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        if self.updated_at < self.created_at:
            raise ValueError("Update precedes creation")
        assigned = self.assigned_shelter_id is not None
        if assigned != bool(self.allocation_id or self.assigned_volunteer_id):
            raise ValueError("A shelter requires a reservation or a legacy volunteer assignment")
        if self.status != RequestStatus.CANCELLED:
            needs_assignment = self.status in {
                RequestStatus.ALLOCATED,
                RequestStatus.IN_PROGRESS,
                RequestStatus.COMPLETED,
            }
            if needs_assignment != assigned:
                raise ValueError("Assignment does not match request status")
        return self


class Volunteer(Located):
    name: Label
    availability: StrictBool = True
    active_assignments: Count = 0
    max_assignments: Positive = 1

    @model_validator(mode="after")
    def validate_workload(self) -> Self:
        if self.active_assignments > self.max_assignments:
            raise ValueError("Assignments exceed volunteer limit")
        return self


class Allocation(Record):
    request_id: UUID
    shelter_id: UUID
    volunteer_id: UUID | None = None
    proposal_id: UUID | None = None
    reserved_people: Count = 0
    distance_km: Annotated[float, Field(ge=0, strict=True)]
    status: AllocationStatus = AllocationStatus.RECOMMENDED
    created_at: Timestamp = Field(default_factory=now)


class AuditEvent(Record):
    entity_id: UUID
    event_type: EventType
    timestamp: Timestamp = Field(default_factory=now)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)


class Patch(Model):
    @model_validator(mode="after")
    def check_changes(self) -> Self:
        if not self.model_fields_set or None in self.model_dump(exclude_unset=True).values():
            raise ValueError("Provide one or more non-null changes")
        return self


class ShelterPatch(Patch):
    name: Label | None = None
    address: str | None = Field(default=None, min_length=1, max_length=500)
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    total_capacity: Positive | None = None
    available_capacity: Count | None = None
    accessibility: Labels | None = None
    facilities: Labels | None = None
    status: ShelterStatus | None = None


class VolunteerPatch(Patch):
    name: Label | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    availability: StrictBool | None = None
    active_assignments: Count | None = None
    max_assignments: Positive | None = None


class StatusChange(Model):
    status: RequestStatus
    allocation_id: UUID | None = None
    human_approved: StrictBool = False

    @model_validator(mode="after")
    def validate_approval(self) -> Self:
        if self.status == RequestStatus.ALLOCATED:
            if not self.human_approved or not self.allocation_id:
                raise ValueError("Explicit human approval and an allocation_id are required")
        elif self.human_approved or self.allocation_id:
            raise ValueError("Approval applies only to ALLOCATED")
        return self


class Page[T](Model):
    items: list[T]
    next_cursor: UUID | None


class Dashboard(Model):
    data_source: Literal["SIMULATED"] = "SIMULATED"
    total_shelters: int
    total_capacity: int
    available_capacity: int
    occupied_capacity: int
    unavailable_capacity: int
    reserved_capacity: int
    full_shelters: int
    total_requests: int
    requests_by_status: dict[RequestStatus, int]
    total_volunteers: int
    available_volunteers: int
    recommendations: int

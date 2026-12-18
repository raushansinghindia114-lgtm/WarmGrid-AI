"""Shared policy for planning and commit. Distances are surface arcs, never road routes."""

from datetime import datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from math import asin, cos, isfinite, radians, sin, sqrt

from .config import Settings
from .models import AssistanceRequest, RequestStatus, Shelter, ShelterStatus


class Reason(StrEnum):
    INSUFFICIENT_CAPACITY = "INSUFFICIENT_CAPACITY"
    SHELTER_CLOSED = "SHELTER_CLOSED"
    ACCESSIBILITY_UNAVAILABLE = "ACCESSIBILITY_UNAVAILABLE"
    MISSING_FACILITIES = "MISSING_FACILITIES"
    DISTANCE_EXCEEDED = "DISTANCE_EXCEEDED"
    ALREADY_ALLOCATED = "ALREADY_ALLOCATED"
    INVALID_REQUEST_STATUS = "INVALID_REQUEST_STATUS"
    MISSING_LOCATION = "MISSING_LOCATION"
    STALE_DATA = "STALE_DATA"
    NO_SHELTERS = "NO_SHELTERS"
    CAPACITY_COMPETITION = "CAPACITY_COMPETITION"


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle km on a mean-radius Earth. Validate even on cache hits."""
    for value, limit in ((lat1, 90), (lon1, 180), (lat2, 90), (lon2, 180)):
        if type(value) not in (int, float) or not -limit <= value <= limit or not isfinite(value):
            raise ValueError("Missing or invalid coordinates")
    return _arc(lat1, lon1, lat2, lon2)


@lru_cache(maxsize=32768)
def _arc(lat1, lon1, lat2, lon2):
    a = (
        sin(radians(lat2 - lat1) / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0088 * asin(sqrt(min(1, a)))


def covers(offered: list[str] | None, required: list[str]) -> bool:
    known = {v.casefold() for v in offered or []} - {"unknown", "n/a", "unspecified"}
    return all(v.casefold() in known for v in required)


def request_reason(request: AssistanceRequest, confirmed: bool = False) -> Reason | None:
    if confirmed or request.assigned_shelter_id or request.allocation_id:
        return Reason.ALREADY_ALLOCATED
    if request.status != RequestStatus.REVIEWED:
        return Reason.INVALID_REQUEST_STATUS
    return None


def check_pair(
    request: AssistanceRequest,
    shelter: Shelter,
    settings: Settings,
    at: datetime,
    confirmed: bool = False,
) -> tuple[float | None, list[Reason]]:
    reasons = []
    invalid = request_reason(request, confirmed)
    if invalid:
        reasons.append(invalid)
    if shelter.status != ShelterStatus.OPEN:
        reasons.append(
            Reason.SHELTER_CLOSED
            if shelter.status == ShelterStatus.CLOSED
            else Reason.INSUFFICIENT_CAPACITY
        )
    if (
        shelter.available_capacity < request.people_count
        and Reason.INSUFFICIENT_CAPACITY not in reasons
    ):
        reasons.append(Reason.INSUFFICIENT_CAPACITY)
    if not shelter.last_updated or not timedelta(0) <= at - shelter.last_updated <= timedelta(
        hours=settings.max_age_hours
    ):
        reasons.append(Reason.STALE_DATA)
    if not covers(shelter.accessibility, request.required_accessibility):
        reasons.append(Reason.ACCESSIBILITY_UNAVAILABLE)
    if not covers(shelter.facilities, request.required_facilities):
        reasons.append(Reason.MISSING_FACILITIES)
    try:
        distance = haversine(
            request.latitude, request.longitude, shelter.latitude, shelter.longitude
        )
    except ValueError:
        return None, [*reasons, Reason.MISSING_LOCATION]
    if distance > settings.max_distance_km:
        reasons.append(Reason.DISTANCE_EXCEEDED)
    return distance, reasons

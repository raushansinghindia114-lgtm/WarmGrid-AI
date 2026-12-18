"""Atomic simulated approval. Keep raw reports and provider payloads out of storage."""

from hashlib import sha256
from uuid import NAMESPACE_URL, UUID, uuid5

from ..config import Settings
from ..errors import DomainError
from ..models import AssistanceRequest, Priority, Record, StatusChange
from ..repository import Repository, Store
from ..services import status_update, validate_transition
from .contracts import Review
from .examples import EXAMPLES, demo_id
from .priority import assess
from .weather import WeatherService

REVIEWER = "simulation-local-reviewer"


class ReportReceipt(Record):
    fingerprint: str
    request_id: UUID
    priority: Priority


def approve(
    body: Review, key: str, store: Store, settings: Settings, weather: WeatherService
) -> ReportReceipt:
    if body.report_id in {demo_id(s) for s in EXAMPLES}:
        raise DomainError("demo_only", "Use the isolated demo endpoint.", 422)
    receipt_id = uuid5(NAMESPACE_URL, f"warmgrid/report/{REVIEWER}/{key}")
    fingerprint = sha256(body.model_dump_json().encode()).hexdigest()
    receipts = Repository(store.table, ReportReceipt)

    def replay():
        try:
            receipt, _ = receipts.read(receipt_id)
        except DomainError as exc:
            if exc.status == 404:
                return None
            raise
        if receipt.fingerprint != fingerprint:
            raise DomainError("key_reused", "Approval key already used for different input.")
        return receipt

    if prior := replay():
        return prior
    conditions = weather.lookup(body.coordinates, settings)
    recommendation = assess(body.facts, conditions)
    if body.priority != recommendation["suggested_priority"] and not body.override_reason:
        raise DomainError(
            "reason_required", "Review the current suggestion or provide an override reason.", 422
        )
    facts = body.facts
    pending = AssistanceRequest(
        id=uuid5(NAMESPACE_URL, f"warmgrid/incident/{body.report_id}"),
        description="Simulated reviewed incident",
        people_count=facts.people_count,
        latitude=body.coordinates.latitude,
        longitude=body.coordinates.longitude,
        priority=body.priority,
        required_facilities=facts.required_facilities or [],
        required_accessibility=facts.accessibility_requirements or [],
        vulnerability_factors=facts.vulnerability_factors or [],
    )
    change = StatusChange(status="REVIEWED")
    validate_transition(pending, change)
    reviewed, event = status_update(pending, change)
    event.metadata.update(
        {
            "reviewer_id": REVIEWER,
            "simulation_mode": True,
            "suggested_priority": recommendation["suggested_priority"].value,
            "priority": body.priority.value,
            "rule_version": recommendation["rule_version"],
            "factors": recommendation["contributing_factors"],
            "weather_mode": conditions.mode,
            "weather_available": conditions.available,
            "override_reason": body.override_reason,
            "citizen_confirmed": True,
            "human_approved": True,
        }
    )
    receipt = ReportReceipt(
        id=receipt_id, request_id=reviewed.id, priority=reviewed.priority, fingerprint=fingerprint
    )
    try:
        store.commit([], [reviewed, event, receipt], [])
    except DomainError as exc:
        if exc.status == 409 and (prior := replay()):
            return prior
        raise
    return receipt

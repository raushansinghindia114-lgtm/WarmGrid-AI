from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, StrictBool, model_validator

from ..models import Latitude, Longitude, Model, Priority

type Language = Literal["English", "Hindi", "Hinglish"]
type Number = Annotated[int, Field(strict=True, ge=0, le=10000)]
type Text = Annotated[str, Field(min_length=1, max_length=180)]
type Factor = Literal[
    "children", "elderly", "accessibility", "cold", "no_shelter", "no_blankets", "no_warm_clothing"
]
type Facility = Literal["blankets", "heating", "warm clothing", "water", "meals"]
type Access = Literal["step-free", "accessible toilet", "wheelchair access"]


class Coordinates(Model):
    latitude: Latitude
    longitude: Longitude
    confirmed: StrictBool


class Facts(Model):
    original_language: Language | None = None
    people_count: Annotated[int, Field(strict=True, ge=1, le=10000)] | None = None
    adults_count: Number | None = None
    children_count: Number | None = None
    elderly_count: Number | None = None
    location_text: Text | None = None
    vulnerability_factors: list[Factor] | None = Field(None, max_length=7)
    required_facilities: list[Facility] | None = Field(None, max_length=5)
    accessibility_requirements: list[Access] | None = Field(None, max_length=3)
    reported_exposure: Literal["cold", "outdoors", "indoors"] | None = None
    shelter_required: StrictBool | None = None
    waiting_minutes: Number | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        counts = (self.adults_count, self.children_count, self.elderly_count)
        known = sum(c or 0 for c in counts)
        if self.people_count and (
            known > self.people_count or (None not in counts and known != self.people_count)
        ):
            raise ValueError(
                "Inconsistent group counts. Use separate adult, child and elderly groups."
            )
        factors = self.vulnerability_factors or []
        if (
            self.children_count == 0
            and "children" in factors
            or self.elderly_count == 0
            and "elderly" in factors
            or self.shelter_required is False
            and "no_shelter" in factors
        ):
            raise ValueError("Conflicting reported needs")
        return self


class Extraction(Facts):
    evidence: dict[str, Text] = Field(default_factory=dict, max_length=13)
    inferred_fields: list[str] = Field(default_factory=list, max_length=13)
    missing_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    requires_human_review: Literal[True] = True


class AnalysisInput(Model):
    report_id: UUID = Field(default_factory=uuid4)
    text: str | None = Field(None, min_length=1, max_length=1500)
    facts: Facts | None = None
    coordinates: Coordinates | None = None

    @model_validator(mode="after")
    def one_source(self) -> Self:
        if (self.text is None) == (self.facts is None):
            raise ValueError("Send either text or the complete corrected facts")
        return self


class AssessmentInput(Model):
    facts: Facts
    coordinates: Coordinates | None = None


class Review(AssessmentInput):
    report_id: UUID
    citizen_confirmed: StrictBool
    human_approved: StrictBool
    priority: Priority
    override_reason: Text | None = None

    @model_validator(mode="after")
    def explicit(self) -> Self:
        if not (self.citizen_confirmed and self.human_approved):
            raise ValueError(
                "Both citizen confirmation and simulated reviewer approval are required"
            )
        if missing(self.facts, self.coordinates):
            raise ValueError("Complete the group count, location and confirmed coordinates first")
        return self


QUESTIONS = {
    "people_count": "How many people need help?",
    "location_text": "What nearby landmark identifies the location?",
    "coordinates": "Can you confirm the location on a map?",
}


def missing(facts: Facts, coordinates: Coordinates | None) -> list[str]:
    fields = [key for key in ("people_count", "location_text") if getattr(facts, key) is None]
    if not coordinates or not coordinates.confirmed:
        fields.append("coordinates")
    return fields

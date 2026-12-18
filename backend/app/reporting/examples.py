"""Fixed synthetic fixtures. Never use these as an inference fallback."""

from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool

from ..config import Settings
from ..engine import plan
from ..models import AssistanceRequest, Model, Shelter
from .contracts import Coordinates, Extraction

EXAMPLES = {
    "A": (
        "Delhi railway station ke paas 2 bachche aur unke parents hain. Unke paas blankets nahi hain aur rehne ki jagah bhi nahi hai.",
        Extraction(
            original_language="Hinglish",
            people_count=4,
            adults_count=2,
            children_count=2,
            location_text="Delhi railway station",
            required_facilities=["blankets"],
            shelter_required=True,
            vulnerability_factors=["children", "no_blankets", "no_shelter"],
            inferred_fields=["adults_count", "people_count"],
            evidence={
                "adults_count": "parents",
                "people_count": "2 bachche aur unke parents",
                "children_count": "2 bachche",
                "location_text": "Delhi railway station",
                "required_facilities": "blankets nahi hain",
                "shelter_required": "rehne ki jagah bhi nahi hai",
                "vulnerability_factors": "2 bachche aur unke parents hain. Unke paas blankets nahi hain aur rehne ki jagah bhi nahi hai",
            },
        ),
    ),
    "B": (
        "कश्मीरी गेट के पास दो बुजुर्ग व्यक्ति खुले में बैठे हैं और उन्हें रहने की जगह चाहिए।",
        Extraction(
            original_language="Hindi",
            people_count=2,
            elderly_count=2,
            location_text="कश्मीरी गेट",
            reported_exposure="outdoors",
            shelter_required=True,
            vulnerability_factors=["elderly"],
            evidence={
                "people_count": "दो बुजुर्ग व्यक्ति",
                "elderly_count": "दो बुजुर्ग",
                "location_text": "कश्मीरी गेट",
                "reported_exposure": "खुले में",
                "shelter_required": "रहने की जगह चाहिए",
                "vulnerability_factors": "बुजुर्ग",
            },
        ),
    ),
    "C": (
        "A family near the bus station needs shelter.",
        Extraction(
            original_language="English",
            location_text="bus station",
            shelter_required=True,
            evidence={"location_text": "bus station", "shelter_required": "needs shelter"},
        ),
    ),
}
SAMPLE = "Delhi railway station ke paas ek family hai, 2 bachche aur unke parents hain. Unke paas blankets nahi hain."


def fixture(text: str) -> Extraction | None:
    if text == SAMPLE:
        result = EXAMPLES["A"][1].model_copy(deep=True)
        result.shelter_required = None
        result.vulnerability_factors = ["children", "no_blankets"]
        del result.evidence["shelter_required"]
        result.evidence["vulnerability_factors"] = (
            "2 bachche aur unke parents hain. Unke paas blankets nahi hain"
        )
        return result
    return next((e for t, e in EXAMPLES.values() if text == t), None)


class Demo(Model):
    scenario: Literal["A", "B", "C"]
    coordinates: Coordinates | None = None
    people_count: int | None = Field(None, strict=True, ge=1, le=10000)
    citizen_confirmed: StrictBool = False
    human_approved: StrictBool = False


def demo_id(scenario: str) -> UUID:
    return UUID(int=ord(scenario))


def preview_demo(demo: Demo, result: dict, settings: Settings):
    if result["missing_fields"] or not (demo.citizen_confirmed and demo.human_approved):
        return None
    facts = result["extraction"]
    point = demo.coordinates.model_dump(exclude={"confirmed"})
    row = AssistanceRequest(
        **point,
        id=demo_id(demo.scenario),
        description="Synthetic demo",
        status="REVIEWED",
        people_count=facts.people_count,
        priority=result["suggested_priority"],
        required_facilities=facts.required_facilities or [],
    )
    shelter = Shelter(
        **point,
        id=UUID(int=100),
        name="Demo",
        address="Simulated",
        facilities=["blankets"],
        total_capacity=10,
        available_capacity=10,
    )
    return plan([row], [shelter], "optimized", settings)

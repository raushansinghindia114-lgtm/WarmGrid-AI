"""Illustrative additive rules. No medical triage or automatic decision."""

import json
from pathlib import Path

from ..models import Priority
from .contracts import Facts
from .weather import Weather

RULES = json.loads(Path(__file__).with_name("priority_rules.json").read_text(encoding="utf-8"))


def assess(facts: Facts, weather: Weather) -> dict:
    flags = set(facts.vulnerability_factors or [])
    facilities = facts.required_facilities or []
    inputs = {
        "elderly": facts.elderly_count,
        "children": facts.children_count,
        "accessibility": facts.accessibility_requirements,
        "cold": facts.reported_exposure in ("cold", "outdoors"),
        "shelter_requested": facts.shelter_required and "no_shelter" not in flags,
        "no_blankets": "blankets" in facilities,
        "no_warm_clothing": "warm clothing" in facilities,
        "prolonged_wait": (facts.waiting_minutes or 0) >= RULES["waiting_minutes"],
    }
    conditions = weather.conditions
    if weather.available and conditions:
        inputs["cold_weather"] = (
            min(
                conditions.temperature_c,
                conditions.apparent_temperature_c,
                conditions.minimum_forecast_c,
            )
            <= RULES["cold_threshold_c"]
        )
    flags.update(key for key, value in inputs.items() if value)
    factors = {k: v for k, v in RULES["weights"].items() if k in flags}
    score = sum(factors.values())
    level = (
        Priority.CRITICAL
        if score >= RULES["critical"]
        else Priority.HIGH
        if score >= RULES["high"]
        else Priority.MEDIUM
    )
    return {
        "suggested_priority": level,
        "contributing_factors": factors,
        "score": score,
        "rule_version": RULES["version"],
        "weather_available": weather.available,
    }


def explain(result: dict, weather: Weather) -> str:
    reasons = ", ".join(
        f"{k.replace('_', ' ')} +{v}" for k, v in result["contributing_factors"].items()
    )
    context = (
        f"{weather.mode} weather" if weather.available else "weather unavailable, no deduction"
    )
    return (
        f"Demo score {result['score']} ({reasons or 'baseline'}). "
        f"Suggested {result['suggested_priority']} with {context}. Human review required."
    )

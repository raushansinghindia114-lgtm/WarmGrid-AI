"""Local reporting routes. No public inference or production review surface."""

from collections import Counter, deque
from hmac import compare_digest
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request

from ..errors import DomainError
from ..routes import Database, IdempotencyKey
from .contracts import AnalysisInput, AssessmentInput, Coordinates, Review
from .examples import EXAMPLES, Demo, demo_id, preview_demo
from .review import REVIEWER, approve
from .weather import Weather, WeatherService

router = APIRouter(prefix="/api/v1", tags=["Simulated reporting"])
weather = WeatherService()
lock = Lock()
counters = Counter()
calls = deque()


def local_only(request: Request):
    if (
        request.app.state.settings.warmgrid_env == "production"
        or not request.client
        or request.client.host not in {"127.0.0.1", "::1", "localhost"}
    ):
        raise DomainError("local_only", "Requires a local simulation client.", 403)


def allow_inference(request: Request, secret: str | None):
    local_only(request)
    settings = request.app.state.settings
    expected = settings.bedrock_api_secret
    if (
        not expected
        or not secret
        or not compare_digest(secret.encode(), expected.get_secret_value().encode())
    ):
        raise DomainError(
            "live_disabled",
            "Local live inference requires explicit authorization.",
            403,
        )
    with lock:
        at = monotonic()
        while calls and calls[0] <= at - 60:
            calls.popleft()
        if len(calls) >= settings.bedrock_calls_per_minute:
            raise DomainError("rate_limit", "Live analysis limit reached.", 429)
        calls.append(at)


@router.post("/ai/analyze-report")
def analyze_report(
    body: AnalysisInput,
    request: Request,
    secret: Annotated[str | None, Header(alias="X-Bedrock-Key")] = None,
):
    """Submit text or corrected facts. The server never persists analysis."""
    from .workflow import analyze

    settings = request.app.state.settings

    if settings.ai_mode == "live" and body.text:
        allow_inference(request, secret)
    result = analyze(body, settings, weather)
    with lock:
        counters["analyses"] += 1
        counters[result["provider"]] += 1
        counters["fallbacks"] += int(result["fallback_used"])
        if result["provider"] == "bedrock":
            if not result["fallback_used"]:
                counters["validated_bedrock"] += 1
            for metric in ("input_tokens", "output_tokens", "inference_latency_ms"):
                if result[metric] is not None:
                    counters[metric] += result[metric]
    return result


@router.post("/ai/confirm-report")
def confirm_report(body: Review, key: IdempotencyKey, request: Request, db: Database):
    """Local simulated reviewer only. Commit one reviewed request, audit and retry receipt."""
    if not getattr(request.state, "simulation", None):
        local_only(request)
    else:
        # Keep arbitrary notes and exact map points out of visitor storage.
        coords = body.coordinates
        body = body.model_copy(update={
            "coordinates": coords.model_copy(update={
                "latitude": round(coords.latitude, 3),
                "longitude": round(coords.longitude, 3),
            }),
            "override_reason": "Simulation override" if body.override_reason else None,
        })
    receipt = approve(body, key, db, request.app.state.settings, weather)
    return {
        "request_id": receipt.request_id,
        "priority": receipt.priority,
        "simulation_mode": True,
        "reviewer_id": REVIEWER,
        "status_at_approval": "REVIEWED",
    }


@router.get("/weather")
def conditions(
    request: Request,
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    confirmed: bool = False,
) -> Weather:
    """Only confirmed coordinates can trigger a lookup."""
    return weather.lookup(
        Coordinates(latitude=latitude, longitude=longitude, confirmed=confirmed),
        request.app.state.settings,
    )


@router.post("/priority/assess")
def advisory(body: AssessmentInput, request: Request):
    """Score structured facts without invoking a model or accepting client weather."""
    from .workflow import analyze

    return analyze(AnalysisInput(**body.model_dump()), request.app.state.settings, weather)


@router.get("/ai/status")
def status(request: Request):
    settings = request.app.state.settings
    return {
        "mode": settings.ai_mode,
        "model_id": settings.bedrock_model_id,
        "region": settings.aws_region,
        "weather_mode": settings.weather_mode,
        "simulation_mode": True,
        "inference_access": "verified" if counters["validated_bedrock"] else "unverified",
        "database": "sandbox" if getattr(request.state, "simulation", None) else (
            "public" if settings.warmgrid_env == "production" else "local"
        ),
        "enable_demo": settings.enable_demo,
        "browser_test": settings.warmgrid_env == "test"
        and settings.dynamodb_table.startswith("warmgrid-e2e-"),
        "live_api_configured": bool(
            settings.bedrock_api_secret
            and settings.ai_mode == "live"
            and settings.warmgrid_env != "production"
        ),
    }


@router.get("/ai/metrics")
def metrics():
    with lock:
        return {
            "scope": "process_since_start",
            "endpoint": "ai/analyze-report",
            "counts": dict(counters),
        }


@router.post("/demo/analyze-report")
def demo(body: Demo, request: Request):
    """Run synthetic A, B or C. Approve explicitly for an isolated, non-reservable plan."""
    from .workflow import analyze

    settings = request.app.state.settings.model_copy(
        update={"weather_mode": "simulated", "ai_mode": "mock"}
    )
    text, _ = EXAMPLES[body.scenario]
    params = {"report_id": demo_id(body.scenario), "coordinates": body.coordinates}
    if body.people_count is not None:
        if body.scenario != "C":
            raise DomainError("demo_input", "Only scenario C needs a count.", 422)
        facts = EXAMPLES["C"][1].model_dump(
            include={"original_language", "location_text", "shelter_required"}
        )
        result = analyze(
            AnalysisInput(facts={**facts, "people_count": body.people_count}, **params),
            settings,
            weather,
        )
    else:
        result = analyze(AnalysisInput(text=text, **params), settings, weather)
    preview = preview_demo(body, result, settings)
    return {
        **result,
        "scenario": body.scenario,
        "synthetic_text": text,
        "isolated": True,
        "simulated_approval": preview is not None,
        "next_action": "demo_complete" if preview else result["next_action"],
        "allocation_preview": preview,
    }

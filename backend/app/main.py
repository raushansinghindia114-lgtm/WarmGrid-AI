import json
import logging
import re
from time import perf_counter

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from .config import Settings
from .demo_transactions import router as demo_router
from .errors import DomainError
from .reporting.api import router as reporting_router
from .routes import ErrorDetail, ErrorResponse, health, router
from .sandbox import HEADER, session_token

settings = Settings()
settings.validate_runtime()
public = settings.warmgrid_env == "production"
app = FastAPI(
    openapi_url=None if public else "/openapi.json",
    title="WarmGrid AI",
    version="0.4.0",
    description="Simulation only. No live assistance or dispatch. "
    "Use next_cursor as cursor to continue a filtered list.",
)
app.state.settings = settings
app.add_api_route("/health", health, tags=["Health"])
app.include_router(router)
app.include_router(reporting_router)
app.include_router(demo_router)

log = logging.getLogger("warmgrid")
log.setLevel(settings.log_level)
if not log.handlers:
    log.addHandler(logging.StreamHandler())
log.propagate = False


@app.middleware("http")
async def log_request(request, call_next):
    started = perf_counter()
    config = request.app.state.settings
    path = request.scope["path"]
    if not config.enable_demo and path.startswith(
        ("/api/v1/demo/", "/api/v1/benchmarks/")
    ):
        return error(403, "disabled", "Demonstrations disabled.")
    fixed_demo = request.method == "POST" and path == "/api/v1/demo/analyze-report"
    request.state.simulation = None
    if config.warmgrid_env == "production" and config.enable_demo:
        try:
            request.state.simulation = session_token(request)
        except DomainError as exc:
            return error(exc.status, exc.code, str(exc))
    permitted = request.state.simulation and (
        (request.method == "POST" and re.fullmatch(
            r"/api/v1/(allocations/(preview|confirm|replan|[0-9a-f-]{36}/cancel)|ai/(analyze-report|confirm-report)|priority/assess)",
            path,
        ))
        or (request.method == "PATCH" and re.fullmatch(
            r"/api/v1/(requests/[0-9a-f-]{36}/status|shelters/[0-9a-f-]{36})", path
        ))
    )
    if (
        config.warmgrid_env == "production"
        and request.method != "GET"
        and not fixed_demo
        and not permitted
    ):
        return error(
            403,
            "read_only",
            "Public simulation is read-only. Use the local workspace.",
        )
    try:
        response = await call_next(request)
    except Exception as exc:  # noqa: BLE001 - redact unexpected errors at the HTTP boundary
        log.error(
            json.dumps({"event": "request_failed", "exception": type(exc).__name__})
        )
        return error(500, "internal", "Unable to process request.")
    log.info(
        json.dumps(
            {
                "event": "http_request",
                "method": request.method,
                "route": getattr(request.scope.get("route"), "path", "unknown"),
                "status": response.status_code,
                "duration_ms": round((perf_counter() - started) * 1000, 1),
            }
        )
    )
    return response


class BodyLimit:
    """Bound both chunked and fixed-length input before parsing JSON."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > 128 * 1024:
                return await error(413, "too_large", "Request exceeds 128 KiB.")(
                    scope, receive, send
                )
            body.extend(chunk)
            if not message.get("more_body"):
                break

        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body)}

        await self.app(scope, replay, send)


app.add_middleware(BodyLimit)
if settings.cors_allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", HEADER, "Idempotency-Key"],
        max_age=7200,
    )


def error(status, code, message, fields=(), headers=None):
    detail = ErrorDetail(code=code, message=message, fields=list(fields))
    return JSONResponse(
        ErrorResponse(error=detail).model_dump(), status, headers=headers
    )


@app.exception_handler(DomainError)
async def domain_error(request, exc):
    return error(exc.status, exc.code, str(exc))


@app.exception_handler(RequestValidationError)
@app.exception_handler(ValidationError)
async def validation_error(request, exc):
    if request.app.state.settings.warmgrid_env == "production":
        return error(422, "validation", "Invalid input.")
    issues = exc.errors()
    fields = [".".join(map(str, e["loc"])) or "body" for e in issues]
    return error(422, "validation", issues[0]["msg"], fields)


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return error(exc.status_code, "http_error", str(exc.detail), headers=exc.headers)


@app.exception_handler(BotoCoreError)
@app.exception_handler(ClientError)
async def database_error(request, exc):
    log.error(json.dumps({"event": "database_error", "exception": type(exc).__name__}))
    return error(
        503, "database_unavailable", "Database unavailable. Check startup and schema."
    )

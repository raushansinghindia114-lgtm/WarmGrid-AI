import json
import logging
from time import perf_counter

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from .config import Settings
from .demo_transactions import router as demo_router
from .errors import DomainError
from .reporting.api import router as reporting_router
from .routes import ErrorDetail, ErrorResponse, health, router

app = FastAPI(
    title="WarmGrid AI",
    version="0.4.0",
    description="Local simulation only. No live assistance or dispatch. "
    "Use next_cursor as cursor to continue a filtered list.",
)
app.state.settings = Settings()
app.add_api_route("/health", health, tags=["Health"])
app.include_router(router)
app.include_router(reporting_router)
app.include_router(demo_router)

log = logging.getLogger("warmgrid")
log.setLevel(logging.INFO)
if not log.handlers:
    log.addHandler(logging.StreamHandler())
log.propagate = False


@app.middleware("http")
async def log_request(request, call_next):
    started = perf_counter()
    response = await call_next(request)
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


def error(status, code, message, fields=(), headers=None):
    detail = ErrorDetail(code=code, message=message, fields=list(fields))
    return JSONResponse(ErrorResponse(error=detail).model_dump(), status, headers=headers)


@app.exception_handler(DomainError)
async def domain_error(request, exc):
    return error(exc.status, exc.code, str(exc))


@app.exception_handler(RequestValidationError)
@app.exception_handler(ValidationError)
async def validation_error(request, exc):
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
        503, "database_unavailable", "Local database unavailable. Check startup and schema."
    )

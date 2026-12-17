from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from .config import Settings


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


app = FastAPI(title="WarmGrid AI", version="0.1.0")
app.state.settings = Settings()


@app.get("/health")
def health() -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse()

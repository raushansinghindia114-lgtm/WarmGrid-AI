from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        str_strip_whitespace=True,
    )

    warmgrid_env: Literal["development", "test", "production"] = "development"
    aws_profile: str = Field(default="warmgrid", min_length=1)
    aws_region: str = Field(default="us-east-1", min_length=1)
    max_distance_km: float = Field(default=50, gt=0, le=20016)
    max_age_hours: float = Field(default=24, gt=0, le=8760)
    proposal_ttl_seconds: int = Field(default=600, ge=1, le=3600)
    solver_timeout_seconds: float = Field(default=5, gt=0, le=60)
    solver_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    solver_workers: int = Field(default=1, ge=1, le=16)
    solver_deterministic: bool = True
    dynamodb_table: str = Field(default="warmgrid-local", pattern=r"^[A-Za-z0-9_.-]{3,255}$")
    dynamodb_endpoint_url: str = Field(
        default="http://127.0.0.1:8001",
        pattern=r"^http://(127\.0\.0\.1|localhost):[0-9]{1,5}$",
    )

    @field_validator("dynamodb_endpoint_url")
    @classmethod
    def check_port(cls, url: str) -> str:
        if not 1 <= int(url.rsplit(":", 1)[1]) <= 65535:
            raise ValueError("Invalid local port")
        return url

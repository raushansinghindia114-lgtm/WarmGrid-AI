import os
import re
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
        str_strip_whitespace=True,
    )

    warmgrid_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["INFO", "WARNING", "ERROR"] = "INFO"
    enable_demo: bool = True
    cors_allowed_origins: list[str] = Field(default_factory=list, max_length=5)
    aws_profile: str = Field(default="warmgrid", min_length=1)
    aws_region: str = Field(default="ap-southeast-2", min_length=1)
    ai_mode: Literal["manual", "mock", "live"] = "manual"
    bedrock_model_id: str = Field(
        default="amazon.nova-micro-v1:0", min_length=1, max_length=512
    )
    bedrock_api_secret: SecretStr | None = Field(default=None, min_length=32)
    bedrock_calls_per_minute: int = Field(default=3, ge=1, le=30)
    weather_mode: Literal["off", "simulated", "live"] = "off"
    weather_cache_seconds: int = Field(default=300, ge=0, le=900)
    weather_max_age_seconds: int = Field(default=3600, ge=900, le=7200)
    max_distance_km: float = Field(default=50, gt=0, le=20016)
    max_age_hours: float = Field(default=24, gt=0, le=8760)
    proposal_ttl_seconds: int = Field(default=600, ge=1, le=3600)
    solver_timeout_seconds: float = Field(default=5, gt=0, le=60)
    solver_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    solver_workers: int = Field(default=1, ge=1, le=16)
    solver_deterministic: bool = True
    dynamodb_table: str = Field(
        default="warmgrid-local", pattern=r"^[A-Za-z0-9_.-]{3,255}$"
    )
    dynamodb_endpoint_url: str | None = Field(
        default_factory=lambda data: (
            None
            if data.get("warmgrid_env") == "production"
            else "http://127.0.0.1:8001"
        ),
        pattern=r"^http://(127\.0\.0\.1|localhost|dynamodb):[0-9]{1,5}$",
    )

    @field_validator("dynamodb_endpoint_url")
    @classmethod
    def check_port(cls, url: str | None) -> str | None:
        if url is None:
            return None
        if not 1 <= int(url.rsplit(":", 1)[1]) <= 65535:
            raise ValueError("Invalid local port")
        return url

    def validate_runtime(self) -> None:
        public = self.warmgrid_env == "production"
        for origin in self.cors_allowed_origins:
            if not re.fullmatch(r"https://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", origin):
                raise ValueError("CORS requires an exact HTTPS origin")
        if public:
            if (
                self.dynamodb_endpoint_url is not None
                or not re.fullmatch(r"warmgrid-public-[a-z0-9-]+", self.dynamodb_table)
                or self.aws_region != "ap-southeast-2"
                or not self.cors_allowed_origins
                or self.ai_mode == "live"
                or self.weather_mode == "live"
                or os.getenv("AWS_PROFILE")
                or os.getenv("AWS_DEFAULT_PROFILE")
            ):
                raise ValueError("Invalid public demo configuration")
        elif (
            not self.dynamodb_endpoint_url
            or self.dynamodb_table.startswith("warmgrid-public-")
            or (
                self.dynamodb_endpoint_url.startswith("http://dynamodb:")
                and (
                    self.warmgrid_env != "test"
                    or self.dynamodb_endpoint_url != "http://dynamodb:8000"
                )
            )
        ):
            raise ValueError("Local settings require a local table and emulator")

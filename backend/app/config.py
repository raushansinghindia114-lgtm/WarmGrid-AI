from pathlib import Path
from typing import Literal

from pydantic import Field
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

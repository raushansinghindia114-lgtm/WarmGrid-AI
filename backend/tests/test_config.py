from pathlib import Path

import pytest
from app.config import Settings
from pydantic import ValidationError


def test_local_defaults(monkeypatch):
    for name in ("WARMGRID_ENV", "AWS_PROFILE", "AWS_REGION"):
        monkeypatch.delenv(name, raising=False)

    settings = Settings(_env_file=None)
    assert settings.warmgrid_env == "development"
    assert settings.aws_profile == "warmgrid"
    assert settings.aws_region == "ap-southeast-2"


def test_environment_overrides_file(monkeypatch):
    config = Path(__file__).with_name("settings.env")
    monkeypatch.delenv("WARMGRID_ENV", raising=False)
    monkeypatch.setenv("AWS_PROFILE", "sandbox")
    monkeypatch.setenv("AWS_REGION", "us-west-2")

    settings = Settings(_env_file=config)
    assert settings.warmgrid_env == "test"
    assert settings.aws_profile == "sandbox"
    assert settings.aws_region == "us-west-2"


def test_invalid_environment_fails_fast(monkeypatch):
    monkeypatch.setenv("WARMGRID_ENV", "typo")
    with pytest.raises(ValidationError, match="warmgrid_env"):
        Settings(_env_file=None)

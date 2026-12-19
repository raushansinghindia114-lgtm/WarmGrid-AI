import os

from mangum import Mangum

from .main import app

settings = app.state.settings
if settings.warmgrid_env == "development" or (
    settings.warmgrid_env == "test"
    and (
        os.getenv("AWS_ACCESS_KEY_ID")
        or settings.ai_mode == "live"
        or settings.weather_mode == "live"
        or not settings.dynamodb_table.startswith("warmgrid-rie-")
    )
):
    raise RuntimeError("Select production or explicit local emulator test settings")

handler = Mangum(app, lifespan="off")

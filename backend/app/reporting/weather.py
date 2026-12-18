"""Short-lived, best-effort weather enrichment. No report data leaves this module."""

from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Annotated, Literal

import requests
from pydantic import Field

from ..config import Settings
from ..models import Model, Timestamp, now
from .contracts import Coordinates

URL = "https://api.open-meteo.com/v1/forecast"
UNITS = {
    "temperature_2m": "°C",
    "apparent_temperature": "°C",
    "relative_humidity_2m": "%",
    "wind_speed_10m": "km/h",
    "precipitation": "mm",
}
type Temperature = Annotated[float, Field(strict=True, ge=-120, le=90)]


class Hour(Model):
    time: Timestamp
    temperature_c: Temperature


class Conditions(Model):
    observed_at: Timestamp
    temperature_c: Temperature
    apparent_temperature_c: Temperature
    relative_humidity_percent: float = Field(strict=True, ge=0, le=100)
    wind_speed_kmh: float = Field(strict=True, ge=0, le=500)
    precipitation_mm: float = Field(strict=True, ge=0, le=1000)
    forecast: list[Hour] = Field(min_length=6, max_length=6)
    minimum_forecast_c: Temperature


class Weather(Model):
    mode: Literal["off", "live", "simulated"]
    source: str | None = None
    available: bool = False
    reason: str | None = None
    age_seconds: int | None = None
    cached: bool = False
    conditions: Conditions | None = None


def fetch(point: Coordinates) -> dict:
    params = {
        "latitude": round(point.latitude, 2),
        "longitude": round(point.longitude, 2),
        "current": ",".join(UNITS),
        "hourly": "temperature_2m",
        "forecast_hours": 7,
        "timeformat": "unixtime",
        "timezone": "GMT",
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
    }
    for attempt in range(2):
        try:
            response = requests.get(URL, params=params, timeout=(2, 4), allow_redirects=False)
            if response.status_code >= 500 and not attempt:
                continue
            if response.status_code != 200:
                raise ValueError("weather unavailable")
            return response.json()
        except (requests.Timeout, requests.ConnectionError):
            if attempt:
                raise
    raise ValueError("weather unavailable")


def timestamp(value: int) -> datetime:
    if type(value) is not int:
        raise TypeError("Expected epoch seconds")
    return datetime.fromtimestamp(value, UTC)


def parse(payload: dict, at: datetime) -> Conditions:
    current, hourly = payload["current"], payload["hourly"]
    if (
        any(payload["current_units"][k] != u for k, u in UNITS.items())
        or payload["hourly_units"]["temperature_2m"] != "°C"
    ):
        raise ValueError("Unexpected units")
    next_hour = at.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    hours = [
        Hour(time=timestamp(t), temperature_c=v)
        for t, v in zip(hourly["time"], hourly["temperature_2m"], strict=True)
        if timestamp(t) >= next_hour
    ]
    if [h.time for h in hours] != [next_hour + timedelta(hours=i) for i in range(6)]:
        raise ValueError("Incomplete forecast")
    return Conditions(
        observed_at=timestamp(current["time"]),
        temperature_c=current["temperature_2m"],
        apparent_temperature_c=current["apparent_temperature"],
        relative_humidity_percent=current["relative_humidity_2m"],
        wind_speed_kmh=current["wind_speed_10m"],
        precipitation_mm=current["precipitation"],
        forecast=hours,
        minimum_forecast_c=min(h.temperature_c for h in hours),
    )


def simulation(at: datetime) -> Weather:
    hours = [
        Hour(
            time=at.replace(minute=0, second=0, microsecond=0) + timedelta(hours=i), temperature_c=t
        )
        for i, t in enumerate([6, 5, 4, 4, 5, 6], 1)
    ]
    return Weather(
        mode="simulated",
        available=True,
        age_seconds=0,
        source="SIMULATED",
        conditions=Conditions(
            observed_at=at,
            temperature_c=7,
            apparent_temperature_c=5,
            relative_humidity_percent=65,
            wind_speed_kmh=9,
            precipitation_mm=0,
            forecast=hours,
            minimum_forecast_c=4,
        ),
    )


class WeatherService:
    def __init__(self):
        self.cache: dict[tuple[float, float], tuple[datetime, Conditions]] = {}
        self.lock = Lock()

    def lookup(self, point: Coordinates | None, settings: Settings) -> Weather:
        mode = settings.weather_mode
        if not point or not point.confirmed:
            return Weather(mode=mode, reason="coordinates_unconfirmed")
        if mode == "off":
            return Weather(mode=mode, reason="disabled")
        at = now()
        if mode == "simulated":
            return simulation(at)
        source = "Open-Meteo · https://open-meteo.com/"
        key = (round(point.latitude, 2), round(point.longitude, 2))
        with self.lock:
            self.cache = {
                k: v
                for k, v in self.cache.items()
                if 0 <= (at - v[0]).total_seconds() < settings.weather_cache_seconds
                and v[1].forecast[0].time > at
            }
            entry = self.cache.get(key)
        try:
            data = entry[1] if entry else parse(fetch(point), at)
        except (requests.RequestException, KeyError, TypeError, ValueError, OverflowError, OSError):
            return Weather(mode=mode, source=source, reason="unavailable")
        age = (at - data.observed_at).total_seconds()
        if not 0 <= age <= settings.weather_max_age_seconds:
            return Weather(mode=mode, source=source, reason="stale_or_future", age_seconds=int(age))
        if not entry and settings.weather_cache_seconds:
            with self.lock:
                if len(self.cache) >= 128:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[key] = (at, data)
        return Weather(
            mode=mode,
            source=source,
            available=True,
            conditions=data,
            age_seconds=int(age),
            cached=bool(entry),
        )

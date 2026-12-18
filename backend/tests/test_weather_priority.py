from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
import requests
from app.config import Settings
from app.main import app
from app.reporting import weather
from app.reporting.contracts import Coordinates, Facts
from app.reporting.priority import assess

AT = datetime(2026, 1, 5, 6, 12, tzinfo=UTC)
POINT = Coordinates(latitude=28.613, longitude=77.2051, confirmed=True)


@pytest.fixture
def live(monkeypatch):
    payload = {
        "current_units": weather.UNITS.copy(),
        "hourly_units": {"temperature_2m": "°C"},
        "current": dict(
            zip(weather.UNITS, [7, 6, 60, 20, 1], strict=True), time=int(AT.timestamp()) - 60
        ),
        "hourly": {
            "temperature_2m": [7, 6, 5, 4, 3, 5, 6],
            "time": [int(AT.replace(minute=0).timestamp()) + 3600 * i for i in range(7)],
        },
    }
    get = Mock()
    get.return_value.status_code = 200
    get.return_value.json.return_value = payload
    monkeypatch.setattr(weather.requests, "get", get)
    monkeypatch.setattr(weather, "now", lambda: AT)
    settings = Settings(
        _env_file=None, weather_mode="live", weather_cache_seconds=90, weather_max_age_seconds=3600
    )
    monkeypatch.setattr(app, "state", Mock(settings=settings))
    return get, payload, settings


def test_cache_freshness_and_units(live, monkeypatch):
    get, _, settings = live
    service = weather.WeatherService()
    result = service.lookup(POINT, settings)
    assert result.mode == "live" and result.available and not result.cached
    assert result.conditions.minimum_forecast_c == 3 and len(result.conditions.forecast) == 6
    assert result.conditions.relative_humidity_percent == 60
    assert get.call_args.kwargs["params"]["latitude"] == 28.61
    assert get.call_args.kwargs["params"]["longitude"] == 77.21
    monkeypatch.setattr(weather, "now", lambda: AT + timedelta(seconds=40))
    result = service.lookup(POINT, settings)
    assert result.cached and result.age_seconds == 100 and get.call_count == 1
    monkeypatch.setattr(weather, "now", lambda: AT + timedelta(seconds=100))
    assert not service.lookup(POINT, settings).cached and get.call_count == 2


@pytest.mark.parametrize(
    "problem", ["humidity", "forecast", "stale", "units", "timeout", "future", "nan", "http"]
)
def test_bad_weather_rejected(problem, live):
    get, data, settings = live
    if problem == "humidity":
        data["current"]["relative_humidity_2m"] = 101
    if problem == "forecast":
        data["hourly"]["time"].pop()
    if problem == "units":
        data["current_units"]["temperature_2m"] = "°F"
    if problem == "stale":
        data["current"]["time"] -= 3601
    if problem == "future":
        data["current"]["time"] += 7200
    if problem == "timeout":
        get.side_effect = requests.Timeout()
    if problem == "nan":
        data["current"]["precipitation"] = float("nan")
    if problem == "http":
        get.return_value.status_code = 502
    result = weather.WeatherService().lookup(POINT, settings)
    assert not result.available and result.conditions is None
    assert get.call_count == (2 if problem in {"timeout", "http"} else 1)


@pytest.mark.anyio
async def test_coordinates_and_failure_workflow(live, client, monkeypatch):
    get, _, _ = live
    monkeypatch.setattr("app.reporting.api.weather", weather.WeatherService())
    params = POINT.model_dump()
    for wrong in [{"latitude": 91}, {"longitude": 181}]:
        assert (await client.get("weather", params=params | wrong)).status_code == 422
    assert not (await client.get("weather", params=params | {"confirmed": False})).json()[
        "available"
    ]
    assert not get.called
    get.side_effect = requests.ConnectionError()
    response = await client.post(
        "priority/assess",
        json={
            "coordinates": params,
            "facts": {
                "people_count": 3,
                "elderly_count": 1,
                "location_text": "Private Landmark",
                "waiting_minutes": 120,
                "reported_exposure": "cold",
                "required_facilities": ["blankets", "warm clothing"],
                "accessibility_requirements": ["step-free"],
                "shelter_required": True,
            },
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["suggested_priority"] == "CRITICAL" and not data["weather_available"]
    assert len(data["contributing_factors"]) == 7
    assert "weather unavailable" in data["priority_explanation"]
    assert "Private Landmark" not in str(get.call_args)


def test_additive_priority_no_double_count():
    facts = Facts(children_count=1, vulnerability_factors=["children"], waiting_minutes=60)
    assert assess(facts, weather.Weather(mode="off"))["score"] == 3
    assert assess(facts, weather.simulation(AT))["score"] == 5

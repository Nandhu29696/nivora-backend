"""Open-Meteo forecast and geocoding client, with a small in-process cache."""

import time
from dataclasses import dataclass, field

import httpx

from app.core.config import get_settings
from app.services import usage

transport: httpx.AsyncBaseTransport | None = None
CACHE_SECONDS = 600
_cache: dict[tuple[float, float], tuple[float, "Forecast"]] = {}


class WeatherError(Exception):
    pass


@dataclass
class Hour:
    time: str  # local ISO time at the place, e.g. 2026-11-29T15:00
    temperature: float
    precipitation: float  # mm
    precipitation_probability: int  # %
    weather_code: int
    wind_gusts: float  # km/h


@dataclass
class Day:
    date: str
    temp_min: float
    temp_max: float
    precipitation_probability: int
    weather_code: int


@dataclass
class Forecast:
    timezone: str
    utc_offset_seconds: int
    current_time: str
    temperature: float
    apparent_temperature: float
    precipitation: float
    weather_code: int
    wind_speed: float
    hours: list[Hour] = field(default_factory=list)
    days: list[Day] = field(default_factory=list)


@dataclass
class PlaceResult:
    name: str
    latitude: float
    longitude: float
    timezone: str
    country_code: str | None = None


# Open-Meteo forecasts reach 16 days ahead (today plus 15).
MAX_FORECAST_DAYS = 16
_range_cache: dict[tuple[float, float, str, str], tuple[float, list[Day]]] = {}


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10, transport=transport,
                             event_hooks=usage.http_hooks("open_meteo"))


async def search(query: str) -> list[PlaceResult]:
    url = f"{get_settings().open_meteo_geocoding_url}/search"
    try:
        async with _client() as c:
            res = await c.get(url, params={"name": query, "count": 5, "language": "en"})
        res.raise_for_status()
        rows = res.json().get("results") or []
    except (httpx.HTTPError, ValueError) as exc:
        raise WeatherError("Place search is unavailable") from exc
    return [
        PlaceResult(
            name=", ".join(p for p in (r.get("name"), r.get("admin1"), r.get("country")) if p),
            latitude=r["latitude"], longitude=r["longitude"], timezone=r.get("timezone", "UTC"),
            country_code=(r.get("country_code") or None),
        )
        for r in rows
    ]


async def forecast(latitude: float, longitude: float) -> Forecast:
    key = (round(latitude, 2), round(longitude, 2))
    hit = _cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,precipitation,precipitation_probability,weather_code,"
                  "wind_gusts_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                 "precipitation_probability_max",
        "timezone": "auto",
        "forecast_days": 5,
    }
    try:
        async with _client() as c:
            res = await c.get(f"{get_settings().open_meteo_base_url}/forecast", params=params)
        res.raise_for_status()
        data = res.json()
        cur, h, d = data["current"], data["hourly"], data["daily"]
        result = Forecast(
            timezone=data.get("timezone", "UTC"),
            utc_offset_seconds=int(data.get("utc_offset_seconds", 0)),
            current_time=cur["time"],
            temperature=cur["temperature_2m"],
            apparent_temperature=cur["apparent_temperature"],
            precipitation=cur["precipitation"],
            weather_code=int(cur["weather_code"]),
            wind_speed=cur["wind_speed_10m"],
            hours=[
                Hour(t, h["temperature_2m"][i], h["precipitation"][i] or 0.0,
                     int(h["precipitation_probability"][i] or 0), int(h["weather_code"][i]),
                     h["wind_gusts_10m"][i] or 0.0)
                for i, t in enumerate(h["time"])
            ],
            days=[
                Day(t, d["temperature_2m_min"][i], d["temperature_2m_max"][i],
                    int(d["precipitation_probability_max"][i] or 0), int(d["weather_code"][i]))
                for i, t in enumerate(d["time"])
            ],
        )
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise WeatherError("Forecast is unavailable right now") from exc
    _cache[key] = (time.monotonic() + CACHE_SECONDS, result)
    return result


async def daily_range(latitude: float, longitude: float, start: str, end: str) -> list[Day]:
    """Daily forecast for start..end (ISO dates, local to the place), within the 16-day window."""
    key = (round(latitude, 2), round(longitude, 2), start, end)
    hit = _range_cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    params = {
        "latitude": latitude, "longitude": longitude, "timezone": "auto",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                 "precipitation_probability_max",
        "start_date": start, "end_date": end,
    }
    try:
        async with _client() as c:
            res = await c.get(f"{get_settings().open_meteo_base_url}/forecast", params=params)
        res.raise_for_status()
        d = res.json()["daily"]
        days = [
            Day(t, d["temperature_2m_min"][i], d["temperature_2m_max"][i],
                int(d["precipitation_probability_max"][i] or 0), int(d["weather_code"][i]))
            for i, t in enumerate(d["time"])
            if d["temperature_2m_max"][i] is not None
        ]
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise WeatherError("Forecast is unavailable right now") from exc
    _range_cache[key] = (time.monotonic() + CACHE_SECONDS, days)
    return days

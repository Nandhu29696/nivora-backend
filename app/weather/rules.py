"""Pure weather logic: WMO codes to words, and severe-weather detection.

Open-Meteo has no official warnings feed, so warnings are derived from the forecast with
conservative thresholds. Official national warnings can be added later as another source.
"""

from dataclasses import dataclass

from app.integrations.open_meteo import Hour

WMO = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Freezing drizzle", 57: "Heavy freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Heavy freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Violent showers",
    85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
}

THUNDER = {95, 96, 99}
SNOW = {71, 73, 75, 77, 85, 86}
FREEZING = {56, 57, 66, 67}

HEAVY_RAIN_MM = 4.0  # per hour
RAIN_MM = 1.5
RAIN_PROBABILITY = 70
STRONG_GUST = 60.0  # km/h
VIOLENT_GUST = 90.0


def describe(code: int) -> str:
    return WMO.get(code, "Unsettled")


@dataclass
class Warning:
    kind: str  # heavy_rain | rain | strong_wind | thunderstorm | snow | ice
    title: str
    start: str  # local time
    end: str
    urgent: bool  # thunderstorms and violent gusts break through quiet hours


def _windows(hours: list[Hour], test) -> list[tuple[Hour, Hour]]:  # type: ignore[no-untyped-def]
    spans, start, prev = [], None, None
    for h in hours:
        if test(h):
            start = start or h
            prev = h
        elif start:
            spans.append((start, prev))
            start = None
    if start:
        spans.append((start, prev))
    return spans  # type: ignore[return-value]


def _hhmm(local_iso: str) -> str:
    return local_iso[11:16]


def _end(h: Hour) -> str:
    hour = int(h.time[11:13]) + 1
    return f"{hour % 24:02d}:00"


def detect(hours: list[Hour]) -> list[Warning]:
    """Warnings for the given hours (normally the next 12), most serious first."""
    found: list[Warning] = []

    def add(kind: str, label: str, test, urgent=lambda s, e: False) -> None:  # type: ignore[no-untyped-def]
        for s, e in _windows(hours, test)[:1]:
            found.append(Warning(kind, f"{label} {_hhmm(s.time)}–{_end(e)}", s.time, e.time,
                                 urgent(s, e)))

    add("thunderstorm", "Thunderstorms", lambda h: h.weather_code in THUNDER,
        urgent=lambda s, e: True)
    add("strong_wind", "Strong wind gusts", lambda h: h.wind_gusts >= STRONG_GUST,
        urgent=lambda s, e: max(s.wind_gusts, e.wind_gusts) >= VIOLENT_GUST)
    add("ice", "Freezing rain or ice",
        lambda h: h.weather_code in FREEZING or (h.temperature <= 0 and h.precipitation > 0))
    add("snow", "Snow", lambda h: h.weather_code in SNOW and h.precipitation > 0)
    heavy = _windows(hours, lambda h: h.precipitation >= HEAVY_RAIN_MM)
    if heavy:
        add("heavy_rain", "Heavy rain", lambda h: h.precipitation >= HEAVY_RAIN_MM)
    else:
        add("rain", "Rain", lambda h: h.precipitation >= RAIN_MM
            and h.precipitation_probability >= RAIN_PROBABILITY)
    return found


# ---- climate extremes: heat, cold, UV and air ------------------------------------------------
# Fixed, conservative thresholds (the forecast has no local "normal" to compare with).
HEATWAVE_MAX = 35.0  # °C daytime high, for HEATWAVE_DAYS days in a row
HEATWAVE_DAYS = 3
EXTREME_FEELS = 40.0  # °C feels-like high: dangerous heat even on a single day
DANGER_FEELS = 45.0  # breaks through quiet hours
COLD_FEELS = -15.0  # °C feels-like low
UV_VERY_HIGH = 8.0
AQI_UNHEALTHY = 151  # US AQI: unhealthy for everyone
AQI_VERY_UNHEALTHY = 201


def _day_name(iso_date: str, today: str) -> str:
    if iso_date == today:
        return "today"
    from datetime import date  # noqa: PLC0415 - local to keep this module import-light
    return date.fromisoformat(iso_date).strftime("%a")


def climate_warnings(days: list, air=None, today: str | None = None) -> list[Warning]:  # type: ignore[no-untyped-def]
    """Heat, cold, UV and air-quality warnings from the daily forecast and air quality."""
    found: list[Warning] = []
    if not days:
        return found
    today = today or days[0].date

    def feels_hi(d) -> float:  # type: ignore[no-untyped-def]
        return d.feels_max if d.feels_max is not None else d.temp_max

    # Heatwave: several hot days in a row.
    run: list = []
    for d in days:
        if d.temp_max >= HEATWAVE_MAX or feels_hi(d) >= EXTREME_FEELS:
            run.append(d)
            if len(run) >= HEATWAVE_DAYS:
                break
        else:
            run = []
    hottest = max(days[:2], key=feels_hi)
    if len(run) >= HEATWAVE_DAYS:
        peak = max(feels_hi(d) for d in run)
        found.append(Warning(
            "heatwave", f"Heatwave from {_day_name(run[0].date, today)}: {len(run)}+ days up to "
            f"{round(peak)}°C. Drink water, stay out of the midday sun", run[0].date,
            run[-1].date, peak >= DANGER_FEELS))
    elif feels_hi(hottest) >= EXTREME_FEELS:
        found.append(Warning(
            "extreme_heat", f"Extreme heat {_day_name(hottest.date, today)}: feels like "
            f"{round(feels_hi(hottest))}°C", hottest.date, hottest.date,
            feels_hi(hottest) >= DANGER_FEELS))

    cold = [d for d in days[:3] if (d.feels_min if d.feels_min is not None else d.temp_min)
            <= COLD_FEELS]
    if cold:
        low = min((d.feels_min if d.feels_min is not None else d.temp_min) for d in cold)
        found.append(Warning("cold_wave", f"Severe cold {_day_name(cold[0].date, today)}: feels "
                             f"like {round(low)}°C", cold[0].date, cold[-1].date, low <= -25))

    if days[0].uv_max is not None and days[0].uv_max >= UV_VERY_HIGH:
        found.append(Warning("uv", f"Very high UV today ({round(days[0].uv_max)}): cover up "
                             "around midday", days[0].date, days[0].date, False))

    if air is not None:
        worst = max((v for v in (air.us_aqi, air.peak_aqi) if v is not None), default=None)
        if worst is not None and worst >= AQI_UNHEALTHY:
            word = "Very unhealthy" if worst >= AQI_VERY_UNHEALTHY else "Unhealthy"
            found.append(Warning("air_quality", f"{word} air (AQI {worst}): limit time outdoors",
                                 today, today, worst >= AQI_VERY_UNHEALTHY))
    return found


# Kinds sent as alerts. Very high UV shows on the Weather page only: in sunny places it is
# an everyday thing, and a daily push about it would be noise.
CLIMATE_KINDS = ("heatwave", "extreme_heat", "cold_wave", "air_quality")


def aqi_label(aqi: int | None) -> str | None:
    """The US AQI band, in words."""
    if aqi is None:
        return None
    for top, label in ((50, "Good"), (100, "Moderate"), (150, "Unhealthy for sensitive groups"),
                       (200, "Unhealthy"), (300, "Very unhealthy")):
        if aqi <= top:
            return label
    return "Hazardous"

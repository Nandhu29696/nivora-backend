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

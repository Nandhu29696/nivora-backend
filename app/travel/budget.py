"""Budget estimates. Pure and deterministic: rough ranges, never prices or quotes.

Costs start from a mid-priced UK baseline (in GBP) and are scaled by a rough cost-of-travel
index for the destination country, the chosen style, the number of nights and travellers.
Getting there is estimated from the distance between the user's home place and the trip.
"""

import math
from dataclasses import dataclass, field

# Relative cost of a trip compared with the UK (1.0). Rough, for estimates only.
COST_INDEX: dict[str, float] = {
    "GB": 1.0, "IE": 1.05, "FR": 0.95, "DE": 0.9, "NL": 1.0, "BE": 0.95, "LU": 1.1,
    "CH": 1.45, "AT": 0.95, "IT": 0.85, "ES": 0.75, "PT": 0.65, "GR": 0.7, "NO": 1.25,
    "SE": 1.0, "DK": 1.15, "FI": 1.0, "IS": 1.4, "PL": 0.55, "CZ": 0.6, "HU": 0.55,
    "HR": 0.7, "TR": 0.5, "US": 1.15, "CA": 1.0, "MX": 0.55, "BR": 0.5, "AR": 0.45,
    "AU": 1.05, "NZ": 1.0, "JP": 0.8, "KR": 0.75, "CN": 0.6, "TH": 0.45, "VN": 0.35,
    "ID": 0.4, "MY": 0.45, "SG": 1.1, "IN": 0.3, "LK": 0.35, "AE": 1.0, "EG": 0.35,
    "MA": 0.45, "ZA": 0.5, "KE": 0.5,
}
DEFAULT_INDEX = 0.8

STYLES = {"budget": "budget", "mid": "mid-range", "comfort": "comfort"}

# GBP at index 1.0: per room-night for stays, per person per day for the rest.
BASE = {
    "stay": {"budget": 70, "mid": 130, "comfort": 240},
    "food": {"budget": 25, "mid": 45, "comfort": 85},
    "local": {"budget": 6, "mid": 12, "comfort": 25},
    "activities": {"budget": 10, "mid": 25, "comfort": 50},
}
TRAVEL_STYLE = {"budget": 0.8, "mid": 1.0, "comfort": 1.6}

# Approximate rates from GBP. Estimates only; shown with a "rough" note.
FX = {"GBP": (1.0, "£"), "EUR": (1.17, "€"), "USD": (1.27, "$"), "INR": (106.0, "₹"),
      "AUD": (1.93, "A$"), "CAD": (1.74, "C$")}


@dataclass
class Line:
    category: str
    label: str
    low: int
    high: int
    basis: str


@dataclass
class Estimate:
    currency: str
    symbol: str
    lines: list[Line] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def total_low(self) -> int:
        return sum(line.low for line in self.lines)

    @property
    def total_high(self) -> int:
        return sum(line.high for line in self.lines)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def getting_there_per_person(km: float, style: str) -> tuple[float, str]:
    """Return trip cost per person, GBP, and how they'd likely travel."""
    if km < 50:
        return 10.0, "local"
    if km < 400:
        return (30 + 0.12 * km) * TRAVEL_STYLE[style], "train or coach"
    return (60 + 0.07 * km) * TRAVEL_STYLE[style], "flights"


def _range(value: float, rate: float) -> tuple[int, int]:
    def r10(x: float) -> int:
        return int(round(x * rate / 10.0) * 10)
    return r10(value * 0.8), r10(value * 1.25)


def estimate(*, nights: int, travellers: int, style: str, country_code: str | None,
             distance: float | None, currency: str = "GBP") -> Estimate:
    rate, symbol = FX.get(currency, FX["GBP"])
    currency = currency if currency in FX else "GBP"
    index = COST_INDEX.get((country_code or "").upper(), DEFAULT_INDEX)
    days = max(nights, 0) + 1
    rooms = math.ceil(travellers / 2)
    people = f"{travellers} {'person' if travellers == 1 else 'people'}"
    est = Estimate(currency=currency, symbol=symbol)

    if distance is not None:
        per_person, how = getting_there_per_person(distance, style)
        low, high = _range(per_person * travellers, rate)
        est.lines.append(Line("getting_there", "Getting there", low, high,
                              f"Return {how}, about {int(distance):,} km each way, {people}"))
    else:
        est.notes.append("Add your home place in Weather to estimate the cost of getting there.")

    if nights > 0:
        low, high = _range(BASE["stay"][style] * index * rooms * nights, rate)
        est.lines.append(Line("stay", "Stay", low, high,
                              f"{nights} night{'s' if nights != 1 else ''} · {rooms} "
                              f"room{'s' if rooms != 1 else ''} · {STYLES[style]}"))
    for cat, label in (("food", "Food"), ("local", "Local transport"),
                       ("activities", "Activities")):
        low, high = _range(BASE[cat][style] * index * travellers * days, rate)
        est.lines.append(Line(cat, label, low, high,
                              f"{days} day{'s' if days != 1 else ''} · {people}"))
    est.notes.append("Rough estimate from typical costs; real prices vary with dates and "
                     "availability. Personal AI Agent never books or pays.")
    return est

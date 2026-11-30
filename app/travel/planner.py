"""Pure planning helpers: interests, template itineraries, packing lists, booking links and
destination suggestions. No I/O, so every rule here is unit-tested directly."""

from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import quote, urlencode

INTERESTS: dict[str, str] = {
    "food": "Food", "culture": "Museums & culture", "history": "History",
    "outdoors": "Outdoors", "beach": "Beach", "nightlife": "Nightlife",
    "shopping": "Shopping", "family": "Family", "relax": "Relaxing",
}

# (morning, afternoon, evening) ideas per interest; the template rotates through them.
IDEAS: dict[str, list[tuple[str, str, str]]] = {
    "food": [("Food market and coffee where locals go", "Lunch at a traditional spot",
              "Dinner at a well-reviewed local restaurant"),
             ("Bakery breakfast", "Cooking class or food tour", "Try a regional speciality")],
    "culture": [("The main museum or gallery", "Smaller gallery or local exhibition",
                 "Concert, theatre or live music")],
    "history": [("Old town walking route", "Cathedral, castle or main historic site",
                 "Evening walk through the historic centre")],
    "outdoors": [("Park, coast or viewpoint walk", "Day hike or bike ride nearby",
                  "Sunset from a viewpoint")],
    "beach": [("Beach morning", "Lunch by the sea, then a swim", "Seafront dinner")],
    "nightlife": [("Slow start", "Explore a lively neighbourhood",
                   "Bars or a music venue in the evening")],
    "shopping": [("Independent shops and markets", "Main shopping street",
                  "Dinner near the shops")],
    "family": [("Zoo, aquarium or science centre", "Playground or park picnic",
                "Early, relaxed dinner")],
    "relax": [("Lie-in and a long breakfast", "Spa, garden or café time",
               "Quiet dinner nearby")],
}
GENERAL = [("Walk the main sights", "Explore a different neighbourhood",
            "Dinner somewhere recommended locally")]
INDOOR = ("Rain likely: keep an indoor option, such as a museum, market or café")


def short_name(destination: str) -> str:
    return destination.split(",")[0].strip()


def country_name(place_name: str) -> str:
    return place_name.split(",")[-1].strip().lower()


def trip_dates(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def template_itinerary(destination: str, start: date, end: date, interests: list[str],
                       rainy_days: set[str]) -> list[dict[str, str]]:
    """A simple, honest plan: arrive, themed days from the user's interests, travel home."""
    city = short_name(destination)
    dates = trip_dates(start, end)
    pool: list[tuple[str, str, str, str]] = []
    for key in interests or []:
        for idea in IDEAS.get(key, []):
            pool.append((INTERESTS.get(key, key), *idea))
    if not pool:
        pool = [("Explore", *g) for g in GENERAL]

    days: list[dict[str, str]] = []
    for i, d in enumerate(dates):
        iso = d.isoformat()
        if i == 0:
            day = {"title": f"Arrive in {city}", "morning": "Travel",
                   "afternoon": "Check in and walk the area around your stay",
                   "evening": "Easy dinner nearby"}
        elif i == len(dates) - 1:
            day = {"title": "Last morning and travel home", "morning": "Pack and check out",
                   "afternoon": "Travel home", "evening": ""}
        else:
            label, morning, afternoon, evening = pool[(i - 1) % len(pool)]
            day = {"title": label, "morning": morning, "afternoon": afternoon,
                   "evening": evening}
        if iso in rainy_days and 0 < i < len(dates) - 1:
            day["afternoon"] = INDOOR
        days.append({"date": iso, **day})
    return days


@dataclass
class DayWeather:
    date: str
    temp_min: float
    temp_max: float
    rain_probability: int


def packing_list(*, nights: int, interests: list[str], international: bool,
                 weather: list[DayWeather]) -> tuple[list[str], list[str]]:
    """Return (things to pack, things to do before going)."""
    sets = min(max(nights, 1), 7)
    pack = [f"Clothes for {sets} day{'s' if sets != 1 else ''}", "Underwear and socks",
            "Sleepwear", "Toiletries", "Medicines you take", "Phone charger",
            "Tickets and booking confirmations"]
    prep = []
    if international:
        pack += ["Passport", "Plug adapter (check the socket type)", "Bank card that works abroad"]
        prep += ["Check your passport is valid for the whole trip",
                 "Check entry rules or visas for your destination",
                 "Arrange travel insurance"]
    else:
        pack.append("Photo ID")

    if weather:
        if any(w.rain_probability >= 50 for w in weather):
            pack.append("Umbrella or rain jacket")
        if max(w.temp_max for w in weather) >= 24:
            pack += ["Sunscreen", "Sunglasses", "Sun hat"]
        if min(w.temp_min for w in weather) <= 5:
            pack += ["Warm coat", "Gloves and a warm hat"]
    else:
        pack.append("Layers for changeable weather")

    extras = {
        "outdoors": ["Comfortable walking shoes", "Reusable water bottle", "Small day bag"],
        "beach": ["Swimwear", "Beach towel", "Sunscreen"],
        "nightlife": ["An evening outfit"],
        "family": ["Snacks and games for the journey", "Children's medicines"],
        "relax": ["A book or e-reader"],
    }
    for key in interests:
        pack += extras.get(key, [])
    return list(dict.fromkeys(pack)), prep


def booking_links(*, destination: str, start: date, end: date, travellers: int,
                  home: str | None) -> list[dict[str, str]]:
    """Searches on provider sites. The user books there; Personal AI Agent never books or pays."""
    city = short_name(destination)
    s, e = start.isoformat(), end.isoformat()
    links = [
        {"kind": "stay", "name": "Booking.com",
         "url": "https://www.booking.com/searchresults.html?" + urlencode(
             {"ss": destination, "checkin": s, "checkout": e, "group_adults": travellers,
              "no_rooms": max(1, (travellers + 1) // 2)})},
        {"kind": "stay", "name": "Airbnb",
         "url": f"https://www.airbnb.com/s/{quote(destination)}/homes?" + urlencode(
             {"checkin": s, "checkout": e, "adults": travellers})},
    ]
    q = f"Flights to {city} on {s} through {e}" + (f" from {short_name(home)}" if home else "")
    links.append({"kind": "transport", "name": "Google Flights",
                  "url": "https://www.google.com/travel/flights?" + urlencode({"q": q})})
    if home:
        links.append({"kind": "transport", "name": "Rome2Rio (all ways to get there)",
                      "url": f"https://www.rome2rio.com/map/{quote(short_name(home))}/"
                             f"{quote(city)}"})
    return links


@dataclass(frozen=True)
class Suggestion:
    name: str
    country_code: str
    latitude: float
    longitude: float
    timezone: str
    tags: tuple[str, ...]
    months: tuple[int, ...]  # months that are usually good to visit
    blurb: str


SUGGESTIONS: list[Suggestion] = [
    Suggestion("Lisbon, Portugal", "PT", 38.72, -9.14, "Europe/Lisbon",
               ("food", "history", "culture", "nightlife"), (3, 4, 5, 6, 9, 10, 11, 12),
               "Hills, trams, custard tarts and mild winters."),
    Suggestion("Porto, Portugal", "PT", 41.15, -8.61, "Europe/Lisbon",
               ("food", "history", "culture"), (4, 5, 6, 9, 10),
               "Riverside old town and port cellars."),
    Suggestion("Seville, Spain", "ES", 37.39, -5.98, "Europe/Madrid",
               ("history", "culture", "food", "nightlife"), (2, 3, 4, 5, 10, 11),
               "Flamenco, tapas and Moorish palaces."),
    Suggestion("Barcelona, Spain", "ES", 41.39, 2.17, "Europe/Madrid",
               ("beach", "culture", "food", "nightlife"), (4, 5, 6, 9, 10),
               "Gaudí, beaches and late dinners."),
    Suggestion("Rome, Italy", "IT", 41.9, 12.5, "Europe/Rome",
               ("history", "culture", "food"), (3, 4, 5, 9, 10, 11),
               "Ancient sites and long lunches."),
    Suggestion("Copenhagen, Denmark", "DK", 55.68, 12.57, "Europe/Copenhagen",
               ("food", "culture", "family"), (5, 6, 7, 8, 12),
               "Bikes, design and Christmas markets."),
    Suggestion("Edinburgh, United Kingdom", "GB", 55.95, -3.19, "Europe/London",
               ("history", "culture", "outdoors"), (5, 6, 7, 8, 12),
               "Castle, closes and Arthur's Seat."),
    Suggestion("Amsterdam, Netherlands", "NL", 52.37, 4.9, "Europe/Amsterdam",
               ("culture", "history", "nightlife", "shopping"), (4, 5, 6, 9),
               "Canals, galleries and cycling."),
    Suggestion("Kraków, Poland", "PL", 50.06, 19.94, "Europe/Warsaw",
               ("history", "food", "nightlife"), (5, 6, 9, 12),
               "Medieval square and good value."),
    Suggestion("Reykjavík, Iceland", "IS", 64.15, -21.94, "Atlantic/Reykjavik",
               ("outdoors",), (1, 2, 3, 6, 7, 8, 9),
               "Northern lights in winter, midnight sun in summer."),
    Suggestion("Madeira (Funchal), Portugal", "PT", 32.65, -16.91, "Atlantic/Madeira",
               ("outdoors", "relax"), (1, 2, 3, 4, 5, 10, 11, 12),
               "Levada walks and spring all year."),
    Suggestion("Tenerife, Spain", "ES", 28.29, -16.63, "Atlantic/Canary",
               ("beach", "outdoors", "family", "relax"), (1, 2, 3, 11, 12),
               "Winter sun and a volcano to climb."),
    Suggestion("Marrakesh, Morocco", "MA", 31.63, -8.01, "Africa/Casablanca",
               ("food", "shopping", "culture"), (3, 4, 10, 11),
               "Souks, riads and the Atlas nearby."),
    Suggestion("Lake Bled, Slovenia", "SI", 46.37, 14.11, "Europe/Ljubljana",
               ("outdoors", "relax"), (5, 6, 7, 8, 9),
               "Alpine lake, island church and hikes."),
    Suggestion("Vienna, Austria", "AT", 48.21, 16.37, "Europe/Vienna",
               ("culture", "history", "food"), (4, 5, 9, 10, 12),
               "Coffee houses, palaces and concerts."),
    Suggestion("Crete, Greece", "GR", 35.24, 24.81, "Europe/Athens",
               ("beach", "history", "food", "family"), (5, 6, 9, 10),
               "Beaches, gorges and Minoan ruins."),
    Suggestion("Tokyo, Japan", "JP", 35.68, 139.69, "Asia/Tokyo",
               ("food", "culture", "shopping", "nightlife"), (3, 4, 10, 11),
               "Neighbourhoods to get lost in, and the best food anywhere."),
    Suggestion("New York, United States", "US", 40.71, -74.01, "America/New_York",
               ("culture", "food", "shopping", "nightlife"), (4, 5, 9, 10, 12),
               "Museums, parks and every cuisine."),
]


def suggest(month: int | None, interests: list[str], limit: int = 6) -> list[tuple[Suggestion,
                                                                                    str]]:
    """Rank curated destinations by interests matched, then by a good month."""
    scored = []
    for s in SUGGESTIONS:
        matched = [i for i in interests if i in s.tags]
        good_month = month is None or month in s.months
        score = len(matched) * 2 + (1 if good_month else -2)
        if interests and not matched:
            continue
        reasons = []
        if matched:
            reasons.append(", ".join(INTERESTS[i] for i in matched))
        if month is not None:
            reasons.append("good time to go" if good_month else "not the best month")
        scored.append((score, s, " · ".join(reasons) or s.blurb))
    scored.sort(key=lambda x: (-x[0], x[1].name))
    return [(s, reason) for _, s, reason in scored[:limit]]

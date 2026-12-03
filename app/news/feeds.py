"""Public RSS feeds the News Agent reads, by topic.

Publishers' feed terms usually allow personal, non-commercial use with links back to the
article. A commercial launch needs licensed feeds or a news API.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Feed:
    source: str
    url: str


TOPICS: dict[str, str] = {
    "top": "Top stories",
    "world": "World",
    "business": "Business",
    "technology": "Technology",
    "science": "Science",
    "health": "Health",
    "climate": "Climate",
    "sport": "Sport",
    "entertainment": "Entertainment",
}

FEEDS: dict[str, list[Feed]] = {
    "top": [
        Feed("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
        Feed("NPR", "https://feeds.npr.org/1001/rss.xml"),
    ],
    "world": [
        Feed("BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        Feed("The Guardian", "https://www.theguardian.com/world/rss"),
        Feed("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ],
    "business": [
        Feed("BBC News", "https://feeds.bbci.co.uk/news/business/rss.xml"),
        Feed("The Guardian", "https://www.theguardian.com/uk/business/rss"),
    ],
    "technology": [
        Feed("BBC News", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        Feed("The Guardian", "https://www.theguardian.com/uk/technology/rss"),
        Feed("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ],
    "science": [
        Feed("BBC News", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
        Feed("The Guardian", "https://www.theguardian.com/science/rss"),
    ],
    "health": [Feed("BBC News", "https://feeds.bbci.co.uk/news/health/rss.xml")],
    "climate": [
        Feed("The Guardian", "https://www.theguardian.com/environment/climate-crisis/rss"),
        Feed("The Guardian", "https://www.theguardian.com/environment/rss"),
    ],
    "sport": [
        Feed("BBC Sport", "https://feeds.bbci.co.uk/sport/rss.xml"),
        Feed("The Guardian", "https://www.theguardian.com/uk/sport/rss"),
    ],
    "entertainment": [
        Feed("BBC News", "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml"),
    ],
}

DEFAULT_TOPICS = ["top", "world", "technology"]

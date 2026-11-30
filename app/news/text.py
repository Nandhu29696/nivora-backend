"""Pure text helpers for the News Agent: cleaning, story matching and ranking."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import unescape

_TAG = re.compile(r"<[^>]+>")
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "with", "by",
    "from", "as", "is", "are", "was", "were", "be", "been", "it", "its", "this", "that",
    "after", "over", "into", "says", "say", "said", "new", "how", "why", "what", "who",
    "will", "can", "has", "have", "had", "not", "no", "up", "out", "more", "than", "about",
    "us", "uk", "live", "latest", "update", "updates",
}
SAME_STORY = 0.5


def clean(html: str, limit: int = 600) -> str:
    """HTML from a feed to short plain text. Feed text is untrusted and only ever displayed."""
    text = unescape(_TAG.sub(" ", html or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def tokens(title: str) -> set[str]:
    return {w for w in _WORD.findall(title.lower()) if w not in _STOP and len(w) > 2}


def similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


@dataclass
class Ranked:
    score: float
    reason: str | None


def rank(
    *,
    title: str,
    summary: str,
    topic: str,
    source_count: int,
    published_at: datetime,
    now: datetime,
    topics: list[str],
    keywords: list[str],
    muted: list[str],
    places: list[tuple[str, str]],  # (label, town)
) -> Ranked | None:
    """Score a story for one user, or None if it should be hidden."""
    haystack = f"{title} {summary}".lower()
    if any(m.lower() in haystack for m in muted if m.strip()):
        return None
    score, reason = 0.0, None
    if topic in topics:
        score += 3
    for kw in keywords:
        if kw.strip() and re.search(rf"\b{re.escape(kw.lower())}\b", haystack):
            score += 4
            reason = reason or f"Matches “{kw}”"
    for label, town in places:
        if town and re.search(rf"\b{re.escape(town.lower())}\b", haystack):
            score += 5
            reason = f"Mentions {town} ({label})"
            break
    score += min(source_count - 1, 3)
    age = now - published_at
    score += 3 if age < timedelta(hours=6) else 1.5 if age < timedelta(hours=24) else 0
    return Ranked(score, reason)

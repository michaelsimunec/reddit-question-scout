"""The free filter that runs before any model sees a post: fresh, unseen, a question, and on topic.

It costs nothing, so it does most of the cutting. Only what passes goes to the scoring step.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

EXCERPT_CHARS = 400
MAX_CANDIDATES = 40  # the most posts one scoring call is asked to read
QUESTION_STARTS = ("how ", "what ", "why ", "when ", "where ", "which ", "should ", "can ", "could ", "does ",
                   "do ", "is ", "are ", "any ", "anyone", "anybody", "help", "advice", "struggling", "confused",
                   "question")


def looks_like_question(title: str, body: str = "") -> bool:
    """A question mark in the title or near the top of the body, or a title that opens like a question."""
    return "?" in title or title.strip().lower().startswith(QUESTION_STARTS) or "?" in body[:EXCERPT_CHARS]


def compile_keywords(patterns: list[str]) -> list[re.Pattern]:
    return [re.compile(p, re.I) for p in patterns]


def keyword_hits(text: str, keywords: list[re.Pattern]) -> int:
    """How many of the topic's keyword patterns appear in the text (each counts once)."""
    return sum(1 for k in keywords if k.search(text))


def candidates(posts: list[dict], keywords: list[re.Pattern], seen: set[str], now: datetime,
               max_age_days: int = 7) -> list[dict]:
    """Posts worth scoring, best keyword match first, then freshest. Adds excerpt, age_hours and
    keyword_hits to each."""
    out = []
    for p in posts:
        age = now - p["created"]
        if not p["title"] or p["id"] in seen or age > timedelta(days=max_age_days):
            continue
        excerpt = p["body"][:EXCERPT_CHARS]
        if not looks_like_question(p["title"], excerpt):
            continue
        hits = keyword_hits(f"{p['title']}\n{excerpt}", keywords)
        if hits:
            out.append({**p, "excerpt": excerpt, "age_hours": max(0, int(age.total_seconds() // 3600)),
                        "keyword_hits": hits})
    out.sort(key=lambda p: (-p["keyword_hits"], p["age_hours"]))
    return out[:MAX_CANDIDATES]

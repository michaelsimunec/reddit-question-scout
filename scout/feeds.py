"""Reading Reddit's Atom feeds: which feeds a topic needs, where they come from, and how to parse them.

A source is any function that takes a feed path and its query parameters and returns the feed's bytes
(or None if it could not be read). Two come with the tool:
- http_source reads reddit.com, signed out, one feed at a time with a pause between them.
- folder_source reads saved feeds from a folder. The demo and the tests use it, so they never touch the
  network.
"""

from __future__ import annotations

import html
import sys
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ATOM = "{http://www.w3.org/2005/Atom}"
USER_AGENT = "python:reddit-question-scout:v1.0 (personal question digest)"
MAX_FEED_BYTES = 5_000_000  # a real feed is far smaller; this caps a hostile one
PAUSE_S = 25        # Reddit's feeds answer 429 (too many requests) when read faster than about one every 25 s
RETRY_WAIT_S = 35
TIMEOUT_S = 20

Feed = tuple[str, dict]
Source = Callable[[str, dict], "bytes | None"]


def topic_feeds(topic: dict) -> list[Feed]:
    """The newest posts of each subreddit, then a sitewide search for each query (last week, newest first)."""
    subs = [(f"/r/{urllib.parse.quote(s)}/new", {"limit": 50}) for s in topic.get("subreddits", [])]
    searches = [("/search", {"q": q, "sort": "new", "t": "week", "type": "link", "limit": 25})
                for q in topic.get("queries", [])]
    return subs + searches


def feed_name(path: str, params: dict) -> str:
    """A file name for a saved feed: "/r/Coffee/new" becomes "r_Coffee_new.xml", a search becomes
    "search_" plus its words."""
    if path == "/search":
        return "search_" + re.sub(r"[^a-z0-9]+", "_", params.get("q", "").lower()).strip("_") + ".xml"
    return path.strip("/").replace("/", "_") + ".xml"


def folder_source(folder: Path) -> Source:
    def read(path: str, params: dict) -> bytes | None:
        f = folder / feed_name(path, params)
        return f.read_bytes() if f.exists() else None
    return read


def http_source(pause_s: float = PAUSE_S) -> Source:
    """Reads reddit.com signed out. Waits pause_s between feeds; a 429 gets one slower retry, then the
    feed is skipped, because one missing feed should not stop the whole scan."""
    last = [0.0]

    def read(path: str, params: dict) -> bytes | None:
        wait = last[0] + pause_s - time.monotonic()
        if last[0] and wait > 0:
            time.sleep(wait)
        url = f"https://www.reddit.com{path}.rss?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            for attempt in (1, 2):
                try:
                    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                        return r.read(MAX_FEED_BYTES)
                except urllib.error.HTTPError as e:
                    if e.code == 429 and attempt == 1:
                        time.sleep(RETRY_WAIT_S)
                        continue
                    print(f"skip {path}: HTTP {e.code}", file=sys.stderr)
                    return None
        except (urllib.error.URLError, OSError) as e:
            print(f"skip {path}: {e}", file=sys.stderr)
            return None
        finally:
            last[0] = time.monotonic()
    return read


def plain_text(content: str) -> str:
    """The post body as plain text, without HTML tags or Reddit's "submitted by" footer."""
    text = re.sub(r"<[^>]+>", " ", html.unescape(content or ""))
    text = re.sub(r"submitted by\s+/?u/.*$", "", text, flags=re.S)
    return " ".join(text.split())


def parse_feed(data: bytes) -> list[dict]:
    """Posts from one Atom feed. Search feeds also list communities (ids starting t5_); only posts (t3_)
    are kept. Feeds carry no vote or comment counts."""
    # Feeds are untrusted: a real Atom feed never declares a DOCTYPE or entities, so anything that does
    # is refused before parsing (no entity expansion tricks).
    if b"<!DOCTYPE" in data[:4096].upper() or b"<!ENTITY" in data.upper():
        return []
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []
    posts = []
    for e in root.findall(f"{ATOM}entry"):
        pid = e.findtext(f"{ATOM}id") or ""
        if not pid.startswith("t3_"):
            continue
        link, cat = e.find(f"{ATOM}link"), e.find(f"{ATOM}category")
        stamp = e.findtext(f"{ATOM}published") or e.findtext(f"{ATOM}updated") or ""
        try:
            created = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if created.tzinfo is None:  # a stamp with no zone is read as UTC
            created = created.replace(tzinfo=timezone.utc)
        body = plain_text(e.findtext(f"{ATOM}content") or "")
        posts.append({
            "id": pid,
            "subreddit": cat.get("term", "?") if cat is not None else "?",
            "title": (e.findtext(f"{ATOM}title") or "").strip(),
            "body": "" if body in ("[removed]", "[deleted]") else body,
            "url": link.get("href", "") if link is not None else "",
            "created": created,
        })
    return posts


def read_all(feeds: list[Feed], source: Source,
             parse: Callable[[bytes], "list[dict] | None"] = parse_feed) -> tuple[list[dict], int]:
    """Every post from every feed, once each (the same post often shows up in a subreddit and a search),
    and how many feeds could be read at all. parse turns one answer into posts; arctic.parse_posts returns
    None for an answer that is an error, which counts as a feed that could not be read."""
    posts: dict[str, dict] = {}
    read = 0
    for path, params in feeds:
        data = source(path, params)
        found = parse(data) if data else None
        if found is None:
            continue
        read += 1
        for p in found:
            posts.setdefault(p["id"], p)
    return list(posts.values()), read

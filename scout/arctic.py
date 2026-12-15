"""Reading posts from Arctic Shift, a public archive of Reddit, instead of Reddit's own feeds.

Reddit's signed-out feeds closed in November 2026. Arctic Shift (https://github.com/ArthurHeitmann/arctic_shift)
keeps a copy of new Reddit posts, usually minutes after they are posted, and answers plain GET requests with
no account or key. It is run by one person, as a free service, with no terms and no uptime promise, so it
can slow down or close at any time.

What changes against the feeds:
- Only subreddit listings. The archive refuses a search across all of Reddit, and a keyword search inside
  a busy subreddit times out, so a topic's "queries" are skipped here. The free keyword filter does that
  job on the subreddit posts instead.
- A post the archive marked as removed (by a moderator, automod or Reddit) is dropped: there is usually
  no thread left to answer. The mark is taken when the archive copies the post, within minutes, and is not
  updated, so a post a moderator approves later is missed.

Posts come out in the same shape as feeds.parse_feed, with the same "t3_" ids, so the seen table, the filter
and everything after it work the same with either source.
"""

from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .feeds import MAX_FEED_BYTES, TIMEOUT_S, USER_AGENT, Feed, Source

API = "https://arctic-shift.photon-reddit.com/api/posts/search"
PAUSE_S = 4            # one request at a time, at least 4 s apart: a free service, used gently
MAX_RESET_WAIT_S = 120  # the longest a 429 may make us wait before the one retry
MAX_POSTS = 100         # posts read per subreddit and scan
PAGE = 50               # per request: 100 in one request timed out on r/espresso (2026-12-15), 50 did not
ID = re.compile(r"^[a-z0-9]{1,13}$")
SUB = re.compile(r"^[A-Za-z0-9_]{2,21}$")


def topic_feeds(topic: dict, max_age_days: int = 7) -> list[Feed]:
    """The newest posts of each subreddit from the past max_age_days. Searches are left out: the archive
    cannot run them (see above)."""
    return [(f"/r/{urllib.parse.quote(s)}/new", {"limit": MAX_POSTS, "after": f"{max_age_days}d"})
            for s in topic.get("subreddits", [])]


def subreddit_of(path: str) -> str | None:
    m = re.fullmatch(r"/r/([A-Za-z0-9_]+)/new", path)
    return m.group(1) if m else None


def http_source(pause_s: float = PAUSE_S) -> Source:
    """Reads the archive, one request at a time, pause_s apart. A subreddit is read in pages of PAGE posts,
    newest first, until it has params["limit"] posts (MAX_POSTS at most) or runs out. A 429 waits for the
    archive's own reset time (capped) and retries once; a 422 (the archive's "Timeout") retries once for
    half as many posts; any other error skips the subreddit, or keeps the pages already read."""
    last = [0.0]

    def fetch(sub: str, query: dict) -> tuple[bytes | None, int]:
        """One answer, and how many posts it was asked for (fewer after a timeout)."""
        try:
            for attempt in (1, 2):
                wait = last[0] + pause_s - time.monotonic()
                if last[0] and wait > 0:
                    time.sleep(wait)
                url = f"{API}?{urllib.parse.urlencode(query)}"
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                try:
                    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                        return r.read(MAX_FEED_BYTES), query["limit"]
                except urllib.error.HTTPError as e:
                    last[0] = time.monotonic()
                    if e.code == 429 and attempt == 1:
                        time.sleep(reset_wait(e.headers))
                        continue
                    if e.code == 422 and attempt == 1 and query["limit"] > 1:
                        query = {**query, "limit": query["limit"] // 2}
                        continue
                    print(f"skip r/{sub}: archive answered HTTP {e.code} {error_text(e)}".rstrip(), file=sys.stderr)
                    return None, 0
        except (urllib.error.URLError, OSError) as e:
            print(f"skip r/{sub}: {e}", file=sys.stderr)
            return None, 0
        finally:
            last[0] = time.monotonic()

    def read(path: str, params: dict) -> bytes | None:
        sub = subreddit_of(path)
        if sub is None:
            print(f"skip {path}: the archive only reads subreddit listings", file=sys.stderr)
            return None
        want = max(1, min(int(params.get("limit", MAX_POSTS)), MAX_POSTS))
        query = {"subreddit": sub, "limit": min(PAGE, want), "sort": "desc"}
        if params.get("after"):
            query["after"] = params["after"]
        items: list = []
        while len(items) < want:
            data, asked = fetch(sub, {**query, "limit": min(query["limit"], want - len(items))})
            page = page_items(data) if data else None
            if page is None:
                if not items:
                    return data  # an error answer is passed on, so parse_posts can report it
                print(f"r/{sub}: kept the first {len(items)} posts, the next page failed", file=sys.stderr)
                break
            items += page
            stamps = [p.get("created_utc") for p in page if isinstance(p, dict)]
            stamps = [t for t in stamps if isinstance(t, (int, float))]
            if len(page) < asked or not stamps:  # a short page: nothing older is left
                break
            query["before"] = int(min(stamps))  # the next page starts below the oldest post so far
        return json.dumps({"data": items}).encode()
    return read


def page_items(data: bytes) -> list | None:
    """The list of records in one answer, or None if the answer is not one."""
    try:
        doc = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None
    items = doc.get("data") if isinstance(doc, dict) else None
    return items if isinstance(items, list) else None


def reset_wait(headers) -> float:
    """Seconds until the archive's rate limit resets, from its X-RateLimit-Reset header, capped."""
    try:
        return min(max(float((headers or {}).get("X-RateLimit-Reset", PAUSE_S)), PAUSE_S), MAX_RESET_WAIT_S)
    except (TypeError, ValueError):
        return PAUSE_S


def error_text(e: urllib.error.HTTPError) -> str:
    """The archive's own error message ({"error": "..."}), shortened, or nothing."""
    try:
        msg = json.loads(e.read(4096)).get("error", "")
        return f"({str(msg)[:120]})" if msg else ""
    except Exception:
        return ""


def folder_source(folder: Path) -> Source:
    """Saved archive answers in a folder, named like the feeds but ending in .json (r_Coffee_new.json)."""
    def read(path: str, params: dict) -> bytes | None:
        f = folder / (path.strip("/").replace("/", "_") + ".json")
        return f.read_bytes() if f.exists() else None
    return read


def parse_posts(data: bytes) -> list[dict] | None:
    """Posts from one archive answer, in the feeds' post shape. None when the answer is not a list of posts
    (an error such as {"data": null, "error": "Timeout"}, cut-off or broken JSON), so the caller counts it
    as a failed read rather than an empty subreddit."""
    try:
        doc = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None
    items = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        if isinstance(doc, dict) and doc.get("error"):
            print(f"archive error: {str(doc['error'])[:120]}", file=sys.stderr)
        return None
    posts = []
    for p in items:
        post = to_post(p) if isinstance(p, dict) else None
        if post:
            posts.append(post)
    return posts


def to_post(p: dict) -> dict | None:
    """One archive record as a post, or None if it was removed or does not look like a real post."""
    pid, sub = str(p.get("id", "")), str(p.get("subreddit", ""))
    if not ID.match(pid) or not SUB.match(sub) or p.get("removed_by_category"):
        return None
    try:
        created = datetime.fromtimestamp(float(p.get("created_utc")), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    body = " ".join(html.unescape(str(p.get("selftext") or "")).split())
    return {
        "id": f"t3_{pid}",
        "subreddit": sub,
        "title": " ".join(html.unescape(str(p.get("title") or "")).split()),
        "body": "" if body in ("[removed]", "[deleted]") else body,
        # Built from the id, never taken from the record: a link post's "url" is the outside page it links to.
        "url": f"https://www.reddit.com/r/{sub}/comments/{pid}/",
        "created": created,
    }

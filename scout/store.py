"""A small SQLite table of every post the scout has looked at, so no post is scored or sent twice.

Status is one of: filtered (scored, not sent), picked (in a digest), answered or skipped (set by you).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path



def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS seen (
        id TEXT PRIMARY KEY, title TEXT, subreddit TEXT, url TEXT, found TEXT, status TEXT, relevance REAL)""")
    return conn


def seen_ids(conn: sqlite3.Connection) -> set[str]:
    return {r["id"] for r in conn.execute("SELECT id FROM seen")}


def mark(conn: sqlite3.Connection, post: dict, status: str) -> None:
    conn.execute("""INSERT INTO seen (id, title, subreddit, url, found, status, relevance)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET status = excluded.status""",
                 (post["id"], post["title"][:200], post["subreddit"], post["url"],
                  datetime.now(timezone.utc).isoformat(timespec="seconds"), status, post.get("relevance")))
    conn.commit()


def set_status(conn: sqlite3.Connection, fragment: str, status: str) -> sqlite3.Row | None:
    """Marks the newest picked post whose id, link or title contains fragment. Returns it, or None."""
    frag = fragment.strip().lower()
    if not frag:
        return None
    for row in conn.execute("SELECT * FROM seen WHERE status = 'picked' ORDER BY found DESC").fetchall():
        if frag in row["id"].lower() or frag in row["url"].lower() or frag in (row["title"] or "").lower():
            conn.execute("UPDATE seen SET status = ? WHERE id = ?", (status, row["id"]))
            conn.commit()
            return row
    return None


def picked(conn: sqlite3.Connection, limit: int = 15) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM seen WHERE status = 'picked' ORDER BY found DESC LIMIT ?", (limit,)).fetchall()

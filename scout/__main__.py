"""Command line.

  python3 -m scout scan topics/home-coffee.json                    read reddit.com and write a digest
  python3 -m scout scan topics/home-coffee.json --source arctic    read the Arctic Shift archive instead
  python3 -m scout scan topics/home-coffee.json --feeds DIR        read saved feeds (or saved archive answers)
  python3 -m scout list                                            posts in past digests, not yet handled
  python3 -m scout done <id, link or title words>                  mark one as answered
  python3 -m scout skip <id, link or title words>                  mark one as skipped

There is no command that posts. Answering stays with the person, by design.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import arctic, digest, feeds, filters, judge, store


def scan(a: argparse.Namespace, conn, model: judge.Model = judge.ask_model) -> str:
    topic = json.loads(a.topic.read_text())
    if getattr(a, "source", "rss") == "arctic":
        source = arctic.folder_source(a.feeds) if a.feeds else arctic.http_source()
        wanted, parse = arctic.topic_feeds(topic, a.max_age_days), arctic.parse_posts
        if topic.get("queries"):
            print(f"the archive cannot search all of Reddit: {len(topic['queries'])} search(es) skipped, "
                  "subreddits only", file=sys.stderr)
    else:
        source = feeds.folder_source(a.feeds) if a.feeds else feeds.http_source()
        wanted, parse = feeds.topic_feeds(topic), feeds.parse_feed
    posts, read = feeds.read_all(wanted, source, parse)
    if wanted and not read:
        sys.exit(f"all {len(wanted)} feeds failed, so nothing was scanned (see the skip notes above).")
    now = a.now or datetime.now(timezone.utc)
    cands = filters.candidates(posts, filters.compile_keywords(topic["keywords"]), store.seen_ids(conn), now,
                               a.max_age_days)
    print(f"{len(posts)} posts read, {len(cands)} new questions on topic", file=sys.stderr)
    if not cands:
        return ""
    if not judge.score(cands, topic["about"], model):
        print("the model did not score this run; keyword scores never reach the bar", file=sys.stderr)
    cands.sort(key=lambda p: -p["relevance"])
    picks = [p for p in cands if p["relevance"] >= judge.PICK_SCORE][:a.max_picks]
    for p in picks:
        p["draft"] = judge.draft(p, topic["reply_as"], topic.get("never_mention", []), model)
    # Only posts the model actually scored count as seen. A post the model missed, or every post when the
    # model was unreachable, stays unseen so the next scan scores it.
    for p in cands:
        if p["scored"]:
            store.mark(conn, p, "picked" if p in picks else "filtered")
    return digest.render(picks, len(cands), now, topic["name"])


def when(text: str) -> datetime:
    """--now: an ISO time, read as UTC if it has no zone. For replaying saved feeds."""
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def main() -> None:
    ap = argparse.ArgumentParser(prog="python3 -m scout", description="Find Reddit questions worth answering.")
    ap.add_argument("--db", type=Path, default=Path("data/seen.db"), help="where seen posts are kept")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="read feeds, score, draft, write a digest")
    s.add_argument("topic", type=Path)
    s.add_argument("--source", choices=("rss", "arctic"), default="rss",
                   help="rss: Reddit's own feeds (closed since November 2026); arctic: the Arctic Shift archive")
    s.add_argument("--feeds", type=Path, help="a folder of saved feeds (or saved archive answers) to read instead")
    s.add_argument("--out", type=Path, help="write the digest here (default: print it)")
    s.add_argument("--now", type=when, help="treat this ISO time as now (for saved feeds)")
    s.add_argument("--max-age-days", type=int, default=7)
    s.add_argument("--max-picks", type=int, default=5)
    sub.add_parser("list", help="picked posts not yet answered or skipped")
    for name in ("done", "skip"):
        sub.add_parser(name).add_argument("match", help="part of the post's id, link or title")
    a = ap.parse_args()

    if a.cmd == "scan":
        if not a.topic.exists():
            ap.error(f"{a.topic} not found")
        if a.feeds and not a.feeds.is_dir():
            ap.error(f"{a.feeds} is not a folder")
        if a.max_age_days < 1 or a.max_picks < 1:
            ap.error("--max-age-days and --max-picks must be at least 1")
        try:
            topic = json.loads(a.topic.read_text())
            filters.compile_keywords(topic["keywords"])
            [topic[k] for k in ("name", "about", "reply_as")]
        except (ValueError, KeyError, re.error) as e:
            ap.error(f"{a.topic}: {e!r} (see topics/home-coffee.json for the shape)")
    conn = store.connect(a.db)
    if a.cmd == "scan":
        text = scan(a, conn)
        if not text:
            print("Nothing new matched the filters.")
        elif a.out:
            a.out.write_text(text + "\n")
            print(f"digest: {a.out}", file=sys.stderr)
        else:
            print(text)
    elif a.cmd == "list":
        rows = store.picked(conn)
        print("\n".join(f"{r['id']}  r/{r['subreddit']}  {r['title'][:80]}\n    {r['url']}" for r in rows)
              or "No picked posts waiting.")
    else:
        row = store.set_status(conn, a.match, "answered" if a.cmd == "done" else "skipped")
        print(f"{a.cmd}: {row['title']}" if row else f"No picked post matches {a.match!r}.")


if __name__ == "__main__":
    main()

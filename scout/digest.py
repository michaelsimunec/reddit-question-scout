"""The digest: one Markdown file with each pick, why it was picked, its link and a draft reply."""

from __future__ import annotations

from datetime import datetime

from .judge import PICK_SCORE


def age_text(hours: int) -> str:
    return f"{hours} h" if hours < 48 else f"{hours // 24} days"


def render(picks: list[dict], scanned: int, now: datetime, topic_name: str) -> str:
    lines = [f"# Reddit questions: {topic_name}", "",
             f"{now:%Y-%m-%d %H:%M} UTC. {len(picks)} of {scanned} candidate posts scored {PICK_SCORE} or more. "
             "Nothing here has been posted: read the thread, edit the draft, and post it yourself if it helps.", ""]
    for i, p in enumerate(picks, 1):
        lines += [f"## {i}. {p['title']}", "",
                  f"r/{p['subreddit']}, {age_text(p['age_hours'])} old, score {p['relevance']:g}/10. {p['why']}", "",
                  p["url"], ""]
        if p.get("draft"):
            lines += ["Draft reply (edit before posting):", "", *[f"> {ln}" if ln else ">" for ln in p["draft"].splitlines()], ""]
        else:
            lines += ["(No draft: the model was unavailable or the draft broke a rule.)", ""]
    return "\n".join(lines)

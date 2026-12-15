"""Writes examples/digest.md from the saved demo feeds, with a stand-in for the model.

The feeds in examples/feeds are invented, and so are the scores and the reply below: they are written by
hand here, so the demo runs with no network, no account and no model. A real scan asks Claude instead.

    python3 examples/demo.py
"""

import json
import sys
import tempfile
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scout import store  # noqa: E402
from scout.__main__ import scan  # noqa: E402

TITLES = {
    "t3_demo001": "Why do my espresso shots taste sour even at 30 seconds?",
    "t3_demo007": "Dialing in a light roast: grind finer or raise the dose?",
    "t3_demo009": "Which grinder for espresso under $300?",
}
SCORES = [
    {"id": "t3_demo001", "score": 9, "why": "A beginner with a clear, common problem and the numbers to answer it."},
    {"id": "t3_demo007", "score": 8, "why": "A specific dialing-in question with a useful, short answer."},
    {"id": "t3_demo009", "score": 7, "why": "A buying question; a good answer explains what matters in a grinder."},
    {"id": "t3_demo003", "score": 4, "why": "About pour over, not espresso."},
    {"id": "t3_demo005", "score": 5, "why": "On topic, but the post was removed."},
]
REPLIES = {
    "t3_demo001": (
        "Sour at 30 seconds usually means the coffee is under-extracted even though the time looks right. "
        "Start with temperature: a lot of home machines run cool, so let yours heat up for a full 20 minutes "
        "and pull a blank shot through the portafilter first.\n\n"
        "If it's still sour, grind a little finer and keep the same 18 g in. Change one thing at a time and "
        "taste each shot. Light roasts need hotter water and a longer ratio, so try 18 g in and 40 to 45 g out."),
    "t3_demo007": (
        "Grind finer first. A fast, thin shot means the water is running through without pulling enough out, "
        "and grind size fixes that more directly than dose. Raising the dose also slows the shot, but it changes "
        "the ratio and the headspace at the same time, so it's harder to tell what helped.\n\n"
        "Move a step or two finer, keep the dose, and aim for 25 to 35 seconds. If the grinder can't go fine "
        "enough, then try a gram more."),
    "t3_demo009": (
        "For espresso, the grinder matters more than the machine. Look for stepless or very small steps, since "
        "espresso needs tiny adjustments, and for low retention so yesterday's coffee doesn't end up in today's "
        "shot.\n\n"
        "At that price, a good hand grinder often beats an electric one, if you don't mind 30 seconds of "
        "grinding. Whatever you pick, check it can grind fine enough for espresso, not just pour over."),
}


def stand_in(prompt: str) -> str:
    """Hand-written answers: the scores for the scoring prompt, and the reply for the question asked."""
    if prompt.startswith("You screen"):
        return json.dumps(SCORES)
    title = prompt.split("THE QUESTION", 1)[1].splitlines()[1]
    return REPLIES[next(pid for pid, t in TITLES.items() if t == title)]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        conn = store.connect(Path(tmp) / "seen.db")
        args = Namespace(topic=ROOT / "topics/home-coffee.json", feeds=ROOT / "examples/feeds",
                         now=datetime(2026, 12, 10, 12, tzinfo=timezone.utc), max_age_days=7, max_picks=5)
        text = scan(args, conn, stand_in)
    (ROOT / "examples/digest.md").write_text(text + "\n")
    print("wrote examples/digest.md")

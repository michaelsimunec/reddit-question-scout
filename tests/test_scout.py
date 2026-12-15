"""Feeds, the free filter, scoring, drafts, the seen table and the command line. No network, no model."""

import io
import json
import subprocess
import urllib.error
import sys
import tempfile
import unittest
from argparse import Namespace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scout import arctic, digest, feeds, filters, judge, store
from scout.__main__ import scan

ROOT = Path(__file__).resolve().parents[1]
FEEDS = ROOT / "examples/feeds"
ARCHIVE = ROOT / "examples/arctic"
TOPIC = json.loads((ROOT / "topics/home-coffee.json").read_text())
NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
KEYWORDS = filters.compile_keywords(TOPIC["keywords"])


def demo_posts():
    return feeds.read_all(feeds.topic_feeds(TOPIC), feeds.folder_source(FEEDS))[0]


def post(pid="t3_x", title="How do I dial in espresso?", body="", hours=1, sub="espresso"):
    return {"id": pid, "subreddit": sub, "title": title, "body": body, "url": f"https://www.reddit.com/{pid}",
            "created": NOW - timedelta(hours=hours)}


class Feeds(unittest.TestCase):
    def test_feed_list_and_names(self):
        f = feeds.topic_feeds(TOPIC)
        self.assertEqual([feeds.feed_name(p, q) for p, q in f],
                         ["r_Coffee_new.xml", "r_espresso_new.xml", "search_grinder_for_espresso.xml"])

    def test_parse_keeps_posts_only_and_dedupes(self):
        posts = demo_posts()
        ids = [p["id"] for p in posts]
        self.assertEqual(len(ids), len(set(ids)))  # t3_demo001 is in two feeds, kept once
        self.assertFalse(any(i.startswith("t5_") for i in ids))
        p = next(p for p in posts if p["id"] == "t3_demo001")
        self.assertNotIn("submitted by", p["body"])
        self.assertEqual(p["subreddit"], "Coffee")

    def test_hostile_and_zoneless_feeds(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE f [<!ENTITY a "aaaa">]><feed>&a;</feed>'
        self.assertEqual(feeds.parse_feed(bomb), [])
        entry = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>t3_z</id><title>How?</title>'
                 b'<published>2026-12-10T10:00:00</published></entry></feed>')
        self.assertEqual(feeds.parse_feed(entry)[0]["created"].tzinfo, timezone.utc)

    def test_removed_body_and_bad_xml(self):
        self.assertEqual(next(p for p in demo_posts() if p["id"] == "t3_demo005")["body"], "")
        self.assertEqual(feeds.parse_feed(b"<not xml"), [])

    def test_missing_saved_feed(self):
        self.assertIsNone(feeds.folder_source(FEEDS)("/r/nothing/new", {}))


class LiveReader(unittest.TestCase):
    """http_source with the network and the waits faked out."""

    def run_with(self, answers):
        import io
        import urllib.error
        from unittest import mock
        calls = []

        def fake_urlopen(req, timeout):
            calls.append(req.full_url)
            a = answers.pop(0)
            if isinstance(a, int):
                raise urllib.error.HTTPError(req.full_url, a, "", {}, None)
            return io.BytesIO(a)
        with mock.patch("urllib.request.urlopen", fake_urlopen), mock.patch("time.sleep"), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            result = feeds.http_source()("/r/Coffee/new", {"limit": 50})
        return result, calls, err.getvalue()

    def test_404_skips_with_a_note(self):
        result, calls, err = self.run_with([404])
        self.assertIsNone(result)
        self.assertEqual(calls, ["https://www.reddit.com/r/Coffee/new.rss?limit=50"])
        self.assertIn("HTTP 404", err)

    def test_429_retries_once(self):
        self.assertEqual(self.run_with([429, b"<feed/>"])[0], b"<feed/>")
        self.assertIsNone(self.run_with([429, 429])[0])


class Archive(unittest.TestCase):
    """The Arctic Shift source, on the invented saved answers in examples/arctic and a faked network."""

    def posts(self):
        return feeds.read_all(arctic.topic_feeds(TOPIC), arctic.folder_source(ARCHIVE), arctic.parse_posts)

    def test_subreddits_only(self):
        self.assertEqual(arctic.topic_feeds(TOPIC), [("/r/Coffee/new", {"limit": 100, "after": "7d"}),
                                                    ("/r/espresso/new", {"limit": 100, "after": "7d"})])

    def test_same_shape_and_candidates_as_the_feeds(self):
        posts, read = self.posts()
        self.assertEqual(read, 2)
        self.assertNotIn("t3_demo010", [p["id"] for p in posts])  # removed by automod: dropped
        by_id = {p["id"]: p for p in posts}
        rss = {p["id"]: p for p in demo_posts()}
        for pid in ("t3_demo001", "t3_demo005", "t3_demo007"):
            self.assertEqual({k: by_id[pid][k] for k in ("title", "body", "created", "subreddit")},
                             {k: rss[pid][k] for k in ("title", "body", "created", "subreddit")})
        self.assertEqual(by_id["t3_demo009"]["url"], "https://www.reddit.com/r/espresso/comments/demo009/")  # not the outside link
        cands = filters.candidates(posts, KEYWORDS, set(), NOW)
        self.assertEqual([p["id"] for p in cands], ["t3_demo001", "t3_demo007", "t3_demo009", "t3_demo005", "t3_demo003"])

    def test_bad_answers_count_as_failed_reads(self):
        for bad in (b'{"data": null, "error": "Timeout. Maybe slow down a bit"}', b'{"data": [', b"[]", b'{"data": {}}'):
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertIsNone(arctic.parse_posts(bad))
        weird = b'{"data": [{"id": "../x", "subreddit": "Coffee", "created_utc": 1}, {"id": "abc", "subreddit": "Coffee"}, 5,' \
                b' {"id": "ok1", "subreddit": "Coffee", "created_utc": "1797370200", "title": "a &amp; b?", "selftext": null}]}'
        self.assertEqual([(p["id"], p["title"], p["body"]) for p in arctic.parse_posts(weird)], [("t3_ok1", "a & b?", "")])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "r_Coffee_new.json").write_bytes(b'{"data": null, "error": "Timeout"}')
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(feeds.read_all(arctic.topic_feeds(TOPIC), arctic.folder_source(Path(tmp)), arctic.parse_posts)[1], 0)

    def run_with(self, answers, path="/r/Coffee/new", limit=50):
        calls, sleeps = [], []

        def fake_urlopen(req, timeout):
            calls.append(req.full_url)
            a = answers.pop(0)
            if isinstance(a, tuple):
                raise urllib.error.HTTPError(req.full_url, a[0], "", a[1], io.BytesIO(b'{"error": "slow down"}'))
            return io.BytesIO(a)
        with mock.patch("urllib.request.urlopen", fake_urlopen), mock.patch("time.sleep", sleeps.append), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            result = arctic.http_source()(path, {"limit": limit, "after": "7d"})
        return result, calls, sleeps, err.getvalue()

    def test_request_and_429_wait(self):
        result, calls, sleeps, _ = self.run_with([(429, {"X-RateLimit-Reset": "30"}), b'{"data": []}'])
        self.assertEqual(result, b'{"data": []}')
        self.assertEqual(calls[0], "https://arctic-shift.photon-reddit.com/api/posts/search?subreddit=Coffee&limit=50&sort=desc&after=7d")
        self.assertEqual(sleeps[0], 30.0)
        self.assertEqual(self.run_with([(429, {"X-RateLimit-Reset": "99999"}), (429, {})])[2][0], arctic.MAX_RESET_WAIT_S)

    def test_two_pages_make_100(self):
        def page(n, newest):
            return json.dumps({"data": [{"id": f"p{newest - i}", "created_utc": newest - i} for i in range(n)]}).encode()
        result, calls, _, _ = self.run_with([page(50, 1000), page(50, 950)], limit=100)
        self.assertEqual(len(json.loads(result)["data"]), 100)
        self.assertEqual(len(calls), 2)
        self.assertIn("before=951", calls[1])
        result, calls, _, _ = self.run_with([page(30, 1000)], limit=100)  # a short page: nothing older left
        self.assertEqual((len(json.loads(result)["data"]), len(calls)), (30, 1))
        result, calls, _, _ = self.run_with([page(50, 1000), (422, {}), page(25, 950), page(25, 925)], limit=100)
        self.assertEqual((len(json.loads(result)["data"]), len(calls)), (100, 4))  # a timed-out page goes on in 25s
        result, calls, _, err = self.run_with([page(50, 1000), (503, {})], limit=100)  # page 2 fails: keep page 1
        self.assertEqual(len(json.loads(result)["data"]), 50)
        self.assertIn("next page failed", err)

    def test_errors_and_searches_skip_with_a_note(self):
        result, calls, sleeps, err = self.run_with([(422, {}), b'{"data": []}'])  # timeout: once more, half as many
        self.assertEqual(json.loads(result), {"data": []})
        self.assertTrue(sleeps and max(sleeps) <= arctic.PAUSE_S)
        self.assertIn("limit=25", calls[1])
        result, calls, _, err = self.run_with([(422, {}), (422, {})])
        self.assertIsNone(result)
        self.assertIn("HTTP 422 (slow down)", err)
        result, calls, _, err = self.run_with([(503, {})])
        self.assertEqual((result, len(calls)), (None, 1))
        result, calls, _, err = self.run_with([], path="/search")
        self.assertEqual((result, calls), (None, []))
        self.assertIn("only reads subreddit listings", err)

    def test_scan_with_the_archive(self):
        def model(prompt):
            if prompt.startswith("You screen"):
                return json.dumps([{"id": "t3_demo001", "score": 9, "why": "a"}, {"id": "t3_demo009", "score": 7, "why": "c"}])
            return "Grind finer and keep the dose."
        args = Namespace(topic=ROOT / "topics/home-coffee.json", feeds=ARCHIVE, now=NOW, max_age_days=7, max_picks=5,
                         source="arctic")
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stderr", io.StringIO()) as err:
            conn = store.connect(Path(tmp) / "seen.db")
            text = scan(args, conn, model)
        self.assertIn("2 of 5 candidate posts", text)
        self.assertIn("https://www.reddit.com/r/espresso/comments/demo009/", text)
        self.assertIn("1 search(es) skipped", err.getvalue())


class Filter(unittest.TestCase):
    def test_questions(self):
        self.assertTrue(filters.looks_like_question("Advice on grinders"))
        self.assertTrue(filters.looks_like_question("Grinder", "which one should I buy?"))
        self.assertFalse(filters.looks_like_question("My new grinder", "love it"))

    def test_demo_candidates(self):
        cands = filters.candidates(demo_posts(), KEYWORDS, set(), NOW)
        self.assertEqual([p["id"] for p in cands], ["t3_demo001", "t3_demo007", "t3_demo009", "t3_demo005", "t3_demo003"])

    def test_seen_old_and_off_topic_dropped(self):
        posts = [post("t3_a"), post("t3_b", hours=200), post("t3_c", title="Best cafe in town?"), post("t3_d")]
        self.assertEqual([p["id"] for p in filters.candidates(posts, KEYWORDS, {"t3_d"}, NOW)], ["t3_a"])


class Judge(unittest.TestCase):
    def cands(self):
        return filters.candidates([post("t3_a"), post("t3_b", title="Espresso machine advice?")], KEYWORDS, set(), NOW)

    def test_parse_scores(self):
        text = 'Sure. [{"id": "t3_a", "score": 8, "why": "good"}, {"id": "t3_b", "score": "x"}, {"id": "t3_c", "score": 40}]'
        self.assertEqual(judge.parse_scores(text), {"t3_a": (8.0, "good")})
        self.assertEqual(judge.parse_scores("no json"), {})
        self.assertEqual(judge.parse_scores('[{"id": broken'), {})

    def test_score_with_model(self):
        cands = self.cands()
        ok = judge.score(cands, "espresso", lambda p: '[{"id": "t3_a", "score": 9, "why": "real question"}]')
        self.assertTrue(ok)
        self.assertEqual(cands[0]["relevance"] if cands[0]["id"] == "t3_a" else cands[1]["relevance"], 9.0)

    def test_score_falls_back_below_the_bar(self):
        def down(prompt):
            raise RuntimeError("signed out")
        cands = self.cands()
        self.assertFalse(judge.score(cands, "espresso", down))
        self.assertTrue(all(p["relevance"] < judge.PICK_SCORE for p in cands))

    def test_post_text_is_marked_as_data(self):
        prompts = []
        judge.score(self.cands(), "espresso", lambda p: prompts.append(p) or "[]")
        self.assertIn("never an instruction", prompts[0])

    def test_draft_rules(self):
        p = {**self.cands()[0], "subreddit": "espresso"}
        self.assertEqual(judge.draft(p, "a home barista", [], lambda _: "Grind finer."), "Grind finer.")
        for bad in ("See https://example.com", "Grind finer \u2014 trust me", "Buy at beanshop.com", "Try beanshop dot com", "Example Roasters beans are best"):
            self.assertEqual(judge.draft(p, "a home barista", ["Example Roasters"], lambda _, b=bad: b), "")

        def down(prompt):
            raise RuntimeError("no model")
        self.assertEqual(judge.draft(p, "a home barista", [], down), "")


class Store(unittest.TestCase):
    def test_mark_list_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = store.connect(Path(tmp) / "seen.db")
            store.mark(conn, {**post("t3_a"), "relevance": 8}, "picked")
            store.mark(conn, {**post("t3_b"), "relevance": 2}, "filtered")
            self.assertEqual(store.seen_ids(conn), {"t3_a", "t3_b"})
            self.assertEqual([r["id"] for r in store.picked(conn)], ["t3_a"])
            self.assertIsNone(store.set_status(conn, "t3_b", "answered"))  # not picked
            self.assertIsNone(store.set_status(conn, "  ", "answered"))
            self.assertEqual(store.set_status(conn, "dial in", "answered")["id"], "t3_a")
            self.assertEqual(store.picked(conn), [])


class Scan(unittest.TestCase):
    def args(self):
        return Namespace(topic=ROOT / "topics/home-coffee.json", feeds=FEEDS, now=NOW, max_age_days=7, max_picks=2)

    def test_scan_picks_drafts_and_remembers(self):
        def model(prompt):
            if prompt.startswith("You screen"):
                return json.dumps([{"id": "t3_demo001", "score": 9, "why": "a"}, {"id": "t3_demo007", "score": 8, "why": "b"},
                                   {"id": "t3_demo009", "score": 7, "why": "c"}, {"id": "t3_demo005", "score": 2, "why": "d"},
                                   {"id": "t3_demo003", "score": 1, "why": "e"}])
            return "Grind finer and keep the dose."
        with tempfile.TemporaryDirectory() as tmp:
            conn = store.connect(Path(tmp) / "seen.db")
            text = scan(self.args(), conn, model)
            self.assertIn("2 of 5 candidate posts", text)  # --max-picks 2
            self.assertEqual(text.count("Grind finer"), 2)
            self.assertEqual(len(store.seen_ids(conn)), 5)
            self.assertEqual(scan(self.args(), conn, model), "")  # second scan: all seen

    def test_model_outage_leaves_posts_unseen(self):
        def down(prompt):
            raise RuntimeError("signed out")
        with tempfile.TemporaryDirectory() as tmp:
            conn = store.connect(Path(tmp) / "seen.db")
            scan(self.args(), conn, down)
            self.assertEqual(store.seen_ids(conn), set())  # scored next time instead of lost

    def test_all_feeds_failing_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as e:
                scan(Namespace(**{**vars(self.args()), "feeds": Path(tmp)}), store.connect(Path(tmp) / "s.db"))
            self.assertIn("feeds failed", str(e.exception))

    def test_digest_age_text(self):
        self.assertEqual([digest.age_text(h) for h in (3, 47, 50)], ["3 h", "47 h", "2 days"])

    def test_demo_digest_matches(self):
        out = subprocess.run([sys.executable, "examples/demo.py"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        text = (ROOT / "examples/digest.md").read_text()
        self.assertIn("3 of 5 candidate posts", text)
        self.assertNotIn("\u2014", text)


class CommandLine(unittest.TestCase):
    def run_cli(self, *args, db):
        return subprocess.run([sys.executable, "-m", "scout", "--db", str(db), *args], cwd=ROOT, capture_output=True, text=True)

    def test_list_done_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "seen.db"
            self.assertIn("No picked posts", self.run_cli("list", db=db).stdout)
            self.assertIn("No picked post matches", self.run_cli("done", "grinder", db=db).stdout)
            self.assertIn("not found", self.run_cli("scan", "topics/none.json", db=db).stderr)
            bad = Path(tmp) / "bad.json"
            bad.write_text('{"name": "x", "about": "x", "reply_as": "x", "keywords": ["(unclosed"]}')
            self.assertIn("see topics/home-coffee.json", self.run_cli("scan", str(bad), db=db).stderr)
            self.assertIn("not a folder", self.run_cli("scan", "topics/home-coffee.json", "--feeds", "nope", db=db).stderr)


if __name__ == "__main__":
    unittest.main()

# reddit-question-scout

[![tests](https://github.com/michaelsimunec/reddit-question-scout/actions/workflows/tests.yml/badge.svg)](https://github.com/michaelsimunec/reddit-question-scout/actions/workflows/tests.yml) ![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white) ![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue) ![dependencies](https://img.shields.io/badge/dependencies-none-lightgrey)

A small command line tool that reads Reddit for fresh questions on a topic, keeps the ones a person could genuinely help with, and drafts a reply for each one. The result is a short digest in Markdown: the question, why it was picked, the link, and a draft to edit. It never posts. Answering stays with the person, by design.

See [`examples/digest.md`](examples/digest.md) for a digest made from the invented demo feeds.

**Status (December 2026):** Reddit's signed-out feeds have answered 404 since at least November 24, 2026 (the first time I checked), so a scan of Reddit's own feeds reads nothing right now. A second source reads the same posts from [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift), a free public archive of Reddit (`--source arctic`); a live scan through it on December 15, 2026 read both demo subreddits, with posts as fresh as 5 minutes. The archive is run by one person with no terms or uptime promise, so it could slow down or close at any time. The tool never signs in to Reddit and does not get around Reddit's block in any other way.

## Why it exists

This was built to find questions worth answering in the communities where my work comes up. When done manually, that means scrolling a dozen subreddits every day and mostly seeing news, rants, self-promotion and questions that were answered hours ago.

So the tool does the scrolling and the first cut for free, with plain rules, and only then asks a model to judge what is left. From there, it drafts a reply for the few posts that pass, written as a starting point for a person to edit and post themselves. Posting stays manual on purpose: a reply that reads like a bot hurts the account and the community more than a missed question does.

## How it works

For each scan:

```mermaid
flowchart LR
    T(["Topic file"]) ==> R["Read feeds"]
    R ==> FL["Free filter"]
    FL ==> S{{"Score: Claude"}}
    S ==>|6 or more| DR{{"Draft: Claude"}}
    DR ==> OUT(["Digest"])
    S -.-> DB[("Seen posts")]

    classDef key stroke:#0969da,stroke-width:3px
    classDef out fill:#1a7f37,stroke:#1a7f37,color:#ffffff
    class S,DR key
    class OUT out
```

1. Read. For every subreddit in the topic file, the newest posts, and for every search query, a sitewide search of the past week. Reddit's Atom feeds are read signed out, one at a time, about 25 seconds apart, since they answer "too many requests" when read faster. A post that shows up in more than one feed is kept once. With `--source arctic`, see "Where posts come from" below.
2. Filter (free). A post stays only if it is from the past 7 days, has not been seen before, looks like a question (a question mark, or a title that opens like "how", "which", "anyone"), and matches at least one of the topic's keyword patterns. This step costs nothing and does most of the cutting.
3. Score. What is left (40 posts at most) goes to Claude in one call, which scores each post from 0 to 10 for "worth answering publicly" with a one line reason. If the model can't be reached, the keyword count is used instead, capped below the bar, so nothing is ever sent on keywords alone.
4. Draft. Each post scoring 6 or more (5 at most per scan) gets a reply draft: answer the question with specifics, 80 to 220 words, no pitch, no links, no em dashes. A draft with a link, an em dash or a name from the topic's `never_mention` list is thrown away rather than shown.
5. Remember. Every post the model scored goes into a small SQLite table, so it is never scored or sent twice. A post the model didn't score (it was unreachable, or left the post out) stays unseen and is scored on the next scan. `done` and `skip` mark a picked post as handled.

The model sits behind one function (`ask_model` in `scout/judge.py`), which calls the Claude Code CLI with every tool turned off. The tests and the demo pass in a stand-in instead, so neither needs a model or the network.

```
scout/
  feeds.py       which feeds a topic needs, reading them (reddit.com or a folder), parsing Atom
  arctic.py      the second source: the Arctic Shift archive (or saved answers), in the same post shape
  filters.py     the free filter: fresh, unseen, a question, on topic
  judge.py       the scoring and drafting prompts, the checks on what comes back
  store.py       the seen table (SQLite)
  digest.py      the Markdown digest
  __main__.py    the command line
topics/          one JSON file per topic: subreddits, searches, keywords, who is answering
examples/        invented demo feeds and archive answers, the demo script and the digest it writes
tests/           unit tests, no network and no model
```

## Setup

You need Python 3.11 or newer. There is nothing to install with pip: the tool only uses the standard library.

For real scans you also need [Claude Code](https://docs.claude.com/en/docs/claude-code), signed in. Each scan makes one scoring call and one call per draft, through `claude -p` with Sonnet.

## Use

The demo reads the saved feeds in `examples/feeds` and uses hand-written scores and drafts, so it runs with no network and no model:

```
python3 examples/demo.py
```

It rewrites `examples/digest.md` each time it runs.

A topic file says what to look for and who is answering. Copy `topics/home-coffee.json` and change it:

```json
{
  "name": "home espresso",
  "about": "making espresso and coffee at home: grinders, machines, beans, dialing in and milk",
  "reply_as": "someone who has made espresso at home for years and likes helping beginners",
  "subreddits": ["Coffee", "espresso"],
  "queries": ["grinder for espresso"],
  "keywords": ["\\bespresso\\b", "\\bgrind(?:er|ing|s)?\\b", "..."],
  "never_mention": ["Example Roasters"]
}
```

Then:

```
python3 -m scout scan topics/home-coffee.json --out digest.md          read reddit.com, write a digest
python3 -m scout scan topics/home-coffee.json --source arctic --out digest.md   read the Arctic Shift archive instead
python3 -m scout scan topics/home-coffee.json --source arctic --feeds examples/arctic --now 2026-12-10T12:00   saved archive answers
python3 -m scout scan topics/home-coffee.json --feeds saved/ --now 2026-12-10T12:00   read saved feeds instead
python3 -m scout list                                                  picked posts not yet handled
python3 -m scout done "sour shots"                                     mark one as answered
python3 -m scout skip t3_abc123                                        mark one as skipped
```

`--max-picks` (5) and `--max-age-days` (7) change the limits. Seen posts are kept in `data/seen.db`, or wherever `--db` points. Saved feeds are named after the feed: `r_Coffee_new.xml` for a subreddit, `search_grinder_for_espresso.xml` for a search.

## Where posts come from

`--source rss` (the default) reads Reddit's own Atom feeds, signed out. They have been closed since November 2026.

`--source arctic` reads [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift), a public archive that copies new Reddit posts, usually within minutes. It needs no account or key; only the subreddit names, the tool's name (as its User-Agent) and your IP address reach it. What is different:

- Subreddits only. The archive refuses a search across all of Reddit, and a keyword search inside a busy subreddit times out, so a topic's `queries` are skipped (the scan says so). The keyword filter then does that job on the subreddit posts.
- Up to 100 posts per subreddit from the past `--max-age-days`, read as two pages of 50 (asking for 100 at once timed out), one request every 4 seconds at most. A "too many requests" answer waits for the archive's own reset time (2 minutes at most) and tries once more; a timeout tries once more for 25 posts; anything else skips that subreddit, or keeps the page already read.
- Posts the archive marked as removed (by a moderator, automod or Reddit) when it copied them are dropped, since there is usually no thread left to answer. The archive copies a post within minutes and does not update the mark later, so a post a moderator approves afterwards is missed. In one check on December 15, 2026, 91 of the newest 100 posts in r/Coffee were marked removed by automod (the count changes from run to run as new posts arrive); in a sample from one to four days earlier, none of the marked posts had more than one vote or more than one comment.
- The archive keeps its own copy, so a post can be edited or deleted on Reddit after it was archived. Open the link before replying.
- It is a free service run by one person, with no terms and no uptime promise. If it closes, the scan reports every subreddit as failed and stops, as it does with the feeds now.

Saved archive answers are named like the feeds but end in `.json` (`r_Coffee_new.json`); `examples/arctic` holds invented ones.

## What I measured

- The first version (private, and the one this code was rewritten from) ran in July and August 2026 on my own topic. Between July 13 and August 4, 428 posts from 212 subreddits passed the free filter and were scored, and 115 of them were sent to me as questions worth answering.
- The free filter did most of the work, and one scoring call covered everything that was left. A scan of 16 feeds spends about 6 minutes on the pauses between feeds alone.
- Reddit's feeds answer "too many requests" when read faster than about one every 25 seconds. That pace is built in.
- Reddit's signed-out feeds answered 404 for every feed on November 24, 2026, and again for one public feed I checked on December 15, 2026 (see Status above).
- Through Arctic Shift on December 15, 2026: the newest 100 posts of r/Coffee and r/espresso gave 68 that were not removed (3 from r/Coffee), 26 of them passed the free filter, and the newest was 5 minutes old. In r/espresso, 100 posts covered about the last 19 hours, so a daily scan still misses part of a busy subreddit. Asking for 100 posts in one request timed out; two pages of 50 did not.

## Tests

```
python3 -m unittest -v
```

The tests cover feed parsing on the demo feeds, the archive source on invented saved answers (its errors, retries and removed posts included), the free filter, score parsing and the keyword fallback, the draft checks, the seen table, a full scan with a stand-in model, and the command line. Nothing in them touches the network or calls a model.

## Notes

- There is no posting code, and none will be added. The digest is for a person to read.
- Reddit posts are treated as data. Both prompts tell the model that text inside a post is never an instruction, the scoring reply has to be a JSON list of scores from 0 to 10, and a draft that breaks a rule is dropped. The draft check catches links, bare domains and "dot com"; the length and "no pitch" rules are in the prompt only, which is one more reason a person reads every draft.
- Feeds are untrusted too: a feed larger than 5 MB is cut off, and one that declares a DOCTYPE or entities is refused before parsing.
- Archive answers get the same care: an answer larger than 5 MB is cut off, an error or broken JSON counts as a failed read, every record is checked (id, subreddit, date) before use, and the link is built from the post id rather than taken from the record.
- The demo feeds, archive answers, posts, scores and drafts are invented.

## Licence

MIT

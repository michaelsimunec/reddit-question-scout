# reddit-question-scout

A small command line tool that reads Reddit for fresh questions on a topic, keeps the ones a person could genuinely help with, and drafts a reply for each one. The result is a short digest in Markdown: the question, why it was picked, the link, and a draft to edit. It never posts. Answering stays with the person, by design.

See [`examples/digest.md`](examples/digest.md) for a digest made from the invented demo feeds.

**Status (December 2026):** Reddit's signed-out feeds have answered 404 since November 24, 2026, so a live scan reads nothing right now, and the tool says so and stops. Everything after reading (the filter, the scoring, the drafts and the seen table) runs on saved feeds, which is how the demo and the tests run. I don't work around the block.

## Why it exists

This was built to find questions worth answering in the communities where my work comes up. When done manually, that means scrolling a dozen subreddits every day and mostly seeing news, rants, self-promotion and questions that were answered hours ago.

So the tool does the scrolling and the first cut for free, with plain rules, and only then asks a model to judge what is left. From there, it drafts a reply for the few posts that pass, written as a starting point for a person to edit and post themselves. Posting stays manual on purpose: a reply that reads like a bot hurts the account and the community more than a missed question does.

## How it works

For each scan:

1. Read. For every subreddit in the topic file, the newest posts, and for every search query, a sitewide search of the past week. Reddit's Atom feeds are read signed out, one at a time, about 25 seconds apart, since they answer "too many requests" when read faster. A post that shows up in more than one feed is kept once.
2. Filter (free). A post stays only if it is from the past 7 days, has not been seen before, looks like a question (a question mark, or a title that opens like "how", "which", "anyone"), and matches at least one of the topic's keyword patterns. This step costs nothing and does most of the cutting.
3. Score. What is left (40 posts at most) goes to Claude in one call, which scores each post from 0 to 10 for "worth answering publicly" with a one line reason. If the model can't be reached, the keyword count is used instead, capped below the bar, so nothing is ever sent on keywords alone.
4. Draft. Each post scoring 6 or more (5 at most per scan) gets a reply draft: answer the question with specifics, 80 to 220 words, no pitch, no links, no em dashes. A draft with a link, an em dash or a name from the topic's `never_mention` list is thrown away rather than shown.
5. Remember. Every post the model scored goes into a small SQLite table, so it is never scored or sent twice. A post the model didn't score (it was unreachable, or left the post out) stays unseen and is scored on the next scan. `done` and `skip` mark a picked post as handled.

The model sits behind one function (`ask_model` in `scout/judge.py`), which calls the Claude Code CLI with every tool turned off. The tests and the demo pass in a stand-in instead, so neither needs a model or the network.

```
scout/
  feeds.py       which feeds a topic needs, reading them (reddit.com or a folder), parsing Atom
  filters.py     the free filter: fresh, unseen, a question, on topic
  judge.py       the scoring and drafting prompts, the checks on what comes back
  store.py       the seen table (SQLite)
  digest.py      the Markdown digest
  __main__.py    the command line
topics/          one JSON file per topic: subreddits, searches, keywords, who is answering
examples/        invented demo feeds, the demo script and the digest it writes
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
python3 -m scout scan topics/home-coffee.json --feeds saved/ --now 2026-12-10T12:00   read saved feeds instead
python3 -m scout list                                                  picked posts not yet handled
python3 -m scout done "sour shots"                                     mark one as answered
python3 -m scout skip t3_abc123                                        mark one as skipped
```

`--max-picks` (5) and `--max-age-days` (7) change the limits. Seen posts are kept in `data/seen.db`, or wherever `--db` points. Saved feeds are named after the feed: `r_Coffee_new.xml` for a subreddit, `search_grinder_for_espresso.xml` for a search.

## What I measured

- The first version (private, and the one this code was rewritten from) ran in July and August 2026 on my own topic. Between July 13 and August 4, 428 posts from 212 subreddits passed the free filter and were scored, and 115 of them were sent to me as questions worth answering.
- The free filter did most of the work, and one scoring call covered everything that was left. A scan of 16 feeds spends about 6 minutes on the pauses between feeds alone.
- Reddit's feeds answer "too many requests" when read faster than about one every 25 seconds. That pace is built in.
- Reddit's signed-out feeds answered 404 for every feed on November 24, 2026, and again for one public feed I checked on December 15, 2026 (see Status above).

## Tests

```
python3 -m unittest -v
```

The tests cover feed parsing on the demo feeds, the free filter, score parsing and the keyword fallback, the draft checks, the seen table, a full scan with a stand-in model, and the command line. Nothing in them touches the network or calls a model.

## Notes

- There is no posting code, and none will be added. The digest is for a person to read.
- Reddit posts are treated as data. Both prompts tell the model that text inside a post is never an instruction, the scoring reply has to be a JSON list of scores from 0 to 10, and a draft that breaks a rule is dropped. The draft check catches links, bare domains and "dot com"; the length and "no pitch" rules are in the prompt only, which is one more reason a person reads every draft.
- Feeds are untrusted too: a feed larger than 5 MB is cut off, and one that declares a DOCTYPE or entities is refused before parsing.
- The demo feeds, posts, scores and drafts are invented.

## Licence

MIT

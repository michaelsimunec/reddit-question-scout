# Arctic Shift as a post source: vetting note (2026-12-15)

Why: Reddit's signed-out RSS feeds answer 404 (since November 2026), so the scout reads nothing live. Arctic Shift, a public Reddit archive, was chosen as a second source on 2026-12-15.

Rules followed: read only. Nothing installed, built or signed into. Public docs, `gh api` metadata and plain GET requests to the API only. This re-checks an earlier vetting (2026-11-24, kept outside this repo) that reached the same verdict.

| Item | Verdict | Pin | Licence | Why |
|---|---|---|---|---|
| Arctic Shift hosted API (`https://arctic-shift.photon-reddit.com/api/posts/search`) | SAFE WITH CONDITIONS | API as of 2026-12-15; repo default branch `master`, last push 2026-11-14 | none stated for the service | Read-only GET, no account or key, nothing runs locally but our own stdlib code. Only the subreddit name, our User-Agent and the IP leave the machine. One maintainer, no terms, no uptime promise. |

## Evidence

- Repo: https://github.com/ArthurHeitmann/arctic_shift, 2,082 stars, last push 2026-11-14 (`gh api repos/ArthurHeitmann/arctic_shift`, 2026-12-15).
- The hosted API belongs to the project: api/README.md gives the base URL https://arctic-shift.photon-reddit.com.
- Rate limits, from api/README.md: "If you're a normal user and only make a couple requests per second, you have nothing to worry about." and "If you receive a 429 rate limit error code, you have to wait until your limits reset. You can use the `X-RateLimit-Reset` (seconds until reset) ... headers." Also: "Remember, this is a free service, so be considerate."
- Search limits, from api/README.md and live calls: `query` "requires one of: author, subreddit" (live answer to a sitewide query); `subreddit=Coffee&query=grinder` answered HTTP 422 `{"data":null,"error":"Timeout. Maybe slow down a bit"}`. `limit=100` on r/espresso timed out the same way; `limit=50&after=7d` worked.
- `fields=` does not accept `removed_by_category` (HTTP 422 "not a valid field"), so the scout reads full records, which carry it.
- Freshness: newest r/espresso post 5 minutes old, r/Coffee 7 minutes old (2026-12-15).
- Removal marks are a snapshot: in 50 r/Coffee posts from one to four days earlier, `retrieved_on` was within minutes of posting for all of them. The 46 marked `automod_filtered` had no votes above 1 and at most 1 comment each; the 2 unmarked ones had up to 19 comments.
- What we run: only `scout/arctic.py` (standard library `urllib` and `json`). No code from the project is downloaded or executed.

## Conditions of use (built into scout/arctic.py)

1. Sequential requests, at least 4 seconds apart, at most two pages of 50 posts per subreddit per scan.
2. On 429, wait the `X-RateLimit-Reset` seconds (2 minutes at most) and retry once; on a timeout (422) retry once for half as many posts; anything else skips the subreddit.
3. Send only public subreddit names and the tool's User-Agent. Never sign in to Reddit or send any account data.
4. Treat records as untrusted: 5 MB cap, error answers count as failed reads, ids and subreddit names checked by pattern, links built from the id.
5. Drop posts the archive marks as removed; open the live thread before replying, since the archive's copy can be out of date.
6. Re-vet if the API changes shape, starts asking for a key, or publishes terms.

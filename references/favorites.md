# Favorites and preference learning

All commands use the installed `scripts/digest.py` and the explicit private workspace.

- `favorite add --key "xxx"`: persist an explicit star and recompute preferences.
- `favorite remove --key "xxx"`: unstar and recompute from remaining favorites.
- `favorite list`: list saved favorites with their stable paper keys.
- `favorite keywords`: show terms, support counts, title/abstract provenance and ignored terms.
- `favorite ignore --term "xxx"` / `favorite restore --term "xxx"`: change learned-term participation without changing research topics or stars.
- `library`: start/reuse the local interactive library and return its URL when enabled.

Resolve "today's second paper" against the dated report in `reports/`, then use that report's actual stored key. Do not choose a favorite for the user. Browser clicks and explicit requests are the only learning signals; delivery, clicking a DOI link or adding to the reading queue do not create a star.

Favorites are stored in `paper_favorites` inside the existing SQLite library. Repeated additions are idempotent. Unstarring does not erase the paper, reading card, archived report or delivery history. Old favorites remain visible even when their publication date is outside the new-paper window.

## Learning boundary

`favorites.py` extracts English terms/phrases and configured seed terms from titles and available abstracts. Stopwords and short fragments are filtered; favorite support and a bounded background corpus contribute to weights. Terms are metadata-derived candidates, not verified author keywords or scientific conclusions. Title-only support remains labeled as title-only. No full-text access is implied.

The default cap is a six-point bonus to an already eligible candidate. Topic matching, date limits, preprint policy, exclusions and DOI deduplication still apply first. The configured `topics` and their queries are never overwritten by learning. Qualitative selection guidance and scientific relevance still require the assistant's review.

Keywords show supporting paper titles and fields in the library. The user can ignore a mistaken term, restore it, disable learning in `profile.json`, or remove stars; model state is recomputed locally. No user preference is inferred from an unstarred recommendation.

## Interactive library

The service binds only to `127.0.0.1`; it serves the library and a small favorite/learning API, not arbitrary workspace files. Writes require a per-session token and a valid local Host/Origin. API keys and the profile are not served. The service never opens Chrome, launches registration helpers or reads environment-variable values.

`library-server.json` records the actual port, PID and workspace identity; it contains no API key. `collect` and `library` start/reuse the service when `library.interactive` is enabled. The process runs without a visible console. Its default port is configurable; if occupied, the server chooses another free local port and records it. The computer and local service must be running to use the interactive URL.

Use the returned URL directly. Append `?digest=xxx` to show that digest's papers or `?paper=xxx` for one paper. Replace the identifier placeholder without adding quotation marks. New report HTML includes an interactive favorite link and a static-library fallback. Existing archived reports are not rewritten. In Codex notifications, include the current interactive digest link when the service is available.

The static `library/index.html` is a snapshot. Its favorite controls copy explicit requests when no live session token is present; they never pretend to have changed SQLite. This keeps old file links usable without inventing persistence through browser-only storage.

## Validation

Run `scripts/run_tests.py`. The tests use isolated synthetic databases and loopback requests, never the user's actual favorites or API credentials. Check a real browser cycle: add star, reload, filter favorites, ignore/restore a keyword, remove star, reload. Never add test stars to production to demonstrate learning.

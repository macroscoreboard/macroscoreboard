# MacroScoreboard — Operational Notes

Project context lives here and in DESIGN.md only; not in assistant global memory.

## Resume after reboot / new session

1. `load DESIGN.md` (user) — design + status section. This file = ops + conventions.
2. State: deployed at https://macroscoreboard.com; repo github.com/macroscoreboard/macroscoreboard
   (org-owned; user is a PRIVATE member; commits use neutral identity
   `macroscoreboard <macroscoreboard@users.noreply.github.com>` via repo-local git config).
3. Data: `web/public/data.json` = manifest (assets/commentators/scored predictions, ~68KB);
   `web/public/prices/<SYM>.json` = per-asset bars. Regenerate via `update_data.py`
   (`--predictions-only` for CSV-only changes). Pages via `build_pages.py`.
4. Deploy: push to main → Action (~1min) builds + deploys. Bot commits weekly price
   top-ups (Sundays 06:00 UTC) — always `git pull --rebase` before pushing.
   `deploy-pages` flake: "No artifacts named github-pages" → `gh run rerun <id> --failed`.
   If a rerun then fails with "Multiple artifacts named github-pages": delete the stale
   artifacts (`gh api repos/.../actions/runs/<id>/artifacts` → DELETE each), then
   `gh workflow run "Update data & deploy" --ref main` for a clean dispatch.
5. **Push cadence: iterate locally; push only when user says it's important.**
6. Transcripts: `~/youtube-transcripts/` (yt-dlp recipe below; run from user's WSL
   terminal — agent sandbox stalls on YouTube).
7. Open ideas not yet done: vol-normalized direction scale (DXY/TLT cluster ~50);
   range/neutral-call scoring (in-band test); conditional-call entry (score from
   condition date); alpha vs buy-and-hold metric; phase-2 backend/LLM prefill.

## Fetching YouTube transcripts (verified 2026-11-28, this WSL box)

Transcripts live in `~/youtube-transcripts/` (`.en.vtt` + cleaned `.txt` pairs).

```bash
cd ~/youtube-transcripts && yt-dlp --cookies /mnt/c/Users/visampath/Downloads/www.youtube.com_cookies.txt \
  --js-runtimes node --skip-download --write-auto-sub --sub-lang en --sub-format vtt \
  --ignore-no-formats-error -o out 'https://www.youtube.com/watch?v=VIDEO_ID'
```

- Export cookies via "Get cookies.txt LOCALLY" from an **incognito** window, close it
  immediately, run yt-dlp at once — cookies rotate within minutes otherwise.
- `--ignore-no-formats-error` is required: the n-challenge fails (node 20 too old,
  needs ≥22 or deno) leaving only image formats, which otherwise aborts before
  subtitles are written.
- `youtube-transcript-api` hangs (PO-token wall); direct timedtext returns empty 200s.
- Downloads crawl (~500 B/s) but complete. VTT auto-captions need line deduping.
- Agent-sandbox runs stall on YouTube; run from the user's own WSL terminal.

## Network quirks of this box

- FRED site, macrotrends, stooq CSV: bot-walled (JS challenge / PoW).
- `api.stlouisfed.org` works but needs `FRED_API_KEY` (used for GOLD history, see DESIGN).
- `npm install` intermittently stalls mid-reify (tarball fetch hangs, ignores SIGTERM).
  Fix: `kill -9` the npm PIDs, retry with `--fetch-timeout=60000 --fetch-retries=1`.

## Data-entry conventions

- X/Twitter dates come from the snowflake ID: `(id >> 22) + 1288834974657` ms (UTC).
- Inflation claims: rate/dis​inflation ("inflation is cooling/falling") → INFL;
  level claims ("prices will rise/fall", "no inflation") → CPI (scored vs 2%/yr path).
- Index levels → ETF targets: SPX→SPY ÷10, NDX→QQQ ÷~41 (compute live ratio).
- Yields vs bonds: explicit yield-level calls → TNX (plain percent units, NOT ×10);
  bond direction calls → TLT (bull = prices up). Ratio sentiment follows numerator.
- TLT vs TLT_TR: price/duration/yield-level calls → TLT (raw price). Only explicit
  "hold bonds for income/total return" calls → TLT_TR (dividends reinvested).
  Never copy one call onto both (double-counts on the leaderboard; TR carry would
  hand long-term bulls a free hit). GOLDTLT ratio uses TLT_TR as denominator.
- `[AI summary]` / `[video title]` prefixes mark non-verbatim quote_text.
- `horizon_text` is verbatim timeframe language; rhetorical phrases ("days are
  numbered") don't belong there (they trip the short-term keyword rule).
- Scoring rules are documented in DESIGN.md "Status" section.

## data.json / predictions workflow

- **Push cadence (user preference, 2026-11-29): baseline is deployed; iterate locally
  without committing. Only commit/push when the user explicitly says it's important.
  Never push on your own initiative.**
- Local preview: `cd web && npm run dev` (vite, localhost:5173).
- Edit `data/predictions.csv`, then `python3 scripts/update_data.py --predictions-only`
  (re-merge + rescore against stored prices, ~1s — no fetching).
- Full run (`update_data.py` bare) only for price top-ups / new assets (~2min).
- New asset: add to `ASSETS` in update_data.py, then `update_data.py --only SYMBOL`
  (backfills just that asset, reuses stored prices — avoids the flaky CPI/BLS
  IPv6 stall on this box: urllib connect to api.bls.gov hangs in SYN_SENT for
  minutes; curl succeeds via Happy Eyeballs).
- `--refresh SYMBOL` discards stored prices and re-backfills (e.g. after adding
  FRED_API_KEY for GOLD's 1968+ history).
- Verbatim quotes for YouTube sources: pull transcript per above, copy exact words
  into `quote_text`; put headline/title phrasing nowhere near `quote_text`.

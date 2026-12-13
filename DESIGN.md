# MacroScoreboard — Requirements & Design

Personal project. Not tracked in assistant memory; load this file to resume context.

## Vision

Web app displaying interactive stock/commodity price charts with historical
predictions from financial commentators overlaid on the chart (bullish/bearish
markers, color-coded). Filter by asset, commentator, sentiment, date range.
Long-term differentiator: **score commentators on prediction accuracy per asset
over time** ("who was actually right").

## Requirements

### Charting
- Interactive candlestick/line charts: wheel-zoom, drag-pan, pinch on mobile.
- Range selector buttons (1M / 6M / 1Y / All) — later.
- Prediction markers anchored to dates; visible only within the zoomed window.
- Click marker → quote detail panel (text, attribution, source link/embed).

### Filters
- Asset picker (stocks + commodities).
- Commentator multi-select.
- Sentiment: bullish (green) / bearish (red) / neutral.
- Date range.

### Predictions
- Sources: X/Twitter, articles, YouTube (manual entry initially).
- Each prediction carries:
  - `quote_text` — verbatim copy; **survives deletion of original** (core feature).
  - `embed_html` — official embed shown while original still exists.
  - `source_type` (x | article | youtube), `source_url`, `captured_at`, `deleted` flag.
  - `sentiment`: bull | bear | neutral (+ LLM `confidence`).
  - `target_price` (nullable).
  - `horizon_text` (verbatim, e.g. "next spring") + `horizon_end` (resolved date, nullable) + `horizon_fuzzy`.
  - Nullable structured fields exist from day one; scoring comes later.
- Deleted-source fallback: show archived quote labeled "(deleted — archived copy)".
- Accountability > platform wishes: curated handful of public posts, manual
  entry, no bulk scraping. Add a takedown/correction contact page.

### Price data
- Sources: `yfinance`/Yahoo (backfill), Stooq CSV fallback, Alpha Vantage free tier.
- Also: **FRED** (GOLD London fix 1968+, needs `FRED_API_KEY`), **BLS public API**
  (CPI monthly, no key), **blockchain.info** (BTC history back to 2009).
- Derived series in pipeline: ratios (SPY/GOLD, BTC/GOLD, GOLD/TLT) and YoY
  transforms (INFL = CPI YoY %). Ratio sentiment convention: bull = numerator
  outperforms. GOLD/TLT uses TLT **total return** (yfinance adjusted close,
  dividends reinvested, internal `prices/TLT_TR.json`; the TLT chart itself
  stays on raw market prices).
- Backfill once per asset; nightly incremental top-up via cron / GitHub Action.
- Browser never calls price APIs — reads local store only.

### LLM assist (phase 2)
- Paste quote → LLM drafts `{sentiment, confidence, target_price, horizon_text, horizon_end}` → human approves.
- Article/YouTube automation: RSS / `youtube-transcript-api` → LLM extraction → review queue. Always human-approved before publish.

### Commentator scoring (phase 3 — the real product)
- Predictions with horizon: hit/miss + % return at `horizon_end`.
- Open-ended: evaluate at 3/6/12-month checkpoints or mark unscorable.
- Leaderboard per commentator × asset: hit rate, **alpha vs buy-and-hold over same windows**, sample size. Score ALL predictions (no survivorship bias).

## Data model (v1)

```
assets(id, symbol, name, type)
prices(asset_id, date, open, high, low, close)
commentators(id, name, handle, affiliation)
predictions(id, asset_id, commentator_id, date,
            sentiment, confidence, target_price,
            horizon_text, horizon_end, horizon_fuzzy,
            quote_text, embed_html, source_type, source_url,
            captured_at, deleted)
```

## Stack & hosting

- **MVP (static)**: React + TradingView Lightweight Charts + precomputed `data.json`,
  hosted on **GitHub Pages**. `update_data.py` (backfill/top-up prices, merge
  predictions CSV → data.json) run by a scheduled GitHub Action that commits results.
- **Phase 2**: add backend — FastAPI or Express + SQLite (Render/Fly.io free tier)
  for a proper entry form and review queue.
- All filtering/zooming client-side regardless.

## Monetization (optional)

- Freemium fits best: free = few assets; paid (~$5–10/mo) = full archive, alerts, API.
- The curated structured prediction dataset is the moat; potentially licensable.
- Ads/affiliate only if traffic materializes.

## Legal guardrails

- Short attributed quotes + link back only; no full article text or screenshots.
- Public posts from public figures only; never private/locked accounts.
- No automated scraping of X (ToS) — manual entry or paid API.
- Visible takedown/correction contact.

## Roadmap

1. **MVP**: static site, 2–3 assets, ~20 hand-entered predictions, GitHub Pages.
2. Entry form + backend; LLM pre-fill for classification.
3. Automated ingestion (RSS/YouTube transcripts) with review queue.
4. Commentator scoring + leaderboard.

## Status (2026-11-29 — ahead of roadmap)

Deployed at **macroscoreboard.com** (GitHub Pages, custom domain, nightly Action).
Renamed MacroTracker → MacroScoreboard.

- **MVP: exceeded.** 17 series (13 price assets + CPI/INFL macro + SPY/GOLD & BTC/GOLD
  ratios); 71 verbatim predictions, 10 commentators. Hover tooltips (quote, source link,
  share link), deep links (`?asset=X&date=Y`), collapsible analyst panel with per-analyst
  asset popup, range buttons (6M–Max) with consistent right margin, zoom-scaled markers.
- **Scoring: done early (phase 4 pulled forward).** 0–100 per prediction, per asset class:
  assets = 60% target-progress / 40% direction (100% direction when no target);
  INFL = direction of the YoY rate; CPI = cumulative excess over the 2%/yr target
  path (±20% = full scale). Long-term = horizon > 365d or open-ended (unless horizon
  text says short/medium); open-ended calls score on current standing with checkpoint
  trajectories (short: 6/12mo; long: 12/24/48mo); fuzzy horizons get +20% target grace;
  late target hits capped at 60; hit threshold ≥ 50; scores recompute nightly.
  Per-analyst overall + per-asset scores; leaderboard page. Cherry-pick caveat shown via n=.
- **SEO**: static pages per prediction/commentator + leaderboard generated by
  `build_pages.py` at deploy time (not committed); meta/OG/robots/sitemap;
  GoatCounter analytics (noTrack localStorage opt-out).
- **Feedback**: Formspree modal (general/correction/takedown/suggest).
- **Still pending from roadmap**: entry form + backend, LLM pre-fill, automated
  ingestion/review queue, alpha-vs-buy-and-hold metric, paid archive/API.

### Data model additions (implemented)
Predictions also carry: `score`, `status` (pending/scored→hit/miss), `ongoing`,
`eval_date`, `return_pct`, `term`, `checkpoints[]`. Computed in pipeline, not entered.

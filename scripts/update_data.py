#!/usr/bin/env python3
"""Build web/public/data.json for the MacroScoreboard static site.

- Backfills daily OHLC prices per asset (yfinance, Stooq CSV fallback).
- Incremental top-up: only fetches dates after the last stored date.
- Merges data/predictions.csv (hand-entered) into the output.

Run:  python3 scripts/update_data.py
"""

import argparse
import io
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PREDICTIONS_CSV = ROOT / "data" / "predictions.csv"
OUT_PATH = ROOT / "web" / "public" / "data.json"

# symbol: name, type, ordered price sources as (kind, source-symbol)
ASSETS = {
    "SPY": ("S&P 500 ETF", "stock", [("yfinance", "SPY"), ("stooq", "spy.us")]),
    "QQQ": ("Nasdaq 100 ETF", "stock", [("yfinance", "QQQ"), ("stooq", "qqq.us")]),
    "AAPL": ("Apple Inc.", "stock", [("yfinance", "AAPL"), ("stooq", "aapl.us")]),
    "NVDA": ("NVIDIA Corp.", "stock", [("yfinance", "NVDA"), ("stooq", "nvda.us")]),
    "GOLD": ("Gold (spot)", "commodity", [
        ("fred", "GOLDAMGBD228NLBM"),  # London fix, daily from 1968; needs FRED_API_KEY
        ("yfinance", "GC=F"),          # COMEX futures, from 2000
        ("stooq", "xauusd"),
    ]),
    "BTC": ("Bitcoin", "commodity", [("yfinance", "BTC-USD"), ("stooq", "btcusd")]),
    "ETH": ("Ethereum", "commodity", [("yfinance", "ETH-USD"), ("stooq", "ethusd")]),
    "MSTR": ("MicroStrategy Inc.", "stock", [("yfinance", "MSTR"), ("stooq", "mstr.us")]),
    "TNX": ("US 10Y Treasury Yield", "bond", [("yfinance", "^TNX"), ("stooq", "10usy.b")]),
    "TLT": ("iShares 20+Y Treasury ETF", "bond", [("yfinance", "TLT"), ("stooq", "tlt.us")]),
    "XLE": ("Energy Select Sector SPDR", "stock", [("yfinance", "XLE"), ("stooq", "xle.us")]),
    "DXY": ("US Dollar Index", "index", [("yfinance", "DX-Y.NYB"), ("stooq", "dx.f")]),
    "OIL": ("WTI Crude Oil", "commodity", [("yfinance", "CL=F"), ("stooq", "cl.f")]),
    "SLV": ("iShares Silver Trust", "commodity", [("yfinance", "SLV"), ("stooq", "slv.us")]),
    "CPI": ("US CPI (level)", "macro", [("bls", "CUUR0000SA0")]),
}

FETCHERS = {}  # kind -> fn(source_symbol, start) -> DataFrame[Open,High,Low,Close]

PRED_COLUMNS = [
    "date", "asset_symbol", "commentator_name", "commentator_handle",
    "affiliation", "sentiment", "confidence", "target_price",
    "horizon_text", "horizon_end", "horizon_fuzzy", "quote_text", "embed_html",
    "source_type", "source_url", "captured_at", "deleted",
]


def fetch_yfinance(ticker: str, start: date | None) -> pd.DataFrame:
    import yfinance as yf

    kwargs = {"start": start} if start else {"period": "max"}
    df = yf.download(ticker, progress=False, auto_adjust=False, **kwargs)
    if df.empty:
        raise RuntimeError("yfinance returned no data")
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df[["Open", "High", "Low", "Close"]]


def fetch_stooq(symbol: str, start: date | None) -> pd.DataFrame:
    url = f"https://stooq.com/q/d/l/?s={symbol}&i=d"
    if start:
        url += f"&d1={start:%Y%m%d}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        raw = resp.read().decode()
    df = pd.read_csv(io.StringIO(raw), parse_dates=["Date"], index_col="Date")
    if df.empty or "Open" not in df.columns:
        raise RuntimeError("stooq returned no data")
    return df[["Open", "High", "Low", "Close"]]


def fetch_fred(series: str, start: date | None) -> pd.DataFrame:
    api_key = os.environ.get("FRED_API_KEY")
    if not api_key:
        raise RuntimeError("FRED_API_KEY not set")
    url = (f"https://api.stlouisfed.org/fred/series/observations"
           f"?series_id={series}&api_key={api_key}&file_type=json")
    if start:
        url += f"&observation_start={start:%Y-%m-%d}"
    with urllib.request.urlopen(url, timeout=60) as resp:
        obs = json.load(resp)["observations"]
    rows = [(o["date"], o["value"]) for o in obs if o["value"] not in (".", "")]
    if not rows:
        raise RuntimeError("fred returned no data")
    df = pd.DataFrame(rows, columns=["Date", "Close"])
    df["Date"] = pd.to_datetime(df["Date"])
    df["Close"] = df["Close"].astype(float)
    df = df.set_index("Date")
    for col in ("Open", "High", "Low"):
        df[col] = df["Close"]  # FRED gold fix is a single daily price
    return df[["Open", "High", "Low", "Close"]]


def fetch_bls(series: str, start: date | None) -> pd.DataFrame:
    """BLS public API v1 (no key): monthly series, max 10 years per request."""
    first_year = start.year if start else 1947
    rows = []
    for y0 in range(first_year, date.today().year + 1, 10):
        y1 = min(y0 + 9, date.today().year)
        req = urllib.request.Request(
            "https://api.bls.gov/publicAPI/v2/timeseries/data/",
            data=json.dumps({"seriesid": [series], "startyear": str(y0),
                             "endyear": str(y1)}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.load(resp)
        if payload.get("status") != "REQUEST_SUCCEEDED":
            if rows and y0 >= date.today().year:
                break  # BLS (US Eastern) hasn't rolled over to the new year yet
            raise RuntimeError(f"bls: {payload.get('message')}")
        for obs in payload["Results"]["series"][0]["data"]:
            if obs["period"] == "M13":  # annual average, skip
                continue
            try:
                v = float(obs["value"])
            except ValueError:
                continue  # "-" = not yet published
            d = date(int(obs["year"]), int(obs["period"][1:]), 1)
            rows.append((pd.Timestamp(d), v))
    if not rows:
        raise RuntimeError("bls returned no data")
    df = pd.DataFrame(rows, columns=["Date", "Close"]).set_index("Date").sort_index()
    for col in ("Open", "High", "Low"):
        df[col] = df["Close"]  # monthly index level
    return df[["Open", "High", "Low", "Close"]]


FETCHERS.update(yfinance=fetch_yfinance, stooq=fetch_stooq, fred=fetch_fred, bls=fetch_bls)


def fetch_tlt_total_return() -> list[dict]:
    """TLT dividend+split-adjusted OHLC (yfinance auto_adjust).

    Refetched whole each run: yfinance restates past adjusted prices when a
    new dividend is paid, so an incremental top-up would mix adjustment bases.
    Internal series (prices/TLT_TR.json) used only as the GOLDTLT denominator;
    the TLT chart keeps raw market prices.
    """
    import yfinance as yf

    df = yf.download("TLT", progress=False, auto_adjust=True, period="max")
    if df.empty:
        raise RuntimeError("yfinance returned no adjusted data")
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return [
        {"date": idx.date().isoformat(), "open": round(float(r.Open), 4),
         "high": round(float(r.High), 4), "low": round(float(r.Low), 4),
         "close": round(float(r.Close), 4)}
        for idx, r in df.iterrows() if pd.notna(r.Close)
    ]

# Derived ratio assets: symbol -> (name, numerator, denominator)
RATIO_ASSETS = {
    "SPYGOLD": ("SPY / Gold (ratio)", "SPY", "GOLD"),
    "BTCGOLD": ("BTC / Gold (ratio)", "BTC", "GOLD"),
    "GOLDTLT": ("Gold / TLT, total return (ratio)", "GOLD", "TLT_TR"),
}

# Derived year-over-year % change assets: symbol -> (name, source symbol)
YOY_ASSETS = {
    "INFL": ("CPI Inflation (YoY %)", "CPI"),
}


def compute_yoy(rows: list[dict]) -> list[dict]:
    by_month = {r["date"][:7]: r for r in rows}
    out = []
    for r in rows:
        y, m = int(r["date"][:4]), int(r["date"][5:7])
        prev = by_month.get(f"{y - 1}-{m:02d}")
        if not prev or not prev["close"]:
            continue
        v = round((r["close"] / prev["close"] - 1) * 100, 4)
        out.append({"date": r["date"], "open": v, "high": v, "low": v, "close": v})
    return out


def fetch_blockchaininfo_btc() -> list[dict]:
    """BTC daily-ish market price back to 2009 (close-only, sampled)."""
    url = ("https://api.blockchain.info/charts/market-price"
           "?timespan=all&format=json&sampled=true")
    with urllib.request.urlopen(url, timeout=60) as resp:
        vals = json.load(resp)["values"]
    rows = {}
    for v in vals:
        d = datetime.fromtimestamp(v["x"], timezone.utc).date().isoformat()
        c = round(float(v["y"]), 4)
        if c > 0:
            rows[d] = {"date": d, "open": c, "high": c, "low": c, "close": c}
    return [rows[d] for d in sorted(rows)]


def score_prediction(p: dict, prices: list[dict]) -> dict:
    """Score a prediction 0-100 against its asset's price series.

    direction: signed return at eval date (bear flips sign); 0-100 mapped
    over ±25% (short) / ±50% (long). target: progress toward target within
    window (+20% fuzzy grace); late hits (after window, before today) capped
    at 60. Composite: 60/40 target/direction, or 100% direction.
    """
    result = {"score": None, "status": "unscorable", "eval_date": None,
              "return_pct": None, "term": None}
    if p["sentiment"] not in ("bull", "bear") or not prices:
        return result

    dates = [r["date"] for r in prices]
    closes = {r["date"]: r["close"] for r in prices}
    highs = {r["date"]: r["high"] for r in prices}
    lows = {r["date"]: r["low"] for r in prices}

    def snap(d: str) -> str:
        import bisect
        i = bisect.bisect_left(dates, d)
        if i == 0:
            return dates[0]
        if i >= len(dates):
            return dates[-1]
        before, after = dates[i - 1], dates[i]
        return before if (date.fromisoformat(d) - date.fromisoformat(before)) <= \
                         (date.fromisoformat(after) - date.fromisoformat(d)) else after

    start = snap(p["date"])
    p0 = closes[start]
    if not p0:
        return result

    # term: >365d to horizon_end = long; open-ended = long unless text says short
    horizon_end = p["horizon_end"]
    if horizon_end:
        span_days = (date.fromisoformat(horizon_end) - date.fromisoformat(p["date"])).days
        term = "long" if span_days > 365 else "short"
    else:
        t = (p["horizon_text"] or "").lower()
        import re
        term = "short" if re.search(r"\b(short.?term|medium.?term|days?|weeks?)\b", t) else "long"
    result["term"] = term

    start_d = date.fromisoformat(start)
    today = date.today()
    checkpoints = []
    if horizon_end:
        eval_d = date.fromisoformat(horizon_end)
        checkpoints = [eval_d]
        pending = eval_d > today
        ongoing = False
    else:
        # open-ended: multi-checkpoint evaluation, best score counts
        cps = [182, 365] if term == "short" else [365, 365 * 2, 365 * 4]
        checkpoints = [start_d + timedelta(days=c) for c in cps]
        passed = [c for c in checkpoints if c <= today]
        pending = not passed
        ongoing = bool(passed)  # more checkpoints may still come
        eval_d = passed[-1] if passed else checkpoints[0]
    result["eval_date"] = eval_d.isoformat()
    result["status"] = "pending" if pending else "scored"
    result["ongoing"] = ongoing

    # direction component: at eval, or best across passed checkpoints.
    # CPI (price level) is scored as cumulative excess over the 2%/yr target
    # path — raw direction is meaningless for a near-monotonic index.
    is_cpi = p["asset_symbol"] == "CPI"

    def dir_at(d: date) -> tuple[float, float]:
        c = closes[snap(d.isoformat())]
        r = c / p0 - 1.0
        if is_cpi:
            yrs = (d - start_d).days / 365.25
            r -= 1.02 ** yrs - 1.0
        return r * (1 if p["sentiment"] == "bull" else -1), c

    eval_eff = min(eval_d, today)
    scale = 0.20 if is_cpi else (0.25 if term == "short" else 0.50)
    if ongoing and not pending:
        passed = [c for c in checkpoints if c <= today]
        cp_detail = []
        for cp in passed:
            r, _ = dir_at(cp)
            s_cp = max(0.0, min(100.0, 50.0 + (r / scale) * 50.0))
            cp_detail.append({"date": cp.isoformat(), "score": round(s_cp, 1)})
        result["checkpoints"] = cp_detail
        # open-ended: score = current standing (today); checkpoints = trajectory
        ret, _ = dir_at(today)
        dir_score = max(0.0, min(100.0, 50.0 + (ret / scale) * 50.0))
        cp_detail.append({"date": today.isoformat(), "score": round(dir_score, 1)})
    else:
        ret, _ = dir_at(eval_eff)
        dir_score = max(0.0, min(100.0, 50.0 + (ret / scale) * 50.0))
    result["return_pct"] = round(ret * 100, 2)

    # target component
    target = p["target_price"]
    tgt_score = None
    if target is not None:
        span = (eval_d - start_d).days
        grace = timedelta(days=int(span * 0.2)) if p["horizon_fuzzy"] else timedelta(0)
        win_end = min(eval_d + grace, today)
        if ongoing and not pending:
            win_end = today  # no deadline: hit whenever it happens
        win = [d for d in dates if start <= d <= win_end.isoformat()]
        after = [d for d in dates if win_end.isoformat() < d <= today.isoformat()]
        win_hi = max((highs[d] for d in win), default=p0)
        win_lo = min((lows[d] for d in win), default=p0)
        late_hi = max((highs[d] for d in after), default=p0)
        late_lo = min((lows[d] for d in after), default=p0)

        if p["sentiment"] == "bull":
            if target <= p0:
                tgt_score = None  # target contradicts direction; ignore
            elif win_hi >= target:
                tgt_score = 100.0
            elif late_hi >= target:
                tgt_score = 60.0  # right thesis, late
            else:
                tgt_score = max(0.0, min(100.0, (win_hi - p0) / (target - p0) * 100.0))
        else:  # bear
            if target >= p0:
                # "never/exceed" claim (target above price): win if never reached
                if win_hi >= target or late_hi >= target:
                    tgt_score = 0.0 if win_hi >= target else 20.0
                else:
                    tgt_score = 100.0
            elif win_lo <= target:
                tgt_score = 100.0
            elif late_lo <= target:
                tgt_score = 60.0
            else:
                tgt_score = max(0.0, min(100.0, (p0 - win_lo) / (p0 - target) * 100.0))

    if tgt_score is None:
        score = dir_score
    else:
        score = 0.6 * tgt_score + 0.4 * dir_score
    result["score"] = round(score, 1)
    if not pending:
        result["status"] = "hit" if score >= 50 else "miss"
    return result


def compute_ratio(num: list[dict], den: list[dict]) -> list[dict]:
    dmap = {r["date"]: r for r in den}
    rows = []
    for n in num:
        d = dmap.get(n["date"])
        if not d or not d["close"] or not n["close"]:
            continue
        d_open = d["open"] or d["close"]
        d_high = d["high"] or d["close"]
        d_low = d["low"] or d["close"]
        n_open = n["open"] or n["close"]
        n_high = n["high"] or n["close"]
        n_low = n["low"] or n["close"]
        rows.append({
            "date": n["date"],
            "open": round(n_open / d_open, 6),
            "high": round(n_high / d_low, 6),
            "low": round(n_low / d_high, 6),
            "close": round(n["close"] / d["close"], 6),
        })
    return rows


def _fix_zero_ohlc(row: dict) -> dict:
    """Replace 0/NaN open/high/low (incomplete yfinance futures bars) with close."""
    c = row["close"]
    if c:
        for k in ("open", "high", "low"):
            v = row[k]
            if not v or (isinstance(v, float) and pd.isna(v)):
                row[k] = c
    return row


def get_prices(symbol: str, existing: list[dict], refresh: bool) -> list[dict]:
    import time
    t0 = time.time()
    existing = [] if refresh else [_fix_zero_ohlc(dict(r)) for r in existing]
    last = date.fromisoformat(existing[-1]["date"]) if existing else None
    start = last + timedelta(days=1) if last else None

    if start and start > date.today():
        return existing

    df = None
    for kind, src in ASSETS[symbol][2]:
        try:
            df = FETCHERS[kind](src, start)
            print(f"  {symbol}: {len(df)} rows from {kind} ({src})")
            break
        except Exception as e:  # noqa: BLE001 - fall back to next source
            print(f"  {symbol}: {kind} failed ({e})", file=sys.stderr)

    if df is None:
        if existing:
            print(f"  {symbol}: keeping {len(existing)} existing rows")
            return existing
        raise RuntimeError(f"all price sources failed for {symbol}")

    rows = [
        _fix_zero_ohlc({
            "date": idx.date().isoformat(), "open": round(float(r.Open), 4),
            "high": round(float(r.High), 4), "low": round(float(r.Low), 4),
            "close": round(float(r.Close), 4),
        })
        for idx, r in df.iterrows() if pd.notna(r.Close)
    ]
    merged = {r["date"]: r for r in existing}
    merged.update({r["date"]: r for r in rows})
    print(f"  {symbol}: took {time.time()-t0:.1f}s")
    return [merged[d] for d in sorted(merged)]


def load_predictions() -> tuple[list[dict], list[dict]]:
    df = pd.read_csv(PREDICTIONS_CSV, dtype=str).fillna("")
    commentators: dict[str, dict] = {}
    preds = []
    for i, row in enumerate(df.itertuples(index=False), start=1):
        rec = dict(zip(PRED_COLUMNS, row))
        name = rec["commentator_name"]
        if name and name not in commentators:
            commentators[name] = {
                "id": len(commentators) + 1,
                "name": name,
                "handle": rec["commentator_handle"],
                "affiliation": rec["affiliation"],
            }
        preds.append({
            "id": i,
            "asset_symbol": rec["asset_symbol"],
            "commentator": name,
            "date": rec["date"],
            "sentiment": rec["sentiment"],
            "confidence": float(rec["confidence"]) if rec["confidence"] else None,
            "target_price": float(rec["target_price"]) if rec["target_price"] else None,
            "horizon_text": rec["horizon_text"] or None,
            "horizon_end": rec["horizon_end"] or None,
            "horizon_fuzzy": rec["horizon_fuzzy"].lower() == "true",
            "quote_text": rec["quote_text"],
            "embed_html": rec["embed_html"] or None,
            "source_type": rec["source_type"],
            "source_url": rec["source_url"],
            "captured_at": rec["captured_at"],
            "deleted": rec["deleted"].lower() == "true",
        })
    return preds, list(commentators.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", nargs="*", default=[], metavar="SYMBOL",
                        help="discard stored prices for these symbols and refetch full history")
    parser.add_argument("--predictions-only", action="store_true",
                        help="skip price fetching; re-merge predictions.csv and rescore (fast)")
    parser.add_argument("--only", metavar="SYMBOL",
                        help="backfill only this asset; reuse stored prices for the rest")
    args = parser.parse_args()
    if args.only and args.only not in ASSETS:
        parser.error(f"--only: unknown symbol {args.only!r}")

    existing: dict = {}
    if OUT_PATH.exists():
        existing = json.loads(OUT_PATH.read_text())

    predictions, commentators = load_predictions()

    if args.predictions_only:
        assets = existing["assets"]
        prices = {}
        for a in assets:
            f = OUT_PATH.parent / "prices" / f"{a['symbol']}.json"
            if f.exists():
                prices[a["symbol"]] = json.loads(f.read_text())
    else:
        assets, prices = [], {}
        for asset_id, (symbol, (name, atype, _)) in enumerate(ASSETS.items(), start=1):
            assets.append({"id": asset_id, "symbol": symbol, "name": name, "type": atype})
            if args.only and symbol != args.only:
                f = OUT_PATH.parent / "prices" / f"{symbol}.json"
                if f.exists():
                    prices[symbol] = json.loads(f.read_text())
                else:
                    prices[symbol] = existing.get("prices", {}).get(symbol, [])
                continue
            prices[symbol] = get_prices(
                symbol,
                existing.get("prices", {}).get(symbol, []),
                refresh=bool(args.only) or symbol in args.refresh,
            )

    # Extend BTC history beyond yfinance's 2014 start (blockchain.info, from 2009).
    # One-time: skip if the early rows are already in the store.
    if not args.predictions_only and prices.get("BTC") and prices["BTC"][0]["date"] > "2014-09-01":
        first = prices["BTC"][0]["date"]
        try:
            early = [r for r in fetch_blockchaininfo_btc() if r["date"] < first]
            if early:
                prices["BTC"] = early + prices["BTC"]
                print(f"  BTC: extended {len(early)} rows back to {early[0]['date']} (blockchain.info)")
        except Exception as e:  # noqa: BLE001 - extension is best-effort
            print(f"  BTC: blockchain.info extension failed ({e})", file=sys.stderr)

    # TLT total-return series for the GOLDTLT ratio denominator.
    if not args.predictions_only:
        try:
            prices["TLT_TR"] = fetch_tlt_total_return()
            print(f"  TLT_TR: {len(prices['TLT_TR'])} adjusted rows (dividends reinvested)")
        except Exception as e:  # noqa: BLE001 - fall back to stored series
            f = OUT_PATH.parent / "prices" / "TLT_TR.json"
            if f.exists():
                prices["TLT_TR"] = json.loads(f.read_text())
                print(f"  TLT_TR: fetch failed ({e}); using stored series", file=sys.stderr)
            else:
                print(f"  TLT_TR: fetch failed ({e}); GOLDTLT skipped", file=sys.stderr)
        if prices.get("TLT_TR"):
            assets.append({"id": len(assets) + 1, "symbol": "TLT_TR",
                           "name": "TLT Total Return (dividends reinvested)",
                           "type": "bond"})

    for symbol, (name, num, den) in RATIO_ASSETS.items():
        if not args.predictions_only and prices.get(num) and prices.get(den):
            assets.append({"id": len(assets) + 1, "symbol": symbol, "name": name, "type": "ratio"})
            prices[symbol] = compute_ratio(prices[num], prices[den])
            print(f"  {symbol}: {len(prices[symbol])} ratio rows ({num}/{den})")

    for symbol, (name, src) in YOY_ASSETS.items():
        if not args.predictions_only and prices.get(src):
            assets.append({"id": len(assets) + 1, "symbol": symbol, "name": name, "type": "macro"})
            prices[symbol] = compute_yoy(prices[src])
            print(f"  {symbol}: {len(prices[symbol])} yoy rows (from {src})")

    # Score predictions against their asset's price series
    scored = 0
    for p in predictions:
        s = score_prediction(p, prices.get(p["asset_symbol"], []))
        p.update(s)
        if s["score"] is not None:
            scored += 1
    print(f"scored {scored}/{len(predictions)} predictions")

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "assets": assets,
        "commentators": commentators,
        "predictions": predictions,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out))

    # Per-asset price files keep first page load small and git diffs narrow
    prices_dir = OUT_PATH.parent / "prices"
    prices_dir.mkdir(exist_ok=True)
    for symbol, rows in prices.items():
        (prices_dir / f"{symbol}.json").write_text(json.dumps(rows))

    total = sum(len(v) for v in prices.values())
    print(f"wrote {OUT_PATH} + {len(prices)} files in {prices_dir} "
          f"({total} price rows, {len(predictions)} predictions)")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Generate static, crawlable pages from web/public/data.json.

- /p/<slug>/  one page per prediction (verbatim quote, score, outcome)
- /c/<slug>/  one page per commentator (all their calls)
- /leaderboard/  analyst rankings
- sitemap.xml  regenerated to include every page

Run after update_data.py:  python3 scripts/build_pages.py
"""

import html
import json
import re
import textwrap
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "web" / "public" / "data.json"
OUT = ROOT / "web" / "public"
BASE = "https://macroscoreboard.com"

CSS = """
* { box-sizing: border-box; }
body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #131722; color: #d1d4dc; line-height: 1.6; }
main { max-width: 760px; margin: 0 auto; padding: 24px 16px 64px; }
a { color: #60a5fa; }
h1 { font-size: 22px; line-height: 1.3; }
blockquote { background: #1e222d; border-left: 3px solid #4a5568; margin: 16px 0; padding: 14px 16px; font-size: 17px; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { border-bottom: 1px solid #2a2e39; padding: 8px 6px; text-align: left; }
th { color: #8a91a3; font-weight: 600; }
.meta { color: #8a91a3; font-size: 14px; }
.badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 600; text-transform: uppercase; }
.bull { background: #14532d; color: #4ade80; }
.bear { background: #5b1a1a; color: #f87171; }
.neutral { background: #374151; color: #9ca3af; }
.score { font-weight: 700; }
.s-good { color: #4ade80; } .s-mid { color: #fde047; } .s-bad { color: #f87171; } .s-pend { color: #9ca3af; }
.caveat { color: #8a91a3; font-size: 13px; border-top: 1px solid #2a2e39; margin-top: 32px; padding-top: 12px; }
nav { font-size: 14px; margin-bottom: 20px; }
"""


def esc(s) -> str:
    return html.escape(str(s)) if s is not None else ""


def slugify(s: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s.lower())).strip("-")


def score_html(p: dict) -> str:
    s = p.get("score")
    if s is None:
        return '<span class="score s-pend">unscored</span>'
    if p.get("status") == "pending":
        return f'<span class="score s-pend">{s:.0f}…</span> <span class="meta">(pending, evaluates {esc(p.get("eval_date"))})</span>'
    cls = "s-bad" if s < 40 else "s-mid" if s <= 70 else "s-good"
    return f'<span class="score {cls}">{s:.0f}/100</span> <span class="meta">({esc(p.get("status"))})</span>'


def page(title: str, description: str, canonical: str, body: str,
         image: str | None = None) -> str:
    card = "summary_large_image" if image else "summary"
    image_meta = (f'<meta property="og:image" content="{esc(image)}">\n'
                  f'<meta property="og:image:width" content="1200">\n'
                  f'<meta property="og:image:height" content="630">\n'
                  f'<meta name="twitter:image" content="{esc(image)}">\n') if image else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="article">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
{image_meta}<meta name="twitter:card" content="{card}">
<style>{CSS}</style>
</head>
<body><main>
<nav><a href="/">← Interactive charts</a> · <a href="/leaderboard/">Leaderboard</a></nav>
{body}
<div class="caveat">MacroScoreboard curates dated, verbatim public predictions and scores them against
subsequent prices. Samples are curated, not complete records. Quotes are short excerpts with source
links for commentary/accountability purposes. Corrections via the feedback link on the main site.</div>
</main></body></html>
"""


def render_og_image(slug: str, p: dict, series: list[dict]) -> str | None:
    """Pre-render a 1200x630 preview card (price chart + marker + quote) for
    X/Twitter and other OG consumers. The live chart is client-side canvas,
    which crawlers can't see. Returns the absolute image URL, or None."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
    except ImportError:
        return None  # matplotlib optional: cards degrade to text-only summary
    if not series:
        return None
    dates = [datetime.strptime(r["date"], "%Y-%m-%d") for r in series]
    closes = [r["close"] for r in series]
    pred_dt = datetime.strptime(p["date"], "%Y-%m-%d")
    i0 = next((i for i, dt in enumerate(dates) if dt >= pred_dt), None)
    if i0 is None:
        i0 = len(dates) - 1  # prediction newer than last price: mark latest bar
    span = len(dates) - 1 - i0
    start = max(0, i0 - max(30, span // 4))
    dates, closes = dates[start:], closes[start:]

    color = {"bull": "#4ade80", "bear": "#f87171"}.get(p["sentiment"], "#9ca3af")
    fig, ax = plt.subplots(figsize=(12, 6.3), dpi=100)
    fig.patch.set_facecolor("#131722")
    ax.set_facecolor("#131722")
    ax.plot(dates, closes, color="#60a5fa", lw=1.6)
    ax.axvline(dates[i0 - start], color=color, lw=1, alpha=0.7)
    ax.plot([dates[i0 - start]], [closes[i0 - start]], "o", color=color, ms=9,
            mec="#131722", mew=1.5)
    ax.grid(color="#2a2e39", lw=0.6, alpha=0.7)
    for spine in ax.spines.values():
        spine.set_color("#2a2e39")
    ax.tick_params(colors="#8a91a3", labelsize=11)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:,.4g}")
    title = f"{p['commentator']} on {p['asset_symbol']} ({p['date']}): {p['sentiment'].upper()}"
    if p.get("score") is not None:
        status = "pending" if p.get("status") == "pending" else p.get("status", "")
        title += f"   —   score {p['score']:.0f}/100 {status}".rstrip()
    ax.set_title(title, color="#d1d4dc", fontsize=17, loc="left", pad=30)
    quote = textwrap.shorten(p["quote_text"], width=220, placeholder=" …")
    fig.text(0.055, 0.045, textwrap.fill(f'"{quote}"', 95),
             color="#8a91a3", fontsize=11.5, style="italic")
    fig.text(0.945, 0.045, "macroscoreboard.com", color="#4a5568",
             fontsize=10, ha="right")
    fig.tight_layout(rect=(0, 0.13, 1, 1))

    path = OUT / "og" / f"{slug}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return f"{BASE}/og/{slug}.png"


def prediction_pages(d: dict) -> list[str]:
    urls = []
    prices_by_asset = d["prices"]
    for p in d["predictions"]:
        slug = f"{slugify(p['commentator'])}-{p['asset_symbol'].lower()}-{p['date']}-{p['id']}"
        url = f"{BASE}/p/{slug}/"
        chart = f"{BASE}/?asset={p['asset_symbol']}&date={p['date']}"

        series = prices_by_asset.get(p["asset_symbol"], [])
        entry = next((r for r in series if r["date"] >= p["date"]), None)
        then = entry["close"] if entry else None
        now = series[-1]["close"] if series else None
        outcome = ""
        if then and now:
            chg = (now / then - 1) * 100
            outcome = (f'<p class="meta">Price then: {then:,.2f} ({p["date"]}) · '
                       f'Latest: {now:,.2f} ({series[-1]["date"]}) · {chg:+.1f}%</p>')

        rows = [
            ("Commentator", f'<a href="/c/{slugify(p["commentator"])}/">{esc(p["commentator"])}</a>'),
            ("Asset", esc(p["asset_symbol"])),
            ("Date", esc(p["date"])),
            ("Sentiment", f'<span class="badge {esc(p["sentiment"])}">{esc(p["sentiment"])}</span>'),
            ("Target", f'{p["target_price"]:,.4g}' if p.get("target_price") is not None else "—"),
            ("Horizon", esc(p.get("horizon_text")) + (f' (→ {"≈" if p.get("horizon_fuzzy") else ""}{esc(p["horizon_end"])})' if p.get("horizon_end") else "")),
            ("Score", score_html(p)),
            ("Return at eval", f'{p["return_pct"]:+.1f}%' if p.get("return_pct") is not None else "—"),
            ("Source", f'<a href="{esc(p["source_url"])}" rel="nofollow">{esc(p["source_type"])}</a>' + (" (deleted — archived copy)" if p.get("deleted") else "")),
        ]
        table = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
        title = f"{p['commentator']} on {p['asset_symbol']} ({p['date']}) — {p['sentiment']}"
        desc = p["quote_text"][:155]
        body = f"""<h1>{esc(title)}</h1>
<blockquote>{esc(p["quote_text"])}</blockquote>
{outcome}
<table>{table}</table>
<p><a href="{chart}">View this prediction on the interactive chart →</a></p>"""
        image = render_og_image(slug, p, series)
        path = OUT / "p" / slug / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page(title, desc, url, body, image))
        urls.append(url)
    return urls


def commentator_pages(d: dict) -> list[str]:
    urls = []
    for c in d["commentators"]:
        slug = slugify(c["name"])
        url = f"{BASE}/c/{slug}/"
        preds = [p for p in d["predictions"] if p["commentator"] == c["name"]]
        scored = [p["score"] for p in preds if p.get("score") is not None and p.get("status") != "pending"]
        avg = sum(scored) / len(scored) if scored else None
        pend = sum(1 for p in preds if p.get("status") == "pending")
        rows = "".join(
            f'<tr><td>{esc(p["date"])}</td><td>{esc(p["asset_symbol"])}</td>'
            f'<td><span class="badge {esc(p["sentiment"])}">{esc(p["sentiment"])}</span></td>'
            f'<td><a href="/p/{slugify(p["commentator"])}-{p["asset_symbol"].lower()}-{p["date"]}-{p["id"]}/">'
            f'{esc(p["quote_text"][:80])}…</a></td><td>{score_html(p)}</td></tr>'
            for p in sorted(preds, key=lambda x: x["date"], reverse=True)
        )
        avg_html = f'{avg:.0f}/100 across {len(scored)} scored predictions' if avg is not None else "no final scores yet"
        if pend:
            avg_html += f" (+{pend} pending)"
        title = f"{c['name']} — prediction track record"
        body = f"""<h1>{esc(c["name"])}</h1>
<p class="meta">{esc(c.get("affiliation") or "")} · score: {avg_html}</p>
<table><tr><th>Date</th><th>Asset</th><th>Call</th><th>Quote</th><th>Score</th></tr>{rows}</table>"""
        path = OUT / "c" / slug / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page(title, f"All tracked predictions by {c['name']} and their accuracy scores.", url, body))
        urls.append(url)
    return urls


def leaderboard_page(d: dict) -> str:
    url = f"{BASE}/leaderboard/"
    rows = []
    for c in d["commentators"]:
        preds = [p for p in d["predictions"] if p["commentator"] == c["name"]]
        scored = [p["score"] for p in preds if p.get("score") is not None and p.get("status") != "pending"]
        pend = sum(1 for p in preds if p.get("status") == "pending")
        avg = sum(scored) / len(scored) if scored else None
        hits = sum(1 for p in preds if p.get("status") == "hit")
        rows.append((avg, len(scored), hits, pend, c))
    rows.sort(key=lambda r: (r[0] is None, -(r[0] or 0)))
    body_rows = "".join(
        f'<tr><td><a href="/c/{slugify(c["name"])}/">{esc(c["name"])}</a></td>'
        f'<td>{f"{avg:.0f}" if avg is not None else "—"}</td><td>{n}</td><td>{hits}</td><td>{pend}</td></tr>'
        for avg, n, hits, pend, c in rows
    )
    body = f"""<h1>Commentator leaderboard</h1>
<p class="meta">Mean accuracy score (0–100) over predictions past their evaluation date.
Hit = score ≥ 50. Pending = still open. Curated sample, not a complete record.</p>
<table><tr><th>Commentator</th><th>Score</th><th>Scored</th><th>Hits</th><th>Pending</th></tr>{body_rows}</table>"""
    path = OUT / "leaderboard" / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page("Commentator leaderboard — who was right?",
                         "Financial commentators ranked by prediction accuracy against subsequent market prices.",
                         url, body))
    return url


def write_sitemap(urls: list[str]) -> None:
    items = "\n".join(f"  <url><loc>{esc(u)}</loc></url>" for u in urls)
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url><loc>{BASE}/</loc><changefreq>daily</changefreq></url>\n{items}\n</urlset>\n'
    )


def load_prices(d: dict) -> dict:
    """Per-asset price series from public/prices/<SYMBOL>.json."""
    out = {}
    for a in d["assets"]:
        f = OUT / "prices" / f"{a['symbol']}.json"
        if f.exists():
            out[a["symbol"]] = json.loads(f.read_text())
    return out


def main() -> None:
    d = json.loads(DATA.read_text())
    d = {**d, "prices": load_prices(d)}
    urls = prediction_pages(d) + commentator_pages(d) + [leaderboard_page(d)]
    write_sitemap(urls)
    print(f"generated {len(urls)} pages + sitemap ({len(urls) + 1} urls)")


if __name__ == "__main__":
    main()

import { useEffect, useRef, useState } from 'react';
import { createChart } from 'lightweight-charts';

// Light = short/medium-term horizon (<=12 months), dark = long-term (>12 months).
const TERM_COLORS = {
  bull: { short: '#5eead4', long: '#0f766e' },
  bear: { short: '#fca5a5', long: '#b91c1c' },
  neutral: { short: '#9ca3af', long: '#4b5563' },
};

function termOf(p) {
  if (p.horizon_end) {
    const days = (new Date(p.horizon_end) - new Date(p.date)) / 864e5;
    return days > 365 ? 'long' : 'short';
  }
  // Open-ended calls: long-term unless the horizon text says otherwise
  const t = (p.horizon_text || '').toLowerCase();
  return /\b(short.?term|medium.?term|days?|weeks?)\b/.test(t) ? 'short' : 'long';
}

const colorOf = (p) => (TERM_COLORS[p.sentiment] ?? TERM_COLORS.neutral)[termOf(p)];
const badgeTextOf = (p) => (termOf(p) === 'short' ? '#111827' : '#f9fafb');

// Score chip: gray while pending, then red/yellow/green by score.
function scoreStyle(p) {
  if (p.score == null) return null;
  if (p.status === 'pending') return { background: '#4b5563', color: '#e5e7eb' };
  if (p.score < 40) return { background: '#7f1d1d', color: '#fca5a5' };
  if (p.score <= 70) return { background: '#713f12', color: '#fde047' };
  return { background: '#14532d', color: '#4ade80' };
}

function scoreTitle(p) {
  const parts = [
    p.status === 'pending'
      ? `Pending — interim score (first checkpoint ${p.eval_date})`
      : `Score ${p.score} (${p.status}${p.ongoing ? ', ongoing — latest checkpoint' : ''})`,
    p.return_pct != null && `directional return: ${p.return_pct}%`,
    p.checkpoints && `checkpoints: ${p.checkpoints.map((c) => `${c.date}: ${c.score}`).join(', ')}`,
  ];
  return parts.filter(Boolean).join(' · ');
}

// Snap a date to the nearest available bar (weekends/holidays have none).
function snapDate(dates, d) {
  let lo = 0, hi = dates.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (dates[mid] < d) lo = mid + 1; else hi = mid;
  }
  if (lo > 0 && d < dates[lo]) {
    const prev = dates[lo - 1], next = dates[lo];
    return new Date(d) - new Date(prev) <= new Date(next) - new Date(d) ? prev : next;
  }
  return dates[lo];
}

export default function Chart({ prices, predictions, symbol, focusDate }) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const seriesRef = useRef(null);
  const snappedRef = useRef([]); // predictions with barDate snapped to nearest trading day
  const pricesRef = useRef(prices);
  pricesRef.current = prices;
  const barsByDateRef = useRef(new Map());
  const zoomTierRef = useRef([11, 10]); // [fontSize, circle radius px]

  const [markers, setMarkers] = useState([]); // {id, x, y, above, r, fontSize, p}
  const [pinned, setPinned] = useState(null); // {key, x, y, above, preds[]}

  // Markers are HTML overlay circles with the score embedded, so positions
  // must be recomputed whenever the visible range or data changes.
  const updateMarkers = () => {
    const ts = chartRef.current?.timeScale();
    const series = seriesRef.current;
    if (!ts || !series) return;
    const [fontSize, r] = zoomTierRef.current;
    const out = [];
    for (const p of snappedRef.current) {
      const x = ts.timeToCoordinate(p.barDate);
      if (x == null) continue; // outside visible range
      const bar = barsByDateRef.current.get(p.barDate);
      if (!bar) continue;
      const above = p.sentiment === 'bear'; // bears above the bar, bulls below
      const y0 = series.priceToCoordinate(above ? bar.high : bar.low);
      if (y0 == null) continue;
      out.push({ id: p.id, x, y: above ? y0 - r - 6 : y0 + r + 6, above, r, fontSize, p });
    }
    // Markers on the same or nearby bars (a prediction date can snap onto an
    // adjacent bar's date) overlap at tight zooms, hiding scores behind each
    // other. Fan colliding dot+label boxes away from their bar until clear.
    const h = containerRef.current?.clientHeight ?? 500;
    const placed = [];
    for (const m of out.sort((a, b) => a.x - b.x || a.y - b.y)) {
      const rowH = Math.max(m.r * 2 + 4, m.fontSize * 1.6) + 4;
      const boxOf = (y) => ({
        left: m.x - m.r - 2,
        right: m.x + m.r + 4 + m.p.commentator.length * m.fontSize * 0.62,
        top: y - rowH / 2,
        bottom: y + rowH / 2,
      });
      let box = boxOf(m.y);
      for (let i = 0; i < 60 && placed.some((b) =>
        box.left < b.right && b.left < box.right && box.top < b.bottom && b.top < box.bottom); i++) {
        m.y = Math.min(Math.max(m.y + (m.above ? -rowH : rowH), rowH / 2), h - rowH / 2);
        box = boxOf(m.y);
      }
      placed.push(box);
    }
    setMarkers(out);
  };

  // fitContent() ignores rightOffset; fit via logical range with a right margin.
  const fitWithMargin = () => {
    const ts = chartRef.current?.timeScale();
    const n = pricesRef.current.length;
    if (!ts || !n) return;
    ts.setVisibleLogicalRange({ from: 0, to: n - 1 + Math.round(n * 0.025) });
  };

  useEffect(() => {
    const chart = createChart(containerRef.current, {
      layout: { background: { color: '#131722' }, textColor: '#d1d4dc', fontSize: 14 },
      grid: { vertLines: { color: '#1e222d' }, horzLines: { color: '#1e222d' } },
      timeScale: { borderColor: '#2a2e39', rightOffset: 120 },
      rightPriceScale: { borderColor: '#2a2e39' },
    });
    const series = chart.addCandlestickSeries({
      upColor: '#22ab94',
      downColor: '#f7525f',
      wickUpColor: '#22ab94',
      wickDownColor: '#f7525f',
      borderVisible: false,
    });

    // Scale circle size with zoom: big at 6M, compact at Max.
    const applyZoomTier = () => {
      const range = chart.timeScale().getVisibleRange();
      if (!range) return;
      const days = (new Date(range.to) - new Date(range.from)) / 864e5;
      const tier = days <= 400 ? [13, 12] : days <= 1600 ? [11, 10] : days <= 4000 ? [9, 8] : [8, 6];
      if (String(tier) === String(zoomTierRef.current)) return;
      zoomTierRef.current = tier;
      updateMarkers();
    };
    chart.timeScale().subscribeVisibleTimeRangeChange(applyZoomTier);

    // Reposition overlay markers on pan/zoom; rAF lets the price scale settle.
    chart.timeScale().subscribeVisibleLogicalRangeChange(() => {
      requestAnimationFrame(updateMarkers);
    });

    // Click outside a marker dismisses a pinned quote.
    chart.subscribeClick(() => setPinned(null));

    const resize = new ResizeObserver(([entry]) => {
      chart.applyOptions({
        width: entry.contentRect.width,
        height: entry.contentRect.height,
      });
    });
    resize.observe(containerRef.current);

    chartRef.current = chart;
    seriesRef.current = series;
    return () => {
      resize.disconnect();
      chart.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    series.setData(
      prices.map((p) => ({
        time: p.date, open: p.open, high: p.high, low: p.low, close: p.close,
      })),
    );
    // Snap prediction dates to the nearest trading day: markers and
    // hit-testing break on dates with no bar (weekends/holidays).
    const dates = prices.map((b) => b.date);
    const snapped = dates.length
      ? predictions
          .map((p) => ({ ...p, barDate: snapDate(dates, p.date) }))
          .sort((a, b) => a.barDate.localeCompare(b.barDate)) // setMarkers requires time order
      : [];
    snappedRef.current = snapped;
    barsByDateRef.current = new Map(prices.map((b) => [b.date, b]));
    fitWithMargin();
    requestAnimationFrame(updateMarkers);
  }, [prices, predictions]);

  // Deep link: zoom to focusDate and open its prediction tooltip.
  useEffect(() => {
    if (!focusDate || !prices.length || !chartRef.current) return;
    const dates = prices.map((b) => b.date);
    const barDate = snapDate(dates, focusDate);
    const preds = snappedRef.current.filter((p) => p.barDate === barDate);
    const to = new Date(barDate);
    const from = new Date(barDate);
    from.setFullYear(from.getFullYear() - 1);
    to.setFullYear(to.getFullYear() + 1);
    chartRef.current.timeScale().setVisibleRange({
      from: from.toISOString().slice(0, 10),
      to: to.toISOString().slice(0, 10),
    });
    if (!preds.length) return;
    const x = chartRef.current.timeScale().timeToCoordinate(barDate);
    const bar = prices.find((b) => b.date === barDate);
    const above = preds[0].sentiment === 'bear';
    const price = bar ? (above ? bar.high : bar.low) : null;
    const y = price != null ? seriesRef.current.priceToCoordinate(price) : null;
    if (x != null) {
      setPinned({
        key: preds.length === 1 ? String(preds[0].id) : barDate,
        x, y: y ?? 100, above, preds,
      });
    }
  }, [focusDate, prices]);

  const shown = pinned;
  // Keep the tooltip on-chart: flip it above the marker when there is more
  // room above than below, and cap its height as a backstop.
  const chartH = containerRef.current?.clientHeight ?? 500;
  const roomAbove = shown ? shown.y - 24 : 0;
  const roomBelow = shown ? chartH - shown.y - 24 : 0;
  const ttAbove = shown && (shown.above || (roomBelow < 220 && roomAbove > roomBelow));

  const RANGES = [['6M', 6], ['1Y', 12], ['3Y', 36], ['5Y', 60], ['10Y', 120], ['Max', null]];
  const setRange = (months) => {
    const ts = chartRef.current?.timeScale();
    if (!ts) return;
    if (months == null) { fitWithMargin(); return; }
    const last = pricesRef.current[pricesRef.current.length - 1]?.date;
    if (!last) return;
    const from = new Date(last);
    from.setMonth(from.getMonth() - months);
    const fromStr = from.toISOString().slice(0, 10);
    const rows = pricesRef.current;
    const fromIdx = rows.findIndex((r) => r.date >= fromStr);
    const toIdx = rows.length - 1 + Math.round((rows.length - 1 - (fromIdx < 0 ? 0 : fromIdx)) * 0.1);
    ts.setVisibleLogicalRange({ from: fromIdx < 0 ? 0 : fromIdx, to: toIdx });
  };

  const syncCrosshair = (e, fallbackDate) => {
    const chart = chartRef.current;
    const series = seriesRef.current;
    const el = containerRef.current;
    if (!chart || !series || !el) return;
    const rect = el.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    const price = series.coordinateToPrice(y);
    const time = chart.timeScale().coordinateToTime(x) ?? fallbackDate;
    if (price != null && time != null) {
      chart.setCrosshairPosition(price, time, series);
    }
  };

  return (
    <div ref={containerRef} className="chart-wrap">
      <div className="range-bar">
        {RANGES.map(([label, months]) => (
          <button key={label} onClick={() => setRange(months)}>{label}</button>
        ))}
      </div>
      {markers.map((m) => (
        <button
          key={m.id}
          className={`marker-dot${pinned?.key === String(m.id) ? ' pinned' : ''}`}
          style={{ left: m.x - m.r, top: m.y, fontSize: m.fontSize }}
          title={`${m.p.commentator} · ${m.p.date} — click for quote`}
          onMouseEnter={(e) => syncCrosshair(e, m.p.barDate)}
          onMouseMove={(e) => syncCrosshair(e, m.p.barDate)}
          onMouseLeave={(e) => {
            if (!containerRef.current?.contains(e.relatedTarget)) {
              chartRef.current?.clearCrosshairPosition();
            }
          }}
          onClick={(e) => {
            e.stopPropagation();
            const key = String(m.id);
            setPinned((cur) => (cur?.key === key ? null
              : { key, x: m.x, y: m.y, above: m.above, preds: [m.p] }));
          }}
        >
          <span
            className="dot"
            style={{
              width: m.r * 2, height: m.r * 2, fontSize: m.fontSize,
              background: colorOf(m.p), color: badgeTextOf(m.p),
            }}
          >
            {m.p.score != null ? Math.round(m.p.score) : '·'}
          </span>
          <span className="marker-label">{m.p.commentator}</span>
        </button>
      ))}
      {shown && (
        <div
          className={`chart-tooltip${ttAbove ? ' above' : ''}`}
          style={{
            left: Math.max(8, Math.min(shown.x + 14, (containerRef.current?.clientWidth ?? 700) - 350)),
            top: ttAbove ? undefined : shown.y + 24,
            bottom: ttAbove ? chartH - shown.y + 24 : undefined,
            maxHeight: (ttAbove ? roomAbove : roomBelow) - 12,
            overflowY: 'auto',
          }}
        >
          <button
            className="tt-close"
            title="Dismiss"
            onClick={() => setPinned(null)}
          >
            ✕
          </button>
          {shown.preds.map((p, i) => (
            <div key={p.id} className={i > 0 ? 'tt-sep' : undefined}>
              <div>
                <span className="badge" style={{ background: colorOf(p), color: badgeTextOf(p) }}>
                  {p.sentiment}
                </span>{' '}
                <strong>{p.commentator}</strong>{' '}
                <span className="meta">{p.date}</span>{' '}
                {p.score != null && (
                  <span className="score-chip" style={scoreStyle(p)} title={scoreTitle(p)}>
                    {Math.round(p.score)}{p.status === 'pending' ? '…' : ''}
                  </span>
                )}{' '}
                <a
                  href={`?asset=${symbol}&date=${p.date}`}
                  title="Copy link to this prediction"
                  onClick={(e) => {
                    e.preventDefault();
                    navigator.clipboard.writeText(
                      `${window.location.origin}${window.location.pathname}?asset=${symbol}&date=${p.date}`,
                    );
                  }}
                >
                  🔗
                </a>
              </div>
              <div className="quote">{p.quote_text}</div>
              <div className="meta">
                {p.target_price != null && <>Target: {p.target_price} · </>}
                {p.horizon_text && (
                  <>Horizon: {p.horizon_text}
                    {p.horizon_end ? ` (→ ${p.horizon_fuzzy ? '≈' : ''}${p.horizon_end})` : ''} · </>
                )}
                {p.deleted ? (
                  <span>(deleted — archived copy)</span>
                ) : (
                  <a href={p.source_url} target="_blank" rel="noreferrer">
                    {p.source_type === 'youtube' ? '▶ Watch original on YouTube' : `View original (${p.source_type})`}
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

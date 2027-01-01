import { useEffect, useMemo, useState } from 'react';
import Chart from './Chart.jsx';
import FeedbackModal from './FeedbackModal.jsx';
import SubmitPredictionModal from './SubmitPredictionModal.jsx';

export default function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [symbol, setSymbol] = useState('');
  const [sentiments, setSentiments] = useState(new Set(['bull', 'bear', 'neutral']));
  const [commentators, setCommentators] = useState(new Set());
  const [panelOpen, setPanelOpen] = useState(true);
  const [focusDate, setFocusDate] = useState(null);
  const [popupCommentator, setPopupCommentator] = useState(null);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [priceCache, setPriceCache] = useState({}); // symbol -> rows

  useEffect(() => {
    if (!symbol || priceCache[symbol]) return;
    fetch(`prices/${symbol}.json`)
      .then((r) => {
        if (!r.ok) throw new Error(`prices/${symbol}.json: HTTP ${r.status}`);
        return r.json();
      })
      .then((rows) => setPriceCache((c) => ({ ...c, [symbol]: rows })))
      .catch(setError);
  }, [symbol, priceCache]);

  useEffect(() => {
    fetch('data.json')
      .then((r) => {
        if (!r.ok) throw new Error(`data.json: HTTP ${r.status}`);
        return r.json();
      })
      .then((d) => {
        setData(d);
        const params = new URLSearchParams(window.location.search);
        const urlAsset = params.get('asset');
        const validAsset = d.assets.find((a) => a.symbol === urlAsset);
        const withPreds = d.assets.find((a) => d.predictions.some((p) => p.asset_symbol === a.symbol));
        setSymbol(validAsset?.symbol ?? withPreds?.symbol ?? d.assets[0]?.symbol ?? '');
        const urlDate = params.get('date');
        if (urlAsset && urlDate) setFocusDate(urlDate);
        setCommentators(new Set(d.commentators.map((c) => c.name)));
      })
      .catch(setError);
  }, []);

  const predictions = useMemo(() => {
    if (!data) return [];
    return data.predictions.filter(
      (p) =>
        p.asset_symbol === symbol &&
        sentiments.has(p.sentiment) &&
        commentators.has(p.commentator),
    );
  }, [data, symbol, sentiments, commentators]);

  // Per-commentator stats for the selected asset: mean of final scores,
  // plus pending count.
  const stats = useMemo(() => {
    if (!data) return {};
    const by = {};
    for (const p of data.predictions) {
      if (p.asset_symbol !== symbol || p.score == null) continue;
      const e = (by[p.commentator] ??= { scored: [], pending: 0 });
      p.status === 'pending' ? e.pending++ : e.scored.push(p.score);
    }
    const out = {};
    for (const [k, v] of Object.entries(by)) {
      out[k] = {
        avg: v.scored.length ? v.scored.reduce((a, b) => a + b, 0) / v.scored.length : null,
        n: v.scored.length,
        pending: v.pending,
      };
    }
    return out;
  }, [data, symbol]);

  const scoreColor = (s) => (s == null ? '#4b5563' : s < 40 ? '#f87171' : s <= 70 ? '#fde047' : '#4ade80');

  if (error) return <div className="error">Failed to load data: {error.message}</div>;
  if (!data) return <div className="loading">Loading…</div>;

  const toggle = (set, setter, value) => {
    const next = new Set(set);
    next.has(value) ? next.delete(value) : next.add(value);
    setter(next);
  };

  const handleAssetChange = (sym) => {
    setSymbol(sym);
    setFocusDate(null);
    const url = new URL(window.location);
    url.searchParams.set('asset', sym);
    url.searchParams.delete('date');
    window.history.replaceState(null, '', url);
  };

  return (
    <div className="app">
      <header>
        <h1>MacroScoreboard</h1>
        <div className="header-actions">
          <button className="submit-pred-btn" onClick={() => setSubmitOpen(true)}>Submit Prediction</button>
          <button className="feedback-btn" onClick={() => setFeedbackOpen(true)}>Feedback</button>
        </div>
      </header>
      <div className="toolbar">
        <label>
          Asset{' '}
          <select value={symbol} onChange={(e) => handleAssetChange(e.target.value)}>
            {data.assets.map((a) => (
              <option key={a.symbol} value={a.symbol}>{a.symbol} — {a.name}</option>
            ))}
          </select>
        </label>
        {['bull', 'bear', 'neutral'].map((s) => (
          <label key={s}>
            <input
              type="checkbox"
              checked={sentiments.has(s)}
              onChange={() => toggle(sentiments, setSentiments, s)}
            />
            {s}
          </label>
        ))}
      </div>
      <div className="main">
        <button
          className="panel-tab"
          onClick={() => setPanelOpen(!panelOpen)}
          title={panelOpen ? 'Hide commentators' : 'Show commentators'}
        >
          {panelOpen ? '◀' : '▶'}
        </button>
        {panelOpen && (
          <aside className="analyst-panel">
            <div className="analyst-header">
              <span>Commentators · {symbol}</span>
              <span>
                <button onClick={() => setCommentators(new Set(data.commentators.map((c) => c.name)))}>all</button>
                <button onClick={() => setCommentators(new Set())}>none</button>
              </span>
            </div>
            {data.commentators.map((c) => (
              <label key={c.id} className="analyst-row">
                <input
                  type="checkbox"
                  checked={commentators.has(c.name)}
                  onChange={() => toggle(commentators, setCommentators, c.name)}
                />
                <span
                  className="analyst-name"
                  title="Show their predictions by asset"
                  onClick={(e) => { e.preventDefault(); setPopupCommentator(c.name); }}
                >
                  {c.name}
                  {stats[c.name]?.avg != null && (
                    <span style={{ color: scoreColor(stats[c.name].avg), fontWeight: 700 }}>
                      {' '}{Math.round(stats[c.name].avg)}
                    </span>
                  )}
                  <span className="meta">
                    {' '}n={stats[c.name]?.n ?? 0}
                    {stats[c.name]?.pending ? ` +${stats[c.name].pending}⏳` : ''}
                  </span>
                </span>
              </label>
            ))}
          </aside>
        )}
        <Chart prices={priceCache[symbol] ?? []} predictions={predictions} symbol={symbol} focusDate={focusDate} />
      </div>
      {popupCommentator && (
        <div className="modal-overlay" onClick={() => setPopupCommentator(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <strong>{popupCommentator}</strong>
              <button className="close-btn" onClick={() => setPopupCommentator(null)}>×</button>
            </div>
            {data.assets
              .map((a) => {
                const preds = data.predictions.filter(
                  (p) => p.commentator === popupCommentator && p.asset_symbol === a.symbol,
                );
                if (!preds.length) return null;
                const latest = preds.reduce((m, p) => (p.date > m ? p.date : m), '');
                const sc = preds.filter((p) => p.score != null && p.status !== 'pending');
                const avg = sc.length ? sc.reduce((m, p) => m + p.score, 0) / sc.length : null;
                const pend = preds.length - sc.length;
                return (
                  <button
                    key={a.symbol}
                    className="modal-asset"
                    onClick={() => {
                      handleAssetChange(a.symbol);
                      setFocusDate(latest);
                      setPopupCommentator(null);
                    }}
                  >
                    <strong>{a.symbol}</strong> — {a.name}
                    {avg != null && (
                      <span style={{ color: scoreColor(avg), fontWeight: 700 }}> {Math.round(avg)}</span>
                    )}
                    <span className="meta">
                      {' '}{preds.length} prediction{preds.length > 1 ? 's' : ''}
                      {pend ? ` (${pend} pending)` : ''} · latest {latest}
                    </span>
                  </button>
                );
              })}
          </div>
        </div>
      )}
      {feedbackOpen && <FeedbackModal onClose={() => setFeedbackOpen(false)} />}
      {submitOpen && (
        <SubmitPredictionModal
          onClose={() => setSubmitOpen(false)}
          assets={data.assets}
          commentators={data.commentators}
          defaultAsset={symbol}
        />
      )}
    </div>
  );
}

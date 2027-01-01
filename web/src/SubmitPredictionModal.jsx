import { useState } from 'react';

// Set via VITE_SUBMIT_ENDPOINT at build time, or default to the deployed Cloudflare Worker.
const SUBMIT_ENDPOINT = import.meta.env.VITE_SUBMIT_ENDPOINT || 'https://macroscoreboard-submit.vsampath.workers.dev';

export default function SubmitPredictionModal({ onClose, assets, commentators, defaultAsset }) {
  const [quote, setQuote] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [commentator, setCommentator] = useState('');
  const [newCommentatorInfo, setNewCommentatorInfo] = useState('');
  const [asset, setAsset] = useState(defaultAsset || '');
  const [notes, setNotes] = useState('');
  const [website, setWebsite] = useState(''); // honeypot
  const [state, setState] = useState('idle'); // idle | sending | sent | error
  const [errorMsg, setErrorMsg] = useState('');

  const trimmedCommentator = commentator.trim();
  const isNewCommentator =
    trimmedCommentator.length > 0 &&
    !commentators.some((c) => c.name.toLowerCase() === trimmedCommentator.toLowerCase());

  const submit = async (e) => {
    e.preventDefault();
    if (!SUBMIT_ENDPOINT) {
      setErrorMsg('Submission endpoint is not configured yet (see worker/README.md).');
      setState('error');
      return;
    }
    setState('sending');
    setErrorMsg('');
    const combinedNotes = [
      isNewCommentator && newCommentatorInfo.trim()
        ? `New commentator info: ${newCommentatorInfo.trim()}`
        : '',
      notes.trim(),
    ]
      .filter(Boolean)
      .join(' | ');
    try {
      const r = await fetch(SUBMIT_ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          quote,
          source_url: sourceUrl,
          commentator,
          asset,
          notes: combinedNotes,
          website,
        }),
      });
      if (r.ok) {
        setState('sent');
      } else {
        const err = await r.json().catch(() => ({}));
        setErrorMsg(err.error || 'Submission failed — please try again.');
        setState('error');
      }
    } catch {
      setErrorMsg('Network error — please try again.');
      setState('error');
    }
  };

  const reset = () => {
    setQuote('');
    setSourceUrl('');
    setCommentator('');
    setNewCommentatorInfo('');
    setNotes('');
    setErrorMsg('');
    setState('idle');
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <strong>Submit a Prediction</strong>
          <button className="close-btn" onClick={onClose}>×</button>
        </div>
        {state === 'sent' ? (
          <div className="submit-success">
            <p>Thanks — queued for weekly review and scoring.</p>
            <button type="button" className="submit-btn" onClick={reset}>
              Submit another
            </button>
          </div>
        ) : (
          <form onSubmit={submit} className="feedback-form">
            <label>
              Quote
              <textarea
                required
                rows={4}
                value={quote}
                onChange={(e) => setQuote(e.target.value)}
                placeholder="Paste the exact prediction quote…"
              />
            </label>
            <label>
              Source link (X, YouTube, article, etc.)
              <input
                type="url"
                required
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
                placeholder="https://x.com/... or https://youtube.com/..."
              />
            </label>
            <label>
              Commentator (pick existing or type a new name)
              <input
                type="text"
                list="commentator-list"
                value={commentator}
                onChange={(e) => setCommentator(e.target.value)}
                placeholder="e.g. Peter Schiff or any new commentator"
              />
              <datalist id="commentator-list">
                {commentators.map((c) => (
                  <option key={c.id} value={c.name} />
                ))}
              </datalist>
            </label>
            {isNewCommentator && (
              <label>
                New commentator handle / affiliation (optional)
                <input
                  type="text"
                  value={newCommentatorInfo}
                  onChange={(e) => setNewCommentatorInfo(e.target.value)}
                  placeholder="e.g. @handle, Firm"
                />
              </label>
            )}
            <label>
              Asset (optional)
              <select value={asset} onChange={(e) => setAsset(e.target.value)}>
                <option value="">Auto-detect / other</option>
                {assets.map((a) => (
                  <option key={a.symbol} value={a.symbol}>{a.symbol} — {a.name}</option>
                ))}
              </select>
            </label>
            <label>
              Notes / timestamp (optional)
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="e.g. 14:32 in YouTube video"
              />
            </label>
            <input
              type="text"
              name="website"
              tabIndex={-1}
              autoComplete="off"
              className="hp-field"
              value={website}
              onChange={(e) => setWebsite(e.target.value)}
            />
            {state === 'error' && <p className="error-inline">{errorMsg}</p>}
            <button type="submit" className="submit-btn" disabled={state === 'sending'}>
              {state === 'sending' ? 'Submitting…' : 'Submit Prediction'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

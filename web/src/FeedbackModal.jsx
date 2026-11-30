import { useState } from 'react';

// Create a free form at https://formspree.io and paste your endpoint ID here.
const FORMSPREE_ENDPOINT = 'https://formspree.io/f/xbgoevjg';

export default function FeedbackModal({ onClose }) {
  const [type, setType] = useState('general');
  const [message, setMessage] = useState('');
  const [email, setEmail] = useState('');
  const [state, setState] = useState('idle'); // idle | sending | sent | error

  const submit = async (e) => {
    e.preventDefault();
    setState('sending');
    try {
      const r = await fetch(FORMSPREE_ENDPOINT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ type, message, email, page: window.location.href }),
      });
      setState(r.ok ? 'sent' : 'error');
    } catch {
      setState('error');
    }
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <strong>Feedback</strong>
          <button className="close-btn" onClick={onClose}>×</button>
        </div>
        {state === 'sent' ? (
          <p>Thanks — received. We read every one.</p>
        ) : (
          <form onSubmit={submit} className="feedback-form">
            <label>
              Type
              <select value={type} onChange={(e) => setType(e.target.value)}>
                <option value="general">General feedback</option>
                <option value="correction">Correction (a quote/score is wrong)</option>
                <option value="takedown">Takedown request</option>
                <option value="suggest">Suggest a prediction to add</option>
              </select>
            </label>
            <label>
              Message
              <textarea
                required
                rows={5}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                placeholder="What should we know?"
              />
            </label>
            <label>
              Email (optional — only if you want a reply)
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            {state === 'error' && <p className="error">Send failed — please try again.</p>}
            <button type="submit" className="submit-btn" disabled={state === 'sending'}>
              {state === 'sending' ? 'Sending…' : 'Send'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

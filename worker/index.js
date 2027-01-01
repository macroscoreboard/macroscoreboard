const REPO = 'macroscoreboard/macroscoreboard';
const LABEL = 'prediction-submission';
const ALLOWED_ORIGINS = new Set([
  'https://macroscoreboard.com',
  'https://www.macroscoreboard.com',
  'http://localhost:5173',
  'http://127.0.0.1:5173',
]);

function corsHeaders(origin) {
  const allow = origin && ALLOWED_ORIGINS.has(origin) ? origin : 'https://macroscoreboard.com';
  return {
    'Access-Control-Allow-Origin': allow,
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type',
    'Vary': 'Origin',
  };
}

function jsonResponse(body, status, origin) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...corsHeaders(origin) },
  });
}

function clean(value, maxLen) {
  return typeof value === 'string' ? value.trim().slice(0, maxLen) : '';
}

function isValidHttpUrl(str) {
  try {
    const u = new URL(str);
    return u.protocol === 'http:' || u.protocol === 'https:';
  } catch {
    return false;
  }
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get('Origin');

    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: corsHeaders(origin) });
    }
    if (request.method !== 'POST') {
      return jsonResponse({ error: 'Method not allowed' }, 405, origin);
    }

    let data;
    try {
      data = await request.json();
    } catch {
      return jsonResponse({ error: 'Invalid JSON body' }, 400, origin);
    }

    // Honeypot field: silently accept bot submissions without creating an issue.
    if (clean(data.website, 200)) {
      return jsonResponse({ ok: true }, 200, origin);
    }

    const quote = clean(data.quote, 4000);
    const source_url = clean(data.source_url, 1000);
    const commentator = clean(data.commentator, 120);
    const asset = clean(data.asset, 32);
    const notes = clean(data.notes, 1000);

    if (!quote) {
      return jsonResponse({ error: 'Quote is required' }, 400, origin);
    }
    if (!source_url || !isValidHttpUrl(source_url)) {
      return jsonResponse({ error: 'A valid http(s) source URL is required' }, 400, origin);
    }
    if (!env.GITHUB_TOKEN) {
      return jsonResponse({ error: 'Server missing GITHUB_TOKEN secret' }, 500, origin);
    }

    const payload = {
      quote,
      source_url,
      commentator: commentator || null,
      asset: asset || null,
      notes: notes || null,
      submitted_at: new Date().toISOString(),
    };

    const titlePrefix = [commentator, asset].filter(Boolean).join(' · ');
    const snippet = quote.replace(/\s+/g, ' ').slice(0, 72);
    const title = titlePrefix
      ? `Submission: ${titlePrefix} — ${snippet}`
      : `Submission: ${snippet}`;

    const body = [
      '**Quote:**',
      ...quote.split('\n').map((line) => `> ${line}`),
      '',
      `**Source:** ${source_url}`,
      commentator ? `**Commentator:** ${commentator}` : null,
      asset ? `**Asset:** ${asset}` : null,
      notes ? `**Notes:** ${notes}` : null,
      '',
      '```json',
      JSON.stringify(payload, null, 2),
      '```',
    ].filter((line) => line !== null).join('\n');

    const ghResp = await fetch(`https://api.github.com/repos/${REPO}/issues`, {
      method: 'POST',
      headers: {
        'Authorization': `Bearer ${env.GITHUB_TOKEN}`,
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'macroscoreboard-submit-worker',
        'Content-Type': 'application/json',
        'X-GitHub-Api-Version': '2022-11-28',
      },
      body: JSON.stringify({ title, body, labels: [LABEL] }),
    });

    if (!ghResp.ok) {
      const text = await ghResp.text();
      return jsonResponse({ error: 'GitHub API error', detail: text.slice(0, 300) }, 502, origin);
    }

    const issue = await ghResp.json();
    return jsonResponse({ ok: true, issue_number: issue.number, issue_url: issue.html_url }, 201, origin);
  },
};

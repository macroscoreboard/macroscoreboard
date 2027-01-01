# Prediction Submission Worker

Tiny Cloudflare Worker that receives prediction submissions (`quote` + `source_url`) from `macroscoreboard.com` and opens a `prediction-submission` GitHub Issue in `macroscoreboard/macroscoreboard`.

## One-time deploy (~2 minutes)

1. Create a fine-grained GitHub PAT at https://github.com/settings/personal-access-tokens/new
   - Repository access: **Only select repositories** → `macroscoreboard/macroscoreboard`
   - Permissions: **Issues → Read and write** (nothing else needed)
2. Deploy the Worker (free Cloudflare account):
   ```bash
   cd worker
   npx wrangler login
   npx wrangler secret put GITHUB_TOKEN   # paste the fine-grained PAT
   npx wrangler deploy
   ```
3. Copy the printed `https://macroscoreboard-submit.<your-subdomain>.workers.dev` URL into `SUBMIT_ENDPOINT` in `web/src/SubmitPredictionModal.jsx` (or set `VITE_SUBMIT_ENDPOINT` in GitHub Actions build env).

## Weekly review via CLI / LLM

```bash
gh issue list -R macroscoreboard/macroscoreboard --label prediction-submission --state open --json number,title,body,createdAt
```

Each issue body contains a fenced `json` block with `quote`, `source_url`, `commentator`, `asset`, `notes`, and `submitted_at`. After adding accepted entries to `data/predictions.csv`, close the processed issues with `gh issue close <num>`.

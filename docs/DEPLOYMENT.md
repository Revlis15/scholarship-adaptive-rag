# Deployment (ADR-002, $0/month) - STAGING prepared, NOT DEPLOYED

> **Historical, superseded.** ScholarLens runs on Google Cloud Run. Render and Netlify are no longer used, and `render.yaml` was removed after `v1.0.0-beta.4` (the release tags still contain it). For the current release, see [PRODUCT_DEPLOYMENT_RUNBOOK.md](product_final/PRODUCT_DEPLOYMENT_RUNBOOK.md).

ADR-002 (`INFRA_ADR002_ZERO_COST_BETA_20261028`) supersedes ADR-001 for this phase; D604
authorizes preparing and trialling a protected STAGING, not production. **Nothing is deployed
yet:** this machine has no Render or Netlify credentials, so the owner must create the two
free services (steps below). No URL exists until then.

## What runs where

| Part | Host (free) | Code | Notes |
|---|---|---|---|
| API | Render Free web service (Docker) | `Dockerfile`, `render.yaml`, `sarag.app.http` | 0.1 CPU / 512 MB, sleeps after 15 min idle; measured ~70 MB RSS locally with the demo loaded |
| UI + BFF | Netlify Free | `web/` (Next.js 16, next-auth 4) | Google sign-in, invite allowlist, signs per-request assertions |
| Data | in the image | `fixtures/synthetic` | synthetic fixtures only; no upload, no real corpus, no database |
| Models | in process | `HashingTestEmbedder`, `ExtractiveTestLLM` | TEST DOUBLES, labelled in every answer; no weights, no torch, no paid API |
| R3 UI data (proposed, not deployed, owner decision pending) | Netlify, server side, after sign-in | `web/content/hust_r3` | Static HUST manifest metadata, snapshot `HUST-R3-META-2.1.4`; never reaches the API. Decision record: `docs/decisions/R3_METADATA_EXCEPTION.md`. Staging plan: `docs/review/R3_INTEGRATION_HANDOFF.md`. Every Netlify build with this data fails inside `npm run build` until that record approves this exact snapshot; the gate needs Python 3 and the repository's `scripts/` and `docs/decisions/` during the build |

A real embedding / LLM backend later plugs in through `EmbeddingPort` / `LLMPort` (e.g. vectors
precomputed offline per AD2-10, an OpenAI-compatible endpoint via `sarag.adapters.llm`) without
changing the RAG core. It needs a separate owner decision on cost and data (AD2-09, AD2-16).

> Beta.4: the web no longer has `/api/ask`, `SARAG_ALLOWED_EMAILS` or `SARAG_LOCAL_PREVIEW`. The steps
> below describe the original Netlify/Render staging setup and are kept for reference; the current web
> runs with `CHAT_PROVIDER` and `/api/chat` (docs/product_final/PRODUCT_DEPLOYMENT_RUNBOOK.md).

## Security model

1. The browser talks only to the Netlify site. `/api/ask` (BFF) requires a next-auth session
   whose Google account is verified and on `SARAG_ALLOWED_EMAILS`, JSON, at most 4 KB and 1000
   characters, and an `Origin` header exactly equal to the origin of `NEXTAUTH_URL` (https;
   http only on localhost outside production). Behind Netlify the server-side request URL is
   the site's primary URL, not the browser's origin, so it is never used for this check
   (D610); a missing or invalid `NEXTAUTH_URL` fails closed (503). Branch aliases and deploy
   permalinks (`*--<site>.netlify.app`) are therefore refused: testers use the canonical URL.
2. The BFF signs a 60-second HS256 assertion `{iss: sarag-bff, aud: sarag-api, sub: email, iat,
   exp, jti}` with `SARAG_API_ASSERTION_KEY` and forwards only the question.
3. The API verifies algorithm, signature, issuer, audience, lifetime (max 120 s, 30 s skew),
   replay (jti) and its own allowlist `SARAG_TESTERS`; the principal is the assertion subject,
   never a request field. Build, scope and models are server-side. Per-principal rate limit
   (12/min), auth-failure throttle (30/min per client), 4 KB body cap, redacted error envelopes,
   restrictive security headers, no CORS, no OpenAPI/docs, logs without question text or identity.
4. The UI shows `STAGING / SYNTHETIC_ONLY / TEST_DOUBLE / NON_BENCHMARK` on every answer.

## Owner steps (OWNER APPROVAL REQUIRED: account creation and secrets)

1. **Secret.** Generate one assertion key (e.g. `openssl rand -hex 32`). Store it only in the
   Render and Netlify dashboards.
2. **Render (health-only first, STAGING-02).** New > Blueprint from this repository, branch
   `feat/staging-app` (or the reviewed commit). `render.yaml` creates `sarag-api-staging` (Free,
   Docker, `autoDeploy: false`, `SARAG_DEMO_ENABLED=false`). Enter `SARAG_API_ASSERTION_KEY` and
   `SARAG_TESTERS` (invited emails, comma-separated). Deploy, then check
   `https://<service>.onrender.com/healthz` -> `{"status":"ok"}` and the deploy log.
3. **Google OAuth.** Google Cloud console > OAuth client (Web): authorized redirect URI
   `https://<site>.netlify.app/api/auth/callback/google`; consent screen in Testing mode with the
   same ≤10 test users.
4. **Netlify.** Import the repository, base directory `web`, branch as above. The build must run
   `npm run build`, as `web/netlify.toml` sets it: calling `next build` directly skips the metadata
   gate. Do not override the command in the Netlify UI, and do not upload a build made elsewhere.
   These settings are outside what the gate can enforce. Environment
   variables from `web/.env.example` (`NEXTAUTH_URL`, `NEXTAUTH_SECRET`, `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET`, `SARAG_ALLOWED_EMAILS`, `SARAG_API_URL`, `SARAG_API_ASSERTION_KEY`).
   Never set `SARAG_LOCAL_PREVIEW` there (it is ignored on Netlify anyway).
5. **Enable the demo.** Set `SARAG_DEMO_ENABLED=true` on Render and redeploy. Verify with
   `SARAG_API_URL=... SARAG_API_ASSERTION_KEY=... SMOKE_SUBJECT=<invited email>
   node web/scripts/smoke-api.mjs` (401 without assertion, 403 uninvited, cited answer for an
   invited tester, 422 for an identity field), then sign in on the Netlify site.
6. **Limits.** Free tiers only; when a quota is reached the service stops, it is never upgraded
   (AD2-15). Render sleeps when idle: the UI shows "backend waking" and the tester retries.

## Local run (no accounts needed)

```bash
# API (demo mode, throwaway key)
SARAG_DEMO_ENABLED=true SARAG_API_ASSERTION_KEY=<32+ chars> \
SARAG_TESTERS=local-preview@localhost PORT=8765 uv run sarag-api
# UI: local preview skips Google login only under `next dev` off Netlify
cd web && npm ci && SARAG_LOCAL_PREVIEW=1 SARAG_API_URL=http://127.0.0.1:8765 \
SARAG_API_ASSERTION_KEY=<same key> NEXTAUTH_URL=http://localhost:3100 \
NEXTAUTH_SECRET=<random> npx next dev -p 3100
```

Environment variables (names only): API `SARAG_ENV`, `SARAG_DEMO_ENABLED`,
`SARAG_API_ASSERTION_KEY`, `SARAG_TESTERS`, `SARAG_RATE_PER_MINUTE`, `PORT`; UI see
`web/.env.example`. Secrets never go to git.

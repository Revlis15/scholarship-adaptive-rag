# Phase 6B preflight (24/11/2026, UTC)

## OAuth callback log protection

- 06:54:40Z: `_Default` sink exclusion `web-oauth-callback-request-query` added (REST PATCH, updateMask=exclusions). Filter:
  `resource.type="cloud_run_revision" AND resource.labels.service_name="scholarlens-web" AND log_id("run.googleapis.com/requests") AND httpRequest.requestUrl:"/api/auth/callback/"`
- Scope: only Cloud Run request log entries of `scholarlens-web` whose URL contains `/api/auth/callback/`. Other request logs, app logs, audit logs (`_Required`) unchanged. No other sinks exist.
- Marker test 1 (06:54:51Z, 11 s after the PATCH): callback entry still stored (propagation delay).
- Marker test 2 (06:57:20Z), harmless values `code=<MARKER>`, `state=<MARKER>`, owner IAM token:
  - `/api/auth/callback/google?code=…&state=…` → 302, **not stored**.
  - `/api/health?probe=…` (control) → 200, stored (request logging still works).
  - `/api%2Fauth/callback/google?code=…` → 404, stored (encoded path does not match; Google never redirects there, Next.js does not route it).
- Exclusion acts after ingestion: Cloud Logging receives the entry, the `_Default` bucket does not keep it.

## Provider metadata (no generation calls)

- Gemini `gemini-api-key:1`: `GET v1beta/models/gemini-3.1-flash-lite` → 200, version `3.1-flash-lite-05-2026`, generateContent supported, input limit 1,048,576, output limit 65,536.
  - Owning project: not determinable from this account. None of the 4 visible projects (scholarlens-dev, aiguru26, vaulted-copilot-511315-d8, project-82e129a0-…) has `generativelanguage.googleapis.com` enabled; the API Keys API is disabled in scholarlens-dev (not enabled for this check). Free Tier status and RPM/TPM/RPD require owner confirmation from AI Studio.
- OpenAI `openai-api-key:1`: `GET v1/models/gpt-6-luna` → 200 (`owned_by: system`). No `openai-project` header on this endpoint; project, credit and spend limit require owner confirmation from the OpenAI dashboard.

Secret payloads were piped from Secret Manager into curl stdin; never printed, written to disk or passed as command-line arguments.

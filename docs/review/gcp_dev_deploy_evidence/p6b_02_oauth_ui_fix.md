# Phase 6B: OAuth root cause and app-shell fix (24/11/2026, UTC)

## Owner's failed attempts (07:09–07:12Z, revision `scholarlens-web-oauth-6b`)

Cloud Run logs: `GET /api/auth/signin` (NextAuth provider page, linked from the old pending card) → `POST /api/auth/signin/google` 302 → callback (request entry not stored, exclusion working) → app log `[auth] OAUTH_CALLBACK_ERROR` → `/api/auth/error?error=OAuthCallback` → provider page again. Four attempts, same result.

## Root cause (no secret value printed)

Token endpoint probe with a bogus code (`grant_type=authorization_code`, the real client ID, secret piped from Secret Manager into curl stdin):

| Secret version | Content shape (checked by script) | Google token endpoint |
|---|---|---|
| `google-client-secret:1` | whole client JSON (`{"web":{client_id, client_secret, …}}`, 495 bytes); inner `client_id` = ScholarLens Web | whole JSON: `invalid_client`; inner `client_secret` field: `invalid_grant` (client authenticated) |
| `google-client-secret:2` | 72 characters, **equal to the Client ID** | `invalid_client` |
| `google-client-secret:3` (new, 07:25:16Z) | inner `client_secret` of v1 only, 35 chars, `GOCSPX-` prefix, no whitespace; piped, never shown | `invalid_grant` (client authenticated) |

So every real callback failed at the code exchange with `invalid_client`. Not a CSP, CSRF, cookie, NEXTAUTH_URL or redirect URI problem: authorize URL carried client_id, redirect_uri, state, code_challenge(S256); cookies `__Secure-`/`__Host-` HttpOnly Secure SameSite=Lax.

The provider page's broken Google icon is NextAuth's default page loading the logo from `authjs.dev`, which the app CSP (`img-src`) does not allow; the fix removes every link to that page instead of loosening CSP.

## Code change: commit `b66e1d0` on `deploy/gcp-dev-v1.2`

- Publication pending → normal UI from a constants-only empty snapshot (`pendingSnapshot()`); Explore empty state "Dữ liệu chương trình đang được cập nhật"; Chat notice, input disabled; strip text updated.
- All sign-in controls use `signIn("google")`; the Chat "Đăng nhập lại" link (GET `/api/auth/signin/google`) became the same button.
- `?error=AccessDenied` → verified-email message; any other `?error=` → "Đăng nhập Google chưa hoàn tất: bạn đã hủy hoặc Google báo lỗi. Vui lòng thử lại."
- Test `SEC-01: a server that enforces approval publishes nothing…` now expects the shell and checks that no programme, document or cycle ID of the snapshot appears in the HTML.

## Verification

- Clean copy (`git archive` + changes): `tsc` 0; unit 183 pass / 0 fail / 3 skipped; build PASS (deploy gate still reports PENDING, not deployable); e2e 57 pass / 0 fail / 1 skipped.
- Puppeteer (Chrome, `SARAG_REQUIRE_PUBLICATION_APPROVAL=1`), desktop 1366×860 and mobile 390×844: shell + sidebar/bottom nav, Chat notice, Explore empty state, 0 HUST IDs in DOM, click on visible sign-in button → request to `accounts.google.com/o/oauth2`, never `/api/auth/signin`. Only console error: `/favicon.ico` 404 (pre-existing).
- Image built from `git archive b66e1d0`: local container with `K_SERVICE` → shell, 0 IDs, `/api/chat` 503. Pushed `web@sha256:998fde20c75e32e9352f1d6344ca879465ca2d86794d7021c2bfff47ebca0f19`.
- Revision `scholarlens-web-b66e1d0` (digest above, `GOOGLE_CLIENT_SECRET=google-client-secret:3`), 100 % traffic. Rollback kept: `scholarlens-web-oauth-6b`, `scholarlens-web-phase6-f14c961`, `scholarlens-web-00001-8wd`.
- Cloud (anonymous, web open to allUsers): health 200; shell, 0 HUST IDs, no provider-page link; sign-in POST → `accounts.google.com`; guest chat 503 `PROVIDER_NOT_CONFIGURED`; API anonymous 403.

Real login not yet done: OAuth is **not** PASS until the owner completes it.

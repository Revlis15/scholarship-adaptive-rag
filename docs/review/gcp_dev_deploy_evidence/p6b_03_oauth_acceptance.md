# Phase 6B: OAuth acceptance (24/11/2026, UTC)

Owner signed in with a Google test account on revision `scholarlens-web-b66e1d0` (`google-client-secret:3`) and reported success.

## Cloud SQL (job `scholarlens-db-check`, execution `scholarlens-db-check-9fdmh`, read-only transaction, [script](oauth_account_check.py))

Counts and timestamps only; no email, name, Google subject or avatar printed.

| Check | Result |
|---|---|
| `users` rows | 1 |
| distinct `google_sub` / distinct email | 1 / 1 |
| emails with more than one row | 0 (sign-in again reused the row: `created_at` 07:29:07, `updated_at` 07:33:41 after sign-out and sign-in) |
| email not lower case / avatar not `https://lh3.googleusercontent.com/` | 0 / 0 |
| saved programmes / chat threads of the account | 0 / 0 |
| open chat reservations / held global slots | 0 / 0 |

Role: no admin. The service has no `SARAG_ADMIN_PREVIEW_EMAILS`, so `isAdminPreview` is false for every account; admin is never stored in the database. Session is the encrypted JWT cookie (`session.strategy = "jwt"`), re-checked against `users` by `currentViewer()`.

## Logs (`scholarlens-web`, from 07:26Z)

- 07:29:01 `POST /api/auth/signin/google` (first sign-in) → callback → account created 07:29:07.
- 07:33:36 `POST /api/auth/signout` 200; 07:33:38 `POST /api/auth/signin/google` (second sign-in) → account refreshed 07:33:41.
- No `GET /api/auth/signin` (provider page), no `[auth]` error line, no ERROR entry.
- Stored entries with `/api/auth/callback/` in the URL since the exclusion took effect: 0.
- Stored entries matching `4/0A`, `code_verifier`, `GOCSPX`, `id_token` or `access_token` since 07:26Z: 0.

## Secret versions and rollback

Secret references before the change: `scholarlens-web-b66e1d0` → `google-client-secret:3`; `scholarlens-web-oauth-6b` → `:2` (the wrong value, OAuth broken); `scholarlens-web-phase6-f14c961`, `scholarlens-web-00001-8wd` → none; no job references `google-client-secret`.

- Deleted revision `scholarlens-web-oauth-6b` (0 % traffic, only revision depending on v2, not a usable rollback target).
- Disabled `google-client-secret` versions 1 (whole client JSON) and 2 (Client ID). Version 3 enabled.
- Remaining rollback revisions: `scholarlens-web-phase6-f14c961`, `scholarlens-web-00001-8wd` (no OAuth secret).

## Access

`allUsers` `roles/run.invoker` on `scholarlens-web` removed at 07:37:28Z (open since 07:05:27Z). API stayed private throughout (anonymous 403).

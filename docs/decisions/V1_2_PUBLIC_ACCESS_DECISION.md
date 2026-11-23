# V1.2 — Public access, optional Google login and Gemini chat

- Date recorded: 2026-11-06
- Source of the decision: the owner's brief "CLAUDE CODE — SCHOLARLENS V1.2: PUBLIC ACCESS, OPTIONAL GOOGLE LOGIN & GEMINI CHAT" (2026-11-06).
- Baseline: UI/UX v1.1, commit `59cc2af9c08e4cd7f4b5647676682fc077b49ace`.
- Status: **owner product decision recorded; implementation rules below are the implementer's proposal, pending independent security review and owner confirmation.**
- Publication scope (V12-SEC-01, security corrective pass, 2026-11-15): **`PENDING_OWNER_PUBLICATION_APPROVAL`**. No set of records or fields is approved for anonymous visitors. The deployment gate stays closed until the owner approves the publication manifest. This file does not change any earlier record. `UI_V1_1_OWNER_ACCEPTANCE.md` and `R3_METADATA_EXCEPTION.md` stay as they are. They describe v1.1 and R3, and this decision supersedes their access model from v1.2 on.

## Decision (owner, from the brief)

> ScholarLens trở thành ứng dụng public-first. Người dùng được khám phá học bổng và trò chuyện AI mà không cần đăng nhập. Google Login chỉ là tùy chọn để lưu và đồng bộ dữ liệu cá nhân. Trong giai đoạn chưa hoàn thiện Adaptive RAG, chatbot tạm thời sử dụng Gemini API.

Product scope stays the same: an AI assistant for HUST students looking up international scholarships and exchange programmes, in all countries (not only the UK).

## Access model

| Role | How it is established | What it gets |
|---|---|---|
| Guest | No session | Chat AI (Gemini), Explore, search, filters, Detail, and the public projection of the metadata. Conversations stay in the open page only. |
| User | Google sign-in. The email must be verified. The server keeps a row in `users`, and every request re-reads it. | Everything a guest gets, plus saved programmes, stored chat history, deleting history, signing out, and deleting the account with all its data. |
| Admin | A signed-in user whose email is on `SARAG_ADMIN_PREVIEW_EMAILS`, checked on the server | The admin projection and the read-only admin shell, unchanged from R3. |

- **The invite list no longer gates the site.** `SARAG_ALLOWED_EMAILS` now gates only the R3 synthetic backend (`/api/ask`). That route and its `{query}` contract are unchanged.
- **The admin list is kept**, and it is still enforced on the server only.
- **Admin rights are not inherited from the invite list.** An ordinary account cannot become admin.
- **Google scopes:** `openid email profile` only. No Gmail, Contacts or Drive scope is requested.

## Public metadata projection

> The first version of this section (links: `ADMITTED` + `VERIFIED`, everything else of the learner snapshot public) was found insufficient by the independent review (V12-SEC-01): admission and link verification do not grant publication. It is replaced by the publication manifest below.

Three separate states, none of which implies another:

| State | Where | Meaning |
|---|---|---|
| `ADMITTED` | `data.json` `adm` | The source entered the data process. Unchanged. |
| `VERIFIED` | `url-policy.json` link audit | The link was checked. Unchanged. |
| Publication | `web/publication/PUBLICATION_MANIFEST.json` | Which programmes, cycles and source records, and which of their fields, anonymous visitors may receive. |

**Rules in code** (`lib/r3/publication.mjs`, `lib/r3/snapshot.ts`, `scripts/check-r3-metadata.mjs`):
- Fail-closed whitelist. A record that is not listed is absent. A field that is not listed is `null`. Sections the manifest cannot list (conflict issues, coverage rows that are not published cycles, the admin overlay) are never public.
- **The manifest is bound to one snapshot.** `snapshotVersion` and `snapshotSha256` must equal `SNAPSHOT_MANIFEST.json`; any mismatch fails the build and stops the server from serving public data.
- **A manifest can never list a `PENDING` or `REJECTED` record.** Admission is not changed to make one listable.
- **A link is public only when all three hold:**
  1. the `url` field is listed;
  2. the source is `ADMITTED`;
  3. its link audit is `VERIFIED`. Links the URL policy marks `WITHHOLD` are already `null`.
- **Pointers and AI context use only published records.**
  - N-pointers, checklist items and policy references to an unpublished source are dropped.
  - Programme counts are recomputed over published sources.
  - The Gemini programme context is built from the same projection.
- **Approval is enforced at deployment.** A deploy build (Netlify signals) refuses a manifest whose status is not `OWNER_APPROVED` with `approvedBy`, `approvedOn` and `decisionSource`. A deployed server refuses to serve public data from such a manifest. A deployed server is one with `SITE_ID`, `NETLIFY`, `CONTEXT` or `K_SERVICE` set, or with `SARAG_REQUIRE_PUBLICATION_APPROVAL=1`.
- **What hash, query or role can select.** The admin projection is only ever chosen on the server from the session account and `SARAG_ADMIN_PREVIEW_EMAILS`.

**Current manifest: `HUST-R3-PUBLIC-PROPOSAL-1`, status `PENDING_OWNER_PUBLICATION_APPROVAL`.** It is the implementer's proposal, generated by `scripts/propose-publication.mjs` and checked byte-for-byte against that script:

| Part | Proposed |
|---|---|
| Programmes | All 22 |
| Cycles | All 24 |
| Source records | The 60 `ADMITTED` records |
| Withheld records | The 10 `PENDING` and 1 `REJECTED`: `HUST-005`, `HUST-006`, `HUST-026`, `DOC-002`, `DOC-004`, `DOC-010`, `DOC-017`, `DOC-020`, `DOC-023`, `DOC-024`, `DOC-025` |
| Programme fields | `id`, `name`, `country`, `level`, `type`, `mono`, `cycles`, `nHust`, `nReg`, `nPartner` (counts recomputed over published sources) |
| Cycle fields | `id`, `pid`, `label`, `kind`, `pub` |
| Source fields | `id`, `pid`, `title`, `issuer`, `type`, `cycle`, `pub`, `eff`, `fmt`, `pages`, `adm` (always `ADMITTED` here), `tier`, `url` |
| Source fields withheld | `ver` (content-verification code), `sha` (file hash), `linkAudit` (audit metadata) |
| Overlay fields | `defaultSource`, the learner strip text, policy and eligibility notes, conflict-resolved note, checklist overrides (filtered to published sources) |
| Links | 50 public links |

**The owner may approve, narrow or widen this list.** Approval means editing the manifest in a reviewed change: set `status` to `OWNER_APPROVED` and fill `approvedBy`, `approvedOn` and `decisionSource`. Publishing a `PENDING` or `REJECTED` record would need a separate owner decision and a code change; the current gate refuses it.

**Unchanged:** the snapshot `HUST-R3-META-2.1.4` and its digest `ec2f2f99…62fe`, `data.json`, `url-policy.json`, the corpus, Gold and QREL. The admin projection is unchanged and is only served to a server-authorised admin.

## Chat

- The Chat UI runs one of two modes, chosen by `CHAT_PROVIDER` on the server:
  - **Provider chat** (`CHAT_PROVIDER=gemini`): requests go to `/api/chat`.
  - **R3 backend** (otherwise): requests go to `/api/ask`, as before.
- **GeminiDirect** uses the official `@google/genai` SDK on the server only. The key lives in `GEMINI_API_KEY`, never under `NEXT_PUBLIC_`. The model is `GEMINI_MODEL`; a preview or experimental model needs `GEMINI_ALLOW_PREVIEW=1`.
- **Gemini answers** are labelled "GEMINI · Thử nghiệm" and "chưa đối chiếu nguồn HUST". They carry no citation of their own.
- **HUST pointers** (N1, N2…) are still computed from the public projection. They are shown apart from the Gemini text and marked as not produced by AI.
- **What the server sends Gemini:**
  - The browser sends only the question and the selected programme and cycle IDs.
  - The server builds the context from the public projection: name, country, level, cycles, and which categories the sources mention. It never sends dates, amounts or conditions.
  - The system instruction forbids inventing deadlines, amounts, conditions or HUST citations.

## Abuse protection

- **Limits are shared Postgres state, not per-instance memory.**
  - **Per guest:** requests per minute and per day. The guest is keyed by a client address only where the deployment can vouch for it (V12-SEC-03, `lib/server/client-identity.mjs`):
    - **Netlify runtime** (`SITE_ID`): `x-nf-client-connection-ip` only.
    - **`xff-hops:N`:** the address N entries from the end of `X-Forwarded-For`, set explicitly after the real proxy topology is verified.
    - **Anything else:** no address is trusted, and every such guest shares one strict subject. Forged headers gain nothing.
  - **Per account:** higher limits per minute and per day.
  - **All guests together:** one daily ceiling.
  - **Everyone:** a daily token budget (V12-SEC-02).
    - It is **reserved before** each provider call: the prompt estimate plus the full output allowance, in one locking SQL statement.
    - A **global cap on in-flight provider calls** is part of that same reservation.
    - On success it is settled with the reported usage. Missing usage, a timeout, an error or a block is charged the full reservation. A rejection before generation (bad key, quota, unknown model) is charged the prompt estimate.
    - A reservation that is never settled expires and is charged in full.
  - **One request at a time per subject.**
- **Hard size limits:** the question, the history, the request body and the output tokens.
- **Origin/CSRF:** every state-changing request needs the canonical Origin (`NEXTAUTH_URL`). That includes guest chat, saving, history and account deletion.
- **Fail closed:** without the database or the provider, `/api/chat` refuses rather than running unprotected.

## Personal data

- **Stored per account:** Google subject ID, email, name and avatar URL; saved programme and cycle IDs; chat threads and messages (provider, model, scope IDs, token count).
- **Not collected:** GPA, documents, or any other profile data.
- **Guest conversations** are not stored. The rate-limit counters hold no raw address or email.
- **On sign-in,** a guest's page conversation is never imported into the account.
- **The user can delete:** one conversation, all history, or the whole account (cascade).

## Owner actions still required before public deployment

1. Approve, narrow or widen the publication manifest `HUST-R3-PUBLIC-PROPOSAL-1` (records and fields above). Until then, the deploy gate refuses v1.2.
2. Provision Netlify Database for the site (credit-based plan).
3. In Netlify, set the environment variables and enable Gemini billing alerts and budget caps in Google Cloud. See the v1.2 report.
4. Add the production callback URL to the Google OAuth client, and publish the OAuth consent screen for external users.
5. Run an independent security rereview and a staging test with real OAuth, a real Gemini key and a real mobile device.
6. For a non-Netlify host (for example Cloud Run behind a load balancer), verify the real `X-Forwarded-For` chain before setting `SARAG_CLIENT_IP_MODE=xff-hops:N`. Until then, guests there share one limit.
7. The OAuth Testing note in the v1.2 report was too absolute (V12-DOC-01). Google exempts basic identity scopes from the test-user list, so test the real account behaviour rather than assuming it.

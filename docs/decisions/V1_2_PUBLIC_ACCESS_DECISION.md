# V1.2 — Public access, optional Google login and Gemini chat

- Date recorded: 2026-11-06
- Source of the decision: the owner's brief "CLAUDE CODE — SCHOLARLENS V1.2: PUBLIC ACCESS, OPTIONAL GOOGLE LOGIN & GEMINI CHAT" (2026-11-06).
- Baseline: UI/UX v1.1, commit `59cc2af9c08e4cd7f4b5647676682fc077b49ace`.
- Status: **owner product decision recorded; implementation rules below are the implementer's proposal, pending independent security review and owner confirmation.** This file does not change any earlier record. `UI_V1_1_OWNER_ACCEPTANCE.md` and `R3_METADATA_EXCEPTION.md` stay as they are. They describe v1.1 and R3, and this decision supersedes their access model from v1.2 on.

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

Opening the site does not open the whole snapshot. The public projection is applied in `lib/r3/metadata.mjs` (`publicProjection`) to **every** non-admin visitor, signed in or not. It sits on top of the learner projection:

1. **Admin fields** (`audience: "admin"` in `schema.json`) are replaced by their learner value. The `admin` overlay is `null`.
2. **Links the URL policy marks WITHHOLD stay null**, as in the export (`DOC-023`, `DOC-024`, `DOC-017`, `DOC-020`, `DOC-025`, `HUST-026`).
3. **New in v1.2:** a source link is public only when the source is `ADMITTED` and its link audit is `VERIFIED`. Every other record keeps its metadata (title, issuer, dates, status) but has no link and no link audit.
   - This hides the three links shown to invited testers as "Liên kết chưa được xác minh": `DOC-016`, `V21-016`, `V21-018`.
   - It also hides the links of the four PENDING sources that had a verified link: `HUST-005`, `HUST-006`, `DOC-004`, `DOC-010`.
4. **Nothing else changes.** The snapshot `HUST-R3-META-2.1.4` and digest `ec2f2f99…62fe`, `data.json`, `url-policy.json`, the corpus, Gold and QREL are untouched.

The admin projection is unchanged and is only served to a server-authorised admin.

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
  - Per guest: requests per minute and per day. A guest is identified by a keyed hash of the address Netlify reports.
  - Per account: higher limits per minute and per day.
  - All guests together: one daily ceiling.
  - Everyone: a daily token budget from Gemini's own usage counts.
  - One request at a time per subject.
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

1. Confirm or change the public projection rule above (verified + admitted links only).
2. Provision Netlify Database for the site (credit-based plan).
3. In Netlify, set the environment variables and enable Gemini billing alerts and budget caps in Google Cloud. See the v1.2 report.
4. Add the production callback URL to the Google OAuth client, and publish the OAuth consent screen for external users.
5. Run an independent security review and a staging test with real OAuth, a real Gemini key and a real mobile device.

# ScholarLens V2.2 — C2 Batch 34: public metadata contact validation

Date: 2026-11-12. Scope: Draft PR #9. No merge, no deployment, no changes to signed V2.1 content or C1/C3 approvals.

## Finding and fix

The exported HUST learner snapshot already validates schema, withheld URLs, and email/contact strings containing `@`, but its free-text validator had no explicit Vietnamese or international telephone pattern check. That omission could allow a phone-shaped string in public Explore or programme detail metadata after a future content edit.

Added a bounded phone-contact detector to the free-text validation in `web/lib/r3/metadata.mjs`. It fails validation rather than rewriting or silently obscuring approved source text; URL fields remain governed by their distinct exact-byte URL policy. No production corpus or signed snapshot was changed.

Added synthetic injection assertions for a domestic and an international contact inside a document title, plus a recursive read-only regression that inspects the entire current learner projection for those patterns, excluding URL fields that have an independent policy.

## Other public surfaces inspected

- `GET /api/saved` returns programme and cycle identifiers and timestamps, not user-submitted content or generated answers.
- `GET /api/threads` and `GET /api/threads/:id` apply Batch33 contact redaction before response.
- `POST /api/chat` applies Batch30 contact redaction before response and assistant history write. The new validation is not a replacement for this sanitizer.
- `POST /api/ask` is a distinct authenticated legacy R3 BFF, currently passing the backend JSON to the client unmodified. It is **not** proven safe by Chat API masking; its citation/excerpt/answer payload requires a separate fail-closed contract and E2E tests before C2 public privacy closure. No change to this R3 contract was made in this batch.
- Logs and telemetry, browser DOM/network capture on the actual deployment, downloaded documents, and contact formats not handled by the bounded patterns remain unverified.

## Gate conclusions

- C1 source/claim publication approval **HOLD**.
- C2 parser provenance and original Word OLE/PDF scan row/cell citations **HOLD**.
- C2 metadata preflight improved, but whole-public-surface privacy **PARTIAL/HOLD**.
- C3 admission **0/106**. No upload to corpus, no indexing, no merge, no deployment.

CI evidence is associated with the PR #9 run; do not assert deployed/browser PASS based on CI synthetic tests.

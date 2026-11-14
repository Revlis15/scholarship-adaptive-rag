# ScholarLens V2.2 — C2 Batch 33: Legacy history outbound masking boundary

Date: 2026-11-12. Scope: PR #9 Draft; not deployed. C1 HOLD / C2 PARTIAL-HOLD / C3 0/106 ADMITTED.

## Finding

The previous C2 privacy pass masked newly generated provider output in POST /api/chat before returning an answer and saving an assistant message. It did not mask titles or historical message content returned by GET /api/threads or GET /api/threads/:id. Since account history may contain older unredacted content, this is an **outbound read-path gap** independent of the write-path controls.

## Change

Both GET endpoints now apply the shared contact-output sanitizer to returned thread titles and message text. Database rows and user-entered original messages remain unchanged; the response projection is redacted. The endpoint still requires a valid signed-in account, and the existing ownership constraint is retained.

## Regression evidence

The fake-Gemini production-build E2E now uses a synthetic international phone number and mailbox in a conversation, and checks:

- Newly produced answer and saved assistant message do not expose the canaries.
- GET /api/threads/:id masks the user message, assistant message and title.
- GET /api/threads masks the listed title.
- A direct test-only database read confirms the title in the private DB remains unchanged; masking is a response boundary, not a destructive DB rewrite.
- The E2E suite also places an unmasked synthetic **legacy assistant message** directly into the test database, fetches it through the history API, verifies it is masked, and confirms the underlying stored bytes have not been modified. The test restores the row before cleanup.
- The synthetic thread is deleted before the existing history-delete test to keep expected counts independent.

This is a **synthetic, local server-path test**, not proof that deployed browser DOM, network traffic, diagnostic traces, legacy imported content or all personally identifying information categories are safe. The mask recognizes a bounded set of email and telephone shapes; uncommon obfuscations and numbers without a recognized country prefix remain a separate risk. Retained chat content, including users' questions, is not automatically purged or rewritten.

## Unchanged safety gates

- No owner approval of any source or specific claim (C1 HOLD).
- Ruse Word OLE source-cell provenance is not verified; secondary PDF-conversion coordinates are not public citations.
- Unverified scanned PDF raster/vector cell provenance remains HOLD.
- No corpus admission (C3 0/106), index/signature changes, deployment, or merge.

Before C2 privacy closure: execute browser DevTools/network tests on the *target* deployment with safe synthetic canaries for Explore, detail, citations, Chat, history, saved items, 4xx/5xx and log sinks; review PII policy, retention and observability separately.

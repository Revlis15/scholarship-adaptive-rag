# ScholarLens V2.2 — C2 Batch 35: Legacy /api/ask response privacy and citation integrity

**Date:** 2026-11-12. **PR:** #9 Draft. **C1:** HOLD. **C2:** PARTIAL/HOLD. **C3:** 0/106 ADMITTED.

## Gap

The legacy, invited-tester-only R3 BFF `POST /api/ask` previously forwarded any parsed backend JSON verbatim to the browser, for both successful answers and backend errors. Unlike `/api/chat`, the legacy path did not have an outbound contact gate. Its normal synthetic RAG response includes `answer`, `citations[*].excerpt`, `source_label`, immutable `anchor`, `locator`, `span_refs`, and `diagnostics`. Editing an excerpt or locator after evidence resolution can invalidate exact citation provenance.

## Scoped fix

- Added `web/lib/r3/ask-privacy.mjs` and its TypeScript declaration.
- The BFF rejects any successful response containing recognized email or domestic/international telephone contact shapes **anywhere in its JSON tree**, including answer, excerpts, source labels, anchors, locators and diagnostics. It does not modify evidence text or identifiers.
- If the outer answer contract fails or a contact is detected, `/api/ask` sends 502 `OUTPUT_PRIVACY_HOLD` with a generic explanation, never returning the original body.
- A non-2xx upstream error retains only a syntactically restricted machine error code and returns a generic message; untrusted backend error prose is not forwarded. The existing CSRF, invited-email, body-size and backend assertion gates are retained.
- Clean synthetic response payloads and their citation locator objects are passed through byte-for-byte as JavaScript values (not reconstructed). The existing browser `classifyResponse` continues validating detailed citation structure.
- Added five synthetic unit cases covering positive control, recognized contacts in answer/excerpt/source_label/diagnostics/locator, malformed output, ordinary years/currencies, and error-code filtering. Included in `npm test`.

## What this does not prove

The heuristic contact detector is **not** a general PII scanner: it may miss obfuscated, local nonstandard, or space-separated countryless numbers and government IDs. A malicious or badly formed upstream object may fail closed, but this is not a complete semantic source-verification or original-cell-citation check. The legacy `/api/ask` is a staging synthetic-test pathway, not evidence of ScholarLens V2.2 corpus admission. The test suite validates the helper and route compilation; an authenticated mock-backend end-to-end test exercising the exact production BFF response remains to be added. No real deployment browser/network/log sweep was performed.

## Gates

- **C1 HOLD**: no programme/source/field publication decision.
- **C2 PARTIAL/HOLD**: legacy outbound guard added; original OLE Word and scanned PDF row/cell citation still HOLD; deployed privacy probes remain open.
- **C3 BLOCKED**: 0/106 admitted; no snapshot/index/Gold/QREL updates, no merge or deploy.

Keep PR #9 Draft. Do not infer citation correctness from redaction or unit tests.

# ScholarLens V2.2 C2 Batch 29 — scan-page quarantine and public-surface masking gaps

**12 Nov 2026. PR #9 Draft. C1 HOLD; C3 0/106 NOT_ADMITTED.** Non-admitting technical QA only.

## Verified change

Previously `V22ScannedPdfHoldAdapter._page` marked raster/vector/sparse-overlay pages CRITICAL but still returned partial drafts from the underlying hybrid parser. A partially machine-readable overlay could therefore appear in an *internal* canonical block and measured PREVIEW despite the document HOLD. This is a source-trust weakness, not evidence of actual public serving.

- Isolated V2.2 scanned PDF adapter v2 → **v3**. When any `PDF_IMAGE_ONLY_PAGE_UNVERIFIED`, `PDF_NO_GLYPHS_NO_RASTER_UNVERIFIED`, or `PDF_DOMINANT_RASTER_SPARSE_TEXT_UNVERIFIED` is raised, the page has **zero canonical blocks**, and loose table probe data from that page is dropped. Original physical-page CRITICAL PdfLocator remains for reviewer navigation.
- Separately verifiable text pages in a mixed file can remain for internal QA, but **entire source still HOLD**. There are no inferred OCR or cell locators, index path, or C3 admission. Signed V2.1 PDF v5 untouched.
- Tests demonstrate direct adapter *and* `ParserService → QA → PREVIEW` exclusion of a synthetic misleading full-page raster overlay while retaining a verified text-only second page.
- Local focused test set: **34 PASS, 3 SKIP**, then 13/13 scanned-PDF tests PASS including the end-to-end preview case; the skipped tests require unavailable private fixtures.

## Original RAW replay

Reused 8 original SHA-pinned RAW inputs from Batch 28 (Ruse `V22A-016` DOC, and PDF `V22A-002/003/004/005/024/028`, `HLK-007`). All 8 remain **ParserService QA HOLD**. No original changed canonical/preview count under this patch, as none of these specific inputs had emitted unverified-page blocks:

| Source | Canonical blocks | PREVIEW groups | QA |
|---|---:|---:|---|
| V22A-016 | 0 | 0 | HOLD |
| V22A-002 | 0 | 0 | HOLD |
| V22A-003 | 0 | 0 | HOLD |
| V22A-004 | 0 | 0 | HOLD |
| V22A-005 | 715 | 48 | HOLD |
| V22A-024 | 15 | 131 | HOLD |
| V22A-028 | 0 | 0 | HOLD |
| HLK-007 | 116 | 14 | HOLD |

The Ruse original OLE DOC still has zero typed source-cell blocks. The earlier 134/134 controlled-conversion crosscheck is secondary evidence **only**. Original Word table row/cell citation and scanned-PDF table cell provenance remain open.

## Public masking path inspection — no global PASS

The existing v1.2 `web/app/api/chat/route.ts` returns provider `result.text` in a public response and may save that text to signed-in history without a contact-masking transform at this route. This is a **static code-path coverage gap**, not a demonstrated live disclosure. V2.2 operator PREVIEW masking is not a substitute for provider chat output, Explore/details, citations/copy, saved history, error traces, logging or deployed/browser checks. Do not modify signed V2.1 semantics by assumption; request owner-approved policy and perform synthetic end-to-end probes.

**C2 PARTIAL/HOLD, C1 HOLD, C3 0/106 NOT_ADMITTED.** No production deploy, snapshot, Gold/QREL, BM25/Dense or release changes. Maintain PR #9 Draft until source/field publication and privacy gates close.

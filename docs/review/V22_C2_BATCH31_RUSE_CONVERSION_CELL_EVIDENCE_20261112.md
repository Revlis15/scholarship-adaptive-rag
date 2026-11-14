# ScholarLens V2.2 — C2 Batch 31: Ruse conversion-cell review manifest

**Date:** 2026-11-12. **Source:** `V22A-016` (University of Ruse), original legacy OLE Word `.doc`. **PR:** #9 Draft. **C1 HOLD / C2 HOLD / C3 0 ADMITTED.**

## What was actually verified

- Opened the SHA-pinned original legacy Word document (`sha256:275cd5582cdff4d132fea27a434cee04ff3a53fd71aa1f4b6821027f7907cdfa`) and made a temporary LibreOffice PDF conversion solely for local audit.
- Re-ran the existing strict 134-row Ruse structural audit: 5 A4 converted pages, 134 distinct course codes, 662 total ECTS and the two page-break title continuations `SB10652` (p1→p2) and `SB15458` (p2→p3).
- Added `scripts/v22_ruse_conversion_cell_evidence.py`, which reuses the source SHA and structural validation, and emits a reviewer-only manifest of **134 rows / 804 individual six-column cells**. Every cell has converted PDF page, row, column, PDF-space bounding rectangle and SHA-256 of normalized content. Course code retained; no teacher names or raw cell text exported. Ruse source mismatch and missing/ambiguous cell geometry fail closed.
- Local original RAW replay of the script: **PASS 134 rows / 804 cells**, conversion SHA `1a12a92858969699f620e3973c8dba2ea7fca3e48295117857722dcf62595f33`. Original DOC tamper test: **REJECTED**.
- Visually inspected the rendered converted page 2; column and row boundaries are legible, including a carry-over title at the top. This verifies converted presentation only.
- Added synthetic CI cases for normal 134×6 reviewer output, text non-disclosure, missing cell and duplicate course code. Those tests are NOT original OLE cell-provenance proof.

## Trust boundaries / remaining blocker

**The manifest is SECONDARY_CONVERTED_PDF_ONLY.** Its PDF coordinates are derived from conversion, not Word OLE table internal offsets. It is explicitly `public_citation_eligible: false`, `original_ole_cell_locator: NOT_VERIFIED`. Never add these converted-PDF boxes to `TypedLocator` or public AI citations. `V22LegacyWordDocHoldAdapter` continues emitting zero canonical blocks and a CRITICAL HOLD. Conversion can change pagination or font metrics; compare only with the exact recorded conversion hash.

**C1:** publication/claim owner approval remains HOLD. **C2:** Ruse original cell locator remains HOLD, scanned PDF cell provenance and deployed UI/network/log privacy review still open. **C3:** 0/106 ADMITTED, production index/snapshot not changed. PR #9 remains Draft.

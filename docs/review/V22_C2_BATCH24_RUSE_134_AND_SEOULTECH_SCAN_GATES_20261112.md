# ScholarLens V2.2 — B24 C2: real-original Ruse 134 rows and explicit scan fail-closed

**Date:** 2026-11-12. **Branch:** `fix/c2-v22-structured-html-ctsv-json-20261111`, PR #9 **Draft**. Scope: controlled-source structural audit and staging-parser guard. This document does **NOT** certify C1 publication, C2 real-RAW integrated ParserService, typed original-DOC provenance, or C3 admission.

## A. Frozen Ruse legacy DOC V22A-016 — original-RAW structural validation

- Original file: `V22A-016__foreign-language-courses-for-incoming-students-2026-2027_1.doc`, **318,976 bytes**, SHA-256 `275cd5582cdff4d132fea27a434cee04ff3a53fd71aa1f4b6821027f7907cdfa` unchanged; valid Microsoft Word **OLE/CFBF** (signature D0 CF 11 E0 A1 B1 1A E1).
- Under local pinned analysis, LibreOffice converts it to a **5-page** rendered PDF (A4, coordinate system ~595.3x841.9pt). PDF bytes can vary by renderer/version; do not bind the authoritative original DOC identity to an ephemeral conversion PDF hash.
- A simple `antiword` line-start course-row extractor sees **92/134** records: Word's latter master-level table collapses many separate rows into free text. It is *not* sufficient for full semester/ECTS structured QA.
- Default pdfplumber table detection produced **8 columns** on converted pages 2 and 5, despite actual **6**: spurious split x-lines 106.0 and 222.8 inside the course-name column. Using **source-hash-bound explicit column edges** `[44.0,100.7,228.3,277.9,469.3,511.8,554.3]` and row boundaries from the rendered PDF yielded **exactly 134 uniquely keyed rows**, each with course title, numeric ECTS and two explicit YES/NO semester columns. Unlike a generic text dump, the extractor fails closed on an unexpected row, additional column or invalid flag.
- **Critical page-break repair with dual locators:** `SB10652` title splits page1 table row23 and page2 table row1 (adds “Engineering”); `SB15458` splits page2 row38 and page3 row1 (adds “Security”). The continuation must be included in evidence; otherwise the title is truncated.
- Counts from original controlled conversion: **134 unique course codes, sum ECTS 662, Semester1 YES=132 / NO=2; Semester2 YES=124 / NO=10**. The two semester1 NO codes are `SB17681` and `S02003`; the 10 Semester2 NO remain excluded from a spring-study suggestion unless host approval supersedes the schedule.
- **Full 134-row cryptographic comparison to live Source Manifest tab `120_V22_RUSE_COURSES_2627`:** `sort(code)|title|ECTS|sem1|sem2` normalized SHA-256 computed independently from original rendered source and 134 Sheet cells **MATCH**: `3b37ca13f119c31698114bcde7130bea50b70223b3aca5a2241bcbd5e0c6b3a3`. Without title: `c2f505321b22b780932356ab09d001cd7e0bd10b06fa6c2168c6c12709f6e16c`. This establishes all five normalized fields in 134 rows match the existing tab, not just spot checks.
- The audited table is **course-catalogue support** for a **two-seat undergraduate HUST Ruse call**; its 22 master-level courses do not extend scholarship eligibility to master's students, and its course availability is subject to receiving host Learning Agreement acceptance. The HUST call title/body edition conflict (2025–26 vs 2026–27), the erroneous DiscoverNUS eHUST link and issuer publication remain unresolved.

**Repeatable operator QA code:** [scripts/v22_ruse_doc_table_audit.py](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/scripts/v22_ruse_doc_table_audit.py); run locally only with the original RAW:

```bash
python scripts/v22_ruse_doc_table_audit.py --raw-doc /private/raw/V22A-016_original.doc --summary-out /private/audit/ruse_summary.json
```

The operator script checks hash, conversion pages, 6 source-pinned columns, header exclusions, continuation rows, expected row counts and flag totals and produces **summary only** (no teacher contacts, personal records, PDFs or byte dumps). It is **not** a ParserService adapter; original `.doc` typed source locator remains **NOT_IMPLEMENTED**. A fresh LibreOffice conversion with different PDF byte hash yielded the **same complete content digest**.

## B. SeoulTech original PDFs — 7/7 fully raster-only pages

Three immutable originals independently inspected with pdfplumber and `pdftotext`:

| Original source | Manifest SHA256 | Physical pages | PDF text chars per page | Embedded raster objects per page |
|---|---|---:|---|---|
| `V22A-002` 2027 CIED notice | `2db3a326edaffbbc00bbfed7a3854cac609fd2392c6ef2c2da9f2ff4863824aa` | 3 | 0/0/0 | 8/7/11 |
| `V22A-003` 28-major study-level matrix | `6bb527ec4f106965afd3e62cc99f588be9b4b0b3293514f76e1f06c59d36bfdd` | 2 | 0/0 | 4/4 |
| `V22A-004` blank applicant form | `85ea8e4369f88ef6db7288a71f9fbcb55e9371fc9d8815b2d6ccd05a1d43b659` | 2 | 0/0 | 13/11 |

Every original page is image-only. Prior B23 manually transcribed 28 rows x 3 study levels in Manifest tab232, but those claims **must not be made extractable by fictional text or automatically indexed**. **Important regression boundary:** signed V2.1/other-source `HybridPdfParserAdapter` **v5 is unchanged**. A new source-bound, non-admitting `V22ScannedPdfHoldAdapter` v1 (`parser_key=v22_pdf_scanned_hold`) exclusively serves `V22A-002`, `V22A-003`, `V22A-004` in V2.2 staging; prior `V22G-054` still uses `v22_pdf_hybrid`. The isolated guard issues `PDF_IMAGE_ONLY_PAGE_UNVERIFIED` **CRITICAL**, with original physical-page full bbox, when raster content has no verified glyphs. Mixed PDFs (text on other pages) cannot PASS on document-level min-block count while silently discarding scan pages. No OCR or text is fabricated.

**Tests authored:** `tests/test_c2_ruse_ole_table_qa.py` (6 synthetic negative/continuation checks passed locally), `tests/test_c2_v22_scanned_pdf_guard.py` (generated raster-only and mixed-page fixtures, staging QA status HOLD, baseline v5 config-hash isolation and no artificial preview/index). CI Linux/Windows checks run in PR; see latest run for result rather than assuming synthetic PASS.

## C. Gate ownership, privacy and release boundary

- `C0`: unchanged 106 original sources / 49 distinct C0 IDs from prior ledger, no new programme ID or inferred scholarships.
- `C1`: Ruse publisher year/application-link correction pending; SeoulTech CIED vs host Alliance/other schemes explicitly separate until issuer confirmation. Source-role and field publication authorization **HOLD**.
- `C2`: **Original DOC conversion table verified 134/134 and source-hash pinned**; page scan detector implemented and testable. **Full original-source ParserService / original DOC typed locators / OCR cell citations / deployed public preview+phone masking NOT_YET_PASSED**. Synthetic CI alone does not close the gate.
- `C3`: **0/106 ADMITTED**; no original personal documents uploaded to repo, no index, no staged deployment or Gold/RC1/QREL mutations.
- **PR #9 remains Draft, not merged.** Preserve all owner/admission controls.

**Source Manifest:** https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit .

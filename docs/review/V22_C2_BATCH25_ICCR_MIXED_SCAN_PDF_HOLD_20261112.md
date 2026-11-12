# ScholarLens V2.2 — B25: ICCR V22A-024 mixed scan/text fail-closed QA

**Reviewed:** 2026-11-12. **Source:** frozen original `V22A-024` (Hanoi Embassy ICCR 2026–27 compiled poster/checklist + historical university roster), **1,139,598 bytes**, original SHA-256 `40a8368bb3c96665b5063440b6d9e5aad612f17eabfaf6f72418af2c01f87305`. Exact RAW hash reverified locally. No personal applications opened; this file is a blank guidance/legacy-list composite.

## Reproducible original page profile — source data, not conjecture

| Physical PDF page | Text-layer glyphs (pdfplumber) | Raster objects | Evidence & risk |
|---:|---:|---:|---|
| 1 | 0 | 1, around 79.6% page area | Embassy campaign poster with local 15 Apr 2026 application date **only visible as image**; typed OCR source citation not present |
| 2 | 0 | 1, around 79.6% page area | Checklist **only as image**; PDF text parser cannot extract this page |
| 3 | 2,395 | 0 | Legacy university roster with text layer |
| 4 | 2,318 | 0 | Legacy university roster text |
| 5 | 2,838 | 0 | Legacy university roster text |

**Critical ambiguity:** A document-level content gate sees nonempty pages 3–5 and might mark parsing sufficient, silently ignoring pages 1–2. The result would especially omit the Hanoi local poster deadline and applicant checklist, while retrieving **2023–24 onward** legacy university listings without verified 2026–27 course eligibility.

## C2 V2.2 source-scoped remediation, no V2.1 change

- `src/sarag/adapters/parsers/v22_pdf_scanned.py`, `V22ScannedPdfHoldAdapter` v1: on **each physical page**, `page.chars` empty and `page.images` present -> finding `PDF_IMAGE_ONLY_PAGE_UNVERIFIED` with **CRITICAL** severity and `PdfLocator(page, bbox full page)`. Findings do **not** synthesize OCR text or claim-level evidence.
- `src/sarag/app/v22_staging.py`: `V22A-024` now binds **exclusively** to the `v22_pdf_scanned_hold` parser key. Other allowed sources remain `V22A-002/003/004`; generic `v22_pdf_hybrid` stays bound to `V22G-054`. The signed generic `HybridPdfParserAdapter` **v5 is unchanged**.
- `tests/test_c2_v22_scanned_pdf_guard.py` now adds a **synthetic mixed-raster/text** complete staging test for `V22A-024`: searchable text from later page stays present; scanned page triggers original-page CRITICAL and QA status **HOLD**; malformed manifest trying to select generic `v22_pdf_hybrid` for this source is rejected. This is synthetic CI only, not a claim of successfully running the *original five RAW pages* through deployed production ParserService.

## Gate disposition

- **C0**: Supporting ICCR 2026–27 notice/checklist/legacy list, not a new independent scholarship. No card/admission created.
- **C1**: Hanoi local 15 Apr and national A2A revised 22 Apr are **actor/edition-specific**; central ICCR HRA ex-India travel deduction conflict unchanged; 2023–24 legacy university roster cannot certify current 2026–27 enrolment. **HOLD** source, edition, policy and publication approval.
- **C2**: Original *page-type profiling* PASS (2 scanned + 3 text). Code test **pending CI**; original five-page ParserService, visual/row-cell citations for p1–2, end-to-end masked UI/logs **NOT_RUN**.
- **C3**: **NOT_ADMITTED**. Source Manifest retains all gates, 0/106 approved, no Gold/RC1/QREL or deployment/merge.

Related: [B17 ICCR original policy conflict](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_BATCH17_ICCR_PDFS_HRA_POLICY_CONFLICT_20261112.md), [B24 Ruse & SeoulTech scoped QA](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_BATCH24_RUSE_134_AND_SEOULTECH_SCAN_GATES_20261112.md), [Source Manifest](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit).

**No release. PR #9 remains Draft.**

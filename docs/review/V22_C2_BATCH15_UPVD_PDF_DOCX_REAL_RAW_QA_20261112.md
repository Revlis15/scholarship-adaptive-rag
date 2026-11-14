# ScholarLens V2.2 — Batch 15: actual UPVD EMIC 2026-27 PDF/DOCX RAW parser HOLD

**Date:** 2026-11-12 (Asia/Bangkok). **Scope:** source-bound C2 technical QA only, original SHA-pinned HUST-linked 9-page PDF and original partner DOCX. **No owner approval at C1; C3 0/106 ADMITTED, no index/deploy/Gold/QREL alteration.**

## 1. Immutable source integrity and render checks

| Source | Existing Manifest SHA-256 (rechecked) | Exact bytes | Visual inspection | QA parser |
|---|---|---:|---|---|
| `V22G-054` | `e7589c25aa58d17496f4ef587126fd38ceda76f93896d1324b5e0db110a8326c` | 396337 | Rendered all 9 PDF pages; visually reviewed pages 1, 4 and 8 | `pdfium-text+pdfplumber-tables@5` |
| `V22G-055` | `1f4744645f32acd871d812b3a59150aab8707d02b76a97a423ddcba40947d857` | 19526 | Original MIME DOCX/OOXML, despite Drive ZIP-like transfer name; rendered and visually reviewed both pages | `v22-docx-ooxml-conservative@1` |

Both source files match immutable source hashes in Manifest and remained unmodified. Original DOCX can be opened as an OOXML ZIP and contains `word/document.xml`; no fabricated page numbers were used for `DocxLocator` provenance.

## 2. Full actual local staging QA (not synthetic)

SHA-pinned input → `load_v22_staging` → source-bound `ParserService` → `QAAssessmentService` → masked `PREVIEW` (twice). The two replays matched parser run IDs, extracted block IDs, and masked previews deterministically. Local runtime **Python 3.13.5** (project supports >=3.12,<3.13); original RAW Python3.12 parity remains OPEN. Staging root SHA-256: `9ed572aa33cb147ea3caa80046b0c9ea15f6a154531ded3026c89fc3ba24a64a`.

| Metric | V22G-054 (PDF) | V22G-055 (DOCX) |
|---|---:|---:|
| Actual local QA | **HOLD** | **HOLD** |
| Extracted blocks | 133 (126 paragraphs, 5 tables, 2 footnotes) | 16 paragraphs (table intentionally not emitted) |
| Typed locator checks | **133/133** physical PDF boxes are inside source pages | **16/16** Word `document.xml` body-block indexes round-trip exactly to source text |
| Masked preview chunks | 54 | 2 |
| Critical/other QA finding instances | 83 | 1 |
| Main unclosed structure | 5 PDF `UNVERIFIED_TABLE_STRUCTURE`, plus 70 row-group label warnings and 2 missing header warnings | `DOCX_TABLE_STRUCTURE_UNVERIFIED` for one original **3 rows × 4 columns** table |

PDF finding code counts: `TABLE_ROWS_JOINED` 3, `TABLE_PADDING_COLUMNS_CLOSED` 2, `UNVERIFIED_TABLE_STRUCTURE` 5, `UNRESOLVED_FOOTNOTE_MARKER` 1, `TABLE_CELL_WITHOUT_HEADER` 2 and `ROW_GROUP_LABEL_MISSING` 70. Finding counts are *individual detector instances*, not 83 independent factual errors. A valid source-page bounding box does not prove table cell semantics. The source DOCX table was independently confirmed 3×4 in OOXML/Word rendering, but approval and safe per-cell provenance are missing. Neither QA status was upgraded.

## 3. Deadline and edition conflict: explicit source-to-source evidence

- **PDF V22G-054, page 7, §5**: online application is available **25 February 2026–19 April 2026**. The archived 9-page PDF ends in application-document sections and is **incomplete against** a separate official 13-page UPVD issuer guide previously web-verified; 13-page primary raw SHA and QA still pending.
- **DOCX V22G-055, rendered page 2, item 7**: contains **19 April 2025**, despite header `Semester 2026/2027` and stated mobility `1 September 2026–31 May 2027` on page 1.
- `19 April 2025` is visibly a problematic different edition/date; **do not silently repair it to 2026**, derive an open application period, or choose a source without issuer confirmation.
- Existing Source Manifest `198_V22_UPVD_C1_CLAIM_QA` and `199_V22_UPVD_C1_GATES` already flag the DOCX year typo, 2026 PDF/issuer-calendar comparison and additional conflicting portal capture (20 April 2026). This batch **confirms** those issues with real source-bound parser execution; it is not a new C1 owner decision.
- Both sources refer to multiple actors/allocations. Country-level Vietnam seats are not necessarily HUST-specific. Do not combine DOCX `06 U/M + 01 doctorate` with PDF/issuer Vietnam funding rows to invent HUST guaranteed placements or duration.

## 4. Change scope and remaining gates

- These two original files were already included in earlier C2 RAW scope review. **Distinct scope-preflight counter remains 65/106**, **41 pending**; they are technical HOLD replays, not new admissions.
- **C0/C1: HOLD** until full 13-page primary source has SHA-bound archive, PDF thematic matrix/header/spans receive independent review, DOCX table receives typed cell provenance, conflicting deadlines/slots are resolved by issuer and a documented source-role decision is signed.
- **C3: NOT_ADMITTED**. PR #9 remains Draft/unmerged. V2.1 signed snapshot, C3 allowlist, RAG index, Gold/QREL and public deployment untouched.
- Sanitized local-only evidence file `b15_upvd_sanitized.json`: SHA-256 `b76562025cd7528edb96ef532ff57d22aa1681e3730df72076842898f01da362`. No raw PDF, raw DOCX, passport/contact fields, or full source passages committed.

**Next:** prioritize official 13-page UPVD guide SHA capture and per-claim cycle discrepancy, then table-specific PDF/DOCX QA declarations; continue 41 remaining source-scope preflights. Do not mask C1/C3 gates with green parser results.

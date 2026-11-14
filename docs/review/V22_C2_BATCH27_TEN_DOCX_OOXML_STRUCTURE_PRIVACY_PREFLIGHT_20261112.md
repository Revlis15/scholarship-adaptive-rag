# ScholarLens V2.2 — C2 Batch 27: original 10/10 DOCX structural and privacy preflight

**Date:** 12 Nov 2026. **Decision boundary:** This is structural preflight **only**, not a valid claim extraction, C1 approval, source-file editing, real-RAW ParserService PASS, or C3 admission.

## Originals and cryptographic integrity

- All **10 original DOCX** files listed in `84_V22_RAW106_FILE_AUDIT` were present in the QA workspace and read as OOXML packages without changing their bytes. **10/10 source SHA-256 values match the live Source Manifest tab84**, zero mismatches; the original `V22G-055` is stored with a misleading `.docx.zip` filename but contains `word/document.xml` and must not be mistaken for a general archive.
- **All 10** contain Word tables: **66 tables, 324 `w:tr` rows, 1,369 `w:tc` cells**. These are structural XML node counts, **not** 1,369 validated business claims or 66 policy tables.
- The source roles were inherited from C0: nine supporting/attachment/form/declaration records and one `V22G-055` UPVD partner call candidate. No form creates another scholarship card, and role does not grant C1 source approval.
- The SHA list below covers the **complete DOCX MIME family (10/10)** in the 106-source RAW Manifest. The separate `V22A-016` is **legacy OLE .doc**, not DOCX; it is handled by the independent non-admitting parser HOLD from Batch26.

| Source ID | Original SHA-256 | Tables | Rows | Cells | vMerge | gridSpan | Track ins/del | Media | Content controls | Ext. links | C0 source role |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `HLK-005` | `12f363fe1cbff68aa6392be920b6460dfac0bfe64fef9e3cf2c9a63cd4b7ff45` | 14 | 49 | 160 | 6 | 23 | 2 | 1 | 0 | 2 | SUPPORTING_FORM |
| `V22A-006` | `c2a50ab73fa7677ba1eae959c84c6bd982fa8b8cc4cfddf090a7501d27b119e7` | 9 | 54 | 249 | 17 | 23 | 0 | 0 | 0 | 0 | SUPPORTING_FORM |
| `V22A-009` | `868ac31c7ff60c42b997ce2c4bab9620ea61bb5db49e63f657ffef76d026d3a9` | 2 | 6 | 53 | 0 | 0 | 0 | 0 | 0 | 0 | SUPPORTING_ATTACHMENT |
| `V22A-017` | `c2374cc5ad51d67e095ab443b595bedb1eca4e3933e2d0738b24dcc3f1e2ffc8` | 11 | 17 | 50 | 0 | 5 | 0 | 2 | 0 | 0 | SUPPORTING_FORM |
| `V22A-018` | `9ae6de4381ae35755f716a38dac05f46776a927b11301104ad7e759cbcc511ba` | 13 | 95 | 431 | 26 | 29 | 0 | 1 | 64 | 12 | SUPPORTING_LEARNING_AGREEMENT |
| `V22A-019` | `117256837d3e418ac4276e45432a9327442b0c261ad5219d323541b93d842439` | 11 | 84 | 324 | 8 | 14 | 0 | 0 | 49 | 8 | SUPPORTING_LEARNING_AGREEMENT |
| `V22A-020` | `e9db531fac635d649f5f23fddc656c1009e0c5e8ad9775c85a8455924d6ca275` | 1 | 4 | 16 | 0 | 0 | 0 | 0 | 0 | 0 | SUPPORTING_DECLARATION |
| `V22A-025` | `92044f3dba469ffc5eb7d79a238f0d3e242ce8aaf902861d6bb5a8c1d586af0b` | 2 | 5 | 30 | 0 | 0 | 0 | 0 | 0 | 0 | SUPPORTING_FORM |
| `V22A-026` | `0868ce1a811f6af924bc7803f398ad8cb8bb6d3792f172676153cc2d51a1a89c` | 2 | 7 | 44 | 0 | 0 | 0 | 0 | 0 | 0 | SUPPORTING_FORM |
| `V22G-055` | `1f4744645f32acd871d812b3a59150aab8707d02b76a97a423ddcba40947d857` | 1 | 3 | 12 | 0 | 0 | 0 | 0 | 0 | 3 | PRIMARY_CANDIDATE_UPVD_CALL |

## C2 structural findings and fail-closed implications

1. **Tracked-change content:** `HLK-005` has **2 `w:ins` nodes** (none `w:del`); neither tracked content nor any embedded table can be silently used without reviewer adjudication. This is a student application form, not verified award policy.
2. **Nested/merged educational forms:** `V22A-018` Learning Agreement has **13 tables, 95 rows, 431 cells**, **26 vertical merges, 29 grid spans, 64 content controls and 12 external relationships**. `V22A-019` has **11 tables, 84 rows, 324 cells**, 8 vertical merges, 14 spans, 49 controls and 8 external relationships. Link counts do **not** attest safe destinations: they need separate source/link QA; link targets and personal fields are not exported.
3. **Form and privacy role:** `HLK-005`, `V22A-006/017/020/025/026` are application/declaration templates; they may contain field labels for passport, phone, email, identity and signatures. **Original blank source fields are not a reason to store or index filled student submissions.** C0 form-only role must be kept distinct from programme conditions. No personal values were copied into this report.
4. **UPVD date conflict unchanged:** `V22G-055` has **1 table, 3 rows, 12 cells**, but structural parsing does not resolve its previously recorded **19 April 2025** date against PDF/issuer **19 April 2026** and portal metadata 20 April 2026. Keep `C1_ISSUER_DEADLINE_HOLD`.
5. **Parser readiness:** Existing `V22DocxParserAdapter` reads OOXML paragraphs conservatively and issues `DOCX_TABLE_STRUCTURE_UNVERIFIED` **CRITICAL** while **skipping table blocks**. This behavior is safer than flattening, but leaves table-aware original `DocxLocator` row/cell provenance **NOT_IMPLEMENTED**; source `V22G-055` is the only DOCX source currently bound to that staging adapter. Other supporting form attachments should **not** be quietly bound or indexed without an approved source role.
6. **Reproduction:** New standard-library operator CLI [scripts/v22_docx_structure_preflight.py](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/scripts/v22_docx_structure_preflight.py) inspects original OOXML parts and writes *counts only*; no text, external URIs, images, original files, or personal data are exported.

## C0–C3 disposition

- **C0:** All 10 DOCX physical originals inventoried; support/forms and UPVD candidate differentiated. The 25 PDF originals plus 10 DOCX plus one OLE `.doc` have now received original byte/format preflight **36/106 sources**, but this is **not** total full C2.
- **C1:** Maintain owner HOLD on source roles, form/publication policy, and UPVD conflicting dates; never infer funding or eligibility from forms.
- **C2:** SHA/OOXML structural preflight PASS for 10/10. **Typed row/cell provenance, personal field exclusion, table topology and original ParserService end-to-end integration not signed off**. CI synthetic tests alone cannot authorize extraction.
- **C3:** All ten remain `NOT_ADMITTED`; V2.1 signed corpus unchanged, PR #9 Draft, no merge/deploy/Gold/RC1 modifications.

**Source Manifest:** https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit

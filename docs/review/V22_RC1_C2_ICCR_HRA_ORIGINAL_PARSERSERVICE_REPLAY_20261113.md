# ScholarLens V2.2 — ICCR original PDF ParserService replay, typed HRA cells and footnote repair
**Technical evidence date:** 2026-11-13. **Scope:** two verified original ICCR AY2026–27 PDFs; C2 parser/claim-level evidence only. PR #9 remains **DRAFT**, C3 **NOT_ADMITTED**.

## 1. Starting failure: byte-exact originals, default C2

Both original PDFs were downloaded from their registered Drive RAW files and SHA-256 compared to the existing **236_RC1_SOURCE106_QA** manifest. No web-scraped or generated substitute was used:

| Source | Original SHA-256 | Physical page | Original 5 × 6 table | HRA rowspan |
|---|---|---:|---|---|
| `HLK-019` applicant guideline | `d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2` | 15 | `p15-t0` | Grade-I 6500 INR and Other 5500 INR both rowspan=3 |
| `HLK-022` university guideline | `fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a` | 9 | `p9-t0` | Grade-I 6500 INR and Other 5500 INR both rowspan=3 |

The existing **real ParserService/HybridPdfParserAdapter** did preserve the two merged HRA value anchors and the 21 original table cells per document. It **did not** carry the second header row to column references: when the city label row was omitted, table-to-row citation could say only *Monthly House Rent Allowance*, not *Grade I Cities* vs *Other Cities*. Both PDFs also had the closely spaced literal `*only applicable...` note immediately below the table, while the generic footnote resolver expects `* only applicable...`. Initial replay had **2 `UNRESOLVED_FOOTNOTE_MARKER` per PDF** (4 total), potentially leaving `*INR 7000` unsupported.

This is independent of substantive C1 ICCR policy conflict: `HLK-019` p12 excludes HRA in the >60-day deduction rule, `HLK-022` p9 includes HRA. **No issuer corrigendum** was obtained. Neither interpretation has precedence.

## 2. Minimal fail-closed source-specific C2 patch

Changed **only the dedicated parser path for the two source IDs** through the existing staging registry:
- `src/sarag/adapters/parsers/v22_pdf_iccr.py` — `V22IccrHraPdfHoldAdapter` with `PdfParserConfig(table_header_rows=2, row_header_cols=1)`.
- `src/sarag/app/v22_staging.py` — parser key `v22_pdf_iccr_hold` **bound only** to `HLK-019` and `HLK-022`; source IDs cannot select generic `v22_pdf_hybrid` instead.
- `tests/test_c2_v22_iccr_hra_original_guard.py` — six synthetic safety tests (invalid SHA, wrong source/parser, exact-footnote geometry, geometry drift). Synthetic tests contain **no original RAW**.

The adapter only rewrites the **parsed footnote block**, **not original PDF bytes**, after checking the SHA-256 whitelist and original target-page table geometry, 5 × 6 cell structure, HRA value anchors `r2c2`/`r2c3`, `rowspan=3`, both city names in typed two-level column-header chain, exactly two `*INR 7000` thesis cells, and nearby paragraph note. An unrecognized PDF SHA or a changed geometry produces a **CRITICAL HOLD**. Even a recognized PDF still has all its other existing QA findings; **this is not a source-admitting bypass**.

## 3. Real ParserService + V2.2 staging replay outcome

Pinned runtime was Python **3.12.13** with the provided dependency bundle. Replay was run on **the original two downloaded PDFs**, through `load_v22_staging` and the registered real `ParserService`, with source SHA matching manifest, typed PDF locators and V2.2 preflight/preview. Sanitized evidence file: `patched_c2_results.json` (kept locally; only metadata and SHA).

| Check | `HLK-019` | `HLK-022` |
|---|---:|---:|
| Page and table identifier | 15 / `p15-t0` | 9 / `p9-t0` |
| Original HRA 2D mapping | 6/6 UG, PG, PhD × city | 6/6 |
| Merged anchor cells | `r2c2`, `r2c3`; rowspan3 | same |
| Two-level header lineage | retained | retained |
| Footnotes linked to target table | 1 | 1 |
| Row preview units from allowance table | 3 | 3 |
| Row units carrying starred-thesis note | 2 | 2 |
| `UNRESOLVED_FOOTNOTE_MARKER` after patch | **0** | **0** |
| Remaining CRITICAL `UNVERIFIED_TABLE_STRUCTURE` | **25** | **14** |
| **Overall C2 QA** | **HOLD** | **HOLD** |

Target evidence for row/column citation in Google Sheet **255_RC1_C2_ICCR_HRA_TYPED_CELLS**:
https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=144479865

There are **14 rows: 6 degree×city HRA mapped claims plus 1 linked-note row for each PDF**; all have SHA, physical page, `table_id`, source `bbox`, `r2c2/r2c3` span, two-level column headers, `parser_run_id`, status and C3 NOT_ADMITTED. A single HRA anchor **shares the same bounding rectangle across all 3 degrees** — each degree's row mapping is derived from the anchor's typed `row_header_refs`, **not** a fictional per-degree source cell.

Pinned run IDs:
- `HLK-019` `e7b4a27fa278f79244e0040bcf0dafb50f7b0820eff5ee7c6a21ab2f7e9e0764`, table block `5ea784f405360366f73984216ca58f7d43f96ba7fd63fa796faf096346e99832`.
- `HLK-022` `1a09f86418ef40e97c8680e04d43ddca449d3f4050b1fd3d33977c33cc880626`, table block `7fe8a85ada0a6ebfbc90affe7bc0ce1d9ceb5aa89bb39d9699bd7582102704ae`.
- Parser config hash `909f097ced394198d07d78b12190671915dddbf53cc31671b8a8ffd678b21695`.

Importantly **39 CRITICAL remaining structure findings** span other pages/table shapes. No attempt to coerce to `PASS`, discard them, or treat two verified tables as a complete C2 approval of both PDFs.

## 4. Regression and safety evidence

- Six new synthetic source-guard tests **PASSED**.
- Original/related ParserService tests **217 PASSED**.
- Full available backend suite in pinned Python3.12 runtime: **1,310 passed, 48 skipped** (skips included fixtures depending on other private RAW/dataset sources); no full E2E/public UI claim.
- `mypy` on changed parser/staging files: **PASS**.
- Original RAW bytes **not** committed to GitHub; test fixtures synthetic only. No applicant CV, phone, student form or other private records indexed. No proof of public-output masking from these internal test cases.
- `ruff` executable unavailable in the pinned runtime; its final CI status should not be declared PASS from local tests alone.

## 5. C0/C1/C2/C3 decision boundaries and next actions

- **G04 ICCR policy** still HOLD pending authoritative signed 2026/27 HRA inclusion/exclusion rule and issuer version precedence, plus programme/mission-specific deadlines **G05 HOLD**.
- **G07 mega-catalogue and other ICCR table structures** still HOLD; the HRA source-bounded case validates only two grids. Other pages trigger 25+14 critical findings, to inspect page-by-page and fix only after comparing original page images and header/merged cell structures.
- **G11 privacy masking** still HOLD until public UI/API/log masking E2E is run. It is not cleared by two PDF parsers or local extraction tests.
- **G13 source/field publication approval** unsigned; **G14 C3** still `0/106 ADMITTED`; no index/Golden/QREL freeze.
- Niigata `V22A-021` remains a draft as of Oct 2026, with MEXT adoption decision expected by Dec 2026. **No final 2027 issuer document verified in this pass; G01 HOLD**.
- A next reviewer can take the two SHA/run/table IDs above, re-execute the exact registered parser on original bytes, compare against source table geometry, and then inspect each remaining `UNVERIFIED_TABLE_STRUCTURE` by page without redoing the approved HRA anchor mapping.

**Verdict: source-bounded HRA header and footnote proof recovered; two original PDF source QA remain HOLD, C3 unchanged.**

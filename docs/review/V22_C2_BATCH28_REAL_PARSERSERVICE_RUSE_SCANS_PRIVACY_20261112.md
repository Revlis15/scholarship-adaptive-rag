# ScholarLens V2.2 — C2 Batch 28: original-RAW ParserService, source-cell citation and outbound privacy audit

**Date:** 12 Nov 2026. **Branch:** `fix/c2-v22-structured-html-ctsv-json-20261111`, PR #9 Draft. **C1/C3:** unchanged **HOLD / 0 ADMITTED**. This is local, source-bound C2 evidence, not approval of programme claims, OCR or deployment.

## Original inputs and test method

- **8 original bytes** downloaded from controlled ScholarLens RAW Drive archive: one Ruse `.doc` (`V22A-016`) and seven PDFs (`V22A-002/003/004/005/024/028`, `HLK-007`), totaling **47 original PDF pages**. Every SHA-256 matched the Batch24/26 manifest reference. No RAW is staged, copied into the GitHub commit, used for production index, or included in this report.
- Executed the real `load_v22_staging(root, sha-bound-manifest)` composition: **ParserService → SourceQuality/QA → non-admitting preview** against these original bytes, using source-pinned `v22_ole_doc_hold` and `v22_pdf_scanned_hold`. This is not a substitute for web UI or production API replay.
- Local synthetic regression on the same code: **28 PASS / 3 SKIPPED**; skipped tests require absent private fixtures. Includes synthetic OLE/scan source bindings, HTML row locator, phone in index/LLM/citation/answer and new international-phone preview guard. Synthetic fixtures alone do not prove full public surfaces.

## Exact original-source results

| Source | Real ParserService QA | Canonical blocks | Preview groups | Critical gate/evidence |
|---|---|---:|---:|---|
| `V22A-016` Ruse OLE `.doc` | HOLD | 0 | 0 | `LEGACY_OLE_DOC_ORIGINAL_TABLE_LOCATOR_UNVERIFIED`; no fabricated DOCX/converted-PDF cell locator |
| `V22A-002` SeoulTech 3-page notice | HOLD | 0 | 0 | Image-only pages 1–3 |
| `V22A-003` SeoulTech two-page study-level matrix | HOLD | 0 | 0 | Image-only pages 1–2; **28-row matrix cannot be automatically cited by source row/cell** |
| `V22A-004` SeoulTech two-page form | HOLD | 0 | 0 | Image-only pages 1–2; supporting form only |
| `V22A-005` KITECH 26-page PDF | HOLD | 723 | 48 | Dominant-raster sparse-text p1,p26; unresolved tables and row-group headers |
| `V22A-024` ICCR mixed 5-page PDF | HOLD | 15 | 131 | Image-only pages 1–2 despite text on p3–5 |
| `V22A-028` scholarship notice, 2 pages | HOLD | 0 | 0 | Image-only pages 1–2 |
| `HLK-007` DiscoverNUS 7-page PDF | HOLD | 116 | 14 | Page 2 has **vector content** but zero glyph/image objects; `PDF_NO_GLYPHS_NO_RASTER_UNVERIFIED` |

**Citation decision:** The full-page `PdfLocator(page,bbox)` on CRITICAL scan/vector findings identifies an original **physical page needing manual review**, **not** verified OCR claim coordinates, row index, or cell. No row/cell citations were authorized from these scanned originals. Ruse's earlier source-hash-pinned 134/134 comparison is valid **secondary structural evidence** only: the source-indexed Word OLE parser still has **zero typed original-cell blocks/locators**. Keep all such citations **HOLD**. Text-bearing pages in mixed PDFs may produce genuine `PdfLocator` blocks, but document-level QA still HOLD, and no table-cell correctness certification was made.

## Privacy finding, fix and remaining gates

- **Reproduced actual leak before the patch:** `V22A-005` non-admitting preview contained one international `+82` phone number; v6 `mask_for_embedding` handled Vietnamese phone patterns and emails but not every international number. Counts only are retained, not the actual contact value.
- **Scoped fix added:** `mask_v22_preview_text` in `src/sarag/app/v22_staging.py` adds international `+`dial-prefix phone suppression to the recursively masked V2.2 PREVIEW fields. It does **not** change signed V2.1 contact policy/fingerprint or allow indexing/admission. Added `tests/test_c2_v22_public_preview_contacts.py` synthetic source-bound PDF + direct international-phone canaries; **2/2 PASS** locally.
- **Original-byte retest:** across all eight real-source previews **0 detected international phone leaks; 0 detected Vietnamese phone leaks; 0 literal email addresses** under the evaluated detectors. In particular, `V22A-005` now reports **1 `[PHONE]` token / 13 `[EMAIL]` tokens** (counts in serialized previews). This is detector-bounded evidence, **not proof of complete PII removal**.
- **Synthetic code-only API path:** tests cover embeddings, retrieval, LLM prompt, citation excerpt and serialized answer with Vietnamese phone canaries. **Unverified:** real deployed BFF/API responses, Explore and details, chat rendering, user history, PDF/image rendering, telemetry, exception traces and access logs; foreign phones in non-V2.2 answer pathways; personal IDs and other PII categories. These require independent browser/network observation with safe synthetic accounts and no real applicant data. Do not mark public masking PASS yet.

## Final gates and owner action

- **C0** existing source register and source roles unchanged.
- **C1 HOLD:** no source issuer/date/eligibility/benefit field owner approval inferred.
- **C2 PARTIAL / OVERALL HOLD:** original ParserService replay executed for 8/8, all fail closed; original legacy Word cell citation and scan-table cell provenance are not implemented; privacy browser/telemetry coverage open.
- **C3 BLOCKED:** 0/106 ADMITTED; signed V2.1 snapshot, Gold/RC1/QREL, production index, release and deployments unchanged; PR #9 remains Draft.

**Reproduction:** Local operator inputs must be original SHA-pinned RAW; use `load_v22_staging` and `V22StagingCorpus.ingest`, inspect finding codes and locator kind/page. Source scans must not be silently OCR-indexed. The temporary source-only CI export step used to run this local QA was removed in commit `4ef51014f4017490fb625889e0d9e222507330a5`. No original bytes committed.

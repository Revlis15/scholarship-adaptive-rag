# ScholarLens V2.2 — Batch 18: five original Erasmus/Ruse and FaMI DOCX template preflights

**Date:** 2026-11-12. **PR:** #9 Draft; **C1/C3 unchanged**, no approvals. Exact original DOCX bytes from Source Manifest/Drive, no applicant submissions.

## Verified immutable DOCX and OOXML/rendered structure

All 5 original DOCX files passed independent SHA-256 comparison with the existing Manifest, opened as valid OOXML ZIP containing `word/document.xml`, and were rendered with the canonical DOCX renderer. 17 pages were generated; first and last pages of each document were visually sampled. These are **structural source-scope** checks only, NOT all-table-cell/typed-locator ParserService QA.

| Source | Raw SHA-256 | Original bytes | Rendered pages | Nonempty top-level paragraphs | Top-level OOXML/Word tables | Source role |
|---|---|---:|---:|---:|---:|---|
| `V22A-017` | `c2374cc5ad51d67e095ab443b595bedb1eca4e3933e2d0738b24dcc3f1e2ffc8` | 48,389 | **2** | 19 | **11** | University of Ruse incoming Erasmus application **blank template**, header academic year 2026–27. Contains personal-data fields for candidate completion, no eligibility/award authority by itself. |
| `V22A-018` | `9ae6de4381ae35755f716a38dac05f46776a927b11301104ad7e759cbcc511ba` | 68,624 | **7** | 22 | **13** | Online Learning Agreement for Studies **blank template**; Erasmus 2021–27 template programme period is not a separate 2026–27 scholarship call. |
| `V22A-019` | `117256837d3e418ac4276e45432a9327442b0c261ad5219d323541b93d842439` | 60,027 | **5** | 11 | **11** | Erasmus+ KA171 International Mobility Learning Agreement for Studies **blank template**, not a grant award notice. |
| `V22A-020` | `e9db531fac635d649f5f23fddc656c1009e0c5e8ad9775c85a8455924d6ca275` | 15,536 | **1** | 13 | **1** | Erasmus mobility candidate **declaration blank template**. Mentions cumulative mobility limits in specimen declarations; must not override issuer eligibility rules. |
| `V22A-026` | `0868ce1a811f6af924bc7803f398ad8cb8bb6d3792f172676153cc2d51a1a89c` | 28,513 | **2** | 32 | **2** | HUST Faculty of Mathematics & Informatics scholarship application **generic blank specimen**; scholarship name is an unfilled placeholder. Example family-member names and personal-data field labels are sample values, not real participant records. |

### Explicit privacy and programme-role guards

**FORM_TEMPLATE_ONLY** / **SUPPORTING_APPLICATION_INSTRUCTIONS**. Do not index blank applicant cells, passport/ID/contact fields, sample household details, signature fields or example names as student records. Do not instantiate a new Ruse/FAmi scholarship solely because the form exists. Template structural/field requirements may eventually be cited only after explicit publication approval and privacy/redaction QA.

All four Ruse sources support the same Erasmus+ KA171 mobility workflow as the previously reviewed University of Ruse programme (existing other issuer sources); they are **not** four unique awards, nor authoritative proof of award amounts, HUST nomination slots, current application windows, or completed student participation. `V22A-026` similarly cannot establish the name of a particular funding round from its blank field.

### C2 and C1 gates

- **SHA verified:** 5/5; OOXML structure readable: 5/5; rendering succeeded: 5/5; **17 pages** generated; **38** top-level tables across five templates.
- No source-bound `ParserService → QA → PREVIEW` was run for these five. **C2 actual: NOT_RUN.** No per-table-cell typed locator claim or table semantic PASS. Complex Learning Agreement tables need separate cell-level QA if ever included.
- **C0 role proposal only:** FORM_TEMPLATE_ONLY; no programme_cycle additions. **C1 owner publication/privacy review remains open; C3 remains 0/106 ADMITTED.** No corpus, index, V2.1 signed snapshot, QREL/Gold or production deployment changed.
- Distinct source-scope count **75→80 of 106**, leaving **26** unscoped; this is NOT an 80-source readiness/admission claim.
- Original DOCX and document rendered PNGs retained only in local QA workspace, not committed. Sanitized structure metrics SHA-256: `78a656195dbed6bee1602de07fce98eec0fe36c2cce95643e020422093c19071`.

**Next:** continue remaining 26 source-scope preflights; apply explicit privacy masking regression to all surfaced texts; prioritize PDF/DOCX table provenance and source-specific C1 policies before admission.

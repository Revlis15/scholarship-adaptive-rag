# ScholarLens V2.2 — C0/C1 owner closeout and C2/RC1 blocking queue

**2026-11-12.** The full set of 106 raw sources has a bounded source-scope and SHA audit, not corpus-ready approval. Manifest tab 193 reports **51 source families, 49 provisional distinct C0 identifiers, 26 core programme families previously reviewed at C1 with unresolved gates, 15 P0 evidence holds**. These old programme-family counts must not be treated as 106 distinct awards.

**No automatic approval:** C0 identity/signoff, C1 source edition/field permission, C2 actual ParserService+privacy, C3 admission/snapshot and retrieval evaluation are separate gates. Current C3 admitted sources: **0/106**. This queue is for owners to dispose of explicitly.

## Decision and engineering blockers

| Gate | Risk | Subject | Exact decision/evidence required | Owner | State |
|---|---|---|---|---|---|
| `G01` | `P0_ISSUER` | Niigata 2027 MEXT conditional grant | Freeze adopted MEXT scheme + final 2027 call and actual submission deadline; slide says XX Nov | SOURCE_STEWARD/ISSUER | `HOLD_DRAFT_OCT2026` |
| `G02` | `P1_DOC_PARSER` | Ruse DOC is valid OLE; HUST edition and link unresolved | OLE SHA PASS, antiword+LibreOffice 5p, 134 codes; run actual DOC table locator/parser regression; obtain HUST 2025/26 title vs 2026/27 body and wrong application link correction. [Erratum](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_RUSE_OLE_DOC_ERRATUM_AND_COURSE_QA_20261112.md) | PARSER_OWNER/HUST_OWNER | `HOLD_C2_DOC_TABLE_AND_C1_PUBLISHER` |
| `G03` | `P0_ISSUER_CONFLICT` | UPVD third call issuer guide & dates | Acquire canonical issuer 13p SHA; resolve 19Apr/20Apr and 6mo/10mo; keep 4th call separate | ISSUER_OWNER | `HOLD_13P_BINARY_AND_DATES` |
| `G04` | `P0_FINANCIAL_POLICY` | ICCR ex-India travel HRA deduction conflict | **All guides provide monthly HRA**; only excess ex-India travel deduction conflicts. HLK010 p10 + HLK022 p9 deduct stipend AND HRA, HLK019 p12 explicitly excludes HRA. Obtain signed ICCR effective-date clarification; no 2-v-1 choice. [Delta](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C1_ICCR_HRA_EXINDIA_AND_ACTOR_DATES_20261112.md) | ICCR_ISSUER_OWNER | `HOLD_EXINDIA_HRA_POLICY_EDITION` |
| `G05` | `P1_ISSUER_ACTOR` | ICCR A2A revised vs Hanoi/HCM local deadlines and age limits | Rendered ICCR timeline shows revised 22Apr A2A; Hanoi 15Apr dossier not amended on record; HCM 24Feb letter has older 30Apr online/5May paperwork and age 40/50 vs general 35/40. Obtain mission- and scheme-level corrections; not interchangeable. [Delta](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C1_ICCR_HRA_EXINDIA_AND_ACTOR_DATES_20261112.md) | ISSUER_OWNER | `HOLD_LOCAL_DATE_AND_SCHEME_AGE_ACTOR` |
| `G06` | `P0_TABLE_STRUCTURE` | SEOULTECH scans and study-level matrix | Page-level scan verification, row/column x-o eligibility, dates; never infer all majors eligible | C2_ENGINEER/C1_OWNER | `HOLD_NO_TEXT_LAYER` |
| `G07` | `P1_TABLE_EDITION` | ICCR university/course megacatalogue | 100-page list row/column typed locators; check AY2026-27 current enrolment vs 2023-24 legacy list | SOURCE_STEWARD/C2_ENGINEER | `HOLD_ROW_VERSION` |
| `G08` | `P1_SOURCE_EDITION` | AOTULE 2027 funding and historical cycle controls | 2027 allowance undetermined, circa JPY2000/day reference 2026 only; exclude sample names | C1_OWNER | `HOLD_2027_AMOUNT` |
| `G09` | `P0_DEDUP` | CCU INTENSE vs TEEP programme separation | Confirm award tracks/2027 call; never import TEEP USD500/month into CCU INTENSE master's | C0_PROGRAMME_OWNER | `HOLD_FAMILY_RELATIONS` |
| `G10` | `P1_AUDIENCE_CYCLE` | Historical posters & blank forms | Do not turn posters/forms into extra programme IDs; distinguish Fulbright FLTA from master's, age/target groups | C0_PROGRAMME_OWNER | `HOLD_TARGET_AUDIENCE` |
| `G11` | `P0_PRIVACY` | Phone/person masking across public outputs | Run end-to-end masked preview, retrieval snippets, citations, tab history and server logs for phone/email/passport/form examples | SECURITY_OWNER/C2_ENGINEER | `HOLD_DEPLOYED_CHECK` |
| `G12` | `P0_ENGINEERING` | C2 parser runtime and typed provenance | Run exact 106-file source-specific ParserService QA + PY312 parity, table/bullet locators, policy root boundaries, preview fixtures | C2_ENGINEER | `HOLD_REAL_RAW_C2` |
| `G13` | `P0_PUBLICATION_GATE` | Publication approval granularity | Record source/edition/field publication authorization before public previews and index; parser PASS insufficient | CORPUS_OWNER/SECURITY_OWNER | `HOLD_SOURCE_FIELD_APPROVAL` |
| `G14` | `P0_RELEASE_GATE` | C3 admission, index and evaluated RC1 | Only after C0/C1 owner signed and actual C2 passed, create frozen C3 admission snapshot and run baseline/eval; do not merge PR9 automatically | CORPUS_OWNER | `NOT_ADMITTED` |

## Gate exit protocol

1. Each owner decision must cite the exact immutable `source_id`, SHA-256, publisher, edition, original page/element/table locator and validated individual claim. If a document is missing, malformed, contingent or contradictory, preserve HOLD; do not infer or silently correct it.
2. C2 technical PASS (where achieved) does **not** imply C1 scope authority or C3 admission. For image-only PDF, examples in forms, and table-layout cases, verify cell-level provenance and privacy before answerability.
3. Record a separate `APPROVED` or `REJECTED` owner decision per source/field only after required evidence and affected programme-family dedup review, then generate an immutable public candidate snapshot and evaluate it against RC1. Do not modify signed V2.1 artifacts.
4. PR #9 stays **Draft**, without merge, deploy, index mutation or public-chat publication while these gates remain.

Evidence: [Source Manifest](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit), [B19-22 26-file preflight](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_BATCH19_22_FINAL26_SOURCE_PREFLIGHT_20261112.md), [B17 ICCR conflict](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_BATCH17_ICCR_PDFS_HRA_POLICY_CONFLICT_20261112.md).

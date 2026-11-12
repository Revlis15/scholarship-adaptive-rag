# ScholarLens V2.2 — Batches 19–22: remaining 26 original RAW source scope checks

**Date:** 2026-11-12. **Repository:** Revlis15/scholarship-adaptive-rag, PR #9 **Draft**, no C1/C3 approval. **Scope:** independent SHA and raw-format/source-role preflight; no local ParserService QA for this batch, no index or release mutation.

## Coverage and immutable source verification

- These 26 IDs are the exact set difference: Manifest tab `84_V22_RAW106_FILE_AUDIT` **106** source IDs minus the C2 source-scope evidence tabs `204, 207, 211, 213, 215–229` **80** distinct IDs. **80 + 26 = 106/106** sources now received a bounded, raw-source scope review. Historical C1 claim QA and actual C2 ParserService remain separate gates.
- All **26/26 original SHA-256** recomputed from fetched, original bytes equal the Manifest; there was no digest substitution and no raw source reconstitution.
- File families: 10 PDFs (138 total pages; 127 pages with >80 extracted chars, **9 scanned-only pages**); 7 promotional/supporting images; 4 DOCX (13 rendered pages, 27 top-level tables); 1 Excel workbook (2 sheets); 1 PPTX saved under `.zip` (1 rendered slide); 1 valid legacy OLE `.doc` (5-page 2026/27 course catalogue; see correction); 1 ZIP with 2 DOCX blank forms; 1 HUST notice-list HTML.
- PDF samples were rendered (first, middle, last); **all nine scanned-only PDF pages were rendered and representative images visually inspected for triage. This was not OCR, exhaustive per-page or cell-level provenance QA.** Four DOCX documents were rendered, with first pages visually checked, and the one-slide PPTX was rendered and checked. No student data was submitted or saved into a corpus.
- Local structural metric JSON SHA (not committed due to source text/private placeholders): `f787ceda7cf55fa9af44b0b81ddcc2dfeb1adc801b0b3b4966a7fe3b261e3b6a`.

## Source classification for the final 26

| ID | Source role and observed original structure | Key HOLD / guard |
|---|---|---|
| `V22G-010` | SUPPORTING_YEUNGNAM_TRACK — 11p Korean Yeungnam University R&D track details | `KOREAN_ONLY_RULES_REQUIRE_ISSUER_TRANSLATION` |
| `V22G-011` | SUPPORTING_NATIONAL_GKS_POLICY — 71p national 2026 GKS graduate-degree guidelines | `NOT_YEUNGNAM_SPECIFIC_RND_AWARD` |
| `V22G-029` | SUPPORTING_HISTORICAL_FLTA_POSTER — 1008x1260 FLTA 2027-28 poster; 8Jul2026 deadline printed | `TEACHING_ASSISTANT_NOT_STUDENT_EXCHANGE` |
| `V22G-030` | SUPPORTING_HISTORICAL_MASTER_POSTER — 1008x1260 Fulbright Masters 2027-28 poster; 15Apr2026 deadline printed | `NOT_SAME_AS_FLTA_PROGRAMME` |
| `V22G-031` | SUPPORTING_CCU_INTENSE_PROMO — 1089x750 CCU INTENSE masters 3-track promotional image | `NOT_TEEP_AND_NO_ENFORCEABLE_FUNDING_FROM_POSTER` |
| `V22G-032` | SUPPORTING_SGLYOON_PROMO — 1090x1176 HUST Soon-Gil-Yoon 2026 grant poster | `YEAR_2026_ONLY_DATES_EXPIRED` |
| `V22G-033` | SUPPORTING_YEUNGNAM_PROMO — 792x608 Yeungnam 2026 R&D promotional graphic | `NOT_MASTER_GRANT_TERMS_SOURCE` |
| `V22G-057` | FORM_ARCHIVE_ONLY — Valid ZIP; two DOCX blank Taiwan Merchants postgraduate scholarship application forms | `NOT_NEW_PROGRAMMES; NO_COMPLETED_APPLICATIONS` |
| `HLK-003` | SUPPORTING_AOTULE_2027_BANNER — 1900x1147 AOTULE 2027 institutional banner | `NOT_A_STIPEND_GUARANTEE` |
| `HLK-004` | PRIMARY_CANDIDATE_GUIDELINE_EDITION_2026 — 11p 2026 OUICP application guidelines; entry Dec2026 | `OUICP_NOT_OUICP_S; DECC2026_NOT_GENERIC_2027` |
| `HLK-005` | FORM_TEMPLATE_ONLY — 4 rendered pages, 14 tables OUICP 2026 application form | `BLANK_APPLICANT_AND_PASSPORT_FIELDS` |
| `HLK-014` | TECHNICAL_NOTICE_INDEX — CTT list page, 54 anchors; timetable notice aggregation; not article body | `NO_AWARD_RESULTS_OR_CLAIM_ROOT` |
| `V22A-002` | PRIMARY_CANDIDATE_SCAN — 3p scanned CIED/SEOULTECH 2027 official call; zero text layer | `FULL_PAGE_OCR_AND_SPAN_PROVENANCE_HOLD` |
| `V22A-003` | SUPPORTING_MAJOR_MATRIX_SCAN — 2p image-only SEOULTECH major vs study-level matrix | `ROW_COLUMN_RELATIONS_NOT_MACHINE_QA` |
| `V22A-004` | FORM_TEMPLATE_ONLY_SCAN — 2p scanned SEOULTECH blank application form | `NO_TEXT_LAYER_AND_FORM_PRIVACY_GUARD` |
| `V22A-005` | SUPPORTING_UST_ISSUER_GUIDANCE — 26p UST 2026 Fall admission guidelines; 24 text-bearing pages | `OTHER_2_PAGES_REQUIRE_VISUAL_QA` |
| `V22A-006` | FORM_TEMPLATE_ONLY — 5 rendered pages, 9 tables KITECH admission form | `NO_C1_AWARD_ELIGIBILITY_FROM_FORM` |
| `V22A-007` | SUPPORTING_UNIVERSITY_COORDINATOR_GUIDE — 3p Netherlands-SEA Semiconductor Talent Programme 2026 institutional package | `EVENT_AUG2026_AND_PARTNER_NOMINATION_SCOPE` |
| `V22A-009` | FORM_TEMPLATE_ONLY — 3 rendered pages, 2 tables HUST postgraduate funding annex forms | `ANNEX_TO_2022_POLICY_NOT_2026_AWARD` |
| `V22A-015` | FORM_TEMPLATE_ONLY_XLSX — AOTULE 2027 Excel sample Application Form and CheckList; 2 tabs | `WORKBOOK_HAS_EXAMPLE_PERSON_NAMES` |
| `V22A-016` | SUPPORTING_RUSE_2026_27_COURSE_TABLE — 318976-byte valid CFB/OLE Word .doc, 5 rendered pages, 134 coded course rows; extra ZIP theme assets only | `PRODUCTION_DOC_TABLE_LOCATORS_NOT_RUN` |
| `V22A-021` | CONDITIONAL_DRAFT_GUIDELINES — 7p Niigata 2027 application guideline; explicitly Oct2026 DRAFT | `MEXT_ADOPTION_DEC2026_PENDING_PROOF` |
| `V22A-022` | SUPPORTING_CONDITIONAL_NIIGATA_POSTER — PPTX disguised as ZIP; valid one-slide Niigata 2027 flyer; X X Nov deadline | `MEXT_EXPECTED_ONLY_AND_DEADLINE_PLACEHOLDER` |
| `V22A-023` | SUPPORTING_IITGN_ADMISSION_POSTER — 1520x1900 IIT Gandhinagar 2026-27 semester II poster; deadline 25Oct2026 | `FELLOWSHIPS_CONDITIONAL_NOT_ALL_STUDENTS` |
| `V22A-025` | FORM_TEMPLATE_ONLY — 1 rendered page, 2 tables Tran Dai Nghia scholarship form with fictitious example family names | `NOT_A_RECIPIENT_LIST_OR_RESULT` |
| `V22A-028` | OFFICIAL_CALL_SCAN — 2p scanned 190/VNCCCT mathematics support notice; deadline 15Sep2026 visually on p1 | `NO_TEXT_LAYER_PAGE_LEVEL_MANUAL_LOCATOR_ONLY` |

## Distinct high-risk issues requiring explicit decision

1. **Niigata 2027 award NOT confirmed:** `V22A-021` original PDF **p1–7** repeatedly labels itself **Draft (as of Oct 2026)** and states MEXT must adopt the proposed programme by **Dec 2026**. `V22A-022` one-slide source likewise says scholarship **Expected**, conditional upon MEXT adoption, and the application deadline is an explicit placeholder **XX November 2026**. Therefore no guaranteed scholarship, final amount, exact deadline, or approved 2027 offer can be published until a subsequent signed official edition is frozen and verified.
2. **Ruse correction (critical erratum):** Earlier ZIP-only diagnosis was false. `V22A-016` is a **valid legacy Compound File Binary Format / OLE Word .doc** (318,976 bytes, SHA preserved); the apparent ZIP members are theme assets and the missing `word/document.xml` is normal for `.doc`. `antiword` extracts the 2026/27 course table and LibreOffice renders 5 pages with 134 unique course codes; 6 coded row/semester examples checked. See [full correction](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_RUSE_OLE_DOC_ERRATUM_AND_COURSE_QA_20261112.md). Actual ParserService DOC row-level provenance is NOT_RUN; the HUST 2025/26 title versus 2026/27 body and wrong DiscoverNUS application link still require issuer/owner action.
3. **SeoulTech scans / Mathematics notice:** `V22A-002/003/004` (3+2+2 p) and `V22A-028` (2 p) comprise **9/9 image-only PDF pages**. `V22A-003` is a major-by-level table whose `o/x` per-cell relationships need original-image locator QA. `V22A-004` is a blank student form. `V22A-028` original p1 visually advertises a **15 Sep 2026** institution-level submission deadline, not an ongoing applicant deadline. No OCR or ParserService PASS was run.
4. **Edition and actor boundary:** `V22G-011` is the 71-page national GKS 2026 graduate guideline; `V22G-010` the 11-page Korean-language Yeungnam R&D track document; `V22G-033` only a flyer. They are not three independently funded programmes. `HLK-004/005` are the **2026 OUICP** guideline/form (December 2026 intake), not OUICP-S and not evidence of a separate 2027 funding cycle; neither should be merged with Osaka OUICP-S.
5. **Historic marketing != current admissions:** Fulbright FLTA and Master's posters show different schemes/deadlines (8 Jul and 15 Apr 2026); `V22A-023` IITGN is semester II 2026–27 with poster deadline 25 Oct 2026; `V22A-007` was a 3–14 Aug 2026 institutional programme; `V22G-031` CCU INTENSE banner is not TEEP and has no binding amount. Preserve exact issuer/year and no live-open inference.
6. **Privacy:** Ruse/UST/OUICP and HUST blank application forms, zipped Taiwan Merchants forms, AOTULE example spreadsheet, registration placeholders, and public contact numbers are **not approved candidate records**. Do not index example names, family members, passport/phone/email fields or any form-submitted personal data; independently regression-test all public preview, AI citations, search snippets, session history and logs.
7. **Technical index:** `HLK-014` is a CTT **list of notices** (54 anchors), not the substantive KKHT pre-eligibility article or award result. No programme ID should be inferred from index entries.

## Complete source hash register (this batch only)

| Source ID | Bytes | SHA-256 (manifest = recomputed original) | MIME declared |
|---|---:|---|---|
| `V22G-010` | 1457963 | `8a7747fe56b3249bba89e93c3ae7dfc3100c5945541332ced599733e03d1dff1` | `application/pdf` |
| `V22G-011` | 827055 | `f98c67381fcdfc8a2c71b025c8d54635cab4883e7c657b517d3520c0eba38c5f` | `application/pdf` |
| `V22G-029` | 802580 | `8e0f00e253d5a6de1abcb759f206e7faa05dad736d3f64df32bbac326baaedc8` | `image/png` |
| `V22G-030` | 1243690 | `c2c168a988ed7a347f0c83a0fc815b44b0e0e9af4a73254a95129f1b2b9f9943` | `image/png` |
| `V22G-031` | 309951 | `81b7f4fe9bf20d87d3cb8e52b9e9fee3f2f316dbd39dfe82efa455be0b6cdfe6` | `image/png` |
| `V22G-032` | 478757 | `a2769fd3050fcf35184ef214ae5fd0600140f7231eacade88530fb9253a5c8f6` | `image/png` |
| `V22G-033` | 130744 | `87cf216962853c9ce8af6fd025598ae9ccbf77c8e31afd32e48461a02844c34b` | `image/jpeg` |
| `V22G-057` | 42320 | `f028142c905b057668fd62ea99ea6f4d3a377895bf0c3381e29c1a84fa391f0e` | `application/zip` |
| `HLK-003` | 702808 | `2c57be5d10718cfa0fb06268eba04117c7854751ddcf7336f12a7f9c022c0d84` | `image/png` |
| `HLK-004` | 1272516 | `fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3` | `application/pdf` |
| `HLK-005` | 49489 | `12f363fe1cbff68aa6392be920b6460dfac0bfe64fef9e3cf2c9a63cd4b7ff45` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `HLK-014` | 21980 | `bc17ca27db2e532b642491cb301d861055ebff06cf0ee30ac2b071290625b727` | `text/html` |
| `V22A-002` | 257997 | `2db3a326edaffbbc00bbfed7a3854cac609fd2392c6ef2c2da9f2ff4863824aa` | `application/pdf` |
| `V22A-003` | 136848 | `6bb527ec4f106965afd3e62cc99f588be9b4b0b3293514f76e1f06c59d36bfdd` | `application/pdf` |
| `V22A-004` | 113584 | `85ea8e4369f88ef6db7288a71f9fbcb55e9371fc9d8815b2d6ccd05a1d43b659` | `application/pdf` |
| `V22A-005` | 335606 | `2f27cb24c4b833442779e1d873eba953a697c30ce388006fecfd0cb00ef19c83` | `application/pdf` |
| `V22A-006` | 113991 | `c2a50ab73fa7677ba1eae959c84c6bd982fa8b8cc4cfddf090a7501d27b119e7` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `V22A-007` | 212777 | `7cbc5532c74017e530f5d6ab428c8a945a7fe540119f1633d0efb6721b81c682` | `application/pdf` |
| `V22A-009` | 56385 | `868ac31c7ff60c42b997ce2c4bab9620ea61bb5db49e63f657ffef76d026d3a9` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `V22A-015` | 24831 | `9cfc8233e2a40eb6be511e5ce9af5504aaea71db15351f6079c655c561613ef8` | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` |
| `V22A-016` | 318976 | `275cd5582cdff4d132fea27a434cee04ff3a53fd71aa1f4b6821027f7907cdfa` | `application/octet-stream` |
| `V22A-021` | 526768 | `3c9faf766be343cf3e116489294a5c0ce9c4c13826af004bc59e1ec9da7396d0` | `application/pdf` |
| `V22A-022` | 1074106 | `3db1a26fa7366f1e70050d631b92e3827e065500a7fc2b79bd1dd80f04b70935` | `application/vnd.openxmlformats-officedocument.presentationml.presentation` |
| `V22A-023` | 3091348 | `058f80b0ec90d89e16235b39dbc52bf263efcfbac90f1eae59aa3185853e6736` | `image/png` |
| `V22A-025` | 44259 | `92044f3dba469ffc5eb7d79a238f0d3e242ce8aaf902861d6bb5a8c1d586af0b` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `V22A-028` | 159366 | `afdce3d254d477b2ba03e1e19a1520c1d2aa702b0d2fb932d9e027e32fb8a450` | `application/pdf` |

## Gate status / next phase

- **C0:** Bounded source-role preflight completed for 106/106 files, including exclusion/negative-control statuses; this is *not* owner source-role signoff. 26 newly scoped originals are NOT 26 new programmes.
- **C1:** Owner approval still pending; specifically Niigata MEXT adoption, Ruse HUST edition/link mismatch, edition conflicts, actor-specific deadlines, eligibility, and scanned tables remain **HOLD**.
- **C2:** For these 26 original sources, **`NOT_RUN`** through full ParserService→typed locators→PREVIEW. Raw binary hash, PDF text count and document visual check are NOT claim-level parser QA or privacy masking tests.
- **C3:** **0/106 source admissions** unchanged, no V2.1 signed snapshot, index, baseline, Gold, QREL, public site or `main` release modifications.
- Proceed to owner-ready C1 conflict/approval package and source-specific PDF/Office parser QA. Keep PR #9 **Draft**. Verify CI separately.

**Manifest evidence:** https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit .

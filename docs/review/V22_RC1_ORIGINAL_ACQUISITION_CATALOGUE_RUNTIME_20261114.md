# ScholarLens RC1 - original RAW acquisition and ICCR runtime checkpoint

Date: 2026-11-14 (Asia/Bangkok). Status: **WORK INCOMPLETE / C2 PARTIAL-HOLD / C3 0/106**.

## Concrete results

1. **DiscoverNUS Semester 1**: captured two exact original public files, archived in the private corpus folder. The HTML is 80,965 bytes, SHA-256 `ae02acaccec69788a7bba0b8611ba41d7b45d86147af582281acd1a3464c0efd`. The one-page Areas PDF is 188,051 bytes, SHA-256 `d4bb963ac82bd233ce239d1a611020256aa0d88b0946eb5eda6527318582ddc4`. The published call and PDF were read; the PDF was rendered. Fourteen HTML-scoped claim records and three PDF-scoped records now have actual RAW hashes. The existing two historical/cycle controls are unchanged. New files remain a **supplement outside the frozen 106**, pending controlled source ID registration and source-specific ParserService/citation review. No owner or publication authority is inferred.
2. **UPVD third call**: direct download of the HUST URL is 396,337 bytes, SHA-256 `e7589c25aa58d17496f4ef587126fd38ceda76f93896d1324b5e0db110a8326c`, exactly registered `V22G-054`. It has **9 physical pages**, not the complete 13-page edition sought in prior web evidence. Physical p3 / printed p4 lists Vietnam 4x6 months +2x10 months, while physical p5 / printed p6 says Vietnamese students can stay one semester. Physical p7 / printed p7 gives online applications 25 February-19 April 2026. These are original-source conflicts; no duration correction or new deadline was inferred. Full-issuer acquisition remains open.
3. **ICCR HLK-009**: added an isolated source-SHA-bound staging adapter and replayed the actual original 100-page PDF through `load_v22_staging -> ParserService -> SourceQualityService`. It emits **100 tables, 1,951 sequential course rows and 19,510 course cells**, plus the ten printed header cells. All course-cell physical-page/bboxes agree with the independent archived reviewer grid within 0.02 pt. This advances the earlier stand-alone geometry audit to actual application runtime evidence; source QA remains **HOLD**.
4. **Tracker reconciliation**: preserved existing Osaka HLK-004 v5 pinned C2 PASS and AOTULE V22A-014 original-SHA text-only PASS in tab236. ICCR HLK-019/022 prior source technical PASS remains valid within its measured scope. No admission or field-publication signature is changed.

## Source-bound implementation and measured limitations

`v22_pdf_iccr_catalogue.py` reads original narrow rectangle rulings, keeps printed header rows and continuation rows distinct, assigns glyphs by cell centre and retains cell bboxes in TableGeometry. Source SHA, 100-page count, 10-column grid and sequential serial count are checked; drift produces a hold. Unknown editions emit no blocks. The staging loader binds the key only to HLK-009 and prevents other parsers from bypassing that source binding. It does not change shared V2.1 extraction.

Measured original-source findings:

| Finding | Count / disposition |
|---|---|
| Course row serials | 1..1951, no missing/duplicate |
| Course cell bboxes vs reviewer QA | 19,510 match; zero mismatches |
| Border nonspace glyphs | 53 CRITICAL, same 53 source serials as prior audit |
| Printed blank Eligibility | serial26, retained empty / NOT_STATED; never inherited |
| Normalized cell-text differences vs PyMuPDF reviewer extraction | 39 cells; unresolved |
| Additional difference serials outside prior border set | 444,445,449,455,713,968,1258,1298,1733 |
| TABLE_CELL_WITHOUT_HEADER | 19,520 CRITICAL; current adapter does not claim validated header lineage |
| UNRESOLVED_FOOTNOTE_MARKER | 6 CRITICAL |
| Cross-page header lineage | 1 explicit CRITICAL hold |
| Document total | 19,580 CRITICAL, 1 INFO; overall HOLD |

The header count includes printed header slots themselves under current QA. It is a measured contract limitation, not 19,520 independently proven content errors. No findings were suppressed to obtain PASS. Current HeaderRef lacks a cross-page source locator: inventing header rows on continuation pages would destroy original provenance. A future representation or reviewed source-specific mapping is needed.

Crops of original rows26,154,1503 were inspected. Row26's eligibility is genuinely blank. At row154 the Stream/Course boundary intersects adjacent text; row1503 shows the clipped final stream glyph. Neither extractor's label is treated as an authoritative semantic correction. The 39 text differences require review in addition to the known geometric exceptions. A cell coordinate match does not establish the text's semantic correctness.

## Verification and evidence

- Local runtime: Python3.12.14, pdfplumber0.11.10, pypdfium2 5.14.0, pydantic2.13.4. This satisfies the project Python range, but is not identical to prior Python3.12.13/pydantic2.14.1 replay environments; no cross-runtime parity claim.
- Focused catalogue/ICCR/staging plus Osaka/scan/privacy regression: **86 PASS, 3 SKIP** (private phone fixtures absent). Ruff check and formatting PASS. Mypy on the changed source modules PASS. Full backend and Web suites not run in this partial checkout.
- All 148 restored source/test/config files were checked against their Git blob SHA at base `6f40c55eb7d3c5f4cea6f304cb327911dc517e4b` before editing. A transport trailing newline was removed only when the resulting blob matched. This is a verified partial source checkout, not a complete git clone.
- Base-head GitHub CI run43452698206 reports five failed jobs and cross-OS skipped. Returned step lists were empty and job-log fetch returned404; the root cause is **UNKNOWN**, not an established code failure. New commit CI must be checked separately.
- Sheet: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit
- RAW supplement: https://drive.google.com/file/d/17T7V7yZua3qiDziYQg644Rt6Jf5Oqc-1/view (ZIP SHA `3c1d4f884ade21ee24c9e453a8553ca0fe80da16e210e62e69e66eabcfff881f`).
- Private cell/runtime audit: https://drive.google.com/file/d/11AsAt9AT2Tz5J2YzMfBewFZsaTc3cuRj/view (ZIP SHA `1284b9ca8819139760507ee2f8ab4bfeac34f59bb7017b31cd3d49e39ec3c6b7`). No extracted source text is in its cell audit; only hashes, locators, findings and previews' hashes.
- Existing reviewer grid: https://drive.google.com/file/d/1lF79xei2Qj0FDySzl0aeDSrlKUU5TaMQ/view (ZIP SHA `a9952aac83550637ab57d10a5e2048996a4576e482aee4c0ef63d51c2188404b`). Reference JSON SHA `4d1ce939f5ee4e5ea6056f9a004c4d47800a8b45af8c832517ad79c5ea7bf59f`.
- Source original: HLK-009 SHA `091a8799fe837e135861116a2bad0b0cafbaaf8b1eb565fcc811f6000f1c0d0b`, 884,036 bytes, rechecked before runtime.

## Canonical tracker changes and readback

Only existing tabs are updated: 251 rows2-3 raw acquisition and row12 UPVD re-download; 252 seventeen source-scoped claim rows' evidence/SHA/gates; 236 M58 (Osaka), M61 (catalogue), M81 (AOTULE); 239 H8 G07 prerequisite. All **92 written cells** were read back and matched. Existing note histories are retained where edited. No extra tracker tab was created. Owner/steward approval and C3 columns remain unchanged. Source count remains106 registered plus2 unregistered supplemental RAW candidates.

## Programme and release status

Existing 51-family proposal:38 programme candidate groups (26 bounded C1-review candidates,10 source-identity holds,2 primary-source-role/registration holds),9 supporting/reference groups and4 proposed exclusions. These are proposed scope dispositions, not 38 approved programmes. DiscoverNUS RAW capture closes a byte-acquisition blocker, but its primary role is not yet integrated into the frozen registry. The programme count does not increase.

C1 issuer conflicts Niigata, UPVD and ICCR remain open. G07 catalogue remains C2 HOLD. G11 public API/UI/log privacy and G13 source/field authorization remain HOLD. C3 stays0/106. This batch does not establish a complete RC1 candidate snapshot or evaluation readiness; source manifests, canonical records and claim-QREL still need reconciliation for all qualified candidates. No production index, Gold/threshold, merge or deployment was performed.

## CI follow-up: platform prerequisite confirmed

The authenticated GitHub run summary for [run43547527073](https://github.com/Revlis15/scholarship-adaptive-rag/actions/runs/43547527073) was inspected in the browser. All five failed-job annotations state that the jobs **were not started because recent account payments failed or the spending limit must be increased**. Cross-OS comparison was consequently skipped. This confirms a GitHub account billing/spending prerequisite, not a test failure from executed code. No billing/payment setting was changed. The account owner must resolve that prerequisite; then rerun CI and inspect actual lint/type/test results. Local 86 PASS /3 SKIP does not substitute for the unexecuted CI matrix.

Implementation checkpoint commit: `12602a31c21530e0e4829df739a6a4f75a10cd50`; branch ref was read back to that SHA. PR #9 remains Draft and unmerged. Repository metadata confirmed private visibility before the review documents were committed. The audit archive destination was verified as private and identical to the original reviewer QA archive folder before retry; the archive then saved successfully.

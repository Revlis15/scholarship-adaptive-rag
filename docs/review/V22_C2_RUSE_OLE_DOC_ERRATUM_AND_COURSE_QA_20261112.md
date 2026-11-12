# ScholarLens V2.2 — Correction: Ruse V22A-016 is a valid legacy Word .doc

**Date:** 2026-11-12. **Purpose:** public correction to previous B19–22 preflight and owner queue G02. No C1 approval, C2 production ParserService PASS, C3 admission, or release decision.

## False prior diagnosis (retracted)

The previous report incorrectly claimed the 318,976-byte `V22A-016` was an incomplete ZIP containing only OOXML theme assets and missing `word/document.xml`. This inference is **false**: standard OLE Word .doc does not require `word/document.xml`. The last five ZIP-compatible theme entries are embedded/appended content and do not determine the primary file type. Reacquisition due to alleged byte corruption is NOT warranted.

## Original-byte checks / reproducible examination

- Original `V22A-016__foreign-language-courses-for-incoming-students-2026-2027_1.doc`: **318,976 bytes**, SHA-256 `275cd5582cdff4d132fea27a434cee04ff3a53fd71aa1f4b6821027f7907cdfa` = Manifest.
- First 8 bytes `D0 CF 11 E0 A1 B1 1A E1` are the valid Microsoft Compound File Binary Format (OLE/CFBF) signature, not a ZIP header; `file` identifies a Microsoft Word composite document and metadata showing 5 pages.
- `antiword` produces **269 visible text lines / ~20,896 characters** including recognizable `2026/2027` heading and multi-column course table; `LibreOffice Writer` successfully converts the exact 318,976-byte original into a **5-page PDF**.
- Layout-preserving `pdftotext -layout` on the conversion includes **134 unique course code occurrences** (consistent with previous C1 tab120: 95 bachelor + 17 additional + 22 master). These are source-structure observations, not full semantic equivalence of all 134 rows or production parser QA.
- University of Ruse faculty official website publishes its **2026–2027** course list in PDF: https://www.uni-ruse.bg/en/faculties/FEEA/Documents/Foreign%20language%20courses%20for%20incoming%20students-2026-2027.pdf . The institutional Erasmus page links the 2026–27 edition: https://erasmus.uni-ruse.bg/en/?cmd=cmsPage&pid=29 . Official PDF values independently corroborate sampled code, title, ECTS and semester flags, but do **not** prove both binary files are identical.

## Six typed row samples checked against the converted DOC and current source catalogue

| Code | Course | ECTS | 1st semester | 2nd semester | Locator |
|---|---|---:|---|---|---|
| S01604 | Mathematics 1 | 6 | YES | YES | DOC converted PDF page 1, bachelor |
| S00755 | Short Circuits | 5 | YES | **NO** | DOC converted PDF page 2, bachelor |
| SB17681 | Design and Technology of Electronic Systems | 6 | **NO** | YES | DOC converted PDF page 2, bachelor |
| S03067 | Databases | 6 | YES | **NO** | DOC converted PDF page 2, bachelor |
| SM12981 | Photovoltaic energy systems and farms | 7 | YES | YES | DOC converted PDF page 5, master |
| S00313 | Computer Vision | 8 | YES | YES | DOC converted PDF page 4–5, master |

**Row-level guard:** Sampled positive/negative semester flag relationships are preserved by `pdftotext -layout`, but broken column wraps exist (e.g., titles spanning multiple lines). RAG must use a typed table row locator, not free-text concatenation or arbitrary page sections. Verify page numbers / row indexes with the production parser before citation release.

## Latest publisher-index check (12 Nov 2026)

The publicly indexed HUST DPE original page (https://hust.edu.vn/vi/su-kien-noi-bat/hop-tac-doi-ngoai-truyen-thong/call-for-erasmus-ka1-credit-mobility-for-hust-students-angel-kanchev-university-of-ruse-bulgaria-2025-2026-654841.html) still exposes headline year **2025–2026** versus body **Spring AY2026–2027**, 2 undergraduate places, 4 months, EUR800/month and EUR1188 travel and 10 Oct 2026 deadline. This public corroboration does **not** resolve the year inconsistency or incorrect eHUST application href independently found in frozen HUC-003. No new HUST official publisher correction identified.

## Corrected gates

- **RAW integrity/format for V22A-016:** **PASS_VALID_OLE_DOC**, prior `REACQUIRE_ACTUAL_COURSE_DOCUMENT` removed.
- **C1 original programme call:** Still **HOLD** on HUST H1 year `2025–2026` vs body spring `2026–2027`, and incorrect Ruse application href matching a DiscoverNUS programme (previous tabs 118–119). The generic Ruse course catalogue is supporting evidence **only**, not a scholarship award or student nomination notice. These require publisher/owner determination, independent of correct DOC parsing.
- **C2 production:** **NOT_RUN** on original DOC through actual app ParserService/chunking/public preview, including typed per-row locators and privacy masking. Local antiword/LibreOffice success is NOT a production parser PASS.
- **C3:** **NOT_ADMITTED**. All owner publication gates and PR #9 Draft state preserved.
- **Change record:** Replaces erroneous G02 source-broken hypothesis; do not erase older recorded finding without this explicit erratum.

Source Manifest: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit

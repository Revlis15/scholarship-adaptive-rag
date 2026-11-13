# ScholarLens V2.2 — C2 G07: source-geometry QA on 1,951 ICCR course rows

Date 2026-11-13. **Non-admitting, source-bound review artifact; NOT complete ScholarLens ParserService QA, C1 authority or C3 approval.**

## Original file and archived QA pack

Original HUST-linked ICCR AY2026–27 universities_details.pdf, source HLK-009:
- Drive RAW: https://drive.google.com/file/d/1kNOJR_-zHYQQ5LL5Vfd9kmnehZlWPI4A/view
- 884,036 bytes; PDF 100 landscape pages; original SHA-256 091a8799fe837e135861116a2bad0b0cafbaaf8b1eb565fcc811f6000f1c0d0b (Source Manifest tab236 MATCH).
- Original PDF created on 27 Mar 2026, corresponding to HUST's published ICCR call.
- QA ZIP uploaded to same Source Manifest Drive folder: https://drive.google.com/file/d/1lF79xei2Qj0FDySzl0aeDSrlKUU5TaMQ/view
- ZIP bytes 324,357, SHA-256 a9952aac83550637ab57d10a5e2048996a4576e482aee4c0ef63d51c2188404b; includes derived 19,510 PDF point-box / text cells in JSON, CSV course rows, exactly 54 source exceptions, QA summary and reproducibility scripts. Does NOT include the original PDF or applicant data.

## Source-bounded extraction and geometry findings

A stand-alone PyMuPDF review script (not the ScholarLens production parser) verified exact source SHA then inspected source-page vector rulings and character positions. Every page contains **11 vertical edges making 10 fields**, and its ruled horizontal row count agrees with the visible source serials. There are exactly **1,951 unique sequential course rows** (serials 1–1951), no missing/duplicate/descending entries, and exactly **19,510 original-cell rectangles**, each with a page, serial, row bounding box, column bounding box and text. Nonheader characters assigned outside the source grid: 0.

The fields are serial, study level, stream, course, university, duration, course content link, eligibility, accommodation, zonal office.

**Caution: cell presence is not semantic validation.** The first PDF-word extraction had 7 false blank course cells where one word touched the Stream/Course border. A per-character-center replay recovered the candidate labels (e.g., BJMC / MJMC); however, some border glyphs are assigned to the wrong neighboring field. Do not promote extracted text into public RAG or automatically correct by inferred programme name.

- One genuinely **blank printed source Eligibility Criteria cell** exists at p1, row #26 (MTECH SOIL AND WATER CONSERVATION ENGINEERING, University Agricultural Science and Technology, Jammu). Cropped original page confirms the blank; neighboring rows have text. Eligibility is UNKNOWN, not inherited.
- 338 character glyph bounding boxes extend >0.5 PDF point beyond a vertical gridline; 285 are whitespace glyphs, **53 are nonspace glyphs** on **53 distinct rows** across 34 pages (29 c, 23 m, one H). These are quarantined as text-field attribution exceptions, not erased. On p10 #154, geometry-only extracted a misleading leading c in the course field (cBPHARMA); actual border crosses two field strings. On p79 #1503, the Stream last H is visually cropped. No generated semantic correction is authorized.
- **54 exception rows** = 53 nonspace crossing-source-cell cases + one genuine blank original eligibility cell. The other 1,897 rows have no detected nonspace border anomaly or eligibility blank, but they are geometry candidates only, not semantic/claim C2 PASS.
- Source row examples p75 #1447 PhD Civil Engineering/Andhra University/3 years; p100 #1919 PhD Mechanical Engineering/IIT Ropar, #1920 PhD Metallurgical and Materials Engineering/IIT Ropar. Source gridlines disambiguate courses that naive serial word-y crops would combine.

## Traceability in Source Manifest

Google Sheet: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit

- 257_RC1_ICCR_CATALOG100_PAGE_INDEX, gid 968807335: 100 original page/serial ranges, 10-column geometry QA status, not admitted.
- 258_RC1_ICCR_C1_ISSUER_EDITION_MATRIX, gid 1554418757: bounded C1 source-authority comparisons and corrected G07 row-scope wording.
- 259_RC1_ICCR_HLK009_54_EXCEPTIONS, gid 1938892205: 54 source exceptions with serial, physical page, offending glyph/column, review requirement and the archived ZIP checksum.
- Existing source HLK-009 remains C2 PARTIAL / FULL_PARSERSERVICE_HOLD; G07 and owner signatures unchanged.

## Decision boundary / next technical requirement

This is a **successful exact-original source geometry extraction**, not a complete runtime ParserService or QREL test and not source admissibility. The standalone source-geometry script has no permission to issue admission or public citation. Complete visual review of boundary exceptions; preserve unknown source eligibility at #26; implement and test row/column typed citation mapping within the actual ParserService on original bytes, followed by G07 edition/issuer owner approval. C1 conflicts G04 (ICCR ex-India HRA), G05 (India Mission Vietnam country ages/dates), privacy G11 and field-publication G13 remain HOLD.

**C3 still 0/106 ADMITTED; 14/14 gates owner UNSIGNED; no indexing, PR #9 merge or Golden/QREL freeze.**

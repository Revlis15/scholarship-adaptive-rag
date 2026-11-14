# ScholarLens V2.2 — ICCR G04/G05/G07 issuer authority, 1951 course-row source index
Review date: 2026-11-13. C1 evidence and C2 partial catalog QA, NOT a source admission, publication permission, Gold/QREL release or PR merge. Corpus remains 106 original source IDs / 51 families, all 14 owner gates unsigned, C3 0/106 ADMITTED. PR #9 Draft.

## G04 — same academic-year ICCR official sources disagree on over-limit ex-India HRA deduction
- HLK-019 original 17p ICCR applicant guideline, physical p12 §11: full over-limit deduction EXCLUDING HRA. SHA d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2.
- HLK-022 original 10p ICCR university guideline, physical p9 §14: full over-limit deduction INCLUDING stipend AND HRA. SHA fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a.
- HLK-010 original 14p ICCR student guideline, physical p10 §11: also INCLUDING stipend and HRA; original downloaded and rehashed in this pass. SHA 2b6469c9965c12838da96a54f3fa2fa65c75a48c294a50813ca924e99a0f7948.
- Two documents using one wording do not establish issuer version precedence over the third; never resolve via 2-to-1 vote or a previous-year policy. G04 still HOLD pending explicit signed ICCR 2026-27 corrigendum.
- Bounded areas of agreement: 60-day paid limit generally, up to 30 continuous days with no deduction, beyond 30 through 60 continuous days 50% stipend deduction, and special PhD data collection conditions.

## G05 — Vietnam applicant notice versus revised ICCR global online stage
- HUST HUC-010 verified original HTML SHA 4b57d35fa431c3a975fd72c2d2ad064837ca66f5272607ba06f75a0acefe3051, dated 27 Mar 2026, says 15 Apr 2026 last receipt, both A2A application and one hardcopy file to India Embassy Vietnam. Official https://hust.edu.vn/vi/hop-tac-doi-ngoai/tin-tuc-hoc-bong/thong-bao-hoc-bong-chinh-phu-an-do-iccr-nam-hoc-2026-2027-653434.html
- Vietnam Ministry of Education ICD official 20 Mar 2026 web notice independently repeats 15 Apr closing, A2A and hardcopy, and states UG/PG age 18–40, PhD at most 50. ICD original bytes NOT captured and NOT SHA registered: https://icd.edu.vn/372/thong-bao-hoc-bong-chinh-phu-an-do-iccr-nam-hoc-20262027-.html/BPF/vi-vn/CMS_Cat/Cac-hoc-bong-ngoai-ngan-sach/CMS_Detail/2408
- ICCR source HLK-020 revised timeline PDF, original SHA bf41d669981d6a4fcb592df2860548449fe1599647127608008278be56b896b5, physical p1: 22 Apr 2026 is NEW STUDENT ONLINE A2A closing. University review through 31 May, mission review through 15 June. No direct evidence this extended the Vietnam embassy paper dossier stage.
- Some stale 15 Apr search-index representations share an ICCR timeline URL with the newer revised 22 Apr rendered content. Preserve source edition / SHA when interpreting a URL.
- An India Embassy Dili 2026-27 general notice states UG/PG 18–35 and PhD maximum 40, but it is NOT authoritative proof that Vietnam's distinct 18–40 and PhD50 announcement was cancelled. https://www.indembassydili.gov.in/page/iccr-scholarship-2026-2027/
- G05 still HOLD for dated India Embassy/Consulate Vietnam amendment and scheme-specific age rules. The 2026 cycle is historical, not open now.

## G07 — original HUST-linked 100-page, landscape course catalogue
Registered source HLK-009 884036 bytes SHA 091a8799fe837e135861116a2bad0b0cafbaaf8b1eb565fcc811f6000f1c0d0b. Its PDF metadata creation was 27 Mar 2026, HUST's notice date. Original PDF linked by HUST:
https://hust.edu.vn/uploads/sys/hop-tac-doi-ngoai/2026_03/universities_details.pdf

A full page-by-page PyMuPDF source-geometry scan on all 100 pages found exactly 1951 visible serial course rows from 1 through 1951: 0 missing, 0 duplicates, 0 nonmonotonic serial transitions, and every page has >=1 serial. Sample page bounds: p1 1-34; p50 682-686; p75 1433-1447; p100 1919-1951. This is a PASS for NUMBERED SERIAL ANCHORS ONLY, not 1951 fully verified course claim rows.

Two real page-image checks show why full cell QA is still needed:
- p75 row 1447: visually shared university/duration cell region, so a blank isolated text crop cannot be treated as empty university.
- p100 rows 1919/1920: next row course text may start at y above next serial number glyph, so serial-y clipping joins two courses. Use original ruled table row/cell geometry and rowspans.
- Older ICCR document https://a2ascholarships.iccr.gov.in/assets/site/docs/universities.pdf explicitly says list of universities empanelled from academic year 2023–24 onward; it is not HUST's 2026 100-page catalogue.
- India Embassy Dili notice states 134 institutions for 2026-27, while the 1951 HLK-009 entries are COURSE rows. Never equate counts, nor treat all courses as admission-approved for a HUST applicant.
- Keep G07 HOLD for full row/column/cell QREL, multirow attribution, edition and institution eligibility. Do not index the 1951 as separate scholarships or claim every course is available now.

## Privacy and C3
No applicant forms or person contacts copied into this report. One ROLE mailbox in local HLK-019 answer masking remains unapproved for public field disclosure even though embeddings/preview mask it. No deployed API/UI/citation/log masking E2E was run here. G11/G13 HOLD. C1 issuer source claims above are evidence not owner field approval. C3 remains 0/106 ADMITTED, all 14 gates unsigned.

## Persistent evidence
- Native Source Manifest https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit
- Tab 257 (gid 968807335): 100 page-by-page serial start/end/count records, original source SHA and C2 row-cell HOLD.
- Tab 258 (gid 1554418757): 16 bounded claims with source identity, actor, edition, conflicts, next action, no publication approval and no admission.
- Local sanitized original-source index: iccr_g07_audit_20261113/serial_qc.json, SHA 0883f5bde122310d7fe61be90ab93dfbbcf00801dd4963f81a19d7fc4be3ad8e; includes 1951 numeric serial word locators, no personal data or raw applicant files.

Next actions remain: signed ICCR G04 version precedence; India Mission Vietnam G05 hardcopy and age-policy edition; exact HLK009 100-page row/cell/rowspan C2 QA before citation; source+field owner approval and live public privacy control. All gates HOLD until then.

## G07 follow-up erratum — original gridline review

A later SHA-matched ruled-grid and character-position audit examined all 100 PDF pages. The earlier suggestion that p75 #1447 has a source-merged University cell was **incorrect**: #1447 has its own clearly ruled row and University value (Andhra University). The failed extraction was a *serial-word-y crop boundary error*, not proof of a merged printed cell. Likewise p100 #1919 and #1920 have distinct ruled source rows. This correction is preserved in Source Manifest tab 258 and the new detailed G07 QA report: [V22_RC1_C2_HLK009_1951_COURSE_CELLS_QA_20261113.md](./V22_RC1_C2_HLK009_1951_COURSE_CELLS_QA_20261113.md).

The same audit located 1951 x 10 = 19,510 source cell rectangles, and quarantined one genuinely blank eligibility cell (#26) plus 53 Stream/Course glyph-boundary exceptions. These are **non-admitting** geometry QA results; G07 and all publication/C3 gates remain HOLD.

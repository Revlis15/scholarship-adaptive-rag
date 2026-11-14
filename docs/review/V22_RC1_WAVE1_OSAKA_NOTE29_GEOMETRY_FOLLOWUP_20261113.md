# ScholarLens V2.2 — RC1 Wave 1 Osaka note29 original-source geometry follow-up (2026-11-13)

## Scope and gate
Non-admitting source-only technical review. Original HUST-linked `HLK-004` PDF, 11 physical pages, SHA-256 `fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3`. Review conducted using rendered PDF pages plus `pdfplumber` table cell geometry; NOT a PR #9 ParserService replay. Existing 29 `UNRESOLVED_FOOTNOTE_MARKER` findings **remain CRITICAL/HOLD**. C1 owner/steward still pending; C3 0/106 admitted.

## Independent source results
- **26 of 29** recorded findings have a physically present source marker and a printed scoped note (p2 graduate-enrolment marker, p3 CoE marker, and 24 `1*` credit cells on p6–10). This is reviewer-source geometry verification only; typed ParserService cell-to-note relationships have not been proven and no CRITICAL finding is programmatically cleared.
- **OSA-NOTE-02, p2, original table bbox [36.29,246.84,545.71,493.36]**: reported `r6c3` is empty/non-cell in independent original table extraction. Printed graduate-enrolment note occupies actual table row `r8c3`. Keep index-drift HOLD.
- **OSA-NOTE-04, p3, table bbox [37.60,366.14,559.04,420.12]**: reported `r1c0` is empty/non-cell. The real `(*)` is on Spring timetable `r2c0`; note immediately beneath this table applies only to the special Computational Materials Design Spring dates. Keep index-drift HOLD.
- **OSA-NOTE-05, p5, COSTS table bbox [43.42,141.72,561.23,366.53]**: `* For working professionals (non-students)` starts an explanatory note *inside the same Tuition cell*, not a separate unresolved HUST-graduate footnote reference. Keep false-positive HOLD until parser corrected.
- **Physical page 8 has two separate course tables:** upper `[41.65,93.48,553.70,369.72]` is Frontier Engineering Science with `* choose two or three PSA courses`; lower `[36.61,464.20,559.42,699.60]` is Introduction to Computational Materials Design with `* choose two PSA courses`. Both have independent `**` in-Japan PSA-term requirements. Page-only joining would be wrong.
- Physical p10 Health and Society has `*` 2–3 PSA-selection, `**` in-Japan/term requirement, and `***` two required courses of the Halalan–Toyyiban subprogramme. Never normalize all asterisks to one note.
- p11 eight-row, two-column scholarship table (50,000 JPY/month, max three months) remains reviewer-only. Student's 80,000 JPY/month living-funds preparation is not the grant.

## Traceability
The 29 original issue IDs and their source-only verdicts were written to Source Manifest tab `247_RC1_OSAKA_NOTE29_C2_QUEUE`, column Q (rows 2–30). Source-bound status changes were also recorded in `244_RC1_W1_ANNEX9_C2` column P for AOTULE/Osaka and in `241_RC1_W1_OWNER_DECISIONS` column K for Osaka. All C1/C3 statuses, CRITICAL findings and public citation flags remain unchanged.

Local reviewer artifacts (not public RAW): `SCHOLARLENS_OSAKA_C2_NOTE29_ORIGINAL_GEOMETRY_20261113.json` (29 entries with table/cell/note bbox, cell SHA and note SHA) and `SCHOLARLENS_OSAKA_C2_NOTE29_REVIEW_20261113.md`. No applicant data added.

## Next engineering gate
1. Add source-SHA-/page-/table-bbox-/row-/column-scoped typed footnote references. Distinguish actual reference tokens `1*`, `(PSA)**` and `***` from note definitions; no page-only star matching.
2. Regression tests must include changed SHA/source geometry, p8 two-table scoping, p10 triple-star requirements, the three anomalies and a genuine unmatched note that stays CRITICAL.
3. Rerun exact PR #9 `load_v22_staging → ParserService → QA` on immutable original bytes and validate cell-to-note locators. Only then consider C2 source-level reclassification; never use geometry checks as automatic C1 publication authority.
4. Preserve `HLK-005` applicant DOCX and `V22A-015` example XLSX as form-only NO_INDEX. Explicitly audit live API/UI/log/citation masking, request owner source-field signoff, C3 admission, then C4 QREL.

**Verdict: 26 source associations reviewed; 3 anomalies identified; composite Osaka C2 HOLD, C1 HOLD, C3 NOT_ADMITTED.**

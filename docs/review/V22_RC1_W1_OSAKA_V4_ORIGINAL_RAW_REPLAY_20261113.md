# ScholarLens V2.2 — C2 Wave 1 Osaka original RAW parser replay (13 Nov 2026)

**Source:** HLK-004, Osaka OUICP 2026 entry / 2027 stay, 11-page original PDF. Immutable SHA-256 `fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3`. **C2 HOLD, C1 OWNER/STEWARD_PENDING, C3 NOT_ADMITTED.** No public citation.

## Actual local end-to-end replay
A source-only GitHub artifact from PR #9 was executed locally on the immutable original PDF via `load_v22_staging -> ParserService -> SourceQualityService`; corpus admission and publishing are not exposed in this loader. The original PDF was NOT committed or put into CI. The original SHA was checked immediately before execution.

Three independent, source-identical runtime modes produced:

| Mode | UNRESOLVED_FOOTNOTE_MARKER | C2 status |
|---|---:|---|
| Baseline (Osaka source-scoped normalizers disabled) | **29** | HOLD |
| PSA normalization v3-equivalent (six distinct tables, 24 `1*` credits) | **5** | HOLD |
| Timetable v4 (plus two p3 CoE/Spring notes) | **3** | HOLD |

Full v4: 96 canonical blocks; 3 TABLE_ROWS_JOINED INFO, 2 TABLE_PADDING_COLUMNS_CLOSED INFO, 2 bullet-structure INFO, 1 PSA INFO, 1 timetable-note INFO; 3 CRITICAL.

## Source-bound v4 change
- All-or-none normalization with exact page-3 table bboxes and note bboxes for `*CoE` after initial timetable and `(*)` after the Spring/Summer timetable. Source SHA matching is enforced by adapter; source bytes and original PDF locators are preserved.
- Confirmed note refs attach to the correct page-3 table (not the distinct later special Spring date table); six page-6–10 PSA notes already attach by table.
- Added `tests/test_c2_v22_osaka_timetable_scope.py`: exact positive and fail-closed date/footnote drift cases. Original document and applicant data are NOT test fixtures.

## Remaining blockers
- **p2 r5c2**: graduate eligibility uses `(*)` with an *in-table* explanatory note; no typed cell-to-note relation.
- **p2 r6c3**: the in-table definition is itself misidentified as an unresolved reference.
- **p5 r1c1**: the `* For working professionals` explanation is within the tuition cell, not a new reference. Preserve HUST graduate tuition waiver vs working-professional liability.
- These three findings **must not be suppressed**. Implement typed in-cell note structures with positive/negative geometry and changed-SHA tests, then rerun full original source.

## Verification boundary
Local replay environment: Python 3.13.5, pdfplumber 0.11.9, pypdfium2 5.8.0; CI pins Python 3.12.13, pdfplumber 0.11.10 and pypdfium2 5.14.0. **A second replay in the exact pinned environment is mandatory before C2 source PASS.** The synthetic CI checks do not by themselves prove exact-original runtime results.

**Status unchanged for owner-controlled gates:** C1 approval HOLD, C3 0/106 admitted, no deployment/indexing/public citation, applicant DOCX and example XLSX NO_INDEX. Public masking across API/UI/log/citations still needs direct end-to-end test.

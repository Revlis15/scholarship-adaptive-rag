# ScholarLens V2.2 — C2 Batch 3 real RAW technical QA (2026-11-11)

**Scope:** checks immutable original bytes for 29 newly selected priority sources. This is NOT C1 owner approval or C3 admission.

## Results

- 29/29 original RAW files matched the SHA-256 values in Source Manifest.
- 21 files ran the actual repository staging `ParserService → SourceQuality QA → preview`.
- 16 parser QA PASS: 8 with no email/phone flags and 8 with contact-privacy review flags (see evidence).
- 5 parser QA WARN/HOLD; 8 files held structurally without unsafe fallback parsing.
- 0/106 sources ADMITTED; no index, Gold, QREL or main branch mutation.

| Source ID | Technical disposition | QA status | Blocks | Preview | Finding codes / structure |
|---|---|---|---:|---:|---|
| HUC-001 | PASS_WITH_PRIVACY_REVIEW | PASS | 21 | 6 | — |
| HUC-003 | HOLD | WARN | 5 | 3 | HTML_TABLE_HEADER_INFERRED |
| HUC-004 | PASS | PASS | 12 | 2 | — |
| HUC-005 | PASS_WITH_PRIVACY_REVIEW | PASS | 12 | 4 | — |
| HUC-006 | PASS_WITH_PRIVACY_REVIEW | PASS | 4 | 1 | — |
| HUC-007 | HOLD | HOLD | 9 | 2 | HTML_LOCATOR_SCOPE_OVERBROAD |
| HUC-008 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_QLDT |
| HUC-010 | PASS_WITH_PRIVACY_REVIEW | PASS | 1 | 2 | — |
| HUC-012 | PASS_WITH_PRIVACY_REVIEW | PASS | 9 | 1 | — |
| HUC-013 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_CTT |
| V22D-4715686178848769 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_EHUST_NEXTDATA |
| V22D-6556154144489473 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_EHUST_NEXTDATA |
| V22G-001 | PASS_WITH_PRIVACY_REVIEW | PASS | 13 | 2 | — |
| V22G-014 | PASS_WITH_PRIVACY_REVIEW | PASS | 10 | 3 | — |
| V22G-016 | HOLD | HOLD | 30 | 3 | HTML_LOCATOR_NOT_RESOLVED |
| V22G-017 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_QLDT |
| V22G-024 | PASS_WITH_PRIVACY_REVIEW | PASS | 11 | 2 | — |
| V22G-049 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_ASPX |
| V22G-051 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_ASPX |
| V22G-052 | STRUCTURE_HOLD | NOT_RUN | 0 | 0 | UNSUPPORTED_ASPX |
| V22J-209 | PASS | PASS | 35 | 3 | — |
| V22J-216 | HOLD | WARN | 15 | 8 | HTML_TABLE_HEADER_INFERRED |
| V22J-224 | HOLD | WARN | 19 | 5 | HTML_TABLE_HEADER_INFERRED |
| V22J-249 | PASS | PASS | 18 | 2 | — |
| V22J-250 | PASS | PASS | 21 | 2 | — |
| V22J-260 | PASS | PASS | 29 | 3 | — |
| V22J-263 | PASS | PASS | 21 | 2 | — |
| V22J-264 | PASS | PASS | 37 | 4 | — |
| V22J-265 | PASS | PASS | 23 | 2 | — |

## Independent privacy-path recheck

Eight parser-QA-PASS HTML sources have public contact emails, all removed by embedding/person-answer masking. In **HUC-001, HUC-005, HUC-010**, one phone-like string per source remains after both masks. **C2 privacy release HOLD** until a verified solution; don't index raw preview or publish citations. No contact values are committed. [Privacy trace](https://drive.google.com/file/d/18Zv3sf8zTnUUW7rQylamr14McfErZ1or/view).

## Blocking details

- `HUC-003` University of Ruse: QA WARN for inferred HTML table header; independent element text not exact. Must check 2025–2026 vs future cycle and table attribution.
- `HUC-007` Luxembourg: two `HTML_LOCATOR_SCOPE_OVERBROAD` critical findings, plus incorrect element scope. Hold exact claim citations.
- `V22G-016` Parul: 26 `HTML_LOCATOR_NOT_RESOLVED` findings. Original publication preserved, parser DOM path fix required.
- `V22J-216` Gamuda and `V22J-224` Goertek: each QA WARN `HTML_TABLE_HEADER_INFERRED`. No automatic promotion of funding or condition table claims.
- `V22G-017` Nitori candidate source: original is a *generic* `qldt.hust.edu.vn/students/` landing page and visible content is not Nitori. Must not count as Nitori primary call. Nitori CTSV JSON `V22J-265` is a distinct pinned source and parsed successfully.
- `V22G-049`, `V22G-051`, `V22G-052`: ASPX content structure, require narrow selectors/qualified adapters.
- `HUC-008` DiscoverNUS: SSR NextData exchange object, not old HUST `.bodytext`; do not index full page or embedded list of other exchanges.
- `HUC-013` Trần Đại Nghĩa: CTT HTML notice, no `.bodytext`; requires CTT-specific article boundary.
- `V22D-4715686178848769` Nhật Minh and `V22D-6556154144489473` Sekisho: eHUST NextData, separate adaptation/deduping, do not index all NextData or private state.
- Several otherwise parser-PASS HTML pages contain public contact emails or phone-like strings. Existing embedding/person-answer masking tests are necessary but not sufficient to grant safe citation/production release; keep privacy review.
- `HUC-010` ICCR produced one long canonical block split into two previews; technical QA PASS but requires narrower claim attribution before final C2 signoff.

## Totals across C2 batches 1–3

- 42 distinct source bytes SHA verified; 34 have executed the staging parser; 29 parser QA PASS, 5 parser QA WARN/HOLD, 8 structure HOLD awaiting adapters; 64 files not yet source-audited in these batches.
- None of these technical counts authorizes C1 owner signoff, C3 admission, publication, or updating indexes.

## Reproduction and provenance

- Staging source code: GitHub draft PR #9, application sources archived from commit `06360e73f1020fcdb9e07cf26b690d82839ddcf4` (later documentation-only updates do not alter tested adapters).
- Script entrypoints: `/mnt/data/v22_c2_batch3_run.py`, `/mnt/data/v22_c2_batch3_extra_json.py`, `/mnt/data/v22_c2_batch3_primary_hust.py` on current worker, using pinned raw bytes in project Drive.
- Detailed per-source JSON excludes raw applicant text, emails, phone numbers and extracted personal data.
- Source Manifest (existing): https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit
- Prior C2 evidence: 210_V22_C2_REAL_RAW_POSTPATCH; this batch new results to be appended to Source Manifest.

## Review handoff

- Source Manifest audited results: [tab 211](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=1992261123).
- Remaining 64-source queue by file type and source role: [tab 212](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=1992261124).
- Portable sanitized structural evidence: [Drive JSON](https://drive.google.com/file/d/1hx2wdhgXW6Wcq3vcpZ1gRm4_biQ5LKzf/view).
- PR remains draft; no new RAW original bytes or student data uploaded to GitHub. Legacy V2.1, Gold/QREL, BM25 and Dense index unchanged.

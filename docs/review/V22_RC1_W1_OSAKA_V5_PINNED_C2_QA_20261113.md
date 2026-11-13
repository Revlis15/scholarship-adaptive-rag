# ScholarLens V2.2 - Wave 1 Osaka source C2 v5 pinned replay

Date: 2026-11-13. Source HLK-004, OUICP 2026 entry/2027 stay, 11-page
original host PDF (NOT OUICP-S).

**C2 technical source QA: PASS. C1 owner/steward: PENDING.
C3: NOT_ADMITTED (global 0/106). Public citation: NO. PR #9: Draft.**

## Original source and execution

- SHA-256: fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3
- 1,272,516 original bytes. Google Drive private permissions preserved;
  the source was neither committed nor transferred into GitHub CI.
- Locally replayed load_v22_staging -> ParserService -> SourceQualityService,
  using the exact original PDF and the PR #9 source-only working tree.
- Pinned runtime: Python 3.12.13, pdfplumber 0.11.10,
  pypdfium2 5.14.0, pydantic 2.14.1. The CI-built offline
  runtime artifact contains no RAW, personal data or applicant forms.

## Source-bound parser v5

The Osaka SHA gate wraps the source-specific inline normalizer. All-or-none
checks bind exact table/text/cell/row/col/bbox/glyph evidence to the original
SHA. Any drift retains the original extraction and QA HOLD. No generic
V2.1 resolver change or global asterisk suppression.

- Original physical p2: Eligibility r5c2 holds a true (*) reference;
  source r6c3+r7c3 holds the printed in-cell note definition.
  This definition is relocated as a FOOTNOTE with source locator
  PdfLocator(page=2,bbox=[216.24,416.14,538.16,435.46]).
  The r5c2 reference resolves to that locator. The source table keeps
  its original reference, merged geometry and all other content.
- Original physical p5: COSTS/Tuition r1c1 holds an in-cell
  working-professional *-definition, not a new external reference.
  The fee terms remain within the tuition row; the note is exposed
  separately at source PdfLocator(page=5,bbox=[165.84,230.82,560.54,265.62]).
  No invented reference is added.
- Notes' words are preserved through relocation (leading asterisk-marker
  spelling normalized); original RAW bytes never change.
- The two independent course tables on physical p8 retain different
  PSA selection rules, and prior p3 CoE/Spring notes remain table-scoped.

## Actual pinned QA result

| Metric | Verified |
|---|---:|
| Parser version | 5 |
| Canonical blocks | 98 |
| Reviewer preview groups | 116 |
| QA status | PASS |
| CRITICAL findings | 0 |
| UNRESOLVED_FOOTNOTE_MARKER | 0 |
| Physical p8 course tables | 2 |

Remaining findings are INFO only: TABLE_ROWS_JOINED 3,
TABLE_PADDING_COLUMNS_CLOSED 2, aligned bullet reclassifications 2,
PSA normalization 1, timetable normalization 1, inline-note extraction 1.

Historical same-source local progression: 29 (baseline) -> 5 (PSA v3)
-> 3 (timetable v4) -> 0 (inline v5). The v5 zero-critical replay
was separately verified on the exact pinned runtime.

Pinned evidence JSON: SCHOLARLENS_OSAKA_C2_V5_PINNED_REPLAY_20261113.json;
SHA-256: 0441f9614b4536d31b7e6870b78eeb02e8ef2f818bc53804be2210f53c7d0483.
This file contains technical locator and version evidence, not applicant data.

## Regression, CI and open gates

- Synthetic regression: original positive two-footnote split and link;
  negative changed SHA, p2 note text, p5 note text and table geometry.
- Full local Python suite: 1,311 PASS, 48 SKIP (private RAW not available).
- GitHub Actions run 43389715856: 6/6 PASS (Python Ubuntu/Windows,
  Web BFF/UI, API container, gitleaks and cross-OS identity).
  https://github.com/Revlis15/scholarship-adaptive-rag/actions/runs/43389715856
- Pinned runtime phone masking synthetic tests: 15 PASS and 3 SKIP.
  These do not establish safety of every live public UI/API/log path.
- C1 field approval from owner and steward remains PENDING; C3 0/106
  ADMITTED; no production merge, indexing, public citation, or final
  Golden/QREL freeze. Applicant DOCX HLK-005 and example XLSX V22A-015
  remain FORM_ONLY / NO_INDEX.
- Source currency: 2026 entry / 2027 stay is not proof of a newly opened
  2027 intake, and conditional host scholarship is not guaranteed.

**Verdict: close HLK-004 technical table/footnote blocker at C2 QA PASS
only. Admission, approval, masking, and public publication remain blocked.**

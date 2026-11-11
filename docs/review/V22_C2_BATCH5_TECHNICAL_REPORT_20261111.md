# ScholarLens V2.2 — C2 Batch 5: source-bound parser and privacy regression review

**Review time:** 2026-11-11 (Asia/Bangkok)  
**Work branch:** `fix/c2-v22-structured-html-ctsv-json-20261111` / PR #9  
**Tracking:** Google Source Manifest, tab `215_V22_C2_B5_PATCH_REVIEW`  
**Non-admission:** All sources in this batch remain `C3 = NOT_ADMITTED`. C1 retains its existing owner-level HOLD decisions.

## What changed

1. Reviewed the five B4/B4b structural QA cases. `V22G-016` and `HUC-007` were already fixed in the prior B4b review and were not gratuitously reprocessed. The remaining `HUC-003`, `V22J-216`, and `V22J-224` now have source-bound parser variants that check the exact original-table header layout. A table no longer loses its `HTML_TABLE_HEADER_INFERRED` warning unless its original source has one unique expected header table. Drift or ambiguity retains the warning and blocks a technical pass.
2. Source-bound ASPX: `V22G-049/051/052` use the publisher's specific title/body element IDs. Navigation, related news and attachment display widgets are excluded from the policy body.
3. NextData: `HUC-008` checks only the selected `exchange` and SSR article region, not the unrelated `exchanges` list; `V22D-4715686178848769` checks only selected `currentScholarship.name` and `description`, excluding `initialState`, user identifiers, registration counters and private state. Wrong edition fails closed.
4. CTT `HUC-013`: scopes the heading plus immediately following body. `CTT_CLAIM_GRANULARITY_UNVERIFIED` remains a WARN because nested inline text and line-break-based sections do not yet give independent claim-level locators.
5. Phone masking: synthetic end-to-end regression for `HUC-001`, `HUC-005`, `HUC-010` covers candidate index and embedding input, LLM prompts, citation excerpts, and serialized answer/API JSON. This is **not** a production UI/browser privacy signoff; actual source, logs, caches, browser and citation panel review remain open.
6. PDF/DOCX: the existing hybrid PDF parser is newly opt-in for the non-admitting V2.2 staging loader for `V22G-054`; its five critical unknown-table findings remain effective. `V22G-055` has a conservative OOXML adapter and typed `DocxLocator` (Word body-block index, **not** invented page numbering). Tables, tracked changes, and drawings require dedicated review; no table data is silently flattened.

## Immutable RAW checks performed

| Source | Original byte evidence | Structural observation | Technical disposition |
|---|---|---|---|
| `V22J-216` | SHA-256 `675c5888d1ea12ecd9362dbf07e308de24eca37da9c07377025505d2c6e02a72` | Gamuda bold three-column header, five recruitment rounds | Patch + synthetic regression PASS, original end-to-end ParserService replay pending |
| `V22J-224` | SHA-256 `c4aaa51b45081ae322b8bfe42f2e9ab6f8a57cdc18f0d755a8dbb6d64cf6245d` | Goertek three stage columns, three policy rows | Patch + synthetic regression PASS, original end-to-end ParserService replay pending |
| `V22G-054` | SHA-256 `e7589c25aa58d17496f4ef587126fd38ceda76f93896d1324b5e0db110a8326c` | Nine physical PDF pages rendered; page nine ends mid-sentence; five existing critical unresolved tables reported in B4 | TABLE HOLD; no suppressions |
| `V22G-055` | SHA-256 `1f4744645f32acd871d812b3a59150aab8707d02b76a97a423ddcba40947d857` | Raw `word/document.xml`: 16 nonempty body paragraphs, one table, no tracked changes; deadline states **19 April 2025** | DOCX TABLE HOLD and source conflict; parser integration synthetic regression only |

The DOCX deadline 19 April 2025 is an actual source claim. It conflicts with the HUST-linked PDF / issuer 19 April 2026 date and the separate UPVD application-platform date reported in the C1 review. It must not be silently “corrected” to 2026. The PDF/source has additional quota and duration conflicts (including six places divided across four six-month and two ten-month slots) that require the owner's evidence decision.

## CI evidence and limitations

On the current technical PR changes, the most recent completed CI run that exercised the Python changes (`7f019e1c`) reported **6/6 jobs PASS**: Ubuntu + Windows Python checks, gitleaks, web UI/BFF, API container, and cross-OS compare. Ubuntu Python: Ruff lint and formatting, strict mypy across 78 source files, **1,233 passed / 48 skipped** synthetic tests. CI uses synthetic fixtures rather than the controlled RAW corpus. GitHub PR remains open and is **not** merged to main.

These checks prove regression coverage only; do **not** prove real RAW replay, full semantic fidelity, contact masking in a deployed browser, or owner approval.

## Gates preserved

- **C0:** programmes/duplicate records/issuer-cycle identity remain in their existing review.
- **C1:** no owner approval, source role upgrade, fact reconciliation, or automatic confidence graduation.
- **C2:** source-bound parser code and synthetic CI completed; exact original RAW ParserService → locator → QA replay pending where noted.
- **C3:** no admission, candidate snapshot change, new corpus release, or indexing of these sources.
- **Privacy:** no claim of closure until original-source and user-visible response/citation/log inspection passes.

**Next technical pass:** feed the immutable original RAW bytes and SHA manifest through `load_v22_staging`; audit all expected policy claims and typed locators, including table header associations; validate phone suppression in the deployed browser, citations and server logs; record every QA finding without lowering gates. Owner then separately decides C1 source admissibility, followed by a distinct C3 admission review.

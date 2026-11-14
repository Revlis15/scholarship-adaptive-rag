# ScholarLens RC1 Wave1 C2 — Osaka six PSA notes: source-bound patch and CI (2026-11-13)

## Gate (no approval)
PR #9 remains **Draft**. C1 owner/steward **HOLD**; C2 Osaka whole-source **HOLD**; C3 admitted **0/106**; Gold/QREL not frozen. No merge, deploy, indexing, citation-publication or application-data extraction.

## Exact original source
- HLK-004 `ouicp-application-guidelines-2026_v2.pdf`: 11 physical pages, original SHA-256 `fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3`.
- Independently rendered original page 8 and checked `pdfplumber 0.11.9` source geometry across pages 6–10: **6 original tables and 24 printed `1*` credit cells**, plus six immediately following printed `*Participants have to choose ... PSA courses.` prose notes. Original linked table/footnote scope for p8 is **two or three** PSA on the upper Frontier Engineering Science table, and **two** PSA on the lower Computational Materials Design table. This is source evidence, not a new real ParserService replay. Dependency pinned by CI is `pdfplumber 0.11.10`, `pypdfium2 5.14.0`; counts should be verified under pinned runtime.

## Code and tests
- `V22PartnerAnnexPdfHoldAdapter` v3 only for exact HLK-004 SHA: `_review_osaka_short_psa_notes` checks all six expected page/table bounding boxes, exact no-space note strings, table adjacency and all **24** `1*` credit-cell counts. Only when every condition matches does it retain the original PDF bbox but convert six `PARAGRAPH` drafts into `FOOTNOTE` drafts, normalizing the missing space after the leading star. No generic V2.1 footnote rules changed, no document bytes altered, and no page-only matching.
- If source hash, note count/text, geometry, credit-cell count or the two page-8 scopes differ, none of the six are converted and the existing HOLD remains.
- Regression `tests/test_c2_v22_osaka_psa_note_scope.py`: six correct synthetic notes and negative cases for hash mismatch, missing note, changed credit count, swapped upper/lower p8 note scope; original applicant records are never in tests.
- Commit chain: `06bb895` initial implementation, `be181fd` regression, `e9858ca`/ `764bf20`/`cf0d3a9` lint-format corrections, `01abdfb` mypy typed-locator guard.
- CI run `43380064416` for `01abdfbdd53386e2cde235dc9c03258c6d0d52db`: **6/6 SUCCESS** (Python Ubuntu and Windows synthetic suites, Web, API 512MB smoke, secrets and cross-OS identity check). https://github.com/Revlis15/scholarship-adaptive-rag/actions/runs/43380064416

## Remaining three and runtime gate
- `OSA-NOTE-02`: p2 reported `r6c3` invalid/empty in independent original-grid check; printed enrollment condition is at `r8c3`. It is not cleared.
- `OSA-NOTE-04`: p3 normal Spring `(*)` special date is at source `r2c0`, not reported empty `r1c0`. Do not propagate its exceptional date to all tracks.
- `OSA-NOTE-05`: p5 Tuition-cell `* For working professionals` begins an in-cell definition, not an independent postgraduate tuition claim. Not cleared.
- All previous **29** `UNRESOLVED_FOOTNOTE_MARKER` parser findings remain the last measured **pre-patch** result. No new actual post-patch `load_v22_staging → ParserService → QA` source replay has been executed, so **do not** claim 24 have been cleared in runtime or promote the source to PASS.
- Next exact action: rerun original immutable SHA with PR#9 v3 in pinned environment; capture source-bound table cell and note locators, link decision per issue and new C2 counts; keep any unmatched `**`, `***`, OCR/table and mixed-form cases fail-closed.
- Privacy/owner: applicant form `HLK-005` and AOTULE XLSX `V22A-015` stay FORM_ONLY_NO_INDEX; public routes, UI and logs need masking audit; C1 field-level publication and C3 signed admission are separate.

Source Manifest working records: `244_RC1_W1_ANNEX9_C2` row HLK-004, `241_RC1_W1_OWNER_DECISIONS` row Osaka, `247_RC1_OSAKA_NOTE29_C2_QUEUE` with all 29 original issues. The only updated tracking text states patch/CI and explicitly **NOT_RUN** for the post-patch replay; J/Q C2 HOLD and C3 statuses are untouched.

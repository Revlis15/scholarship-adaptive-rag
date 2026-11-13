# ScholarLens V2.2 — ICCR original source C2: 39 reviewed text regions

Date: 2026-11-13. Two SHA-pinned ICCR AY2026–27 guideline PDFs.
**Technical source QA after guarded parser v2: PASS for both original PDFs. C1 issuer/field authority HOLD, C3 0/106 NOT_ADMITTED, PR #9 Draft.**

## Source checks, rendered pages, exact detector evidence

| Registered RAW | SHA-256 | Pages visually rendered | Original CRITICAL false-table regions | v2 reviewed INFO | v2 remaining CRITICAL | C2 technical |
|---|---|---:|---:|---:|---:|---|
| HLK-019 applicant | d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2 | 17/17 | 25 | 25 | 0 | PASS |
| HLK-022 university | fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a | 10/10 | 14 | 14 | 0 | PASS |

All 39 original text-detection regions were individually mapped to source page and exact point bbox. They occur at section-heading/lettered paragraph boundaries or numbered application document lists. HLK-019 p8 includes a ten-item numbered application checklist, not a grid. No reviewed region intersects a pdfplumber-detected ruled table. One independent HRA allowance table per source is retained and source-located.

A temporary local input copy of HLK-019 had a nonmatching SHA before the new audit. The staging SHA guard refused it; the copy was restored from the registered original (444947 bytes) before source replay. The nonmatching variant was never accepted as evidence.

## All-or-none v2 adapter safeguards

- Source code: src/sarag/adapters/parsers/v22_pdf_iccr.py, parser version 2.
- Only the exact two source SHA values may use the 25+14 list-region review.
- Every detector event must match its exact original page, x0/top/x1/bottom, and detection reason; expected counts are 25 and 14. An added or missing event, changed geometry, changed reason, unexpected SHA, or true TABLE overlap prevents all reviewed-event reclassification.
- The event is retained as INFO under code ICCR_REVIEWED_SECTION_LIST_NOT_TABLE with its locator; body blocks and raw content are never removed. All other CRITICAL findings remain untouched.
- Version 1 two-level HRA header and source-scoped thesis footnote processing remain intact; shared PDF parsers and general source policies are not changed.
- Synthetic tests use no private RAW; tests include original-shape positive, changed geometry, missing/extra finding, new table intersection and unknown digest.

## Pinned original-source ParserService replay

Executed against both immutable files via load_v22_staging / ParserService / SourceQualityService / preview in Python 3.12.13 with pinned dependencies.

| Verified item | HLK-019 | HLK-022 |
|---|---|---|
| Source QA | PASS | PASS |
| Remaining CRITICAL | 0 | 0 |
| Reviewed list-only warnings | 25 INFO | 14 INFO |
| Genuine TABLE count | 1 | 1 |
| Physical page / table id | p15 / p15-t0 | p9 / p9-t0 |
| Original table cells | 21 | 21 |
| HRA city×degree mappings | 6/6 | 6/6 |
| HRA original value anchors | 2 cells, each rowspan=3 | 2 cells, each rowspan=3 |
| Linked thesis condition note | 1 | 1 |

Parser config digest (both): d51957bd970c6409a7f70db08d89d7e244fb777422f6f8b2088265007761e4a4

- HLK-019 run 61052fa42434d5b689eac6a0e30530b7f859f3d6103a4ef7c2558e4dded4e1c7; table block 23dd567ccb229dede571654b256ba5f49771d0bacf67ea6c1159fe3030d5ca19.
- HLK-022 run a22970c836c257e40f493262983acf1e922d02c54df973c66a7ce0f4c1af6e88; table block c80ebf1dd445b147687ecd9d8a20f7922ed7ceab357959d09df1c98f663192db.

Private sanitized evidence: iccr_c2_v2_all39_original_replay_20261113.json (no applicant contact information); complete 39-region bbox evidence: iccr_39_unverified_geometry_raw_audit_20261113.json (sanitized) and Sheet tab 256_RC1_C2_ICCR_LIST39_REVIEW.

## Tests and release boundaries

- New source-bound targeted regression: 11 tests PASS.
- Full pinned Python backend: **1,314 PASS / 48 SKIP** (other private RAW not present).
- mypy on changed parser/staging: PASS.
- Local pinned Ruff executable missing; GitHub CI not yet verified. Do not call this CI PASS.

**C1 unresolved:** two official same-cycle ICCR docs disagree whether >60-day ex-India full deductions include HRA. Applicant HLK-019 physical p12 excludes HRA; university HLK-022 physical p9 includes it. No priority/override may be inferred. **G04 stays HOLD pending authoritative ICCR edition clarification.**

**G05** separate online A2A vs Vietnam mission age/date rules remain HOLD. **G07** references a different 100-page catalogue (HLK-009 and V22A-024), not these two allowance tables, so G07 stays HOLD. **G11/G13** live public masking and source/field owner/steward approval remain unverified. **G14** 0/106 admission; no publication or indexing, no Golden/QREL freeze, no merge. Source technical PASS does NOT authorize claim publication.

Source Manifest: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit


## Addendum: original-pinned two-source local outbound contact QA

The same SHA-verified source documents were processed through bounded local mask_for_embedding, mask_person_contacts, and recursively serialized V2.2 QA preview, without exporting the original contact strings. Sanitized output evidence is iccr_two_original_masking_audit_v2_20261113.json, SHA-256 d36151ce59a3e58bc9e036123e72d1edd911de006b1860bc70ab5fc131687db8.

| Local source-only check | HLK-019 | HLK-022 |
|---|---:|---:|
| Original distinct recognized email strings | 3 | 0 |
| Source emails remaining in embedding / preview | 0 / 0 | 0 / 0 |
| Original PERSON_NAMED emails remaining in answer-masked text | 0 | 0 |
| Original ROLE emails retained in answer-masked text | **1** | 0 |
| Recognized phone-like source patterns | 0 | 0 |

The single HLK-019 ROLE mailbox is preserved **by the existing role-contact policy**; this is not proof of field-level public disclosure permission. No email literal is included in this report or audit JSON. No recognized phone numbers appeared in these two canonical sources under the current Vietnamese-form recognizer; this test therefore cannot establish detection coverage for international phone formats in other source documents.

**Release status:** all index/QA preview email strings were removed in these local pathways. Actual public API, retrieval-linked citation, LLM/logging and browser E2E masking on these sources was **not executed**. G11 privacy release and G13 owner-source-field permission still HOLD; C3 unchanged. Technical C2 PASS does not override these boundaries.

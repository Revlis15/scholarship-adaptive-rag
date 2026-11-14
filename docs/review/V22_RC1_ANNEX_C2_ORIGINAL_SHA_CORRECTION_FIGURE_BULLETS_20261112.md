# ScholarLens V2.2 — C2 Wave 1 follow-up: original-byte replay and source-bound PDF false-positive triage

**Date:** 2026-11-12. **Scope:** Non-admitting QA only for AOTULE 2027/2026 and Osaka OUICP. **Gate:** C1 owner HOLD; composite C2 PARTIAL; C3 **0/106 ADMITTED**; Golden V2.2 NOT FROZEN. PR #9 remains Draft.

## 1. Provenance discrepancy and correction

The original authenticated Drive fetches were **SHA-verified**. However, an independent later check of files saved under the earlier `annex_wave1_20261112/raw` staging directory found that **three local PDF copies were not byte-identical to the Source Manifest originals**. They had matching rendered text but different SHA-256 (and altered PDF serialization). The earlier staging-run numerical counts for these three must therefore be marked **SUPERSEDED_FOR_PROVENANCE**, even when the same counts happen to reproduce.

| Source | SHA-256 in Source Manifest / actual original | SHA-256 of earlier rewritten staging copy |
|---|---|---|
| HLK-002 AOTULE 2026 | `92448c17adefce720610faf8897984c6b037ac7ecb52287023d9ec04812ad7e0` | `2cb5d5ba9dd597c7ea2506426f4f9d97316477c3b822c386817333c6d93881c0` |
| V22A-014 AOTULE 2027 | `832c549dc8d8d6103ddbc242781a40ab4e9aa6950ea15a03068a2a809cd40054` | `4e73ffb9a4b3fd3aa805b9b6c3b73d144013f636f87b12147fe08ebc80186303` |
| HLK-004 Osaka OUICP | `fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3` | `cde52ba114401e700d804ac31364ba6ec2268f1a163256dc19fb0661e018f09b` |

The other two controlled DOCX inputs, `HLK-005` SHA `12f363fe...` and `V22A-025` SHA `92044f3d...`, remained byte-identical. Cause of PDF resave/serialization drift has **not** been established and must not be guessed.

The QA re-run used a **new, disjoint verified_run/raw directory**: copy original bytes only after checking against the original manifest SHA; refuse to overwrite an existing nonmatching destination; enforce `load_v22_staging` SHA check again. Root source-set digest for five original inputs: `fd0c5a64f3f37ef1d14f962e50ec837169c75eae3f7bcfbe44923fe386fa2980`. The original RAW and all forms are private/uncommitted.

## 2. AOTULE 2027 — resolve false-positive table by excluding image overlay

Original PDF `V22A-014` physical **p3** shows a school hierarchy **illustration / flowchart embedded as a raster** with four selectably printed English labels placed over it. The detector emitted `UNVERIFIED_TABLE_STRUCTURE` at bbox `[189.36,531.59,452.48,571.34]` inside image bbox `[49.22,504.87,553.17,774.73]`; that region is **not** a scholarship eligibility or financial table.

New `V22PartnerAnnexPdfHoldAdapter` (V2.2 staging only, parser version **2**) performs a **narrow exception** if and only if all of these facts match:

- exact **original RAW SHA** `832c549d...`;
- physical page **3**, four exact expected overlaid school-name text lines, each wholly inside the pinned figure region;
- exactly one original `UNVERIFIED_TABLE_STRUCTURE` finding wholly inside the same original image region.

It **removes four overlaid text blocks** (never promotes the raster/diagram into citation), and replaces the false-positive finding with an INFO `V22_PDF_NON_POLICY_ORG_CHART_EXCLUDED`. If any SHA, overlay, figure geometry or finding count drifts, **the old CRITICAL/HOLD is retained**. Other source PDFs are not exempted.

**Measured on exact original:** `V22A-014` **C2 text-only QA PASS**, **99 canonical blocks**, **6 preview groups**, **0 CRITICAL**, **1 INFO**. The 2027 daily stipend claim still has value **UNKNOWN** and the 2026 ~JPY2,000/day reference is historical only (p4). Passing this narrow parser gate is not C1 approval; source-field authorization and C3 signoff are separate.

## 3. Osaka OUICP — correct two aligned bullet heuristics, preserve real risks

Original `HLK-004` physical p2 contains **four bulleted prose paragraphs** (including 6–8 credit certificate, graduate/working-professional host-wide scope, Dec2026–Aug2027 schedule and 60-day presence). Two alignments were falsely detected as unruled tables at bboxes `[36.00,100.49,559.93,131.34]` and `[36.00,154.61,559.86,185.46]`. They are not row/column policy tables; this is visible in the original render and the paragraphs retain their original PDF locators.

For the exact Osaka original SHA `fc2ab7bc...`, and only if exactly **four original bullet text hashes** are present within the page2 ROI plus exactly **two original table-like findings**, reclassify those two findings as INFO `V22_PDF_ALIGNED_BULLET_LIST_NOT_TABLE`. **No text is removed** and **no real table/footnote issue is downgraded**. Changed bytes, unexpected text, or changed cardinality retain CRITICAL/HOLD.

**Measured on exact original:** Osaka `HLK-004` remains **C2 HOLD**, **96 canonical blocks**, **117 preview groups**, **29 CRITICAL `UNRESOLVED_FOOTNOTE_MARKER`**, with 2 reclassified INFO bullet findings. The 29 unresolved markers by original physical page: p2=2, p3=2, p5=1, p6=3, p7=4, p8=5, p9=3, p10=9. Source-wide note association needs manual review, including PSA course notes. The p11 original 8×2 scholarship table remains **reviewer-only**: 50,000 JPY/month for at most three months subject to selection; 80,000 JPY/month is the student's separate living-funds preparation, not a scholarship. No public citation until C1/C2/C3 field approval.

## 4. Other original-source control results

| Source | Original run, current parser | QA | Blocks / previews | Open blocker |
|---|---|---|---|---|
| HLK-002 AOTULE 2026 (historical) | partner-figure-guard v2 | HOLD | 42 / 7 | one p5 `TABLE_GRID_INCONSISTENT`; historical only |
| V22A-014 AOTULE 2027 | partner-figure-guard v2 | PASS **text-only** | 99 / 6 | C1 source-field signoff, C3 and future QREL |
| HLK-004 Osaka OUICP | partner-figure-guard v2 | HOLD | 96 / 117 | 29 unresolved footnote links |
| HLK-005 Osaka blank DOCX | docx-conservative v1 | HOLD | 46 / 2 | 14 tables, tracked-change and non-text; PII **NO_INDEX** |
| V22A-025 Trần Đại Nghĩa form | docx-conservative v1 | HOLD | 15 / 1 | two tables + non-text + sample identities **NO_INDEX** |

The existing source-bound staging loader, signed V2.1 parser, signed corpus admission and C3 publisher review are not altered. A separate synthetic regression suite checks expected overlay, SHA mismatch, unexpected fifth block, changed overlay and Osaka failure-to-bypass; local focused `17 passed` for figure guard plus partner source-bound staging tests.

## 5. Updated working evidence / remaining gates

- Source Manifest `246_RC1_ANNEX_ORIGINAL_SHA_REPLAY`: five exact original RAW vs earlier-staging hashes; explicit three source integrity corrections, parser and source gate.
- Tab `244_RC1_W1_ANNEX9_C2`: updated only `HLK-002`, `V22A-014`, `HLK-004` measured C2 fields; original source and owner approval remain distinct.
- Tab `240_RC1_W1_CLAIM_EVIDENCE`: AOT-018/019 record text-only QA on exact AOTULE original (no C1 publication authorization).
- Tab `241_RC1_W1_OWNER_DECISIONS`: AOTULE and Osaka C2 progress only; OWNER_PENDING, STEWARD_PENDING and NOT_ADMITTED unchanged.
- Gold `53_V22_G0_W1_EVIDENCE_GATE`: W1Q-012 updated for AOTULE source-bound text-only QA; remains `CANDIDATE_NOT_GOLD`, `UNMAPPED_UNTIL_C4`. W1Q-016 Osaka remains HOLD.
- Technical next: (i) systematically validate Osaka's 29 source table-footnote associations without inventing note attachments; (ii) resolve the historical AOTULE 2026 p5 table if its edition is needed; (iii) require owner field-level source admission, privacy signoff, then C4 chunk QREL.
- No index, C3 allowlist, Gold freeze, deploy or merge. `0/106` V2.2 sources ADMITTED.

**The previous annex QA report is preserved for traceability, but its original-C2-PDF runtime statements for the three rewritten staging copies are superseded by this report.**

## 6. Osaka footnote recovery queue — 29 exact issues, no invented links

On the **immutable original** `HLK-004` SHA `fc2ab7bc...`, reran `load_v22_staging → ingest → QA` and exported **all 29** `UNRESOLVED_FOOTNOTE_MARKER` CRITICAL instances as distinct `OSA-NOTE-01..29`. Each issue has original physical PDF page, original table row and column index reported by the parser, table bounding box, source hash, warning text, required independent check and NO_PUBLIC_CITATION/NOT_ADMITTED status. Count by physical page: **p2:2, p3:2, p5:1, p6:3, p7:4, p8:5, p9:3, p10:9**. There are **zero** entries on p11; this does not mean the p11 scholarship table is automatically an admissible source.

Additional source-text check found *candidate printed definitions* within these pages, but no automatic row-cell-to-footnote link is yet proven. At least these editorial boundaries are necessary:

- p2: `(*)` graduate enrollment-through-Aug-2027 explanation; verify the actual cell marker association.
- p3: `CoE*` explanation **and separate** spring course term `(*)` exception for Computational Materials Design; do not merge them.
- p5: `*` working-professional tuition liability note, not a general HUST postgraduate tuition rule.
- p6–7, p9: `*` choose 2–3 PSA courses and `**` Japan/suitable-term PSA course clause. A `1*` credit marker and a `(PSA)**` course label are not the same token.
- **p8 contains TWO separate programme tables with different `*` course selection requirements:** one programme says choose two or three PSA courses, while **Introduction to Computational Materials Design** says choose **two** PSA courses. Joining footnotes solely by the page number would misattribute course requirements.
- p10: `*` choose two or three PSA, `**` Japanese PSA attendance condition, and `***` two additional Halalan–Toyyiban subprogramme course requirements. Triple-star notes must not be collapsed into single-star rules.

**Stored working evidence:** Source Manifest tab `247_RC1_OSAKA_NOTE29_C2_QUEUE` (29 issues, two candidate-note columns). Reference: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=23689043. Local reviewer JSON `osaka_note29_queue.json` SHA-256 `2dee2c5395476b18c99bc18866878766dcded36c936627c3aa1614a4414a401d`; no text of personal forms or RAW embedded.

**Gate:** All 29 remain `HOLD_UNRESOLVED_FOOTNOTE`; candidate printed definitions are **not** resolved typed locator/row-cell relations. A verified next pass must compare the actual course table row and signed exact source-page note spans, save per-issue row/col-to-note evidence, then rebuild C2 proof. Do **not** downgrade warnings merely because `*` appears somewhere on the same page. C1/C3 still unsigned.

## 7. CI test stability and result

During CI #306, the Web guest per-minute rate-limit E2E test crossed a UTC minute boundary: three requests in one fixed-minute bucket, fourth in the next, so it correctly got 200 instead of 429. The test expected a perpetual rolling minute. **No production limiter bypass was demonstrated.**

Changed only `web/tests/v12.e2e.test.mjs` to discard boundary-crossing attempts and retry once using a fresh synthetic IP; preserves the fixed-bucket production rate limiter and 429 assertions. **CI #307 for that code commit completed SUCCESS**, including Windows/Ubuntu Python, Web, API, secret scan and cross-OS. The report-only updates after this commit must be separately checked; no merge/deploy.

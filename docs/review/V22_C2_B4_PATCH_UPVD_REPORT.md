# ScholarLens V2.2 — C2 batch 4 corrective pass and UPVD evidence audit (11 Nov 2026)

**Gate: ENGINEERING ONLY. C1 owner decisions PENDING. C3 0/106 ADMITTED.** No RAW edits, index changes, Gold/QREL edits or merge to `main`.

## 1. Regression on five earlier HOLD/WARN sources

| Source | Result on original RAW after proposed patch | Pending gate |
|---|---|---|
| V22G-016 Parul | **QA PASS** — 30 canonical blocks / 3 preview chunks; prior 26 wrong synthetic `/table/tr` locators resolved to original DOM `/tbody/tr` | C1 programme details / owner |
| HUC-003 Ruse | WARN/HOLD; `HTML_TABLE_HEADER_INFERRED` | Explicit reviewed table header, cycle/edition and issuer |
| HUC-007 Luxembourg | HOLD; 2 `HTML_LOCATOR_SCOPE_OVERBROAD` | Exact citation boundaries; two programme schemes |
| V22J-216 Gamuda | WARN/HOLD; `HTML_TABLE_HEADER_INFERRED` | Checked table rows and C1 cross-publisher rules |
| V22J-224 Goertek | WARN/HOLD; `HTML_TABLE_HEADER_INFERRED` | Checked table stage headers and award/condition relations |

Audited parser is V2.2-only; generic V2.1 parser remains unchanged. Upgraded audited parser version to invalidate old C2 config pins.

## 2. Contact privacy repair

Actual HUST originals **HUC-001 (AOTULE), HUC-005 (Niigata), HUC-010 (ICCR)** each contain one contact phone in canonical text. Earlier email-only outbound masking left it visible in embedding and model-answer paths. The draft patch masks Vietnamese mobile/landline shapes in both paths (`[PHONE]`), avoids ordinary dates and currency values, and bumps the signed index-input policy pin to `contacts-v6`. Original RAW/canonical provenance are not rewritten. **Source release privacy remains HOLD** until the final citation API/UI, retrieval and no-leak checks are complete.

## 3. UPVD–EMIC priority evidence: two new RAW sources

### V22G-054 — UPVD issuer PDF (SHA pinned)

- Original bytes SHA-256 `e7589c25aa58d17496f4ef587126fd38ceda76f93896d1324b5e0db110a8326c`; 9 physical pages.
- Existing `HybridPdfParserAdapter` extracted **133 blocks, including 5 tables**, but found **5 CRITICAL `UNVERIFIED_TABLE_STRUCTURE`** (physical pages 2, 6 and 9). This is **technical HOLD**; NOT a full V2.2 staging ParserService QA run.
- PDF p.4: incoming from Vietnam **6 undergraduate/master + 1 doctorate** slots; of the 6 student slots, four 6-month and two 10-month; **900 EUR/month** individual support.
- PDF p.5: travel grant **1,735 EUR** for Vietnam; support may vary with availability and need.
- PDF p.7: UPVD online window **25 February–19 April 2026**; applications after deadline rejected.
- PDF p.4: 70% grant first instalment after arrival; 30% after final online report.

### V22G-055 — HUST-local DOCX (SHA pinned)

- Drive raw object is a DOCX/OOXML ZIP itself, *not* a ZIP containing a second DOCX. Original SHA-256 `1f4744645f32acd871d812b3a59150aab8707d02b76a97a423ddcba40947d857`; visually rendered **2 pages**, 1 funding table; no compatible V2.2 DOCX staging adapter.
- DOCX p.1: HUST-partner local call describes **6 undergraduate/master (maximum 6 months)** and **1 doctorate (10 months)**, **900 EUR/month**, **1,735 EUR travel**; period **1 Sep 2026–31 May 2027**. The referenced HUST portal URL ends `/undefined`.
- DOCX p.2 explicitly states **19 April 2025** deadline. This conflicts with the issuer PDF p.7 **19 April 2026**, within documents about 2026–27 mobility. **Do not silently correct or choose one**: formal issuer/HUST owner evidence required. The PDF’s 4×6mo +2×10mo Vietnam allocation also differs in scope from the local DOCX max-6mo row; reconcile local vs programme-wide allocation with signed guidance.
- The DOCX includes public staff contact details. Do not copy them into index or chat artifacts without policy review.

## 4. Aggregated queue and next gates

- **44/106** distinct RAW SHA audited (42 previous + 2 UPVD).
- **34/106** have run the true V2.2 staging ParserService→QA→preview (unchanged count): after Parul repair **30 QA PASS, 4 QA HOLD/WARN**.
- **10** remain structure/not V2.2 pipeline tested among audited: 8 previous + 2 new UPVD documents. **62** RAW remain unaudited in this C2 process.
- New issue queue: (1) five UPVD PDF unverified table regions; (2) C1 issuer deadlines 2025 vs 2026 and quota/duration; (3) three header-inferred sources; (4) Luxembourg two overbroad spans; (5) phone-mask end-to-end validation; (6) DOCX adapter/locator/QA.
- **C3: 0/106 ADMITTED.** PR #9 remains a draft; no production BM25/Dense index or V2.1 signed snapshot changed.

## Evidence

- JSON with exact digest, per-PDF-block page locator hashes and finding location metadata: `V22_C2_B4_PATCH_UPVD_EVIDENCE_2026-11-11.json` and local `upvd_pdf_parse_evidence.json` (sanitized, excludes extracted phone/email).
- Both RAW originals are held in Drive and were not committed to Git.

## Signed queue pointers and regression

- [Tab 213: 10-source B4 results](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=1992261125)
- [Tab 214: C2 queue for 62 sources not yet RAW-audited](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=1992261126)
- [Detailed extracted PDF-block finding hashes and locations](https://drive.google.com/file/d/1WCOVWiPBx9ZH1qq8Itr0e_SQSOJnpK52/view)
- [Immutable-source evidence summary](https://drive.google.com/file/d/1wSAwmbpEEYm6AAdQca6KO3HQ_8MC1pKH/view)
- The repaired code is in draft PR #9; local targeted regression 522 PASS and GitHub Actions 6/6 PASS on app-code head `228d04363f60f4d38b1991461526eba39b17ebd0` before this documentation-only commit.

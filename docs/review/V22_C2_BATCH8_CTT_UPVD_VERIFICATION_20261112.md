# ScholarLens V2.2 — C2 Batch 8: CTT scoped parser and UPVD RAW table/locator review

**Date:** 2026-11-12 (Asia/Bangkok). **Work branch:** `fix/c2-v22-structured-html-ctsv-json-20261111` / draft PR #9. **Gate:** engineering-only. C1 owner approvals remain unchanged; C3 is **NOT_ADMITTED** for every item. No V2.2 source, index, Gold/QREL, signed V2.1 build, deployment or main merge was altered.

**Tracking:** [Source Manifest tab 219](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=518903664).

## 1. Grounded original RAW checks

Five exact archived bytes were downloaded independently from the existing Source Manifest; **5/5 SHA-256 match**. These five were previously recorded in other batches, so do **not** add them to the distinct RAW-audited numerator (49/106 from Batch 7); no new actual staging C2 PASS is claimed.

| Source | SHA-256 | Bytes | B8 original evidence and strict disposition |
|---|---|---:|---|
| `HUC-014` | `b80c5d7addd6e4b28bf920032df7d9bb1a33c4fd02ca87d5efa8f340007a2bc0` | 17,383 | CTT detailed pre-eligibility notice. Independent BeautifulSoup original-DOM segmentation yielded 15 parts, no structural preflight findings. **Original ParserService/locator/SourceQuality QA NOT RUN** in B8. Supporting evidence only; not final scholarship award. |
| `V22A-001` | `645d5f7b45716868bcabc356958c807140d09fa9b9f9c0b14165ba6849509ee0` | 16,405 | CTT detailed KKHT results-publication *schedule amendment*, 8 independently scoped parts. Source-bound original ParserService QA NOT RUN. Not a new scholarship award record. |
| `V22G-023` | `d60b6fea2269f6ad6e88a30595c52681c0616195b2a42a0b93fda8afcdab9b46` | 21,198 | CTT listing/index, **10 separate serviceContent cards**, NOT an article. Never concatenate or index as one policy; keep listing-only HOLD. |
| `V22G-054` | `e7589c25aa58d17496f4ef587126fd38ceda76f93896d1324b5e0db110a8326c` | 396,337 | Original UPVD 9-page PDF rendered and visually reviewed. Physical page 6 landscape thematic matrix has detected rightmost table x=733.72 pt beyond a page width ~596.04 pt. Table-cell/row-heading relations cannot be authenticated from this clipped source. Existing 5 UNVERIFIED_TABLE_STRUCTURE and Batch 6's 78 CRITICAL **remain effective**. Last physical page ends in the middle of required-documents section. |
| `V22G-055` | `1f4744645f32acd871d812b3a59150aab8707d02b76a97a423ddcba40947d857` | 19,526 | Original archived OOXML ZIP (itself a DOCX) rendered to 2 pages. Direct `word/document.xml` inspection: 16 nonempty body paragraphs; one table at **body block 5**, **3 rows × 4 columns**, no tracked changes/drawings. Table claims remain CRITICAL `DOCX_TABLE_STRUCTURE_UNVERIFIED` without audited typed cell locators. |

### PDF environment limitation

For this independent geometry preflight the available runtime was **pdfplumber 0.11.9 / pypdfium2 5.8.0**. PR pins require **pdfplumber 0.11.10 / pypdfium2 5.14.0**; offline installation failed because those exact packages were not cached. Do **not** present this as a pinned-environment full C2 rerun. Nonpinned pdfplumber found tables at physical pages 3, 4, 5, and 6, but the 17-column matrix from page 6 extends outside the page geometry. Simple table detection does not validate the x-mark assignments to HUST or other university columns.

### Preserved C1 conflicts

In `V22G-054`, the original nine-page PDF states an application deadline **19 April 2026**, and six Vietnam undergraduate/master mobility slots distributed **4 × 6 months + 2 × 10 months**. In `V22G-055`, the local HUST call explicitly states **19 April 2025**, and its undergraduate/master funding table states six slots of **max 6 months** (plus doctorate ten months). Both show **900 EUR/month** support. The differing dates, allocation scope and duration must remain separate evidence claims for owner review; **no silent date correction or programme-level reconciliation** is authorized. Original nine-page PDF is truncated and no independently archived full thirteen-page issuer guide was introduced here.

## 2. Source-bound CTT parser code

- Added staging-only `CttKkhtDetail2026ParserAdapter` (`hust-ctt-kkht-2026-detail@1`) to `src/sarag/adapters/parsers/v22_structures.py`.
- New manifest key `ctt_kkht_detail` is *required* and *permitted only* for `HUC-014` and `V22A-001`; unrelated `HUC-013`, `V22G-023` or generic parser bypass is prohibited for those IDs.
- Checks unique publisher article root, matching 2026.1 title/edition, no listing-card container; splits source `<br>` lines with original half-open `HtmlChildSpanLocator` and SHA, otherwise retains exact direct paragraph `HtmlLocator`. Fails closed on missing/ambiguous structure and unaccounted text. No publisher RAW saved in code/tests.
- Synthetic regression cases added in `tests/test_c2_v22_publisher_structures.py` for pre-eligibility line spans, amendment paragraphs, unrelated chrome and fail-closed listing/wrong edition.
- **CI:** original implementation failed intermediate Ruff checks; subsequently repaired. GitHub Actions **run #156 (43072587128)** at code commit `086420659977e8b87dae0c70671764aa63c3b42a` finished **6/6 jobs PASS** including Ubuntu/Windows tests, web, API, gitleaks, and cross-OS comparison. This is **synthetic CI**, not original RAW ParserService QA.
- The independent local BeautifulSoup segmentation for 15/8 parts is NOT repository `ParserService → locators → QA → PREVIEW` and does not authorize final C2 PASS.

## 3. Gates, privacy and next actions

- **C2:** new CTT code **synthetic CI PASS**; original CTT RAW end-to-end replay **PENDING**. `V22G-023` listing-only **HOLD**. `V22G-054` five unverified PDF tables/78 historical critical findings **HOLD**. `V22G-055` table **HOLD**. `HUC-008` selected DiscoverNUS empty body HOLD and `HUC-013` claim-granularity WARN remain from B6.
- **Privacy:** `HUC-001`, `HUC-005`, `HUC-010` outbound phone masking passed synthetic/RAW preview checks in B6 but real deployed UI, citation panel, history, server logs and caches are **NOT VERIFIED**. Keep privacy release HOLD.
- **C1:** date, duration, country quota vs HUST allocation, CTT source role and edition evidence remain owner review items.
- **C3:** `NOT_ADMITTED` for all; no corpus candidate allowlist, index, release, production UI or main update.
- **Next:** re-run exactly pinned RAW CTT sources using PR-head `load_v22_staging` and inspect original typed locators and claim sentinels; execute UPVD PDF under pinned PDF dependencies and visually QA all five affected table regions; acquire the independently archived complete UPVD issuer source before owner review; perform private deployed-browser privacy audit with original data and no contact values in reports.

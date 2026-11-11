# ScholarLens V2.2 — C2 Batch 11: original RAW QA for ASPX and HUST news

**Date:** 2026-11-12 (Asia/Bangkok). **Working branch:** `fix/c2-v22-structured-html-ctsv-json-20261111` / draft PR #9. **Release policy:** C2 technical QA cannot authorize C1 source/audience approval or C3 admission.

**Source Manifest:** [tab `222_V22_C2_B11_REAL_RAW_REPLAY`](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=582055009).

## 1. Source-bound ASPX correction

- `V22G-053` is HUST postgraduate-office reporting of **Hanoi PhD support**, **supporting/not a distinct HUST student scholarship**. The archived ASPX field `MainContent_ctl00_ctl00_lblPageContent` contains a blank `<p>` followed by a nested `<p>` with six paragraphs and an ordered list with two distinct issuer-document references.
- Existing `HustAsPxArticleParserAdapter` returned one broad **1,294-character PARAGRAPH**. This was not granular enough for a single claim citation and must not be called C2 claim-locator PASS.
- New staging-only `HustAsPxNestedPhdPolicyParserAdapter` (`hust-aspx-v22-phd-nested-paragraphs@1`) emits **1 heading + 6 paragraphs + 2 separately located document references = 9 blocks**.
- Each emitted block carries the original `HtmlLocator`, strictly within the two unique ASPX ID fields, and exact normalized text round-tripped to its one pinned original DOM element.
- Parser fails closed on wrong article title, loose text, nested tables/unsupported children, missing paragraph/list structure or omission of visible text. `V22G-053` can only select `aspx_hust_phd_nested`; unrelated IDs cannot select it and that source cannot bypass via generic or older ASPX adapter.
- The source text cites a Hanoi government decision and associated references. **This audit does not assert that the cited issuer rules establish eligibility for HUST undergraduates, nor does it verify the attached decisions themselves.**

## 2. Actual archived RAW end-to-end replay (no C3 indexing)

Exact manifest-matched original HTML files were fed to `load_v22_staging → ParserService → SourceQualityService / QAAssessmentService → masked PREVIEW`. Ingestion twice into the same snapshot produced equal parser run IDs, block IDs, QA status and masked preview hashes.

| Source ID / retained C1 role | SHA-256 | Bytes | C2 local RAW QA | Blocks | Exact locator audit | Claim probes | Preview chunks |
|---|---|---:|---|---:|---:|---:|---:|
| `V22G-053` / supporting, not distinct programme | `5ac2d9d1a1e3d13883b06b71d426129494c7cff60edcc3f6235a078a745d34c9` | 28163 | **PASS** | 9 | **9/9** `HtmlLocator` | 4/4 | 2 |
| `V22G-013` / DAAD, HOLD audience | `55dcac8e5fe4a0d030542e08f6371ef08afebc2b1fb7025875d953fa278e9523` | 103125 | **PASS** | 9 | **9/9** (8 `HtmlLocator`, 1 `HtmlChildSpanLocator`) | 2/2 | 1 |
| `V22G-003` / Fulbright FLTA, HOLD audience | `85915e8535106fbb7d9a28c53a95696a09537637bde120eac639a4e6dffa3278` | 127818 | **PASS** | 21 | **21/21** original DOM (including list contents) | 3/3 | 5 |
| `V22G-025` / GROW researchers, HOLD audience | `10ad67f7e694c13b308293d78a2b9e978f3cea63ded44bec66d1019c616a7ed8` | 110283 | **PASS** | 5 | **5/5** original DOM (including list contents) | 2/2 | 1 |
| **TOTAL** | all four pinned | | **4 local technical PASS** | **44** | **44/44** | **11/11** | **9** |

**Method:** Original element paths were independently regenerated from the same SHA-pinned DOM, required to resolve to a unique node, and compared to normalized block text. `HtmlChildSpanLocator` child ranges were verified by the hash-bound original-child resolver; `LIST` blocks were compared to the sequence of original list items after removing display-only bullet prefixes. No claims from navigation, publisher footer, unrelated listings or JavaScript were accepted.

**Run fingerprint:** staging root SHA-256 `ff283a9ef641506177f521b0fdba8f61ef78571b254a6258f6554cbe73850dd0`. SHA-256 of local sanitized metadata JSON `b6135bc9abbc68545d669c4de015b0e6edac3970ed057212040683ea1d7901cd`. Original RAW, personal contacts, publisher text passages and user data were **not** committed.

## 3. Truthful status and remaining blockers

- Real RAW replay used **Python 3.13.5** because the container cannot download/install Python 3.12 (offline DNS failure). Project declares **Python >=3.12,<3.13**. These four are **local RAW PASS, supported-runtime parity PENDING**. Do not sign off C2 production admission.
- Local synthetic suites `test_c2_v22_publisher_structures.py` + `test_v22_staging_loader.py` ran **37/37 PASS** with the amended candidate. The full test collection could not complete from the deliberately trimmed source artifact because `scripts/check_repo_hygiene.py` was absent. GitHub CI should be the authoritative full checkout regression; do not claim complete local suite.
- DAAD, Fulbright FLTA and GROW remain **`HOLD_AUDIENCE_NOT_INDEX`** at C1 even though their bounded HUST news bodies parse cleanly. `V22G-053` remains supporting-only, with underlying Hanoi decisions unverified.
- All four sources were previously part of the **56/106 independent source-scope preflight count in Batch 10**, so the distinct preflight numerator stays **56/106**. New Batch 11 PASS results do not add four new sources to that metric.
- Phone masking on the real deployed UI, UPVD PDF/DOCX table and conflicting deadline evidence, DiscoverNUS empty selected policy, and other unapplied owner C1 decisions remain OPEN.
- **C3 = `NOT_ADMITTED`** for all. PR remains draft and unmerged. No V2.2 corpus allowlist, production index, Gold/QREL, signed V2.1 snapshot, deployment or `main` was modified.

**Next:** reproduce the same immutable four-source replay under Python 3.12 with pinned dependencies and compare run/preview digests; expand source-bound parsing to HUST exchange guidance and continue the remaining 50 source-scope preflights without confusing them with C2 QA PASS.

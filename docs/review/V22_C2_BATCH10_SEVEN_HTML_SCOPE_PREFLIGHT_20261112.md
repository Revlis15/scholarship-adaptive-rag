# ScholarLens V2.2 — C2 Batch 10: seven remaining HTML original-RAW scope preflights

**Date:** 2026-11-12 (Asia/Bangkok). **Mode:** independently SHA-pinned RAW HTML + source/article boundary triage; **NO ParserService/SourceQuality QA in this batch**. Admission remains prohibited. No source was reclassified in C1 or admitted at C3.

**Source Manifest evidence:** [tab 221](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=550397267).

## 1. Byte identity and source-boundary findings

All seven original HTML files came from the exact Drive snapshots cited in queue tab 214; **7/7 SHA-256 match** their manifest pins. These are **seven distinct queue items not counted in B7/B8/B9 scope preflight**. Therefore, the running *source-scope preflight* tally moves **49/106 → 56/106** (50 remaining). This metric is not the same as `106/106` global manifest SHA integrity already recorded on 10 November, and must not be labelled `C2 PASS`.

| Source | SHA-256 | Bytes | Structural finding, NOT C2 PASS | C1 role retained |
|---|---|---:|---|---|
| `V22G-053` | `5ac2d9d1a1e3d13883b06b71d426129494c7cff60edcc3f6235a078a745d34c9` | 28,163 | Exact ASPX `lblName` / `lblPageContent` unique. Direct scoped adapter probe emits 1 heading + 1 **broad article paragraph**; no claim-specific locator validation; needs source-bound paragraph split and actual staging QA. | `SUPPORTING_NOT_DISTINCT_PROGRAMME` |
| `HUC-022` | `8f57657396ea42e32d93cfe9b7c3b074166cf432e7b0b2a6060daab9e4a66df1` | 123,318 | HUST student international exchange **general guidance** has one `article` but seven total `h1` from content plus site chrome, eight page-level tables and 284 links; isolate article root and remove footer/nav/contacts before content QA. | `SUPPORT_ONLY_C1_REVIEWED_NOT_DISTINCT_PROGRAMME` |
| `V22G-056` | `bcadd5525ea2ba1f4ba4ad88c9730f7a089bf2ae0fd809771b52dd72cf3dae8c` | 15,262 | Bounded CTT detail page; two attached PDF links carry **2018** and **2018–2019** filename dates. The HTML alone does not evidence current 2026 award rules. Archive and QA attachments separately, then C1 owner reviews historical relevance. | `SUPPORTING_NOT_DISTINCT_PROGRAMME` |
| `HLK-018` | `76b1a067c75a03ac16efa33a87ea0f7c78d675bd257d6257cf807839740dc860` | 25,914 | ICCR portal HTML has 32 scripts, 923 visible non-script characters and no article/H1 scope; current selected call details not established. Acquire source-bound official call, not homepage chrome. | `SUPPORTING_EVIDENCE_REQUIRE_QA` |
| `V22G-013` | `55dcac8e5fe4a0d030542e08f6371ef08afebc2b1fb7025875d953fa278e9523` | 103,125 | DAAD news page: 7 `h1`, 299 links, broad navigation; source-bound news/article parser needed. Existing audience HOLD remains. | `HOLD_AUDIENCE_NOT_INDEX` |
| `V22G-003` | `85915e8535106fbb7d9a28c53a95696a09537637bde120eac639a4e6dffa3278` | 127,818 | Fulbright FLTA news page: 7 `h1`, 310 links, 1 table (page-level); do not infer table headers or eligibility. Existing audience HOLD remains. | `HOLD_AUDIENCE_NOT_INDEX` |
| `V22G-025` | `10ad67f7e694c13b308293d78a2b9e978f3cea63ded44bec66d1019c616a7ed8` | 110,283 | GROW 2026 scientist programme news page: 7 `h1`, 306 links, heavy chrome; existing audience HOLD remains. | `HOLD_AUDIENCE_NOT_INDEX` |

**Independent audit JSON SHA-256:** `efb9a002f68258461bc8d218f650cf840cbd85aeee5a42119ad7eef3668b11b7` (derived structural metadata, not original RAW).

## 2. Boundaries and next concrete work

- **Never** use overall page text or the seven site-chrome H1 elements as article claims. For `V22G-053`, do not treat one broad ASPX paragraph as claim-level citation PASS merely because a direct adapter extracted it with no findings.
- `HUC-022` is general exchange instructions, not a distinct exchange award. `V22G-056` is an index to older PDFs; it is not a 2026 rules update by itself. `HLK-018` is not enough to establish scholarship funding, deadline, eligible cycle, or intake.
- For `V22G-013`, `V22G-003`, and `V22G-025`, **C1 audience/status HOLD is still in force** even if a future parser extracts text cleanly.
- After source-scoping patches, rerun exact snapshot bytes via `load_v22_staging → ParserService → SourceQualityService → preview` with original DOM/claim locators. Check footer, navigation, contacts, tables and attachment provenance. Original PDF attachments need their own source IDs/hashes and C1 claim review.
- No C1 approval, no C3 admission, no index rebuild, no changes to V2.1 signed corpus, benchmarks, deployed app or `main`.

**Overall after B10:** at this *independent source-scope preflight* layer **56/106 inspected, 50/106 remaining**. Actual C2 technical PASS totals must be reported separately from this number, including the Python 3.12 parity caveat in Batch 9.

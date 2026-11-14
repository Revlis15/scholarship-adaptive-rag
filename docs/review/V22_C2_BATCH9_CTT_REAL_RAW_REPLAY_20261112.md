# ScholarLens V2.2 — C2 Batch 9: actual SHA-pinned RAW replay of CTT notices

**Date:** 2026-11-12 (Asia/Bangkok). **Scope:** original RAW → `load_v22_staging` → `ParserService` → `SourceQualityService` / `QAAssessmentService` → masked staging preview. **Non-admitting audit only.** C1 remains owner-dependent and C3 remains `NOT_ADMITTED`.

**Records:** [Source Manifest tab 220](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=882053516).

## 1. Exact technical replay and identity

The 4 source bytes used for the actual staging replay match their archived manifest SHA-256; a fifth original source (`V22G-023`) was read only as a negative parser-selection/structure guard.

| Original source | SHA-256 | Actual staging C2 QA | Blocks | Masked preview chunks | Typed locator proof |
|---|---|---|---:|---:|---|
| `HUC-014` (HUST 2026.1 preliminary eligibility notice) | `b80c5d7addd6e4b28bf920032df7d9bb1a33c4fd02ca87d5efa8f340007a2bc0` | **PASS / PARSED, 0 findings** | 15 | 2 | **15/15** original DOM locator round trips (13 `HtmlChildSpanLocator`, 2 `HtmlLocator`) |
| `V22A-001` (HUST 2026.1 results-publication postponement) | `645d5f7b45716868bcabc356958c807140d09fa9b9f9c0b14165ba6849509ee0` | **PASS / PARSED, 0 findings** | 8 | 1 | **8/8** original DOM element locator round trips |
| `HUC-013` (HUST Trần Đại Nghĩa award eligibility notice) | `f81e841c3a0f3f892211223f2804c971eb9829d7cfafe63ee4fd0ca62f69ae93` | **PASS / PARSED, 0 findings** | 38 | 4 | **38/38** original DOM locator round trips (37 `HtmlChildSpanLocator`, 1 `HtmlLocator`) |
| `HUC-008` (DiscoverNUS negative regression) | `950253101d1707e3d8a604eeacc7bb115dc1db7e9b7295ff4bf7785941261b87` | **HOLD** (2 CRITICAL) | 0 | 0 | Remains `QLDT_SELECTED_POLICY_EMPTY` + `INSUFFICIENT_CONTENT`, no related-card fallback |
| `V22G-023` (CTT listing, **not** staged) | `d60b6fea2269f6ad6e88a30595c52681c0616195b2a42a0b93fda8afcdab9b46` | **NEGATIVE CONTROL, not QA execution** | 0 | n/a | Source-ID binding rejects `ctt_kkht_detail`; direct adapter extraction fails closed with `CTT_KKHT_LISTING_NOT_ARTICLE` |

- Actual parser: `hust-ctt-kkht-2026-detail@1` from draft PR #9 (code SHA snapshot `e94ba4f98a40a70f0e71c93f885b221f41dfe486`; the only extra file in that temporary export commit was a short-lived source-bundle CI workflow, subsequently removed).
- Staging snapshot root digest: `142e3314e1233a803eb2c37549e8c0fc6bbd8a197f3e02acbc03556241ce29d4`.
- `HUC-014` parser run ID: `d053c479afde75fe1aa16dcbb4c53c669a8f4bee1dcd1c76ecfa1a8658d01535`.
- `V22A-001` parser run ID: `c6e7abf5ba3a3d5aaa23d003f372750117b22b5675386ed04654323242c7fe05`.
- `HUC-013` parser `hust-ctt-v22-notice-scoped@2` run ID: `69d58efd892e5732ae2513af4e6be42bb43b49191148d9bd9bf50326e74ab4ad`.
- Repeating ingestion in the same isolated snapshot yielded identical parser run IDs, canonical block IDs, QA status and masked preview digests. All 61 locators resolved uniquely inside the original article root and round-tripped exactly to source block text. Footer, site navigation and unrelated content were excluded.

### Environment parity caveat

This **actual RAW replay used local Python 3.13.5, pydantic 2.13.5**; `pyproject.toml` explicitly requires **Python >=3.12,<3.13**. It therefore establishes **RAW technical PASS in the available audit runtime, not an exact supported-runtime release sign-off**. The existing PR #9 synthetic workflow passed 6/6 jobs on its supported CI environment in Batch 8; that is not a substitute for this RAW replay. Next step: repeat the exact same SHA-pinned manifest under Python 3.12 and compare run/preview digests before closing environment parity.

## 2. Sixteen claim-specific original-locator checks

In `HUC-014`, source-body assertions resolved exactly one original locator each for: (a) **pre-eligibility only, not an award** (block 4), (b) **tentative week-10 award announcement** (block 6), (c) **17:00 on 01/11/2026 is a feedback/bank-account-submission deadline, NOT a scholarship application deadline** (block 13), and (d) **official award result to follow** (block 5). All four are typed `HtmlChildSpanLocator` claims.

In `V22A-001`, three claims matched unique source-block locators: (a) **results publication postponed** (block 3), (b) **replacement date to be announced later** (block 4), and (c) **Decree 179/2026 as stated background** (block 2). All three are scoped `HtmlLocator` claims. No assertion about the substance/validity of the decree is made here.

In `HUC-013`, nine independently anchored claim assertions covered **K71 Group 1 OR**, **K67–K70 Group 2 AND**, **GPA ≥2.0 and conduct ≥50 for HK2025.2**, **Group 2 tuition benefit anchored to HK2025.2**, **Group 4 amounts 5/10 million VND**, **exclusion of some named awards exceeding 10 million VND in HK2026.1**, **16:30 on 09/10/2026 as application-paperwork deadline**, and a separate **tentative week-10 results statement**. Each hit was a unique `HtmlChildSpanLocator` resolving exactly against the preserved HTML body. Earlier Batch6 had a `WARN` / 2-block finding on `HUC-013`; current PR9 parser version 2 produced 38 blocks, zero findings. This is technical replay only, not approval of eligibility facts.

**Open C1 temporal precedence:** `HUC-014`'s older tentative week-10 forecast must not be served as the latest definite award date after the newer `V22A-001` notice postponed it. Distinguish the feedback deadline from application deadlines. This claim-level relationship is documented for C1 decision; it was **not** auto-resolved by the C2 parser.

## 3. Unchanged release gates and next actions

- **C2 scope:** three newly demonstrated actual RAW staging QA PASS results, subject to **Python 3.12 parity**. No original RAW count increment: these sources were already among the 49 integrity-preflight records; do not infer corpus-wide completion.
- **C1:** `HUC-014` and `V22A-001` remain **supporting-policy/announcement sources, not stand-alone scholarships**. C1 owner signoff remains pending on all release candidates.
- **C3:** Every item remains `NOT_ADMITTED`. The isolated `IngestionResult.indexable` status means technically parseable; it is **not C3 permission** to index. No release allowlist, production build, Gold/QREL, database or UI was changed.
- **Open blockers:** `HUC-008` selected NextData policy remains empty; `HUC-013` now passes original-DOM claim-granularity replay, but Python 3.12 parity and C1 review remain OPEN; UPVD PDF's 5 table regions/DOCX table and 2025-vs-2026 deadline dispute remain HOLD; the live UI/citation/history/log phone-masking release audit remains OPEN.
- **Next operator action:** Python 3.12 RAW parity replay; continue next SHA-frozen queue through the exact pipeline; progress C1 decisions separately by evidence and family; do not merge PR #9 merely because technical CI passes.

**Privacy:** No original HTML, student record, private contact values, or user chat history were committed. Only source IDs, archived SHA, parser/run hashes, claim labels, finding codes, and aggregate QA measurements are recorded. Sanitized local machine-readable evidence SHA-256: `e5de6175d328b3f3daa51757773317c43179fbd23755a53d2023a57f3adca047` (not RAW).

# ScholarLens V2.2 — C2 Batch 12: five new SHA-pinned HTML, two actual QA replays

**Date:** 2026-11-12 (Asia/Bangkok). **PR:** #9 (Draft; unmerged). **Evidence index:** [Source Manifest tab 223](https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit#gid=1476423478).

No source was approved at C1, admitted at C3, indexed, or deployed. Prior role/audience/edition decisions remain intact.

## 1. New independent RAW scope preflight: 5/5 original SHA match

These five queue items had **not** been counted in the earlier 56/106 scoped-original preflights. Their immutable Google Drive HTML was downloaded and SHA-256 verified without modifications. The running **distinct source-scope preflight count increases from 56/106 to 61/106** (45 not yet scoped at this layer). This **does not** change the separately completed manifest-wide 106/106 hash audit and is **not** a count of C2 PASS.

| Source | SHA-256 | Bytes | Original DOM / C1 gate |
|---|---|---:|---|
| `HLK-001` | `9be18be58d60cb2d961594dea3a2e87c2236d23e1b6d7414b8a34c87a0e168d1` | 118488 | AOTULE news article has unique `bodytext`, but archived title says **Summer Program 2026**, contains **2025 submission dates**, and source role remains **HISTORIC_VERSION_QUALIFY**. Must not promote this 2026 announcement as 2027 policy. |
| `V22G-047` | `28054ce8e681a17905b9f8320a9fdfb162236a421306dd03be2d0ca144282e2d` | 465569 | SEED-2 Canada economics-school HTML has **5 article elements**, 230 page links and 46 scripts. No unique programme article root has been bound/QA'd. Keep source in supporting role; **ParserService not run**. |
| `HLK-013` | `9dbfc2a261c9d1a5fa99152489eefd1920ac6173d3c2e4600d99c9e0093bd3ea` | 17966 | HUST CTT detail heading states **Trần Đại Nghĩa học kỳ II năm học 2025–2026**, a historical call separate from active `HUC-013` HK2026.1. Prior **HISTORICAL_HK2025_2_NEGATIVE_CONTROL_C1_REVIEWED** stays; **ParserService not run**. |
| `V22G-015` | `e77bf20f93a904c3fd4d1d529119beab584fd5b7e8c86517807ea58bbc8d1a69` | 132725 | HUST UST-KITECH 2026 **introduction/consultation event** news page; `bodytext` unique; source role **SUPPORTING_NOT_DISTINCT_PROGRAMME**, not an individual scholarship award call. |
| `V22S-001` | `0a0e23e978d7eca2ea1795a1ab15166a900899a1e15e4e0f26754ef30475c243` | 14151 | CTSV application technical shell, no article/main policy root, zero links or tables, only **4 visible non-script characters**. **EXCLUDE_TECHNICAL_SHELL** remains C1 recommendation, **ParserService not run**. |

## 2. Actual `load_v22_staging → ParserService → QA → masked PREVIEW` replay

Both archived SHA-pinned source files were re-ingested twice from a deterministic local staging manifest. Their original DOM article roots were unique and 23 emitted typed locator paths were independently validated against the same original HTML.

| Source | Actual local QA | Blocks / original DOM locator checks | Findings | Preview chunks | C1 role |
|---|---|---:|---|---:|---|
| `V22G-015` | **PASS** | **13 / 13**, including original HTML lists | none | 2 | Supporting-only HUST news event |
| `HLK-001` | **WARN** | **10 / 10** original DOM paths, including table origin | `HTML_TABLE_HEADER_INFERRED` | 3 | Historic version; not 2027 scholarship policy |

**Locators do not resolve uncertain semantics:** `HLK-001` contains a headerless HTML table. The generic parser infers its first row as the table header, and this is deliberately **WARN**, pending original column-to-value verification. Do not make the table PASS solely because its table element path exists. Its old programme/date/cycle must remain separate from 2027 variants.

**Privacy probe:** the `HLK-001` historical source includes one raw phone-number token in the archived contact list. The audited **masked staging PREVIEW did not reproduce that token (0 leaked)**. This is limited to the local preview; citation surfaces, chat answer, history, caches and server logs in the real deployed UI **remain unverified**. No number or personal contact is copied to GitHub/Sheet.

**Claim anchors:** `V22G-015` 4/4 unique source-anchored probes (intro session date, room, funding subsection and eligibility subsection). No claim-level interpretation of actual scholarship eligibility or funding is approved; the linked award guidelines require their own source snapshots and C1 review.

**Independent sanitized metadata JSON SHA-256:** `c64ad45797b0d36f7440c33d9f7980893f0c3f67d294c49e8e51563a9019ec0f`. No original RAW text, user data, or phone numbers are committed.

## 3. Runtime / CI and release state

- Both real-RAW replays ran on local **Python 3.13.5**, while project supports **>=3.12,<3.13**. Exact Python 3.12 **RAW parity is still OPEN**, not a release sign-off.
- The previous Batch11 nested-ASPX code patch was corrected using the **exact Ruff autofix/format diff** from a temporary CI workflow; that workflow was removed. GitHub Actions **CI run #171**, commit `b012963d819931e206d7e6aa52679ea996a5ce54`, completed **6/6 PASS** (Ubuntu/Windows Python synthetic suites, API 512 MiB, web BFF/UI, gitleaks, cross-OS). This is synthetic CI, not the original-RAW replay.
- C1 remains owner-signoff pending; **C3 NOT_ADMITTED** for all five sources and all V2.2 records. No C3 list/index, Gold/QREL, V2.1 snapshot, deployed app, or `main` was changed.

**Next action:** source-specific SEED-2 article-root locator QA, additional CTT historical negative-control checks, inspect and explicitly verify AOTULE table headers if historically relevant, then continue the remaining 45 non-scoped raw items. Preserve issuer/cycle distinction and live UI privacy HOLD.

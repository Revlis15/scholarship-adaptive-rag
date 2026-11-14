# ScholarLens V2.2 — Batch 17: five ICCR original PDF source roles and HRA policy conflict

**Date:** 2026-11-12. **PR:** #9 Draft. **Inputs:** original immutable RAW from Source Manifest for ICCR 2026–2027. **Scope only**; no parser-source whitelist expansion, claim admission or C1 owner override.

## Original SHA-pinned documents and issuer/source roles

| Source | Original SHA-256 | Bytes | PDF pages (text-bearing) | C0/C1 candidate source role |
|---|---|---:|---:|---|
| `HLK-010` | `2b6469c9965c12838da96a54f3fa2fa65c75a48c294a50813ca924e99a0f7948` | 259851 | **14 (14)** | ICCR 2026–27 applicant guidelines, HUST-hosted copy; **HOLD_POLICY_EDITION**, not a separate scholarship |
| `HLK-019` | `d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2` | 444947 | **17 (17)** | ICCR 2026–27 applicant guidelines, differently laid out; **HOLD_POLICY_EDITION**, not a separate scholarship |
| `HLK-020` | `bf41d669981d6a4fcb592df2860548449fe1599647127608008278be56b896b5` | 242770 | **1 (1)** | ICCR **revised issuer process timeline**, distinct from embassy's local hardcopy deadline |
| `HLK-022` | `fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a` | 203583 | **10 (10)** | Rules for receiving Indian **universities/institutions**, not candidate-facing application steps |
| `V22A-024` | `40a8368bb3c96665b5063440b6d9e5aad612f17eabfaf6f72418af2c01f87305` | 1139598 | **5 (3)** | Composite Hanoi Embassy ICCR promotional poster + checklist and legacy university list. First **2 image-only** pages; p3–5 is list “empanelled from A.Y. 2023–24 onwards”, **not verified current-cycle roster** |

All five bytes rehash exactly to the Source Manifest. First/last pages were rendered and visually inspected; the conflicting guideline pages were separately rendered at legible resolution. **C2 ParserService not run**, no claim-level typed source locator PASS inferred. The composite legacy list and image-only pages remain table/OCR/visual HOLD.

## Critical source-to-source contradiction, independently verified in original PDFs

**Ex-India travel policy 2026–27**: when a student stays outside India beyond the permissible period (or travels too many times), two ICCR applicant guideline copies state different deductions at paragraph **11(1)(d)-(e)**:

- `HLK-010`, original **p10**: the deduction covers **stipend and House Rent Allowance (HRA)**.
- `HLK-019`, original **p12**: the deduction is of scholarship allowances **excluding HRA**.
- `HLK-022`, university-facing rules **p9**, section 14, repeats the **stipend and HRA** wording, but this cross-publisher consistency **does not approve a preferred winner**.
- Independent line-level comparison (normalize whitespace and case, exclude short layout fragments) finds **505/507 overlapping long lines** in each applicant PDF; exactly two changed substantive lines express the HRA exception. Original-page rendering confirms this difference **is not an OCR/parser hallucination**.
- The contradiction was already flagged in Manifest **tab 135 ICCR source matrix**. Batch17 adds **repeatable original-source SHA + page-specific visual evidence**, not an owner policy decision. Keep **P0 SOURCE_CONFLICT_HOLD** until version authority and publication timestamp are verified.

**Safe QA/answer behavior:** never assert that HRA will or will not be withheld for long/extra overseas leave. Present both dated/identified source wordings with page locators, explicitly state uncertainty and recommend issuer clarification. Do not let a majority vote (2 documents vs 1) choose a legal/financial entitlement automatically.

## Separate actor-specific ICCR dates (do not conflate)

- `HLK-020` one-page revised issuer timeline: A2A **student portal 27 Feb–22 Apr 2026**; university processing/mission review has different later stages. This is a **national process** timeline.
- `V22A-024` Embassy of India in Hanoi campaign poster p1: **15 Apr 2026** advertised local applicant deadline, and distinguishes an **A2A online submission** plus **one paper dossier to Embassy**. Whether the local stage was amended by the revised national process is **NOT VERIFIED**; preserve stage, publisher and timestamp. This timing difference is not automatically an error or a national portal extension.
- `V22A-024` p3–5 lists university partners from **2023–24 onwards**, not a guaranteed approved list in the 2026–27 call. `HLK-009` 100-page university/course catalogue likewise requires row/edition verification, and should not automatically provide admission or course eligibility.

## Gates

- Batch17 adds **5 newly scoped originals** → cumulative **75/106** distinct source-scope preflight, **31 awaiting scope**. The full-corpus SHA integrity audit and C2 actual ParserService QA are separate counters.
- No ICCR applicant PII read/collected; source documents are publisher guidance. Original PDFs and rendered pages are **not** added to GitHub; only this bounded text report and sheet rows.
- `C0`: source-role proposals, **no additional programme ID**; `C1`: source authority/version/publisher chronology **PENDING**, financial HRA conflict **HOLD**; `C2`: **NOT_RUN** on these five; `C3`: **0/106 ADMITTED**.
- Sanitized local preflight metric JSON SHA-256 `84bce046d04f8e9c99fc0631774475a98b57cd7c26ac1d224f3ec639cc49e17b` covers Batch16–17's 10 sources.

**Required next:** verify ICCR 14p vs17p source publication dates and signed corrigenda; seek owner decision on HRA rule and local A2A/embassy deadline relationship; build source-ID-bound PDF structural QA rather than globally whitelisting all PDFs; continue remaining 31 source-scope preflights.

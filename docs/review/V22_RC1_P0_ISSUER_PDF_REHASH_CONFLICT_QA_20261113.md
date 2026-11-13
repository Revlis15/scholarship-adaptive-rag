# ScholarLens V2.2 — P0 issuer-original PDF rehash, physical-page QA and C1 contradiction evidence
Review date: 2026-11-13 | PR #9 Draft | C0/C1 evidence / manual PDF-page QA only

## Decisions preserved
- Product audience: HUST students, scholarship + international exchange, no UK-only limitation.
- This pass compares exact existing PDF RAW files to their source manifest; **not** a new complete 106-source audit or a real ScholarLens ParserService run.
- Original bytes are already archived on the project Google Drive; copied into a temporary local verification workspace only. No applicant files, CVs, passports or student records used.
- Owner/steward source-and-field approval **NOT_SIGNED**, 14 gate values preserved. C3 `NOT_ADMITTED` **0/106**, no corpus index/Gold freeze/main merge. Do not infer issuer-signed corrigenda.

## 1. Byte-exact source checks

All five below were independently re-downloaded through the existing Drive connector, checked with SHA-256 (each **equals tab 236 manifest**) and inspected with `pdfinfo`. Relevant PDF pages were visually rendered for comparison against extracted text; do not misrepresent this as all-page visual inspection or automated C2.

| Source ID | PDF pages | Original bytes | Original SHA-256 | Physical pages visually QA'ed | Source role |
|---|---:|---:|---|---|---|
| `V22A-021` | 7 | 526768 | `3c9faf766be343cf3e116489294a5c0ce9c4c13826af004bc59e1ec9da7396d0` | 6 | Niigata Oct 2026 issuer **DRAFT** |
| `HLK-019` | 17 | 444947 | `d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2` | 12, 15 | ICCR AY2026–27 applicant guidelines |
| `HLK-022` | 10 | 203583 | `fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a` | 9 | ICCR AY2026–27 university guidelines |
| `HLK-020` | 1 | 242770 | `bf41d669981d6a4fcb592df2860548449fe1599647127608008278be56b896b5` | source text PDF p1 | ICCR revised A2A online portal calendar |
| `V22A-024` | 5 | 1139598 | `40a8368bb3c96665b5063440b6d9e5aad612f17eabfaf6f72418af2c01f87305` | source text p1 | ICCR university/institute catalogue; NOT Vietnam mission circular |

Private archive source links: 
- V22A-021 https://drive.google.com/file/d/1lax6csAYMCKG1un8W-k9g0PmPHXHgqgD/view
- HLK-019 https://drive.google.com/file/d/1JCZlTkN5WUJMiVhODsifnVD7RT39lfGE/view
- HLK-022 https://drive.google.com/file/d/1A2H10auPHlSmwuUOwmVRqYAmyAjP9_M0/view
- HLK-020 https://drive.google.com/file/d/1eLOMXznf_4Us9CdJCyBVTm4P3lvEcQGr/view
- V22A-024 https://drive.google.com/file/d/1Ah6Cx6JtUW50or1IiV8XrPdFO5GN0JGj/view

## 2. Niigata G01 — original draft is not a final MEXT award

From `V22A-021`, PDF physical p6, printed p6, Section 10:
- Oct 2027 doctoral PGP programme is a **draft dated Oct 2026**. The repeating top banner explicitly says scholarship is available only if MEXT adopts the programme **by December 2026**, subject to a possible final revision.
- Scholarship period proposed **2027-10-01 through 2030-09-30** (p6, §10(2)), while HUST `HUC-005` 2027 notice says **2026-10-01 through 2029-09-30**. Exact issuer/HUST-cycle conflict remains. Do not silently correct HUST or index both as alternative current durations.
- `JPY145000` on p6 §10(1) is printed with red caveat: monthly stipend for 2027 admission **not announced yet**. Therefore final 2027 funding rate is **UNKNOWN/PROVISIONAL**, not guaranteed JPY145000.
- P2 §3 Note/§6: host pre-screen/nomination document target **10 Nov 2026**, whereas p2 §5 lists later formal host application receipt **13–14 Jan 2027 by 16:00 JST**. HUST's **29 Oct 2026** public nomination deadline is an earlier **HUST actor**. These are distinct steps, not simply three inconsistent versions of the same deadline.
- Graduate admission, MEXT nomination and actually **receiving** the award remain three distinct conditions; no scholarship is guaranteed for all admitted students.

C1 status: `G01=HOLD_DRAFT_OCT2026`. Requires an actual published final post-adoption Niigata 2027 guideline and HUST/issuer reconciliation before source-field admission.

## 3. ICCR G04 and G07 — confirmed 2026/27 same-year HRA policy contradiction, plus typed PDF table

**Critical: the discrepancy is between TWO 2026–27 official ICCR guidelines, not just a past-year circular.**

- `HLK-019` 17p applicant guidelines **physical p12 printed -12- §11(b)(1)(d)-(e)** say in cases of ex-India >60d or more than two departures, deduct entire scholarship allowances **excluding HRA**.
- `HLK-022` 10p university guidelines **physical p9 §14(b)(1)(d)-(e)** say the same triggers deduct entire scholarship allowances, expressly **stipend AND HRA**.
- Both sources agree ex-India generally max 60 paid days/year, max two periods; no deduction within 30d per period, 50% *stipend* for a continuous period >30d through 60d. Subject to additional separate PhD data collection exception.
- A 2025 mission circular or generic FAQ must **not** override these two same-year instructions without a signed issuer clarification/edition policy. Neither can the model select the applicant vs university wording as controlling. `G04=HOLD_EXINDIA_HRA_POLICY_EDITION` stays unchanged.

**Visual table structure blocker:** both PDF allowance tables (`HLK-019` physical p15 §15 and `HLK-022` physical p9 §13) display Grade-I city HRA **INR6500** and Other Cities **INR5500** in cells vertically spanning **UG, PG, Ph.D. rows**. In PDF-extracted linear text, HRA amounts appear next to UG only, with apparent empty PG/PhD cells. These ARE ROWSPAN CELLS, **not a declaration of no HRA for PG/PhD**. The corresponding stipend values are UG INR18000, PG INR20000, PhD INR22000.

Required C2 QA: on **actual original PDFs** produce typed row/column/cell locators and QREL for both tables, verifying `HRA city × level` spans. Do not index `PG_HRA=0`/None as a fallback. `G07=HOLD_ROW_VERSION` still.

Public ICCR 2026/27 university document: https://a2ascholarships.iccr.gov.in/assets/site/docs/Guidelines_for_university.pdf
Applicant document: https://a2ascholarships.iccr.gov.in/assets/site/docs/applicant_guidelines_beforefilling.pdf

## 4. ICCR G05 — distinguish portal date, local mission cutoff and catalogue

- `HLK-020` revised process calendar, physical p1, has **A2A online student application from 27 Feb through 22 Apr 2026**. Later University/Mission review windows extend into May/June, but are different **actor** stages. This 22 Apr date must not automatically replace Hanoi/HCM paper-file deadlines.
- `V22A-024`, despite a general scholarship filename, is a **5-page institution catalogue**, not a Vietnam embassy/consulate notice. It cannot establish age, local deadline or HRA entitlement.
- A separately found HCM Consulate letter (web-only, not in 106 RAW) states A2A through 30 Apr 2026 and paper documents by 05 May with UG/PG 18–40 and PhD up to 50; this conflicts with other actor/scheme versions and has NOT been SHA-registered in this pass. See public host https://hcmus.edu.vn/wp-content/uploads/2026/02/Cong-ham-Thong-bao-Hoc-bong-ICCR-2026-2027.pdf . Do not conclude from its web text that it amends all HUST/Hanoi calls. Still request dated official mission amendments and matching scholarship scheme rules.
- `G05=HOLD_LOCAL_DATE_AND_SCHEME_AGE_ACTOR` unchanged.

## 5. Persistent trackers and exact new evidence

Source Manifest https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit
- New native Sheet **`254_RC1_P0_ORIGINAL_PDF_CLAIM_DELTA`** (gid **1959770650**) contains **13 individually bounded original claim QA rows** (NIG-R01–R06, ICCR-R01–R07) with source ID, byte length, SHA, physical page, section/paragraph, conflict partner, next action and explicit `NOT_APPROVED_FOR_PUBLICATION`, `NOT_ADMITTED`. This is **manual source QA, not C2 runtime PASS**.
- Source Manifest `239_RC1_GATE14_WORK` cells **F2, F5, F6, F8** carry non-mutating QA notes, linked back to tab 254.
- `248_RC1_C0_RECON_51` cells **M36, M39** and `253_RC1_C3_CANDIDATE26_PREFLIGHT` cells **M16, M18** have non-mutating evidence notes. Owners' status cells and source IDs are unchanged.
- Local sanitized checksum ledger `pdf_original_sha_recheck_20261113.json` records exact five SHA-256 and inspected physical page lists; *no* private applicant data.
- The 106 V2.2 RAW membership, 51 families, 26 bounded C3 review candidates and 0/106 admission remain unchanged. PR #9 Draft; no merge, no Index/Gold/QREL freeze. G01/G04/G05/G07 and privacy C2 gates still HOLD.

## Next actions in source-first priority

1. Before Dec 2026 Niigata adoption, keep provisional fields unknown; recheck **issuer final version** only after MEXT decision, then add a new source edition rather than overwrite existing `V22A-021`.
2. Seek ICCR authoritative signed 2026–27 policy for ex-India **HRA including vs excluding**, and separate Hanoi/HCM scheme-level mission deadlines; do not use unrelated universities' calls as HUST facts.
3. Run real ParserService on **HLK-019 p15** and **HLK-022 p9** to preserve HRA rowspan, typed cell-to-claim locators, and privacy scrub. Compare outputs vs manually verified visual structure.
4. UPVD third-call conflict remains as before in tab 251: six Vietnam-wide mobility slots 4×6mo +2×10mo vs one-semester sentence, exact issuer 13p RAW still uncaptured; do not falsely mark resolved. Fourth call distinct and edition-dependent; requires separate official HUST scope evidence.
5. After C1 source/field owner approvals and C2 original-source PASS, prepare candidate digest for C3. Until then **no public claim admission**.

**Verdict:** original byte integrity PASS 5/5 with bounded physical-page source QA; new C1 contradiction and table structure evidence reproduced. **G01/G04/G05/G07 HOLD, owner UNSIGNED, C3 0/106.**

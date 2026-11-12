# ScholarLens V2.2 RC1 — Wave 1 C1 evidence triage + Golden G0 candidate expansion

**Date:** 2026-11-12. **Scope:** HUST scholarships and international exchange programmes, multi-country. **PR:** #9 Draft.  
**Important:** C1 source/field publication approval PENDING; C2 full RC1 chunk/citation gate PENDING; C3 **0/106 ADMITTED**; Gold V2.2 **0 approved**. No production/release index changed.

## 1. Reproducible source review

Eight primary public RAW files were re-fetched from the ScholarLens Drive archive, read directly (5 CTSV JSON, 3 official HUST HTML), and rehashed locally. All 8 SHA-256 digests agree with the current Source Manifest:

| Cycle | Source ID | Raw SHA-256 | Role in Wave 1 |
|---|---|---|---|
| Nitori 2026–27 | V22J-265 | 8642b979ed83f377b6bfb476deb094e0c4a4e4fd8786e54fa77b3c92134e33bd | CTSV original substantive call |
| Chắp Cánh Bách Khoa K71 | V22J-250 | ad5d0b159eeccaf227a3f0682184537ef4c32757bc8cbf1bde38149d06af447b | CTSV original substantive call |
| AOTULE Science Tokyo 2027 | HUC-001 | afaaf9f3ac5527cd87890184c38a08c6f9bcca676f25545a8f665ed431b6f89e | HUST archived notice |
| Osaka OUICP postgraduate 2027 | HUC-004 | 6ded9ce481b7e4faaa4463d0ef089fab7c4ef4bfee66fa9a791b96a522c3750a | HUST archived notice |
| Trần Đại Nghĩa HK2026.1 | HUC-013 | f81e841c3a0f3f892211223f2804c971eb9829d7cfafe63ee4fd0ca62f69ae93 | HUST CTT archived notice |
| EVN AY2026–27 | V22J-249 | 52d746168ad2cba46d788d7629cb867193f37ab0e38f429922a64a6d74f82a95 | CTSV original substantive call |
| Nhật Minh 2026 | V22J-266 | 000d17b81a6985f857efaff769f4145ae7c8ecfabef402eed2d1010b40e87a2a | CTSV original; eHUST mirror remains separate provenance |
| Petrolimex HK2026.1 | V22J-260 | 9ab04aacb2eacb1358765dbef7aa6ea43700dd7744ec5f89b3aac63464088bdf | CTSV original substantive call |

**Additional source-role discovery:** Re-fetched `V22G-017__students.html` (425,242 bytes; SHA-256 `1607fe902f0633d0c16ad453aa9f715cc58a0205242cf02e3078cab84e402e2f`). It has **zero literal occurrences of “Nitori” in its original HTML**, and appears to be a generic student-portal landing page. Its previous Wave-1 PRIMARY assignment was corrected **only in working tabs** to a proposed quarantine; `V22J-265` is the substantive Nitori source. Final source-role signoff belongs to the owner. No RAW bytes were modified.

The original C1 claim QA rows (e.g., AOTULE tab116, Osaka tab121, EVN tab169) were used as secondary reviewed evidence; related PDF/DOCX/XLSX annex bytes were **not** independently rehashed in this pass. A SHA match does not imply parsed-claim correctness, source authority over another document, or admission.

## 2. New live working tabs

Source Manifest workbook:
- `240_RC1_W1_CLAIM_EVIDENCE`: **78 unique bounded/guarded claim candidates**, grouped by 8 programmes. Every row retains prior QA claim ID, stated locator, source, source-integrity scope, caution/unknown, C1 owner gate and C2 exact-claim locator gate. 62 are ordinary bounded candidates, 16 require special caution, source quarantine, historical reference or evidence hold. **None is marked approved for public claims.**
- `241_RC1_W1_OWNER_DECISIONS`: 8 programme-level review packets, each with rehashed primary raw SHA, source roles, safe wording, blockers, explicit owner question, C2 next gate and owner/steward decision PENDING.
- Updated only working tabs `236`, `237`, `238` for `V22G-017` provisional quarantine and `V22J-265` source role. Historical/source-master tabs were not overwritten.

Gold RC1 working workbook:
- `52_V22_G0_W1_Q32`: **32 new question candidates**, 4 per programme: **25 ANSWER**, **7 ABSTAIN** (preliminary), each with expected fact atoms, prohibited inference, linked claim ID lineage, source, draft locator, as-of date and NO-GOLD/NO-QREL labels.
- All **69 question-to-source-claim references** were checked against the 8 existing C1 claim QA tabs: **0 missing IDs**. This checks IDs, **not** entailment or final source authority.
- Existing V2.1 60 main questions, 14 smoke, 96 source-level QREL, previous 30/20/10 migration triage and frozen Gold were **not rewritten**.
- A QA correction expanded the evidence sheet by 16 source-grounded claim IDs (eligible cohorts/schools, K71 hardship and quota, Osaka programme boundary, Trần Đại Nghĩa exact GPA/DRL, EVN common scope, Nhật Minh payout/zero-placeholder, Petrolimex first-degree and semester-6 rules). Updated nine Golden question lineages. **Every one of 69 lineage references now resolves to the new 78-row Wave1 claim evidence tab (0 orphan IDs).** This validates referential integrity, **not** semantic entailment.

## 3. High-risk claim/cycle distinctions that must survive C2

1. **Nitori:** 20 × 13m VND, K69/K70 + CPA>=3.2 (through 2025.2) + conduct>=65 in 2025.2. A pending *other sponsored award* is an exclusion; do not import Nhật Minh's weaker “already received” rule.
2. **K71:** 9 × 18m VND **per semester**, talent OR TSA>=70 OR accepted THPT blocks>=25, plus hardship/eligible school. Renewal is conditional; numeric renewal CPA/DRL **UNKNOWN**.
3. **AOTULE:** June–August 2027, max 2 nominations, not 2 guaranteed awards; 2027 stipend **UNKNOWN**; previous 2026 JPY/day reference is not a 2027 entitlement; 25 Nov submission inclusive hour ambiguous.
4. **Osaka:** HUST postgraduate OUICP ≠ undergraduate OUICP-S. HUST notice 2 funded plus potentially 2 self-funded places; host 50k JPY/month up to 3 months is conditional and only supported by annex, requiring new C2 original locator QA.
5. **Trần Đại Nghĩa:** K71 alternative admission requirements differ from K67–K70 combined GPA/conduct; current period HK2026.1. Clause concerning orphan/no-support/over age 22 remains ambiguous; competing-award disqualification is strictly **over** 10m VND.
6. **EVN:** group A (EVN parent-company employee family + hardship + CPA>=2.0 + conduct khá) and group B (other students + CPA>=3.2 + conduct khá) are distinct; no invented numeric conduct score.
7. **Nhật Minh:** one programme across eHUST/CTSV, averages over terms 2025.1 and 2025.2; 10m per award, **not zero**; exclusion applies to received sponsored award in HK2026.1. eHUST duplicate+placeholder guards remain.
8. **Petrolimex:** exact four school-major pairs including Business Analytics; three per-semester 10/15/20m tiers under CPA2.5/3.2/3.6; 10 **supplementary** offers not proven 30 awards. Work commitment is *priority wording*, not verified universal contract obligation.

**Additional locator-drift flag:** Prior Petrolimex C1 QA uses normalized paragraph numbering (e.g., `PTRL-D015 Content P11`), while a straightforward raw HTML paragraph enumeration counts the visible employment-preference line as P12. Preserve the exact original span and parser-version locator; **do not silently treat draft p numbers as typed production citation locators**.

## 4. Next concrete C1/C2 gates

- Source steward/owner decides preliminary Nitori source quarantine and accepts/excludes each of 8 programme-cycle scope packets; no automatic signing.
- Rehash and visually verify remaining supporting ANNEX PDF/DOCX/XLSX for AOTULE/Osaka/Trần Đại Nghĩa; require source role, publisher, edition, PII exclusions and exact C1 fields.
- Run the actual source-bound **ParserService → structure-aware chunking → claim-to-typed-locator** pipeline on the 8 primary RAW + approved annex candidates in local/dev, with table/AND-OR/edition assertions. Fail closed on any field with unresolved claim support.
- Produce `candidate_chunks.jsonl`, `candidate_claim_evidence.jsonl`, source SHA/path/provenance checks and a C2 QA log. Keep all under non-admitting staging; **do not update C3 allowlist/index**.
- After signed C3 freeze and C4 index, remap QREL to real chunk IDs and double-review each selected new question. Rebuild NEW held-out TEST by leakage groups, never claim the prior seen V2.1 TEST is pristine.

**New crosswalk validation:** `240` contains 78 unique claim IDs distributed across eight programmes (11/10/6/10/11/9/10/11). `241` has eight pending owner records. `52` contains 32 unique candidate question IDs (25 ANSWER, 7 ABSTAIN) and 69 declared claim links, all resolving to `240`. `V22G-017` source-role quarantine is only a proposed working-layer decision.

**Current official counts remain unchanged:** C1/C3 release approval: pending; C3 admitted `0/106`; Gold V2.2 approved `0`. This is a completed **Wave1 original-RAW integrity + bounded evidence/Gold-candidate preparation pass**, not a finished corpus or evaluated Golden Set.

### Live records
- Source: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit
- Gold: https://docs.google.com/spreadsheets/d/1me-ZD51SZAKs9PDOO6C9b0L_41BYGWPnlqp05oQKBoE/edit

# ScholarLens V2.2 — ICCR 2026–27 C1 delta: ex-India HRA and actor-specific dates

**Audit:** 12 November 2026. Source-role / C1 claim interpretation only. No publication approval or C2 real-RAW parser QA.

## 1. Narrow policy conflict: HRA deduction when abroad, NOT existence of HRA

All three source PDFs include a **monthly House Rent Allowance** column: grade-I-city INR 6,500; other cities INR 5,500; separate monthly stipend UG/PG/PhD INR 18,000/20,000/22,000. Do not imply HRA is excluded from the basic scholarship. The substantive conflict is the **ex-India travel deduction rule**, specifically after >60 days abroad in an academic year or more than two trips:

| Frozen source and role | Exact page | Clause in original | Disposition |
|---|---|---|---|
| HLK-010 — 14p HUST-hosted applicant rules, SHA 2b6469c9965c12838da96a54f3fa2fa65c75a48c294a50813ca924e99a0f7948 | p10, §11(1)(d,e) | Deduct all allowances **stipend AND HRA** | POLICY_EDITION_HOLD |
| HLK-019 — 17p ICCR applicant rules, SHA d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2 | p12, §11(1)(d,e) | Deduct all allowances **EXCLUDING HRA** | POLICY_EDITION_HOLD |
| HLK-022 — 10p ICCR university guidance, SHA fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a | p9, §14(1)(d,e) | Deduct all allowances **stipend AND HRA** | UNIV_DIRECTION_NOT_AUTOMATIC_SUPERSESSION |

All three PDFs also list housing allowances separately in their benefit tables. The conflicting lines are in the ***exception to normal payment***, not standard housing entitlement. No dated ICCR corrigendum, effective-date priority or signed 2026–27 supersession notice established in the evidence package. The historical [ICCR 2025–26 policy](https://iccr.gov.in/sites/default/files/2026-02/Guidelines%202025-26.pdf) limits HRA under an older ex-India mechanism; **historical negative-control only**. Never settle a policy dispute by counting 2-to-1 documents.

**Answerability:** For basic recipient allowances, cite applicable 2026–27 table and context. For long/extra overseas trips, report both incompatible clauses and state NOT_CONFIRMED_PENDING_ICCR_ISSUER. No guaranteed net HRA or waiver amount.

## 2. National A2A deadline vs Hanoi/HCM Embassy document receipt

| Publisher/source | Actual date and actor | C1 guard |
|---|---|---|
| ICCR public Timeline-AY-2026-27.pdf, **current rendered page** at https://a2ascholarships.iccr.gov.in/assets/site/docs/Timeline-AY-2026-27.pdf and frozen HLK-020 SHA bf41d669981d6a4fcb592df2860548449fe1599647127608008278be56b896b5 | Revised A2A **student portal 27 Feb–22 Apr 2026**; university review through 31 May, Missions through 15 Jun; later dates **not student application** | ISSUER_REVISED_ONLINE_DATE_VERIFIED. Some search index still displays earlier 15 Apr version; the latest rendered official PDF actually says 22 Apr, and issuer extension was announced 17 Apr 2026. |
| HUST HUC-010, Hanoi Embassy poster V22A-024 p1 and CIED notice | **15 Apr 2026** local Hanoi submission and supplementary paper dossier | Historical local notice not confirmed amended after national Apr17 extension; **DO NOT overwrite**. |
| Consulate General of India, HCM City, signed note HCM/327/01/2026 dated **24 Feb 2026** | Online **27 Feb–30 Apr 2026**, *paper supporting documents* by **5 May 2026** | Separate south-Vietnam mission and **older** notice; NOT a national post-extension date or Hanoi extension. |
| ICCR central A2A FAQ and HLK-010 §1(b) | Scholarship application can be submitted **only online on A2A** | Paper asked by Embassy may be a different supplemental/verification step, **not an alternate paper scholarship application**. |

Official corroboration: [17 Apr 2026 Houston extension notice](https://www.cgihouston.gov.in/section/news/11-iccr-extended-date-for-2026-2027/), [ICCR 2026–27 Dili Embassy revised timeline](https://www.indembassydili.gov.in/page/iccr-scholarship-2026-2027/), [24 Feb HCM diplomatic note](https://hcmus.edu.vn/wp-content/uploads/2026/02/Cong-ham-Thong-bao-Hoc-bong-ICCR-2026-2027.pdf), [Hanoi/CIED 15 Apr notification](https://icd.uet.edu.vn/events/thong-bao-hoc-bong-chinh-phu-an-do-iccr-nam-hoc-2026-2027-2408/), [central FAQ](https://iccr.gov.in/scholarship-faqs-1).

**Independent extra eligibility conflict:** HCM note says age UG/PG 18–40 and PhD max 50, whereas frozen general ICCR applicant guidelines §3(e) say 18–35 and max 40. This is an **additional mission/scheme/edition conflict**; do NOT automatically grant the more permissive age, or assume that 2026–27 general limits apply to all special schemes without scheme-specific confirmation.

All these 2026 dates are **past as of 12 Nov 2026**. The presence of an A2A student registration form does not prove intake reopened.

## Staged negative-answer regression prompts (not Gold/RC1)

1. Is HRA ordinarily listed as an ICCR benefit? **Yes, for awarded students, subject to city and actual applicable scheme; distinct from free accommodation.**
2. Does an ICCR scholar on an ex-India period over 60 days definitely lose HRA? **UNKNOWN: incompatible 14p/17p/10p clauses.**
3. Is HRA preserved after more than two trips in one academic year? **UNKNOWN: same version conflict.**
4. Can the assistant pick stipend+HRA deduction because two PDFs say so? **No majority rule; request authority chronology.**
5. Which 2026 A2A deadline is updated? **22 Apr 2026 per revised ICCR timeline, with prior 15 Apr source.**
6. Was the Hanoi paper dossier automatically extended to 22 Apr? **Unverified, Hanoi local advert says 15 Apr.**
7. Does HCM letter 30 Apr mean Hanoi deadline was 30 Apr? **No, different mission/earlier note; no transferable extension.**
8. Can an applicant replace A2A online submission with paper? **No; local hardcopy can be supplementary.**
9. Are ICCR UG/PG age up to 40 and PhD up to 50 automatically applicable to all Vietnamese applicants? **No: older HCM letter disagrees with issuer general guide 35/40; hold scheme/authority clarification.**

## Explicit gate disposition

- **C0:** ICCR umbrella / scheme identity not multiplied by each guideline or regional office notice.
- **C1 G04:** ISSUE_REFINED_EX_INDIA_HRA_DEDUCTION; normal monthly HRA table supported but issuer rule on exceptional deductions **HOLD**, not approved.
- **C1 G05:** A2A revised 22Apr established, local Hanoi 15Apr remains separate unverified amendment; HCM 30Apr historical actor-specific variant; age conflict newly scoped under same G05 actor/scheme review.
- **C2:** Image-only Hanoi flyer pages, table row reading, PDF claim locators and public preview masking still NOT_RUN in actual ParserService for this package.
- **C3:** 0/106 sources admitted; no release/index/Gold/RC1/PR#9 merge or public publication.

Manifest: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit

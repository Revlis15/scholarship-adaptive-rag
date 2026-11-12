# ScholarLens V2.2 — B23: SeoulTech 2027 scanned 3+2+2-page original-source visual QA

**Date:** 2026-11-12. Scope: independently rendered and visually inspected all 7 original scan pages from three Source-Manifest files; **not OCR, not current app ParserService/typed table locators, not C1 owner signoff, not C3 admission**.

## Originals and boundaries

- V22A-002: **3-page** CIED August 2026 nationwide notice for SeoulTech (March 2027 intake), image-only PDF. Original SHA256 2db3a326edaffbbc00bbfed7a3854cac609fd2392c6ef2c2da9f2ff4863824aa.
- V22A-003: **2-page** bilingual graduate department / English-medium course-level matrix, image-only PDF. SHA256 6bb527ec4f106965afd3e62cc99f588be9b4b0b3293514f76e1f06c59d36bfdd.
- V22A-004: **2-page** blank CIED SeoulTech application form, image-only PDF. SHA256 85ea8e4369f88ef6db7288a71f9fbcb55e9371fc9d8815b2d6ccd05a1d43b659.
- All three original hashes match existing tab84 Manifest entries, but file-level identity alone is not publication admission.

## CIED notice claim preflight from the three physical scan pages

| Claim / scope | Physical page and source | Visual reading; C1 guard |
|---|---|---|
| Call and cycle | V22A-002 p1 header | CIED notice signed/datestamped August 2026 for SeoulTech **March 2027** intake; degree programmes **Master, PhD, integrated Master–PhD**, English-medium. **Do not confuse with GKS SeoulTech scheme**. |
| HUST specificity | p1 §II.1 | **20 scholarships announced under nationwide CIED/SeoulTech notice**, subject to application review; NO verified 20 allocated specifically to HUST or each major. |
| CIED submission | p1 §I.6; p3 §V | Deadline **20 September 2026** in local original; past as of 12 November 2026. Application described as PDF scan sent to CIED mailbox. Do not store actual applicant personal files. |
| Award categories | p1 §II.2 and p2 top | Type1 **100% tuition** plus year-one dormitory support; Type2 **100% tuition**; Type3 **75% tuition**. Not all recipients obtain free housing or full living expenses. |
| Course duration | p2 §II.3 | Master standard 24 credits, scholarship support up to **5 semesters**; PhD 36 credits up to **6**; integrated 60 credits up to **9**, with extra-semester limitations conditional on incomplete progress. Not guaranteed for every candidate. |
| Admission thresholds | p2 §III | Highest-degree GPA **at least 8.0/10** and **IELTS Academic 6.5 or equivalent** as advertised. Check official issuer equivalency/individual dossier; no arbitrary TOEFL conversion. |
| Maintenance | p2 §IV | Previous-semester enrollment/completion **6 credits**, cumulative academic performance **3.5/4.5** and no course under **C0**, plus host compliance. Distinguish first-round entry rules from maintenance. |
| Form data | V22A-004 pp1–2 | Blank fields include name, birthday, passport, phone, email, GPA and referee. **TEMPLATE_ONLY**, no filled personal/sensitive data allowed into RAG, preview, logging, chat history. |

## V22A-003 bilingual programme matrix — manual cell-level read

Header uses **o = programme offered**, **x = not offered** for the academic level in the English-medium catalogue. Columns: **Master**, **PhD**, **Integrated Master–PhD**. Each row here is transcribed from the specified physical page; programme availability does NOT guarantee a particular funded scholarship, university admission, HUST reserved quota or personal eligibility.

| Page | Row | Major in original bilingual scan | Master | PhD | Integrated |
|---:|---:|---|:---:|:---:|:---:|
| 1 | 1 | Mechanical Design & Robot Engineering | o | o | o |
| 1 | 2 | Mechanical Engineering | o | o | o |
| 1 | 3 | Safety Engineering | o | o | o |
| 1 | 4 | Materials Science & Engineering | o | o | o |
| 1 | 5 | Automotive Engineering | o | o | o |
| 1 | 6 | Civil Engineering | o | o | o |
| 1 | 7 | Architecture (Architectural Engineering Program) | o | o | o |
| 1 | 8 | Architecture (Architecture Program) | o | o | o |
| 1 | 9 | Electrical & Information Engineering | o | o | o |
| 1 | 10 | Electrical Engineering | o | o | o |
| 1 | 11 | Computer Science & Engineering | o | o | o |
| 1 | 12 | Smart ICT Convergence Engineering | o | o | o |
| 1 | 13 | Chemical & Biomolecular Engineering | o | o | x |
| 1 | 14 | Environmental Engineering | o | o | o |
| 2 | 1 | Food Science & Biotechnology | o | o | o |
| 2 | 2 | Fine Chemistry | o | o | o |
| 2 | 3 | Metal Arts & Design | o | o | x |
| 2 | 4 | Fine Arts | o | x | x |
| 2 | 5 | Sport Science | o | x | x |
| 2 | 6 | MSDE (Manufacturing Systems & Design Engineering) | o | o | x |
| 2 | 7 | Smart City Engineering | o | o | x |
| 2 | 8 | Semiconductor Engineering | o | o | o |
| 2 | 9 | Future Energy Convergence | o | o | o |
| 2 | 10 | Railway System Engineering | o | o | o |
| 2 | 11 | Railway Construction & Policy | o | o | o |
| 2 | 12 | Energy Policy | o | o | o |
| 2 | 13 | Radiological & Medical Sciences | o | o | o |
| 2 | 14 | Biomedical Sciences | o | o | o |

**Row and column sanity checks:** **28 rows** total (14/p1, 14/p2). Master's o 28/28. PhD o **26/28** (Fine Arts and Sport Science = x). Integrated o **22/28**; six x (Chemical & Biomolecular Engineering, Metal Arts & Design, Fine Arts, Sport Science, MSDE and Smart City Engineering). Each column status is tied to the same source page/row, not a free-floating label.

## Independent official web cross-check (source-role QA, not approval)

- The [CIED's own official announcement dated 21–22 August 2026](https://cied.vn/2026/08/21/chuong-trinh-hoc-bong-sau-dai-hoc-tai-dai-hoc-khoa-hoc-va-cong-nghe-quoc-gia-seoultech-han-quochoc-bong-sau-dai-hoc-tai-dai-hoc-khoa-hoc-va-cong-nghe-quoc-gia-seoultech-han-quoc/) independently confirms **20 places subject to results**, March 2027 entry, three degrees, three scholarship tiers (100% + year-one dorm, 100%, 75%) and 20 Sep 2026 deadline. The scanned three-page notice is thus not based solely on an undocumented third-party mirror. Do not infer HUST-specific reserved places.
- SeoulTech's [own graduate-scholarship site](https://en.seoultech.ac.kr/adm/scholar/grad/) describes **other** programmes, including International Graduate Student Scholarship and SeoulTech Alliance Scholarship. It explicitly lists **HUST** as a Vietnam partner for the Alliance scholarship, which advertises 100% tuition and first-year dorm preference. These benefits are **NOT automatically identical** to a CIED/SeoulTech award in the 2027 CIED notice. Keep **CIED_2027_CALL** vs **SEOULTECH_ALLIANCE / GENERIC_GRADUATE** as **SEPARATE_SCHEME_UNTIL_ISSUER_CONFIRMS_RELATIONSHIP**.
- SeoulTech's [global scholarship page](https://global.seoultech.ac.kr/apply/scholar) corroborates general academic maintenance requirements including minimum previous-semester credits and GPA, but these are not a substitute for a final recipient's award letter.

## Gate disposition and output usage

- **C0:** CIED SeoulTech 2027 nationwide study grant core candidate and matrix+form supporting attachments, NOT 28 independent scholarship cards, NOT GKS SeoulTech.
- **C1:** 28-row manual visual *source-structure* QA staged; owner must still verify issuer edition, HUST targeting, exact scholarship restrictions and acceptance; funding applicability by major **HOLD**.
- **C2:** Actual source-ID-bound PDF image parser, OCR/text-vision handling, typed row-cell locator provenance, page-level citation preview and privacy tests **NOT_RUN**. This manual read must **NOT** be labelled automated parser QA PASS.
- **C3:** 0/106 sources admitted, no index, release snapshot or Gold/RC1 changes. PR #9 Draft.

Rows mirrored to native Manifest tab 232 as **MANUAL_IMAGE_CELL_QA_NOT_C2_PASS**, maintaining exact source-id, original SHA and physical page/row location.

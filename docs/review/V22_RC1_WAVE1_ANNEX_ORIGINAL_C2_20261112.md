> **PROVENANCE CORRECTION (2026-11-12, later pass):** The original Drive RAW hashes were verified, but three separate local PDF *staging copies* used for the earlier runtime table below had different SHA-256 from the manifest originals (HLK-002, V22A-014, HLK-004). Treat the earlier parser execution numbers for these three as **SUPERSEDED_FOR_PROVENANCE**, not evidence of an exact-original parser replay. A fresh verified-original run supersedes those rows: [SHA correction, AOTULE diagram and Osaka bullet report](V22_RC1_ANNEX_C2_ORIGINAL_SHA_CORRECTION_FIGURE_BULLETS_20261112.md). No owner or C3 approvals changed.

# ScholarLens V2.2 — RC1 Wave 1: original annex C2 re-fetch and provenance QA

**Execution:** 2026-11-12, non-admitting local staging. **PR #9 Draft.** C1 publisher/field approval **HOLD**; C2 composite programme **PARTIAL/HOLD**; C3 **0/106 ADMITTED**. No index, Gold freeze, merge or deployment.

## Original RAW acquisition and integrity

Re-fetched all nine named annex/supporting RAW files through the connected Source Manifest's authenticated Google Drive links. Compared SHA-256 over the **actual stored bytes** against original manifest records: **9/9 PASS**.

| Source | File type, role | SHA-256 verified | C2 actual state |
|---|---|---|---|
| HLK-001 | HTML, AOTULE 2025 historic | `9be18be58d60cb2d961594dea3a2e87c2236d23e1b6d7414b8a34c87a0e168d1` | historical only, no 2027 admission |
| HLK-002 | PDF, AOTULE 2026 historic | `92448c17adefce720610faf8897984c6b037ac7ecb52287023d9ec04812ad7e0` | **HOLD**: `TABLE_GRID_INCONSISTENT` physical p5 |
| HLK-003 | PNG, AOTULE 2027 promotional poster | `2c57be5d10718cfa0fb06268eba04117c7854751ddcf7336f12a7f9c022c0d84` | visual-only; no OCR/text chunk |
| V22A-014 | PDF, AOTULE 2027 host outline | `832c549dc8d8d6103ddbc242781a40ab4e9aa6950ea15a03068a2a809cd40054` | **HOLD**: `UNVERIFIED_TABLE_STRUCTURE` physical p3 |
| V22A-015 | XLSX, AOTULE 2027 example application | `9cfc8233e2a40eb6be511e5ce9af5504aaea71db15351f6079c655c561613ef8` | 2-sheet form structure only, no canonical parser |
| HLK-004 | PDF, OUICP 2026-entry / 2027-stay host guide | `fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3` | **HOLD**: 2 unverified table structures, 29 unresolved footnote-marker findings |
| HLK-005 | DOCX, Osaka application | `12f363fe1cbff68aa6392be920b6460dfac0bfe64fef9e3cf2c9a63cd4b7ff45` | **HOLD**: 14 unverified tables, tracked change, non-text |
| HLK-013 | HTML, Trần Đại Nghĩa **HK2025.2** | `9dbfc2a261c9d1a5fa99152489eefd1920ac6173d3c2e4600d99c9e0093bd3ea` | historical only; do not import 2025.2 conditions into 2026.1 |
| V22A-025 | DOCX, Trần Đại Nghĩa generic application | `92044f3dba469ffc5eb7d79a238f0d3e242ce8aaf902861d6bb5a8c1d586af0b` | **HOLD**: 2 unverified tables + 2 non-text findings; PII-shaped form fields |

No original RAW, public contact, example applicant value or rendered source page was committed to GitHub.

## Real source-bound parser and QA

Added distinct V2.2-only staging parser keys in `src/sarag/app/v22_staging.py`:

- `v22_pdf_partner_annex` → conservative scanned-page PDF adapter v4, exactly `HLK-002`, `V22A-014`, `HLK-004`. Cannot switch to the general `v22_pdf_hybrid` parser.
- `v22_docx_application_hold` → conservative OOXML parser v1, exactly `HLK-005`, `V22A-025`. Cannot switch to generic DOCX key to bypass source-role checks.
- Image `HLK-003` and XLSX form `V22A-015` intentionally **not** accepted by this canonical text loader. They require separate privacy/visual QA.
- Original signed V2.1 parse/index components unchanged. This composition has no admissions API.

Ran **SHA-pinned `load_v22_staging` → ParserService → QA → non-indexable preview** on the five supported PDF/DOCX annex files:

| Source | Original blocks / preview groups | QA outcome |
|---|---:|---|
| HLK-002 | 42 / 7 | HOLD: 2026 PDF p5 table grid |
| V22A-014 | 103 / 6 | HOLD: 2027 PDF p3 unverified table |
| HLK-004 | 96 / 117 | HOLD: multi-page table relations and footnotes |
| HLK-005 | 46 / 2 | HOLD: 14 application tables + tracked/drawing |
| V22A-025 | 15 / 1 | HOLD: 2 application tables + non-text |

All five **remain HOLD** as sources, regardless of text extraction success. Block counts and preview group counts do not establish safe publication, correct citations, or approved funding claims.

## Source-specific factual evidence: reviewer-only

### AOTULE Science Tokyo 2027

- Original `V22A-014` physical **p4** confirms exchange 1 June–31 August 2027; 2027 daily allowance amount is **not yet determined**. Approx. JPY 2,000/day explicitly refers to the **2026** programme. Monthly payout timing does not mean a fixed monthly JPY award.
- Physical **p5** confirms tuition waived, airfare at participants' expense; dormitory designated by host, not evidence of unrestricted free housing. PDF visual render matches text layer at these pages.
- `HLK-002` is the *2026* outline; its own example refers to an older cycle. `HLK-001` is the *2025* notice. Both must stay cycle-scoped as historical; no leakage into 2027 amount.
- `V22A-015` has Application Form and CheckList worksheets, with an **EXAMPLE** marker. It is not an actual application record and is **not** an admissible policy fact source. Avoid public exposure of sample identity fields.

### Osaka OUICP

- Original `HLK-004` physical **p11 / printed p10**, §8 has one **8-row × 2-column** scholarship table. Reviewed and hashed the **original** PDF's label/value cell rectangles for row 1 (award **50,000 JPY/month**), row 2 (**maximum three months**) and row 4 (scholarship-specific JASSO-equivalent **2.3 GPA/3.0**).
- §7 on the same page requires preparation of at least **80,000 JPY per month for living costs / visa-financial evidence**; this is **not** the scholarship award amount.
- The scholarship is limited and awarded by separate selection, is not automatic for everyone who applies. The host guide's broader eligibility for working professionals does **not** expand the HUST announcement's postgraduate student audience.
- The PDF has whole-source C2 structural/footnote HOLD; these three cell boxes are **reviewer-only**, `public_citation_eligible:false`. The host application `HLK-005` is a **4-page, 14-table blank form** with identity, passport, language and transcript fields; do not index application fields or use it to infer policy.

### Trần Đại Nghĩa

- `HLK-013` is an older HK2025.2 policy, not the HK2026.1 source. Keep GPA, conduct, tuition/eligibility and exclusions from distinct semester editions separate.
- `V22A-025` is a **1-page application form**, with 2 family/identity tables and example people. It **does not settle** the ambiguous over-22 age clause or grant tier rules in `HUC-013`. Block personal-form content from public corpus and AI retrieval; keep source in reviewer-only metadata/HOLD.

## Evidence records and Golden Set status

- Google Source Manifest working tabs:
  - `244_RC1_W1_ANNEX9_C2`: 9 original sources, exact SHA/role/QA outcomes.
  - `245_RC1_W1_ANNEX_CLAIM_ANCHORS`: **11** reviewer anchors (8 text rectangles; 3 original PDF table rows with 2 cell hashes and boxes each), only to source SHA-pinned original PDFs; `public_citation_allowed = NO` on every row.
  - `240_RC1_W1_CLAIM_EVIDENCE`: appended scoped original annex review flags to `AOT-018`, `AOT-019`, `OSA-033`, `OSA-035`, `OSA-036` **without** changing C1 owner approval.
  - `241_RC1_W1_OWNER_DECISIONS`: updated only C2 next gates for AOTULE, Osaka, Trần Đại Nghĩa. C1 and C3 remain unsigned/HOLD.
- Google Gold working tab `53_V22_G0_W1_EVIDENCE_GATE`: `W1Q-012` now records 2027 PDF p4 unknown stipend reviewer proof; `W1Q-016` records original Osaka p11 table proof. **Both remain `CANDIDATE_NOT_GOLD` / `UNMAPPED_UNTIL_C4`**, not adjudicated or released.
- Local no-source-text report digests:
  - `claim_evidence_reviewer_anchors.json` SHA256 `561e872596487db0fce7a7610ae2021a2ab8f36d2ecdf91eecb71a64eba98167`.
  - `annex_staging_QA.json` SHA256 `2b530f6c3ddc62a47968918906c7b68ac185dbc4ce1c2e9a3962db6b5eba1e0c`.
- Synthetic source-bound parser regression tests added, including attempted bypasses and rejection of XLSX/PNG through text parser. Code validation via CI is tracked separately; no locally observed result should be overstated as a release approval.

## Remaining closure tasks

1. Fix/verify AOTULE 2027 PDF p3 structured table and Osaka PDF footnote/table exceptions in original-source geometry. Permit claim-specific citation only after reviewer approval and source/field C1 policy.
2. Explicitly designate example XLSX/DOCX application files as `FORM_ONLY_NO_INDEX`; verify contact masking and policy on publicly navigable forms. Do **not** transform personal family data into retrieval chunks.
3. Owner/steward approve source-role and field allowlist for **eight Wave1 programmes**. Relevant claim AOTULE 2027 stipend **UNKNOWN**, Osaka 50,000 JPY/month up to three months **conditional**, Trần Đại Nghĩa ambiguous age 22 **HOLD**.
4. Only then create C3-signed RC1 source manifest / digest, C4 chunk QREL, independent Gold review and new held-out test.

**Verdict:** 9 original bytes verified; source-bound C2 executed on 5 annexes but **all 5 HOLD**; 4 historical/form/image/XLSX are review-only. No official corpus admission, no Gold freeze, no deployment.

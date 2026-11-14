# ScholarLens V2.2 — Corpus C0/C1 reconciliation and C3 candidate queue (2026-11-13)

## Boundaries / provenance

- Product scope remains HUST students searching international exchange programmes and scholarships, **not UK-only**.
- Input: the existing native `HUST_Corpus_V2_Source_Manifest` workbook; specifically `236_RC1_SOURCE106_QA`, `237_RC1_FAMILY51_SCOPE`, `238_RC1_OWNER_WAVE1_8`, `239_RC1_GATE14_WORK`, `240_RC1_W1_CLAIM_EVIDENCE`, `241_RC1_W1_OWNER_DECISIONS`. Existing owner decisions and the earlier C2 QA records are evidence, **not** new source/field publication signatures.
- This pass did **not** perform a new complete 106-file SHA audit. It reconciled the pre-existing manifest and separately rehashed/re-read three exact CTSV JSON originals.
- No applicant data used or published. PR #9 remains Draft, no C3 changes, no merge/index/production or Gold/QREL freeze.

## C0 — deterministic 106-to-51 membership integrity

| Check | Actual outcome |
|---|---:|
| Source entries in tab 236 | 106 |
| Unique source IDs | 106 |
| Family groups in tab 237 | 51 |
| Family memberships from all recorded `source_ids` | 106 |
| Unassigned source IDs | 0 |
| IDs assigned to multiple family groups | 0 |
| Family `raw_count` versus recorded members mismatch | 0 |
| Primary source ID outside its recorded family | 0 |
| Signed C0 owner decisions | 0/51 |
| C3 admitted | 0/106 |

This is a **mechanical reconciliation PASS only**; no statement that all groups correspond to admissible programmes. Full 51-family audit ledger is now in tab `248_RC1_C0_RECON_51`, preserving tab 237 verbatim and marking proposed scope rather than approving it.

**Proposed disposition (owner approval required):**

- **38 candidate programme groups**: 26 bounded C1 candidates, 10 on C0/source-identity HOLD, 2 on primary-RAW missing HOLD.
- **9 supporting/reference groups**: 5 policy, 2 event-only, 1 generic partner reference, 1 historical/duplicate.
- **4 proposed out-of-audience/technical exclusions**: 3 staff/project-oriented awards needing final audience review, 1 client-side technical shell.

**Source identity / duplicate alerts requiring explicit scope decisions:**
1. `HAT-NGOC-2026-27` and `DiscoverNUS Semester 1 AY2026-2027 HUST call` are the two *programme-candidate* families without a verified primary source in the currently recorded 51-family inventory. Do not assert conditions or publish them from supporting files alone.
2. `AOTULE-2027` / `V22G-038` is a generic PARTNER_REFERENCE, not an independent second Science Tokyo AOTULE Summer 2027 call; HUC-001 remains the HUST call in the separate 6-source family.
3. `NITORI-2026-27`: `V22J-265` CTSV primary JSON; `V22G-017` is a generic QLDT landing quarantined by prior source QA, not evidence for Nitori award conditions.
4. `V22S-001` HTML shell is a TECHNICAL_SHELL with companion JSONs, not a scholarship claim source.
5. `SEED-2-CANADA-2026-27` is historical/support-only pending dedup with older HUST records. `CCU-INTENSE-FALL-2027` versus TEEP remains the independently tracked G09 source-family distinction HOLD.
6. `UPVD-EMIC-2026-27`: do not infer that unrelated HUST portal seats/deadlines are the same as third Vietnam-wide issuer call.

## C1 — 78 prior Wave-1 claims, targeted original-RAW delta

Existing tab 240 contains **78** Wave-1 claim rows across eight programme families: **45** with primary-RAW text anchors recorded but semantic chunk/QREL still pending, **33** with C2 chunk/citation work pending (including annex-reviewed rows). Owner publication authority is NOT_APPROVED on all rows. These are **not** 45 admission-ready claims.

New tab `249_RC1_C1_RAW_DELTA_12` records 12 targeted, source-specific checks from immutable original CTSV JSON, with literal paragraph locator, SHA, bounded interpretation and exact remaining gate. This does not overwrite the historic statuses of the source claim tracker.

Three separately verified RAW source hashes:

- NITORI `V22J-265`, 2,935 bytes: `8642b979ed83f377b6bfb476deb094e0c4a4e4fd8786e54fa77b3c92134e33bd`.
- K71 Chắp cánh Bách khoa `V22J-250`, 3,490 bytes: `ad5d0b159eeccaf227a3f0682184537ef4c32757bc8cbf1bde38149d06af447b`.
- PETROLIMEX `V22J-260`, 5,334 bytes: `9ab04aacb2eacb1358765dbef7aa6ea43700dd7744ec5f89b3aac63464088bdf`.

**Rechecked evidence and nuances:**

- Nitori `Content P03`: explicit K69/K70 and five engineering/business/language major names, no expansion; `P14`: original one-academic-year remaining-time exclusion. `NIT-024` is a source-identity guard; this pass independently rehashed its primary JSON, **not** the previously quarantined QLDT shell.
- K71 `P03`: hardship is a shared prerequisite before the three alternative admission routes, not a fourth OR condition. `P08` shows exactly nine **awards**, not nine selected winners. `P10`: continuation depends on academic and conduct conditions, but does **not** state numeric CPA or DRL limits; keep those numeric fields UNKNOWN pending signed policy/form.
- Petrolimex `P02`: first-degree HUST undergraduate beginning the sixth semester. `P09–P11`: 10/15/20m VND per semester for >=2.5/>=3.2/>=3.6 CPA; because thresholds overlap, no exclusive award-tier algorithm may be invented. `P12` contains the employment preference/commitment passage, **not P11**. Existing `PTRL-D015` locator text `Content P11` follows a different numbering convention; must be reconciled before exact machine citation.
- **Unregistered claim references:** exactly one of the 78 claim rows, `OSA-004`, refers to `HOST_OSAKA_OFFICIAL` and `HUST-040`. Neither is a source ID in current 106 manifest. This is a provenance/registration gap, **not** proof the host web sources are false. Need acquire and SHA-register or explicitly mark them as external/non-admitted evidence before citation.
- Every original-source check is C1 evidence only; none updates owner signatures, publication authorization or C3.

## Unclosed original C1/C3 gates and priorities

All **14** prior G01–G14 external evidence/owner decision gates remain unsigned. Prioritize substantive corpus blockers before more generic parser development:

1. **Primary/cycle/source identity**: HAT-NGOC official full notice; DiscoverNUS Semester 1 original HUST call and attachment; NITORI generic portal quarantine; CCU INTENSE versus TEEP distinction; prevent 2026 vs 2027 cycle contamination.
2. **Issuer-authored conflicts**: Niigata provisional MEXT award/date and 2027 schedule; UPVD complete 13-page issuer guide, conflicting deadlines/durations; ICCR mission-specific deadlines/age and ex-India HRA edition. Do not resolve these by model inference.
3. **Source-specific citations**: reconcile PTRL direct P12 vs recorded P11; finish typed cell/paragraph QREL for the eight Wave-1 families; Osaka `OSA-004` IDs must be registered/aliased.
4. **Privacy/source authority**: public email/phone masking, applicant-form NO_INDEX, per-source/per-field owner+steward permission.
5. **C3**: after explicit signed C0/C1 authorizations and required C2 source evidence, freeze only the qualified list with signed digests. **Current 0/106 ADMITTED remains unchanged.**

## Persistent artifacts

- Sheet: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit
  - Tab `248_RC1_C0_RECON_51` (gid 1914052805): full 51-family source-role integrity and proposed scope.
  - Tab `249_RC1_C1_RAW_DELTA_12` (gid 1305489441): 12 original RAW source-specific claim deltas, no field release.
  - Original tabs 236/237/239/240/241 retain historical evidence and owner gate values.

**Verdict: C0 inventory membership PASS; content scope/approval still pending. C1 source-evidence advanced for 12 audited items, not signed. C2 and C3 remain independently gated; C3 remains 0/106.**

## Addendum: byte-exact source archive provenance and two missing-primary cases

Archive integrity check (separate from family-membership check):

- Eleven distinct source IDs intentionally share one Drive archive URL: `V22_PUBLIC_HTML_ORIGINAL_BYTES.zip`, 198,532 bytes, SHA-256 `58cdefcf49bddd434c27597a157ec088985507881e0d426b8c21070bfb797277`. **This is not an erroneous duplicate source file.**
- Inspected `ORIGINAL_BYTES_MANIFEST.json` and opened all eleven `raw_html/<source_id>__*.html` members from the actual original ZIP. The 11 member payloads match their archive manifest by **SHA-256 and byte length**, and all 11 member hashes equal the corresponding `236_RC1_SOURCE106_QA` SHA values.
- A proper RAW locator for these sources is the pair **(Drive ZIP file ID, exact member path)**, not the ZIP URL alone. Tab `250_RC1_C0_ZIP11_MEMBER_PROVENANCE` (gid `1442565132`) now records the exact member path, hash, byte length and unapproved C3 status for all 11. The original `raw_uri` values remain unchanged to preserve history.
- Technical output `zip_member_audit_20261113.json` is a sanitized checksum/member index, with no applicant data. This closes a C0 *byte-provenance mapping* ambiguity, not source-content or publication approval.

**HAT-NGOC-2026-27:** Original `V22G-020` HUST SCLS news HTML is the ZIP member `raw_html/V22G-020__phan-bon-ca-mau-hat-ngoc-mua-vang-tiep-suc-sinh-vien-bach-khoa-ha-noi-746.html`, SHA `0d1b4a27d2c6aed7ca65b984749c069530b74e1a03aba98223eb6be9cc165c9b`. It supports the historical 2026–27 15-award, 7m-VND/award, first-to-third-year Chemical Engineering scope and application until 11:00 on 22Oct2026. **It is a programme news article**, not a separately captured signed selection form or current-cycle eligibility policy. Family retains `CANDIDATE_HOLD_NO_PRIMARY_RAW`; C3 NOT_ADMITTED. HUST article: https://scls.hust.edu.vn/vi/news/tuyen-dung-hoc-bong/phan-bon-ca-mau-hat-ngoc-mua-vang-tiep-suc-sinh-vien-bach-khoa-ha-noi-746.html

**DiscoverNUS Semester 1 AY2026–27:** Found the exact official HUST 9 March 2026 article at https://www.hust.edu.vn/en/cooperation/general-information/call-discovernus-semester-1-ay2026-27-aug-dec-2026-scholarship-for-hust-students-651441.html. Its HUST deadline is 11:55 GMT+7 on 14 March 2026; exchange starts August 2026. HUST links a general DiscoverNUS programme info sheet plus separate Areas-of-Study PDF. **The original page and linked PDFs have not been downloaded and byte-SHA registered in this RC1 pass**; the HTML could not be downloaded from the restricted local runtime. Do not assign a fabricated RAW hash or replace this with the *Semester 2 (Jan–May 2027)* `HUC-008` record. Keep `HOLD_NO_PRIMARY_RAW` pending archived bytes, provenance IDs, annex checking and owner signoff.

The two C0 discovery notes were added (without changing values/approvals) to `248_RC1_C0_RECON_51!M23` and `!M46`. These are evidence leads, not C1 approval or newly ADMITTED records.

**Updated verdict:** original 106 member-to-family assignment PASS, eleven shared ZIP members individually verified; two primary-source gaps remain open; C0 scope owner-signed 0/51, C3 0/106, privacy and issuer conflict gates remain separate.

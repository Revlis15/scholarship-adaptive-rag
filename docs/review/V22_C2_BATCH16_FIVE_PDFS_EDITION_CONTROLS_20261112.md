# ScholarLens V2.2 — Batch 16: five new original PDF source-scope preflights and issuer edition controls

**Date:** 2026-11-12. **PR:** #9 Draft. **Purpose:** SHA-pinned C0/C2 *source-scope triage*, NOT full ParserService QA and NOT owner C1/C3 admission.

## Exact original PDF integrity and classification

Five original sources were retrieved through the existing Manifest Drive links, independently rehashed (all **5/5 SHA PASS**), inspected with PyMuPDF and rendered at least first/last pages; middle pages were additionally sampled for long PDFs. No OCR was performed, no raw PDF bytes were added to GitHub.

| Source | SHA-256 | Bytes | Pages (text-bearing) | Role / scope guard |
|---|---|---:|---:|---|
| `V22A-011` | `b172653346df5b0408393baa82e0826232e2598549828b50f7533c08e401a76a` | 6,340,532 | **22 (1)** | Hanoi city Decision 1193 on 2026–2030 major-challenge list (batch 1), **supporting regulatory/context source**, not a HUST scholarship award. 21 pages have no usable text layer; OCR/layout QA remains HOLD. |
| `V22A-008` | `9c7750234c7118343f5e88e077e7ca3a5aa35e6a3fe8f4fd0691eaa386b68146` | 318,006 | **4 (4)** | HUST Decision 3064 dated **25 Aug 2022**, postgraduate scholarship policy applicable from **2022–2023**. May support historical/institutional eligibility context only; current 2026 replacement/validity not independently verified; does **not** instantiate a 2026 award call. |
| `HLK-009` | `091a8799fe837e135861116a2bad0b0cafbaaf8b1eb565fcc811f6000f1c0d0b` | 884,036 | **100 (100)** | ICCR university/course mega-catalogue, **reference/list source**, not a scholarship application notice. Wide tabular row/column mapping across 100 pages **NOT verified**; no 2026–27 award eligibility inferred from legacy catalogue rows. |
| `HLK-002` | `92448c17adefce720610faf8897984c6b037ac7ecb52287023d9ec04812ad7e0` | 2,033,609 | **5 (5)** | Science Tokyo AOTULE **2026** programme outline; original first page 01 Jun–31 Aug 2026. **HISTORICAL_CYCLE_NEGATIVE_CONTROL** against 2027, not a 2027 policy edition. |
| `V22A-014` | `832c549dc8d8d6103ddbc242781a40ab4e9aa6950ea15a03068a2a809cd40054` | 1,859,260 | **6 (6)** | Science Tokyo AOTULE **2027** call, 01 Jun–31 Aug 2027, source-bound schedule. Daily allowance **not yet determined**; approx JPY 2,000/day is a **historical 2026 reference**, not 2027 guaranteed funding. |

### AOTULE 2026/2027 no-leakage controls

- `HLK-002` **p1 and p3** set 2026 exchange dates; **p4** explicitly says 2026 amount not determined, 2025 programme used JPY 2,000/day for comparison; **p5** selection end-January 2026.
- `V22A-014` **p1 and p4** set 2027 exchange dates; **p4** explicitly says 2027 daily allowance *not yet determined* and references 2026 amount approximately JPY 2,000/day; **p6** selection end-January 2027.
- HUST 2027 issuer notice (web corroboration, **no new RAW SHA**) independently publishes up to two HUST nominations, online submission around 25 Nov 2026, shortlisting/candidate documents around 07 Dec 2026. Its wording for deadline inclusion remains separately versioned as recorded in existing Manifest tab 197. Do not infer current application form open status.
- **C2 NOT_RUN** for these PDF sources; first-page/text coverage/visual review is NOT structured table/claim locator approval.

### Hanoi official date evidence and overlay caveat (recheck of already-counted Batch 14 source)

`V22A-010` immutable 42-page PDF SHA `720ce2f14be276ef133cbee815f1dfa4dc31db4e8c9cbba2948c99fecf5c5003`: independent rendering of source p1 and p21 shows printed instrument **145/2026/QĐ-UBND**, dated **17 Oct 2026**, with Article 40 effective from **27 Oct 2026**. Source contains eSignature widget/appearance layers; extracted text from some processors shows placeholder dots without the overlaid date/number, while PyMuPDF sorting recovers the filled text. **This is a PDF visual/text-layer discrepancy, not evidence that the document is merely a draft.** It remains supporting municipal policy, not a HUST-issued student scholarship call. Cryptographic signature chain was not independently validated.

### Third versus fourth UPVD EMIC call (WEB-only evidence, no new frozen PDF)

- Official 13-page UPVD *3rd Call* guide (Sep 2026–Jun 2027) remains **WEB_VERIFIED_NO_RAW_SHA**. Direct binary download was not available in this execution environment; no 13-page archived digest or C2 locator QA is claimed.
- UPVD's *4th Call* is a distinct Jan–Jun 2027 mobility call, with application window **10 Oct–08 Nov 2026**, confirmed by publisher calendar/requirements. The issuer page contains a likely internal date inconsistency (`début janvier 2026`) while the surrounding cohort and end date are 2027; preserve the error as publisher wording, never silently alter archived facts.
- 3rd Call sources retain existing **19 Apr 2026 (issuer PDF)** vs **20 Apr 2026 23:59 Europe/Paris (A2A portal)** vs **19 Apr 2025 (partner DOCX)** conflict. 4th Call's 08 Nov 2026 deadline does **not** resolve any 3rd Call discrepancy or imply programme_id duplication.

## Counters and release gates

- Incremental distinct source-scope preflight: **65 → 70 of 106**, 36 pending. All five are newly scoped original RAW IDs; previous 106/106 SHA integrity was a different gate.
- Actual ParserService C2: **NOT_RUN for all five**; 21/22 scanned decision pages and all ICCR catalogue table semantics require separate QA. `HLK-002` is a **historical 2026** negative control; `V22A-014` is the 2027 source.
- C0 source-role proposals only, C1 owner still pending, **C3 0/106 ADMITTED**. No V2.1 signed snapshot, main/deploy/index/Gold/QREL change.
- Companion local sanitized source metrics evidence shared under Batch17, SHA-256 `84bce046d04f8e9c99fc0631774475a98b57cd7c26ac1d224f3ec639cc49e17b`.

Official issuer links: https://www.univ-perp.fr/international/venir-a-lupvd/calendrier ; https://www.univ-perp.fr/international/venir-a-lupvd/modalites-de-candidature-emic ; https://hust.edu.vn/vi/hop-tac-doi-ngoai/tin-tuc-hoc-bong/thong-bao-ve-hoc-bong-chuong-trinh-trao-doi-he-tai-vien-khoa-hoc-tokyo-nhat-ban-2027-653463.html .

**Next:** record 5 ICCR PDFs separately as Batch17; then source-specific PDF/table parser design and C1 publication/edition review.

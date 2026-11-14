# ScholarLens V2.2 — Batch 13: SEED-2 mirror and AOTULE header audit

**Date:** 2026-11-12. **PR #9 Draft.** C1 is owner-pending; C3 NOT_ADMITTED. Technical QA cannot approve sources.

## Actual immutable RAW QA (non-admitting)

| Source | Original SHA-256 | Bytes | QA | Blocks | Verified DOM locators | Preview chunks |
|---|---|---:|---|---:|---:|---:|
| V22G-047 (HUST SEM SEED-2 2026–27) | 28054ce8e681a17905b9f8320a9fdfb162236a421306dd03be2d0ca144282e2d | 465569 | PASS_LOCAL_PY313 | 3 | 3/3 | 1 |
| HLK-001 (AOTULE Summer 2026) | 9be18be58d60cb2d961594dea3a2e87c2236d23e1b6d7414b8a34c87a0e168d1 | 118488 | WARN_LOCAL_PY313 | 10 | 10/10 | 3 |

Pipeline: immutable SHA-bound original → load_v22_staging → ParserService → QA → masked PREVIEW. Two runs produced the same run IDs, block IDs and preview hashes. Staging root SHA-256: 92a5bf1dc98be0b0f084288213dc1a447b85b47a7a18b8664b380b32d2b4dfa1. Local sanitized evidence JSON SHA-256: 598d74c97ce54cf4f81a1360943f4f0709735d2fd420be2301cb268ccca449f1.

### V22G-047: exact source-bound SEM mirror parser

Five HTML article elements are unrelated Elementor post cards, not SEED-2. The single original div.ast-article-single.post-21302 contains SEED-2 title and div.elementor-widget-theme-post-content. The latter has duplicate language panels: visible div.gt-vi-content and hidden div.gt-en-merged. Only the visible Vietnamese copy is parsed. The only anchor points to the official HUST announcement ending 653412.html, with a raw fbclid tracking query that is not programme evidence.

New SemSeed2MirrorParserAdapter (hust-sem-seed2-v22-mirror@1) restricts extraction to 1 heading + 2 visible paragraphs, with original HtmlLocator paths. Seven synthetic local tests PASS: wrong title/cycle, missing panels, injected visible content and link-host changes fail closed; source-ID guards prohibit other IDs selecting this parser or V22G-047 bypassing it. Related news, duplicate translated content and tracking tokens never enter blocks.

**C0/C1 unchanged:** the HUST SEM post is supporting-only, not a separate programme. Prior Manifest tabs 181–183 already mapped its central HUST issuer source to HUST-010 (SEED-2 AY2026–27). The central HUST announcement from 06/02/2026 states HUST undergraduate/postgraduate eligibility and funding tiers, but is a different source and does not supply facts to this archived SEM mirror. Main issuer URL: https://hust.edu.vn/vi/hop-tac-doi-ngoai/tin-tuc-hoc-bong/thong-bao-chuong-trinh-hoc-bong-va-trao-doi-giao-duc-vi-phat-trien-giai-doan-2-seed-2-2026-2027-653412.html . Canada host-school dates / SharePoint list and SHA-bound primary source QA remain open.

### HLK-001: source table semantic labels independently confirmed, QA still WARN

Exactly one table inside HUST div.bodytext is a 2x4 original HTML grid. First row has four meaningful header labels (Chương trình, Thời gian, Chi phí, Số lượng), second row one programme record; both use td tags rather than th. Original cycle is Summer **2026** (01/06/2026–31/08/2026), not AOTULE 2027. The parser's HTML_TABLE_HEADER_INFERRED finding remains: independent reading does not replace the project's formal reviewer-approved TableDeclaration with bound source SHA, table fingerprint, approval identity and time. Ten original DOM locator origins resolve, but QA remains WARN pending declaration. Local PREVIEW suppressed its previously observed phone token; deployed UI, history, citation and logs are still unverified.

## Gates and next actions

- Python runtime for the real RAW replay: 3.13.5; project-supported Python 3.12 real-RAW parity still open. Python 3.12 synthetic CI is separate evidence.
- Source-scope preflight remains **61/106**: these two sources were already counted in Batch 12; 45 still await this layer of preflight.
- **C1 owner pending; C3 0/106 admitted.** No corpus, index, signed V2.1 snapshot, Gold/QREL, production deployment or main branch changed.
- Continue remaining source-scope queue, signed AOTULE header declaration, primary HUST RAW verification, UPVD/DiscoverNUS and deployed UI privacy.

Source Manifest: https://docs.google.com/spreadsheets/d/1GFZpKG3e1cXriz7-9gVJknHLdHYmv_Y96zZlz0zDCvA/edit .

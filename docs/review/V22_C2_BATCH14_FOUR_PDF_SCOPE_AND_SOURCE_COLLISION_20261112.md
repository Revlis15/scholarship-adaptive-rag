# ScholarLens V2.2 — Batch 14: original PDF scope and CCU family collision

**Date:** 2026-11-12 (Asia/Bangkok). **PR:** #9, draft. **Authority:** immutable original RAW + Source Manifest queue. **Strict gates:** C0 review proposal, C1 owner approval pending, C3 **NOT_ADMITTED** for all. These results are source-scope preflights, **not ParserService C2 PASS**.

## 1. SHA-256 and page-by-page original PDF preflight

Exact original PDFs were downloaded from their manifest-linked Google Drive artifacts, rehashed and inspected as rendered first-page PNGs. Text/image coverage was computed with PyMuPDF; one page from every source was visually reviewed. Image-only pages, dense tables and layout-sensitive claims have not had complete line/geometry verification.

| Source ID | SHA-256 original | Bytes | Pages / pages with extracted text | Source classification and gate |
|---|---|---:|---|---|
| V22G-007 | `02acc621ee8344591fe099f9422d9e9b10c149d7a563d752c1cc7ef2d7edace0` | 2,272,416 | **2 / 2** | National Chung Cheng University **INTENSE Master Program** flyer; no literal 2027 year in extracted poster text; cycle **NOT_VERIFIED_FROM_POSTER** |
| V22G-008 | `da2547a5d949fdc11ee292f83fd1d2144d10fcdaeb3c8a4eda07f2aee47e161f` | 598,340 | **1 / 1** | CCU **Taiwan International Internship Program (TEEP)** flyer (2–6 months); a different programme than INTENSE Master: **SOURCE_FAMILY_MISMATCH_HOLD** |
| HLK-007 | `e34e86cc96029bee4ff626a54d28d7d939f03e0b9d24a57e86ddd393c8c745b0` | 3,485,412 | **7 / 6** | Mixed **DiscoverNUS / NUS ASEAN Master's Scholarship** brochure, plus one page with little extractable text. **MULTI_PROGRAMME_SCOPE_SPLIT_REVIEW**. No 2026–27 cycle asserted by the PDF. |
| V22A-010 | `720ce2f14be276ef133cbee815f1dfa4dc31db4e8c9cbba2948c99fecf5c5003` | 1,635,975 | **42 / 42** | Hanoi municipal decision 145/2026 on research/postgraduate support, **supporting rule only**, not a specific HUST undergraduate scholarship call. |

All four exact source files match their existing Manifest hashes. The PDF viewer montage is kept locally for visual QA; no source PDFs or sensitive source text have been committed to the repository.

## 2. Critical C0/C1 family mismatch: V22G-007 versus V22G-008

Both documents currently appear in the `214_V22_C2_REMAINING_62_QUEUE` under **`CCU-INTENSE-FALL-2027`**, but the original PDFs refer to **different programmes**. `V22G-007` is an INTENSE postgraduate degree advertisement. `V22G-008` is a TEEP internship advertisement. These can share an issuer domain and a parent HUST announcement but do **not** share programme ID, admission criteria, employment promises, funding conditions, or exchange duration. **Flag an owner-reviewed C0 source-family split**, preserving both immutable source IDs and hashes; do not silently rename either record, create a public card, or merge their claims.

Neither PDF text supplies a literal 2027 application cycle. The queue's `FALL-2027` family label must not be back-inferred into immutable PDF evidence. The exact 2027 issuer rules and HUST nomination/admission cycle require independent sources/claim QA.

## 3. Additional exclusion and provenance guards

- `HLK-007`: separate factual claims about DiscoverNUS exchange from those about the NUS ASEAN Master's scholarship. A single promotional PDF cannot authorize joining the two funding schemes or copying master's terms to undergraduates. Six pages contain extractable text, one does not; page-level provenance/visual review still open.
- `V22A-010`: long (42-page) Hanoi local regulation supports researcher/PhD policy context; no new HUST student programme is created solely from it. Clause-level eligibility and annex tables require separate PDF locator/claim QA before answering eligibility queries.
- The four sources have **not** gone through `load_v22_staging → ParserService → SourceQualityService` because the project's `v22_pdf_hybrid` staging adapter is purposely source-bound to `V22G-054` (UPVD); opening it indiscriminately would weaken fail-closed C2. Preserve this restriction and create reviewed source-specific manifest routes only when downstream PDF QA is implemented.

## 4. Counters, runtime and release gates

- Batch14 adds **4 newly scoped, SHA-pinned original PDFs** after the Batch12/13 unique source-scope count 61; distinct original source-scope preflight now **65/106**, **41 pending**. This does not change the separate initial 106/106 integrity audit and is not a C2 PASS count.
- Technical scope: **4/4 original SHA verified, 52 total PDF pages, 51 text-bearing pages** (one NUS brochure page has no appreciable extracted text). For all four, **C2 actual ParserService QA NOT_RUN; no page/claim locator PASS granted**.
- Source split and ambiguous programme editions remain **HOLD**, C1 owner signoff pending. **C3 0/106 ADMITTED**, main/V2.1 production snapshot/index/Gold/QREL/deploy untouched.
- The Batch13 SEED-2 parser has a separate source-bound commit plus original RAW QA and synthetic CI; do not conflates its PASS with the Batch14 scope-only preflight.

**Local evidence (not source bytes):** `b14_pdf_scope_sanitized.json` SHA-256 `31c36af7d36f4d8832cec3e466a26fd8da24774de56f221b6003affd8fac508d`.

**Next:** owner-reviewed split for CCU TEEP vs INTENSE, a scoped PDF parser/locator QA plan for high-value PDFs, manual image-only-page review, and the remaining 41 source-scope preflights. Keep C1/C3 separate even if all technical tests eventually pass.

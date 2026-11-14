# ScholarLens V2.2 — C2 Batch 26: 25 original PDFs / 383 physical pages, scanned/vector gaps and original OLE staging

**Review date:** 12 November 2026. **Corpus release decision:** **HOLD**. This is a **RAW page-type preflight** on the 25 original PDFs available in the present operator workspace, **not a census of every PDF among 106 sources** and **not a real-source end-to-end ParserService PASS**. All source hashes below are calculated from local RAW bytes, not fabricated from web filenames. No applicant data or extracted policy text was exported in the metrics.

## Original-byte coverage and measured categories

- **25 original PDF files, 383 physical pages**.
- **Original SHA-256 verification:** all **25/25** SHA-256 digests computed on these RAW bytes match exactly `84_V22_RAW106_FILE_AUDIT` Source Manifest column H (0 mismatches), verified independently on the live Manifest. This confirms file identity for this locally available 25-PDF subset only.
- **333** pages expose searchable text without a large image, **17** pages expose searchable text *plus image objects occupying ≥25% of page area*, **32** pages have image objects but **no searchable text**, and **1** page has **neither text nor ordinary image object**.
- This uses **PyMuPDF** text extraction and image metadata per physical page, not generic OCR. Categories describe **page structure only**, not semantics, claim correctness, provenance, currency or C1 admission. “Text-layer” is **not a C2 parser PASS**.
- Rechecked selected exceptions independently with **pdfplumber** (same page glyph and image fields used by the app) and **visually rendered source pages**. Source `V22A-011` p1 has **66 nonspace glyphs** through PyMuPDF but **zero pdfplumber glyphs** and one near-full-page raster: the parser choice changes what is visible, so it must not be assumed complete.
- `HLK-007` p2 visibly contains **NUS DiscoverNUS timeline and scholarship information** despite **zero text and zero image objects**; its visible content is drawn as vector paths (about **134** drawing groups in PyMuPDF). **Never auto-label it a blank page.**
- `V22A-005` p1/p26 contain full-page image artwork with **36–37 searchable glyphs**; `V22A-011` p1 is a scanned administrative decision with sparse text overlay; each remains visual QA material, regardless of whether the image is decorative or contains policy.
- `V22A-028` p1–2, `V22A-002/003/004` seven pages, `V22A-024` p1–2 and `V22A-011` p2–22 are image-only. `V22G-054` UPVD is text-bearing on all **9** pages but still has open table/edition evidence gates and cannot be promoted.

| Source ID | Original SHA-256 | Pages | Text-layer | Text + large image | Image-only | No text/image |
|---|---|---:|---:|---:|---:|---:|
| `HLK-002` | `92448c17adefce720610faf8897984c6b037ac7ecb52287023d9ec04812ad7e0` | 5 | 1 | 4 | 0 | 0 |
| `HLK-004` | `fc2ab7bc27eca0077cd37450323c89f658336876f140ecfcb6631e4c8ff76ed3` | 11 | 10 | 1 | 0 | 0 |
| `HLK-007` | `e34e86cc96029bee4ff626a54d28d7d939f03e0b9d24a57e86ddd393c8c745b0` | 7 | 5 | 1 | 0 | 1 |
| `HLK-009` | `091a8799fe837e135861116a2bad0b0cafbaaf8b1eb565fcc811f6000f1c0d0b` | 100 | 100 | 0 | 0 | 0 |
| `HLK-010` | `2b6469c9965c12838da96a54f3fa2fa65c75a48c294a50813ca924e99a0f7948` | 14 | 14 | 0 | 0 | 0 |
| `HLK-019` | `d96afa6aa9b5d77aee296e73e68f062593ad73c986ceda2292831fe4ad2fa9b2` | 17 | 17 | 0 | 0 | 0 |
| `HLK-020` | `bf41d669981d6a4fcb592df2860548449fe1599647127608008278be56b896b5` | 1 | 1 | 0 | 0 | 0 |
| `HLK-022` | `fbfd486643d06ce59413c156a04b764352585c6e54cb5c9ee5be60b43db4ce0a` | 10 | 10 | 0 | 0 | 0 |
| `V22A-002` | `2db3a326edaffbbc00bbfed7a3854cac609fd2392c6ef2c2da9f2ff4863824aa` | 3 | 0 | 0 | 3 | 0 |
| `V22A-003` | `6bb527ec4f106965afd3e62cc99f588be9b4b0b3293514f76e1f06c59d36bfdd` | 2 | 0 | 0 | 2 | 0 |
| `V22A-004` | `85ea8e4369f88ef6db7288a71f9fbcb55e9371fc9d8815b2d6ccd05a1d43b659` | 2 | 0 | 0 | 2 | 0 |
| `V22A-005` | `2f27cb24c4b833442779e1d873eba953a697c30ce388006fecfd0cb00ef19c83` | 26 | 24 | 2 | 0 | 0 |
| `V22A-007` | `7cbc5532c74017e530f5d6ab428c8a945a7fe540119f1633d0efb6721b81c682` | 3 | 3 | 0 | 0 | 0 |
| `V22A-008` | `9c7750234c7118343f5e88e077e7ca3a5aa35e6a3fe8f4fd0691eaa386b68146` | 4 | 4 | 0 | 0 | 0 |
| `V22A-010` | `720ce2f14be276ef133cbee815f1dfa4dc31db4e8c9cbba2948c99fecf5c5003` | 42 | 42 | 0 | 0 | 0 |
| `V22A-011` | `b172653346df5b0408393baa82e0826232e2598549828b50f7533c08e401a76a` | 22 | 0 | 1 | 21 | 0 |
| `V22A-014` | `832c549dc8d8d6103ddbc242781a40ab4e9aa6950ea15a03068a2a809cd40054` | 6 | 3 | 3 | 0 | 0 |
| `V22A-021` | `3c9faf766be343cf3e116489294a5c0ce9c4c13826af004bc59e1ec9da7396d0` | 7 | 7 | 0 | 0 | 0 |
| `V22A-024` | `40a8368bb3c96665b5063440b6d9e5aad612f17eabfaf6f72418af2c01f87305` | 5 | 3 | 0 | 2 | 0 |
| `V22A-028` | `afdce3d254d477b2ba03e1e19a1520c1d2aa702b0d2fb932d9e027e32fb8a450` | 2 | 0 | 0 | 2 | 0 |
| `V22G-007` | `02acc621ee8344591fe099f9422d9e9b10c149d7a563d752c1cc7ef2d7edace0` | 2 | 0 | 2 | 0 | 0 |
| `V22G-008` | `da2547a5d949fdc11ee292f83fd1d2144d10fcdaeb3c8a4eda07f2aee47e161f` | 1 | 0 | 1 | 0 | 0 |
| `V22G-010` | `8a7747fe56b3249bba89e93c3ae7dfc3100c5945541332ced599733e03d1dff1` | 11 | 9 | 2 | 0 | 0 |
| `V22G-011` | `f98c67381fcdfc8a2c71b025c8d54635cab4883e7c657b517d3520c0eba38c5f` | 71 | 71 | 0 | 0 | 0 |
| `V22G-054` | `e7589c25aa58d17496f4ef587126fd38ceda76f93896d1324b5e0db110a8326c` | 9 | 9 | 0 | 0 | 0 |

## Technical guard changes to PR #9 (non-admitting only)

1. **Isolated V2.2 PDF adapter updated to version 2** (signed V2.1 `HybridPdfParserAdapter` v5 **unchanged**). Each original PDF physical page is flagged **CRITICAL** when either:
   - image-only with no visible text: `PDF_IMAGE_ONLY_PAGE_UNVERIFIED`;
   - neither text nor image objects: `PDF_NO_GLYPHS_NO_RASTER_UNVERIFIED`, because vector content/blank status is unknown;
   - largest raster occupies **≥85%** of page and parser exposes fewer than **100 glyphs**: `PDF_DOMINANT_RASTER_SPARSE_TEXT_UNVERIFIED`.
   A source-bound original physical `PdfLocator(page, full_page_bbox)` is recorded; **no artificial OCR claims, original-cell locators or safe public citation**.
2. `src/sarag/app/v22_staging.py` pins this adapter only to **HLK-007, V22A-002/003/004/005/011/024/028**. Generic `v22_pdf_hybrid` cannot be selected for these source IDs. Other PDFs are **not thereby approved**; large-image and table audit gaps remain.
3. `tests/test_c2_v22_scanned_pdf_guard.py` now covers synthetic vector-only pages, image-only pages, dominant raster with sparse overlay, mixed text+scan pages, and source-ID bypass rejection through the actual staging `ParserService → QA` composition. **Synthetic CI != original RAW application replay.** GitHub Actions **#236 completed 6/6 PASS** on synthetic checks including source-bound V2.2 scanned/vector/overlay and legacy OLE staging HOLD.
4. **Ruse legacy Word `.doc` original `V22A-016`:** its `application/msword` MIME and OLE/CFBF signature now route exclusively to `V22LegacyWordDocHoldAdapter` in V2.2 staging. The adapter deterministically returns zero canonical blocks and **CRITICAL `LEGACY_OLE_DOC_ORIGINAL_TABLE_LOCATOR_UNVERIFIED`**; it may not fabricate DOCX locators or import the separate LibreOffice conversion into the original source index. Synthetic ParserService+QA and checksum-negative tests added in `tests/test_c2_v22_legacy_ole_hold.py`. Prior full **134/134** source-bound conversion/table cross-check remains evidence **only**.
5. Reproducible operator metadata preflight source: [scripts/v22_pdf_page_preflight.py](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/scripts/v22_pdf_page_preflight.py); requires **optional PyMuPDF in QA environment**, no dependency added to web app, no text/raw/PII exported.

**Critical hold classification:** `HLK-007` vector content is visually real; `V22A-028` is scanned scholarship notice, `V22A-011` is source-supporting scanned municipal decision/appendix rather than an automatically eligible scholarship call. `HLK-009` is a 100-page historical ICCR university roster; text-layer presence cannot prove 2026–27 programme eligibility. `V22G-054` UPVD retains the issuer 13-page missing bytes and 2025/2026 claim conflict; no version inferred from nine readable pages.

## Gate status and next required on-device checks

- **C0**: 106 sources earlier inventoried; this is **25 PDF originals from the locally available subset**, with specific distinct programme/supporting/form roles unchanged. No new card created.
- **C1**: no owner sign-off; no automatic scholarship eligibility, stipend/benefit, row availability, issuer date, conflict resolution or new-source approval.
- **C2**: original SHA/page structure preflight PASS for 25 measured files. Source-bound scan/legacy Word adapters **code and synthetic QA in PR #9**; original 25 documents still require their **full ParserService replay, locators, manual table-cell verification and UI privacy tracing** before C2 final. Blank-looking pages cannot be silently skipped.
- **C3**: **0/106 ADMITTED**, signed V2.1 dataset untouched, Gold/RC1/QREL unchanged, PR #9 Draft, no merge/deploy.

**Security:** Do not upload originals with applicant data to GitHub; keep signed SHA-only manifest and internal QA artifacts separate. Preserve all existing privacy masking holds until real UI / citations / history / logging tests complete.

**Related prior reports:** [B24 Ruse & SeoulTech](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_BATCH24_RUSE_134_AND_SEOULTECH_SCAN_GATES_20261112.md), [B25 ICCR mixed scan](https://github.com/Revlis15/scholarship-adaptive-rag/blob/fix/c2-v22-structured-html-ctsv-json-20261111/docs/review/V22_C2_BATCH25_ICCR_MIXED_SCAN_PDF_HOLD_20261112.md).

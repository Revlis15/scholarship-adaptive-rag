# C2 Batch 32 — Technical QA (2026-11-12)

PR #9 remains Draft; C1 HOLD, C2 PARTIAL/HOLD, C3 0 ADMITTED.

PDF scan adapter v4 now quarantines dominant-raster pages regardless of text overlay length. New synthetic regression covers 100+ glyphs over full-page raster. Seven retained original PDFs (47 pages) had no additional affected pages under the new rule.

Direct original Ruse OLE DOC text extraction recovered 103/134 course codes. The 31 missing codes are a limitation of this extraction, not evidence of absence from the document. The 134-row, 804-cell converted-PDF audit remains secondary, not public original-cell citation.

The previous manifest's converted-PDF digest and a retained conversion file digest differ. The reviewer-only cell manifest now requires an explicitly pinned converted-PDF SHA-256 and rejects mismatches before output. Do not reuse previous coordinate boxes with differently hashed conversions.

Synthetic CI run #273 passed. Deployment/browser/network/log masking remains unverified. No approval, admission, index build, merge, or deployment.

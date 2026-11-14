# ScholarLens V2.2 — C2 Batch 6: Real RAW ParserService & QA Replay

**Date:** 11 November 2026. **Scope:** technical C2 review only; no C1 source approval or C3 corpus admission.

## Main result

- 14/14 immutable RAW artifacts passed SHA-256 verification before parsing.
- The PR #9 staging pipeline was exercised end-to-end: `load_v22_staging` → `ParserService` → `QA` → privacy-safe `preview`.
- **10 PASS, 3 HOLD, 1 WARN**. All 14 remain **C3 = NOT_ADMITTED**. Owner decisions at C1 are not changed.
- CI after removing the temporary source-export workflow: **6/6 jobs PASS**, commit `85762bdd` (Python Ubuntu 1,236 PASS / 48 skipped on the preceding code-equivalent run).

## Per-source technical verdict

| Source | Parser QA | Blocks | CRITICAL | WARN | Preview chunks | Privacy or blocker |
|---|---:|---:|---:|---:|---:|---|
| `HUC-001` | PASS | 21 | 0 | 0 | 6 | RAW phone 1/1 masked in staging preview; UI/log still pending |
| `HUC-003` | PASS | 5 | 0 | 0 | 3 | Source-bound table header verified; year/issuer C1 HOLD |
| `HUC-005` | PASS | 12 | 0 | 0 | 4 | RAW phone 1/1 masked; UI/log still pending |
| `HUC-008` | HOLD | 0 | 2 | 0 | 0 | Selected DiscoverNUS SSR/NextData policy EMPTY; unrelated-card table excluded |
| `HUC-010` | PASS | 1 | 0 | 0 | 2 | RAW phone 1/1 masked; oversized citation span still review |
| `HUC-013` | WARN | 2 | 0 | 1 | 5 | CTT claim-granularity WARN retained |
| `V22D-4715686178848769` | PASS | 17 | 0 | 0 | 2 | eHUST selected policy extracted; C1 parity open |
| `V22G-049` | PASS | 2 | 0 | 0 | 3 | ASPX exact article scope |
| `V22G-051` | PASS | 2 | 0 | 0 | 3 | ASPX exact article scope |
| `V22G-052` | PASS | 3 | 0 | 0 | 3 | ASPX exact article scope |
| `V22J-216` | PASS | 15 | 0 | 0 | 8 | Exact 3-column, 5-round Gamuda header structure; C1 source evidence open |
| `V22J-224` | PASS | 19 | 0 | 0 | 5 | Exact stage-specific Goertek table structure; C1 source evidence open |
| `V22G-054` | HOLD | 133 | 78 | 0 | 54 | PDF structured table QA HOLD; five UNVERIFIED regions plus row-label QA issues |
| `V22G-055` | HOLD | 16 | 1 | 0 | 2 | DOCX table remains CRITICAL; year/duration conflict at C1 |

## Blocking findings (no automatic downgrade)

- **HUC-008 — HOLD:** INSUFFICIENT_CONTENT (CRITICAL) x1, QLDT_SELECTED_POLICY_EMPTY (CRITICAL) x1
- **HUC-013 — WARN:** CTT_CLAIM_GRANULARITY_UNVERIFIED (WARN) x1
- **V22G-054 — HOLD:** ROW_GROUP_LABEL_MISSING (CRITICAL) x70, TABLE_CELL_WITHOUT_HEADER (CRITICAL) x2, UNRESOLVED_FOOTNOTE_MARKER (CRITICAL) x1, UNVERIFIED_TABLE_STRUCTURE (CRITICAL) x5
- **V22G-055 — HOLD:** DOCX_TABLE_STRUCTURE_UNVERIFIED (CRITICAL) x1

## PDF/DOCX provenance: unresolved C1 conflicts

- Original 9-page V22G-054 PDF is truncated on its last physical page. It reports an applicant deadline of 19 April 2026 and six incoming undergraduate/master mobilities for Vietnam, allocated 4 × 6 months and 2 × 10 months.
- Original V22G-055 DOCX states 19 April 2025. Its OOXML table (word/document.xml body block 5) gives six undergraduate/master mobilities with a maximum of six months. The PDF also contains a Vietnam one-semester limitation. Neither the duration nor the date is silently reconciled.
- The PDF parser-only earlier B4 evaluation reported five `UNVERIFIED_TABLE_STRUCTURE` regions (physical pages 2, 6×3, 9). The full QA evaluation in this replay also reports 70 `ROW_GROUP_LABEL_MISSING`, two `TABLE_CELL_WITHOUT_HEADER`, and one `UNRESOLVED_FOOTNOTE_MARKER`. The source remains HOLD.

## Environment and reproducibility caveats

- Local replay: `pydantic 2.13.5`, `pdfplumber 0.11.9`, `pypdfium2 5.8.0`; PR pinned PDF packages are `pdfplumber==0.11.10` and `pypdfium2==5.14.0`. **PDF finding counts should be confirmed under the pinned environment** before signing C2.
- Manifest SHA-256 (C2-only metadata, no approval): `0558f3b0be7167cf0ba3429f77460aa541d4b624aef34667e704ff73a7c5afb0`; source RAW file SHA pins are retained in the Source Manifest and replay JSON.
- Report intentionally contains no original phone numbers or person-named email addresses. Immutable RAW and canonical documents remain unchanged; staging preview masks all string fields.
- No production browser/citation panel/log examination was performed, so release privacy remains OPEN. All C1 owner decisions and C3 admission flags remain unchanged.

## Next gates

1. Re-run PDF under pinned dependency versions; verify page-specific unverified structures, especially the large landscape table.
2. Resolve CTT claim-specific spans and HUC-010 oversized citation region. Obtain a verified DiscoverNUS detail source rather than unrelated programme cards.
3. Run browser/API/log privacy audit using private test environment without disclosing personal RAW values.
4. Bring factual conflicts to the C1 owner separately; only after explicit approvals consider C3 admission.

Tracking Sheet: `216_V22_C2_B6_RAW_INDEPENDENT` (historical independent checks) and `217_V22_C2_B6_REAL_PARSERSERVICE` (actual replay).
GitHub: PR #9, branch `fix/c2-v22-structured-html-ctsv-json-20261111`. **Not merged.**

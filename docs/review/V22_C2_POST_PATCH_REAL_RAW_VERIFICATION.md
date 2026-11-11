# C2 V2.2 original-RAW post-patch regression — 11 Nov 2026

**Result:** four previously technical-HOLD HTML sources are **QA TECHNICAL PASS** when
replayed through the actual PR#9 `ParserService -> SourceQuality -> staging preview`
on frozen original bytes. This is NOT source/issuer approval, a C3 signed admission,
nor a production index or PC07 ChunkSet.

## Reproduction and evidence
- Code bundle archived from git commit `06360e73f1020fcdb9e07cf26b690d82839ddcf4` using a temporary source-only CI artifact (no RAW data committed).
- The local V2.2 staging manifest checked SHA-256 of all four original HTML inputs before parsing; staging root digest `7b03a07c308509984a49006b9c7152cbd2396cf843cb62caac49767f425f6cd3`.
- QA results: **V22G-005 PASS (5 blocks / 1 preview)**; **V22G-006 PASS (3 / 1)**; **V22G-009 PASS (8 / 3)**; **V22G-020 PASS (8 / 5)**. Each had 0 QA findings.
- Verified original-DOM locators for **all 24 blocks**: **14 exact child-span** positions (3/2/4/5) with normalized text hashes and **10 exact original element/list** positions. All block IDs were represented in preview parts; parser replay kept stable IDs and clean hashes. Prescribed key claims were retained in all four.
- Actual local V2.2-specific regression: **68 passed**. The optional full local suite timed out part-way and must not be described as a pass. Earlier full GitHub Actions for application code head `06134c9d` had **6/6 PASS**, including 1,203 Ubuntu tests and 45 skipped.

## Privacy and semantic C1 gates
- V22G-005 Soon-Gil: original staff contact section was excluded from all canonical blocks and preview before chunking; scholarship award, eligibility and 3 Nov deadline preserved.
- V22G-006 CCU INTENSE: **9 Nov is an information-session registration cutoff**, not verified scholarship deadline. **C1 remains pending.**
- V22G-009 Yeungnam: two published academic email addresses remain in the restricted canonical/preview text; both are removed by the configured *embedding* and *person-contact answer* masking functions in local tests. Do not expose raw preview or admit until the downstream masking and owner scope gates are verified.
- V22G-020 Hạt Ngọc Mùa Vàng: supporting award/news evidence, not signed application rubric; C1 official regulations needed.

## Non-admission invariant
`admitted_source_count=0`, `index_created=false`. No V2.1 signed snapshot,
Gold/QREL, BM25/Dense index, or deployment modified. The earlier batch2 historical
HOLD rows must be preserved; record the new *technical* result in a new timestamped
Source Manifest recheck tab. Aggregate preflight coverage is **13 distinct / 106**
(13 technical PASS, 93 not preflighted), but **0/106 C3 ADMITTED**.

## Private artifacts (original data and detailed sanitized evidence)
- Report: https://drive.google.com/file/d/1TJpIuPGChkjv-I49gMAqTn8mKatrpb2s/view
- ParserService/QA/preview JSON (structural, no extracted text): https://drive.google.com/file/d/1SzVFu3EVFtvbSlazU7u6GeKyo1CWlb6a/view
- Verified 24 locators / privacy booleans JSON: https://drive.google.com/file/d/1Uk0N6QSB9e628eC_iuYbMgnwPO0mD41g/view
- Original 4-RAW ZIP (SHA pinned, **not** in Git): https://drive.google.com/file/d/19gbSNkxwfFgK8T1SQDqNHRWmnhfF_UQp/view

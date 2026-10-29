# Approval record — V3.2 r3.2 amendment (RB-5)

Repository-side record of the owner approval. It does **not** edit the approved artifacts:
`V3_2_R3_2_RB5_AMENDMENT_PROPOSED.md` keeps its `PROPOSED_NOT_EFFECTIVE` header by design,
because changing its bytes would change the approved SHA-256 (same rule as
`V3_2_R3_1_APPROVAL.md`).

| Field | Value |
|---|---|
| Approved artifact | `docs/review/V3_2_R3_2_RB5_AMENDMENT_PROPOSED.md` (r3.2, delta on r3.1) |
| Approved SHA-256 | `a7d90cd45f449344d7b1be4d6846208365ad42f2b1f7517897558c8f78f4227c` |
| Base (unchanged) | `docs/review/V3_2_AMENDED_CONTRACT.md` r3.1, SHA-256 `1547e5b1c6c55de7b90019aa1af629f8e960b4b13b78610d6a276848b090e19a` |
| Repository commit holding the approved bytes | `0ecf1d974b995b86059f85c0b834b0a54f3b11a5` (`fix/m1-v32`) |
| Decision source | Master Decision Log D567, 2026-10-29: r3.2 amendment and RB-1..RB-9 approved |
| Approval form | Owner instruction "AUTHORIZATION — Implement RB-5, V3.2 r3.2" in chat, 2026-10-29 |
| Effect | V32-04a/b/c replace the r3.1 sentence "`chunk_id` (SC09) keeps its V3.1 lineage formula". All other r3.1 clauses unchanged. |

## Implementation authorization

- RB-5 implementation on `fix/m1-v32` (PR #2), with T-RB5-a..h and the
  `derived-manifest-v2` cross-OS check.
- Not authorized: merging PR #2 or PR #1, M2, PC08, HTTP API, LLM, deployment, real sources.

## Verification note

Both SHA-256 values were recomputed on the repository files at HEAD `1f8daba` before any
code change, and matched the values in the authorization.

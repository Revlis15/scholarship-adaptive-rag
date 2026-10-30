# Approval record — V3.2 r3.1 amended contract

This record synchronizes the repository with the owner approval kept in the Master
Decision Log. It does **not** edit the approved contract file: changing that file (even its
`PROPOSED_NOT_EFFECTIVE` header) would change the approved SHA-256 and require a new
approval (Decision Log D556, APP-04/APP-08).

| Field | Value |
|---|---|
| Approved artifact | `docs/review/V3_2_AMENDED_CONTRACT.md`, revision r3.1 |
| Approved SHA-256 | `1547e5b1c6c55de7b90019aa1af629f8e960b4b13b78610d6a276848b090e19a` |
| Repository commit holding those bytes | `1ffb7acc72197fdeb6f954251461cdce1473cbed` (`feat/m0-m1`) |
| Decision source | Master Decision Log D556; tabs `V32_R31_OWNER_APPROVAL_20261028` (APP-01..APP-16) and `V32_R31_TECH_SIGNOFF_20261028` (TS-01..TS-15) |
| Approval form | Owner chat confirmation, 2026-10-28 (APP-02). Not a handwritten, electronic or cryptographic signature. |
| Effective date | 2026-10-28 (APP-03) |
| Effect | V3.2 r3.1 is the controlling design baseline for the 12 **amended** clauses V32-01..V32-12 plus decisions N1–N7, D1–D5, O1–O12. It supersedes conflicting V3.1 design clauses prospectively (APP-05). |
| Unchanged | V3.1 tabs 61, 67–71 stay frozen as history; the original 44 public error codes stay; original V3.2 draft text (`9bc3c4f`) is archived, not operative (APP-06). |
| Scope | Design and tests as specified (APP-15). Not evidence of implementation success, CI success, beta readiness, cloud infrastructure, source/Gold admission or PR merge. |
| Repository header | `V3_2_AMENDED_CONTRACT.md` still reads `PROPOSED_NOT_EFFECTIVE` by design; this record is the repository-side status (APP-08). |

## Implementation authorization (separate from the approval)

- M1-fix code on `fix/m1-v32` (PR into `feat/m0-m1`): authorized by the owner's
  "SIG-12 — Authorization to Implement M1-fix (V3.2 r3.1)" instruction, 2026-10-28.
- Not authorized: merging PR #1 or the M1-fix PR, M2 (index/BM25/dense), HTTP API, LLM,
  deployment (Render/Neon/Netlify), real sources, Gold/qrels/corpus approval, PC08.

## Verification note

The approved SHA-256 was recomputed on the repository file before implementation started
(`sha256sum docs/review/V3_2_AMENDED_CONTRACT.md` on `feat/m0-m1` @ `1ffb7ac`). Independent
GitHub verification by the external reviewer remains blocked (O9) until repository access
is granted.

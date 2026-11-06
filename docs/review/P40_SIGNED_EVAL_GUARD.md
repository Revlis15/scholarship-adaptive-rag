# P40: Signed evaluation preflight — review-only draft

**Status:** Code review only; **NOT approved for live scoring**, index builds, Gold release, source admission, or deployment.

## Isolation from M2A PR #3
This branch starts from `main@82f7b4d52bf1f0dd52311fcd13800a008fe60d3b`. It only adds `scripts/p40_signed_eval_guard.py`, synthetic tests and this note. It does not modify `src/sarag`, the locked V3.1/V3.2 contracts, index builder, existing fixture files, CI, or model configuration.

## Purpose
The original P38/P39 offline ZIP is an evaluation design proposal, not a production service. P40 extracts a **preflight-only security guard**. It requires a separately supplied trust anchor and verifies Ed25519 signature over the exact canonical bundle, release and index-manifest metadata. It checks source approvals, nine pre-index gates per source, Gold/qrel approval flags, SHA/page locator scope, index evidence membership and prediction run binding. Result `SIGNED_METADATA_PREFLIGHT_ONLY` always has `may_score=false`.

## Explicit non-goals and blockers
- No real scholarship questions, Gold answers, qrels or 26 PDFs may be committed.
- No signer identity verification: independent governance must attest legitimate authority, scope, revocation and record digest.
- No index-store or ranking attestation: signed metadata does not prove the actual indexed bytes or the origin of predictions.
- No standalone scoring CLI and **no valid owner approval data in this PR**.
- The seven heldout cases are source-disjoint but already exposed (non-blind).
- Never treat synthetic fixture approvals or ephemeral test signing keys as research-owner signoffs.

## Review
`tests/test_p40_signed_eval_guard.py` is entirely synthetic; its private Ed25519 test key is generated in memory and never written to disk. Run `uv run pytest tests/test_p40_signed_eval_guard.py` after `uv sync --locked`. Test collection requires `cryptography` in the dev environment; the repo's lock currently includes it transitively. For a later production-grade integration, pin cryptography as a direct dependency and update `uv.lock` together in a separate owner-authorized scope.

Before any merge: independent security review, format/lint/type gates, and owner approval. Do not merge automatically.

## Research blockers outside this PR
Source-specific B01–B06/B08–B10 owner decisions, two proposed qrel downgrades (EV15 G08; GV2C-085), case truth Gold signoff, B07 after admitted factual index and official split assignment remain pending.

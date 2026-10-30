# PR #2 review follow-up — D561 (`PR2_RB_REVIEW_20261028`)

Reviewed HEAD: `343466b`. Contract: V3.2 r3.1 (SHA-256 `1547e5b1…e19a`), unchanged.
Synthetic data only. Tests: `tests/test_review_b3_rb.py` (written before the fix).

## Findings fixed in this change

| ID (D561) | Cause at 343466b | Fix | Regression tests |
|---|---|---|---|
| B3_PARTIAL | PC07 dropped a block only when the block lay *within* an `excluded_from_index` locator. An excluded HTML child (`/ul[1]/li[2]` inside `/ul[1]`) or a PDF sub-box inside a table bbox left the whole block, and the excluded text, in chunks. | Blocks are never split, so any block that overlaps an excluded locator without lying inside it → `QUALITY_HOLD` (fail closed). Exception: the extraction's own `INJECTED_CONTENT_REMOVED` findings (present in `CanonicalDocument.warnings`) vouch that the content is already absent; a forged finding with that code is not trusted. | HTML list item, PDF cell box, PDF box straddling the table edge, forged removal finding, parser-removal control (B1 fixture stays indexable) |
| B3_HUMAN | `record()` accepted any non-empty `reviewer_ref`/`evidence_ref`/`evidence_sha256`; a HUMAN_REVIEW PASS could keep CRITICAL findings, keep `critical_omissions`, drop findings, or add unbounded exclusions; `allows_indexing` was `True` for every PASS. The old T-D1-b test lifted the real lost note of `t06_table_missing_note`. | Server-side `QAReviewAuthorityPort` (deny-all default): reviewer must be authorized (`AUTH_DENIED`); `evidence_sha256` must equal the stored digest of `evidence_ref` (`INPUT_INVALID`). HUMAN_REVIEW only under the run's active profile; keeps every finding of the superseded revision; reviewer exclusions must name the exact locator of a finding. A non-HOLD review: no `critical_omissions`; every CRITICAL must be an adjudicable heuristic (`UNVERIFIED_TABLE_STRUCTURE`) covered by an exact-locator exclusion. Any other CRITICAL is material loss → new extraction (V32-05). `allows_indexing` enforces the same at read time. | forged reviewer, fabricated / unregistered evidence, PASS over unadjudicated CRITICAL, PASS with critical omissions, dropped findings, missing note / missing list not adjudicable, blanket exclusion, non-active profile, stored PASS with uncovered CRITICAL, positive adjudication path |

Before / after: at `343466b` the 17 new tests gave 6 failed, 9 errors (no reviewer authority
existed), 2 passed (controls). After the fix: 17/17 pass, full suite 119 passed. 11/11
re-introduced defects are caught (plus the 6 B1/B2 mutants).

## RB-1..RB-4: D561 recommendation vs implementation

All four are **reviewer recommendations pending owner decision** (D561: "not substituted owner
approval"). None is recorded as owner-approved.

| ID | D561 recommendation | Implementation | Status |
|---|---|---|---|
| RB-1 | Server-bound per `source_variant_id` profile/version; absence → `QUALITY_HOLD`; caller cannot pick its profile; future config pin + audited change. | As recommended. Bindings are read once at bootstrap and copied (no runtime reassignment API). HUMAN_REVIEW is also bound to the active profile. Test: unbound variant → `QUALITY_HOLD`. Audit trail for binding changes: not implemented (no persisted config yet). | PENDING owner |
| RB-2 | CONDITIONAL: trusted reviewer authorization + verifiable evidence + exact scope, no critical-omission bypass; otherwise deny outside-profile human exclusions. | Implemented the conditional variant (see B3_HUMAN). Evidence is verified against a server-held digest registry, not by re-hashing the evidence bytes (no evidence store in M1). | PENDING owner |
| RB-3 | AUTOMATED invalid status/exclusions → `INPUT_INVALID`; unregistered profile → `QA_PROFILE_UNKNOWN`. | As recommended (since `343466b`). | PENDING owner |
| RB-4 | `excluded_from_index=true` on a finding without locator → `QUALITY_HOLD`. | As recommended (since `343466b`); test now via an AUTOMATED profile exclusion because reviewer exclusions require a locator. | PENDING owner |
| RB-5 | Add `chunkset_id` + full immutable fields to `chunk_id`; keep one-set ownership; versioned r3.2. | Not implemented. Proposal: `docs/review/V3_2_R3_2_RB5_AMENDMENT_PROPOSED.md`. | OWNER VERSION SIGNOFF REQUIRED |

## D565 follow-up

- **B4 (fixed).** `QAAssessment.allows_indexing` returned `True` for any PASS and
  `_check_human` did not require WARN coverage, so an authorized HUMAN_REVIEW PASS made an
  uncovered WARN indexable. Now every WARN must be covered by a permitted exclusion whatever
  the status (model, read time) and a non-HOLD HUMAN_REVIEW with an uncovered WARN is
  `INPUT_INVALID` (service). Tests `tests/test_review_b4.py`: 4/4 failed at `3cfe51a`, pass
  after the fix; both halves mutation-checked.
- **RB-1..RB-9.** D565 records reviewer recommendations (RB1/3/4/6/7/8 approve, RB2
  conditional, RB9 defer to pre-beta). They match the current implementation and remain
  **owner pending**; none is recorded here as approved.
- **RB-5.** Amendment completed with canonical encoding (ordering/dedup, null fields,
  per-kind `schema_version`): `docs/review/V3_2_R3_2_RB5_AMENDMENT_PROPOSED.md`, still
  PROPOSED_NOT_EFFECTIVE and not implemented.

## Further owner decisions raised here

| ID | Question | Current fail-closed choice |
|---|---|---|
| RB-6 | Which CRITICAL codes may a human adjudicate as false positives? | Only `UNVERIFIED_TABLE_STRUCTURE` (heuristic with measured FP). All others need a new extraction. |
| RB-7 | Partial exclusion inside an unsplittable block: hold, or drop the whole block? | `QUALITY_HOLD` (no silent loss of the block's legitimate text). |
| RB-8 | Error code for an unauthorized reviewer. | `AUTH_DENIED` (ER02); bad/unknown evidence → `INPUT_INVALID`. |
| RB-9 | Evidence verification in production: digest registry vs re-hashing stored evidence bytes. | Digest registry (`InMemoryQAReviewAuthority`); evidence storage is out of M1 scope. |

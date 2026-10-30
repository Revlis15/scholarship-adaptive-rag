# PR #2 independent review — B1, B2 (fix record)

Reviewed commit: `4a11aad` (`fix/m1-v32`). Contract: V3.2 r3.1 (SHA-256 `1547e5b1…e19a`),
unchanged. Data: synthetic only. Tests: `tests/test_review_b1_b2.py`.

## B1 — nested HTML injection

- **Cause.** `HtmlParserAdapter._walk` applied the drop/extension filters only to the direct
  children it walked. `_text()` joined all descendant text without filters, so an extension
  element (or `script`/`style`/`noscript`) nested inside `p`, `li`, a heading or inline markup
  reached `CanonicalBlock.text` and therefore chunks. An injected `li` was dropped without a
  finding.
- **Fix.** `_text()` applies the same filters at every depth and reports each removal as
  `INJECTED_CONTENT_REMOVED` with the nested element path; injected `li` items are reported.
  Parser version `1 -> 2` (derived content changes, V32-05).
- **Tests.** 6 nesting shapes + nested `script/style/noscript` at adapter level; synthetic
  fixture `html/b1_nested_injection.html` end-to-end (blocks and chunks clean, legitimate
  text kept).

## B2 — QA profile and exclusion gate

- **Causes.**
  1. `effective()` returned the latest assessment of the run under *any* profile, so a later
     PASS under another profile overrode a HOLD of the active profile (V32-07 requires the
     highest revision for the active profile).
  2. `record()` accepted unregistered profiles.
  3. AUTOMATED records could carry caller-chosen `permitted_exclusions` and a status more
     permissive than their findings, and could follow a HOLD with a PASS without reviewer
     evidence (V32-05).
  4. PC07 ignored `excluded_from_index`.
- **Fix.** Registered-profile check (`QA_PROFILE_UNKNOWN`); server-side variant -> active
  profile binding; effective = highest revision for (run, active profile); AUTOMATED gates
  (`INPUT_INVALID`); PC07 removes blocks under `excluded_from_index` findings.
- **Tests.** Unregistered profile PASS, other registered profile PASS, automated PASS after
  HOLD, invented exclusions, `excluded_from_index` true vs false control, exclusion without
  locator.

## Points for owner decision (not defined by V3.2 r3.1)

| ID | Question | Current implementation (fail-closed) |
|---|---|---|
| RB-1 | Where is the "active QA profile" of a run bound? V32-07 uses the term but does not define the binding. | Server-side per `source_variant_id` (`registry.json` `qa_profile_bindings`); unbound -> no effective assessment -> `QUALITY_HOLD`. |
| RB-2 | May a HUMAN_REVIEW assessment add `permitted_exclusions` beyond the profile's list? | Yes, with the mandatory reviewer evidence; AUTOMATED may only use the profile's list. |
| RB-3 | Error code when an AUTOMATED record is more permissive than its findings, or lifts a HOLD. | `INPUT_INVALID` (ER01). |
| RB-4 | Meaning of `excluded_from_index=true` for a finding without a locator. | Cannot be enforced -> `QUALITY_HOLD`. |
| RB-5 | `chunk_id` keeps the V3.1 lineage formula (V32-04) and does not include `chunkset_id`, but the SC09 record carries `chunkset_id`. Two chunk sets of one run that share a chunk (different allowlists, or a QA revision that changes exclusions) therefore reuse a `chunk_id` with a different payload. Present at `4a11aad`. | Rejected as `IMMUTABLE_PAYLOAD_CONFLICT` -> ER25 (no overwrite). A second chunk set of the same run needs a fresh chunk store until the owner chooses: add `chunkset_id` to the `chunk_id` formula, or drop `chunkset_id` from the chunk record (membership via `ChunkSet.ordered_chunk_ids`). Either is a V32-04/SC09 change. |

# V3.2 r3.2 amendment proposal — RB-5 `chunk_id` binds its ChunkSet

> **Status: PROPOSED_NOT_EFFECTIVE.** Delta on top of the signed V3.2 r3.1
> (`docs/review/V3_2_AMENDED_CONTRACT.md`, SHA-256
> `1547e5b1c6c55de7b90019aa1af629f8e960b4b13b78610d6a276848b090e19a`, D556), which stays
> byte-identical. Nothing here is implemented; code changes wait for owner approval of r3.2.
> Source of the finding: independent review D561, tab `PR2_RB_REVIEW_20261028` row RB5.

## 1. Problem

Frozen V3.1 tab 68 (quoted):

- **SC08 ChunkSet** — `chunkset_id:SHA256Hex, parser_run_id, chunk_config_hash, strategy,
  set_hash`; `ordered_chunk_ids?`; "1 ParserRun → N chunk configurations; 1 set → N chunks;
  hashed config canonicalized"; "Immutable derivative".
- **SC09 Chunk** — `chunk_id:SHA256Hex, chunkset_id:SHA256Hex, source_variant_id, text,
  locator_refs, ordinal`; optional `block_ids?, text_sha256?, header_context?, scope_ids?`;
  "1 chunk belongs to 1 ChunkSet … N index builds reuse chunk"; "Stable full digest
  SHA256(canonical variant/parser/config/positions/text)"; "Immutable derivative".
- **SC28** — "Deterministic IDs for Parser/ChunkSet/Chunk/Build use SHA-256 of canonical
  sorted payload including config/version and **parent lineage**".

V3.2 r3.1 V32-04 adds: "`chunk_id` (SC09) keeps its V3.1 lineage formula" **and** "Identity
implies content: the same `block_id` or `chunk_id` must imply a byte-identical full record".

The implemented lineage formula hashes variant, raw SHA, parser id/version/config,
`clean_sha256`, `chunk_config_hash`, ordinal, `locator_refs`, `header_context` and `text`. It
does not hash `chunkset_id`, yet the SC09 record carries `chunkset_id`. Two chunk sets of one
run that share a chunk at the same ordinal produce the **same `chunk_id` with a different
record** (different `chunkset_id`). The two r3.1 rules cannot both hold.

**Evidence.** Reproduced at `4a11aad` and still present at `343466b`: chunking
`t32_lists_complete` twice with different allowlists raises `IMMUTABLE_PAYLOAD_CONFLICT`
(public ER25) on the second request. It fails closed (no overwrite), but a legitimate second
chunk set, e.g. after a QA revision that changes `excluded_from_index`, cannot be built in the
same store.

## 2. Proposed normative text (replaces the V32-04 `chunk_id` sentence)

> **V32-04a (r3.2).** `chunkset_id = SHA256(canonical_json{schema_version, source_variant_id,
> raw_sha256, parser_id, parser_version, parser_config_hash, clean_sha256, chunk_config_hash,
> allowlisted_spans, excluded_from_index})`, where `allowlisted_spans` is the resolved
> allowlist (caller spans for SANDBOX_DEV, admission spans for CANDIDATE_BUILD) and
> `excluded_from_index` is the ordered list of locators removed by the effective SC34
> assessment (empty list when none).
>
> `chunk_id = SHA256(canonical_json{schema_version, chunkset_id, source_variant_id, ordinal,
> text, text_sha256, locator_refs, block_ids, header_context, scope_ids})`, i.e. every field of
> the SC09 record except `chunk_id` itself; `text` after NFC (V32-12).
>
> A Chunk belongs to exactly one ChunkSet (SC09 unchanged). Index builds reference chunks by
> `(build_id, chunk_id)` (SC10 unchanged), so N builds still reuse one chunk set.
> Identity implies content holds by construction: a stored chunk whose recomputed digest
> differs from its `chunk_id` is an integrity failure (O2, ER25).

Rationale: SC28 already requires parent lineage in derived IDs; `chunkset_id` is the parent of
a Chunk. Hashing the full record removes the class of "same ID, different optional field"
defects (`block_ids` was the R1 case, `chunkset_id` is RB-5).

## 3. Impact

| Item | Change | Breaking |
|---|---|---|
| SC08 ChunkSet | No field change. Formula pinned in the contract (today an M1-fix implementation choice); `excluded_from_index` always present (empty list) instead of only when non-empty. | `chunkset_id` values |
| SC09 Chunk | No field change. `chunk_id` formula = full record incl. `chunkset_id`. Identical text in two chunk sets now has two `chunk_id`s (no cross-set dedup, consistent with "1 chunk belongs to 1 ChunkSet"). | `chunk_id` values |
| SC10 IndexedChunkRef, SC16/17/25/30 | Unchanged shape; they reference `chunk_id` values produced after r3.2. No index, qrel or citation exists yet (M2 not started), so nothing to migrate. | no |
| `block_id`, `parser_run_id`, `clean_sha256` | Unchanged. | no |
| Deterministic IDs / manifest | Every `chunkset_id`, `chunk_id`, `set_hash` and `chunk_payload_sha256` in `sarag manifest` changes; `manifest_sha256` changes from `bca3594f…`. Manifest schema bumps to `derived-manifest-v2`. | values |
| Regeneration | Fixture bytes, registry and expected JSON unchanged. Stores are in-memory; no persisted chunk to rebuild. Any future persisted store must rebuild chunk sets under r3.2, never rewrite old IDs in place. | — |
| Cross-OS CI | `cross-os-compare` must be IDENTICAL on the new manifest SHA (ubuntu + windows). | — |

## 4. Tests to add when r3.2 is approved

| ID | Assertion |
|---|---|
| T-RB5-a | Same run, two different allowlists → two chunk sets, disjoint `chunk_id`s, no ER25. |
| T-RB5-b | A QA revision that changes `excluded_from_index` → new chunk set, no ER25; the old set's records unchanged. |
| T-RB5-c | Re-running an identical request returns the identical chunk set and byte-identical chunk records (idempotent). |
| T-RB5-d | Recomputing `chunk_id` from every stored chunk record matches (identity implies content). |
| T-RB5-e | Writing an existing `chunk_id` with any changed field is still ER25 (T-R1-d). |
| T-RB5-f | Cross-OS manifest IDENTICAL under `derived-manifest-v2`. |

## 5. Owner decisions requested

1. Approve V32-04a as r3.2 (new artifact and SHA; r3.1 stays signed and unchanged).
2. Confirm `excluded_from_index` is always part of `chunkset_id` (empty list when none).
3. Confirm `scope_ids` stays in the `chunk_id` payload (null until PC08/M2 sets it).
4. Authorize the implementation in a separate commit/PR after approval.

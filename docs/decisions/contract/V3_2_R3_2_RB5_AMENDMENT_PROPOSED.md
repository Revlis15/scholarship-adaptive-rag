# V3.2 r3.2 amendment — RB-5 ChunkSet / Chunk identity (full text)

| Field | Value |
|---|---|
| Status | **PROPOSED_NOT_EFFECTIVE** — owner signoff required (D565: RB5 "OWNER VERSIONED SIGNOFF PENDING") |
| Revision | r3.2 (amendment of r3.1; delta only) |
| Base artifact | `docs/review/V3_2_AMENDED_CONTRACT.md` r3.1, SHA-256 `1547e5b1c6c55de7b90019aa1af629f8e960b4b13b78610d6a276848b090e19a` (D556). **Unchanged.** |
| Scope | Replaces one sentence of V32-04 and pins the SC08/SC09 identity formulas. No other r3.1 clause changes. |
| This artifact's SHA-256 | Computed over this file's exact bytes (UTF-8, LF) and reported outside the file (PR, Decision Log). |
| Sources | Frozen V3.1 tab 68 SC08/SC09/SC28; r3.1 V32-04/V32-07/V32-12; review D561 (RB5), D565 (RB5 conditions). |
| Implementation | **None** until signoff. Code at `fix/m1-v32` still uses the r3.1 behaviour. |

## 1. Defect being amended

Frozen V3.1 tab 68 (quoted):

- **SC08 ChunkSet** — `chunkset_id:SHA256Hex, parser_run_id, chunk_config_hash:SHA256Hex,
  strategy:ChunkStrategy, set_hash:SHA256Hex`; optional `ordered_chunk_ids?:SHA256Hex[]`;
  "1 ParserRun → N chunk configurations; 1 set → N chunks; hashed config canonicalized";
  "Stable ordering and set hash"; "Immutable derivative".
- **SC09 Chunk** — `chunk_id:SHA256Hex, chunkset_id:SHA256Hex, source_variant_id:UUID,
  text:str, locator_refs:TypedLocator[], ordinal:int>=0`; optional `block_ids?:SHA256Hex[],
  text_sha256?:SHA256Hex, header_context?:str, scope_ids?:UUID[]`; "1 chunk belongs to 1
  ChunkSet … N index builds reuse chunk"; "Stable full digest
  SHA256(canonical variant/parser/config/positions/text)"; "Immutable derivative".
- **SC28** — "Deterministic IDs for Parser/ChunkSet/Chunk/Build use SHA-256 of canonical
  sorted payload including config/version and parent lineage"; "Canonical JSON UTF-8 sorted
  keys with schema_version; hash is full digest".

r3.1 V32-04 states both "`chunk_id` (SC09) keeps its V3.1 lineage formula" and "Identity
implies content: the same `block_id` or `chunk_id` must imply a byte-identical full record".
The lineage formula omits `chunkset_id` (and `block_ids`, `text_sha256`, `scope_ids`), while
the SC09 record carries them. Two chunk sets of one extraction that share a chunk at the same
ordinal therefore produce one `chunk_id` with two different records. Reproduced at `4a11aad`,
`343466b` and `3cfe51a`: a second chunk request with a different allowlist raises
`IMMUTABLE_PAYLOAD_CONFLICT` (public ER25). It fails closed, but a legitimate second chunk set
(different allowlist, or a QA revision changing `excluded_from_index`) cannot be stored.

## 2. Normative text (r3.2)

### V32-04a — Canonical encoding for derived identities

> **E1 Envelope.** A derived identity is `SHA256(canonical_json({"schema_version": V,
> "kind": K, "payload": P}))`, lowercase 64-hex, never truncated. `K` and `V` are fixed per
> record type by the registry in E6.
>
> **E2 Canonical JSON.** UTF-8 bytes; object keys sorted by Unicode code point; no
> insignificant whitespace (separators `,` and `:`); non-ASCII characters emitted literally
> (no `\u` escaping); strings already NFC (V32-12); integers in decimal; floats in the
> shortest round-trip decimal form (as Python `repr`); `NaN`/`Infinity` are forbidden and make
> the record invalid. UUIDs are lowercase hyphenated strings. Enumerations are their string
> values.
>
> **E3 Optional and null fields.** Every field listed for a payload is always present. An
> absent optional value is JSON `null`; it is never omitted. An empty list `[]` and `null` are
> different values and are not interchangeable: a list field is `null` only when the record
> field is unset.
>
> **E4 Locators.** A TypedLocator is encoded as its complete object including `kind`
> (`pdf`: `page`, `bbox{x0,top,x1,bottom}`; `html`: `element_path`, `capture_ref`; `xlsx`:
> `sheet`, `row`, `col`).
>
> **E5 Locator sets.** `allowlisted_spans` and `excluded_from_index` are sets: encode each
> element by E2/E4, remove exact byte-duplicates, and sort ascending by the bytes of each
> element's canonical JSON. No geometric normalization is applied (a span contained in another
> span is kept as a separate element). Sequences whose order carries meaning
> (`locator_refs`, `block_ids`, `ordered_chunk_ids`) keep their order and duplicates.
>
> **E6 Kind / schema_version registry.** `chunkset` → `"v2"`, `chunk` → `"v2"`. All other
> kinds in M1 (`parser_run`, `parse_request`, `canonical_block`, `clean_document`,
> `parser_config`, `chunk_config`, `qa_submission`) stay `"v1"`; their values do not change. A future change to a payload field list must bump that
> kind's version.

### V32-04b — ChunkSet identity (SC08)

> `chunkset_id = E1(kind="chunkset", V="v2", P={parser_run_id, clean_sha256,
> chunk_config_hash, allowlisted_spans, excluded_from_index})`, where
> - `parser_run_id` is the SC06 deterministic ID (V32-02), so source variant, raw SHA, parser
>   ID/version and parser config hash are bound transitively;
> - `allowlisted_spans` is the resolved allowlist after E5: the caller spans for SANDBOX_DEV,
>   or the spans of the signed admission for CANDIDATE_BUILD (V32-11);
> - `excluded_from_index` is the E5 set of finding locators removed under the effective SC34
>   assessment (V32-07), `[]` when none, never omitted;
> - no field derived from chunks (`ordered_chunk_ids`, `set_hash`) enters `chunkset_id`.
> `build_mode` and `admission_ref` are not part of the identity: they gate access (V32-11),
> the resolved spans determine content.
> `set_hash = SHA256(canonical_json(ordered_chunk_ids))` (unchanged).

### V32-04c — Chunk identity (SC09), replacing the r3.1 sentence "`chunk_id` (SC09) keeps its V3.1 lineage formula"

> `chunk_id = E1(kind="chunk", V="v2", P={chunkset_id, source_variant_id, ordinal, text,
> text_sha256, locator_refs, block_ids, header_context, scope_ids})`, i.e. every SC09 field
> except `chunk_id`, encoded per E2–E4. `text` is NFC. `text_sha256 = SHA256(UTF-8 text)` and
> is always set. `block_ids` is always set (the blocks the chunk was built from, in chunk
> order). `header_context` is `null` for non-table chunks. `scope_ids` is `null` until a later
> milestone sets it (PC08); setting it creates a different `chunk_id`.
>
> A Chunk belongs to exactly one ChunkSet (SC09 unchanged). Index builds reference chunks by
> `(build_id, chunk_id)` (SC10 unchanged); N builds may reuse one chunk set.
>
> **Identity implies content (V32-04, unchanged rule, now true by construction).**
> Recomputing V32-04c from a stored chunk record must reproduce its `chunk_id`; a mismatch, or
> a second write of an existing ID with any different field, is the integrity failure of O2
> (private `IMMUTABLE_PAYLOAD_CONFLICT`, public ER25 `INTERNAL_ERROR`).

## 3. Impact

| Item | Change | Breaking | Notes |
|---|---|---|---|
| SC08 ChunkSet | No field change; identity formula pinned (was an implementation choice) | `chunkset_id` values | Allowlist order no longer changes the ID (E5). |
| SC09 Chunk | No field change; `chunk_id` covers the full record incl. `chunkset_id` | `chunk_id` values | Same text in two chunk sets → two chunks (one-set ownership). |
| SC28 | Consistent ("parent lineage"); adds per-kind `schema_version` registry (E6) | no | `chunkset`/`chunk` move to `"v2"`. |
| SC06 `parser_run_id`, SC07 `block_id`, `clean_sha256` | Unchanged (`"v1"`) | no | |
| SC10 / SC16 / SC17 / SC25 / SC30 | Shape unchanged; reference new `chunk_id` values | values | No index, qrel or citation exists yet (M2 not started): nothing to migrate. |
| PC07 behaviour | A second chunk set of one extraction is stored instead of ER25 | yes (fix) | Gates and error codes of V32-09/V32-11 unchanged. |
| Derived manifest | All `chunkset_id`, `chunk_id`, `set_hash`, `chunk_payload_sha256` change; schema `derived-manifest-v2`; new `manifest_sha256` (currently `bca3594f…`) | values | Recorded after implementation. |
| Fixtures / registry / expected JSON | Unchanged bytes | no | |
| Regeneration | In-memory stores only; future persistent stores rebuild chunk sets under r3.2 and never rewrite existing IDs in place | — | |
| Cross-OS CI | `cross-os-compare` must be IDENTICAL on the v2 manifest (ubuntu + windows) | — | E2 float/Unicode rules make this explicit. |

## 4. Tests required with the implementation

| ID | Assertion |
|---|---|
| T-RB5-a | Same extraction, two different allowlists → two chunk sets with disjoint `chunk_id`s; no ER25. |
| T-RB5-b | A QA revision that changes `excluded_from_index` → new chunk set; old records unchanged; no ER25. |
| T-RB5-c | Identical request repeated → identical chunk set and byte-identical chunk records. |
| T-RB5-d | Recomputing V32-04c from every stored chunk reproduces its `chunk_id`. |
| T-RB5-e | Writing an existing `chunk_id` with any changed field → ER25 (T-R1-d retained). |
| T-RB5-f | Allowlist given in a different order or with exact duplicates → same `chunkset_id` (E5). |
| T-RB5-g | `null` vs `[]` and absent vs present `scope_ids` give different IDs (E3). |
| T-RB5-h | Cross-OS manifest `derived-manifest-v2` IDENTICAL on ubuntu and windows. |
| Retained | All B1/B2/B3/B4 and R1–R7 regression tests. |

## 5. Owner decisions requested

1. Approve r3.2 = this file at its reported SHA-256; r3.1 stays signed and byte-identical.
2. Confirm E5 (sorted, exact-dedup sets; no geometric merge of spans).
3. Confirm E3 (explicit `null`; `[]` ≠ `null`) and E6 (`chunkset`/`chunk` → `"v2"`).
4. Confirm `build_mode`/`admission_ref` stay outside `chunkset_id` (V32-04b).
5. Authorize implementation of r3.2 in a separate commit with T-RB5-a…h and a new
   cross-OS manifest.

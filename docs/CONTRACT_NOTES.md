# Contract notes for M0–M1, M1-fix, M2A and M2B (V3.1 frozen, V3.2 r3.1/r3.2 approved)

Normative source: Decision Log tabs `67_V31_P0_Port_Contracts`, `68_V31_Typed_Data_Schemas`,
`69_V31_Error_State_Policy`, `70_V31_Contract_Test_Matrix`, `71_V31_Design_Freeze_Candidate`
(freeze tag `V3.1-P0-GATE-A-20261022`), read on 2026-10-28. **No frozen contract was changed.**
Points below are either (a) implementation choices where V3.1 names a type without
defining it, or (b) inconsistencies to resolve in a versioned V3.2 change log (DF17).

> **Status (M1-fix):** N1–N7 below were resolved by V3.2 r3.1 (approved SHA-256
> `1547e5b1…e19a`, Decision Log D556; see `docs/decisions/V3_2_R3_1_APPROVAL.md`).
> The table is kept as history; the "What the code does now" column describes M1, not
> M1-fix. Section (c) lists the M1-fix choices where V3.2 leaves details open.

## (b) Inconsistencies for owner decision (V3.2 candidates)

| # | Where | Observation | What the code does now |
|---|---|---|---|
| N1 | PC03 vs SC03 | PC03 output says `SourceVariant{variant_id, …, provenance}`; SC03 defines `source_variant_id` and `provenance_note?`. PC05/SC06 use `variant_id`. | `SourceVariant` follows SC03 field names exactly; ParserRun/ParseRequest follow SC06/PC05 (`variant_id`). |
| N2 | SC06 vs SC28 | SC28 lists "Parser" among deterministic SHA-256 IDs; SC06 types `parser_run_id: UUID`. | `parser_run_id` is a random UUIDv4 (an event identity). Determinism is carried by `clean_sha256` and by chunk/chunkset IDs, which are computed from variant + raw SHA + parser id/version/config hash, **not** from the run UUID, so rebuilds reproduce identical chunk IDs (tested). |
| N3 | PC05 | "Idempotent by raw_sha256+parser_config_hash" but a ParserRun belongs to one variant and N variants may share one artifact. | Idempotency key = (variant_id, content-addressed artifact_id, parser_config_hash). Same request → same run and document. |
| N4 | ST01 vs PC06 | ST01 allows only `RUNNING → PARSED|FAILED|HOLD`, but QA (PC06) runs on the parsed document. | Parser leaves the run `RUNNING`; the ingestion pipeline sets `PARSED` or `HOLD` after QA. HOLD/PARSED/FAILED are terminal; remediation = new run. |
| N5 | T25 | "invalid transition typed error" has no ER code. | Internal `IllegalTransitionError` (not a public ER code). |
| N6 | PC07 | An unknown `parser_run_id` has no listed PC07 failure code. | `INPUT_INVALID` (ER01). A non-PARSED run raises `CRITICAL_CONTENT_LOSS`. |
| N7 | PC05 | A `parser_config_hash` the service does not know has no listed code. | `PARSER_UNSUPPORTED`. |

## (a) Implementation choices for named-but-undefined types

- `SourceType` = {`SYNTHETIC_FIXTURE`} plus the reserved `EXTERNAL_PUBLICATION` (M1-fix,
  used only in memory by the V32-11 SANDBOX_DEV denial test; never registered); `CaptureKind` = {`ORIGINAL_HTTP`,
  `SUPPLEMENTAL_DOM`, `ARCHIVE_RECOVERY`, `SYNTHETIC_GENERATED`}; `legacy_role`, `degree`,
  `authority_tier` stay plain strings until their vocabularies are decided.
- `BlockKind` = HEADING, PARAGRAPH, LIST, TABLE, FOOTNOTE.
- `TypedLocator` = `pdf{page≥1, bbox}` | `html{element_path, capture_ref}` | `xlsx{sheet,row,col}`;
  bbox is PDF points, top-left origin, rounded to 0.01 for determinism. HTML `capture_ref`
  is `sha256:<raw sha>` of the captured bytes.
- `HeaderRef{row_index,col_index,text}`, `CellRange` (inclusive, 0-based),
  `TableGeometry{page,row_edges,col_edges}` so every cell's physical bbox is recoverable.
- Note/exception linkage (SC31) uses the marker convention `(n)` / `*`: a table cell containing
  the marker links to the note block starting with it; linked note locators are stored in
  `TableContextSpec.footnote_refs`. No field was added to `TableCellSpec`.
- `QAProfile{profile_id, profile_version, min_blocks, require_table_header_lineage,
  require_footnote_resolution, expected_list_count?}`; `ParseQA` status HOLD whenever any
  CRITICAL finding exists. QA PASS is never a source approval.
- `ChunkStrategy` = {`STRUCTURE_AWARE`} (fixed-size for E0 deferred to when that experiment is
  scheduled). Table chunk = one row group + full header path + every referenced note.
- PDF header rows / row-header columns are parser configuration (part of the config hash),
  not guessed: profiles `pdf_h1_r1` and `pdf_h2_r1`.
- Fixture UUIDs are fixed version-4-format values derived from fixture names for
  reproducibility; runtime identities use `uuid.uuid4()`.

## (c) M1-fix implementation choices under V3.2 r3.1

- **Identity (V32-02/04).** `parser_run_id = content_id("parser_run", {source_variant_id,
  raw_sha256, parser_id, parser_version, parser_config_hash})`; `block_id` hashes exactly the
  V32-04 field list (run id, ordinal, kind, NFC text, locator, table context, geometry).
- **ChunkSet / Chunk identity (r3.2 V32-04a/b/c, RB-5).** `content_id` uses the per-kind
  `KIND_SCHEMA_VERSIONS` (`chunkset`, `chunk` -> `v2`; every other kind `v1`, values
  unchanged). `chunkset_id` hashes `{parser_run_id, clean_sha256, chunk_config_hash,
  allowlisted_spans, excluded_from_index}` with both locator lists canonicalized by
  `canonical_locator_set` (exact dedup, sorted by canonical JSON bytes; `[]` never omitted).
  `chunk_id = chunk_identity(chunk)` hashes every SC09 field except `chunk_id`, including
  `chunkset_id`, with unset optionals as explicit `null`. The chunk store rejects a chunk whose
  fields do not hash to its ID. Derived manifest schema `derived-manifest-v2`.
- **Normalization (V32-12).** `TEXT_NORMALIZATION = {form: NFC, normalizer_version: "1",
  unicode_version: unicodedata.unidata_version}` is part of every adapter `config_hash`.
  NFC runs in `ParserService` on every string of an adapter draft, so all adapters comply.
- **clean_sha256 (N-E2, TS-07/08).** Hash of normalized content and structure per block
  (kind, text, section path, table grid/cells/header texts/merges, note links as
  marker -> note ordinal). Locators, `capture_ref`, geometry and page-derived table ids are
  excluded; they stay in `parser_run_id` (via raw SHA) and in block locators.
- **Immutable records (O2).** In-memory repositories reject a second write of an existing
  ID with a different payload (`ImmutablePayloadConflict`); `app.errors.public_envelope`
  records the private incident and answers ER25 `INTERNAL_ERROR` without details.
- **Retry (V32-03, O5).** Adapters raise `TransientExtractionError` for retryable faults;
  any other adapter exception is deterministic `PARSE_FAILED`. `RetryPolicy(max_attempts=3,
  base 0.5 s, cap 4 s)` is runtime policy, not in the config hash. A failed transient attempt
  records `error_class=TRANSIENT` and no `error_code` (detail stays private, O-11). The M1
  worker is synchronous: no lease/timeout recovery for a process that dies mid-attempt.
- **Pre-run rejections.** Unknown config, malformed/unbound request, raw SHA mismatch and
  MIME/magic mismatch are rejected before an extraction exists (0 attempts). A failure to
  read stored bytes before the run is unexpected and surfaces as ER25.
- **Requeue (O5, O-12).** `ParserService.requeue(parser_run_id, requeue_ref, operator_id)`;
  authorization is a server-side operator allowlist checked before anything else
  (`AUTH_DENIED`); `requeue_ref` must match `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`.
- **QA (D1, O6; review B2).** `QAAssessmentService.record` derives `submission_key` from run,
  profile and the assessment payload. Only registered profiles (exact id, version and content)
  are accepted, otherwise `QA_PROFILE_UNKNOWN`. The *active* QA profile of a run is bound
  server-side to its source variant (`registry.json` `qa_profile_bindings`); the effective
  assessment is the highest revision for (run, active profile id, version). Records under
  other registered profiles are kept but never decide indexability; an unbound variant has no
  effective assessment (= HOLD). AUTOMATED records take `permitted_exclusions` from the
  profile only and may not be more permissive than their findings (CRITICAL -> HOLD, WARN ->
  not PASS); a HOLD is lifted only by a HUMAN_REVIEW record with evidence (V32-05).
  `QAProfile.permitted_exclusions` is the versioned place where a profile documents WARN
  findings that may still be indexed (V32-07); `SYN_HTML_LISTS_V1` moved to version 2 to
  document `INJECTED_CONTENT_REMOVED`.
- **HUMAN_REVIEW (V32-05; review D561 B3/RB2).** Server-side `QAReviewAuthorityPort`
  (deny-all by default): authorized reviewer (`AUTH_DENIED`), `evidence_sha256` equal to the
  stored digest of `evidence_ref`, active profile only, every superseded finding kept,
  reviewer exclusions bound to an exact finding locator. A non-HOLD review has no critical
  omissions and adjudicates each CRITICAL at its exact locator; only
  `UNVERIFIED_TABLE_STRUCTURE` is adjudicable, other CRITICALs need a new extraction.
  Every WARN finding must be covered by a permitted exclusion whatever the status, so a
  PASS cannot make an uncovered WARN indexable (review D565 B4).
  `QAAssessment.allows_indexing` re-checks this. See `docs/review/PR2_REVIEW_D561_FOLLOWUP.md` in tag `v1.0.0-beta.4`.
- **excluded_from_index (V32-07; review B2).** PC07 removes every block whose locator lies
  within the locator of a finding covered by an effective exclusion with
  `excluded_from_index=true`; a block that only partly overlaps such a locator is
  `QUALITY_HOLD` (blocks are never split), unless the finding is the extraction's own
  `INJECTED_CONTENT_REMOVED` (content already absent); a table whose note is excluded is
  `CRITICAL_CONTENT_LOSS`; such
  an exclusion on a finding without a locator is `QUALITY_HOLD`. The applied exclusions are
  part of the `chunkset_id` identity (r3.2 V32-04b).
- **HTML sanitising (T32; review B1).** Script/style/extension filters apply at every nesting
  depth (inside `p`, `li`, headings and inline markup), each removal reported with the nested
  element's locator. `stdlib-html-structured` moved to parser version 2.
- **PC07 (V32-09/11).** Gate order: config, run, build mode/admission/scope, extraction state,
  QA. `AdmissionPort` defaults to deny-all (`DenyAllAdmission`); PC04 is not implemented.
  SCOPE_DISALLOWED for CANDIDATE_BUILD means the variant's registry scopes are not all
  inside the admission's `approved_scopes`, or no block falls inside its spans.
  `Chunk.scope_ids` stays unset.
- **R3 heuristic (D4).** PDF lines outside ruled tables: >= 2 adjacent lines with gaps
  >= 0.9 line height and >= 2 aligned cell starts, or one such line carrying a resolvable
  note marker -> `UNVERIFIED_TABLE_STRUCTURE` (CRITICAL, with locator). Measured FP/FN on a
  labelled synthetic set in `reports/r3_table_detection.json`; zero FN is not claimed.
- **Legacy view.** `legacy_status()` maps V3.2 state + SC34 onto the V3.1 labels for the
  smoke report and T25 (contract §3.3).

## (d) M2A implementation choices (PC08, SC10–SC12, ST02; plan tab `M2_SANDBOX_PLAN_20261030`, D580)

- **Types V3.1 names but does not define.** `SourceRole` stays a non-empty string (as SC05
  `role`); sandbox membership uses `SYNTHETIC_FIXTURE`. `ApprovedVariantEntry =
  {source_variant_id, raw_sha256, clean_sha256, parser_run_id, chunkset_id, role,
  allowlisted_spans, scope_ids, admission_ref?}`. `VersionedModelSpec = {model_id, revision,
  dimension}`. `CheckRef = {check_id, build_id, kind, passed, observed_sha256?, failure?}`.
  `BuildState` = the ST02 states.
- **SC11 manifest.** Content-addressed: `manifest_id = E1("approved_source_manifest", every
  other field)`, so it is also the SC12 `manifest_hash`. One entry per variant, entries sorted
  by `source_variant_id`, spans and scopes canonical sets (E5); a forged or non-canonical
  manifest fails validation. `policy_hash` is the hash of a server-side `ManifestPolicy
  {policy_id, policy_version, build_mode}`. Sandbox manifests are created only by
  `create_sandbox_manifest` from `{parser_run_id, allowlisted_spans}`; hashes, chunk set,
  role and scopes are derived server-side, so a caller cannot add other fields (Gold keys
  -> `INPUT_INVALID`). There is no candidate-manifest workflow (PC04).
- **Identity.** `config_hash = E1("index_build_config", {chunk_config_hash, stages[{name,
  version}], tokenizer_id, model_versions})`; `build_id = E1("index_build", {manifest_hash,
  config_hash, mode})`. New kinds use `schema_version` `v1`; existing IDs are unchanged
  (derived manifest v2 SHA-256 unchanged).
- **PC08 gates** (no build record on failure): malformed request / unknown manifest ->
  `INPUT_INVALID`; config differs from the builder -> `BUILD_CONFIG_INVALID`;
  SANDBOX_DEV: non-sandbox policy, non-synthetic variant, non-sandbox role or an admission
  ref -> `BUILD_MODE_DENIED` (an `auth_ref` -> `INPUT_INVALID`); CANDIDATE_BUILD: no
  `auth_ref` signed for this manifest (`ManifestAuthorityPort`, deny-all) ->
  `ADMISSION_UNSIGNED`; manifest policy not a registered candidate policy, or an admission
  of another policy version -> `POLICY_VERSION_MISMATCH`; an entry without a signed
  admission bound to its variant, or whose role/spans/scopes it does not cover ->
  `ADMISSION_UNSIGNED`. The shipped container has no candidate policy and a deny-all
  authority, so CANDIDATE_BUILD is always `ADMISSION_UNSIGNED`.
- **Lifecycle (ST02).** Append-only `BuildEvent`s; `IndexBuild.status` is the last event.
  STAGING -> BUILDING -> VALIDATED, or -> FAILED with a reason code. FAILED is terminal: the
  same request answers `INDEX_BUILD_FAILED` and never rebuilds in place (a new attempt
  needs a changed manifest or config). VALIDATED -> PUBLISHED is reserved for PC09.
- **Membership (A04).** Each entry's chunk set is re-derived through PC07 with the entry's
  spans (sandbox) or admission (candidate), so extraction state, QA, exclusions and the mode
  gate are re-applied; it must reproduce `chunkset_id` (else `STALE_CHUNKSET`), and every
  chunk must recompute its V32-04c ID and come from blocks inside the entry spans.
  `IndexedChunkRef` carries namespace `sandbox`/`candidate`, the entry role, admission ref,
  scope IDs and the chunk locators; `index_entry_id` is unset.
- **Atomic staging (A05/A06).** Stages implement `IndexStage` and report `{name, version,
  entry_count, chunk_ids_sha256, tokenizer_id?, model?}`. A stage error or an incomplete stage
  -> `INDEX_BUILD_FAILED`; a different tokenizer -> `CONFIG_MISMATCH`; a different model
  revision/dimension -> `VECTOR_VERSION_MISMATCH`. On any failure every stage discards its
  data. Membership and reports become readable only with VALIDATED (`BUILD_NOT_VALIDATED`
  otherwise). M2A ships one stage, `chunk_snapshot`, which records payload digests and is
  not a retriever.
- **Deep immutability (PR #3 review).** `frozen=True` blocks field reassignment but not
  edits to nested lists, so every M2A collection field is a tuple of frozen models (JSON
  and all IDs unchanged). `put_manifest` stores a fresh object validated from the caller's
  JSON (content must hash to `manifest_id`, else `INPUT_INVALID`); `get_manifest`
  re-validates the stored record (a mismatch is a private `IMMUTABLE_PAYLOAD_CONFLICT`,
  ER25, and fails both postbuild checks with `MANIFEST_INTEGRITY`). Manifests, memberships,
  chunks, chunk sets and the build config are returned as deep copies, the builder keeps its
  own copy of the config, and each stage receives its own deep copies of the chunks.
- **Server-authoritative scopes (PR #3 review).** A content hash proves integrity, not
  authority: a caller can recompute `manifest_id` over any scopes. In both modes every
  entry's `scope_ids` must equal the registry scopes of its variant (canonical order) after
  the mode/admission gates, else `SCOPE_DISALLOWED` with no build record; extra, replaced,
  foreign and empty scope sets are all rejected. **Proposed delta:** V3.1 PC08 lists
  `ADMISSION_UNSIGNED; BUILD_MODE_DENIED; BUILD_CONFIG_INVALID; INDEX_BUILD_FAILED`; this
  adds ER08 `SCOPE_DISALLOWED` to the PC08 mapping (as V32-11 did for PC07). No new public
  code; owner decision pending.
- **Membership leakage check.** Each stored `IndexedChunkRef` must equal, field by field,
  the record the server re-derives now through PC07 and the registry (`build_id`,
  `chunk_id`, `source_variant_id`, `index_namespace`, `scope_role`, `admission_ref`,
  `allowed_scope_ids`, `span_refs`), be filed under its own `chunk_id`, and carry the
  registry scopes; it is also checked against its manifest entry and chunk. If the
  membership cannot be re-derived, the check fails (`UNVERIFIABLE_MEMBERSHIP`).
- **Postbuild checks and PC09 guard.** `run_postbuild_checks` records `REBUILD_IDENTICAL`
  (re-deriving the membership reproduces it) and `MEMBERSHIP_LEAKAGE` (every member still
  resolves to its manifest entry) server-side. `validate_publish` fails closed in this
  order: not VALIDATED -> `BUILD_NOT_VALIDATED`; a required check missing, failed or of
  another build -> `POSTBUILD_CHECK_FAILED`; SANDBOX_DEV -> `BUILD_MODE_DENIED`; otherwise
  `AUTH_DENIED` (no publication authority in M2A). No `PublicationRef` is ever written.

## (e) M2B baseline retrieval choices (PC11–PC14, SC15, SC16; plan B01–B09, D580/D581, D588)

Stacked on M2A (PR #3, not merged). Fixed baseline only: BM25 + dense + RRF; no rerank,
adaptive pass, query framing, trust, conflict or gap logic. Synthetic fixtures only; no
Recall/MRR/nDCG anywhere (E00 NON_BENCHMARK).

- **Types V3.1 names but does not define.** `ScopeFilter = {scope_ids, roles}`, both
  required, non-empty canonical sets; a chunk passes only if its `scope_role` is listed and
  it shares a scope ID (a member without scope IDs is UNKNOWN and never passes, SC04/T29).
  `ScoreKind = BM25 | DENSE | RRF | RERANK` (RERANK reserved). There is no V3.1 retrieval
  response schema: `RetrievalResult = {plan (SC15), hits[], diagnostics}`, each
  `RetrievalHit = {rank, build_id, chunk_id, chunkset_id, source_variant_id,
  index_namespace, scope_role, allowed_scope_ids, span_refs, text, text_sha256, fused
  (SC16 RRF), lexical? (SC16 BM25), dense? (SC16 DENSE)}`. These are M2B choices, not
  normative amendments.
- **PC11 mapping.** V3.1 input `(QueryFrame, authorized_build_id, role_ceiling,
  config_hash, budget)`. PC10/SC14 query framing is not implemented, so the caller sends
  `RetrievalRequest{query, principal_id, build_id, filters?, top_k?}`; the scope/role
  ceiling is resolved server-side from `principal_id` (`RetrievalAccessPort`, deny-all
  default; callers never send their own ceiling), filters may only narrow it
  (`SCOPE_DISALLOWED`), `top_k` may not exceed the pinned budget (`INPUT_INVALID`), and
  `config_hash` / k values come from the pinned `RetrievalConfig`. The SC15 plan is built
  with exactly the SC15 fields: `pass_no = 1`, `rerank_k = None`, `retry_remaining = 0`.
  Both legs receive the same plan object and the same authorized-member map.
- **Errors used** (all within the V3.1 port lists; no new public code): unknown principal ->
  `AUTH_DENIED` (checked before the build, so a denied caller learns nothing about builds);
  unknown or non-VALIDATED build -> `BUILD_NOT_AVAILABLE` (ER10, PC11); build outside the
  retriever's namespace -> `BUILD_MODE_DENIED` (ER10); other build config ->
  `CONFIG_MISMATCH`; membership no longer current or an index that differs from the
  membership -> `INDEX_STALE` (ER13); model/dimension pin differs -> `VECTOR_VERSION_MISMATCH`;
  a failing leg, provider or deadline -> `RETRIEVER_UNAVAILABLE` (ER14, never a gap);
  candidate of another build -> `CANDIDATE_BUILD_MISMATCH`; candidate or chunk that does
  not resolve to its membership record -> `EVIDENCE_PROVENANCE_INVALID` (ER15); a leg
  returning a member outside the reader's scope -> `AUTH_DENIED` (PC12). A stored record
  changed under its ID stays a private `IMMUTABLE_PAYLOAD_CONFLICT` (ER25).
- **Freshness of the read path (PR #3 R09/R10).** `require_validated` (state + config) is
  not proof of currency, and the read path never consults stored postbuild checks.
  `IndexBuilder.require_current` re-checks the manifest identity, re-checks registry scopes
  and re-derives the whole membership through PC07 (extraction state, effective QA,
  exclusions, sandbox policy) on **every** query, then requires the stored membership to
  equal it field by field; any difference -> `INDEX_STALE` with the cause. Both indexes must
  hold exactly the membership's chunk IDs, with the pinned tokenizer and model. Cost is
  O(manifest chunks) per query: fine for sandbox fixtures; a production store needs
  revision-stamped freshness tokens instead (DEFERRED). The build itself stays VALIDATED
  (INDEX_STALE lifecycle state remains DEFERRED).
- **Stage pins (PR #3 R08).** A config with a `bm25` stage must pin `tokenizer_id`, one with
  a `dense` stage must pin `model_versions`; those stages' reports must carry the exact pin
  (omitting it -> `CONFIG_MISMATCH` / `VECTOR_VERSION_MISMATCH`, build FAILED, every stage
  discarded). The M2A `chunk_snapshot` stage is unchanged and still reports no pin.
- **`VersionedModelSpec` (M2A type) extended** with `normalization` (`l2`), `query_prefix`,
  `passage_prefix` and `max_seq_length` (input token limit, `None` for test doubles; a real
  model must pin it), all defaulted: each changes the vectors, so each is part of the build
  config hash. No M0–M2A hash includes a model spec, so no M0–M2A recorded hash changes.
- **Candidate provenance (PR #5 R03).** Every BM25/dense candidate is re-checked before
  fusion: same build and pass (`CANDIDATE_BUILD_MISMATCH`), resolves to a member with the
  same variant (`EVIDENCE_PROVENANCE_INVALID`), member inside the reader's scope
  (`AUTH_DENIED`), then the optional SC16 fields: `scope_ids` must equal the member's
  `allowed_scope_ids` exactly (absent only when the member has none), `span_locator` may be
  absent or must be one of the member's `span_refs`, `index_ref_id` may be absent or must
  equal the member's `index_entry_id`; otherwise `EVIDENCE_PROVENANCE_INVALID` and nothing is
  returned. The candidate that reaches fusion is rebuilt from the membership record (only
  score kind, score, rank and pass come from the leg), and fusion refuses a chunk whose two
  legs disagree on variant, scopes or index ref.
- **Index payload attestation (PR #5 R05).** Matching chunk IDs do not prove matching
  index content. `StageReport` (M2A type) gains optional `payload_sha256`; the `bm25` and
  `dense` stages must set it (else build FAILED, `UNATTESTED_STAGE`): `E1("bm25_index_payload",
  {tokenizer_id, documents[[chunk_id, sorted [term, tf]]]})` and `E1("dense_index_payload",
  {model, vectors[[chunk_id, coordinates]]})`, kinds at `v1`. The builder keeps the report
  from VALIDATED time; every read recomputes both digests from the live index and requires
  equality, else `INDEX_STALE`. Postings are read-only mappings and vectors tuples, and the
  stages copy whatever the chunker or embedder hands them, so callers hold no reference into
  a committed index. The digest is kept apart from `build_id` and membership identity.
  `index-sandbox` omits the field (never set by `chunk_snapshot`), so
  derived-index-manifest-v1 is unchanged. Trust anchor: the in-process builder; a
  persistent store needs signed or separately stored attestations (DEFERRED). Cost: two
  digests per query, O(index size), proportionate to sandbox fixtures.
- **BM25 with no searchable postings (PR #5 R04).** If the authorized documents hold no
  terms at all, or no query term occurs in them, the BM25 leg returns an empty list (a valid
  result, not `RETRIEVER_UNAVAILABLE`); tokenless documents otherwise count in N and avgdl
  with length 0.
- **Analyzer `sarag-vi-syllable-bigram@1`.** NFC + casefold + NFC; tokens are decimal
  numbers (`3,2` -> `3.2`) or Unicode letter/digit runs; terms are the tokens plus bigrams of
  whitespace-adjacent tokens (Vietnamese multi-syllable words such as `học_bổng`, without a
  dictionary segmenter); punctuation breaks bigrams; no stopwords, stemming or accent
  folding (a query typed without diacritics does not match lexically: DEFERRED to a v2
  analyzer with its own version).
- **BM25.** Implemented explicitly (no dependency): Okapi BM25 with the Lucene IDF
  `ln(1 + (N - df + 0.5) / (df + 0.5))`, `k1 = 1.2`, `b = 0.75`, document length = term
  count. N, df and avgdl are computed over the reader's **authorized** members of the build,
  so a score never depends on chunks the reader cannot see. Documents without a query term
  are not returned. Ranking: score rounded to 1e-9, then `chunk_id`.
- **Dense.** `EmbeddingPort.embed(texts)` embeds texts as given; the domain adds the pinned
  prefixes and applies L2 normalization, so cosine = dot product (`math.fsum`). Exhaustive
  exact search per build (no ANN, no cross-build cache); the index stores its model pin and
  is checked at staging and on every query. `HashingTestEmbedder` is a TEST DOUBLE for CI;
  `SentenceTransformerEmbedder` is the opt-in real adapter (local cache only unless
  `--allow-download`; revision must be a 40-hex commit; loaded dimension and
  `max_seq_length` must equal the pin; batch size 1 by default; inputs longer than
  `max_seq_length` tokens are truncated by the model, as its card prescribes, and counted as
  `truncated_inputs` in the smoke). Its optional environment is pinned in
  `env/local-model-requirements-{windows,linux}.txt` (sentence-transformers 6.2.0, torch
  2.15.0, transformers 5.22.1; resolved with `uv pip compile`, not installed by CI). The
  smoke field `dense_backend.real_model` says which backend ran, never retrieval quality.
- **Authentication (PR #5 R07).** `principal_id` is a caller-supplied name, not an
  authenticated identity; the server-side ceiling only prevents callers from sending their
  own grants. Any future HTTP surface must bind the principal to a verified auth context.
- **RRF.** `score(d) = sum over legs of 1 / (k + rank)`, `k = 60`, exact fractions; order by
  RRF then `chunk_id`; dedup by (build_id, chunk_id); raw BM25/cosine scores kept as typed
  stage scores and never combined. `CandidateSet.evidence_budget` = the request `top_k`.
- **Baseline profile** (`BASELINE_HYBRID_RRF` v1, hashed as `retrieval_config`):
  `bm25_k = dense_k = 50`, `top_k = 10` (max 100), `deadline_ms = 30000`,
  `degraded_policy = FAIL_CLOSED` (no single-leg fallback). The type admits no rerank,
  adaptive or other field; a later improvement is a new profile.
- **Embedding model: OWNER DECISION REQUIRED.** Proposed development candidate (D602):
  `intfloat/multilingual-e5-small`, verified from its Hugging Face metadata at commit
  `614241f622f53c4eeff9890bdc4f31cfecc418b3`: MIT, BERT encoder (XLM-R tokenizer),
  `hidden_size` 384, `max_seq_length` 512, mean pooling + normalize, `model.safetensors`
  470,641,600 bytes, model card prefixes `query: ` / `passage: `. Pin: `{model_id,
  revision 614241f6…, dimension 384, query_prefix "query: ", passage_prefix "passage: ",
  max_seq_length 512}`. Heavier alternative for later comparison: `BAAI/bge-m3` @
  `5617a9f61b028005a4858fdac845db406aefb181` (1024-d, 8192 tokens, ~2.2 GB weights). Lighter:
  `paraphrase-multilingual-MiniLM-L12-v2` @ `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`
  (384-d, 128 tokens). The real-model path is NOT TESTED: the first bge-m3 attempt was
  stopped for low system memory, and the e5-small attempt was not started because only
  0.3 GB of RAM was free. All dense tests and the CI smoke use the hashing TEST DOUBLE; the
  adapter's pin, truncation and batch logic is tested against a stub only.

## (f) M3 baseline RAG choices (PC01, PC15 subset, PC18, SC17, SC30; D588, D604)

Stacked on M2B. The pipeline is question -> M2B retriever (unchanged) -> context ->
`LLMPort` -> citation check -> answer. It is the baseline for later ablations: no query
framing (PC10), no CLARIFY, no conflict detection (PC16), no answer policy (PC17), no claim
verification (PC19), no evidence-trust scoring and no knowledge-gap signal.

- **Request (PC01 subset).** `AskRequest{query (1..1000 chars), request_id?}`; unknown
  fields -> `INPUT_INVALID`. The build, retrieval profile and scope ceiling are server-side:
  the serving build is fixed by the composition root and the principal comes from an
  `AuthContext` established by verified authentication (the CLI uses a local identity, the
  HTTP API a verified BFF assertion), never from the request body.
- **Outcomes.** Retrieval gate failures (`AUTH_DENIED`, `INDEX_STALE`,
  `RETRIEVER_UNAVAILABLE`, ...) and model failures (`UPSTREAM_TIMEOUT`,
  `MODEL_PROVIDER_ERROR`, `OUTPUT_SCHEMA_INVALID` after the single repair) are typed errors.
  A healthy pipeline that cannot ground an answer returns `ABSTAIN` with `reason_code`
  `NO_EVIDENCE` | `INSUFFICIENT_CONTEXT_BUDGET` | `MODEL_REPORTED_INSUFFICIENT` |
  `INVALID_CITATION` | `UNCITED_ANSWER` (M3 choice for the undefined AskResponse
  `reason_code`). A timeout is not retried; invalid JSON or an invalid citation gets one
  repair request (PC18 "one draft and <=1 repair").
- **Context (PC15 subset).** Hits in rank order; each re-checked against the plan's build,
  role and scopes (`EVIDENCE_PROVENANCE_INVALID`); duplicates (same NFC text, or same variant
  and spans) dropped; each item cut to `max_item_tokens` and added while the total stays
  within `max_context_tokens` (`ContextConfig` v1: 6 items, 1200 tokens, 300 per item,
  min 8; token counter `whitespace-v1`, a model-independent proxy). Labels `E1..En`.
- **SC17 `EvidenceAtom`.** `evidence_id` is a stable UUIDv4-shaped hash of (build, chunk);
  `locator` is the first span ref, `quoted_span` the supplied text, `scope_id` the first
  allowed scope; `polarity` is always `UNASSESSED` (M3 choice for the undefined
  `EvidencePolarity`).
- **Prompt `baseline-grounded-v1`.** Vietnamese system prompt; evidence and question are
  entity-escaped inside `<evidence>` / `<question>` blocks, so retrieved text cannot close
  or open a block; the system prompt states that block content is data, not instructions.
  Output is strict JSON `{answer, citations, insufficient}` (schema passed to the provider).
- **Citations (SC30).** `ANSWER` only if the model cites at least one label and every label
  it uses, in the list or inline as `[E#]`, is one of this request's context labels. A
  `CitationAnchor` (fresh `citation_id`, request trace, build, chunk, variant, locator,
  issue time, scope) is minted per cited item from the context, never from model output.
  `diagnostics.claims_semantically_verified = false`: the check proves the citations
  resolve, not that the evidence supports the sentence. No PC02 re-fetch endpoint yet.
- **LLMPort.** `generate(LLMRequest) -> LLMResponse` with `LLMSpec{provider, model_id,
  model_version, backend}`. `ExtractiveTestLLM` is a TEST DOUBLE (quotes the best-matching
  evidence lines; fault-injection script). `OpenAICompatibleLLM` is the opt-in real adapter
  for any OpenAI-compatible endpoint (https only, key from the environment); it is tested
  against a fake transport only. No provider is selected: OWNER DECISION REQUIRED.

## Out of scope (not implemented, reported NOT_RUN)

PC01/PC02 HTTP, PC04 admission, PC09 publication (only its negative guard exists),
PC10 query framing, PC15–PC24 (evidence, conflict, trust, LLM, gap, eval, trace, admin/CLI
ingest jobs), rerank, adaptive pass 2, INDEX_STALE lifecycle state, FAILED retry attempts.
T-IDs other than T03–T09, T11, T12, T14, T15, T25, T26, T29, T31, T32, T36; T08 and T29 are
PARTIAL (no cycle/country facets), T11, T12 and T26 are PARTIAL (no publication pointer).

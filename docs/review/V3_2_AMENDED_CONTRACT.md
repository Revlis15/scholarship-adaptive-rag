# V3.2 amended contract (redline) — PROPOSAL, NOT IN EFFECT

| Field | Value |
|---|---|
| Status | **PROPOSED_NOT_EFFECTIVE**. Owner signoff: **NO** (all 12 rows `PENDING_OWNER_SIGNOFF`). |
| Supersedes | Nothing. V3.1 tabs 67–71 (`V3.1-P0-GATE-A-20261022`) remain the only normative text until the owner signs this amendment (DF17, PROCESS-01). |
| Inputs | Original proposal `docs/review/V3_2_CHANGE_PROPOSAL.md` @ `9bc3c4f`. Mandatory redlines from tab `V32_SOURCE_RECONCILIATION_20261028` (Decision Log D550). Owner decisions N1–N7, N2-HOLD, R1–R7, D1–D5, O1–O9, O10_C1_C11 and the O11/O12 review decisions (pending owner signoff) from tab `V32_TECH_DECISIONS_20261028` (Decision Log D551, D552). Imported rows from tab `V32_PROPOSAL_REVIEW_20261028`. All read on 2026-10-28. |
| Revision | **r3 review candidate:** closes O-11/O-12 with a typed not-ready code ER26 and requeue error mapping, subject to owner signoff. r2 = `1ee645b` (C1–C11); r1 = `b3045e1`. |
| Precedence | Owner decisions > mandatory redline > original proposal text. Every place where the original text is overridden is listed in §1 under "Original → amended". |
| Scope | Contract text only. No product code, tests, fixtures or V3.1 tabs are changed by this document. M1-fix and M2 remain unauthorized (CROSS-05). |
| Language | Normative clauses are in English so they can be copied into the Decision Log. Explanations are in Vietnamese. |

**Kiểm tra nguồn (CROSS-04), do Claude Code thực hiện, không phải xác minh độc lập.** Đã so 13 dòng × 14 cột trong tab `V32_PROPOSAL_REVIEW_20261028` (bản export ngày 2026-10-28) với file TSV sinh từ `git show 9bc3c4f:docs/review/V3_2_CHANGE_PROPOSAL.md`. Kết quả: khớp từng ô (`exact True`). Đối chiếu độc lập qua GitHub App vẫn là việc của owner.

---

## 0. Schema and catalog numbering (CROSS-01)

| ID | V3.1 | V3.2 (proposed) |
|---|---|---|
| SC32 | `ConflictPairOutcome` | **Unchanged.** Never reused. |
| SC33 | — | **`ParserAttempt`** (new; reserved only if the owner approves) |
| SC34 | — | **`QAAssessment`** (new; reserved only if the owner approves) |
| ST01 | `ParserRun: QUEUED→RUNNING→PARSED\|FAILED\|HOLD` | **`Extraction: QUEUED→RUNNING→EXTRACTED\|FAILED`, plus `RUNNING→RETRY_EXHAUSTED` and `RETRY_EXHAUSTED→QUEUED` (authorized requeue only)** (§1 V32-03, V32-07). The V3.1 row is kept as history with the compatibility mapping in §3.3. |
| ER25 | — | **`INTERNAL_ERROR`** (unexpected fault/integrity failure only; number decided by O4, pending signoff). |
| ER26 | — | **`EXTRACTION_NOT_READY`** (new for PC05/PC07 nonterminal extraction state; O-11 review decision, pending owner signoff). |

The original proposal's "SC32 ParserAttempt" (V32-03) is **withdrawn**.

---

## 1. The 12 amended proposals

Each entry contains:
- **Original → amended:** what changed relative to the text at `9bc3c4f`.
- **Normative text (V3.2):** the clause to copy into the Decision Log.
- **Breaking:** yes or no.
- **Tests:** IDs refer to §4.

### V32-01 — Canonical variant identity (N1) · `ACCEPT_WITH_ALIAS_GUARD`

- **Original → amended:** the original proposal classified this as "non-breaking". **Corrected:** renaming the PC03 output field is breaking for DTO and serialization clients that read fields by name.
- **Normative text:**
  > `SourceVariant.source_variant_id:UUID` (SC03) is the only canonical identifier of a source variant. Every field named `variant_id` in V3.1 ports and schemas (PC02, PC03, PC04, PC05, PC12, PC13, PC23; SC05, SC06, SC10, SC16, SC17, SC30) is a **compatibility alias** that must carry the same UUID. It is a foreign key to `SourceVariant.source_variant_id`, never a second identifier. PC03 output becomes `SourceVariant{source_variant_id, source_id, artifact_id, raw_sha256, capture_kind, provenance_note?, …}`. During the V3.2 transition, readers accept both names and writers emit `source_variant_id`. New persistence uses the column name `source_variant_id`. Storing two different values under the two names is invalid.
- **Breaking:** **yes**, for PC03 field-name consumers (DTO rename). Not breaking for stored identity values.
- **Tests:** T-N1-a, T-N1-b.

### V32-02 — Deterministic `parser_run_id` (N2, R1) · `REWRITE_REQUIRED`

- **Original → amended:**
  - The original proposal renamed the field to `parse_id` and listed normalization as a separate input. **Corrected:** the field name stays `parser_run_id` and only its type changes.
  - The normalization version is included **inside** `parser_config_hash`, not as a separate input.
  - The logical result is distinguished from its execution attempts (SC33).
- **Normative text:**
  > SC06 is renamed in meaning to the **logical extraction result**. The field name `parser_run_id` is kept and its type changes from `UUID` to `SHA256Hex`:
  > `parser_run_id = SHA256(canonical_json({schema_version, source_variant_id, raw_sha256, parser_id, parser_version, parser_config_hash}))`, using the full digest with sorted keys (SC28).
  > `parser_config_hash` covers every option that can change derived output, including the text-normalization block of V32-12.
  > SC07 (`CanonicalBlock.parser_run_id`), SC08 (`ChunkSet.parser_run_id`), PC05 output, PC06 input and PC07 input (`ChunkRequest.parser_run_id`) change type to `SHA256Hex`.
  > Execution identity (UUIDv4) lives only in SC33.
  > SC06 gains `raw_sha256:SHA256Hex` and `request_digest:SHA256Hex` (V32-06); `status` is replaced by `extraction_state` (V32-07).
  > `raw_sha256` must equal SC02 `RawArtifact.sha256` of the referenced artifact, and the stored bytes must hash to it before extraction starts; any mismatch → `HASH_MISMATCH` (ER04) and no extraction is created (O7).
  > Persisting an existing `parser_run_id` with a different extraction payload is an integrity failure handled as in V32-04 (O2), never an overwrite.
- **Breaking:** **yes.** Type change in SC06, SC07, SC08, PC05, PC06 and PC07; new required fields.
- **Tests:** T-R1-a, T-R1-b, T-R1-c, T-R1-d, T-N2-a, T-O7-a.

### V32-03 — `ParserAttempt` = **SC33** (N2, N3, R7) · `REWRITE_SCHEMA_NUMBER_CONFLICT`

- **Original → amended:**
  - Schema number: SC32 → **SC33**.
  - `attempt_id` → `execution_attempt_id`.
  - Added: backoff, an explicit list of non-retryable errors, and the rule that a logical extraction is not FAILED on every transient attempt failure.
  - r2 (O5, C1/C2): the original r1 sentence "The extraction becomes `FAILED` … when `max_attempts` is exhausted" is **withdrawn**. Exhaustion fails the **execution batch**, not the logical extraction. Supervised requeue keeps the same `parser_run_id`.
- **Normative text:**
  > **SC33 ParserAttempt**`{execution_attempt_id:UUIDv4, execution_batch_id:UUIDv4, batch_no:int>=1, parser_run_id:SHA256Hex, attempt_no:int>=1, attempt_state:AttemptState, batch_state:BatchState, started_at:RFC3339, finished_at?:RFC3339, error_code?:ErrorCode, error_class?:TRANSIENT|DETERMINISTIC, requeue_ref?:ID}`. Append-only.
  > Structure: 1 logical extraction (`parser_run_id`) → N execution batches (`execution_batch_id`, `batch_no` = 1, 2, … strictly increasing) → N attempts per batch (`attempt_no` = 1, 2, … within the batch).
  > `requeue_ref` is required when `batch_no>1` and must reference an authorized operator requeue action. It is absent for `batch_no=1`. `batch_state` is the state of the attempt's batch; a batch's terminal state is recorded append-only on its last attempt.
  > `AttemptState = RUNNING | SUCCEEDED | FAILED_TRANSIENT | FAILED_DETERMINISTIC`.
  > `BatchState = RUNNING | SUCCEEDED | FAILED`. `SUCCEEDED` and `FAILED` are terminal for that batch.
  > Retry within a batch is owned by the extraction worker (ER05). Only `TRANSIENT` failures (I/O, provider, timeout) are retried, with bounded exponential backoff, up to `max_attempts` per batch. These settings are runtime policy, not part of `parser_config_hash`, because they do not change derived output.
  > Never retried and never requeueable: corrupted bytes (`PARSE_FAILED`), unsupported MIME/magic (`PARSER_UNSUPPORTED`), unknown config (`CONFIG_MISMATCH`), any QA HOLD. A `DETERMINISTIC` failure ends the batch `FAILED` and the logical extraction `FAILED`. It can only be resolved by changed inputs, which means a new fingerprint and a new `parser_run_id`.
  > A transient attempt failure leaves the batch `RUNNING` and the logical extraction `RUNNING`. Exhausting `max_attempts` with transient failures ends the **batch** `FAILED` and moves the logical extraction to `RETRY_EXHAUSTED` (non-terminal). It does **not** make the extraction `FAILED`.
  > **Supervised requeue (O5).** An explicit, authorized operator action (with `requeue_ref`) on an extraction in `RETRY_EXHAUSTED` moves it to `QUEUED` and opens a new batch (`batch_no+1`, new `execution_batch_id`, new `execution_attempt_id`s) for the **same** `parser_run_id`. No parser-version or config change is required for an infrastructure fault.
  > Requeue is never automatic and is bounded by operator action (no loop). At most one batch per `parser_run_id` may be `RUNNING`.
  > Requeue of an extraction in `EXTRACTED`, `FAILED`, `QUEUED` or `RUNNING` is rejected with `INPUT_INVALID`, and nothing changes. A missing/malformed `requeue_ref` is `INPUT_INVALID`; a caller without operator authorization gets `AUTH_DENIED` (ER02), with authorization checked before any state details are disclosed. No state mutation is performed in either case (O-12).
  > Requeue is an operator command; it does not change the PC05 request contract.
  > A successful attempt never overwrites an existing `EXTRACTED` result (V32-04, V32-06). Completed immutable outputs are never mutated by a requeue.
- **Breaking:** no. This is a new schema.
- **Tests:** T-R7-a, T-R7-b, T-R7-c, T-O5-a, T-O5-b.

### V32-04 — Stable `block_id` and immutable collision rule (N2, R1) · `ACCEPT_WITH_COLLISION_GUARD`

- **Original → amended:** added the rule "same ID with different payload = integrity error, never upsert-rewrite", and the requirement that equality is checked on full records.
- **Normative text:**
  > `block_id = SHA256(canonical_json({schema_version, parser_run_id, ordinal, kind, text_nfc, locator, table_context?, table_geometry?}))`. It is stable **across rebuilds**, not only "under run". The V3.1 SC07 phrase is replaced.
  > `chunk_id` (SC09) keeps its V3.1 lineage formula, with the text taken after NFC (V32-12).
  > Identity implies content: the same `block_id` or `chunk_id` must imply a byte-identical full record, including `block_ids`, `locator_refs` and `header_context`.
  > Persisting an existing ID (`parser_run_id`, `block_id`, `chunk_id`, `chunkset_id`) with a different payload is an **integrity failure** (O2):
  > - the write is rejected and the stored record is never mutated or upserted;
  > - a private incident with diagnostic code **`IMMUTABLE_PAYLOAD_CONFLICT`** is recorded under the `trace_id`;
  > - the public result is ER25 **`INTERNAL_ERROR`** (redacted: no record content, no internal state);
  > - this is **not** `IDEMPOTENCY_CONFLICT` (ER24), which is reserved for a different `request_digest` under the same idempotency key (V32-06);
  > - `IMMUTABLE_PAYLOAD_CONFLICT` is an internal diagnostic, not a public error code.
- **Breaking:** yes for derived identifier values. `block_id` depends on `parser_run_id`, which includes source-variant identity, raw SHA, parser version and parser config. `chunk_id` remains lineage-bound under SC09; it can change with source/parser/chunk-config lineage, including normalization settings. Do not assume only the NFC version can change these IDs.
- **Tests:** T-R1-a, T-R1-b, T-R1-d.

### V32-05 — HOLD remediation (N2-HOLD, N4, D1) · `REPLACE_WITH_D1_A`

- **Original → amended:** the original rule "fixing any HOLD requires a new fingerprint and HOLD→PARSED is forbidden" is **removed**. It is replaced by D1(a).
- **Normative text:**
  > QA disposition is **not** part of the extraction record.
  > A review that changes only the QA outcome creates a new SC34 `QAAssessment` revision for the same `parser_run_id`. The extraction record and its bytes are unchanged.
  > A correction that changes derived content (blocks, text, geometry) requires a new input fingerprint (artifact, `parser_version`, or `parser_config_hash` including normalization) and therefore a new `parser_run_id`. The old extraction and its assessments are retained.
  > There is no `HOLD→PARSED` transition in any state machine.
  > A HOLD outcome may be followed by a later PASS/WARN revision only through a new SC34 record carrying reviewer evidence.
- **Breaking:** yes. The semantics of ST01 change (see V32-07, §3.3).
- **Tests:** T-D1-b, T-D1-c, T-N2-a.

### V32-06 — Idempotency and ER24 for PC05 (N3, D3) · `REPLACE_WITH_ER24_IDEMPOTENCY`

- **Original → amended:** the original proposal claimed a derived ID "cannot conflict" and that ER24 applies only to PC23. **Withdrawn:** ER24 is extended to PC05 together with `request_digest`.
- **Normative text:**
  > Logical idempotency key of PC05 = `parser_run_id`.
  > `request_digest = SHA256(canonical_json(ParseRequest semantic fields: source_variant_id, artifact_id, sha256, mime, parser_config_hash))`. Trace ID, attempt ID and timestamps are excluded.
  > Same `parser_run_id` + same `request_digest` → reuse the same logical extraction without creating a duplicate (including concurrent requests, protected by an atomic lock/unique constraint). When `EXTRACTED`, return its immutable document. When `QUEUED`, `RUNNING` or `RETRY_EXHAUSTED`, return the typed ER26 `EXTRACTION_NOT_READY`, not a fabricated completed result; do not implicitly requeue (O-11).
  > Same `parser_run_id` + different `request_digest` → **`IDEMPOTENCY_CONFLICT` (ER24)**: HTTP 409 at a public boundary, typed error internally. Nothing is overwritten.
  > A different **result payload** under an existing `parser_run_id` (with the same or a different digest) is not a request conflict. It is an integrity failure handled by V32-04: private `IMMUTABLE_PAYLOAD_CONFLICT`, public ER25 `INTERNAL_ERROR` (O2). A genuine SHA-256 collision is handled the same way.
  > ER24 "Mapped ports" becomes `PC05;PC23;PC24`.
  > Adapters may cache extraction work by `(raw_sha256, parser_config_hash)` across variants, but identity and provenance are always per variant: two variants sharing one artifact get two `parser_run_id`s.
- **Breaking:** yes. PC05 failure codes and the ER24 mapping change.
- **Tests:** T-N3-a, T-N3-b, T-N3-c, T-N3-d.

### V32-07 — Extraction lifecycle and the meaning of states (N4, D1) · `REPLACE_WITH_EXTRACTED_PLUS_QA`

- **Original → amended:**
  - The original defined "PARSED = extraction succeeded and PC06 not HOLD" inside ST01. **Replaced:** extraction and QA are separate.
  - `PARSED` becomes a legacy compatibility label only.
  - A WARN outcome without permitted exclusions is treated as HOLD.
  - r2 (O5, C3): adds the non-terminal state `RETRY_EXHAUSTED` and the guarded requeue edge. r1 said "No other edges exist" after `EXTRACTED|FAILED`.
- **Normative text:**
  > **ST01 (V3.2) Extraction:** `QUEUED→RUNNING`; `RUNNING→EXTRACTED|FAILED|RETRY_EXHAUSTED`; `RETRY_EXHAUSTED→QUEUED` **only** by an authorized requeue (V32-03, O5). `EXTRACTED` and `FAILED` are terminal and immutable. `RETRY_EXHAUSTED` is non-terminal and never indexable. No other edges exist.
  > PC05 returns `CanonicalDocument` only for `EXTRACTED`; for `FAILED`, return the corresponding deterministic typed failure. For `QUEUED`, `RUNNING` or `RETRY_EXHAUSTED`, return **ER26 `EXTRACTION_NOT_READY`** with no document (O-11). In `QUEUED`/`RUNNING`, a client may check again later under a bounded policy; in `RETRY_EXHAUSTED`, resolution requires supervised operator requeue and the client must not automatically retry. The last transient attempt's detailed code remains in SC33/private diagnostics and is never substituted for ER26 or ER25. PC06 creates an SC34 `QAAssessment` for that `parser_run_id`. PC05 and PC06 remain separable components.
  > A crash between extraction and QA never re-extracts an `EXTRACTED` result. The next run only creates the missing assessment.
  > **Indexable** (derived, not stored) = `extraction_state=EXTRACTED` AND the effective SC34 for the active QA profile has status `PASS`, or `WARN` where every WARN finding is covered by a `permitted_exclusions` entry. Otherwise the result is treated as HOLD.
  > "Effective" = the highest `assessment_revision` for `(parser_run_id, qa_profile_id, qa_profile_version)`.
  > The V3.1 labels `PARSED` and `HOLD` are derived compatibility views (§3.3), not lifecycle targets.
- **Breaking:** yes. The ST01 state set and the SC06 `status` field change.
- **Tests:** T-D1-a, T-D1-b, T-D1-c, T-D1-d, T25 (via mapping).

**SC34 QAAssessment (introduced by V32-05 and V32-07):**

> **SC34 QAAssessment**`{qa_assessment_id:UUIDv4, parser_run_id:SHA256Hex, qa_profile_id:str, qa_profile_version:str, assessment_revision:int>=1, submission_key:SHA256Hex, status:PASS|WARN|HOLD, findings:Finding[], critical_omissions:str[], assessor_kind:AUTOMATED|HUMAN_REVIEW, assessed_at:RFC3339}`
> Optional fields: `permitted_exclusions?:PermittedExclusion[]`, `reviewer_ref?:ID`, `supersedes_qa_assessment_id?:UUID`, `evidence_ref?:ID`, `evidence_sha256?:SHA256Hex`.
> `PermittedExclusion{finding_code:str, locator?:TypedLocator, reason:NonEmptyStr, excluded_from_index:bool}`.
> Rules (O6):
> - Append-only. `qa_assessment_id` is a UUIDv4 event identity. It is distinct from the logical revision.
> - `assessment_revision` is strictly monotonic and unique per `(parser_run_id, qa_profile_id, qa_profile_version)`: each new record = previous + 1, no gaps and no reuse; concurrent writers are serialized by a unique constraint or lock.
> - `submission_key = SHA256(canonical_json{parser_run_id, qa_profile_id, qa_profile_version, status, findings, permitted_exclusions, assessor_kind, reviewer_ref, evidence_sha256})`, excluding `qa_assessment_id`, `assessed_at` and trace. A resubmission with an existing `submission_key` returns the existing assessment and creates no new revision (idempotent dedup).
> - `assessor_kind=HUMAN_REVIEW` requires `reviewer_ref`, `evidence_ref` and `evidence_sha256`.
> - Only an extraction in `EXTRACTED` can be assessed.
> - QA PASS never equals source approval (PC06 invariant kept).
> - The PC06 output `ParseQA` becomes the payload of SC34.
> - `QA_PROFILE_UNKNOWN` (ER06) is unchanged.

### V32-08 — `INTERNAL_ERROR` (N5) · `ACCEPT_WITH_ERROR_DISCIPLINE`

- **Original → amended:** the original text is kept. Added: an explicit catalog number (proposed ER25), and "known domain errors keep their typed codes".
- **Normative text:**
  > **ER25 INTERNAL / `INTERNAL_ERROR`.** Use only for genuinely unexpected faults, including illegal state transitions, which are programming errors (T25).
  > Public behaviour: HTTP 500 with the DF12 envelope `{code, message, trace_id}`. The message is sanitized: no stack trace, no internal state names, no secrets. Full diagnostics are kept privately under `trace_id`.
  > Source, QA, auth, admission and parser errors are never converted to `INTERNAL_ERROR`.
  > The immutable-payload integrity failure of V32-04 (private diagnostic `IMMUTABLE_PAYLOAD_CONFLICT`) is reported publicly as `INTERNAL_ERROR` (O2).
  > ER25 is not a fallback for recognized extraction lifecycle states or invalid operator commands: they use typed ER26/ER01/ER02 as applicable (O-11/O-12).
  > The historical V3.1 catalog of 44 public codes is preserved. V3.2 r3 proposes **46** (ER25 and ER26 added).
- **Breaking:** no (additive).
- **Tests:** T-N5-a, T-N5-b.

### V32-09 — PC07 error mapping (N6, R2, D2) · `ACCEPT_WITH_ERROR_MAPPING`

- **Original → amended:** the open choice for a FAILED extraction is resolved by D2 (`PARSE_FAILED`). `CRITICAL_CONTENT_LOSS` is restricted to omissions at the chunk stage.
- **Normative text:**
  > PC07 failure codes (V3.2): `INPUT_INVALID; EXTRACTION_NOT_READY; PARSE_FAILED; QUALITY_HOLD; CHUNK_CONFIG_INVALID; SCOPE_DISALLOWED; ADMISSION_UNSIGNED; BUILD_MODE_DENIED; CRITICAL_CONTENT_LOSS` (the admission, scope and mode codes are defined in V32-11).
  > Unknown `parser_run_id` or malformed request → `INPUT_INVALID`.
  > Extraction exists but is not yet `EXTRACTED` (`QUEUED`, `RUNNING`, `RETRY_EXHAUSTED`) → ER26 `EXTRACTION_NOT_READY` (a valid request in an unavailable lifecycle state, **not** malformed input); zero chunks. For `RETRY_EXHAUSTED`, only an authorized requeue can resume extraction, not an automatic PC07 retry (O-11).
  > `extraction_state=FAILED` → `PARSE_FAILED`.
  > Extraction exists but is not indexable (effective QA HOLD, or missing assessment) → `QUALITY_HOLD`; the assessment's findings carry `CRITICAL_CONTENT_LOSS` where material content was lost.
  > `CRITICAL_CONTENT_LOSS` as a PC07 error only for chunk-stage omissions, for example a table note or exception outside the resolved allowlist.
  > Every failure emits zero chunks and creates no artifact.
  > The guard holds for direct port calls and for CLI calls alike.
- **Breaking:** yes. PC07 failure codes change.
- **Tests:** T-R2-a, T-R2-b, T-R2-c, T-R2-d.

### V32-10 — PC05 config vs MIME vs malformed input (N7) · `ACCEPT_WITH_INPUT_INVALID`

- **Original → amended:** the alternative "keep `PARSER_UNSUPPORTED` for both" is rejected. `INPUT_INVALID` is added.
- **Normative text:**
  > PC05 failure codes (V3.2): `INPUT_INVALID; CONFIG_MISMATCH; HASH_MISMATCH; PARSER_UNSUPPORTED; PARSE_FAILED; IDEMPOTENCY_CONFLICT; EXTRACTION_NOT_READY`.
  > Unregistered or unpinned `parser_config_hash` → `CONFIG_MISMATCH` (ER09; ER09 "Mapped ports" adds PC05).
  > Valid request but unsupported MIME/magic → `PARSER_UNSUPPORTED` (ER05).
  > Malformed request → `INPUT_INVALID`.
  > Never fall back silently to another parser or config.
  > No input from this list ever produces an `EXTRACTED` result.
  > `CRITICAL_CONTENT_LOSS` leaves PC05: content loss is a QA finding (SC34), not an extraction error.
- **Breaking:** yes. PC05 failure codes and the ER09 mapping change.
- **Tests:** T-N7-a, T-N7-b, T-N7-c.

### V32-11 — Two-stage admission guard (R4) · `ACCEPT_WITH_TWO_STAGE_GUARD`

- **Original → amended:** added a server-resolved `AdmissionRef` instead of a caller-supplied allowlist, the PC08 repeat gate (M2 only), and the restriction of SANDBOX_DEV to synthetic sources.
- **Normative text:**
  > PC07 `ChunkRequest` (V3.2): `{parser_run_id:SHA256Hex, config_hash, build_mode, admission_ref?:ID, allowlisted_spans?:TypedLocator[]}`.
  > `build_mode=CANDIDATE_BUILD`:
  > - requires `admission_ref`;
  > - the server resolves it to an SC05 `AdmissionDecision` with `decision=APPROVED` and both real signer references, bound to the same `source_variant_id`;
  > - the allowlist and scopes come **only** from that decision; a caller-supplied `allowlisted_spans` → `INPUT_INVALID`;
  > - `admission_ref` missing, or resolving to an unsigned, `PENDING` or otherwise non-APPROVED decision, or to a decision not bound to this `source_variant_id` → `ADMISSION_UNSIGNED` (ER07), zero chunks;
  > - valid signed admission, but the requested blocks, spans or scopes exceed its approved scopes → `SCOPE_DISALLOWED` (ER08), zero chunks.
  >
  > `build_mode=SANDBOX_DEV`:
  > - caller allowlist permitted only when the variant's source has `source_type=SYNTHETIC_FIXTURE`;
  > - otherwise → `BUILD_MODE_DENIED` (ER10; mapping adds PC07, O3), zero chunks;
  > - output is never serve- or eval-eligible.
  >
  > **Code separation (O3):**
  > - `BUILD_MODE_DENIED` = the mode itself, or the sandbox policy, is not allowed for this request.
  > - `ADMISSION_UNSIGNED` = the mode is allowed but signed admission is missing.
  > - `SCOPE_DISALLOWED` = admission is valid but the request exceeds its scope.
  > - A missing signature is never reported as `BUILD_MODE_DENIED`.
  > - The caller cannot assert a privileged mode: the mode is checked against server-side policy, not trusted from the request or a CLI flag.
  >
  > PC08 independently re-checks the signed manifest gate. **PC08 is implemented in M2, not in M1-fix.**
- **Breaking:** yes. The PC07 input shape changes for CANDIDATE_BUILD.
- **Tests:** T-R4-a, T-R4-b, T-R4-c, T-R4-d, T-R4-e. T07 is PARTIAL (PC07 stage only); full T07 waits for PC08 in M2.

### V32-12 — Unicode NFC, versioned through parser config (R5) · `REWRITE_NORMALIZER_FINGERPRINT`

- **Original → amended:** the original bumped `schema_version`. **Corrected:** the normalization version is pinned in `parser_config_hash`, which feeds `parser_run_id`. There is **no** `schema_version` bump solely for normalization.
- **Normative text:**
  > After the raw SHA-256 and magic checks, and before computing `clean_sha256`, `block_id`, chunk identity and any lexical (BM25) tokenization, block text is normalized to Unicode **NFC**.
  > `parser_config_hash` includes `text_normalization{form:"NFC", normalizer_version, unicode_version}`. Changing any of these yields a new `parser_config_hash` and therefore a new `parser_run_id`.
  > Raw artifacts and physical locators (page, bbox, element path) are never modified.
  > Derived synthetic hashes produced before V3.2 are rebuilt under the new versioned config. They are not migrated in place.
- **Breaking:** yes for derived hash values (one-time rebuild). Not breaking for the schema shape.
- **Tests:** T-R5-a, T-R5-b, T-R5-c.

---

## 2. Items that are not new contract IDs but are mandatory before PR #1 merges

| Item | Rule (from CROSS-02 / CROSS-03) | Tests |
|---|---|---|
| R3 (CROSS-02) | A PDF region with table-like structure that the parser cannot verify (no ruled grid, or note markers in paragraphs) gets a CRITICAL finding `UNVERIFIED_TABLE_STRUCTURE` with reason and locator. The SC34 status is HOLD (PC07 then returns `QUALITY_HOLD`). This is a PC06 rule under the existing ER06; no new schema number. No promise of zero false negatives; FP and FN rates are measured on labelled synthetic fixtures (D4). | T-R3-a, T-R3-b, T-R3-c |
| R6 (CROSS-03) | Code PASS and normative coverage are reported separately. T06 and T36 stay **coverage PARTIAL** until an expected cell/header/bbox JSON and a multipage fixture of about 31 rows are diffed on both OSes. Never report a blanket FULL. | T-R6-a, T-R6-b |

---

## 3. V3.1 → V3.2 change tables

### 3.1 Schemas and fields

| Item | V3.1 | V3.2 | Breaking | Migration requirement |
|---|---|---|---|---|
| SC03 | `source_variant_id:UUID` | unchanged (canonical) | no | — |
| PC03 output | `SourceVariant{variant_id,…,provenance}` | `SourceVariant{source_variant_id,…,provenance_note?}` | **yes** (DTO rename) | Readers accept both names during transition; writers emit the canonical name. |
| `variant_id` in PC02/04/05/12/13/23, SC05/06/10/16/17/30 | own field | alias = FK to `source_variant_id` | no (value) | New DB columns named `source_variant_id`. |
| SC06 meaning | ParserRun (one run) | logical extraction result | **yes** | — |
| SC06 `parser_run_id` | `UUID` | `SHA256Hex` (V32-02 formula) | **yes** | Recompute; no in-place conversion. |
| SC06 `variant_id` | `UUID` | alias of `source_variant_id` | no | — |
| SC06 `status:ParserState` | `PARSED\|FAILED\|HOLD`… | `extraction_state: QUEUED\|RUNNING\|EXTRACTED\|FAILED\|RETRY_EXHAUSTED` | **yes** | Map legacy values per §3.3. |
| SC06 new fields | — | `raw_sha256` (must equal SC02 `sha256`, else `HASH_MISMATCH`), `request_digest` | **yes** (required) | Derived from artifact and request (O7). |
| SC07 `parser_run_id` | `UUID` | `SHA256Hex` | **yes** | Rebuild blocks. |
| SC07 `block_id` rule | stable "under run" | stable across rebuilds (V32-04) | **yes** (values) | Rebuild blocks. |
| SC07 `text` | as extracted | NFC (V32-12) | **yes** (values) | Rebuild. |
| SC08 `parser_run_id` | `UUID` | `SHA256Hex` | **yes** | Rebuild chunk sets. |
| SC09 `chunk_id` | lineage formula | same formula, NFC text, new config hash | values only | Rebuild. |
| SC32 | ConflictPairOutcome | unchanged | no | — |
| SC33 | — | ParserAttempt (new) with execution batch fields `execution_batch_id`, `batch_no`, `batch_state`, `requeue_ref?` | no | New table/store. |
| SC34 | — | QAAssessment (new); absorbs `ParseQA`; `submission_key`, `evidence_sha256?`, strict revision | **yes** for PC06 output | PC06 output becomes SC34. |
| PC05 output | `CanonicalDocument{parser_run_id:UUID,…}` | `parser_run_id:SHA256Hex`; document only for EXTRACTED | **yes** | — |
| PC06 output | `ParseQA{status,…}` | SC34 `QAAssessment` | **yes** | Wrap `ParseQA` fields. |
| PC07 input | `ChunkRequest{parser_run_id,config_hash,allowlisted_spans,build_mode}` | `{parser_run_id:SHA256Hex, config_hash, build_mode, admission_ref?, allowlisted_spans?}` | **yes** | Callers in CANDIDATE_BUILD stop sending spans. |
| `parser_config_hash` contents | parser options | options + `text_normalization{…}` | **yes** (values) | Rebuild all derived data. |

### 3.2 Error codes

| Code | V3.1 mapping | V3.2 mapping | Breaking |
|---|---|---|---|
| `IDEMPOTENCY_CONFLICT` (ER24) | PC23–PC24 | **PC05**, PC23, PC24; only for a different `request_digest` under the same key, never for payload corruption (O2) | yes (PC05 adds a code) |
| `CONFIG_MISMATCH` (ER09) | PC07–PC14 | **PC05**, PC07–PC14 | yes (PC05 code changes for unknown config) |
| `PARSER_UNSUPPORTED` (ER05) | PC05 (MIME *and*, in M1 code, unknown config) | PC05 MIME/magic only | yes |
| `INPUT_INVALID` (ER01) | PC01 | **PC05, PC07** for malformed/unknown requests; requeue into wrong lifecycle state or malformed requeue command (O-12) | yes |
| `PARSE_FAILED` (ER05) | PC05 | PC05, **PC07** (FAILED extraction) | yes |
| `QUALITY_HOLD` (ER06) | PC05–PC07 (never emitted in M1 code) | **PC07** for non-indexable extraction | yes |
| `CRITICAL_CONTENT_LOSS` (ER06) | PC05–PC07 error | PC07 chunk-stage error only; otherwise a SC34 finding | yes |
| `ADMISSION_UNSIGNED` (ER07) | PC04/PC08 | **PC07** added (missing/unsigned/unbound admission) | yes |
| `SCOPE_DISALLOWED` (ER08) | PC04/PC11/PC14 (+PC07 in V3.1 port row) | PC07: request exceeds the scope of a valid admission (O3) | no (clarified) |
| `BUILD_MODE_DENIED` (ER10) | PC01/PC08/PC11 | **PC07** added for a prohibited mode or sandbox policy (O3) | yes |
| `INTERNAL_ERROR` | — | **ER25 new** (O4); includes private `IMMUTABLE_PAYLOAD_CONFLICT` incidents (O2); never used for known not-ready states | no (additive) |
| `EXTRACTION_NOT_READY` | — | **ER26 new** (O-11): PC05 and PC07 on `QUEUED`, `RUNNING`, `RETRY_EXHAUSTED`; internal typed error / HTTP 409 at a later exposed boundary; no document/chunks, no automatic requeue. Private or authorized state may distinguish WAIT versus OPERATOR_REQUEUE_REQUIRED without exposing raw provider details. | no (additive; port mapping change) |
| `AUTH_DENIED` (ER02) | PC01/02/04 | Authorized requeue operator required: unauthorized command → `AUTH_DENIED`, not `INPUT_INVALID` (O-12); verify permissions before revealing state | no (clarified) |

### 3.3 States (ST01 compatibility mapping)

| V3.1 ST01 | V3.2 extraction state | V3.2 SC34 effective status | Notes |
|---|---|---|---|
| `QUEUED` | `QUEUED` | — | |
| `RUNNING` | `RUNNING` (attempts may repeat within a batch, SC33) | — | A transient attempt failure stays RUNNING. |
| (no V3.1 state; V3.1 view: `FAILED`, retryable only by authorized requeue) | `RETRY_EXHAUSTED` | — (not indexable) | The batch is `FAILED`; the logical extraction is not. `→QUEUED` only by supervised requeue (O5). |
| `PARSED` | `EXTRACTED` | `PASS`, or `WARN` + permitted exclusions | Derived label "indexable". |
| `HOLD` | `EXTRACTED` | `HOLD`, or `WARN` without exclusions, or no assessment | HOLD is a QA outcome, not a parser state. |
| `FAILED` | `FAILED` | — (no assessment) | Deterministic failure only; terminal; not requeueable (needs a new fingerprint). |
| (edge) `RUNNING→PARSED` blocked by a critical omission | n/a | SC34 HOLD | T25 asserts "not indexable". |
| (edge) `HOLD→PARSED` | **does not exist** | new SC34 revision with evidence | D1. |

### 3.4 Migration summary

- **No production data exists.** All data is synthetic and in-memory; Neon is not provisioned. Migration therefore means **rebuilding derived records under the V3.2 config**, not converting them.
- Raw artifacts and SHA values are unchanged.
- Expected hashes in fixtures and tests are regenerated once (M1-fix plan step 1), then pinned by the cross-OS manifest (D5).
- The first Postgres migration (later) creates V3.2 shapes directly:
  - `source_variant_id` columns;
  - `parser_run_id CHAR(64)`;
  - SC33 and SC34 tables;
  - unique constraints implementing V32-04 and V32-06.

---

## 4. Crosswalk: proposals ↔ decisions ↔ tests

| Test ID | Assertion | V32 | N / R / D |
|---|---|---|---|
| T-N1-a | Legacy `variant_id` and canonical `source_variant_id` carry the same UUID end to end (ParserRun, Chunk, SourceScope). | 01 | N1 |
| T-N1-b | Serialization emits `source_variant_id`; deserialization accepts both; two different values are rejected. | 01 | N1 |
| T-R1-a | Two independent containers produce byte-identical serialized `CanonicalDocument`, all `Chunk` records and `ChunkSet`. | 02, 04 | R1 |
| T-R1-b | `cross-os-compare`: the derived manifest from Ubuntu equals the one from Windows. | 02, 04, 12 | R1, D5 |
| T-R1-c | A change of `parser_version` or `parser_config_hash` (including normalization) yields a new `parser_run_id`; the old record is retained. | 02 | R1, N2 |
| T-R1-d | Persisting an existing `block_id`, `chunk_id` or `parser_run_id` with a different payload is rejected; the stored record is unchanged; a private `IMMUTABLE_PAYLOAD_CONFLICT` incident is recorded; the public result is redacted ER25 `INTERNAL_ERROR` with `trace_id` and no content. **Not ER24.** | 02, 04, 08 | R1, O2 |
| T-O7-a | SC06 `raw_sha256` differing from SC02 (tampered bytes) → `HASH_MISMATCH`; no extraction is created. | 02 | O7 |
| T-N2-a | A content-changing remediation gives a new `parser_run_id`; the old HOLD extraction and its assessments remain. | 02, 05 | N2-HOLD |
| T-R7-a | Transient fault on attempt 1, success on attempt 2: same `parser_run_id` and batch, different `execution_attempt_id`, one result. | 03 | R7 |
| T-R7-b | A corrupt PDF gets exactly 1 attempt (DETERMINISTIC), the extraction is `FAILED` and requeue is rejected; wrong MIME or unknown config gets 0 attempts; QA HOLD is never retried. | 03 | R7, O5 |
| T-R7-c | After `max_attempts` transient failures the **batch** is `FAILED` and the extraction is `RETRY_EXHAUSTED` (not `FAILED`); backoff is bounded; no automatic requeue. | 03, 07 | R7, O5 |
| T-O5-a | Supervised requeue after an outage: new batch (`batch_no+1`, new `execution_batch_id`, `requeue_ref` set), **same** `parser_run_id`, new attempts; success **without** a parser-version or config change; exactly one result; the old FAILED batch is retained. | 03, 07 | O5 |
| T-O5-b | Requeue in `EXTRACTED`, `FAILED` (deterministic), `QUEUED` or `RUNNING` is rejected as `INPUT_INVALID`; absent/malformed `requeue_ref` rejected as `INPUT_INVALID`. No state changes or completed-result overwrite. | 03, 07 | O5, O-12 |
| T-N3-a | Repeated and concurrent identical requests produce one logical extraction. | 06 | N3, D3 |
| T-N3-b | Same `parser_run_id` with a different `request_digest` → `IDEMPOTENCY_CONFLICT` (409), nothing overwritten. | 06 | D3, O7 |
| T-N3-c | Trace, attempt or timestamp changes do not change `request_digest`; the digest is identical on both OSes. | 06 | D3, O7 |
| T-N3-d | Two variants sharing one artifact → two `parser_run_id`s with separate provenance. | 01, 06 | N1, N3 |
| T-D1-a | Extraction transitions: only `QUEUED→RUNNING→EXTRACTED\|FAILED`, `RUNNING→RETRY_EXHAUSTED` and `RETRY_EXHAUSTED→QUEUED` (the last only via authorized requeue); terminals are immutable; no `HOLD→PARSED` anywhere. | 03, 07 | D1, O5, T25 |
| T-D1-b | A QA-only re-review creates SC34 revision n+1 with a new UUIDv4 `qa_assessment_id`; the extraction record is byte-identical; `parser_run_id` is unchanged. | 05, 07 | D1, N2-HOLD, O6 |
| T-D1-c | Without an effective PASS/WARN-with-exclusions assessment, nothing is indexable and PC07 returns `QUALITY_HOLD`. WARN without exclusions is treated as HOLD. | 05, 07, 09 | D1, N4 |
| T-D1-d | A crash between extraction and QA: the next run adds the assessment and never re-extracts. | 07 | N4 |
| T-O6-a | The same `submission_key` submitted twice (also concurrently) → one assessment; `assessment_revision` strictly increasing, unique, no gaps; a HUMAN_REVIEW without `reviewer_ref`/`evidence_sha256` is rejected. | 05, 07 | O6 |
| T-N5-a | Unexpected exception → ER25 `INTERNAL_ERROR`, sanitized envelope with `trace_id`, no stack or state names. | 08 | N5, O4 |
| T-N5-b | Typed domain errors keep their own codes and are never masked as `INTERNAL_ERROR`; the 44 V3.1 codes are unchanged and V3.2 r3 proposes **46** (ER25, ER26). | 08 | N5, O4, O-11 |
| T-R2-a | PC07 on a FAILED extraction → `PARSE_FAILED`, 0 chunks. | 09 | D2 |
| T-R2-b | PC07 on a QA-HOLD extraction (missing note / missing header / missing list) → `QUALITY_HOLD`, 0 chunks; findings include `CRITICAL_CONTENT_LOSS` where applicable. | 09 | R2, D2, T06, T32 |
| T-R2-c | PC07 malformed request/unknown `parser_run_id` → `INPUT_INVALID`; existing extraction `QUEUED`/`RUNNING`/`RETRY_EXHAUSTED` → **ER26 `EXTRACTION_NOT_READY`**; all return zero chunks. | 09 | N6, O5, O-11 |
| T-R2-d | A table note outside the resolved allowlist → `CRITICAL_CONTENT_LOSS` (chunk stage), 0 chunks. | 09 | T36 |
| T-O11-a | PC05 replay of existing logical parse in `QUEUED`/`RUNNING` → ER26; in `RETRY_EXHAUSTED` → ER26 with operator-only requeue policy, never last-attempt provider code or ER25; no duplicate parse/document created. | 03, 06, 07, 10 | O-11 |
| T-O11-b | ER26 is typed, sanitized and mapped for PC05/PC07 (HTTP 409 if exposed); ER25 remains reserved for unexpected faults and immutable corruption. No automatic retry of `RETRY_EXHAUSTED`. | 07, 08, 09, 10 | O-11 |
| T-O12-a | Unauthorized requeue returns `AUTH_DENIED` even if the extraction state would otherwise be invalid, and reveals no state; authorized wrong-state or malformed requeue returns `INPUT_INVALID`. All leave state unchanged. | 03, 07 | O-12 |
| T-N7-a / b / c | PC05: unknown config → `CONFIG_MISMATCH`; unsupported MIME/magic → `PARSER_UNSUPPORTED`; malformed → `INPUT_INVALID`; never EXTRACTED; no fallback parser. | 10 | N7 |
| T-R4-a | Direct PC07 `CANDIDATE_BUILD` without `admission_ref` → `ADMISSION_UNSIGNED`, 0 chunks. | 11 | R4, O3 |
| T-R4-b | Unsigned, PENDING, or not bound to this variant admission → `ADMISSION_UNSIGNED`. | 11 | R4, O3 |
| T-R4-c | `CANDIDATE_BUILD` with caller `allowlisted_spans` → `INPUT_INVALID`. | 11 | R4 |
| T-R4-d | `SANDBOX_DEV` on a non-synthetic source → `BUILD_MODE_DENIED`; no CLI flag escalates the mode. | 11 | R4, O3 |
| T-R4-e | Valid signed admission, but requested spans/scopes exceed the approved scope → `SCOPE_DISALLOWED`, 0 chunks. | 11 | O3 |
| T-R5-a | Two otherwise equivalent synthetic Vietnamese NFC/NFD raw artifacts are separately registered with immutable provenance. Their original bytes and `raw_sha256` differ, but their normalized `text_nfc`, derived clean text and `clean_sha256` match. Because raw SHA and variant identity are in `parser_run_id`, the corresponding `parser_run_id`, lineage-dependent `block_id` and `chunk_id` are **different**, not equal. Re-running the *same* artifact/config on two platforms must produce identical derived IDs and payloads (T-R1-a/b). | 12 | R5 |
| T-R5-b | Changing `text_normalization.normalizer_version` changes `parser_config_hash` and `parser_run_id`; `schema_version` is unchanged. | 12 | R5 |
| T-R5-c | The normalized-content/`clean_sha256` equivalence for NFC versus NFD holds on both Windows and Ubuntu; within each raw artifact/config, the deterministic lineage IDs and complete payload are identical across OSes (T-R1-b). No assertion equates IDs across distinct raw artifacts. | 12 | R5, D5 |
| T-R3-a | Unruled table with Undergraduate/GPA group and note `(1)` → `UNVERIFIED_TABLE_STRUCTURE` with locator, SC34 HOLD, 0 chunks. | — | R3, D4 |
| T-R3-b | All current ruled-table fixtures still PASS (regression). | — | R3 |
| T-R3-c | Labelled synthetic set: the FP/FN rates are reported in `reports/r3_table_detection.json`; a false positive on an ordinary paragraph is logged, not failed. | — | D4 |
| T-R6-a | Expected cell/header/bbox JSON (±0.5pt) is diffed for t06 and t36 on both OSes. | — | R6 |
| T-R6-b | A multipage fixture of about 31 rows with a repeated header and a page-2 note; the report shows code PASS and coverage FULL/PARTIAL separately. | — | R6 |

**Coverage check:**
- Each of V32-01 to V32-12 has at least 2 tests.
- Each of R1 to R7 has at least 2 tests.
- Each of D1 to D5 is referenced at least once: D1 → T-D1-*; D2 → T-R2-*; D3 → T-N3-*; D4 → T-R3-c; D5 → T-R1-b.
  - O2 → T-R1-d; O3 → T-R4-a/b/d/e; O4 → T-N5-a/b; O5 → T-R7-b/c, T-O5-a/b, T-D1-a, T-R2-c; O6 → T-D1-b, T-O6-a; O7 → T-O7-a, T-N3-b/c; O-11 → T-O11-a/b and T-R2-c; O-12 → T-O12-a and T-O5-b.
  - The contract adds the O-11/O-12 test precisions, including T-O11-a/b and T-O12-a. These require an exactly scoped docs-only update to `M1_FIX_PLAN.md` before implementation; source code is unchanged.

---

## 5. Alignment with `docs/review/M1_FIX_PLAN.md` (@ `f6ec618`)

The plan at `f6ec618` already applies the six r1 deltas (plan §2.1) and O2–O7 (plan §1–§3). This r2 resolves the plan's redline list C1–C11 (plan §4). After r2, the plan's steps 1–12 and its test table agree with this contract on: SC33 (incl. batch fields), SC34 (incl. `submission_key`, `evidence_sha256`, strict revision), ST01 V3.2 (incl. `RETRY_EXHAUSTED`), SC06 (`raw_sha256` checked against SC02, `request_digest`), ER24 vs ER25, and the PC07 code separation.

O-11/O-12 decisions resolve the two former precision deltas from O5. The plan at `f6ec618` predates these decisions and is **not** edited in this reviewed r3 file. It must be aligned in a separate docs-only change before M1-fix code; **this proposed contract is not effective until owner signoff.**

| Plan location | Plan text | Contract rule | Effect |
|---|---|---|---|
| Step 6, test T-R2-c | PC07: "run không tồn tại hoặc request sai → `INPUT_INVALID`" | Keep that for malformed/unknown requests; for existing `QUEUED`/`RUNNING`/`RETRY_EXHAUSTED` extraction, use ER26 `EXTRACTION_NOT_READY`. | Update T-R2-c and add T-O11-a/b to plan before code. O-11 technical decision made, pending owner signoff. |
| Step 3, test T-O5-b | "Requeue một extraction `EXTRACTED` hoặc `FAILED` … bị từ chối" (no code) | Authorized wrong-state/malformed requeue → `INPUT_INVALID`; unauthorized requeue → `AUTH_DENIED` (check permission first). Also covers `QUEUED`/`RUNNING`. | Update T-O5-b and add T-O12-a to plan before code. O-12 technical decision made, pending owner signoff. |

---

## 6. Owner decision status

All rows: **decided technically, pending owner signoff**. Nothing here is effective.

| # | Point | Status | Where applied |
|---|---|---|---|
| O-1 | Sign V32-01 to V32-12 as amended here | `TECHNICAL_APPROVAL_CONDITIONAL_NOT_EFFECTIVE` (O1). Effective = NO for all 12. Full-text review and versioned owner signoff still required. | whole document |
| O-2 | Same ID, different payload (extraction, block, chunk, chunk set) | Decided (O2, D551): private `IMMUTABLE_PAYLOAD_CONFLICT` + redacted ER25 `INTERNAL_ERROR`; not ER24. Pending signoff. | V32-02, V32-04, V32-06, V32-08, §3.2, T-R1-d |
| O-3 | PC07 mode / admission / scope codes | Decided (O3): `BUILD_MODE_DENIED` (ER10, +PC07) for prohibited mode or sandbox policy; `ADMISSION_UNSIGNED` for missing signed admission; `SCOPE_DISALLOWED` for scope excess. Pending signoff. | V32-09, V32-11, §3.2, T-R4-a…e |
| O-4 | Number of `INTERNAL_ERROR` | Decided (O4): ER25; 44 V3.1 codes preserved. Pending signoff. | §0, V32-08, §3.2, T-N5-a/b |
| O-5 | Transient retry exhaustion | Decided (O5): batch `FAILED`, extraction `RETRY_EXHAUSTED`, supervised requeue with the same `parser_run_id` and new batch/attempts; no version/config change required; deterministic faults not requeueable. The r1 proposal (permanent ban) is rejected. Pending signoff. | §0, V32-03, V32-07, §3.1, §3.3, T-R7-b/c, T-O5-a/b, T-D1-a |
| O-6 | `qa_assessment_id` | Decided (O6): UUIDv4 event identity + strict revision + `submission_key` dedup + `evidence_sha256`. Pending signoff. | SC34, §3.1, T-D1-b, T-O6-a |
| O-7 | SC06 `raw_sha256`, `request_digest` | Decided (O7): required; `raw_sha256` checked against SC02 (`HASH_MISMATCH`); semantic digest. Pending signoff. | V32-02, V32-06, §3.1, T-O7-a, T-N3-b/c |
| O-8 | Docs-only plan update | Done: `M1_FIX_PLAN.md` @ `f6ec618` (O8). | §5 |
| O-9 | Independent GitHub verification | `BLOCKED_GITHUB_APP_SCOPE` (O9): the ChatGPT GitHub App has no access to `Revlis15/scholarship-adaptive-rag`. Owner must grant access or upload this file. No claim of independent verification is made. | header, CROSS-04 |
| O-10 | C1–C11 docs-only redline | Done in this r2 (O10_C1_C11, D552). | §0–§6 |
| O-11 | Codes for an extraction that is not yet `EXTRACTED` (`QUEUED`/`RUNNING`/`RETRY_EXHAUSTED`) | **Technically decided (pending owner signoff):** add ER26 `EXTRACTION_NOT_READY` for PC05/PC07 on an existing but unfinished extraction. `INPUT_INVALID` remains for malformed/unknown input. Do not use last transient attempt code or ER25. `RETRY_EXHAUSTED` requires supervised requeue (no automatic retry). | §0, V32-06/07/08/09/10, §3.2, T-O11-a/b, T-R2-c |
| O-12 | Error code for a rejected requeue (`EXTRACTED`, `FAILED`, `QUEUED` or `RUNNING`) | **Technically decided (pending owner signoff):** `INPUT_INVALID` for an authorized command in a disallowed state or malformed `requeue_ref`; `AUTH_DENIED` for unauthorized operator, evaluated before disclosing the extraction state; never mutate extraction or batch. | V32-03, §3.2, T-O5-b, T-O12-a |

Not authorized by this document: product-code changes, edits to V3.1 tabs, merging PR #1, starting M1-fix, M2, deployment, or any corpus, Gold or qrel change.

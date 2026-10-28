# V3.2 amended contract (redline) — PROPOSAL, NOT IN EFFECT

| Field | Value |
|---|---|
| Status | **PROPOSED_NOT_EFFECTIVE**. Owner signoff: **NO** (all 12 rows `PENDING_OWNER_SIGNOFF`). |
| Supersedes | Nothing. V3.1 tabs 67–71 (`V3.1-P0-GATE-A-20261022`) remain the only normative text until the owner signs this amendment (DF17, PROCESS-01). |
| Inputs | Original proposal `docs/review/V3_2_CHANGE_PROPOSAL.md` @ `9bc3c4f`. Mandatory redlines from tab `V32_SOURCE_RECONCILIATION_20261028` (Decision Log D550). Owner decisions N1–N7, N2-HOLD, R1–R7, D1–D5 from tab `V32_TECH_DECISIONS_20261028`. Imported rows from tab `V32_PROPOSAL_REVIEW_20261028`. All read on 2026-10-28. |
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
| ST01 | `ParserRun: QUEUED→RUNNING→PARSED\|FAILED\|HOLD` | **`Extraction: QUEUED→RUNNING→EXTRACTED\|FAILED`** (§1 V32-07). The V3.1 row is kept as history with the compatibility mapping in §3.3. |
| ER25 | — | **`INTERNAL_ERROR`** (new; the number is a proposal, see O-4). |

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
- **Breaking:** **yes.** Type change in SC06, SC07, SC08, PC05, PC06 and PC07; new required fields.
- **Tests:** T-R1-a, T-R1-b, T-R1-c, T-N2-a.

### V32-03 — `ParserAttempt` = **SC33** (N2, N3, R7) · `REWRITE_SCHEMA_NUMBER_CONFLICT`

- **Original → amended:**
  - Schema number: SC32 → **SC33**.
  - `attempt_id` → `execution_attempt_id`.
  - Added: backoff, an explicit list of non-retryable errors, and the rule that a logical extraction is not FAILED on every transient attempt failure.
- **Normative text:**
  > **SC33 ParserAttempt**`{execution_attempt_id:UUIDv4, parser_run_id:SHA256Hex, attempt_no:int>=1, attempt_state:AttemptState, started_at:RFC3339, finished_at?:RFC3339, error_code?:ErrorCode, error_class?:TRANSIENT|DETERMINISTIC}`. Append-only. N attempts belong to 1 logical extraction.
  > `AttemptState = RUNNING | SUCCEEDED | FAILED_TRANSIENT | FAILED_DETERMINISTIC`.
  > Retry is owned by the extraction worker (ER05). Only `TRANSIENT` failures (I/O, provider, timeout) are retried, with bounded exponential backoff, up to `max_attempts`. These settings are runtime policy, not part of `parser_config_hash`, because they do not change derived output.
  > Never retried: corrupted bytes (`PARSE_FAILED`), unsupported MIME/magic (`PARSER_UNSUPPORTED`), unknown config (`CONFIG_MISMATCH`), any QA HOLD.
  > A transient attempt failure leaves the logical extraction in `RUNNING`. The extraction becomes `FAILED` only on a deterministic failure or when `max_attempts` is exhausted.
  > A successful attempt never overwrites an existing EXTRACTED result (V32-04, V32-06).
- **Breaking:** no. This is a new schema.
- **Tests:** T-R7-a, T-R7-b, T-R7-c.

### V32-04 — Stable `block_id` and immutable collision rule (N2, R1) · `ACCEPT_WITH_COLLISION_GUARD`

- **Original → amended:** added the rule "same ID with different payload = integrity error, never upsert-rewrite", and the requirement that equality is checked on full records.
- **Normative text:**
  > `block_id = SHA256(canonical_json({schema_version, parser_run_id, ordinal, kind, text_nfc, locator, table_context?, table_geometry?}))`. It is stable **across rebuilds**, not only "under run". The V3.1 SC07 phrase is replaced.
  > `chunk_id` (SC09) keeps its V3.1 lineage formula, with the text taken after NFC (V32-12).
  > Identity implies content: the same `block_id` or `chunk_id` must imply a byte-identical full record, including `block_ids`, `locator_refs` and `header_context`.
  > Persisting an existing ID with a different payload is an **integrity error**. The write is rejected, never upserted, and logged as an incident. (Error code for the block/chunk level: O-2.)
- **Breaking:** yes for `block_id` values, because every derived `block_id` changes once. `chunk_id` values change only through the V32-12 normalization version.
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
  > Same `parser_run_id` + same `request_digest` → return the existing logical result (no new extraction). This also holds for concurrent requests, which require an atomic lock or unique constraint.
  > Same `parser_run_id` + different `request_digest`, or a different immutable result payload → **`IDEMPOTENCY_CONFLICT` (ER24)**: HTTP 409 at a public boundary, typed error internally. Nothing is overwritten. A genuine SHA-256 collision is handled as an integrity incident.
  > ER24 "Mapped ports" becomes `PC05;PC23;PC24`.
  > Adapters may cache extraction work by `(raw_sha256, parser_config_hash)` across variants, but identity and provenance are always per variant: two variants sharing one artifact get two `parser_run_id`s.
- **Breaking:** yes. PC05 failure codes and the ER24 mapping change.
- **Tests:** T-N3-a, T-N3-b, T-N3-c, T-N3-d.

### V32-07 — Extraction lifecycle and the meaning of states (N4, D1) · `REPLACE_WITH_EXTRACTED_PLUS_QA`

- **Original → amended:**
  - The original defined "PARSED = extraction succeeded and PC06 not HOLD" inside ST01. **Replaced:** extraction and QA are separate.
  - `PARSED` becomes a legacy compatibility label only.
  - A WARN outcome without permitted exclusions is treated as HOLD.
- **Normative text:**
  > **ST01 (V3.2) Extraction:** `QUEUED→RUNNING→EXTRACTED|FAILED`. `EXTRACTED` and `FAILED` are terminal and immutable. No other edges exist.
  > PC05 ends at `EXTRACTED` (or `FAILED`) and returns `CanonicalDocument`. PC06 creates an SC34 `QAAssessment` for that `parser_run_id`. PC05 and PC06 remain separable components.
  > A crash between extraction and QA never re-extracts an `EXTRACTED` result. The next run only creates the missing assessment.
  > **Indexable** (derived, not stored) = `extraction_state=EXTRACTED` AND the effective SC34 for the active QA profile has status `PASS`, or `WARN` where every WARN finding is covered by a `permitted_exclusions` entry. Otherwise the result is treated as HOLD.
  > "Effective" = the highest `assessment_revision` for `(parser_run_id, qa_profile_id, qa_profile_version)`.
  > The V3.1 labels `PARSED` and `HOLD` are derived compatibility views (§3.3), not lifecycle targets.
- **Breaking:** yes. The ST01 state set and the SC06 `status` field change.
- **Tests:** T-D1-a, T-D1-b, T-D1-c, T-D1-d, T25 (via mapping).

**SC34 QAAssessment (introduced by V32-05 and V32-07):**

> **SC34 QAAssessment**`{qa_assessment_id:UUIDv4, parser_run_id:SHA256Hex, qa_profile_id:str, qa_profile_version:str, assessment_revision:int>=1, status:PASS|WARN|HOLD, findings:Finding[], critical_omissions:str[], assessor_kind:AUTOMATED|HUMAN_REVIEW, assessed_at:RFC3339}`
> Optional fields: `permitted_exclusions?:PermittedExclusion[]`, `reviewer_ref?:ID`, `supersedes_qa_assessment_id?:UUID`, `evidence_ref?:ID`.
> `PermittedExclusion{finding_code:str, locator?:TypedLocator, reason:NonEmptyStr, excluded_from_index:bool}`.
> Rules:
> - Append-only.
> - A revision > 1 with `assessor_kind=HUMAN_REVIEW` requires `reviewer_ref` and `evidence_ref`.
> - QA PASS never equals source approval (PC06 invariant kept).
> - The PC06 output `ParseQA` becomes the payload of SC34.
> - `QA_PROFILE_UNKNOWN` (ER06) is unchanged.

### V32-08 — `INTERNAL_ERROR` (N5) · `ACCEPT_WITH_ERROR_DISCIPLINE`

- **Original → amended:** the original text is kept. Added: an explicit catalog number (proposed ER25), and "known domain errors keep their typed codes".
- **Normative text:**
  > **ER25 INTERNAL / `INTERNAL_ERROR`.** Use only for genuinely unexpected faults, including illegal state transitions, which are programming errors (T25).
  > Public behaviour: HTTP 500 with the DF12 envelope `{code, message, trace_id}`. The message is sanitized: no stack trace, no internal state names, no secrets. Full diagnostics are kept privately under `trace_id`.
  > Source, QA, auth, admission and parser errors are never converted to `INTERNAL_ERROR`.
  > The historical V3.1 catalog of 44 public codes is preserved. V3.2 has 45.
- **Breaking:** no (additive).
- **Tests:** T-N5-a, T-N5-b.

### V32-09 — PC07 error mapping (N6, R2, D2) · `ACCEPT_WITH_ERROR_MAPPING`

- **Original → amended:** the open choice for a FAILED extraction is resolved by D2 (`PARSE_FAILED`). `CRITICAL_CONTENT_LOSS` is restricted to omissions at the chunk stage.
- **Normative text:**
  > PC07 failure codes (V3.2): `INPUT_INVALID; PARSE_FAILED; QUALITY_HOLD; CHUNK_CONFIG_INVALID; SCOPE_DISALLOWED; ADMISSION_UNSIGNED; CRITICAL_CONTENT_LOSS`.
  > Unknown `parser_run_id` or malformed request → `INPUT_INVALID`.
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
  > PC05 failure codes (V3.2): `INPUT_INVALID; CONFIG_MISMATCH; HASH_MISMATCH; PARSER_UNSUPPORTED; PARSE_FAILED; IDEMPOTENCY_CONFLICT`.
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
  > - missing, unsigned or mismatched admission → `ADMISSION_UNSIGNED`, zero chunks.
  >
  > `build_mode=SANDBOX_DEV`:
  > - caller allowlist permitted only when the variant's source has `source_type=SYNTHETIC_FIXTURE`;
  > - otherwise → `BUILD_MODE_DENIED` (ER10; mapping adds PC07, see O-3);
  > - output is never serve- or eval-eligible.
  >
  > PC08 independently re-checks the signed manifest gate. **PC08 is implemented in M2, not in M1-fix.** No CLI flag can escalate the mode.
- **Breaking:** yes. The PC07 input shape changes for CANDIDATE_BUILD.
- **Tests:** T-R4-a, T-R4-b, T-R4-c, T-R4-d. T07 is PARTIAL (PC07 stage only); full T07 waits for PC08 in M2.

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
| SC06 `status:ParserState` | `PARSED\|FAILED\|HOLD`… | `extraction_state: QUEUED\|RUNNING\|EXTRACTED\|FAILED` | **yes** | Map legacy values per §3.3. |
| SC06 new fields | — | `raw_sha256`, `request_digest` | **yes** (required) | Derived from artifact and request. |
| SC07 `parser_run_id` | `UUID` | `SHA256Hex` | **yes** | Rebuild blocks. |
| SC07 `block_id` rule | stable "under run" | stable across rebuilds (V32-04) | **yes** (values) | Rebuild blocks. |
| SC07 `text` | as extracted | NFC (V32-12) | **yes** (values) | Rebuild. |
| SC08 `parser_run_id` | `UUID` | `SHA256Hex` | **yes** | Rebuild chunk sets. |
| SC09 `chunk_id` | lineage formula | same formula, NFC text, new config hash | values only | Rebuild. |
| SC32 | ConflictPairOutcome | unchanged | no | — |
| SC33 | — | ParserAttempt (new) | no | New table/store. |
| SC34 | — | QAAssessment (new); absorbs `ParseQA` | **yes** for PC06 output | PC06 output becomes SC34. |
| PC05 output | `CanonicalDocument{parser_run_id:UUID,…}` | `parser_run_id:SHA256Hex`; ends at EXTRACTED | **yes** | — |
| PC06 output | `ParseQA{status,…}` | SC34 `QAAssessment` | **yes** | Wrap `ParseQA` fields. |
| PC07 input | `ChunkRequest{parser_run_id,config_hash,allowlisted_spans,build_mode}` | `{parser_run_id:SHA256Hex, config_hash, build_mode, admission_ref?, allowlisted_spans?}` | **yes** | Callers in CANDIDATE_BUILD stop sending spans. |
| `parser_config_hash` contents | parser options | options + `text_normalization{…}` | **yes** (values) | Rebuild all derived data. |

### 3.2 Error codes

| Code | V3.1 mapping | V3.2 mapping | Breaking |
|---|---|---|---|
| `IDEMPOTENCY_CONFLICT` (ER24) | PC23–PC24 | **PC05**, PC23, PC24 | yes (PC05 adds a code) |
| `CONFIG_MISMATCH` (ER09) | PC07–PC14 | **PC05**, PC07–PC14 | yes (PC05 code changes for unknown config) |
| `PARSER_UNSUPPORTED` (ER05) | PC05 (MIME *and*, in M1 code, unknown config) | PC05 MIME/magic only | yes |
| `INPUT_INVALID` (ER01) | PC01 | **PC05, PC07** added | yes |
| `PARSE_FAILED` (ER05) | PC05 | PC05, **PC07** (FAILED extraction) | yes |
| `QUALITY_HOLD` (ER06) | PC05–PC07 (never emitted in M1 code) | **PC07** for non-indexable extraction | yes |
| `CRITICAL_CONTENT_LOSS` (ER06) | PC05–PC07 error | PC07 chunk-stage error only; otherwise a SC34 finding | yes |
| `ADMISSION_UNSIGNED` (ER07) | PC04/PC08 | **PC07** added | yes |
| `BUILD_MODE_DENIED` (ER10) | PC01/PC08/PC11 | **PC07** added (O-3) | yes |
| `INTERNAL_ERROR` | — | **ER25 new** | no (additive) |

### 3.3 States (ST01 compatibility mapping)

| V3.1 ST01 | V3.2 extraction state | V3.2 SC34 effective status | Notes |
|---|---|---|---|
| `QUEUED` | `QUEUED` | — | |
| `RUNNING` | `RUNNING` (attempts may repeat, SC33) | — | Transient attempt failure stays RUNNING. |
| `PARSED` | `EXTRACTED` | `PASS`, or `WARN` + permitted exclusions | Derived label "indexable". |
| `HOLD` | `EXTRACTED` | `HOLD`, or `WARN` without exclusions, or no assessment | HOLD is a QA outcome, not a parser state. |
| `FAILED` | `FAILED` | — (no assessment) | Deterministic failure or exhausted attempts. |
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
| T-R1-d | Persisting an existing `block_id`/`chunk_id` with a different payload is rejected, not upserted. | 04 | R1 |
| T-N2-a | A content-changing remediation gives a new `parser_run_id`; the old HOLD extraction and its assessments remain. | 02, 05 | N2-HOLD |
| T-R7-a | Transient fault on attempt 1, success on attempt 2: same `parser_run_id`, different `execution_attempt_id`, one result. | 03 | R7 |
| T-R7-b | A corrupt PDF gets exactly 1 attempt (DETERMINISTIC); wrong MIME or unknown config gets 0 attempts; QA HOLD is never retried. | 03 | R7 |
| T-R7-c | After `max_attempts` transient failures the state is FAILED; backoff is bounded; no retry storm. | 03 | R7 |
| T-N3-a | Repeated and concurrent identical requests produce one logical extraction. | 06 | N3, D3 |
| T-N3-b | Same `parser_run_id` with a different `request_digest` → `IDEMPOTENCY_CONFLICT`, nothing overwritten. | 06 | D3 |
| T-N3-c | Trace, attempt or timestamp changes do not change `request_digest`. | 06 | D3 |
| T-N3-d | Two variants sharing one artifact → two `parser_run_id`s with separate provenance. | 01, 06 | N1, N3 |
| T-D1-a | Extraction transitions: only `QUEUED→RUNNING→EXTRACTED\|FAILED`; terminals are immutable; no `HOLD→PARSED` anywhere. | 07 | D1, T25 |
| T-D1-b | A QA-only re-review creates SC34 revision n+1; the extraction record is byte-identical; `parser_run_id` is unchanged. | 05, 07 | D1, N2-HOLD |
| T-D1-c | Without an effective PASS/WARN-with-exclusions assessment, nothing is indexable and PC07 returns `QUALITY_HOLD`. WARN without exclusions is treated as HOLD. | 05, 07, 09 | D1, N4 |
| T-D1-d | A crash between extraction and QA: the next run adds the assessment and never re-extracts. | 07 | N4 |
| T-N5-a | Unexpected exception → `INTERNAL_ERROR`, sanitized envelope with `trace_id`, no stack or state names. | 08 | N5 |
| T-N5-b | Typed domain errors keep their own codes and are never masked as `INTERNAL_ERROR`. | 08 | N5 |
| T-R2-a | PC07 on a FAILED extraction → `PARSE_FAILED`, 0 chunks. | 09 | D2 |
| T-R2-b | PC07 on a QA-HOLD extraction (missing note / missing header / missing list) → `QUALITY_HOLD`, 0 chunks; findings include `CRITICAL_CONTENT_LOSS` where applicable. | 09 | R2, D2, T06, T32 |
| T-R2-c | PC07 malformed request or unknown `parser_run_id` → `INPUT_INVALID`, 0 chunks. | 09 | N6 |
| T-R2-d | A table note outside the resolved allowlist → `CRITICAL_CONTENT_LOSS` (chunk stage), 0 chunks. | 09 | T36 |
| T-N7-a / b / c | PC05: unknown config → `CONFIG_MISMATCH`; unsupported MIME/magic → `PARSER_UNSUPPORTED`; malformed → `INPUT_INVALID`; never EXTRACTED; no fallback parser. | 10 | N7 |
| T-R4-a | Direct PC07 `CANDIDATE_BUILD` without `admission_ref` → `ADMISSION_UNSIGNED`, 0 chunks. | 11 | R4 |
| T-R4-b | Unsigned, PENDING or wrong-variant admission → `ADMISSION_UNSIGNED`. | 11 | R4 |
| T-R4-c | `CANDIDATE_BUILD` with caller `allowlisted_spans` → `INPUT_INVALID`. | 11 | R4 |
| T-R4-d | `SANDBOX_DEV` on a non-synthetic source → `BUILD_MODE_DENIED`; no CLI flag escalates the mode. | 11 | R4 |
| T-R5-a | NFC and NFD Vietnamese inputs → identical `clean_sha256`, `block_id`, `chunk_id`; raw SHA values differ and the bytes are kept. | 12 | R5 |
| T-R5-b | Changing `text_normalization.normalizer_version` changes `parser_config_hash` and `parser_run_id`; `schema_version` is unchanged. | 12 | R5 |
| T-R5-c | NFC equality also holds on Windows (covered by T-R1-b). | 12 | R5, D5 |
| T-R3-a | Unruled table with Undergraduate/GPA group and note `(1)` → `UNVERIFIED_TABLE_STRUCTURE` with locator, SC34 HOLD, 0 chunks. | — | R3, D4 |
| T-R3-b | All current ruled-table fixtures still PASS (regression). | — | R3 |
| T-R3-c | Labelled synthetic set: the FP/FN rates are reported in `reports/r3_table_detection.json`; a false positive on an ordinary paragraph is logged, not failed. | — | D4 |
| T-R6-a | Expected cell/header/bbox JSON (±0.5pt) is diffed for t06 and t36 on both OSes. | — | R6 |
| T-R6-b | A multipage fixture of about 31 rows with a repeated header and a page-2 note; the report shows code PASS and coverage FULL/PARTIAL separately. | — | R6 |

**Coverage check:**
- Each of V32-01 to V32-12 has at least 2 tests.
- Each of R1 to R7 has at least 2 tests.
- Each of D1 to D5 is referenced at least once: D1 → T-D1-*; D2 → T-R2-*; D3 → T-N3-*; D4 → T-R3-c; D5 → T-R1-b.

---

## 5. Alignment with `docs/review/M1_FIX_PLAN.md` (@ `5ce82c3`)

No contradiction in direction or order. The following precision deltas apply. **This contract governs where they differ.** The plan file is **not** edited in this commit, because the authorization covered the contract file only.

| Plan location | Plan text | Contract rule | Effect |
|---|---|---|---|
| Step 2 | `parser_run_id = H(…, parser_config_hash, normalization_version)` | Normalization lives **inside** `parser_config_hash` only (V32-12) | Remove the separate `normalization_version` input; the result is otherwise equivalent. |
| Steps 3 and 5 | ParserAttempt / QAAssessment without schema numbers | **SC33** / **SC34** (CROSS-01) | Naming only. |
| Step 5 | "WARN with exclusions recorded" | WARN **without** permitted exclusions is treated as HOLD (V32-07) | Stricter; add T-D1-c. |
| Step 6 | PC07 error list | `CRITICAL_CONTENT_LOSS` is a PC07 error only at the chunk stage (V32-09) | Clarification; add T-R2-d. |
| Step 7 | "`ChunkRequest` receives `admission_ref`" | The allowlist is resolved server-side from SC05; caller spans in CANDIDATE_BUILD → `INPUT_INVALID`; non-synthetic SANDBOX_DEV → `BUILD_MODE_DENIED` (V32-11) | Stricter; add T-R4-c and T-R4-d. |
| Step 6 | (absent) | PC05 drops `CRITICAL_CONTENT_LOSS` and gains `IDEMPOTENCY_CONFLICT`/`INPUT_INVALID` (V32-06, V32-10) | Add to step 4/6 tests (T-N3-b, T-N7-c). |

---

## 6. Open points requiring owner approval

| # | Point | Proposal in this document |
|---|---|---|
| O-1 | Sign V32-01 to V32-12 as amended here (all currently `PENDING_OWNER_SIGNOFF`, Effective = NO). | — |
| O-2 | Error code when a **block/chunk** ID collides with a different payload (V32-04). D3 covers `parser_run_id` only. | Treat it as an integrity incident surfaced as `INTERNAL_ERROR` (it means a bug or tampering), with a private incident log. Alternatively reuse ER24. |
| O-3 | Extend ER10 `BUILD_MODE_DENIED` to PC07 for non-synthetic SANDBOX_DEV (V32-11). | Accept. The alternative is `SCOPE_DISALLOWED`. |
| O-4 | Catalog number for `INTERNAL_ERROR`. | ER25 (the next free number). |
| O-5 | After `max_attempts` is exhausted the extraction is FAILED (terminal). Should an operator-triggered re-run of the same fingerprint be allowed? | No. Fixing the environment and re-running requires a new `parser_version`/config. Otherwise FAILED would have to become mutable. |
| O-6 | `qa_assessment_id` as UUIDv4 (event identity) rather than a content hash. | Accept UUIDv4. Assessments are review events; reproducibility comes from `(parser_run_id, profile, revision)`. |
| O-7 | Add `raw_sha256` and `request_digest` to SC06. | Accept. Both are required by V32-02 and V32-06. |
| O-8 | Authorize a docs-only commit that applies the §5 deltas to `M1_FIX_PLAN.md`. | Recommended before M1-fix starts. |
| O-9 | CROSS-04: independent verification of `9bc3c4f` through the GitHub App. | Owner action. The cell-by-cell match was checked by Claude Code only (see the header). |

Not authorized by this document: product-code changes, edits to V3.1 tabs, merging PR #1, starting M1-fix, M2, deployment, or any corpus, Gold or qrel change.

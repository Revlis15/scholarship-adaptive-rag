# V3.1 contract notes for M0–M1

Normative source: Decision Log tabs `67_V31_P0_Port_Contracts`, `68_V31_Typed_Data_Schemas`,
`69_V31_Error_State_Policy`, `70_V31_Contract_Test_Matrix`, `71_V31_Design_Freeze_Candidate`
(freeze tag `V3.1-P0-GATE-A-20261022`), read on 2026-10-28. **No frozen contract was changed.**
Points below are either (a) implementation choices where V3.1 names a type without
defining it, or (b) inconsistencies to resolve in a versioned V3.2 change log (DF17).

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

- `SourceType` = {`SYNTHETIC_FIXTURE`} only; `CaptureKind` = {`ORIGINAL_HTTP`,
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

## Out of M0–M1 scope (not implemented, reported NOT_RUN)

PC01/PC02 HTTP, PC04 admission, PC08–PC24 (index build, retrieval, evidence, conflict, trust,
LLM, gap, eval, trace, admin/CLI ingest jobs). T-IDs other than T03–T06, T25, T32, T36.

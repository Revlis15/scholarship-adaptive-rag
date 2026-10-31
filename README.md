# scholarship-adaptive-rag

DATN 2026 — Adaptive RAG (scholarship pilot). Python modular monolith, hexagonal ports,
CLI-first, implementing the frozen **V3.1 P0 contracts** (Decision Log tabs 61, 67–71,
freeze tag `V3.1-P0-GATE-A-20261022`) as amended by the approved **V3.2 r3.1** contract
(`docs/review/V3_2_AMENDED_CONTRACT.md`, SHA-256 `1547e5b1…e19a`, Decision Log D556)
under infrastructure decision **ADR-002** ($0/month).

> **Scope of this repository state: SIG-12 M0–M1 + M1-fix (V3.2) + M2A sandbox index build +
> M2B baseline retrieval (BM25 + dense + RRF), SYNTHETIC data only.** No real corpus, no
> Gold/qrels, no source admission, no index publication, no LLM, no HTTP API, no deployment,
> no benchmark numbers (retrieval smoke output is E00 NON_BENCHMARK).

## Milestones

| Milestone | Content | Contracts |
|---|---|---|
| M0 | Typed contracts, canonical IDs/hashing, error envelope, ports, CLI, CI | SC28, SC29, ER01–ER24, DF12, DF13 |
| M1 | Synthetic source registry, raw-artifact intake, PDF/HTML parser, QA, structure-aware chunking, provenance | PC03, PC05, PC06, PC07, SC01–SC09, SC31, ST01 |
| M1-fix | V3.2 r3.1: deterministic extraction IDs, NFC, SC33 attempts/requeue, SC34 QA assessments, PC07 admission/mode guard, unruled-table fail-closed, T06/T36 evidence, cross-OS CI | V32-01..V32-12, SC33, SC34, ER25, ER26 |
| M2A | SANDBOX_DEV index build: sandbox manifest, deterministic build ID, ST02 STAGING→BUILDING→VALIDATED/FAILED, atomic staging, immutable (build_id, chunk_id) membership, postbuild checks, PC09 publish guard (fail-closed) | PC08, SC10–SC12, ST02 |
| M2B | Fixed baseline retrieval over a VALIDATED sandbox build: versioned VI/EN analyzer, explicit Okapi BM25, pinned embedding port + exact cosine index, RRF (k=60), one shared RetrievalPlan, server-side scope ceiling, per-read freshness re-check, fail-closed legs | PC11–PC14, SC15, SC16, ER08, ER10, ER13–ER15 |
| M3 | Baseline RAG: question → M2B retriever → deterministic context (budget, dedup, escaped evidence) → `LLMPort` → answer only with citations that resolve to supplied evidence; typed ABSTAIN vs system errors; TEST DOUBLE LLM in CI | PC01 (subset), PC15 (subset), PC18, SC17, SC30, ER17–ER19 |

## Layout

```
src/sarag/
  contracts/        SC28 ids & hashing, SC29 envelope, ER codes, SC07 TypedLocator
  domain/source/    M06 registry (PC03), SC01-SC04 models, raw artifact intake
  domain/knowledge/ M08 parser service (PC05, SC33 attempts), M09 quality (PC06), SC34 QA
                    assessments, NFC normalization, ingestion pipeline, ST01 (V3.2)
  domain/index/     M10 chunker (PC07) with V3.2 admission/mode/QA gates, SC08/SC09 models;
                    M11 index builder (PC08, M2A) with SC10-SC12 models and ST02
  domain/retrieval/ M2B baseline: tokenizer, BM25 + dense stages, RRF, access port, retriever
  domain/admission/ SC05 AdmissionDecision + server-side lookup port (deny-all in M1)
  adapters/         pdfplumber PDF parser, stdlib HTML parser, local artifact store,
                    opt-in sentence-transformers embedder (not a dependency, never in CI)
  app/              settings (env), composition root, CLI
fixtures/synthetic/ generated synthetic PDFs/HTML + registry.json + MANIFEST.json
scripts/            fixture generator, repo hygiene guard, cross-OS manifest comparison
tests/              pytest, each test linked to V3.1 test IDs via @pytest.mark.contract
```

The domain package never imports adapters or the app layer (checked by a test).

## Usage

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync
uv run sarag verify-fixtures     # synthetic fixture SHA-256 vs MANIFEST.json
uv run sarag registry            # synthetic registry summary (approved_sources is always 0)
uv run sarag ingest t06_table_ok --chunk
uv run sarag smoke               # E00 SANDBOX_DEV smoke, NON_BENCHMARK
uv run sarag manifest            # deterministic derived-ID manifest (cross-OS check)
uv run sarag index-sandbox       # M2A SANDBOX_DEV index build + postbuild checks, NON_BENCHMARK
uv run sarag search-sandbox --embedder test-hashing   # M2B retrieval smoke, NON_BENCHMARK
uv run sarag ask-sandbox "Hồ sơ cần nộp gồm những gì?" --embedder test-hashing --llm test-extractive
uv run pytest                    # writes reports/contract_results.{json,md}
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

`reports/contract_results.md` lists every T01–T36 ID as PASS, FAIL or NOT_RUN, with the
evidence level (FULL only when a test meeting the tab-70 evidence requirement passed);
`reports/r3_table_detection.json` holds the R3 false-positive/negative measurement.

### M2B dense backends

`--embedder test-hashing` is a deterministic **test double** (signed feature hashing of the
BM25 terms): CI uses it to exercise the dense leg, pins and failure paths. Its vectors carry
no semantic similarity; the smoke reports `dense_backend.kind = TEST_DOUBLE` and
`semantic_claim = false`. A real local model is opt-in and never runs in CI:

```bash
# 1. Fetch the pinned model once (about 0.5 GB), separately from any run:
uv run --with-requirements env/local-model-requirements-windows.txt python -c \
  "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-small', revision='614241f622f53c4eeff9890bdc4f31cfecc418b3')"
# 2. Run offline, CPU, batch size 1 (check that at least ~2 GB of RAM is free first):
HF_HUB_OFFLINE=1 uv run --with-requirements env/local-model-requirements-windows.txt \
  sarag search-sandbox --embedder local-model --model-id intfloat/multilingual-e5-small \
  --revision 614241f622f53c4eeff9890bdc4f31cfecc418b3 --dimension 384 \
  --query-prefix "query: " --passage-prefix "passage: " --max-seq-length 512 --batch-size 1
```

The revision must be an immutable 40-hex commit; the loaded model's dimension and
`--max-seq-length` must equal the pin, and each pin is part of the build config hash.
Longer inputs are truncated and reported as `dense_backend.truncated_inputs`. Use
`env/local-model-requirements-linux.txt` on Linux. Status: adapter implemented, real-model
run NOT TESTED (a bge-m3 run was stopped for low memory; the e5-small run was not started
with only 0.3 GB of RAM free). The model choice is an owner decision
(`docs/CONTRACT_NOTES.md` §(e)).

## Data rules

- Only synthetic fixtures generated by `scripts/generate_fixtures.py` are committed.
- Never commit API keys, `.env`, personal data, Gold answers/qrels or raw corpus files;
  `scripts/check_repo_hygiene.py` and a gitleaks job enforce this in CI.

See `docs/CONTRACT_NOTES.md` for contract interpretations and `docs/DEPLOYMENT.md` for the
ADR-002 deployment mapping.

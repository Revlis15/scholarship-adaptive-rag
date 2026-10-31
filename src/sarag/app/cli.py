"""CLI-first entry point (DF14). Synthetic SANDBOX_DEV only (M0-M1, M2A)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any
from uuid import UUID

from sarag.app.bootstrap import (
    Container,
    FixtureCase,
    build_baseline_retrieval,
    build_container,
    build_sandbox_rag,
)
from sarag.app.bootstrap import sandbox_entries as _indexable_entries
from sarag.app.errors import public_envelope
from sarag.contracts.errors import ContractError, ErrorCode
from sarag.contracts.ids import canonical_json, new_uuid4, sha256_hex
from sarag.domain.answer.llm import ExtractiveTestLLM
from sarag.domain.answer.models import AuthContext
from sarag.domain.index.builds import (
    SANDBOX_ROLE,
    BuildRequest,
    SandboxEntryRequest,
    VersionedModelSpec,
    membership_sha256,
)
from sarag.domain.index.models import BuildMode, ChunkRequest
from sarag.domain.retrieval.access import StaticRetrievalAccess
from sarag.domain.retrieval.dense import EmbeddingPort, HashingTestEmbedder
from sarag.domain.retrieval.lexical import SCORE_DECIMALS
from sarag.domain.retrieval.models import RankedCandidate, ScopeFilter

MANIFEST_SCHEMA = "derived-manifest-v2"  # RB-5, V3.2 r3.2: chunk/chunkset IDs v2
INDEX_MANIFEST_SCHEMA = "derived-index-manifest-v1"  # M2A sandbox build (PC08/SC10-SC12)
RETRIEVAL_SMOKE_SCHEMA = "retrieval-smoke-v1"  # M2B baseline (PC11-PC14), E00 only


def _print(payload: Any) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _fail(c: Container, exc: BaseException) -> int:
    envelope = public_envelope(exc, new_uuid4(), c.incidents).model_dump(mode="json")
    sys.stderr.write(json.dumps(envelope, ensure_ascii=False) + "\n")
    return 2


def _digest(model: Any) -> str:
    return sha256_hex(canonical_json(model.model_dump(mode="json")))


def verify_fixtures(c: Container) -> list[dict[str, Any]]:
    manifest = json.loads((c.settings.fixtures_dir / "MANIFEST.json").read_text("utf-8"))
    problems = []
    for entry in manifest["files"]:
        data = (c.settings.fixtures_dir / entry["path"]).read_bytes()
        if sha256_hex(data) != entry["sha256"] or len(data) != entry["byte_length"]:
            problems.append({"path": entry["path"], "problem": "HASH_MISMATCH"})
    return problems


def run_case(
    c: Container, case: FixtureCase, *, chunk: bool, derived: bool = False
) -> dict[str, Any]:
    adapter = c.parser_profiles[case.parser_profile]
    result: dict[str, Any] = {"case": case.name, "expected": case.expected}
    try:
        ingested = c.pipeline.ingest(
            case.source_id,
            UUID(case.variant_id),
            adapter.config_hash,
            c.qa_profiles[case.qa_profile],
        )
    except ContractError as exc:
        result.update(outcome=str(exc.code), detail=exc.details)
        return result
    result.update(
        outcome=str(ingested.status),
        extraction_state=str(ingested.run.extraction_state),
        parser_run_id=ingested.run.parser_run_id,
        raw_sha256=ingested.run.raw_sha256,
        clean_sha256=ingested.document.clean_sha256,
        blocks=len(ingested.document.blocks),
        qa_status=ingested.assessment.status,
        critical_omissions=ingested.assessment.critical_omissions,
    )
    if derived:
        result.update(
            document_sha256=_digest(ingested.document),
            block_ids=[b.block_id for b in ingested.document.blocks],
        )
    if chunk and ingested.indexable:
        chunkset = c.chunker.chunk(
            ChunkRequest(
                parser_run_id=ingested.run.parser_run_id,
                config_hash=c.chunker.config_hash,
                allowlisted_spans=ingested.document.locators,
                build_mode=BuildMode.SANDBOX_DEV,
            )
        )
        result.update(
            chunkset_id=chunkset.chunkset_id,
            set_hash=chunkset.set_hash,
            chunk_ids=chunkset.chunk_ids,
        )
        if derived:
            result["chunk_payload_sha256"] = [
                _digest(c.chunker.get_chunk(i)) for i in chunkset.chunk_ids
            ]
    return result


def derived_manifest(c: Container) -> dict[str, Any]:
    """Deterministic IDs, hashes and payload digests for the cross-OS comparison (D5)."""
    cases = [run_case(c, case, chunk=True, derived=True) for case in c.cases]
    body = {"schema": MANIFEST_SCHEMA, "registry_version": c.registry_version, "cases": cases}
    return {**body, "manifest_sha256": sha256_hex(canonical_json(body))}


def sandbox_index(c: Container) -> dict[str, Any]:
    """M2A smoke (A07): PC08 SANDBOX_DEV build over every indexable synthetic fixture, an
    identical second request, and the postbuild checks. NON_BENCHMARK: no retrieval."""
    entries, names = _indexable_entries(c)
    builder = c.index_builder
    manifest = builder.create_sandbox_manifest(entries, snapshot_name="synthetic-fixtures")
    request = BuildRequest(
        mode=BuildMode.SANDBOX_DEV,
        manifest_id=manifest.manifest_id,
        config_hash=builder.config_hash,
    )
    build, members = builder.build(request)
    again, again_members = builder.build(request)
    checks = builder.run_postbuild_checks(build.build_id)
    by_variant: dict[str, list[str]] = {}
    for ref in members:
        by_variant.setdefault(str(ref.source_variant_id), []).append(ref.chunk_id)
    body = {
        "schema": INDEX_MANIFEST_SCHEMA,
        "experiment": "E00",
        "mode": build.mode.value,
        "non_benchmark": True,
        "registry_version": c.registry_version,
        "source_manifest_id": manifest.manifest_id,
        "build_id": build.build_id,
        "config_hash": build.config_hash,
        "status": build.status.value,
        "idempotent": (again, again_members) == (build, members),
        "membership_sha256": membership_sha256(members),
        # payload_sha256 (M2B) is never set by chunk_snapshot; omitted so v1 is unchanged.
        "stage_reports": [
            r.model_dump(mode="json", exclude={"payload_sha256"})
            for r in builder.stage_reports(build.build_id)
        ],
        "postbuild_checks": [
            {"kind": k.kind.value, "passed": k.passed, "failure": k.failure} for k in checks
        ],
        "cases": [
            {
                "case": names[str(e.source_variant_id)],
                "source_variant_id": str(e.source_variant_id),
                "chunkset_id": e.chunkset_id,
                "chunk_ids": sorted(by_variant.get(str(e.source_variant_id), [])),
            }
            for e in manifest.sources
        ],
    }
    return {**body, "manifest_sha256": sha256_hex(canonical_json(body))}


# M2B smoke queries over the synthetic fixtures (Vietnamese, English, NFC/NFD text).
SMOKE_QUERIES = {
    "q1_min_gpa_vi": "điểm trung bình tối thiểu",
    "q2_documents_vi": "thư giới thiệu và bảng điểm",
    "q3_exception_vi": "ngoại lệ khuyết tật được gia hạn",
    "q4_phd_gpa_en": "GPA requirement for PhD applicants",
    "q5_programme_vi": "học bổng tổng hợp SYN-07",
}
SANDBOX_READER = "sandbox-reader"
NARROW_READER = "sandbox-reader-t32-only"
NARROW_CASE = "t32_lists_complete"


def _score(c: RankedCandidate | None) -> dict[str, Any] | None:
    # Rounded so last-bit libm differences cannot make the cross-OS manifests differ.
    return None if c is None else {"rank": c.rank, "score": round(c.score, SCORE_DECIMALS)}


def _outcome(fn: Any) -> str:
    try:
        fn()
    except ContractError as exc:
        return exc.code.value
    return "SERVED"


def search_sandbox(c: Container, embedder: EmbeddingPort) -> dict[str, Any]:
    """M2B smoke (B07/B09): a VALIDATED SANDBOX_DEV build with bm25 + dense stages, real BM25,
    dense search with the named backend, fixed RRF, provenance, and fail-closed checks.
    E00 NON_BENCHMARK: no Recall/MRR/nDCG, no Gold, no qrels."""
    entries, names = _indexable_entries(c)
    scopes = {v: [s.scope_id for s in c.registry.scopes_for(UUID(v))] for v in names}
    narrow_variant = next(v for v, name in names.items() if name == NARROW_CASE)
    access = StaticRetrievalAccess(
        {
            SANDBOX_READER: ScopeFilter(
                scope_ids=[s for v in scopes.values() for s in v], roles=[SANDBOX_ROLE]
            ),
            NARROW_READER: ScopeFilter(scope_ids=scopes[narrow_variant], roles=[SANDBOX_ROLE]),
        }
    )
    retrieval = build_baseline_retrieval(c, embedder, access)
    builder, retriever = retrieval.builder, retrieval.retriever
    manifest = builder.create_sandbox_manifest(entries, snapshot_name="synthetic-fixtures")
    build, members = builder.build(
        BuildRequest(
            mode=BuildMode.SANDBOX_DEV,
            manifest_id=manifest.manifest_id,
            config_hash=builder.config_hash,
        )
    )

    def request(query: str, principal: str = SANDBOX_READER, **extra: Any) -> dict[str, Any]:
        return {"query": query, "principal_id": principal, "build_id": build.build_id, **extra}

    cases = []
    for key, query in SMOKE_QUERIES.items():
        result = retriever.search(request(query, top_k=5))
        again = retriever.search(request(query, top_k=5))
        cases.append(
            {
                "case": key,
                "query": query,
                "repeatable": again.ranking_digest() == result.ranking_digest(),
                "lexical_candidates": result.diagnostics.lexical_candidates,
                "dense_candidates": result.diagnostics.dense_candidates,
                "overlap": result.diagnostics.overlap,
                "hits": [
                    {
                        "rank": h.rank,
                        "fixture": names[str(h.source_variant_id)],
                        "chunk_id": h.chunk_id,
                        "chunkset_id": h.chunkset_id,
                        "source_variant_id": str(h.source_variant_id),
                        "span_refs": [s.model_dump(mode="json") for s in h.span_refs],
                        "bm25": _score(h.lexical),
                        "dense": _score(h.dense),
                        "rrf": _score(h.fused),
                    }
                    for h in result.hits
                ],
            }
        )
    narrow = retriever.search(request(SMOKE_QUERIES["q2_documents_vi"], NARROW_READER))
    other_scope = next(s for v, ids in scopes.items() if v != narrow_variant for s in ids)
    widened = ScopeFilter(scope_ids=[*scopes[narrow_variant], other_scope], roles=[SANDBOX_ROLE])
    query = SMOKE_QUERIES["q1_min_gpa_vi"]
    checks = {
        "unknown_principal": (
            _outcome(lambda: retriever.search(request(query, "sandbox-nobody"))),
            ErrorCode.AUTH_DENIED.value,
        ),
        "filter_widens_ceiling": (
            _outcome(lambda: retriever.search(request(query, NARROW_READER, filters=widened))),
            ErrorCode.SCOPE_DISALLOWED.value,
        ),
        "unknown_build": (
            _outcome(lambda: retriever.search({**request(query), "build_id": "0" * 64})),
            ErrorCode.BUILD_NOT_AVAILABLE.value,
        ),
        "m2a_snapshot_build_has_no_retrieval_pins": (
            _outcome(
                lambda: retriever.search({**request(query), "build_id": _m2a_build_id(c, entries)})
            ),
            ErrorCode.BUILD_NOT_AVAILABLE.value,
        ),
        "narrow_reader_sees_only_its_scope": (
            "SERVED_IN_SCOPE"
            if narrow.hits and {str(h.source_variant_id) for h in narrow.hits} == {narrow_variant}
            else "LEAK_OR_EMPTY",
            "SERVED_IN_SCOPE",
        ),
    }
    model = embedder.spec
    body = {
        "schema": RETRIEVAL_SMOKE_SCHEMA,
        "experiment": "E00",
        "benchmark": "NON_BENCHMARK",
        "mode": build.mode.value,
        "registry_version": c.registry_version,
        "method": "BM25+DENSE+RRF",
        "dense_backend": {
            "kind": embedder.backend,
            # a real model, not a quality claim: E00 never measures retrieval quality
            "real_model": embedder.backend == "LOCAL_MODEL",
            **model.model_dump(mode="json"),
            # inputs longer than max_seq_length are truncated by the model (real adapter only)
            **{
                k: getattr(embedder, k)
                for k in ("embedded_inputs", "truncated_inputs")
                if hasattr(embedder, k)
            },
        },
        "build_id": build.build_id,
        "build_status": build.status.value,
        "build_config_hash": build.config_hash,
        "retrieval_config_hash": retriever.config.config_hash,
        "retrieval_config": retriever.config.model_dump(mode="json"),
        "membership_sha256": membership_sha256(members),
        "stage_reports": [r.model_dump(mode="json") for r in builder.stage_reports(build.build_id)],
        "security_checks": [
            {"check": name, "outcome": got, "expected": want, "passed": got == want}
            for name, (got, want) in checks.items()
        ],
        "cases": cases,
    }
    return {**body, "manifest_sha256": sha256_hex(canonical_json(body))}


def _m2a_build_id(c: Container, entries: list[SandboxEntryRequest]) -> str:
    """A VALIDATED snapshot-only M2A build: another builder, so not servable by M2B."""
    manifest = c.index_builder.create_sandbox_manifest(entries)
    build, _ = c.index_builder.build(
        BuildRequest(
            mode=BuildMode.SANDBOX_DEV,
            manifest_id=manifest.manifest_id,
            config_hash=c.index_builder.config_hash,
        )
    )
    return build.build_id


def _embedder(args: argparse.Namespace) -> EmbeddingPort:
    if args.embedder == "test-hashing":
        return HashingTestEmbedder()
    if not (args.model_id and args.revision and args.dimension and args.max_seq_length):
        raise SystemExit(
            "local-model needs --model-id, --revision (40-hex), --dimension and --max-seq-length"
        )
    from sarag.adapters.embeddings import SentenceTransformerEmbedder

    spec = VersionedModelSpec(
        model_id=args.model_id,
        revision=args.revision,
        dimension=args.dimension,
        query_prefix=args.query_prefix,
        passage_prefix=args.passage_prefix,
        max_seq_length=args.max_seq_length,
    )
    return SentenceTransformerEmbedder(
        spec, local_files_only=not args.allow_download, batch_size=args.batch_size
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sarag", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify-fixtures", help="check synthetic fixture bytes against MANIFEST.json")
    sub.add_parser("registry", help="show the synthetic source registry summary")
    ingest = sub.add_parser("ingest", help="registry -> parse -> QA (-> chunk) for one fixture")
    ingest.add_argument("case")
    ingest.add_argument("--chunk", action="store_true")
    sub.add_parser("smoke", help="E00 SANDBOX smoke over all synthetic fixtures (NON_BENCHMARK)")
    sub.add_parser("manifest", help="deterministic derived-ID manifest for cross-OS comparison")
    sub.add_parser(
        "index-sandbox",
        help="M2A: build and check the SANDBOX_DEV index over synthetic fixtures (NON_BENCHMARK)",
    )
    search = sub.add_parser(
        "search-sandbox",
        help="M2B: BM25 + dense + RRF baseline smoke over synthetic fixtures (NON_BENCHMARK)",
    )
    search.add_argument(
        "--embedder",
        required=True,
        choices=["test-hashing", "local-model"],
        help="test-hashing = deterministic TEST DOUBLE (no semantic claim); "
        "local-model = sentence-transformers model from the local cache (opt-in)",
    )
    search.add_argument("--model-id")
    search.add_argument("--revision", help="immutable 40-hex model commit")
    search.add_argument("--dimension", type=int)
    search.add_argument("--query-prefix", default="")
    search.add_argument("--passage-prefix", default="")
    search.add_argument("--max-seq-length", type=int, help="pinned input token limit")
    search.add_argument("--batch-size", type=int, default=1)
    search.add_argument("--allow-download", action="store_true")
    ask = sub.add_parser(
        "ask-sandbox",
        help="M3: baseline RAG answer over synthetic fixtures (TEST DOUBLE models, NON_BENCHMARK)",
    )
    ask.add_argument("question")
    ask.add_argument("--embedder", required=True, choices=["test-hashing"])
    ask.add_argument("--llm", required=True, choices=["test-extractive"])
    args = parser.parse_args(argv)

    c = build_container()
    try:
        if args.command == "verify-fixtures":
            problems = verify_fixtures(c)
            _print({"fixtures_ok": not problems, "problems": problems})
            return 1 if problems else 0
        if args.command == "registry":
            _print(
                {
                    "registry_version": c.registry_version,
                    "source_count": c.registry.source_count,
                    "variant_count": len(c.registry.variants()),
                    "approved_sources": 0,
                }
            )
            return 0
        if args.command == "ingest":
            cases = {k.name: k for k in c.cases}
            if args.case not in cases:
                parser.error(f"unknown case {args.case}; choose from {sorted(cases)}")
            _print(run_case(c, cases[args.case], chunk=args.chunk))
            return 0
        if args.command == "manifest":
            _print(derived_manifest(c))
            return 0
        if args.command == "index-sandbox":
            report = sandbox_index(c)
            _print(report)
            ok = report["idempotent"] and all(k["passed"] for k in report["postbuild_checks"])
            return 0 if ok else 1
        if args.command == "search-sandbox":
            report = search_sandbox(c, _embedder(args))
            _print(report)
            ok = (
                report["build_status"] == "VALIDATED"
                and all(k["passed"] for k in report["security_checks"])
                and all(q["hits"] and q["repeatable"] for q in report["cases"])
            )
            return 0 if ok else 1
        if args.command == "ask-sandbox":
            # Local CLI identity only: the HTTP API derives principals from verified auth.
            local = AuthContext(principal_id="cli-local", auth_method="cli-local")
            rag = build_sandbox_rag(
                c, HashingTestEmbedder(), ExtractiveTestLLM(), [local.principal_id]
            )
            answer = rag.service.ask({"query": args.question}, local)
            _print(
                {
                    "labels": ["SANDBOX_DEV", "TEST_DOUBLE", "NON_BENCHMARK"],
                    **answer.model_dump(mode="json"),
                }
            )
            return 0
        results = [run_case(c, case, chunk=True) for case in c.cases]
        mismatches = [r["case"] for r in results if r["outcome"] != r["expected"]]
        _print(
            {
                "experiment": "E00",
                "mode": "SANDBOX_DEV",
                "non_benchmark": True,
                "registry_version": c.registry_version,
                "results": results,
                "mismatches": mismatches,
            }
        )
        return 1 if mismatches else 0
    except Exception as exc:
        return _fail(c, exc)


if __name__ == "__main__":
    raise SystemExit(main())

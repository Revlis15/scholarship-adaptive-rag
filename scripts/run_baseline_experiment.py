"""Exploratory baseline runs over the local corpus: E00, E0, E1 and E2 (never run in CI).

Run:
  python scripts/run_baseline_experiment.py dataset --out <folder under dataset/> \
      --experiments E0,E1,E2 --embedder local-model --llm openai --model gpt-4o-mini --judge

Labels on everything written: AI_REVIEWED_EXPLORATORY, NON_BENCHMARK. Gold RC1 was reviewed by AI,
and TEST was seen while the parser was corrected, so no result here is a formal or held-out claim.

Only QA-indexable sources may reach an external model. ``--sources all60`` measures retrieval on
every source, HOLD included, and refuses ``--llm``. Embeddings are computed locally; the corpus is
not uploaded. No chunk text is written: rankings and qrels hold IDs, and answers are masked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sarag.adapters.embeddings import SentenceTransformerEmbedder
from sarag.app.bootstrap import build_container, build_sandbox_rag
from sarag.app.corpus import CHUNK_CONFIG, Corpus, load_corpus
from sarag.contracts.errors import ContractError
from sarag.contracts.ids import content_id
from sarag.domain.answer.llm import ExtractiveTestLLM, LLMPort
from sarag.domain.answer.models import (
    AskRequest,
    AuthContext,
    ContextConfig,
    GenerationConfig,
    LLMRequest,
    LLMResponse,
    LLMSpec,
)
from sarag.domain.answer.prompt import SYSTEM_PROMPT
from sarag.domain.answer.service import BaselineAnswerService
from sarag.domain.index.builds import VersionedModelSpec
from sarag.domain.knowledge.contacts import RULE_VERSION, publisher_domain
from sarag.domain.knowledge.footnotes import NOTE_RESOLVER_VERSION
from sarag.domain.retrieval.dense import EmbeddingPort, HashingTestEmbedder
from sarag.research import judge as judges
from sarag.research.exploratory import (
    BM25_K,
    DENSE_K,
    FIXED_CHUNK_CHARS,
    FIXED_CHUNK_OVERLAP,
    TOP_K,
    ChunkerKind,
    ExploratoryChunk,
    ExploratoryIndex,
    ExploratoryRetriever,
    RetrievalMode,
    fixed_size_chunks,
    structure_chunks,
)
from sarag.research.ledger import (
    BudgetStop,
    LedgeredLLM,
    Limits,
    Price,
    RequestLedger,
    durable_append,
    run_cases,
)
from sarag.research.metrics import (
    coverage_class,
    evidence_recall_at,
    mean_rate,
    ndcg_at,
    percentile,
    positive,
    read_qrels,
    recall_at,
    reciprocal_rank_at,
    retrieval_summary,
)
from sarag.research.outbound import GuardedLLM
from sarag.research.providers import build_llm, credential_status

LABELS = ("AI_REVIEWED_EXPLORATORY", "NON_BENCHMARK")
# No live call without a price: the budget has to be checkable before a request leaves.
PRICES = {
    "gpt-4o-mini": Price(
        0.15, 0.60, "list price from third-party trackers, 2026-11-05; ESTIMATE, not an invoice"
    ),
}
FREE = Price(0.0, 0.0, "local or fake provider")
PRIOR_USAGE = {
    "run_indexable_openai": "PRIOR_USAGE_UNKNOWN (stopped for low memory, usage was not recorded)",
    "smoke_openai_3cases": "8 requests, 10088 tokens, recorded in its own manifest",
}
E5_SMALL = VersionedModelSpec(  # the proposed development candidate, CONTRACT_NOTES (e)
    model_id="intfloat/multilingual-e5-small",
    revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
    dimension=384,
    query_prefix="query: ",
    passage_prefix="passage: ",
    max_seq_length=512,
)
EXPERIMENTS = {
    "E0": (ChunkerKind.FIXED_SIZE, RetrievalMode.DENSE_ONLY),
    "E1": (ChunkerKind.STRUCTURE_AWARE_SPLIT, RetrievalMode.DENSE_ONLY),
    "E2": (ChunkerKind.STRUCTURE_AWARE_SPLIT, RetrievalMode.HYBRID_RRF),
}
PRINCIPAL = "research-local"
AUTH = AuthContext(principal_id=PRINCIPAL, auth_method="cli-local")


def _available_gb() -> float | None:
    """Available physical memory, or None where it cannot be read."""
    if sys.platform != "win32":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("load", ctypes.c_ulong),
            ("total", ctypes.c_ulonglong),
            ("available", ctypes.c_ulonglong),
            ("page_total", ctypes.c_ulonglong),
            ("page_available", ctypes.c_ulonglong),
            ("virtual_total", ctypes.c_ulonglong),
            ("virtual_available", ctypes.c_ulonglong),
            ("extended", ctypes.c_ulonglong),
        ]

    status = Status()
    status.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
    return status.available / 2**30


def _gold(dataset: Path) -> tuple[list[dict[str, Any]], str]:
    package = dataset / "gold_rc1" / "HUST_V21_Gold_RC1_AIdelegated.zip"
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    with zipfile.ZipFile(package) as archive:
        lines = archive.read("gold_main60_V21_RC1.jsonl").decode("utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()], digest


def _ingest(corpus: Corpus, *, every_source: bool) -> tuple[list[Any], dict[str, Any]]:
    entries = []
    summary: dict[str, Any] = {"qa": Counter(), "indexed_sources": []}
    for entry in corpus.entries:
        result = corpus.ingest(entry)
        summary["qa"][result.qa.status] += 1
        if result.indexable or every_source:
            entries.append((entry, result))
            summary["indexed_sources"].append(entry.source_id)
    summary["qa"] = dict(summary["qa"])
    return entries, summary


def _chunks(corpus: Corpus, entries: list[Any], kind: ChunkerKind) -> list[ExploratoryChunk]:
    metadata = json.loads((corpus.dataset / "derived" / "source_metadata.json").read_text("utf-8"))
    out: list[ExploratoryChunk] = []
    for entry, result in entries:
        scope = corpus.registry.scopes_for(entry.variant_id)[0].scope_id
        publisher = publisher_domain(metadata[entry.source_id].get("original_url") or "")
        if kind is ChunkerKind.FIXED_SIZE:
            out += fixed_size_chunks(
                result.document.blocks,
                entry.source_id,
                entry.variant_id,
                scope,
                publisher=publisher,
            )
        else:
            out += structure_chunks(
                result.document,
                entry.source_id,
                entry.variant_id,
                scope,
                CHUNK_CONFIG.max_chars,
                publisher=publisher,
            )
    return out


def _map_qrels(dataset: Path, chunks: list[ExploratoryChunk], index_id: str, out: Path) -> Path:
    """The Gold package's own mapper; the chunk export with corpus text stays in TEMP."""
    mapper = dataset / "gold_rc1" / "extracted" / "map_qrels_v2.py"
    with tempfile.TemporaryDirectory(prefix="sarag-chunks-") as temp:
        export = Path(temp) / "chunks.jsonl"
        with export.open("w", encoding="utf-8") as handle:
            for c in chunks:
                row = {
                    "chunk_id": c.chunk_id,
                    "source_id": c.source_id,
                    "text": c.text,
                    "page_number": c.page_number,
                }
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        subprocess.run(
            [
                sys.executable,
                "-I",
                str(mapper),
                "--chunks",
                str(export),
                "--index-build-id",
                index_id,
                "--output",
                str(out),
            ],
            check=True,
            capture_output=True,
        )
    return out / "01_chunk_qrels_proposed.csv"


def _retrieve(
    retriever: ExploratoryRetriever, gold: list[dict[str, Any]]
) -> tuple[dict[str, list[str]], dict[str, list[float]], dict[str, float]]:
    rankings, scores, latency = {}, {}, {}
    for case in gold:
        started = time.perf_counter()
        result = retriever.search(
            {
                "query": case["question_text"],
                "principal_id": PRINCIPAL,
                "build_id": retriever.build_id,
            }
        )
        latency[case["case_id"]] = (time.perf_counter() - started) * 1000
        rankings[case["case_id"]] = [h.chunk_id for h in result.hits]
        scores[case["case_id"]] = [float(h.fused.score) for h in result.hits]
    return rankings, scores, latency


def _case_row(
    case: dict[str, Any],
    ranking: list[str],
    scores: list[float],
    spans: list[Any],
    chunks: dict[str, ExploratoryChunk],
    latency_ms: float,
) -> dict[str, Any]:
    wanted = positive(spans)
    return {
        "case_id": case["case_id"],
        "split": case["split"],
        "expected_action": case["broad_action"],
        "coverage": coverage_class(spans),
        "positive_spans": len(wanted),
        "mapped_positive_spans": sum(s.mapped for s in wanted),
        "retrieved": [
            {"rank": i + 1, "chunk_id": c, "source_id": chunks[c].source_id, "score": scores[i]}
            for i, c in enumerate(ranking)
        ],
        "recall@5": recall_at(ranking, spans, 5),
        "recall@10": recall_at(ranking, spans, 10),
        "evidence_recall@5": evidence_recall_at(ranking, spans, 5),
        "evidence_recall@10": evidence_recall_at(ranking, spans, 10),
        "mrr@10": reciprocal_rank_at(ranking, spans, 10),
        "ndcg@10": ndcg_at(ranking, spans, 10),
        "retrieval_ms": round(latency_ms, 1),
    }


def _groups(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Each group has its own denominator: cases without evidence never join ``eligible_full``."""
    answerable = [r for r in rows if r["expected_action"] in ("ANSWER", "ANSWER_THEN_CLARIFY")]
    groups = {
        "all_positive_with_gold_span": [r["case_id"] for r in rows if r["positive_spans"]],
        "eligible_full_evidence": [r["case_id"] for r in rows if r["coverage"] == "FULL"],
        "partial_evidence": [r["case_id"] for r in rows if r["coverage"] == "PARTIAL"],
        "no_evidence_in_index": [r["case_id"] for r in rows if r["coverage"] == "NONE"],
        "answerable_expected": [r["case_id"] for r in answerable],
    }
    for split in ("DEV", "VAL", "TEST"):
        groups[f"eligible_full_evidence_{split}"] = [
            r["case_id"] for r in rows if r["coverage"] == "FULL" and r["split"] == split
        ]
    return groups


def _answer_case(
    service: BaselineAnswerService,
    case: dict[str, Any],
    spans: list[Any],
    ledger: RequestLedger | None,
    judge_llm: LLMPort | None,
    experiment: str,
    chunks: dict[str, ExploratoryChunk],
) -> dict[str, Any]:
    started = time.perf_counter()
    row: dict[str, Any] = {"case_id": case["case_id"], "split": case["split"]}
    try:
        answer = service.ask(AskRequest(query=case["question_text"]), AUTH)
    except ContractError as exc:
        # The answer service reports every provider fault alike; a spent budget is not a fault.
        if ledger is not None and ledger.entries and ledger.entries[-1]["status"] == "BUDGET_STOP":
            raise BudgetStop("the budget stopped this case") from None
        row.update(action="ERROR", error=str(exc.code))
        row["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return row
    grades = {c: s.grade for s in spans if s.mapped for c in s.chunk_ids}
    cited = [c.anchor.chunk_id for c in answer.citations]
    row.update(
        action=answer.action.value,
        reason=answer.reason_code.value if answer.reason_code else None,
        answer=answer.answer,
        cited_chunks=cited,
        cited_sources=[chunks[c].source_id for c in cited],
        cited_locators=[c.anchor.locator.model_dump(mode="json") for c in answer.citations],
        citation_hits_qrel=sum(grades.get(c, 0) > 0 for c in cited),
        citation_correct=(all(grades.get(c, 0) > 0 for c in cited) if cited else None),
        context_items=answer.diagnostics.context_items,
        repairs=answer.diagnostics.repairs,
        prompt_sha256=answer.diagnostics.prompt_sha256,
        latency_ms=round((time.perf_counter() - started) * 1000, 1),
    )
    if judge_llm is not None:
        if ledger is not None:
            ledger.set_context(experiment, case["case_id"], "judge")
        evidence = [c.excerpt for c in answer.citations] or []
        disclosed = sorted({a for c in cited for a in retriever_disclosed(chunks[c])})
        try:
            verdict = judges.judge_answer(
                judge_llm,
                question=case["question_text"],
                reference=case.get("reference_answer_gold") or "",
                must_include=case.get("must_include") or [],
                must_not_assert=case.get("must_not_assert") or [],
                answer=answer.answer or "(no answer: " + answer.action.value + ")",
                evidence=evidence,
                disclosed_contacts=tuple(disclosed),
            )
            row["judge"] = {
                "correctness": verdict.correctness,
                "groundedness": verdict.groundedness,
                "rationale": verdict.rationale,
                "model": verdict.judge_model,
                "rubric_sha256": verdict.rubric_sha256,
                "kind": "AI_JUDGMENT",
            }
        except Exception as exc:  # the paid answer is kept; the judgment is reported as missing
            row["judge"] = {"error": type(exc).__name__}
    return row


def retriever_disclosed(chunk: ExploratoryChunk) -> frozenset[str]:
    from sarag.domain.knowledge.contacts import published_contacts

    return published_contacts(chunk.text, chunk.publisher)


def _answer_summary(rows: list[dict[str, Any]], gold: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def rate(pick: list[dict[str, Any]], test: Any) -> dict[str, Any]:
        return mean_rate(int(bool(test(r))) for r in pick).as_dict()

    answerable = [
        r for r in rows if gold[r["case_id"]]["broad_action"] in ("ANSWER", "ANSWER_THEN_CLARIFY")
    ]
    abstain = [r for r in rows if gold[r["case_id"]]["broad_action"] == "ABSTAIN"]
    clarify = [r for r in rows if gold[r["case_id"]]["broad_action"] == "CLARIFY"]
    judged = [r for r in rows if "correctness" in (r.get("judge") or {})]
    latencies = [r["latency_ms"] for r in rows if r.get("action") != "ERROR"]
    cited = [r for r in rows if r.get("citation_correct") is not None]
    return {
        "cases": len(rows),
        "actions": dict(Counter(r["action"] for r in rows)),
        "errors": dict(Counter(r["error"] for r in rows if r.get("error"))),
        "abstain_reasons": dict(Counter(r["reason"] for r in rows if r.get("reason"))),
        "supported_answer_rate_answerable": rate(answerable, lambda r: r["action"] == "ANSWER"),
        "over_abstention_answerable": rate(answerable, lambda r: r["action"] == "ABSTAIN"),
        "abstained_when_gold_abstains": rate(abstain, lambda r: r["action"] == "ABSTAIN"),
        "clarify_when_gold_clarifies": rate(clarify, lambda r: r["action"] == "CLARIFY"),
        "citation_all_in_qrels": rate(cited, lambda r: r["citation_correct"]),
        "citation_any_in_qrels": rate(cited, lambda r: r["citation_hits_qrel"] > 0),
        "judge": {
            "kind": "AI_JUDGMENT_NOT_CALIBRATED",
            "judged": len(judged),
            "correctness": dict(Counter(r["judge"]["correctness"] for r in judged)),
            "groundedness": dict(Counter(r["judge"]["groundedness"] for r in judged)),
        },
        "latency_ms": {
            "p50": statistics.median(latencies) if latencies else None,
            "p95": percentile(latencies, 95),
        },
    }


E00_QUESTIONS = {"answerable": "Hồ sơ cần nộp gồm những gì?", "nonsense": "zzzq xxyq qqzz"}


def run_e00(
    embedder: EmbeddingPort,
    backend: str,
    llm: LLMPort,
    llm_name: str,
    ledger: RequestLedger | None,
    out: Path,
) -> dict[str, Any]:
    """E00: synthetic fixtures through the real sandbox build, contract checks only."""
    rag = build_sandbox_rag(build_container(), embedder, llm, [PRINCIPAL])

    def work(name: str) -> dict[str, Any]:
        answer = rag.service.ask(AskRequest(query=E00_QUESTIONS[name]), AUTH)
        return {
            "case_id": name,
            "action": answer.action.value,
            "reason": answer.reason_code.value if answer.reason_code else None,
            "citations": len(answer.citations),
            "trace_id": str(answer.trace_id),
            "prompt_sha256": answer.diagnostics.prompt_sha256,
        }

    path = out / "E00_cases.jsonl"
    persist = lambda row: durable_append(path, row)  # noqa: E731
    if ledger is not None:
        progress = run_cases(ledger, "E00", list(E00_QUESTIONS), work, persist)
    else:
        path.unlink(missing_ok=True)
        for name in E00_QUESTIONS:
            persist(work(name))
        progress = {}
    return {
        "experiment": "E00",
        "benchmark": "NON_BENCHMARK",
        "data": "SYNTHETIC_FIXTURES",
        "embedding_backend": backend,
        "llm": llm_name,
        "build_id": rag.build_id,
        "fixtures": sorted(rag.fixture_names.values()),
        "cases": [json.loads(line) for line in path.read_text("utf-8").splitlines()],
        "progress": progress,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--experiments", default="E0,E1,E2")
    parser.add_argument("--sources", choices=["indexable", "all60"], default="indexable")
    parser.add_argument("--embedder", choices=["test-hashing", "local-model"], required=True)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--llm", choices=["none", "openai", "gemini", "ollama"], default="none")
    parser.add_argument("--model")
    parser.add_argument("--judge", action="store_true")
    parser.add_argument(
        "--generate-for", default="E0,E2", help="experiments that also generate answers"
    )
    parser.add_argument("--run-id", default="local")
    parser.add_argument("--max-requests", type=int, default=30)
    parser.add_argument("--max-tokens", type=int, default=100_000)
    parser.add_argument("--max-usd", type=float, default=5.0)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--min-available-gb", type=float, default=0.0)
    parser.add_argument(
        "--pilot-dev",
        type=int,
        default=0,
        help=(
            "generate only for the first N DEV cases, by ID, with full evidence in every chunk set"
        ),
    )
    parser.add_argument("--fake-llm", action="store_true", help="a recording double, no network")
    parser.add_argument("--cases", help="comma-separated case IDs, for a smoke run")
    args = parser.parse_args()
    if args.sources == "all60" and args.llm != "none":
        parser.error("--sources all60 holds HOLD sources: they never reach an external model")
    if not args.out.resolve().is_relative_to((args.dataset / "review").resolve()):
        parser.error("--out must be under dataset/review (git-ignored)")
    available = _available_gb()
    if available is not None and available < args.min_available_gb:
        print(f"MEMORY_BELOW_LIMIT available={available:.1f}GB", file=sys.stderr)
        return 4
    args.out.mkdir(parents=True, exist_ok=True)

    started_at = datetime.now(UTC).isoformat()
    embedder: EmbeddingPort
    if args.embedder == "local-model":
        embedder = SentenceTransformerEmbedder(
            E5_SMALL, device=args.device, batch_size=args.batch_size
        )
        backend = "LOCAL_MODEL"
    else:
        embedder = HashingTestEmbedder()
        backend = "TEST_DOUBLE"
    manifest: dict[str, Any] = {
        "labels": LABELS,
        "started_at": started_at,
        "argv": sys.argv[1:],
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "sentence_transformers": _version("sentence_transformers"),
            "torch": _version("torch"),
        },
        "code": {
            "contact_rule": RULE_VERSION,
            "note_resolver": NOTE_RESOLVER_VERSION,
            "system_prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        },
        "embedding": {**embedder.spec.model_dump(mode="json"), "backend": backend},
        "fixed_chunks": {
            "chars": FIXED_CHUNK_CHARS,
            "overlap": FIXED_CHUNK_OVERLAP,
            "pin_status": "PROTOCOL_PARAM_NOT_PINNED",
        },
        "structure_chunks": CHUNK_CONFIG.model_dump(mode="json"),
        "llm_requested": {"provider": args.llm, "model": args.model, "fake": args.fake_llm},
        "generation": GenerationConfig().model_dump(mode="json"),
        "context": ContextConfig().model_dump(mode="json"),
        "retrieval": {"top_k": TOP_K, "bm25_k": BM25_K, "dense_k": DENSE_K},
        "pilot_dev": args.pilot_dev,
        "provider_credentials": {n: credential_status(n) for n in ("openai", "gemini", "ollama")},
    }
    manifest["available_gb_at_start"] = None if available is None else round(available, 1)
    manifest["prior_usage"] = PRIOR_USAGE
    run_config = content_id(
        "exploratory_run",
        {
            k: manifest[k]
            for k in ("embedding", "fixed_chunks", "code", "llm_requested", "generation")
        }
        | {"context": manifest["context"], "retrieval": manifest["retrieval"]},
    )
    manifest["config_sha256"] = run_config
    llm: LLMPort | None = None
    guarded: GuardedLLM | None = None
    ledger: RequestLedger | None = None
    if args.llm != "none":
        if not args.model:
            parser.error("--llm needs --model")
        if not args.fake_llm and credential_status(args.llm) == "NOT_CONFIGURED":
            print(f"{args.llm.upper()}_NOT_CONFIGURED", file=sys.stderr)
            return 3
        price = FREE if args.fake_llm or args.llm == "ollama" else PRICES.get(args.model)
        if price is None:
            print(f"NO_PRICE_FOR_{args.model}: only a fake provider may run", file=sys.stderr)
            return 5
        ledger = RequestLedger(
            args.out / "request_ledger.jsonl",
            run_id=args.run_id,
            model=args.model,
            config_hash=run_config,
            limits=Limits(args.max_requests, args.max_tokens, args.max_usd),
            price=price,
        )
        inner: LLMPort = (
            _FakeProvider(args.model)
            if args.fake_llm
            else build_llm(args.llm, args.model, attempts=1)
        )
        guarded = GuardedLLM(
            LedgeredLLM(inner, ledger), max_calls=args.max_requests, max_tokens=args.max_tokens
        )
        llm = guarded
    wanted = [e.strip() for e in args.experiments.split(",") if e.strip()]
    generate_for = {e.strip() for e in args.generate_for.split(",")}
    if "E00" in wanted:
        e00 = run_e00(
            embedder,
            backend,
            llm or ExtractiveTestLLM(),
            f"{llm.spec.provider}/{llm.spec.model_id}" if llm else "TEST_DOUBLE",
            ledger,
            args.out,
        )
        (args.out / "E00.json").write_text(json.dumps(e00, indent=1), "utf-8")
        wanted.remove("E00")
    if wanted:
        gold, gold_sha = _gold(args.dataset)
        if args.cases:
            keep = set(args.cases.split(","))
            gold = [c for c in gold if c["case_id"] in keep]
        corpus = load_corpus(args.dataset)
        entries, ingest = _ingest(corpus, every_source=args.sources == "all60")
        manifest.update(
            corpus_root_sha256=corpus.root_sha256,
            gold_zip_sha256=gold_sha,
            gold_status="AI_REVIEWED_EXPLORATORY",
            sources=ingest,
            parser_runs={e.source_id: r.run.parser_run_id for e, r in entries},
        )
        by_id = {c["case_id"]: c for c in gold}
        indexes: dict[ChunkerKind, tuple[ExploratoryIndex, dict[str, list[Any]]]] = {}
        aggregate: dict[str, Any] = {"labels": LABELS, "experiments": {}}
        all_rows: dict[str, list[dict[str, Any]]] = {}
        all_retrievers: dict[str, Any] = {}
        for experiment in wanted:
            kind, mode = EXPERIMENTS[experiment]
            if kind not in indexes:
                chunks = _chunks(corpus, entries, kind)
                index = ExploratoryIndex(chunks, embedder, dense_backend=backend)  # type: ignore[arg-type]
                csv_path = _map_qrels(
                    args.dataset, chunks, index.index_id, args.out / f"qrels_{kind.value}"
                )
                indexes[kind] = (index, read_qrels(csv_path))
            index, qrels = indexes[kind]
            retriever = ExploratoryRetriever(
                index,
                mode,
                [PRINCIPAL],
                experiment=experiment,  # type: ignore[arg-type]
            )
            rankings, scores, latency = _retrieve(retriever, gold)
            rows = [
                _case_row(
                    case,
                    rankings[case["case_id"]],
                    scores[case["case_id"]],
                    qrels.get(case["case_id"], []),
                    index.chunks,
                    latency[case["case_id"]],
                )
                for case in gold
            ]
            groups = _groups(rows)
            result: dict[str, Any] = {
                "experiment": experiment,
                "chunker": kind.value,
                "retrieval": mode.value,
                "index_id": index.index_id,
                "retrieval_config_hash": retriever.config_hash,
                "chunks": len(index.chunks),
                "sources": len({c.source_id for c in index.chunks.values()}),
                "groups": {name: len(ids) for name, ids in groups.items()},
                "retrieval_metrics": {
                    name: retrieval_summary(rankings, qrels, ids)
                    for name, ids in groups.items()
                    if ids
                },
                "retrieval_ms": {
                    "p50": statistics.median(latency.values()),
                    "p95": percentile(list(latency.values()), 95),
                },
                "case_ids": groups,
            }
            with (args.out / f"retrieval_{experiment}.jsonl").open("w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            aggregate["experiments"][experiment] = result
            all_rows[experiment] = rows
            all_retrievers[experiment] = (retriever, index, qrels)
        stopped = False
        pilot = _pilot_cases(all_rows, args.pilot_dev) if args.pilot_dev else None
        if pilot is not None:
            aggregate["pilot"] = {
                "rule": (
                    "DEV, expected ANSWER, full evidence in every chunk set; first N by case ID"
                ),
                "case_ids": pilot,
                "selected_without_looking_at_results": True,
            }
            for experiment, rows in all_rows.items():
                retriever, index, qrels = all_retrievers[experiment]
                aggregate["experiments"][experiment]["retrieval_pilot"] = retrieval_summary(
                    {r["case_id"]: [x["chunk_id"] for x in r["retrieved"]] for r in rows},
                    qrels,
                    pilot,
                )
        for experiment in all_rows:
            if llm is None or experiment not in generate_for or stopped:
                continue
            retriever, index, qrels = all_retrievers[experiment]
            kind, _mode = EXPERIMENTS[experiment]
            rows_by_case = {r["case_id"]: r for r in all_rows[experiment]}
            service = BaselineAnswerService(
                retriever,
                lambda build=retriever.build_id: build,
                llm,
                disclosed=retriever.disclosed,
            )
            path = args.out / f"answers_{experiment}_{args.llm}.jsonl"
            bound_ledger = ledger
            assert bound_ledger is not None

            def work(
                case_id: str,
                *,
                service=service,
                qrels=qrels,
                bound_ledger=bound_ledger,
                experiment=experiment,
                index=index,
                rows_by_case=rows_by_case,
                kind=kind,
            ) -> dict[str, Any]:
                case = by_id[case_id]
                row = _answer_case(
                    service,
                    case,
                    qrels.get(case_id, []),
                    bound_ledger,
                    llm if args.judge else None,
                    experiment,
                    index.chunks,
                )
                evidence = rows_by_case[case_id]
                return {
                    "run_id": args.run_id,
                    "experiment": experiment,
                    "labels": LABELS,
                    "generation": f"{args.llm}/{args.model}",
                    "embedding_model": embedder.spec.model_id,
                    "chunker": kind.value,
                    "config_sha256": run_config,
                    "corpus_root_sha256": corpus.root_sha256,
                    "gold_zip_sha256": gold_sha,
                    "index_id": index.index_id,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "retrieved": evidence["retrieved"],
                    "coverage": evidence["coverage"],
                    "recall@5": evidence["recall@5"],
                    "recall@10": evidence["recall@10"],
                    **row,
                }

            ids = pilot if pilot is not None else [c["case_id"] for c in gold]
            progress = run_cases(
                bound_ledger,
                experiment,
                ids,
                work,
                lambda row, target=path: durable_append(target, row),
            )
            answers = (
                [json.loads(line) for line in path.read_text("utf-8").splitlines()]
                if path.exists()
                else []
            )
            result = aggregate["experiments"][experiment]
            result["answer_progress"] = progress
            result["answers"] = _answer_summary(answers, by_id)
            stopped = bool(progress["not_started"])
        # E2 against E0 and E1 on the same cases: each chunk set has its own qrels, so only cases
        # fully covered in both are compared.
        aggregate["comparisons"] = _comparisons(aggregate["experiments"], args.out)
        (args.out / "aggregate.json").write_text(
            json.dumps(aggregate, ensure_ascii=False, indent=1), "utf-8"
        )
    if guarded is not None and ledger is not None:
        log = guarded.log
        manifest["outbound"] = {
            "this_process": {
                "calls": log.calls,
                "refused": log.refused,
                "redactions": log.redactions,
                "published_contacts_shown": log.disclosed_contacts,
            },
            "ledger": ledger.usage(),
            "provider": "FAKE" if args.fake_llm else args.llm,
        }
    manifest["finished_at"] = datetime.now(UTC).isoformat()
    (args.out / "run_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8"
    )
    print(json.dumps({"out": str(args.out), "experiments": wanted}, ensure_ascii=False))
    return 0


def _pilot_cases(rows: dict[str, list[dict[str, Any]]], size: int) -> list[str]:
    """Chosen from Gold and coverage only: the same cases for every experiment."""
    tables = [{r["case_id"]: r for r in table} for table in rows.values()]
    ids = sorted(
        c
        for c, r in tables[0].items()
        if r["split"] == "DEV"
        and r["expected_action"] == "ANSWER"
        and all(t[c]["coverage"] == "FULL" for t in tables)
    )
    return ids[:size]


class _FakeProvider:
    """No network. Cites the first evidence block, or grades a judge request."""

    def __init__(self, model: str) -> None:
        self._spec = LLMSpec(
            provider="fake", model_id=model, model_version="fake", backend="TEST_DOUBLE"
        )
        self.delay_s = float(os.environ.get("SARAG_FAKE_DELAY", "0"))

    @property
    def spec(self) -> LLMSpec:
        return self._spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        time.sleep(self.delay_s)
        if "correctness" in request.json_schema.get("required", ()):  # type: ignore[operator]
            text = json.dumps(
                {"correctness": "NOT_ANSWERED", "groundedness": "NOT_APPLICABLE", "rationale": "x"}
            )
        else:
            text = json.dumps({"answer": "Giả [E1].", "citations": ["E1"], "insufficient": False})
        return LLMResponse(text=text, model_id="fake", input_tokens=100, output_tokens=10)


def _comparisons(experiments: dict[str, Any], out: Path) -> dict[str, Any]:
    rows: dict[str, dict[str, dict[str, Any]]] = {}
    for experiment in experiments:
        with (out / f"retrieval_{experiment}.jsonl").open(encoding="utf-8") as handle:
            rows[experiment] = {r["case_id"]: r for r in map(json.loads, handle)}
    comparisons: dict[str, Any] = {}
    for left, right in (("E2", "E0"), ("E2", "E1"), ("E1", "E0")):
        if left not in rows or right not in rows:
            continue
        shared = sorted(
            c
            for c in rows[left]
            if rows[left][c]["coverage"] == "FULL" and rows[right][c]["coverage"] == "FULL"
        )
        entry: dict[str, Any] = {"cases": len(shared), "case_ids": shared}
        for metric in ("recall@5", "recall@10", "evidence_recall@10", "mrr@10", "ndcg@10"):
            entry[metric] = {
                left: mean_rate(rows[left][c][metric] for c in shared).as_dict(),
                right: mean_rate(rows[right][c][metric] for c in shared).as_dict(),
            }
        comparisons[f"{left}_vs_{right}"] = entry
    return comparisons


def _version(module: str) -> str | None:
    try:
        return str(__import__(module).__version__)
    except Exception:
        return None


if __name__ == "__main__":
    raise SystemExit(main())

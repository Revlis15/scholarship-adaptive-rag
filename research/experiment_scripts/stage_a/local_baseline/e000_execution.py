"""E000 owner-bound local semantic builds and Extended Dev retrieval, with no provider egress."""

import argparse
import base64
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import secrets
from statistics import mean, quantiles
import subprocess
import sys
from time import perf_counter, process_time

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")

from psycopg import OperationalError, sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from sarag.adapters.blobstore import LocalBlobStore
from sarag.adapters.gold_release import HISTORICAL_V1, load_gold_catalogs, reconstruct_local_gold_marker
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload, ApprovalPolicy, trusted_keys, verify_allowlist
from sarag.jobs.approve import approve_seal
from sarag.jobs.elt import run_elt
from sarag.jobs.gold_integration import integration_controls, manifest_bytes
from sarag.pipeline.chunkers import Segment, make_chunker
from sarag.pipeline.config import ChunkingConfig, EmbeddingConfig, RetrievalSettings
from sarag.pipeline.embedding import LocalModelEmbedder
from sarag.pipeline.research_runs import (
    MetricObservation, QueryObservation, ResearchOutcome, ResearchSpec, begin_run, finish_run,
)
from sarag.storage.postgres import PgIndexSearch, RagRepository, connect, index_identity

from e000_metrics import METRICS, SERIES, aggregate, evaluate

ROOT = Path(__file__).resolve().parent
CHECKPOINT = ROOT.parent
SNAPSHOT = CHECKPOINT / "dataset_final_acceptance/frozen_evaluation" / HISTORICAL_V1.version
PHASE10B = CHECKPOINT / "local_elt_pilot_phase10b"
sys.path.insert(0, str(PHASE10B))
from run_approved_local_hust_integration import setup_db, stage  # noqa: E402

OWNER = "owner-research-v1"
FINGERPRINT = "76b97f1cdcfd95d73cf02c0998bde331586fa350635718d2c7f4d87d01ceb35a"
CANDIDATE = "45816586d0f2899735f9fd7123539e7abd759eee"
SNAPSHOT_SHA = "e5daef576fdf6946c509f9dd377004bd4e5a461a12e1272a26b0ba1df951e9c4"
QREL_SHA = "481d222bf9988b6975e5c854b576d1069f507e4b968f44d0ec6fc905bcf374da"
PACKAGE_SHA = "60d149abb7b00315707dfbe39a6ae048b95622bb41ac270df02bea5aaafb5392"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
PROTOCOL = "SL26_DOC_E000_V1"
PROTOCOL_TAPE = "de179bd708e65fd5765add8a1b58147ef09da356d4da05225bdc977778f797ff"
APPROVED = {
    "strict": ("STRICT_VERIFIED", 90, "387b0d08c5f9abf78deed3e04201d3b36e3028f477e504345ca13c4ce31cf732"),
    "extended": ("EXTENDED_INTERNAL", 105, "c5480385f016a4e97fb24119cff73cf78d81fbae511e2ecfd3d77d5e9166057a"),
}


def check(path, digest):
    data = path.read_bytes()
    if sha256_hex(data) != digest:
        raise ValueError(f"checksum mismatch: {path.name}")
    return data


def verify_tape(root, file, digest=None):
    tape = check(root / file, digest) if digest else (root / file).read_bytes()
    results = {}
    for line in tape.decode().splitlines():
        expected, path = line.split("  ", 1)
        checked = (root / path).resolve()
        assert checked.is_relative_to(root.resolve()) and path not in results
        check(checked, expected)
        results[path] = expected
    return results


def save(path, data):
    with path.open("xb") as handle:
        handle.write(canonical_json(data))


def controls():
    package = ROOT / "E000_UNSIGNED_RUNTIME"
    assert len(verify_tape(package, "SHA256SUMS.txt", PACKAGE_SHA)) == 9
    assert len(check(SNAPSHOT / "SHA256SUMS.txt", SNAPSHOT_SHA).splitlines()) == 250
    assert len(check(SNAPSHOT / "golden_evidence/QREL_FROZEN_COMPATIBILITY_OVERLAY.jsonl", QREL_SHA).splitlines()) == 195
    catalogs = load_gold_catalogs(SNAPSHOT, reconstruct_local_gold_marker(
        (CHECKPOINT / "medallion_remediation/GOLD_SYNC_RECEIPTS.json").read_bytes()), HISTORICAL_V1.marker_generation)
    for name, (label, count, digest) in APPROVED.items():
        root = package / name
        data = check(root / "allowlist-v2.unsigned.json", digest)
        assert data == canonical_json(json.loads(data))
        payload = AllowlistPayload.model_validate_json(data)
        assert payload.approval_epoch == 3
        assert payload.issued_at == datetime(2026, 12, 8, 14, tzinfo=UTC)
        assert payload.expires_at == datetime(2026, 12, 15, 14, tzinfo=UTC)
        assert payload.issued_at <= datetime.now(UTC) < payload.expires_at
        catalog = catalogs[label]
        manifest, base, original = integration_controls(
            catalog, issued_at=payload.issued_at, expires_at=payload.expires_at, epoch=3,
        )
        binding = payload.binding
        raw_manifest = check(root / "manifest.json", binding.manifest_sha256)
        assert raw_manifest == manifest_bytes(manifest) and len(manifest.documents) == count
        assert payload.entries == original.entries and payload.parsers == original.parsers
        config = base.model_copy(update={
            "pipeline_id": f"e000-fixed-dense-multilingual-e5-small-{name}",
            "chunking": ChunkingConfig(strategy="fixed_size", size_chars=1200, overlap_chars=0),
            "embedding": EmbeddingConfig(
                provider="sentence_transformers", model_id="intfloat/multilingual-e5-small", revision=REVISION,
                dimension=384, max_seq_length=512, query_prefix="query: ", passage_prefix="passage: ", batch_size=4,
            ),
            "retrieval": RetrievalSettings(mode="dense", dense_k=50, top_k=10),
        })
        assert (root / "pipeline.json").read_bytes() == canonical_json(config.model_dump(mode="json"))
        assert config.config_hash == binding.pipeline_config_hash
        assert binding.index_id == f"sl26-e000-fixed-e5s-{name}-v1"
        assert binding.manifest_key == original.binding.manifest_key
        assert payload.corpus_label == catalog.elt_corpus_label and payload.namespace == original.namespace
        assert payload.corpus_class == "research" and payload.remote_embedding is None
        spec = ResearchSpec.model_validate_json((root / "experiment.json").read_bytes())
        assert spec.pipeline == config and spec.split == "dev" and spec.projection == name
        yield name, (catalog, manifest, raw_manifest, config, payload, spec)


def stats(values):
    if not values:
        return None
    percent = quantiles(values, n=100, method="inclusive") if len(values) > 1 else [values[0]] * 99
    return {"count": len(values), "min": min(values), "max": max(values), "mean": mean(values),
            "p50": percent[49], "p95": percent[94]}


def build(name, control, envelope, keys, admin, migrator, runtime, receipt):
    from e000_model_preflight import memory

    catalog, manifest, raw_manifest, config, payload, _ = control
    binding = payload.binding
    evidence = receipt["indexes"][name] = {"index_id": binding.index_id, "state": "STARTED"}
    urls, environment = setup_db(admin, migrator, "sl_e000_" + name)
    save(runtime / f"{name}.private-connections.json", urls)
    owner = verify_allowlist(envelope, keys, corpus_label=catalog.elt_corpus_label, min_epoch=3)
    assert owner.digest == APPROVED[name][2]
    owner.check_run(
        manifest_key=binding.manifest_key, manifest_sha256=sha256_hex(raw_manifest),
        corpus_label=catalog.elt_corpus_label, pipeline_config_hash=config.config_hash, index_id=binding.index_id,
    )
    work = runtime / name
    derived = work / "derived"
    derived.mkdir(parents=True)
    store = LocalBlobStore(derived)
    with connect(urls["rag"]) as writer:
        repo = RagRepository(writer)
        floor, revoked = repo.revocations()
        ApprovalPolicy(owner, source=repo, min_epoch=3).assert_active()
        raw, parser = stage(work / "input", name, catalog, manifest, raw_manifest, owner, repo)
    assert floor == 0 and not revoked
    with connect(urls["approver"]) as approver:
        approval = approve_seal(
            approver, allowlist_bytes=envelope, keys=keys, manifest_bytes=raw_manifest,
            manifest_key=binding.manifest_key, config=config, index_id=binding.index_id, min_epoch=3,
        )
    assert approval.recorded and approval.documents == len(catalog.bindings)
    timings = {"embedding_milliseconds": [], "total_elapsed_seconds": None}
    failures = []

    def log(level, event, **fields):
        if event == "embed DONE":
            timings["embedding_milliseconds"].append(fields["ms"])
        if level in ("ERROR", "WARNING"):
            failures.append({k: v for k, v in fields.items() if k in ("document_id", "step", "reason", "error")})

    model = LocalModelEmbedder(config.embedding)
    before = memory()
    started = perf_counter()
    cpu = process_time()
    with connect(urls["rag"]) as writer:
        repo = RagRepository(writer)
        run = run_elt(
            store=store, raw_store=raw, repo=repo, manifest_key=binding.manifest_key,
            config=config, embedder=model, index_id=binding.index_id, allowlist=owner,
            policy=ApprovalPolicy(owner, source=repo, min_epoch=3),
            parsers={"application/json": parser}, log=log,
        )
    timings["total_elapsed_seconds"] = perf_counter() - started
    timings["process_cpu_seconds"] = process_time() - cpu
    timings["process_cpu_mean_percent_one_core"] = 100 * timings["process_cpu_seconds"] / timings["total_elapsed_seconds"]
    timings["embed_stage_seconds_rounded"] = sum(timings.pop("embedding_milliseconds")) / 1000
    timings["remaining_pipeline_seconds_approx"] = max(0.0, timings["total_elapsed_seconds"] - timings["embed_stage_seconds_rounded"])
    evidence.update(run=asdict(run), failures=failures)
    assert run.status == "SUCCEEDED" and run.index_state == "SEALED"
    assert run.counts["documents:indexed"] == len(manifest.documents)
    assert model._inner is not None
    inner = model._inner
    assert inner._model.device.type == "cpu"
    pkey = payload.parsers["application/json"]
    ids = set()
    docs = set(catalog.bindings)
    chunk_lengths, token_lengths = [], []
    with connect(urls["reader"]) as conn:
        reader = PgIndexSearch(conn, binding.index_id)
        assert reader.state == "SEALED" and reader.corpus_label == payload.corpus_label
        assert reader.binding_sha256 == approval.binding_sha256
        assert reader.binding["manifest_sha256"] == binding.manifest_sha256
        assert reader.binding["pipeline_config_hash"] == config.config_hash
        assert reader.binding["namespace"] == payload.namespace
        assert reader.model_key == config.embedding.model_key and reader._dim == 384
        assert reader.member_digest is not None and reader.member_digest == reader.members_digest_now()
        assert reader.content_digest is not None and reader.content_digest == reader.content_digest_now()
        assert conn.execute("SELECT status,manifest_sha256,pipeline_config_hash,index_id FROM rag.ingestion_runs WHERE run_id=%s",
                            (run.run_id,)).fetchone() == (
            "SUCCEEDED", binding.manifest_sha256, config.config_hash, binding.index_id)
        registry = {row[0]: row[1:] for row in conn.execute(
            "SELECT d.document_id,d.source_sha256,d.metadata,s.parser_key,m.added_run::text"
            " FROM rag.index_members m JOIN rag.chunk_sets s USING(chunk_set_id)"
            " JOIN rag.documents d USING(document_id) WHERE m.index_id=%s", (binding.index_id,),
        )}
        assert set(registry) == docs and len(registry) == len(manifest.documents)
        chunker = make_chunker(config.chunking)
        for doc in manifest.documents:
            assert registry[doc.document_id] == (
                doc.sha256, doc.metadata.model_dump(mode="json", exclude_none=True), pkey, run.run_id,
            )
            segments = parser.import_segments(check(work / "input" / doc.raw_key, doc.sha256), doc.document_id)
            body = store.read(f"parsed/{doc.sha256}/{pkey}.json")
            assert json.loads(body)["segments"] == segments
            assert conn.execute(
                "SELECT artifact_sha256 FROM rag.parsed_documents WHERE source_sha256=%s AND parser_key=%s",
                (doc.sha256, pkey),
            ).fetchone() == (sha256_hex(body),)
            chunks = chunker.chunk(doc.document_id, pkey, [
                Segment(s["text"], s["locator"], s["kind"], tuple(s["section_path"])) for s in segments
            ])
            expected = {c.chunk_id: c for c in chunks}
            assert expected and not ids.intersection(expected)
            assert reader.authorize(list(expected), [doc.document_id]) == (set(expected), {doc.document_id})
            assert reader.hydrate(list(expected)) == expected
            ids.update(expected)
            chunk_lengths.extend(len(c.text) for c in chunks)
            token_lengths.extend(len(t) for t in inner._model.tokenizer(
                [config.embedding.passage_prefix + c.text for c in chunks], truncation=False,
            )["input_ids"])
        vectors = conn.execute(
            "SELECT e.chunk_id,vector_dims(e.embedding),vector_norm(e.embedding)"
            " FROM rag.chunk_embeddings e JOIN rag.chunks c USING(chunk_id)"
            " JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s AND e.model_key=%s",
            (binding.index_id, reader.model_key),
        ).fetchall()
        assert len(vectors) == len(ids) and {cid for cid, _, _ in vectors} == ids
        assert all(n == 384 and math.isfinite(norm) and abs(norm - 1) < 1e-6 for _, n, norm in vectors)
        assert inner.embedded_inputs == len(ids)
        assert inner.truncated_inputs == sum(n > 512 for n in token_lengths)
        relation_sizes = dict(conn.execute(
            "SELECT relname,pg_total_relation_size(oid) FROM pg_class WHERE relnamespace='rag'::regnamespace"
            " AND relname IN ('index_members','chunks','chunk_embeddings','chunk_sets','documents')"
        ).fetchall())
        vector_indexes = conn.execute(
            "SELECT c.relname,pg_relation_size(c.oid) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid"
            " JOIN pg_am am ON c.relam=am.oid"
            " WHERE i.indrelid='rag.chunk_embeddings'::regclass AND am.amname='hnsw'"
        ).fetchall()
        evidence.update({
            "state": "SEALED_VERIFIED", "index_identity": index_identity(reader.binding_sha256, reader.member_digest),
            "binding_sha256": reader.binding_sha256, "member_digest": reader.member_digest,
            "content_digest": reader.content_digest, "documents": len(docs), "chunks": len(ids),
            "vectors": len(vectors), "model_key": reader.model_key, "manifest_sha256": binding.manifest_sha256,
            "sanitized_locator_round_trip": "EXACT", "signature_sha256": sha256_hex(envelope),
            "owner_payload_sha256": owner.digest, "environment": environment, "timing": timings,
            "chunk_characters": stats(chunk_lengths), "document_input_tokens": stats(token_lengths),
            "truncated_chunks": inner.truncated_inputs, "truncation_rate": inner.truncated_inputs / len(ids),
            "memory_before": before, "memory_after": memory(),
            "storage_relation_bytes": relation_sizes, "hnsw_index_bytes": dict(vector_indexes),
            "database_bytes": conn.execute("SELECT pg_database_size(current_database())").fetchone()[0],
        })
    return urls, docs, model, owner


def evidence_inputs(extended_members):
    wanted = {"benchmark/extended/GOLDEN_CORE.jsonl", "benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl"}
    sums = dict((name, h) for line in check(SNAPSHOT / "SHA256SUMS.txt", SNAPSHOT_SHA).decode().splitlines()
                for h, name in [line.split("  ", 1)] if name in wanted)
    assert set(sums) == wanted
    dev = {}
    for line in check(SNAPSHOT / "benchmark/extended/GOLDEN_CORE.jsonl", sums["benchmark/extended/GOLDEN_CORE.jsonl"]).splitlines():
        row = json.loads(line)
        if row["frozen_split"] != "DEVELOPMENT":
            continue
        qid = row["question_id"]
        assert qid not in dev and row["question"].strip() and set(row["required_source_ids"]) <= extended_members
        dev[qid] = row["question"], [f"answer_kind:{row['answer_kind']}", f"cohort:{row['retrieval_cohort']}"]
    assert len(dev) == 73
    qrels = {qid: {} for qid in dev}
    for line in check(SNAPSHOT / "benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl",
                      sums["benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl"]).splitlines():
        row = json.loads(line)
        qid, doc, grade = row["qid"], row["docid"], row["relevance"]
        if qid in dev:
            assert doc not in qrels[qid] and doc in extended_members and grade in (0, 1, 2, 3)
            assert grade == max(link["grade"] for link in row["lineage"])
            qrels[qid][doc] = grade
    return dev, qrels, sums


def evaluate_dev(ext, control, record, resources, environment):
    from e000_model_preflight import memory

    urls, members, model, owner = ext
    _, _, _, config, _, spec = control
    dev, qrels, files = evidence_inputs(members)
    spec = spec.model_copy(update={"metric_protocol": PROTOCOL})
    run_path = begin_run(
        ROOT / "official_e000", spec, source_commit=CANDIDATE,
        index_identity=record["index_id"] + "@" + record["index_identity"],
        execution_environment=environment | {"input_projections_sha256": files},
        reproduction_command=["pwsh", "-File", "run_e000_local.ps1", "-Attempt", "<new-attempt-id>"],
    )
    resources["registry_run"] = str(run_path.relative_to(ROOT))
    data, observations, errors = [], [], []
    start_cpu, start_wall = process_time(), perf_counter()
    before = memory()
    try:
        with (run_path / "rankings.jsonl").open("xb") as out, connect(urls["reader"]) as conn:
            conn.execute("SET enable_indexscan=off")
            conn.execute("SET enable_bitmapscan=off")
            reader = PgIndexSearch(conn, record["index_id"])
            assert reader.state == "SEALED" and reader.members_digest_now() == reader.member_digest
            assert reader.content_digest_now() == reader.content_digest == record["content_digest"]
            doc_map = dict(conn.execute(
                "SELECT c.chunk_id,c.document_id FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id)"
                " WHERE m.index_id=%s", (record["index_id"],),
            ))
            assert len(doc_map) == record["chunks"]
            policy = ApprovalPolicy(owner, source=RagRepository(conn), min_epoch=3)
            policy.assert_active()
            for synthetic in ("synthetic search warmup", "kiểm tra truy vấn khởi động", "synthetic final warmup"):
                assert len(reader.search_dense(model.embed_query(synthetic), 50)) == min(50, len(doc_map))
            for qid, (query, groups) in dev.items():
                try:
                    policy.assert_active()
                    start = perf_counter()
                    query_vec = model.embed_query(query)
                    encoded = perf_counter()
                    ranked = reader.search_dense(query_vec, config.retrieval.dense_k)
                    searched = perf_counter()
                    assert len(ranked) == min(50, len(doc_map))
                    assert len({cid for cid, _ in ranked}) == len(ranked)
                    assert all(math.isfinite(score_value) and cid in doc_map for cid, score_value in ranked)
                    ranked_ids = [cid for cid, _ in ranked]
                    ranked_docs = [doc_map[cid] for cid in ranked_ids]
                    source_ids = set(ranked_docs)
                    assert all(a[1] >= b[1] for a,b in zip(ranked, ranked[1:]))
                    assert reader.authorize(ranked_ids, sorted(source_ids)) == (set(ranked_ids), source_ids)
                    policy.assert_active()
                    complete = perf_counter()
                    assert model._inner is not None
                    query_tokens = len(model._inner._model.tokenizer(
                        [config.embedding.query_prefix + query], truncation=False,
                    )["input_ids"][0])
                    diagnostics = evaluate(ranked_docs, qrels[qid])
                    chunk_rows = [{"chunk_id": cid, "document_id": doc_map[cid], "cosine": value,
                                   "judgment": qrels[qid].get(doc_map[cid], "UNJUDGED")}
                                  for cid, value in ranked]
                    row = {"qid": qid, "groups": groups, "status": "OK", "chunk_top50": chunk_rows,
                           "chunk_top10": chunk_rows[:config.retrieval.top_k], "series": diagnostics,
                           "positive_qrel_count": sum(v > 0 for v in qrels[qid].values()),
                           "query_tokens_before_truncation": query_tokens,
                           "qrels": qrels[qid], "latency_ms": {
                               "encode": (encoded - start) * 1000, "sql": (searched - encoded) * 1000,
                               "encode_search_authorize": (complete - start) * 1000}}
                    data.append(row)
                    observations.append(QueryObservation(qid=qid, groups=groups, metrics={
                        f"{series}/{key}": MetricObservation(value=value if value is not None else "N/A", direction="higher")
                        for series, measures in diagnostics.items() for key, value in measures["metrics"].items()
                    }, details={"latency_ms": row["latency_ms"],
                                "unique_depth": {s: v["unique_depth"] for s, v in diagnostics.items()}}))
                    out.write(canonical_json(row) + b"\n")
                    out.flush()
                except Exception as error:
                    errors.append(f"{qid}:{type(error).__name__}")
                    out.write(canonical_json({"qid": qid, "status": "FAILED",
                                              "failure_type": type(error).__name__}) + b"\n")
                    raise
    finally:
        complete_run = len(data) == 73 and not errors
        metrics = {
            name: aggregate([row["series"][name]["metrics"] for row in data])
            for name in SERIES
        }
        diagnostics = {}
        for name in SERIES:
            entries = [r["series"][name] for r in data]
            total_chunks = sum(x["chunk_count"] for x in entries)
            total_docs = sum(x["unique_depth"] for x in entries)
            diagnostics[name] = {
                "unique_depth": stats([x["unique_depth"] for x in entries]),
                "duplicate_rate_micro": 1 - total_docs / total_chunks if total_chunks else None,
                "unjudged_chunk_rate": sum(x["unjudged_chunks"] for x in entries) / total_chunks if total_chunks else None,
                "unjudged_document_rate": sum(x["unjudged_documents"] for x in entries) / total_docs if total_docs else None,
            }
        latency = {key: stats([r["latency_ms"][key] for r in data])
                   for key in ("encode", "sql", "encode_search_authorize")}
        query_tokens = [r["query_tokens_before_truncation"] for r in data]
        elapsed, cpu_used = perf_counter() - start_wall, process_time() - start_cpu
        summary = {"status": "COMPLETED" if complete_run else "INCOMPLETE_NO_OFFICIAL_METRICS",
                   "expected": 73, "successful": len(data), "failed": errors,
                   "no_positive_qrel": sum(r["positive_qrel_count"] == 0 for r in data),
                   "metrics": metrics if complete_run else {}, "diagnostic": diagnostics,
                   "latency_ms": latency, "delta_parent": "N/A", "delta_e000": "N/A",
                   "evaluation": {"source_commit": CANDIDATE, "split": "DEVELOPMENT", "projection": "extended",
                                  "projection_files_sha256": files, "metric_protocol": PROTOCOL},
                   "memory_before": before, "memory_after": memory(),
                   "query_input_tokens": stats(query_tokens),
                   "truncated_queries": sum(n > 512 for n in query_tokens),
                   "cpu_seconds": cpu_used, "wall_seconds": elapsed,
                   "process_cpu_mean_percent_one_core": 100 * cpu_used / elapsed}
        save(run_path / "metrics.json", summary)
        finish_run(run_path, ResearchOutcome(
            status="COMPLETED" if complete_run else "FAILED",
            metrics={f"{s}/{k}": MetricObservation(
                value=(v["value"] if v["value"] is not None else "N/A") if complete_run else "NOT_RUN",
                direction="higher", numerator=v["numerator"] if complete_run else None,
                denominator=v["denominator"] if complete_run else None,
            ) for s, group in metrics.items() for k, v in group.items()},
            per_query_results=observations, resource_usage={"latency_ms": latency, "cpu_seconds": summary["cpu_seconds"],
                "memory_after": summary["memory_after"], "generation_tokens": "N/A", "paid_api_cost": "N/A"},
            errors=errors, limitations=["DEV only", "Frozen QRELs do not adjudicate unjudged hits",
                                       "CPU single worker, warm model", "No generation"],
            decision="KEEP_AS_E000_BASELINE" if complete_run else "HOLD_INCOMPLETE",
            next_experiment=None,
        ))
        resources["evaluation"] = summary
    assert complete_run


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--owner-dir", required=True, type=Path)
    ap.add_argument("--runtime", type=Path)
    ap.add_argument("--pre-sign", action="store_true")
    ap.add_argument("--receipt", type=Path)
    args = ap.parse_args()
    assert __debug__
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == CANDIDATE
    public = (args.owner_dir / "owner.ed25519.pub").read_text(encoding="ascii").strip()
    assert sha256_hex(base64.urlsafe_b64decode(public + "=")) == FINGERPRINT
    keys = trusted_keys(f"{OWNER}={public}")
    configs = dict(controls())
    assert set(configs["strict"][0].bindings) < set(configs["extended"][0].bindings)
    if args.pre_sign:
        print("Both exact manifests, pipeline bindings and canonical unsigned approval payloads verified.")
        return
    protocol_tape = verify_tape(ROOT, "E000_METRIC_PROTOCOL_SHA256SUMS.txt", PROTOCOL_TAPE)
    assert json.loads((ROOT / "e000_synthetic_evaluator_receipt.json").read_bytes())["status"] == "PASS"
    preflight = json.loads((ROOT / "e000_model_preflight_receipt.json").read_bytes())
    assert preflight["status"] == "PASS_REAL_MODEL_CPU_OFFLINE_SYNTHETIC" and preflight["revision"] == REVISION
    check(ROOT / "e000-runtime-packages.lock.txt", preflight["dependency_lock_sha256"])
    assert all(importlib.metadata.version(name) == version for name, version in preflight["versions"].items())
    from e000_model_preflight import cache_identity, pin_cpu
    pin_cpu()
    hashes, _ = cache_identity()
    assert hashes == preflight["files_sha256"]
    envelopes = {name: (args.owner_dir / f"e000-{name}.epoch3.signed.json").read_bytes() for name in APPROVED}
    for name, data in envelopes.items():
        verified = verify_allowlist(data, keys, corpus_label=configs[name][4].corpus_label, min_epoch=3)
        assert verified.digest == APPROVED[name][2]
    admin = os.environ["E000_ADMIN_URL"]
    assert conninfo_to_dict(admin)["host"] == "127.0.0.1"
    migrator = secrets.token_hex(24)
    receipt = {"status": "STARTED", "indexes": {}, "candidate": CANDIDATE, "protocol": protocol_tape,
               "container": os.environ["E000_CONTAINER"], "started_at": datetime.now(UTC).isoformat()}
    try:
        with connect(admin) as conn:
            assert conn.execute("SELECT container FROM public.e000_local_cluster").fetchone() == (
                os.environ["E000_CONTAINER"],
            )
            conn.execute(sql.SQL("CREATE ROLE sl_migrator LOGIN CREATEROLE PASSWORD {}").format(sql.Literal(migrator)))
            conn.execute("REVOKE CONNECT ON DATABASE postgres, template1 FROM PUBLIC")
        save(args.runtime / "admin.private-connections.json", {"admin": admin, "migrator_password": migrator})
        strict = build("strict", configs["strict"], envelopes["strict"], keys, admin, migrator, args.runtime, receipt)
        print("Strict control sealed and independently read back.", flush=True)
        del strict  # Release the CPU model before loading the Extended build.
        extended = build("extended", configs["extended"], envelopes["extended"], keys, admin, migrator, args.runtime, receipt)
        print("Extended sealed and independently read back.", flush=True)
        strict_conn = json.loads((args.runtime / "strict.private-connections.json").read_bytes())["reader"]
        for ours, other in ((strict_conn, extended[0]["reader"]), (extended[0]["reader"], strict_conn)):
            foreign_db = conninfo_to_dict(other)["dbname"]
            with connect(ours) as conn:
                assert conn.execute(
                    "SELECT has_database_privilege(%s,'CONNECT'),has_database_privilege('postgres','CONNECT'),"
                    "has_database_privilege('template1','CONNECT')", (foreign_db,),
                ).fetchone() == (False, False, False)
            try:
                with connect(make_conninfo(**(conninfo_to_dict(ours) | {"dbname": foreign_db}))):
                    raise AssertionError("cross-database access accepted")
            except OperationalError as error:
                assert error.sqlstate == "42501" or (error.sqlstate is None and "permission denied for database" in str(error))
        receipt["cross_database_denials"] = 2
        receipt["restricted_reader_maintenance_connect_denied"] = True
        evaluate_dev(extended, configs["extended"], receipt["indexes"]["extended"], receipt, {
            "device": "CPU", "threads": 4, "interop_threads": 1, "local_only": True,
            "platform": platform.platform(), "model_dependencies": preflight["versions"],
            "dependency_lock_sha256": sha256_hex((ROOT / "e000-runtime-packages.lock.txt").read_bytes()),
            "database": receipt["indexes"]["extended"]["environment"], "metric_freeze_sha256": protocol_tape,
            "query_mode": "pgvector exact cosine, index/bitmap scans disabled, tie by chunk ID",
        })
        receipt["status"] = "PHASE11_E000_DEV_BASELINE_VERIFIED"
    except Exception as error:
        trace = error.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        receipt["status"] = "STOPPED_BEFORE_OFFICIAL_ACCEPTANCE"
        receipt["error_type"] = type(error).__name__
        receipt["error_location"] = f"{Path(trace.tb_frame.f_code.co_filename).name}:{trace.tb_lineno}"
        print(f"Stopped at {receipt['error_location']}: {type(error).__name__}", file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        receipt["finished_at"] = datetime.now(UTC).isoformat()
        save(args.receipt, receipt)


if __name__ == "__main__":
    main()

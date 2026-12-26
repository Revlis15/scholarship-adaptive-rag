"""Signed Wave 1 research only. Reuse the checked Extended E000 chunk and vector artifacts."""

import argparse
import base64
from dataclasses import asdict
from datetime import UTC, datetime
import importlib.metadata
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter, process_time
from unittest.mock import patch
from uuid import uuid4

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")
OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
sys.path[:0] = [str(ROOT), str(ROOT / "wave1")]

from psycopg.conninfo import conninfo_to_dict, make_conninfo
from e000_execution import CANDIDATE, FINGERPRINT, OWNER, check, controls, evidence_inputs, save, stats, verify_tape
from e000_metrics import METRICS, SERIES, aggregate, evaluate
from sarag.adapters.blobstore import LocalBlobStore
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload, ApprovalPolicy, trusted_keys, verify_allowlist
from sarag.jobs.approve import approve_seal
from sarag.jobs.elt import run_elt
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.embedding import LocalModelEmbedder
from sarag.pipeline.retrieval import rrf
from sarag.storage.postgres import PgIndexSearch, RagRepository, connect, index_identity
from wave1 import BASE, baseline, independently_score, paired

APPROVED = {
    "E001L": ("8b33525d06cb5b1d524712704002bf0e10e78c6404657354488c839347f6188e", "bm25"),
    "E002R": ("587952de4c917d62c3ba14fae183eeaf59fb0e15f8c2d85765717f11cb1a3f63", "hybrid_rrf"),
}
MANIFEST = "f777e6a8774d77961f8197260c6af6800510ef2718477f96746908d214ca6556"


def read_json(path):
    return json.loads(path.read_bytes())


def packages(base_control):
    catalog, manifest, body, base, original, _ = base_control
    assert len(manifest.documents) == len(catalog.bindings) == 105 and sha256_hex(body) == MANIFEST
    for eid, (digest, mode) in APPROVED.items():
        folder = ROOT / "wave1" / eid
        unsigned = folder / "allowlist-v2.unsigned.json"
        data = check(unsigned, digest)
        payload = AllowlistPayload.model_validate_json(data)
        assert data == canonical_json(payload.model_dump(mode="json", by_alias=True))
        assert payload.entries == original.entries and payload.parsers == original.parsers
        assert payload.namespace == original.namespace and payload.corpus_label == original.corpus_label
        assert payload.corpus_class == "research" and payload.remote_embedding is None
        assert payload.binding.index_id == f"sl26-wave1-{eid.lower()}-e5s-extended-v1"
        assert payload.approval_epoch == 4 and payload.expires_at == datetime(2026, 12, 15, 14, tzinfo=UTC)
        assert payload.issued_at <= datetime.now(UTC) < payload.expires_at
        assert check(folder / "manifest.json", MANIFEST) == body
        config = PipelineConfig.load(folder / "pipeline.json")
        assert (folder / "pipeline.json").read_bytes() == canonical_json(config.model_dump(mode="json"))
        assert config.config_hash == payload.binding.pipeline_config_hash
        assert payload.binding.manifest_key == original.binding.manifest_key and payload.binding.manifest_sha256 == MANIFEST
        assert config == base.model_copy(update={
            "pipeline_id": f"wave1-{eid.lower()}-extended",
            "retrieval": base.retrieval.model_copy(update={"mode": mode}),
        })
        assert config.retrieval.model_dump() == {
            "mode": mode, "bm25_k": 50, "dense_k": 50, "top_k": 10,
            "rrf_k": 60, "bm25_k1": 1.2, "bm25_b": 0.75,
        }
        yield eid, unsigned, digest, config, payload


def verify_baseline(urls, base_receipt, base_configs, owner_dir, keys):
    evidence = {}
    for name, (_, _, manifest, config, payload, _) in base_configs.items():
        signature = (owner_dir / f"e000-{name}.epoch3.signed.json").read_bytes()
        approved = verify_allowlist(signature, keys, corpus_label=payload.corpus_label, min_epoch=3)
        expected = base_receipt["indexes"][name]
        assert approved.digest == expected["owner_payload_sha256"] and approved.payload == payload
        assert sha256_hex(signature) == expected["signature_sha256"]
        index = payload.binding.index_id
        approved.check_run(manifest_key=payload.binding.manifest_key, manifest_sha256=sha256_hex(manifest),
                           corpus_label=payload.corpus_label, pipeline_config_hash=config.config_hash, index_id=index)
        with connect(urls[name]["reader"]) as conn:
            conn.execute("SET default_transaction_read_only=on")
            policy = ApprovalPolicy(approved, source=RagRepository(conn), min_epoch=3)
            policy.assert_active()
            reader = PgIndexSearch(conn, index)
            assert reader.state == "SEALED" and reader.binding_sha256 == expected["binding_sha256"]
            assert reader.content_digest == reader.content_digest_now() == expected["content_digest"]
            assert reader.member_digest == reader.members_digest_now() == expected["member_digest"]
            assert reader.model_key == expected["model_key"] == config.embedding.model_key
            chunk_ids = [item[0] for item in conn.execute(
                "SELECT c.chunk_id FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id)"
                " WHERE m.index_id=%s ORDER BY c.chunk_id LIMIT 1", (index,),
            )]
            assert len(chunk_ids) == 1 and reader.authorize(chunk_ids, [])[0] == set(chunk_ids)
            repo = RagRepository(conn)
            floor, revoked = repo.revocations()
            evidence[name] = {
                "floor": floor, "revoked": sorted(revoked), "epoch3_reader_authorization": "PASS",
                "index_id": index, "identity": index_identity(reader.binding_sha256, reader.member_digest),
                "content_digest": reader.content_digest, "member_digest": reader.member_digest,
            }
            assert evidence[name]["identity"] == expected["index_identity"]
    return evidence


def seal(urls, runtime, base, config, approved, envelope, keys, reference):
    catalog, _, body, _, _, _ = base
    binding = approved.payload.binding
    kw = dict(manifest_key=binding.manifest_key, config=config, index_id=binding.index_id)
    with connect(urls["approver"]) as conn:
        approval = approve_seal(conn, allowlist_bytes=envelope, keys=keys, manifest_bytes=body, min_epoch=4, **kw)
    shared = runtime / "extended"
    reader_path = GoldEltInputStore(shared / "input", catalog, binding.manifest_key)
    parser = GoldJsonImporter(catalog)
    store = LocalBlobStore(shared / "derived")
    elapsed = perf_counter()
    with connect(urls["rag"]) as writer:
        repo = RagRepository(writer)
        model = LocalModelEmbedder(config.embedding)
        with patch.object(model, "embed_documents", side_effect=AssertionError("unexpected document cache miss")) as embed:
            elt = run_elt(store=store, raw_store=reader_path, repo=repo, allowlist=approved,
                          embedder=model, policy=ApprovalPolicy(approved, source=repo, min_epoch=4),
                          parsers={"application/json": parser}, log=lambda *a, **k: None, **kw)
            assert embed.call_count == 0, f"document cache miss ({embed.call_count})"
    assert elt.status == "SUCCEEDED" and elt.index_state == "SEALED", asdict(elt)
    assert elt.counts["chunk:REUSED"] == elt.counts["embed:REUSED"] == elt.counts["documents:indexed"] == 105
    with connect(urls["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        ApprovalPolicy(approved, source=RagRepository(conn), min_epoch=4).assert_active()
        r = PgIndexSearch(conn, binding.index_id)
        assert r.state == "SEALED" and r.binding_sha256 == approval.binding_sha256
        assert r.binding["pipeline_config_hash"] == config.config_hash
        assert r.model_key == config.embedding.model_key and r.chunking_hash == config.chunking.config_hash
        assert r.member_digest == r.members_digest_now() == reference["member_digest"]
        assert r.content_digest == r.content_digest_now() == reference["content_digest"]
        count = conn.execute(
            "SELECT count(DISTINCT c.document_id),count(*),count(e.chunk_id) FROM rag.index_members m"
            " JOIN rag.chunks c USING(chunk_set_id) LEFT JOIN rag.chunk_embeddings e"
            " ON e.chunk_id=c.chunk_id AND e.model_key=%s WHERE m.index_id=%s",
            (r.model_key, binding.index_id),
        ).fetchone()
        assert count == (105, 438, 438)
        return {
            "binding": binding.model_dump(mode="json"), "owner_key_fingerprint": FINGERPRINT, "epoch": 4,
            "expires_utc": approved.payload.expires_at.isoformat(), "payload_sha256": approved.digest,
            "signature_sha256": sha256_hex(envelope), "independent_approver": asdict(approval),
            "elt": asdict(elt), "doc_embedding_calls": 0, "documents": 105, "chunks": 438, "vectors": 438,
            "seal_wall_s": perf_counter()-elapsed, "content_digest": r.content_digest, "member_digest": r.member_digest,
            "index_identity": index_identity(r.binding_sha256, r.member_digest), "model_key": r.model_key,
        }


def search(reader, config, query, model):
    dense, lexical, fused = [], [], []
    if config.retrieval.mode == "hybrid_rrf":
        vector = model.embed_query(query)
        encoded = perf_counter()
        dense = reader.search_dense(vector, 50)
        assert len(dense) == 50
    else:
        encoded = None
    lexical = reader.search_lexical(query, 50)
    if dense:
        whole_fusion = rrf({"dense": dense, "bm25": lexical}, 60)
        fused = [(hit.chunk_id, hit.score) for hit in whole_fusion[:50]]
    return dense, lexical, fused, encoded


def evaluate_run(path, reader_url, config, approved, dev, qrels, model):
    resource_start = perf_counter(), process_time()
    all_rows = []
    with connect(reader_url) as conn, (path / "rankings.jsonl").open("xb") as handle:
        conn.execute("SET default_transaction_read_only=on")
        conn.execute("SET enable_indexscan=off")
        conn.execute("SET enable_bitmapscan=off")
        index = approved.payload.binding.index_id
        reader = PgIndexSearch(conn, index, k1=1.2, b=.75)
        doc_map = dict(conn.execute(
            "SELECT c.chunk_id,c.document_id FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id)"
            " WHERE m.index_id=%s", (index,),
        ))
        assert len(doc_map) == 438 and set(doc_map.values()) == {entry.document_id for entry in approved.payload.entries}
        policy = ApprovalPolicy(approved, source=RagRepository(conn), min_epoch=4)
        policy.assert_active()
        for query in ("synthetic search warmup", "kiểm tra truy vấn khởi động", "synthetic final warmup"):
            search(reader, config, query, model)
        for qid, (query, groups) in dev.items():
            policy.assert_active()
            start = perf_counter()
            dense, lexical, fused, encoded = search(reader, config, query, model)
            candidates = fused if config.retrieval.mode == "hybrid_rrf" else lexical
            all_hits = {cid for leg in (dense, lexical, fused) for cid, _ in leg}
            docs = {doc_map[cid] for cid in all_hits}
            assert reader.authorize(sorted(all_hits), sorted(docs)) == (all_hits, docs)
            policy.assert_active()
            done = perf_counter()
            grades = qrels[qid]

            def shape(ranked):
                assert len({cid for cid, _ in ranked}) == len(ranked) <= 50
                assert all(math.isfinite(score) for _, score in ranked)
                return [{"chunk_id": cid, "document_id": doc_map[cid], "score": score,
                         "judgment": grades.get(doc_map[cid], "UNJUDGED")} for cid, score in ranked]

            rows50 = shape(candidates)
            metrics = evaluate([x["document_id"] for x in rows50], grades)
            for name, k in SERIES.items():
                independent = independently_score(rows50[:k], grades)
                for key, score in independent.items():
                    assert math.isclose(score, metrics[name]["metrics"][key], abs_tol=1e-14)
            row = {
                "qid": qid, "groups": groups, "status": "OK", "chunk_top50": rows50, "chunk_top10": rows50[:10],
                "dense": shape(dense), "lexical": shape(lexical), "fused": shape(fused), "series": metrics,
                "latency_ms": (done - start) * 1000,
                "encode_ms": (encoded - start) * 1000 if encoded is not None else None,
                "union_chunk_depth": len(all_hits), "qrels": grades,
            }
            handle.write(canonical_json(row) + b"\n")
            handle.flush()
            all_rows.append(row)
    assert len(all_rows) == len(dev) == 73
    metrics = {s: aggregate([r["series"][s]["metrics"] for r in all_rows]) for s in SERIES}
    for s, k in SERIES.items():
        for key in METRICS:
            independent = math.fsum(independently_score(r["chunk_top50"][:k], r["qrels"])[key] for r in all_rows)/73
            assert math.isclose(independent, metrics[s][key]["value"], abs_tol=1e-14)
    return all_rows, {
        "metrics": metrics, "queries": 73, "failed_queries": 0,
        "latency_ms": stats([r["latency_ms"] for r in all_rows]),
        "query_encode_ms": stats([r["encode_ms"] for r in all_rows if r["encode_ms"] is not None]),
        "lexical_shortfalls_at_50": sum(len(r["lexical"]) < 50 for r in all_rows),
        "lexical_shortfalls_at_10": sum(len(r["lexical"]) < 10 for r in all_rows),
        "total_union_chunk_depth": stats([r["union_chunk_depth"] for r in all_rows]),
        "cpu_seconds": process_time() - resource_start[1], "wall_seconds": perf_counter() - resource_start[0],
        "independent_recomputation": "PASS",
    }


def compare(path, rows, summary, comparators):
    diagnostics = {}
    for name, limit in SERIES.items():
        measures = [r["series"][name] for r in rows]
        chunks = sum(m["chunk_count"] for m in measures)
        docs = sum(m["unique_depth"] for m in measures)
        def positive(row):
            return {item["document_id"] for item in row["chunk_top50"][:limit] if row["qrels"].get(item["document_id"], 0)>0}
        diagnostics[name] = {
            "queries_with_positive": sum(bool(positive(row)) for row in rows),
            "macro_positive_recall_at_budget": sum(len(positive(row))/sum(v>0 for v in row["qrels"].values()) for row in rows)/73,
            "unique_depth": stats([m["unique_depth"] for m in measures]), "duplicate_share": 1-docs/chunks,
            "unjudged_document_share": sum(m["unjudged_documents"] for m in measures)/docs,
        }
    pair_results = {}
    for eid, (other, latency) in comparators.items():
        assert {r["qid"] for r in rows} == set(other)
        pair_results[eid] = {}
        for name in SERIES:
            pair_results[eid][name] = {key: paired(
                [r["series"][name]["metrics"][key] for r in rows],
                [other[r["qid"]]["series"][name]["metrics"][key] for r in rows],
            ) for key in METRICS}
        pair_results[eid]["latency_ms"] = {
            key: {"absolute": summary["latency_ms"][key]-latency[key],
                  "relative": (summary["latency_ms"][key]-latency[key])/latency[key],
                  "lower_is_better": True} for key in ("mean", "p50", "p95")
        }
    save(path / "comparison.json", {"diagnostics": diagnostics, "paired": pair_results})
    return diagnostics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--attempt", required=True)
    args = ap.parse_args()
    assert __debug__ and os.environ["PYTHONHASHSEED"] == "0" and args.attempt.isalnum()
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == CANDIDATE
    attempt = OUT / f"attempt-{args.attempt}"
    attempt.mkdir()
    try:
        baseline()
        verify_tape(ROOT / "wave1", "WAVE1_SHA256SUMS.txt", "f44042f08634738d02fc418249aa9f554eaedf6e818a1df2797de0d1682c23db")
        owner_dir = Path(os.environ["LOCALAPPDATA"]) / "ScholarLens/phase9c-owner"
        public = (owner_dir / "owner.ed25519.pub").read_text(encoding="ascii").strip()
        assert sha256_hex(base64.urlsafe_b64decode(public + "=")) == FINGERPRINT
        keys = trusted_keys(f"{OWNER}={public}")
        runtime = Path(read_json(ROOT / "e000-owner-approved-local-storage.json")["owner_local_runtime"])
        receipt = read_json(ROOT / "e000-owner-approved-execution.json")
        urls = {}
        for name in ("strict", "extended"):
            stored = read_json(runtime / f"{name}.private-connections.json")
            assert all(conninfo_to_dict(uri)["host"] == "127.0.0.1" for uri in stored.values())
            urls[name] = {role: make_conninfo(uri, port=args.port) for role, uri in stored.items()}
        base_configs = dict(controls())
        base = base_configs["extended"]
        before = verify_baseline(urls, receipt, base_configs, owner_dir, keys)
        studies = list(packages(base))
        from e000_model_preflight import cache_identity, memory, pin_cpu
        preflight = read_json(ROOT / "e000_model_preflight_receipt.json")
        assert preflight["status"] == "PASS_REAL_MODEL_CPU_OFFLINE_SYNTHETIC"
        assert all(importlib.metadata.version(k) == v for k, v in preflight["versions"].items())
        assert cache_identity()[0] == preflight["files_sha256"]
        pin_cpu()
        assert memory()["system_available_bytes"] > 768*2**20 and memory()["swap_free_bytes"] > 2**31
        save(attempt / "preflight.json", {"epoch3": before, "model_cache": "EXACT_SHA256", "utc": datetime.now(UTC).isoformat()})
        signed = {}
        for eid, unsigned, digest, config, payload in studies:
            effective = before["extended"]
            assert effective["floor"] <= 4 and payload.allowlist_id not in effective["revoked"]
            path = owner_dir / f"wave1-{eid.lower()}.epoch4.signed.json"
            if not path.exists():
                check(unsigned, digest)
                subprocess.run([sys.executable, "-m", "sarag.jobs.cli", "sign-allowlist", "--payload",
                                str(unsigned), "--key", str(owner_dir / "owner.ed25519.key"), "--key-id",
                                OWNER, "--out", str(path)], check=True, stdout=subprocess.DEVNULL)
            envelope = path.read_bytes()
            approved = verify_allowlist(envelope, keys, corpus_label=payload.corpus_label, min_epoch=4)
            assert approved.digest == digest and approved.payload == payload
            with connect(urls["extended"]["reader"]) as conn:
                ApprovalPolicy(approved, source=RagRepository(conn), min_epoch=4).assert_active()
            signed[eid] = approved, envelope
        dev, qrels, projection = evidence_inputs(set(base[0].bindings))
        historic = {r["qid"]: r for line in (BASE / "rankings.jsonl").read_bytes().splitlines() if (r := json.loads(line))}
        historic_latency = read_json(BASE / "metrics.json")["latency_ms"]["encode_search_authorize"]
        comparators = {"E000": (historic, historic_latency)}
        for eid, unsigned, digest, config, payload in studies:
            approved, envelope = signed[eid]
            path = attempt / eid / str(uuid4())
            path.mkdir(parents=True)
            save(path / "start.json", {"eid": eid, "run_id": path.name, "utc": datetime.now(UTC).isoformat(),
                                      "projection": projection, "commit": CANDIDATE, "split": "EXTENDED_DEV",
                                      "config": config.model_dump(mode="json"), "payload_sha256": digest})
            index = seal(urls["extended"], runtime, base, config, approved, envelope, keys, before["extended"])
            save(path / "index.json", index)
            model = LocalModelEmbedder(config.embedding) if eid == "E002R" else None
            start_memory = memory()
            rows, summary = evaluate_run(path, urls["extended"]["reader"], config, approved, dev, qrels, model)
            diagnostics = compare(path, rows, summary, comparators)
            current = verify_baseline(urls, receipt, base_configs, owner_dir, keys)
            assert current == before
            decision = "KEEP_REFERENCE" if eid == "E001L" else (
                "KEEP_CANDIDATE" if diagnostics["unique_docs_from_top50_chunks"]["queries_with_positive"] >
                sum(any(x["judgment"] != "UNJUDGED" and x["judgment"] > 0 for x in row["chunk_top50"])
                    for row in historic.values()) else "REFINE")
            save(path / "metrics.json", summary | {"status": "COMPLETE", "eid": eid, "run_id": path.name,
                                                  "decision": decision, "diagnostic": diagnostics,
                                                  "memory_before": start_memory, "memory_after": memory(),
                                                  "utc_finished": datetime.now(UTC).isoformat()})
            comparators[eid] = ({r["qid"]: r for r in rows}, summary["latency_ms"])
            print(f"{eid} complete, {path.name}, {decision}", flush=True)
        baseline()
        save(attempt / "outcome.json", {"status": "COMPLETE", "epoch3_verified_unchanged": before})
    except BaseException as err:
        save(attempt / "failure.json", {"status": "FAILED", "type": type(err).__name__, "utc": datetime.now(UTC).isoformat()})
        raise


if __name__ == "__main__":
    main()

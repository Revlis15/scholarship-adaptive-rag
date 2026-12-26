"""Pin Wave 1 controls, verify E000 seals, and replay selection over its saved Dev rankings."""

import base64
import csv
from datetime import UTC, datetime
import json
from math import fsum, isclose, log2
import os
from pathlib import Path
from random import Random
from statistics import mean, median
import sys
from time import perf_counter_ns, process_time
from uuid import uuid4

import psutil

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
sys.path.insert(0, str(ROOT))

from e000_execution import (
    APPROVED, CANDIDATE, FINGERPRINT, OWNER, PROTOCOL, PROTOCOL_TAPE, QREL_SHA,
    SNAPSHOT, SNAPSHOT_SHA, check, controls, save, stats, verify_tape,
)
from e000_metrics import METRICS, SERIES, aggregate, evaluate
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AdmissionDenied, AllowlistPayload, ApprovalPolicy, trusted_keys, verify_allowlist
from sarag.pipeline.config import PipelineConfig
from sarag.storage.postgres import PgIndexSearch, RagRepository, connect, index_identity
from psycopg.conninfo import conninfo_to_dict, make_conninfo

BASE = ROOT / "official_e000/runs/90188da8-f189-447a-b474-7600e51858a9"
BASE_TAPE = "8c9997f4d34f69f0a82b1afc30a9bdbc7f7267edacc882236ae47c7c688517c2"
PROJECTION = "benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl"


def baseline():
    tape = verify_tape(ROOT, "E000_EVIDENCE_SHA256SUMS.txt", BASE_TAPE)
    assert len(tape) == 24
    verify_tape(ROOT, "E000_METRIC_PROTOCOL_SHA256SUMS.txt", PROTOCOL_TAPE)
    frozen = verify_tape(SNAPSHOT, "SHA256SUMS.txt", SNAPSHOT_SHA)
    assert len(frozen) == 250
    assert len(check(SNAPSHOT / "golden_evidence/QREL_FROZEN_COMPATIBILITY_OVERLAY.jsonl", QREL_SHA).splitlines()) == 195
    return tape, frozen


def prepare():
    tape, frozen = baseline()
    source = ROOT / "E000_UNSIGNED_RUNTIME/extended"
    base = PipelineConfig.load(source / "pipeline.json")
    original = AllowlistPayload.model_validate_json(check(source / "allowlist-v2.unsigned.json", APPROVED["extended"][2]))
    manifest = check(source / "manifest.json", original.binding.manifest_sha256)
    scope = {
        "source_commit": CANDIDATE, "protocol": PROTOCOL, "protocol_tape_sha256": PROTOCOL_TAPE,
        "snapshot": SNAPSHOT.name, "snapshot_inventory_sha256": SNAPSHOT_SHA, "projection_sha256": frozen[PROJECTION],
        "corpus": "Extended Internal", "split": "DEVELOPMENT", "questions": 73, "documents": 105,
        "parent_run": BASE.name, "candidate_depth": 50, "final_chunks": 10, "execution": "local CPU only",
    }
    proposals = {
        "E001L": ("bm25", "A lexical leg recovers exact programme, institution, code and deadline misses."),
        "E002R": ("hybrid_rrf", "Two complementary rank lists recover positives missed by either leg."),
    }
    for eid, (mode, hypothesis) in proposals.items():
        path = OUT / eid
        path.mkdir()
        config = base.model_copy(update={
            "pipeline_id": f"wave1-{eid.lower()}-extended",
            "retrieval": base.retrieval.model_copy(update={"mode": mode}),
        })
        binding = original.binding.model_copy(update={
            "pipeline_config_hash": config.config_hash, "index_id": f"sl26-wave1-{eid.lower()}-e5s-extended-v1",
        })
        payload = original.model_copy(update={
            "binding": binding, "allowlist_id": f"wave1-{eid.lower()}-local-extended-v1", "approval_epoch": 4,
        })
        wire = canonical_json(payload.model_dump(mode="json", by_alias=True))
        validated = AllowlistPayload.model_validate_json(wire)
        assert validated == payload and validated.entries == original.entries and len(validated.entries) == 105
        assert config.embedding.model_key == base.embedding.model_key and config.chunking == base.chunking
        assert config.config_hash != original.binding.pipeline_config_hash
        (path / "allowlist-v2.unsigned.json").write_bytes(wire)
        (path / "manifest.json").write_bytes(manifest)
        save(path / "pipeline.json", config.model_dump(mode="json"))
        save(path / "experiment.json", scope | {
            "experiment_id": eid, "parent": "E000", "also_compare": ["E001L"] if eid == "E002R" else [],
            "hypothesis": hypothesis, "treatment": mode,
            "pipeline_config_hash": config.config_hash, "binding": binding.model_dump(mode="json"),
            "unsigned_payload_sha256": sha256_hex(wire), "status": "BLOCKED_UNSIGNED",
            "approval_epoch_proposed": payload.approval_epoch, "issued_at": payload.issued_at.isoformat(),
            "expires_at": payload.expires_at.isoformat(),
            "analyzer": "existing VietnameseTokenizer.terms in application in-memory BM25; no analyzer change",
            "bm25_k1": 1.2, "bm25_b": 0.75, "sparse_depth": 50, "dense_depth": 50 if eid == "E002R" else "N/A",
            "rrf_constant": 60 if eid == "E002R" else "N/A",
            "fusion": "existing application RRF, rank sum, ties by chunk ID, truncate fused pool to 50"
            if eid == "E002R" else "N/A",
        })
    path = OUT / "E003D"
    path.mkdir()
    save(path / "experiment.json", scope | {
        "experiment_id": "E003D", "parent": "E000",
        "hypothesis": "Prefer the first chunk of each source to recover relevant documents within ten chunks.",
        "treatment": "Stable first-per-document then refill any available slots with skipped chunks in original order.",
        "input": "Verified E000 frozen ranking evidence; no runtime corpus or index access for replay.",
        "baseline_rankings_sha256": tape[(BASE / "rankings.jsonl").relative_to(ROOT).as_posix()],
        "parent_index_id": original.binding.index_id, "parent_pipeline_config_hash": base.config_hash,
        "latency": "Selector microbenchmark only, alternating execution order, 201 iterations per query.",
        "paired_interval": "Percentile bootstrap, 10000 paired query resamples, seed 1103, descriptive Dev only.",
    })


def verify_live(port):
    owner_dir = Path(os.environ["LOCALAPPDATA"]) / "ScholarLens/phase9c-owner"
    storage = json.loads((ROOT / "e000-owner-approved-local-storage.json").read_bytes())
    receipt = json.loads((ROOT / "e000-owner-approved-execution.json").read_bytes())
    runtime = Path(storage["owner_local_runtime"])
    public = (owner_dir / "owner.ed25519.pub").read_text(encoding="ascii").strip()
    assert sha256_hex(base64.urlsafe_b64decode(public + "=")) == FINGERPRINT
    keys = trusted_keys(f"{OWNER}={public}")
    result = {}
    for name, (_, _, manifest, config, payload, _) in controls():
        record = receipt["indexes"][name]
        envelope = (owner_dir / f"e000-{name}.epoch3.signed.json").read_bytes()
        assert sha256_hex(envelope) == record["signature_sha256"]
        verified = verify_allowlist(envelope, keys, corpus_label=payload.corpus_label, min_epoch=3)
        assert verified.digest == APPROVED[name][2] and verified.payload == payload
        binding = payload.binding
        verified.check_run(
            manifest_key=binding.manifest_key, manifest_sha256=sha256_hex(manifest),
            corpus_label=payload.corpus_label, pipeline_config_hash=config.config_hash, index_id=binding.index_id,
        )
        if name == "extended":
            for eid in ("E001L", "E002R"):
                study = json.loads((OUT / eid / "experiment.json").read_bytes())
                try:
                    verified.check_run(
                        manifest_key=binding.manifest_key, manifest_sha256=binding.manifest_sha256,
                        corpus_label=payload.corpus_label, pipeline_config_hash=study["pipeline_config_hash"],
                        index_id=binding.index_id,
                    )
                except AdmissionDenied as error:
                    result[eid] = {"e000_binding_check": str(error), "status": "BLOCKED_UNSIGNED"}
                else:
                    raise AssertionError(f"changes unexpectedly admitted: {eid}")
        stored = json.loads((runtime / f"{name}.private-connections.json").read_bytes())["reader"]
        options = conninfo_to_dict(stored)
        assert options["host"] == "127.0.0.1"
        conninfo = make_conninfo(stored, port=port)
        with connect(conninfo) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            policy = ApprovalPolicy(verified, source=RagRepository(conn), min_epoch=3)
            policy.assert_active()
            reader = PgIndexSearch(conn, binding.index_id)
            assert reader.state == "SEALED" and reader.corpus_label == payload.corpus_label
            assert reader.binding["pipeline_config_hash"] == config.config_hash
            assert reader.model_key == config.embedding.model_key == record["model_key"]
            assert reader.binding_sha256 == record["binding_sha256"]
            assert reader.member_digest == reader.members_digest_now() == record["member_digest"]
            assert reader.content_digest == reader.content_digest_now() == record["content_digest"]
            assert reader.binding["manifest_sha256"] == record["manifest_sha256"] == binding.manifest_sha256
            assert index_identity(reader.binding_sha256, reader.member_digest) == record["index_identity"]
            policy_flags = reader.policy()
            assert policy_flags[1] == "SEALED" and policy_flags[2] <= verified.payload.approval_epoch
            assert not policy_flags[3]
            policy.assert_active()
            result[name] = {k: record[k] for k in (
                "index_id", "index_identity", "binding_sha256", "member_digest", "content_digest", "manifest_sha256",
                "model_key", "chunks", "documents", "owner_payload_sha256",
            )} | {"status": "LIVE_VERIFIED_READ_ONLY", "policy_generation": policy_flags[0],
                  "revocation_epoch_floor": policy_flags[2], "expires_at": payload.expires_at.isoformat()}
    save(OUT / "live_index_verification.json", {"verified_at_utc": datetime.now(UTC).isoformat(), "checks": result})


def diverse(candidates):
    selected, skipped, seen = [], [], set()
    for row in candidates:
        doc = row["document_id"]
        if doc in seen:
            skipped.append(row)
            continue
        selected.append(row)
        seen.add(doc)
        if len(selected) == 10:
            return selected
    return (selected + skipped)[:10]


def selector_latency(candidates):
    offsets = []
    for attempt in range(201):
        funcs = (diverse, lambda items: items[:10])
        order = (0, 1) if attempt % 2 else (1, 0)
        samples = {}
        for i in order:
            start = perf_counter_ns()
            funcs[i](candidates)
            samples[i] = perf_counter_ns() - start
        offsets.append((samples[0] - samples[1]) / 1_000_000)
    return median(offsets)


def independently_score(chunks, grades):
    ranking = []
    for chunk in chunks:
        doc = chunk["document_id"]
        if doc not in ranking:
            ranking.append(doc)
    positive = {doc for doc, grade in grades.items() if grade > 0}
    if not positive:
        return dict.fromkeys(METRICS)
    best = max(grades.values())
    gains = [grades.get(doc, 0) for doc in ranking[:10]]
    discounts = [log2(i) for i in range(2, 12)]
    reciprocal = next((1 / rank for rank, gain in enumerate(gains, 1) if gain == best), 0.0)
    return dict(zip(METRICS, (
        len(positive.intersection(ranking[:5])) / len(positive),
        reciprocal,
        sum(gain / weight for gain, weight in zip(gains, discounts))
        / sum(gain / weight for gain, weight in zip(sorted(grades.values(), reverse=True), discounts)),
    ), strict=True))


def paired(current, parent):
    differences = [new - old for new, old in zip(current, parent, strict=True)]
    rng = Random(1103)
    boot = sorted(mean(rng.choices(differences, k=len(differences))) for _ in range(10_000))
    denominator = mean(parent)
    delta = mean(differences)
    return {
        "absolute": delta, "relative": delta / denominator if denominator else "N/A",
        "improved": sum(d > 1e-14 for d in differences),
        "declined": sum(d < -1e-14 for d in differences),
        "unchanged": sum(abs(d) <= 1e-14 for d in differences),
        "paired_bootstrap_95": [boot[249], boot[9749]],
    }


def replay(repeat=False):
    pointer = OUT / "E003D/official_run.json"
    assert repeat or not pointer.exists()
    started_at = datetime.now(UTC).isoformat()
    wall, cpu = perf_counter_ns(), process_time()
    process = psutil.Process()
    before = process.memory_info().rss
    tape, frozen = baseline()
    spec = json.loads((OUT / "E003D/experiment.json").read_bytes())
    raw_rows = check(BASE / "rankings.jsonl", spec["baseline_rankings_sha256"])
    dev_file = "benchmark/extended/GOLDEN_CORE.jsonl"
    dev_ids = {
        row["question_id"] for line in check(SNAPSHOT / dev_file, frozen[dev_file]).splitlines()
        if (row := json.loads(line))["frozen_split"] == "DEVELOPMENT"
    }
    grades = {qid: {} for qid in dev_ids}
    for line in check(SNAPSHOT / PROJECTION, frozen[PROJECTION]).splitlines():
        label = json.loads(line)
        if label["qid"] in grades:
            judgements = grades[label["qid"]]
            assert label["docid"] not in judgements
            judgements[label["docid"]] = label["relevance"]
    rows = [json.loads(line) for line in raw_rows.splitlines()]
    assert len(rows) == len(dev_ids) == 73 and {row["qid"] for row in rows} == dev_ids
    fixture = [{"document_id": doc, "chunk_id": i} for i, doc in enumerate("AABACC")]
    assert [r["chunk_id"] for r in diverse(fixture)] == [0, 2, 4, 1, 3, 5]
    assert diverse([]) == []
    result = []
    for old in rows:
        candidates, original = old["chunk_top50"], old["chunk_top10"]
        qrel = grades[old["qid"]]
        assert qrel == old["qrels"] and old["status"] == "OK" and len(candidates) == 50
        assert original == candidates[:10] and len({item["chunk_id"] for item in candidates}) == 50
        assert all(item["judgment"] == qrel.get(item["document_id"], "UNJUDGED") for item in candidates)
        selected = diverse(candidates)
        assert len(selected) == 10 and len({item["chunk_id"] for item in selected}) == 10
        series = evaluate([item["document_id"] for item in selected], qrel)
        secondary = "unique_docs_from_top50_chunks"
        primary = "docs_from_top10_chunks"
        series[secondary] = evaluate([item["document_id"] for item in candidates], qrel)[secondary]
        assert series[secondary] == old["series"][secondary]
        for name, ranking in ((primary, selected), (secondary, candidates)):
            for key, value in independently_score(ranking, qrel).items():
                assert isclose(value, series[name]["metrics"][key], abs_tol=1e-14)
        previous = {item["chunk_id"] for item in original}
        final = {item["chunk_id"] for item in selected}
        dropped = [item for item in original if item["chunk_id"] not in final]
        pos = {doc for doc, grade in qrel.items() if grade > 0}
        source_sets = [pos.intersection(item["document_id"] for item in ranking)
                       for ranking in (candidates, original, selected)]
        result.append({
            "qid": old["qid"], "groups": old["groups"], "qrels": qrel, "status": "OK",
            "chunk_top50": candidates, "chunk_top10": selected, "series": series,
            "deltas_vs_e000": {s: {k: series[s]["metrics"][k] - old["series"][s]["metrics"][k]
                                 for k in METRICS} for s in SERIES},
            "unique_docs_original": old["series"][primary]["unique_depth"],
            "unique_docs_final": series[primary]["unique_depth"],
            "positive_candidate_docs": sorted(source_sets[0]), "positive_original_docs": sorted(source_sets[1]),
            "positive_final_docs": sorted(source_sets[2]), "positive_docs_added": sorted(source_sets[2]-source_sets[1]),
            "positive_docs_lost": sorted(source_sets[1]-source_sets[2]), "chunks_added": len(final - previous),
            "removed_chunks_from_positive_docs": [item["chunk_id"] for item in dropped if item["document_id"] in pos],
            "selector_paired_overhead_ms": selector_latency(candidates),
        })
    comparisons = {}
    diagnostic = {}
    for name in SERIES:
        values = [r["series"][name] for r in result]
        chunks, docs = sum(r["chunk_count"] for r in values), sum(r["unique_depth"] for r in values)
        diagnostics = {"unique_depth": stats([r["unique_depth"] for r in values]),
                       "duplicate_rate_micro": 1 - docs / chunks,
                       "unjudged_document_rate": sum(r["unjudged_documents"] for r in values) / docs,
                       "unjudged_chunk_rate": sum(r["unjudged_chunks"] for r in values) / chunks}
        diagnostic[name] = diagnostics
        comparisons[name] = {key: paired([v["metrics"][key] for v in values],
                                         [row["series"][name]["metrics"][key] for row in rows]) for key in METRICS}
    metrics = {s: aggregate([row["series"][s]["metrics"] for row in result]) for s in SERIES}
    for name, group in metrics.items():
        for key, value in group.items():
            ranking_key = "chunk_top10" if name == primary else "chunk_top50"
            independent = [independently_score(row[ranking_key], grades[row["qid"]])[key] for row in result]
            assert value["denominator"] == len(independent) == 73
            assert isclose(value["value"], fsum(independent)/73, abs_tol=1e-14)
    groups = {}
    for group in sorted({g for r in result for g in r["groups"]}):
        subset = [r for r in result if group in r["groups"]]
        groups[group] = {"queries": len(subset), "mean_primary_deltas": {
            key: mean(r["deltas_vs_e000"][primary][key] for r in subset) for key in METRICS}}
    outcome = {
        "status": "COMPLETED_OFFLINE_SELECTOR_REPLAY", "experiment": "E003D", "parent": "E000",
        "decision": "KEEP_CANDIDATE", "provisional": True, "queries": 73, "failed_queries": 0,
        "start_utc": started_at, "end_utc": datetime.now(UTC).isoformat(), "snapshot": SNAPSHOT.name,
        "execution_environment": {"platform": sys.platform, "python": sys.version.split()[0],
                                  "source_commit": CANDIDATE, "cpu_local": True},
        "metrics": metrics, "delta_vs_parent_and_e000": comparisons, "diagnostic": diagnostic, "groups": groups,
        "top50_no_positive": sum(not r["positive_candidate_docs"] for r in result),
        "final_with_positive_before": sum(bool(r["positive_original_docs"]) for r in result),
        "final_with_positive_after": sum(bool(r["positive_final_docs"]) for r in result),
        "final_gains_positive": sum(bool(r["positive_docs_added"]) for r in result),
        "final_loses_positive": sum(bool(r["positive_docs_lost"]) for r in result),
        "positive_document_chunks_dropped_proxy": sum(len(r["removed_chunks_from_positive_docs"]) for r in result),
        "positive_document_chunks_dropped_queries": sum(bool(r["removed_chunks_from_positive_docs"]) for r in result),
        "changed_final_queries": sum(bool(r["chunks_added"]) for r in result),
        "latency_pipeline_ms": "NOT_RUN", "latency_vs_e000": "N/A",
        "selector_paired_overhead_ms": stats([r["selector_paired_overhead_ms"] for r in result]),
        "resource_usage": {"elapsed_seconds": (perf_counter_ns()-wall)/1e9, "cpu_seconds": process_time()-cpu,
                           "rss_before": before, "rss_after": process.memory_info().rss,
                           "peak_working_set": getattr(process.memory_info(), "peak_wset", None)},
        "authorized_research_index_access_for_replay": "N/A",
        "baseline_tape_sha256": BASE_TAPE, "baseline_evidence_files_verified": len(tape),
        "independent_recompute": "PASS", "snapshot_checksums_verified": len(frozen), "original_qrel_rows": 195,
        "reproduction_command": "wave1.py replay --repeat",
    }
    run = OUT / "E003D/runs" / str(uuid4())
    run.mkdir(parents=True)
    outcome["run_id"] = run.name
    save(run / "configuration.json", spec)
    save(run / "metrics.json", outcome)
    with (run / "rankings.jsonl").open("xb") as handle:
        for row in result:
            handle.write(canonical_json(row) + b"\n")
    with (run / "paired_queries.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["qid", "groups", *METRICS, "previous_unique", "realized_unique", "positive_added",
                         "positive_lost", "positive_source_chunks_dropped_proxy", "selector_overhead_ms"])
        writer.writerows([
            r["qid"], "|".join(r["groups"]), *(r["deltas_vs_e000"][primary][key] for key in METRICS),
            r["unique_docs_original"], r["unique_docs_final"], "|".join(r["positive_docs_added"]),
            "|".join(r["positive_docs_lost"]), len(r["removed_chunks_from_positive_docs"]),
            r["selector_paired_overhead_ms"],
        ] for r in result)
    if not repeat:
        save(pointer, {"run_id": run.name, "scope": outcome["status"]})
    print(json.dumps(outcome))


if __name__ == "__main__":
    assert __debug__
    action = sys.argv[1]
    if action == "prepare":
        prepare()
    elif action == "verify-live":
        verify_live(int(sys.argv[2]))
    elif action == "replay":
        replay(repeat=sys.argv[2:] == ["--repeat"])
    else:
        raise ValueError(action)

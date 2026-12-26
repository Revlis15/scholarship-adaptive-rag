"""E041R cloud synthetic smoke (acceptance §12): ONE dedicated synthetic-only command, never the official entrypoint.

Three phases, one fixed container command (the exact bytes of this file are pinned by the image digest):

  sh -c 'set -u; mkdir -p /tmp/out || exit 90
         /app/.venv/bin/python /opt/harness/cloud_smoke.py stage --out /tmp/out; rc=$?
         if [ "$rc" -eq 0 ]; then /opt/rvenv/bin/python /opt/harness/cloud_smoke.py measure --out /tmp/out; rc=$?; fi
         /app/.venv/bin/python /opt/harness/cloud_smoke.py report --out /tmp/out --rc "$rc"; exit $?'

stage    validates SMOKE_PINS against the immutable allowlist below BEFORE any storage request (sanctioned bucket, exactly
         two model snapshots, exact revisions, exact file sets, positive-integer generations/sizes, SHA-256; no target
         path comes from the environment), then reads every object at its pinned generation (metadata and content
         bounded by the remaining staging budget, retry=None), checks size before and SHA-256 after the download, and
         checks both MANIFESTs. Never reads corpus/, queries/, approvals/, db-state/ or any Gold/QREL.
measure  loads BOTH models, verifies both are resident (one forward each), warms up, then runs the timed workload
         (4 synthetic questions x 50 synthetic passages = 200 pairs, batch 4, FP32, 512, only_second) WITH BGE-M3
         resident and encoding each synthetic question before its rerank, sampling RSS and cgroup memory throughout.
report   prints both receipts to stdout (Cloud Logging). A missing receipt or a non-zero phase is FAIL (exit non-zero).

status PASS only if: staging PASS, co_resident == MEASURED, 200 pairs scored, finite scores, deterministic repeat,
tie/sort policy, question preserved under truncation, memory headroom PASS. Capacity (throughput vs the deadline) is a
separate deterministic decision made offline from this receipt (capacity_forecast.py of the acceptance package).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import re
import sys
import threading
import time
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA = "sl26-e041r-cloud-smoke-v1"
BUCKET = "scholarlens-dev-research-sl26"
TARGET = Path("/tmp/models")  # fixed in code; never from the environment
STAGE_DEADLINE_S = 420.0
H64 = re.compile(r"^[0-9a-f]{64}$")
BGE_M3_REV = "57aacf8560157b7c1d4f771ce1a199877aeeec74"
# BGE-M3 snapshot as uploaded to the bucket (evidence/model_pins of the 13/12 checkpoint): exact generation/SHA/size.
BGE_M3 = {
    "manifest": {"generation": 1796807670936732, "sha256": "c5e95dfc0ecb9fe714f98812c6dc7dde84f0e28f28e59c600e67a0f0144afe0e",
                 "bytes": 2338},
    "files": {
        "1_Pooling/config.json": (1796807670522416, "e54c164a07274f2eb45bb724f54a79d1efcc90c41573887cd9a29aeee0597352", 191),
        "config.json": (1796807671322584, "26159e7ad065073448460117eb24b7a4572f6f4e78eadff65dc0a11c052449fa", 687),
        "config_sentence_transformers.json": (1796807671625621, "1eef72430e7194a1e59680e635aed81ffa083f05668dbc5bb1c56c04c0999c38", 123),
        "model.safetensors": (1796807714133492, "993b2248881724788dcab8c644a91dfd63584b6e5604ff2037cb5541e1e38e7e", 2271064456),
        "modules.json": (1796807714527478, "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf", 349),
        "sentence_bert_config.json": (1796807714932047, "eb9b44b13c0f52a3b3685c3b1cbdea1ba8b04bea123b98f61610048940776eb1", 54),
        "sentencepiece.bpe.model": (1796807715419092, "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865", 5069051),
        "special_tokens_map.json": (1796807715729549, "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835", 964),
        "tokenizer.json": (1796807716318508, "21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08", 17098108),
        "tokenizer_config.json": (1796807716739573, "a62b2b6784f990259fddef5f16388693a8043be4f69179e6a5257eeb3f9abac4", 444)}}
# memory policy (bytes): after the smoke peak, this much must remain inside the cgroup limit for what the official run
# adds and the smoke does not exercise: PostgreSQL server + restored E004M database + ANALYZE + driver/reader + margin
OFFICIAL_EXTRA_HEADROOM = 3 * 2**30
MIN_AVAILABLE = 1 * 2**30  # watchdog: stop (exit 3) before the container is OOM-killed


class SmokeDenied(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def _posint(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def plan(pins_json: str) -> list[dict]:
    """SMOKE_PINS -> the exact download plan. Only the reranker's modelfetch generations/MANIFEST pin may vary; every
    object name, revision, file set, file hash/size and target path is fixed here. Any deviation: SmokeDenied."""
    import reranker as RR
    try:
        pins = json.loads(pins_json)
    except (TypeError, ValueError):
        raise SmokeDenied("DENY_SMOKE_PINS", "not JSON") from None
    if not isinstance(pins, dict) or set(pins) != {"bucket", "reranker"} or pins["bucket"] != BUCKET:
        raise SmokeDenied("DENY_SMOKE_PINS", "keys/bucket")
    rr = pins["reranker"]
    if not isinstance(rr, dict) or set(rr) != {"revision", "manifest", "files"} or rr["revision"] != RR.REVISION:
        raise SmokeDenied("DENY_SMOKE_PINS", "reranker revision")
    man = rr["manifest"]
    if not isinstance(man, dict) or set(man) != {"generation", "sha256", "bytes"} or not (
            _posint(man["generation"]) and _posint(man["bytes"]) and isinstance(man["sha256"], str) and H64.match(man["sha256"])):
        raise SmokeDenied("DENY_SMOKE_PINS", "reranker manifest pin")
    files = rr["files"]
    if not isinstance(files, dict) or set(files) != set(RR.FILES):
        raise SmokeDenied("DENY_SMOKE_PINS", "reranker file set")
    out = []
    rr_prefix = f"models/{RR.MODEL_ID}/{RR.REVISION}/"
    for name in sorted(RR.FILES):
        f = files[name]
        if not isinstance(f, dict) or set(f) != {"generation"} or not _posint(f["generation"]):
            raise SmokeDenied("DENY_SMOKE_PINS", f"reranker {name} generation")
        out.append({"model": "reranker", "object": rr_prefix + name, "generation": f["generation"], "sha256": RR.FILES[name],
                    "bytes": RR.FILE_BYTES[name], "target": str(TARGET / "reranker" / name)})
    out.append({"model": "reranker", "object": rr_prefix + "MANIFEST.json", **man, "target": None})
    m3_prefix = f"models/BAAI/bge-m3/{BGE_M3_REV}/"
    for name, (g, sha, size) in sorted(BGE_M3["files"].items()):
        out.append({"model": "bge-m3", "object": m3_prefix + name, "generation": g, "sha256": sha, "bytes": size,
                    "target": str(TARGET / "bge-m3" / name)})
    out.append({"model": "bge-m3", "object": m3_prefix + "MANIFEST.json", **BGE_M3["manifest"], "target": None})
    for item in out:  # defence in depth: nothing outside models/<id>/<revision>/ and nothing outside TARGET
        if not item["object"].startswith("models/") or ".." in item["object"].split("/"):
            raise SmokeDenied("DENY_SMOKE_PINS", "object namespace")
        if item["target"] is not None and not Path(item["target"]).resolve().is_relative_to(TARGET.resolve()):
            raise SmokeDenied("DENY_SMOKE_PINS", "target path")
    return out


def stage(out_dir: Path, *, bucket=None, clock=time.monotonic) -> dict:
    """Phase 1 (/app/.venv): validate, then read exactly the planned generations. Writes stage.json either way."""
    import deployment_binding as DB
    import reranker as RR
    rec = {"schema": SCHEMA, "phase": "stage", "synthetic_only": True, "bucket": BUCKET, "status": "FAIL"}
    t0 = clock()
    try:
        items = plan(os.environ.get("SMOKE_PINS", ""))  # before any storage client exists
        if bucket is None:
            from google.cloud import storage
            bucket = storage.Client().bucket(BUCKET)
        staged, manifests = 0, {}
        for it in items:
            left = STAGE_DEADLINE_S - (clock() - t0)
            if left <= 1:
                raise SmokeDenied("DENY_SMOKE_DEADLINE", "before metadata " + it["object"])
            blob = bucket.get_blob(it["object"], generation=it["generation"], timeout=left, retry=None)
            if blob is None or int(blob.generation) != it["generation"] or int(blob.size) != it["bytes"]:
                raise SmokeDenied("DENY_SMOKE_PIN", it["object"])
            left = STAGE_DEADLINE_S - (clock() - t0)
            if left <= 1:
                raise SmokeDenied("DENY_SMOKE_DEADLINE", "before content " + it["object"])
            if it["target"] is None:
                data = blob.download_as_bytes(timeout=left, retry=None)
                if hashlib.sha256(data).hexdigest() != it["sha256"] or len(data) != it["bytes"]:
                    raise SmokeDenied("DENY_SMOKE_HASH", it["object"])
                manifests[it["model"]] = data
                continue
            Path(it["target"]).parent.mkdir(parents=True, exist_ok=True)
            blob.download_to_filename(it["target"], timeout=left, retry=None)
            h = hashlib.sha256()
            with open(it["target"], "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            if h.hexdigest() != it["sha256"] or os.path.getsize(it["target"]) != it["bytes"]:
                raise SmokeDenied("DENY_SMOKE_HASH", it["object"])
            staged += it["bytes"]
        for model, mid, rev in (("reranker", RR.MODEL_ID, RR.REVISION), ("bge-m3", "BAAI/bge-m3", BGE_M3_REV)):
            files = {Path(i["target"]).relative_to(TARGET / model).as_posix(): i for i in items if i["model"] == model and i["target"]}
            DB.check_manifest(mid, {"revision": rev, "manifest": next(i for i in items if i["model"] == model and not i["target"]),
                                    "files": {n: {"sha256": i["sha256"], "bytes": i["bytes"]} for n, i in files.items()}},
                              manifests[model])
        rec.update(status="PASS", objects=len(items), staged_file_bytes=staged, staging_seconds=round(clock() - t0, 3),
                   objects_read=[i["object"] for i in items])
    except SmokeDenied as e:
        rec.update(code=e.code, detail=e.detail[:160])
    except Exception as e:  # noqa: BLE001  storage or manifest failure: FAIL, never a partial PASS
        rec.update(code=getattr(e, "code", type(e).__name__))
    rec["staging_seconds"] = rec.get("staging_seconds", round(clock() - t0, 3))
    (out_dir / "stage.json").write_text(json.dumps(rec, indent=1, sort_keys=True), "utf-8")
    return rec


# ---------------------------------------------------------------- memory evidence
def cgroup_memory(root: Path = Path("/sys/fs/cgroup")) -> dict | None:
    """cgroup v2 memory of this container: limit, current, peak (if exposed), working set (current - inactive_file).
    In-memory /tmp files are shmem and are INSIDE current: the staged files are not added again."""
    try:
        cur = int((root / "memory.current").read_text())
        lim_raw = (root / "memory.max").read_text().strip()
        stat = dict(line.split() for line in (root / "memory.stat").read_text().splitlines())
        peak = int((root / "memory.peak").read_text()) if (root / "memory.peak").exists() else None
        return {"limit": None if lim_raw == "max" else int(lim_raw), "current": cur, "peak": peak,
                "working_set": cur - int(stat.get("inactive_file", 0)), "shmem": int(stat.get("shmem", 0)),
                "anon": int(stat.get("anon", 0))}
    except (OSError, ValueError):
        return None


class MemorySampler(threading.Thread):
    def __init__(self, receipt: Path, cgroup=cgroup_memory, interval=0.2):
        super().__init__(daemon=True)
        import psutil
        self.proc, self.receipt, self.cgroup, self.interval = psutil.Process(), receipt, cgroup, interval
        self.peak_rss, self.peak_ws, self.samples = 0, 0, 0
        self.stop = threading.Event()
        self.sample()

    def sample(self):
        rss = self.proc.memory_info().rss
        self.peak_rss = max(self.peak_rss, rss)
        cg = self.cgroup()
        if cg:
            self.peak_ws = max(self.peak_ws, cg["working_set"])
            if cg["limit"] and cg["limit"] - cg["working_set"] < MIN_AVAILABLE:
                self.receipt.write_text(json.dumps({"schema": SCHEMA, "phase": "measure", "status": "ABORTED_RAM_GUARD",
                                                    "working_set": cg["working_set"], "limit": cg["limit"]}), "utf-8")
                os._exit(3)
        self.samples += 1

    def run(self):
        while not self.stop.wait(self.interval):
            self.sample()


def host_identity() -> dict:
    info = {"platform": platform.platform(), "machine": platform.machine(), "python": sys.version.split()[0],
            "logical_cpus": os.cpu_count()}
    try:
        text = Path("/proc/cpuinfo").read_text()
        model = re.search(r"^model name\s*:\s*(.+)$", text, re.M)
        flags = re.search(r"^flags\s*:\s*(.+)$", text, re.M)
        info["cpu_model"] = model.group(1).strip() if model else None
        info["isa_flags"] = sorted(set((flags.group(1).split() if flags else [])) &
                                   {"avx", "avx2", "fma", "avx512f", "avx512_vnni", "avx512_bf16", "amx_tile", "amx_bf16"})
    except OSError:
        info["cpu_model"] = None
    return info


def measure(out_dir: Path, *, scorer_factory=None, embedder_factory=None, cgroup=cgroup_memory) -> dict:
    """Phase 2 (/opt/rvenv): both models resident, then the timed synthetic workload. Writes measure.json either way."""
    import rerank_smoke as RS
    import reranker as RR
    receipt = out_dir / "measure.json"
    rec = {"schema": SCHEMA, "phase": "measure", "synthetic_only": True, "status": "FAIL", "co_resident": {"status": "NOT_RUN"},
           "host": host_identity(), "seed": RS.SEED, "spec_sha256": RR.SPEC_SHA256}
    try:
        st = json.loads((out_dir / "stage.json").read_text("utf-8"))
        if st.get("status") != "PASS":
            raise SmokeDenied("DENY_SMOKE_NOT_STAGED")
        if scorer_factory is None:  # the real path: torch threads exactly as the runtime (4 intra-op / 1 inter-op)
            import torch
            torch.set_num_threads(RR.SPEC["torch_threads"])
            torch.set_num_interop_threads(1)
            rec["backend"] = {"torch": torch.__version__, "mkldnn": torch.backends.mkldnn.is_available(),
                              "intra_op_threads": torch.get_num_threads(), "inter_op_threads": torch.get_num_interop_threads(),
                              "config": torch.__config__.show().splitlines()[:12]}
            scorer_factory = lambda: RR.CrossEncoderScorer(TARGET / "reranker")  # noqa: E731  verify_snapshot first

            def embedder_factory():
                from sentence_transformers import SentenceTransformer
                return SentenceTransformer(str(TARGET / "bge-m3"), device="cpu", local_files_only=True, trust_remote_code=False)
        mem = MemorySampler(receipt, cgroup)
        mem.start()
        rec["memory_before_load"] = cgroup() or {"rss": mem.peak_rss}
        t0 = perf_counter()
        scorer = scorer_factory()
        rec["reranker_load_seconds"] = perf_counter() - t0
        t1 = perf_counter()
        embedder = embedder_factory()
        rec["bge_m3_load_seconds"] = perf_counter() - t1
        queries = RS.synthetic_set()
        # both resident: one real forward each, then keep both referenced for the whole workload
        probe_e = embedder.encode(["[SYNTHETIC] residency probe"], normalize_embeddings=True)
        probe_s = scorer.score(queries[0]["question"], [queries[0]["texts"]["syn-0-00"]] * 4, {"tokenize_ms": 0.0, "inference_ms": 0.0})
        resident = len(probe_e) == 1 and len(probe_s) == 4 and all(map(math.isfinite, probe_s))
        mem.sample()
        rec["memory_both_loaded"] = {"rss": mem.proc.memory_info().rss, "cgroup": cgroup()}
        w0 = perf_counter()
        for _ in range(2):
            scorer.score(queries[0]["question"], [queries[0]["texts"]["syn-0-00"]] * 4, {"tokenize_ms": 0.0, "inference_ms": 0.0})
        embedder.encode(["[SYNTHETIC] warm-up"], normalize_embeddings=True)
        rec["warmup_seconds"] = perf_counter() - w0
        tok = scorer.tokenizer
        batch_ms, counts, results, embed_ms = [], {"padded": 0, "real": 0}, [], []

        def timed(question, passages, timing):
            enc = tok([question] * len(passages), list(passages), padding=RR.SPEC["padding"], truncation=RR.SPEC["truncation"],
                      max_length=RR.SPEC["max_length"])
            counts["padded"] += max(len(x) for x in enc["input_ids"]) * len(passages)
            counts["real"] += sum(sum(m) for m in enc["attention_mask"])  # attention-mask real tokens (corrected)
            b0 = perf_counter()
            out = scorer.score(question, passages, timing)
            batch_ms.append((perf_counter() - b0) * 1000)
            return out
        r0 = perf_counter()
        for q in queries:  # official shape: encode the question (BGE-M3 resident and used), then rerank its 50 candidates
            e0 = perf_counter()
            embedder.encode([q["question"]], normalize_embeddings=True)
            embed_ms.append((perf_counter() - e0) * 1000)
            results.append(RR.rerank_query(q["question"], q["dense"], q["texts"], timed, lambda step: None,
                                           lengths=scorer.pair_lengths))
        wall = perf_counter() - r0
        mem.sample()
        still = embedder.encode(["[SYNTHETIC] still resident"], normalize_embeddings=True)
        again = RR.rerank_query(queries[1]["question"], queries[1]["dense"], queries[1]["texts"], scorer.score, lambda s: None)
        mem.stop.set()
        mem.sample()
        first = {r["chunk_id"]: r["rerank_score"] for r in results[1]["chunk_top50"]}
        r0top = results[0]["chunk_top50"]
        pos = {r["chunk_id"]: i for i, r in enumerate(r0top)}
        q0, long_p = queries[0]["question"], queries[0]["texts"]["syn-0-05"]
        cut = tok(q0, long_p, truncation=RR.SPEC["truncation"], max_length=RR.SPEC["max_length"])["input_ids"]
        q_ids = tok(q0, add_special_tokens=False)["input_ids"]
        tok_s = sum(r["timing"]["tokenize_ms"] for r in results) / 1000
        fwd_s = sum(r["timing"]["inference_ms"] for r in results) / 1000
        cg = cgroup()
        rec.update({
            "pairs_scored": sum(r["pairs"] for r in results), "batches": sum(r["timing"]["batches"] for r in results),
            "scores_finite": all(math.isfinite(r["rerank_score"]) for res in results for r in res["chunk_top50"]),
            "repeat_scoring_max_abs_diff": max(abs(first[r["chunk_id"]] - r["rerank_score"]) for r in again["chunk_top50"]),
            "repeat_scoring_identical_order": [r["chunk_id"] for r in again["chunk_top50"]] == [r["chunk_id"] for r in results[1]["chunk_top50"]],
            "tie_dense_order_kept": pos["syn-0-07"] < pos["syn-0-08"],
            "sorted_by_score_then_dense_rank": all((-a["rerank_score"], a["dense_rank"]) <= (-b["rerank_score"], b["dense_rank"])
                                                   for res in results for a, b in zip(res["chunk_top50"], res["chunk_top50"][1:])),
            "question_preserved_in_truncated_pair": cut[1:1 + len(q_ids)] == q_ids, "truncated_pair_tokens": len(cut),
            "rerank_wall_seconds": wall, "tokenize_seconds": tok_s, "forward_seconds": fwd_s,
            "padded_tokens": counts["padded"], "real_tokens_attention_mask": counts["real"],
            "padded_tokens_per_forward_second": counts["padded"] / fwd_s if fwd_s > 0 else None,
            "padded_tokens_per_wall_second": counts["padded"] / wall if wall > 0 else None,
            "batch_latency_ms": RS.stats(batch_ms), "question_embed_ms": RS.stats(embed_ms),
            "peak_rss": mem.peak_rss, "memory_samples": mem.samples,
            "staged_file_bytes": st["staged_file_bytes"], "staging_seconds": st["staging_seconds"]})
        co = resident and len(still) == 1 and rec["pairs_scored"] == 200
        rec["co_resident"] = {"status": "MEASURED" if co else "NOT_MEASURED", "both_loaded_before_timing": resident,
                              "bge_m3_used_during_timing": len(embed_ms) == len(queries), "resident_after_timing": len(still) == 1}
        if cg and cg["limit"]:
            peak = max(mem.peak_ws, cg["peak"] or 0)
            rec["memory"] = {"method": "cgroup v2 memory.current/memory.peak/memory.stat (working set = current - "
                                       "inactive_file; in-memory /tmp files are inside it, not added again)",
                             "limit": cg["limit"], "peak_working_set_sampled": mem.peak_ws, "cgroup_peak": cg["peak"],
                             "peak_used": peak, "official_extra_headroom_required": OFFICIAL_EXTRA_HEADROOM,
                             "headroom_after_peak": cg["limit"] - peak,
                             "headroom_pass": cg["limit"] - peak >= OFFICIAL_EXTRA_HEADROOM}
        else:
            peak = mem.peak_rss + st["staged_file_bytes"]
            limit = 16 * 2**30
            rec["memory"] = {"method": "NO_CGROUP_METRICS: peak RSS + staged file bytes (upper bound) against the 16 GiB "
                                       "profile limit", "limit": limit, "peak_used": peak,
                             "official_extra_headroom_required": OFFICIAL_EXTRA_HEADROOM, "headroom_after_peak": limit - peak,
                             "headroom_pass": limit - peak >= OFFICIAL_EXTRA_HEADROOM}
        ok = (rec["co_resident"]["status"] == "MEASURED" and rec["scores_finite"] and rec["repeat_scoring_identical_order"]
              and rec["tie_dense_order_kept"] and rec["sorted_by_score_then_dense_rank"]
              and rec["question_preserved_in_truncated_pair"] and rec["truncated_pair_tokens"] == RR.SPEC["max_length"]
              and rec["memory"]["headroom_pass"])
        rec["status"] = "PASS" if ok else "FAIL"
    except SmokeDenied as e:
        rec.update(code=e.code)
    except Exception as e:  # noqa: BLE001
        rec.update(code=getattr(e, "code", type(e).__name__))
    receipt.write_text(json.dumps(rec, indent=1, sort_keys=True, default=str), "utf-8")
    return rec


def report(out_dir: Path, rc: int) -> int:
    """Phase 3: both receipts to stdout; FAIL on a missing receipt, a failed phase or a non-zero command."""
    out = {"schema": SCHEMA, "phase": "report", "command_rc": rc}
    for name in ("stage", "measure"):
        p = out_dir / f"{name}.json"
        try:
            out[name] = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            out[name] = {"status": "RECEIPT_MISSING"}
    ok = rc == 0 and out["stage"].get("status") == "PASS" and out["measure"].get("status") == "PASS" and \
        out["measure"].get("co_resident", {}).get("status") == "MEASURED"
    out["status"] = "PASS" if ok else "FAIL"
    print(json.dumps(out, sort_keys=True, default=str))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("stage", "measure", "report"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rc", type=int, default=0)
    a = ap.parse_args(argv)
    if a.out.resolve() != Path("/tmp/out").resolve() and not os.environ.get("SMOKE_TEST_OUT"):
        print(json.dumps({"status": "FAIL", "code": "DENY_SMOKE_OUT"}))
        return 2
    if not a.out.is_dir():
        print(json.dumps({"status": "FAIL", "code": "OUT_MISSING"}))
        return 2
    if a.phase == "stage":
        return 0 if stage(a.out)["status"] == "PASS" else 1
    if a.phase == "measure":
        return 0 if measure(a.out)["status"] == "PASS" else 1
    return report(a.out, a.rc)


if __name__ == "__main__":
    sys.exit(main())

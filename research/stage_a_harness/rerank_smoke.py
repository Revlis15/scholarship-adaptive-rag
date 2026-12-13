"""E041R actual-model smoke (brief §11): synthetic pairs only, never the corpus, Dev queries, Gold or QREL.

Loads the pinned bge-reranker-v2-m3 snapshot with the runtime code (reranker.CrossEncoderScorer: verify_snapshot before
load, local files only, no remote code) and scores 4 synthetic questions x 50 synthetic passages = 200 pairs through
reranker.rerank_query (batch 4 -> 12 full batches + 1 partial batch of 2 per question). Records: load and warm-up time,
tokenization/forward time, padded tokens/s, batch latency, repeat-scoring consistency, tie policy, question preservation,
passage truncation, peak RSS and available memory. A RAM watchdog stops the process (exit 3) before host memory runs low.

Usage: rerank_smoke.py <snapshot_dir> <receipt.json> [--min-available-mib N] [--max-rss-mib N] [--co-resident <bge_m3_dir>]
"""

import argparse
import hashlib
import json
import math
import os
import platform
import random
import sys
import threading
import time
from pathlib import Path
from time import perf_counter

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(v, "4")

import psutil  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reranker as RR  # noqa: E402

SEED = 20261213
WORDS = ("synthetic", "grant", "tuition", "deadline", "applicant", "semester", "stipend", "criteria", "faculty", "renewal",
         "document", "transcript", "interview", "quota", "household", "income", "merit", "notice", "portal", "review",
         "học", "bổng", "hồ", "sơ", "hạn", "nộp", "sinh", "viên", "điểm", "xét", "duyệt", "kỳ", "năm", "thông", "báo")


def text(rng, n):
    return " ".join(rng.choice(WORDS) for _ in range(n))


def synthetic_set():
    """4 labelled-synthetic questions x 50 passages. Lengths 20..1100 words (several overflow 512 tokens); passages 7/8 of
    question 0 are byte-identical (tie policy); no real text."""
    rng = random.Random(SEED)
    queries = []
    for q in range(4):
        question = f"[SYNTHETIC SMOKE Q{q}] " + text(rng, 12 + 10 * q)
        lengths = [rng.choice((20, 60, 120, 200, 300, 380)) for _ in range(50)]
        for i in (5, 17, 33):
            lengths[i] = rng.choice((600, 800, 1100))
        passages = [f"[SYNTHETIC PASSAGE {q}-{i}] " + text(rng, n) for i, n in enumerate(lengths)]
        if q == 0:
            passages[8] = passages[7]
        dense = [(f"syn-{q}-{i:02d}", 1.0 - i / 100) for i in range(50)]
        queries.append({"question": question, "dense": dense, "texts": {cid: passages[i] for i, (cid, _) in enumerate(dense)}})
    return queries


class Watchdog(threading.Thread):
    def __init__(self, receipt_path, min_avail, max_rss):
        super().__init__(daemon=True)
        self.path, self.min_avail, self.max_rss = receipt_path, min_avail, max_rss
        self.proc = psutil.Process()
        self.peak_rss = self.proc.memory_info().rss
        self.min_seen = psutil.virtual_memory().available
        self.stop = threading.Event()

    def run(self):
        while not self.stop.wait(0.2):
            rss, avail = self.proc.memory_info().rss, psutil.virtual_memory().available
            self.peak_rss, self.min_seen = max(self.peak_rss, rss), min(self.min_seen, avail)
            if avail < self.min_avail or rss > self.max_rss:
                Path(self.path).write_text(json.dumps({"status": "ABORTED_RAM_GUARD", "rss_mib": rss >> 20,
                                                       "available_mib": avail >> 20}), "utf-8")
                os._exit(3)


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    pick = lambda p: xs[min(len(xs) - 1, int(math.ceil(p * len(xs))) - 1)]  # noqa: E731
    return {"n": len(xs), "mean": sum(xs) / len(xs), "p50": pick(0.5), "p95": pick(0.95), "max": xs[-1], "min": xs[0]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("snapshot", type=Path)
    ap.add_argument("receipt", type=Path)
    ap.add_argument("--min-available-mib", type=int, default=1200)
    ap.add_argument("--max-rss-mib", type=int, default=4500)
    ap.add_argument("--co-resident", type=Path)
    a = ap.parse_args()
    import torch
    torch.set_num_threads(RR.SPEC["torch_threads"])
    torch.set_num_interop_threads(1)
    vm0 = psutil.virtual_memory()
    dog = Watchdog(a.receipt, a.min_available_mib << 20, a.max_rss_mib << 20)
    dog.start()
    rec = {"schema": "sl26-e041r-actual-model-smoke-v1", "synthetic_only": True, "seed": SEED, "spec_sha256": RR.SPEC_SHA256,
           "model_id": RR.MODEL_ID, "revision": RR.REVISION, "python": sys.version.split()[0], "executable": sys.executable,
           "platform": platform.platform(), "processor": platform.processor(), "logical_cpus": psutil.cpu_count(),
           "torch_threads": None, "interop_threads": None, "available_mib_before": vm0.available >> 20,
           "total_mib": vm0.total >> 20, "rss_mib_before_load": psutil.Process().memory_info().rss >> 20}
    t0 = perf_counter()
    scorer = RR.CrossEncoderScorer(a.snapshot)  # verify_snapshot (SHA-256 + size of the 6 files) then load
    rec["cold_load_seconds_incl_verify"] = perf_counter() - t0
    rec["load_seconds"] = scorer.load_seconds
    rec["runtime"] = {k: v for k, v in scorer.runtime().items() if k != "files"}
    rec["torch_threads"], rec["interop_threads"] = torch.get_num_threads(), torch.get_num_interop_threads()
    rec["rss_mib_after_load"] = psutil.Process().memory_info().rss >> 20
    tok = scorer.tokenizer
    queries = synthetic_set()
    # warm-up: 2 batches of 4 synthetic pairs, untimed in the results (as the runtime warm-up)
    w0 = perf_counter()
    for _ in range(2):
        scorer.score(queries[0]["question"], [queries[0]["texts"]["syn-0-00"]] * 4, {"tokenize_ms": 0.0, "inference_ms": 0.0})
    rec["warmup_seconds"] = perf_counter() - w0
    batch_ms, padded, real_tokens, results = [], 0, 0, []

    class Timed:
        def __call__(self, question, passages, timing):
            nonlocal padded, real_tokens
            enc = tok([question] * len(passages), list(passages), padding=RR.SPEC["padding"], truncation=RR.SPEC["truncation"],
                      max_length=RR.SPEC["max_length"])
            width = max(len(x) for x in enc["input_ids"])
            padded += width * len(passages)
            real_tokens += sum(sum(m) for m in enc["attention_mask"])  # non-padding tokens
            b0 = perf_counter()
            out = scorer.score(question, passages, timing)
            batch_ms.append((perf_counter() - b0) * 1000)
            return out

    timed = Timed()
    checks = []
    r0 = perf_counter()
    for q in queries:
        res = RR.rerank_query(q["question"], q["dense"], q["texts"], timed, lambda step: checks.append(step),
                              lengths=scorer.pair_lengths)
        results.append(res)
    rerank_wall = perf_counter() - r0
    tok_ms = sum(r["timing"]["tokenize_ms"] for r in results)
    inf_ms = sum(r["timing"]["inference_ms"] for r in results)
    # repeat-scoring consistency (question 1 scored again, full 50)
    again = RR.rerank_query(queries[1]["question"], queries[1]["dense"], queries[1]["texts"], scorer.score, lambda s: None)
    first = {r["chunk_id"]: r["rerank_score"] for r in results[1]["chunk_top50"]}
    diffs = [abs(first[r["chunk_id"]] - r["rerank_score"]) for r in again["chunk_top50"]]
    # tie policy: identical passages 7 and 8 of question 0 -> equal scores, dense rank 8 before 9
    r0top = results[0]["chunk_top50"]
    pos = {r["chunk_id"]: i for i, r in enumerate(r0top)}
    s7 = next(r["rerank_score"] for r in r0top if r["chunk_id"] == "syn-0-07")
    s8 = next(r["rerank_score"] for r in r0top if r["chunk_id"] == "syn-0-08")
    order_ok = all((-a["rerank_score"], a["dense_rank"]) <= (-b["rerank_score"], b["dense_rank"])
                   for res in results for a, b in zip(res["chunk_top50"], res["chunk_top50"][1:]))
    # question preserved, passage truncated (overflow pair of question 0)
    q0, long_p = queries[0]["question"], queries[0]["texts"]["syn-0-05"]
    full = tok(q0, long_p, truncation=False)["input_ids"]
    cut = tok(q0, long_p, truncation=RR.SPEC["truncation"], max_length=RR.SPEC["max_length"])["input_ids"]
    q_ids = tok(q0, add_special_tokens=False)["input_ids"]
    rec.update({
        "pairs_scored": sum(r["pairs"] for r in results), "questions": len(results),
        "batches": sum(r["timing"]["batches"] for r in results), "partial_final_batch_size": 50 % RR.SPEC["batch_size"],
        "authority_checks": len(checks), "scores_finite": all(math.isfinite(r["rerank_score"]) for res in results for r in res["chunk_top50"]),
        "logit_shape_checked_per_batch": True,
        "repeat_scoring_max_abs_diff": max(diffs), "repeat_scoring_identical_order": [r["chunk_id"] for r in again["chunk_top50"]] ==
        [r["chunk_id"] for r in results[1]["chunk_top50"]],
        "tie_identical_passages_equal_scores": s7 == s8, "tie_dense_order_kept": pos["syn-0-07"] < pos["syn-0-08"],
        "sorted_by_score_then_dense_rank": order_ok, "ties_reported": [r["ties"] for r in results],
        "question_preserved_in_truncated_pair": cut[1:1 + len(q_ids)] == q_ids, "overflow_pair_untruncated_tokens": len(full),
        "overflow_pair_truncated_tokens": len(cut), "pairs_truncated": [r["pairs_truncated"] for r in results],
        "rerank_wall_seconds": rerank_wall, "tokenize_seconds": tok_ms / 1000, "forward_seconds": inf_ms / 1000,
        "padded_tokens": padded, "real_tokens": real_tokens, "padded_tokens_per_forward_second": padded / (inf_ms / 1000),
        "padded_tokens_per_wall_second": padded / rerank_wall, "batch_latency_ms": stats(batch_ms),
        "membership_sha256_per_question": [r["membership_sha256"] for r in results],
        "scores_sha256": hashlib.sha256(json.dumps([[r["rerank_score"] for r in res["chunk_top50"]] for res in results]).encode()).hexdigest(),
    })
    rec["rss_mib_after_scoring"] = psutil.Process().memory_info().rss >> 20
    if a.co_resident:
        need = 2600 << 20
        avail = psutil.virtual_memory().available
        if avail - need < (a.min_available_mib << 20):
            rec["co_resident"] = {"status": "SKIPPED_RAM_GUARD", "available_mib": avail >> 20, "needed_mib": need >> 20}
        else:
            from sentence_transformers import SentenceTransformer
            c0 = perf_counter()
            emb = SentenceTransformer(str(a.co_resident), device="cpu", local_files_only=True, trust_remote_code=False)
            emb.encode(["[SYNTHETIC] co-resident probe"], normalize_embeddings=True)
            q = scorer.score(queries[2]["question"], [queries[2]["texts"]["syn-2-00"]] * 4, {"tokenize_ms": 0.0, "inference_ms": 0.0})
            rec["co_resident"] = {"status": "MEASURED", "load_seconds": perf_counter() - c0, "finite": all(map(math.isfinite, q)),
                                  "rss_mib": psutil.Process().memory_info().rss >> 20}
    dog.stop.set()
    rec["peak_rss_mib"] = max(dog.peak_rss, psutil.Process().memory_info().rss) >> 20
    rec["min_available_mib_seen"] = dog.min_seen >> 20
    rec["status"] = "PASS" if (rec["scores_finite"] and rec["repeat_scoring_identical_order"] and rec["tie_dense_order_kept"]
                               and rec["sorted_by_score_then_dense_rank"] and rec["question_preserved_in_truncated_pair"]
                               and rec["overflow_pair_truncated_tokens"] == RR.SPEC["max_length"]
                               and rec["pairs_scored"] == 200) else "FAIL"
    with open(a.receipt, "x", encoding="utf-8") as f:
        json.dump(rec, f, indent=1, sort_keys=True)
    print(json.dumps({k: rec[k] for k in ("status", "peak_rss_mib", "cold_load_seconds_incl_verify", "warmup_seconds",
                                          "padded_tokens_per_forward_second", "repeat_scoring_max_abs_diff")}))
    return 0 if rec["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

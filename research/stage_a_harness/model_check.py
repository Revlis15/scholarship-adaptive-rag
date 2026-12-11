"""B0 model step (research venv, offline, NETGUARD on). Loads each staged model at its exact revision
from the local HF cache view, encodes synthetic text on CPU and (if present) on the L4 GPU in the
model's loaded precision, and records dimension, norms, CPU/GPU numerical differences, ranking
agreement, GPU repeatability, truncation and peak memory. Usage: model_check.py <out.json>"""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np  # noqa: E402
import torch  # noqa: E402
from sentence_transformers import SentenceTransformer  # noqa: E402

from models import MODELS, PASSAGES, QUERIES  # noqa: E402

torch.backends.cuda.matmul.allow_tf32 = False
torch.backends.cudnn.allow_tf32 = False


def l2(a):
    return a / np.linalg.norm(a, axis=1, keepdims=True)


def encode(model, texts, batch):
    return np.asarray(model.encode(texts, batch_size=batch, normalize_embeddings=False, convert_to_numpy=True,
                                   show_progress_bar=False), dtype=np.float64)


def run(device, model_id, pin):
    t0 = time.perf_counter()
    model = SentenceTransformer(model_id, revision=pin["revision"], device=device, local_files_only=True)
    model.max_seq_length = pin["max_seq_length"]
    load_s = time.perf_counter() - t0
    dtype = str(next(model.parameters()).dtype)
    p = [pin["passage_prefix"] + t for t in PASSAGES]
    q = [pin["query_prefix"] + t for t in QUERIES]
    lengths = [len(x) for x in model.tokenizer(p + q, truncation=False)["input_ids"]]
    t1 = time.perf_counter()
    P, Q = encode(model, p, pin["batch_size"]), encode(model, q, pin["batch_size"])
    enc_s = time.perf_counter() - t1
    repeat = None
    if device == "cuda":
        P2 = encode(model, p, pin["batch_size"])
        repeat = float(np.max(np.abs(P2 - P)))
    del model
    return {"P": P, "Q": Q, "dtype": dtype, "load_seconds": load_s, "encode_seconds": enc_s,
            "truncated_inputs": sum(n > pin["max_seq_length"] for n in lengths), "repeat_max_abs": repeat}


def main(out):
    cuda = torch.cuda.is_available()
    env = {"torch": torch.__version__, "torch_cuda": torch.version.cuda, "cuda_available": cuda,
           "cudnn": torch.backends.cudnn.version() if cuda else None,
           "device_name": torch.cuda.get_device_name(0) if cuda else None,
           "capability": list(torch.cuda.get_device_capability(0)) if cuda else None,
           "tf32_matmul": torch.backends.cuda.matmul.allow_tf32, "threads": torch.get_num_threads(),
           "hf_offline": os.environ.get("HF_HUB_OFFLINE"), "netguard": os.environ.get("NETGUARD")}
    if cuda:
        x = torch.randn(256, 256, device="cuda")
        env["cuda_matmul_smoke"] = bool(torch.isfinite(x @ x).all().item())
    results, ok = {}, True
    for model_id, pin in MODELS.items():
        cpu = run("cpu", model_id, pin)
        r = {"revision": pin["revision"], "cpu_dtype": cpu["dtype"], "dimension": int(cpu["P"].shape[1]),
             "dimension_ok": cpu["P"].shape[1] == pin["dimension"], "cpu_raw_norms": [float(n) for n in np.linalg.norm(cpu["P"], axis=1)],
             "cpu_load_seconds": cpu["load_seconds"], "cpu_encode_seconds": cpu["encode_seconds"],
             "truncated_inputs": cpu["truncated_inputs"]}
        ok &= r["dimension_ok"] and r["truncated_inputs"] >= 1
        if cuda:
            torch.cuda.reset_peak_memory_stats()
            gpu = run("cuda", model_id, pin)
            a = l2(np.vstack([cpu["P"], cpu["Q"]]))
            b = l2(np.vstack([gpu["P"], gpu["Q"]]))
            d = 1 - np.sum(a * b, axis=1)
            rank_cpu = np.argsort(-(l2(cpu["Q"]) @ l2(cpu["P"]).T), axis=1)
            rank_gpu = np.argsort(-(l2(gpu["Q"]) @ l2(gpu["P"]).T), axis=1)
            r.update({"gpu_dtype": gpu["dtype"], "gpu_load_seconds": gpu["load_seconds"], "gpu_encode_seconds": gpu["encode_seconds"],
                      "cpu_gpu_one_minus_cos_max": float(d.max()), "cpu_gpu_one_minus_cos_median": float(np.median(d)),
                      "top1_agreement": float(np.mean(rank_cpu[:, 0] == rank_gpu[:, 0])),
                      "full_ranking_agreement": float(np.mean(np.all(rank_cpu == rank_gpu, axis=1))),
                      "gpu_repeat_max_abs": gpu["repeat_max_abs"], "gpu_peak_allocated_bytes": int(torch.cuda.max_memory_allocated())})
            torch.cuda.empty_cache()
        results[model_id] = r
    data = {"environment": env, "models": results, "status": "PASS" if ok else "FAIL",
            "note": "Synthetic text only. CPU/GPU differences are recorded, not judged here; B1 tolerances are frozen separately before real queries."}
    Path(out).write_text(json.dumps(data, indent=1), "utf-8")
    print(json.dumps({"model_check": data["status"], "cuda": cuda}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

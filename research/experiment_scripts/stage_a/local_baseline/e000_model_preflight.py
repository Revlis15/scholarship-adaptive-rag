"""Offline E5 CPU smoke test using only synthetic text and the pinned cache."""

import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import sys
from time import perf_counter

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""

import psutil
import torch

from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.embedding import LocalModelEmbedder, l2_normalise

ROOT = Path(__file__).resolve().parent
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
WEIGHT_SHA = "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477"
MODEL_FILES = (
    "config.json", "model.safetensors", "modules.json", "sentence_bert_config.json",
    "special_tokens_map.json", "sentencepiece.bpe.model", "tokenizer_config.json", "tokenizer.json",
    "1_Pooling/config.json",
)


def memory():
    info = psutil.Process().memory_info()
    ram = psutil.virtual_memory()
    return {"rss_bytes": info.rss, "peak_working_set_bytes": getattr(info, "peak_wset", info.rss),
            "system_available_bytes": ram.available, "system_total_bytes": ram.total,
            "swap_free_bytes": psutil.swap_memory().free}


def pin_cpu():
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)


def cache_identity():
    from huggingface_hub import snapshot_download

    cache = Path(snapshot_download(
        "intfloat/multilingual-e5-small", revision=REVISION, local_files_only=True,
        allow_patterns=list(MODEL_FILES),
    ))
    assert cache.name == REVISION
    hashes = {}
    for name in MODEL_FILES:
        with (cache / name).open("rb") as file:
            hashes[name] = hashlib.file_digest(file, "sha256").hexdigest()
    assert hashes["model.safetensors"] == WEIGHT_SHA
    assert (cache / "model.safetensors").stat().st_size == 470_641_600
    pooling = json.loads((cache / "1_Pooling/config.json").read_bytes())
    assert pooling["pooling_mode_mean_tokens"] and pooling["word_embedding_dimension"] == 384
    assert not any(value for name, value in pooling.items()
                   if name.startswith("pooling_mode_") and name != "pooling_mode_mean_tokens")
    return hashes, pooling


def main():
    assert __debug__ and len(sys.argv) == 2
    pin_cpu()
    config = PipelineConfig.model_validate_json(
        (ROOT / "E000_UNSIGNED_RUNTIME/extended/pipeline.json").read_bytes()
    ).embedding
    assert (config.model_id, config.revision, config.dimension, config.batch_size,
            config.max_seq_length, config.query_prefix, config.passage_prefix) == (
        "intfloat/multilingual-e5-small", REVISION, 384, 4, 512, "query: ", "passage: "
    )
    before = memory()
    # The run uses one CPU process and one loaded model. Measure actual residency and
    # leave a margin for the host; ample pagefile headroom makes the smoke reversible.
    assert before["system_available_bytes"] > 768 * 2**20 and before["swap_free_bytes"] > 2**31, (
        "insufficient host or pagefile headroom for the CPU smoke"
    )
    hashes, pooling = cache_identity()
    official = json.loads((ROOT / "e000_model_source_integrity.json").read_bytes())
    assert official["status"] == "VERIFIED_EXACT_REVISION" and official["revision"] == REVISION
    assert {name: item["sha256"] for name, item in official["files"].items()} == hashes
    start = perf_counter()
    embed = LocalModelEmbedder(config)
    query = "Hồ sơ học bổng cần những giấy tờ nào?"
    docs = ["Hồ sơ học bổng cần bảng điểm và thư giới thiệu.",
            "A synthetic applicant must submit an academic transcript.",
            "Bản tổng hợp lịch thi đấu bóng đá cuối tuần.",
            "synthetic repeated sequence " * 650]
    q1 = embed.embed_query(query)
    initialized = perf_counter()
    vectors1 = embed.embed_documents(docs)
    vectors2 = embed.embed_documents(docs)
    q2 = embed.embed_query(query)
    inner = embed._inner
    assert inner is not None
    model = inner._model
    assert model.device.type == "cpu" and model.max_seq_length == 512
    lengths = [len(ids) for ids in model.tokenizer(
        ["passage: " + text for text in docs], truncation=False)["input_ids"]]
    assert sum(n > 512 for n in lengths) == 1 and inner.truncated_inputs == 2
    truncated = model.tokenizer(
        ["passage: " + docs[-1]], truncation=True, max_length=512)["input_ids"]
    assert len(truncated[0]) == 512
    query_expected = l2_normalise(inner.embed(["query: " + query])[0], 384)
    passages_expected = [l2_normalise(v, 384) for v in inner.embed(["passage: " + t for t in docs])]
    assert q1 == query_expected and vectors1 == passages_expected
    all_vectors = [q1, q2, *vectors1, *vectors2]
    assert all(len(v) == 384 and all(math.isfinite(x) for x in v)
               and abs(math.sqrt(math.fsum(x*x for x in v)) - 1) < 1e-9 for v in all_vectors)
    deviation = max(abs(a - b) for x, y in zip([q1, *vectors1], [q2, *vectors2], strict=True)
                    for a, b in zip(x, y, strict=True))
    assert deviation <= 1e-7
    assert math.fsum(a*b for a, b in zip(q1, vectors1[0], strict=True)) > math.fsum(
        a*b for a, b in zip(q1, vectors1[2], strict=True))
    after = memory()
    assert after["system_available_bytes"] > 256 * 2**20 and after["swap_free_bytes"] > 2**31, (
        "insufficient post-load host or pagefile headroom"
    )
    record = {
        "status": "PASS_REAL_MODEL_CPU_OFFLINE_SYNTHETIC",
        "model_id": config.model_id, "revision": REVISION, "files_sha256": hashes,
        "official_source_receipt_sha256": sha256_hex((ROOT / "e000_model_source_integrity.json").read_bytes()),
        "pooling": pooling, "device": str(model.device), "threads": 4, "interop_threads": 1,
        "dimension": 384, "sequence_limit": 512, "batch_size": 4, "max_repeated_delta": deviation,
        "synthetic_passage_token_lengths": lengths, "synthetic_truncated_inputs_per_call": 1,
        "synthetic_vector_sha256": sha256_hex(canonical_json([q1, *vectors1])),
        "dependency_lock_sha256": sha256_hex((ROOT / "e000-runtime-packages.lock.txt").read_bytes()),
        "initial_encode_seconds": initialized - start, "memory_before": before, "memory_after": after,
        "python": sys.version.split()[0], "platform": platform.platform(),
        "versions": {p: importlib.metadata.version(p) for p in
                     ("torch", "sentence-transformers", "transformers", "numpy", "psutil", "psycopg")},
    }
    Path(sys.argv[1]).write_bytes(canonical_json(record))
    print(json.dumps(record))


if __name__ == "__main__":
    main()

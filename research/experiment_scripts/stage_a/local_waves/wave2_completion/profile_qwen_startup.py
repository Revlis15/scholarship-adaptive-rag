"""Measure Qwen3 model load separately from encoding using a synthetic query."""

from time import perf_counter

from official import WAVE2, QWEN_REV, read, save
from execution_core import OUT, ROOT, PipelineConfig, LocalModelEmbedder
from e000_model_preflight import memory, pin_cpu
from pathlib import Path
import os


def main():
    from download_qwen import verify
    from sarag.adapters.embeddings import SentenceTransformerEmbedder

    package = WAVE2 / "next_unsigned/E004Q"
    config = PipelineConfig.load(package / "pipeline.json").embedding
    spec = read(package / "package.json")
    assert config.revision == QWEN_REV and config.model_key == spec["model_key"]
    receipt = read(WAVE2 / "qwen_download_verified.json")
    cache = Path(receipt["cache"])
    tree = {row["path"]: row for row in read(ROOT / "wave1_completion/qwen3-public-tree.json")}
    root = cache / "models--Qwen--Qwen3-Embedding-0.6B" / "snapshots" / QWEN_REV
    assert len(receipt["files"]) == 9 and all(verify(root / n, tree[n]) for n in receipt["files"])
    os.environ["HF_HUB_CACHE"] = str(cache)
    import huggingface_hub.constants

    huggingface_hub.constants.HF_HUB_CACHE = str(cache)
    pin_cpu()
    started = perf_counter()
    import sentence_transformers
    import_seconds = perf_counter() - started
    model = LocalModelEmbedder(config)
    before = memory()
    started = perf_counter()
    model._inner = SentenceTransformerEmbedder(config.spec(), local_files_only=True, batch_size=config.batch_size)
    load = perf_counter() - started
    loaded = memory()
    dtype = str(next(model._inner._model.parameters()).dtype)
    assert dtype == "torch.bfloat16"
    started = perf_counter()
    vector = model.embed_query("synthetic model startup profile")
    encode = perf_counter() - started
    assert len(vector) == 1024 and abs(sum(x*x for x in vector) - 1.0) < 1e-6
    save(OUT / "QWEN_STARTUP_DIAGNOSTIC.json", {
        "scope": "offline separate process, synthetic-only diagnostic",
        "revision": config.revision, "model_key": config.model_key,
        "dtype": dtype, "sentence_transformers": sentence_transformers.__version__,
        "library_import_seconds": import_seconds, "weights_tokenizer_load_seconds": load,
        "first_synthetic_encode_seconds_after_load": encode,
        "before_load": before, "after_load": loaded,
    })


if __name__ == "__main__":
    main()

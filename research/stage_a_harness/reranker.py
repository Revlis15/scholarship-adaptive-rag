"""E041R cross-encoder reranker (Stage B-R1; owner decision 12/12/2026: BAAI/bge-reranker-v2-m3, FP32, GCP CPU profile).

Everything that defines the treatment is the immutable ``SPEC`` below. Its canonical SHA-256 is embedded in the E041R
pipeline_id (``PIPELINE_ID``), so the owner-signed pipeline_config_hash binds the full reranker specification (model,
exact revision, every file digest, input format, truncation, padding, batch, threads, score, order, depths).

Treatment, per query, inside one execution and on the same candidates as the control:
  control    the dense top-50 of E004M (vpzbb parent, unchanged order), cut at 10;
  treatment  the same 50 chunk IDs scored by the cross-encoder on (question, chunk text) pairs, ordered by the raw logit
             (descending), ties by the dense rank (ascending), cut at 10.
No candidate is added, removed or replaced; no score threshold, normalisation (sigmoid), blending or fusion.

Failure rule (pre-registered): a missing candidate or candidate text, a non-finite score, a score count mismatch or any
inference error raises ``RerankIntegrityError``; the query is not scored by a fallback, the execution stops and is classified
as an integrity/completion failure (never as a scientific result). Authority (RA-01) is checked before and after every
bounded batch; a batch whose post-check fails is discarded unused.

The model is loaded only through transformers ``AutoTokenizer`` / ``AutoModelForSequenceClassification`` from a local
snapshot whose every file matches ``FILES`` (``local_files_only=True``, ``trust_remote_code=False``). Nothing here downloads.
No query or document text is logged.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from time import perf_counter

MODEL_ID = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"  # full commit of the owner-selected short revision 953dc6f6
# SHA-256 of every file the loader reads (LFS SHA-256 from the Hub tree of REVISION for the LFS files; SHA-256 of the
# exact bytes at REVISION for the small files). Read from the Hub API on 12/12/2026; weights NOT downloaded.
FILES = {
    "config.json": "13dcd6c31d9fec9d1d8e158702072f62d7fa7d312a64b9fe057bec9a08cfe41a",
    "model.safetensors": "d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "special_tokens_map.json": "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835",
    "tokenizer.json": "69564b696052886ed0ac63fa393e928384e0f8caada38c1f4864a9bfbf379c15",
    "tokenizer_config.json": "7e4c1cc848840aeccdd763458c18dd525eb0f795c992e00ebe9c28554e7db2d4",
}
FILE_BYTES = {"model.safetensors": 2271071852, "sentencepiece.bpe.model": 5069051, "tokenizer.json": 17098273,
              "config.json": 795, "special_tokens_map.json": 964, "tokenizer_config.json": 1173}

SPEC = {
    "schema": "sl26-e041r-rerank-spec-v1",
    "experiment": "E041R",
    "model_id": MODEL_ID,
    "revision": REVISION,
    "license": "apache-2.0",
    "files_sha256": FILES,
    "architecture": "XLMRobertaForSequenceClassification",
    "num_labels": 1,
    "loader": "transformers AutoTokenizer + AutoModelForSequenceClassification; local_files_only=True; trust_remote_code=False",
    "dtype": "float32",
    "device": "cpu",
    "mode": "model.eval() + torch.inference_mode()",
    "pair": "tokenizer(text=question, text_pair=chunk_text); no prefix, no instruction, texts verbatim",
    "max_length": 512,
    "truncation": "only_second",  # the question is kept whole; only the chunk text is cut (pair-level, from the end)
    "padding": "longest",  # within one batch
    "batch_size": 4,
    "torch_threads": 4,  # same CPU thread profile as E004M@GCP (OMP/MKL 4, torch 4)
    "score": "raw logits[:, 0] as float32 (no sigmoid, no threshold, no blending)",
    "order": "score descending, ties by dense rank ascending",
    "candidate_depth": 50,
    "final_depth": 10,
    "control": "dense order of the same candidates (E004M, parent vpzbb)",
}


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


SPEC_SHA256 = hashlib.sha256(canonical(SPEC)).hexdigest()
PIPELINE_ID = "e041r-rerank-" + SPEC_SHA256  # 77 characters, within the PipelineConfig pipeline_id pattern
# Same shape as models.MODELS entries so the model-fetch/model-cache steps can pin it; not part of models.MODELS (whose
# model check loads SentenceTransformer embedders).
RERANKERS = {MODEL_ID: {"revision": REVISION, "files": dict(FILES), "groups": ["E041R"]}}
# A-02: bound of the per-query diagnostic tokenization (50 untruncated pairs; tokenizer-only, measured in milliseconds).
DIAGNOSTIC_MAX_S = 30


class RerankIntegrityError(Exception):
    """Pre-registered integrity failure of the reranking step; ``code`` is a stable content-free string."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


def check_spec(pipeline_id: str) -> str:
    """The signed pipeline_id must carry exactly this image's reranker specification."""
    if pipeline_id != PIPELINE_ID:
        raise RerankIntegrityError("DENY_RERANK_SPEC", "pipeline_id does not bind this reranker specification")
    return SPEC_SHA256


def verify_snapshot(snapshot: Path) -> dict:
    """Every file of the local snapshot against FILES (exact set, SHA-256, size) before any load."""
    snapshot = Path(snapshot)
    present = {p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file()}
    if present != set(FILES):
        raise RerankIntegrityError("DENY_RERANK_MODEL_FILES", "file set differs from the pinned revision")
    out = {}
    for name, digest in FILES.items():
        h = hashlib.sha256()
        with open(snapshot / name, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        size = (snapshot / name).stat().st_size
        if h.hexdigest() != digest or size != FILE_BYTES[name]:
            raise RerankIntegrityError("DENY_RERANK_MODEL_FILES", f"{name} differs from the pinned revision")
        out[name] = {"sha256": digest, "bytes": size}
    return out


class CrossEncoderScorer:
    """Loads the pinned snapshot with transformers (no network, no remote code) and scores (question, passage) pairs."""

    def __init__(self, snapshot: Path) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.files = verify_snapshot(snapshot)
        t0 = perf_counter()
        if torch.get_num_threads() != SPEC["torch_threads"]:
            torch.set_num_threads(SPEC["torch_threads"])
        self.tokenizer = AutoTokenizer.from_pretrained(str(snapshot), local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            str(snapshot), local_files_only=True, trust_remote_code=False, dtype=torch.float32)  # transformers 5.x API
        self.model.eval()
        self._torch = torch
        cfg = self.model.config
        if type(self.model).__name__ != SPEC["architecture"] or cfg.num_labels != SPEC["num_labels"]:
            raise RerankIntegrityError("DENY_RERANK_MODEL", "architecture/labels")
        if next(self.model.parameters()).dtype != torch.float32 or next(self.model.parameters()).device.type != "cpu":
            raise RerankIntegrityError("DENY_RERANK_MODEL", "dtype/device")
        self.load_seconds = perf_counter() - t0

    def runtime(self) -> dict:
        t = self._torch
        return {"model_id": MODEL_ID, "revision": REVISION, "spec_sha256": SPEC_SHA256, "architecture": type(self.model).__name__,
                "dtype": str(next(self.model.parameters()).dtype), "device": "cpu", "training": self.model.training,
                "torch_threads": t.get_num_threads(), "tokenizer": type(self.tokenizer).__name__,
                "transformers": __import__("transformers").__version__, "torch": t.__version__,
                "load_seconds": self.load_seconds, "files": self.files}

    def pair_lengths(self, question: str, passages: Sequence[str]) -> list[int]:
        """Untruncated pair lengths (diagnostic: pair-level truncation count)."""
        enc = self.tokenizer([question] * len(passages), list(passages), truncation=False)
        return [len(ids) for ids in enc["input_ids"]]

    def score(self, question: str, passages: Sequence[str], timing: dict) -> list[float]:
        t0 = perf_counter()
        enc = self.tokenizer([question] * len(passages), list(passages), padding=SPEC["padding"],
                             truncation=SPEC["truncation"], max_length=SPEC["max_length"], return_tensors="pt")
        t1 = perf_counter()
        with self._torch.inference_mode():
            logits = self.model(**enc).logits
        t2 = perf_counter()
        timing["tokenize_ms"] += (t1 - t0) * 1000
        timing["inference_ms"] += (t2 - t1) * 1000
        if tuple(logits.shape) != (len(passages), 1) or logits.dtype != self._torch.float32:
            raise RerankIntegrityError("RERANK_SCORE_SHAPE", "logits shape/dtype")
        return [float(x) for x in logits[:, 0].tolist()]


def membership_sha256(chunk_ids: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(sorted(chunk_ids)).encode("utf-8")).hexdigest()


def rerank_query(question: str, dense: Sequence[tuple[str, float]], texts: dict[str, str],
                 score: Callable[[str, Sequence[str], dict], Sequence[float]], authorize: Callable[[str], object], *,
                 lengths: Callable[[str, Sequence[str]], Sequence[int]] | None = None,
                 batch_size: int = SPEC["batch_size"], depth: int = SPEC["candidate_depth"],
                 final: int = SPEC["final_depth"]) -> dict:
    """Score exactly the dense candidates of one query and order them. ``authorize(step)`` is the live authority check
    (raises on denial); it runs before every batch and after it, before the batch's scores are kept."""
    ids = [cid for cid, _ in dense]
    if len(ids) != depth or len(set(ids)) != depth:
        raise RerankIntegrityError("RERANK_MISSING_CANDIDATE", "candidate list is not exactly the dense depth")
    missing = [cid for cid in ids if not isinstance(texts.get(cid), str) or not texts[cid]]
    if missing:
        raise RerankIntegrityError("RERANK_MISSING_CANDIDATE", f"{len(missing)} candidate text(s) unavailable")
    timing = {"tokenize_ms": 0.0, "inference_ms": 0.0, "sort_ms": 0.0, "authorize_ms": 0.0, "batches": 0}
    truncated = None
    if lengths is not None:
        n = list(lengths(question, [texts[c] for c in ids]))
        truncated = sum(x > SPEC["max_length"] for x in n)
    scores: list[float] = []
    for start in range(0, depth, batch_size):
        batch = ids[start:start + batch_size]
        a0 = perf_counter()
        authorize("rerank_batch")
        timing["authorize_ms"] += (perf_counter() - a0) * 1000
        try:
            got = [float(s) for s in score(question, [texts[c] for c in batch], timing)]
        except RerankIntegrityError:
            raise
        except Exception as e:  # noqa: BLE001  pre-registered: no fallback, the execution stops
            raise RerankIntegrityError("RERANK_INFERENCE_FAILURE", type(e).__name__) from None
        if len(got) != len(batch):
            raise RerankIntegrityError("RERANK_SCORE_SHAPE", "score count")
        if not all(math.isfinite(s) for s in got):
            raise RerankIntegrityError("RERANK_NON_FINITE_SCORE", "non-finite score")
        a1 = perf_counter()
        authorize("rerank_batch_post")  # a denial here discards this batch (raised before it is kept)
        timing["authorize_ms"] += (perf_counter() - a1) * 1000
        scores.extend(got)
        timing["batches"] += 1
    s0 = perf_counter()
    order = sorted(range(depth), key=lambda i: (-scores[i], i))
    timing["sort_ms"] = (perf_counter() - s0) * 1000
    ranked = [{"chunk_id": ids[i], "rerank_score": scores[i], "dense_rank": i + 1} for i in order]
    if membership_sha256([r["chunk_id"] for r in ranked]) != membership_sha256(ids):
        raise RerankIntegrityError("RERANK_MEMBERSHIP", "treatment membership differs from control")
    return {"chunk_top50": ranked, "chunk_top10": ranked[:final], "membership_sha256": membership_sha256(ids),
            "pairs": depth, "pairs_truncated": truncated, "ties": depth - len({scores[i] for i in range(depth)}),
            "timing": timing}


def describe() -> dict:
    return {"spec": SPEC, "spec_sha256": SPEC_SHA256, "pipeline_id": PIPELINE_ID,
            "module_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


if __name__ == "__main__":
    print(json.dumps(describe(), indent=1, sort_keys=True))

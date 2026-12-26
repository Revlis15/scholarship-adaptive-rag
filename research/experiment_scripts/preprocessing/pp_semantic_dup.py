"""SL26-RP1-PP-SEMDUP-V1: semantic-duplicate diagnostic over the 438 E004M chunks (LOCAL CPU, diagnostic only).

Encodes each chunk with BGE-M3 whose files are byte-identical to the pinned revision 57aacf85 (hashes checked
below), FP32, max_seq_length 512, normalized embeddings, then reports chunk pairs with cosine >= thresholds and
how often such pairs occupy the same E004M top-10. Not a retrieval metric; not an official run. Output holds
chunk-ID prefixes, document IDs and cosines only.

Usage: python -I pp_semantic_dup.py <model_dir> <out_json>
"""
from __future__ import annotations

import collections
import hashlib
import json
import sys
from pathlib import Path

PH = Path(r"D:\VSC\Đồ án 2026\SCHOLARLENS_CODEX_HANDOFF_20261123\local_execution_20261123\phase11_research_initialization")
CHUNKS = PH / "research_profile_20261215" / "stage_c" / "inputs" / "e004m_chunks.jsonl"
RANKINGS = PH / "research_profile_20261215" / "evidence" / "main" / "rankings.jsonl"
PINNED = {  # sha256 of the pinned BGE-M3 57aacf85 files (config/E041R-RP1-TOK512.config.json)
    "model.safetensors": "993b2248881724788dcab8c644a91dfd63584b6e5604ff2037cb5541e1e38e7e",
    "config.json": "26159e7ad065073448460117eb24b7a4572f6f4e78eadff65dc0a11c052449fa",
    "tokenizer.json": "21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08",
    "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "tokenizer_config.json": "a62b2b6784f990259fddef5f16388693a8043be4f69179e6a5257eeb3f9abac4",
    "modules.json": "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf",
    "1_Pooling/config.json": "e54c164a07274f2eb45bb724f54a79d1efcc90c41573887cd9a29aeee0597352",
}
THRESHOLDS = (0.98, 0.95, 0.90)


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(model_dir: Path, out: Path) -> None:
    for name, digest in PINNED.items():
        assert sha_file(model_dir / name) == digest, name
    import numpy as np
    import torch
    from sentence_transformers import SentenceTransformer

    torch.manual_seed(0)
    model = SentenceTransformer(str(model_dir), device="cpu")
    model.max_seq_length = 512
    rows = [json.loads(l) for l in CHUNKS.read_text(encoding="utf-8").splitlines() if l.strip()]
    vec = model.encode([r["text"] for r in rows], batch_size=4, normalize_embeddings=True, convert_to_numpy=True,
                       show_progress_bar=False).astype("float64")
    sim = vec @ vec.T
    n = len(rows)
    doc = [r["document_id"] for r in rows]
    cid = [r["chunk_id"] for r in rows]
    iu = np.triu_indices(n, 1)
    s = sim[iu]
    pairs = {t: [(int(i), int(j), float(v)) for i, j, v in zip(iu[0], iu[1], s) if v >= t] for t in THRESHOLDS}
    # how often a >=0.95 pair occupies two of the E004M top-10 slots for a Dev query
    idx = {c: k for k, c in enumerate(cid)}
    p95 = {(i, j) for i, j, _ in pairs[0.95]}
    co = collections.Counter()
    for l in RANKINGS.read_text(encoding="utf-8").splitlines():
        r = json.loads(l)
        top = [idx[x["chunk_id"]] for x in sorted(r["chunk_top50"], key=lambda x: (-x["cosine"], x["chunk_id"]))[:10]]
        k = sum(1 for a in range(10) for b in range(a + 1, 10) if (min(top[a], top[b]), max(top[a], top[b])) in p95)
        co["queries_with_pair"] += 1 if k else 0
        co["pair_slots"] += k
        co["cross_doc_pair_slots"] += sum(1 for a in range(10) for b in range(a + 1, 10)
                                         if (min(top[a], top[b]), max(top[a], top[b])) in p95 and doc[top[a]] != doc[top[b]])
    result = {
        "diagnostic_id": "SL26-RP1-PP-SEMDUP-V1",
        "status": "LOCAL_DIAGNOSTIC_NOT_A_RETRIEVAL_RUN",
        "model": {"id": "BAAI/bge-m3", "files_match_pinned_revision": "57aacf8560157b7c1d4f771ce1a199877aeeec74",
                  "dtype": "float32", "max_seq_length": 512, "normalize": True, "device": "cpu"},
        "chunks": n, "chunks_sha256": hashlib.sha256(CHUNKS.read_bytes()).hexdigest(),
        "cosine_distribution_offdiag": {"p50": float(np.percentile(s, 50)), "p95": float(np.percentile(s, 95)),
                                        "p99": float(np.percentile(s, 99)), "max": float(s.max())},
        "pairs_by_threshold": {str(t): {"pairs": len(v), "cross_document": sum(1 for i, j, _ in v if doc[i] != doc[j]),
                                        "chunks_involved": len({x for i, j, _ in v for x in (i, j)}),
                                        "documents_involved": len({doc[x] for i, j, _ in v for x in (i, j)})}
                               for t, v in pairs.items()},
        "pairs_ge_0_95": [{"a": cid[i][:12], "b": cid[j][:12], "doc_a": doc[i], "doc_b": doc[j], "cosine": round(v, 4)}
                          for i, j, v in sorted(pairs[0.95], key=lambda x: -x[2])],
        "e004m_top10_occupancy_ge_0_95": dict(co),
    }
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("pairs_by_threshold", "e004m_top10_occupancy_ge_0_95", "cosine_distribution_offdiag")}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))

"""Per-chunk truncation evidence of one sealed index (local, isolated: throwaway pgvector container with --network none,
tokenizer files loaded offline from a local directory whose bytes are pinned against the runtime model-cache receipt).

For every index member: chunk_id, text_sha256 (stored, re-verified from the text), token count of passage_prefix + text
WITHOUT truncation, using exactly the runtime counting call (tokenizer(..., truncation=False)). Truncated = count >
max_seq_length (the runtime definition, exp_gcp.py / e000_gcp.py). No official retrieval is re-run; no QREL is read.

usage: python truncation_evidence.py (--checkpoint DIR | --volume VOL --db DB) --index ID --pipeline pipeline.json
          --tokenizer-dir <snapshot dir> --model-cache <runtime b0_model_cache.json> --out out.json"""

import argparse
import hashlib
import json
from pathlib import Path

import index_identity_xenv as X

CHUNKS_SQL = """SELECT json_agg(json_build_object('chunk_id', c.chunk_id, 'text_sha256', c.text_sha256, 'text', c.text)
                ORDER BY c.chunk_id COLLATE "C")
FROM rag.chunks c JOIN rag.index_members m USING (chunk_set_id) WHERE m.index_id = :'idx';"""
TOKENIZER_FILES = ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model", "vocab.json",
                   "merges.txt")  # vocab/merges added 11/12 for Qwen (B3); the B2 e5 evidence pinned the first four


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--volume")
    src.add_argument("--checkpoint", type=Path)
    ap.add_argument("--db")
    ap.add_argument("--index", required=True)
    ap.add_argument("--pipeline", type=Path, required=True)
    ap.add_argument("--tokenizer-dir", type=Path, required=True)
    ap.add_argument("--model-cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    emb = json.loads(a.pipeline.read_bytes())["embedding"]
    runtime = json.loads(a.model_cache.read_bytes())["models"][emb["model_id"]]
    assert runtime["revision"] == emb["revision"], "runtime model revision differs from the signed pipeline"
    pinned = {}
    for f in TOKENIZER_FILES:
        p = a.tokenizer_dir / f
        if p.exists() or f in runtime["files"]:
            got = sha(p.read_bytes())
            assert got == runtime["files"][f]["sha256"], f"local tokenizer file {f} differs from the runtime model cache"
            pinned[f] = got
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(str(a.tokenizer_dir), local_files_only=True)
    name = X.start(a.volume)
    try:
        db = a.db
        if a.checkpoint:
            db = db or json.loads((a.checkpoint / "checkpoint.json").read_bytes())["database"]
            X.docker("cp", str(a.checkpoint / "roles.sql"), f"{name}:/tmp/roles.sql")
            X.docker("cp", str(a.checkpoint / "db.dump"), f"{name}:/tmp/db.dump")
            X.docker("exec", name, "psql", "-U", "postgres", "-q", "-f", "/tmp/roles.sql", check=False)
            X.docker("exec", name, "pg_restore", "-U", "postgres", "--create", "-d", "postgres", "/tmp/db.dump")
        rows = json.loads("\n".join(X.psql(name, db, CHUNKS_SQL, a.index)))
    finally:
        X.docker("rm", "-f", name, check=False)
    assert all(sha(r["text"].encode("utf-8")) == r["text_sha256"] for r in rows), "stored text_sha256 differs from the text"
    texts = [emb["passage_prefix"] + r["text"] for r in rows]
    lengths = [len(x) for x in tok(texts, truncation=False)["input_ids"]]
    mx = emb["max_seq_length"]
    truncated = [{"chunk_id": r["chunk_id"], "text_sha256": r["text_sha256"], "tokens_before_truncation": n}
                 for r, n in zip(rows, lengths) if n > mx]
    out = {"schema": "sl26-truncation-evidence-v1", "source": {"volume": a.volume} if a.volume else {"checkpoint": str(a.checkpoint)},
           "database": db, "index_id": a.index, "chunks": len(rows),
           "chunk_set_sha256": sha("\n".join(f"{r['chunk_id']}|{r['text_sha256']}" for r in rows).encode()),
           "model_id": emb["model_id"], "revision": emb["revision"], "max_seq_length": mx, "passage_prefix": emb["passage_prefix"],
           "tokenizer_files_sha256": pinned, "tokenizer_class": type(tok).__name__, "truncation_side": tok.truncation_side,
           "padding_side": tok.padding_side, "policy": "count > max_seq_length; runtime encodes with truncation to max_seq_length",
           "token_count_max": max(lengths), "truncated": truncated, "truncated_count": len(truncated)}
    a.out.write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({k: out[k] for k in ("index_id", "chunks", "truncated_count", "token_count_max", "truncation_side")}
                     | {"truncated_ids": [t["chunk_id"][:24] for t in truncated]}))


if __name__ == "__main__":
    main()

"""B-R2 inference workload per candidate depth (counts only; no question or chunk text in the output).

Runs inside the research image (local Docker, --network none): restores the pinned vpzbb parent exactly as the RP1 runtime
(research_rp.restore_parent), hydrates the B-R1 dense top-50 chunk IDs with the same PgIndexSearch reader, tokenizes the pairs
with the pinned reranker tokenizer (bge-reranker-v2-m3 @953dc6f6, SHA-checked) and counts padded tokens for the first k dense
candidates (batch 4, padding=longest, truncation at 512) — the same formula as the RP1 receipt. Depth 50 must reproduce the
B-R1 main receipt (1 298 606) or the script fails.
Usage (container): depth_token_workload.py <work with inputs/> <tokenizer dir> <B-R1 rankings.jsonl> <config.json> <out.json>
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "/opt/harness")
import reranker as RR  # noqa: E402
import research_rp as RP  # noqa: E402

DEPTHS = (10, 20, 30, 50)
B_R1_PADDED = 1298606


def main(work, tok_dir, rankings, config, out):
    import os

    from sarag.storage.postgres import PgIndexSearch, connect  # same classes as the runtime
    from transformers import AutoTokenizer

    work, tok_dir = Path(work), Path(tok_dir)
    for name in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model", "config.json"):
        assert hashlib.sha256((tok_dir / name).read_bytes()).hexdigest() == RR.FILES[name], name
    tok = AutoTokenizer.from_pretrained(str(tok_dir), local_files_only=True, trust_remote_code=False)
    cfg = json.loads(Path(config).read_bytes())
    assert not RP.config_problems(cfg)
    e = cfg["expect"]
    receipt = {}
    urls = RP.restore_parent(os.environ["E000_ADMIN_URL"], work, e, receipt)
    qs = {r["qid"]: r["question"] for r in map(json.loads, (work / "inputs/queries.jsonl").read_text("utf-8").splitlines())}
    rows = {r["qid"]: [c["chunk_id"] for c in r["chunk_top50"]]
            for r in map(json.loads, Path(rankings).read_text("utf-8").splitlines()) if r}
    assert set(rows) == set(qs) and len(qs) == 73
    per = {}
    with connect(urls["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        reader = PgIndexSearch(conn, e["index_id"])
        for qid in sorted(qs):
            ids = rows[qid]
            texts = {cid: c.text for cid, c in reader.hydrate(ids).items()}
            lengths = [len(x) for x in tok([qs[qid]] * 50, [texts[c] for c in ids], truncation=False)["input_ids"]]
            per[qid] = {str(k): {"padded": RP.padded_tokens(lengths[:k], RR.SPEC["batch_size"], RR.SPEC["max_length"]),
                                 "pairs": k, "batches": -(-k // RR.SPEC["batch_size"]),
                                 "truncated": sum(n > RR.SPEC["max_length"] for n in lengths[:k])} for k in DEPTHS}
    tot = {str(k): {f: sum(p[str(k)][f] for p in per.values()) for f in ("padded", "pairs", "batches", "truncated")}
           for k in DEPTHS}
    assert tot["50"]["padded"] == B_R1_PADDED, tot["50"]
    res = {"schema": "sl26-rp1-br2-depth-workload-v1", "parent_index_identity": receipt["parent"]["index"]["index_identity"]
           if "parent" in receipt else None, "totals": tot,
           "share_of_r50_padded": {k: v["padded"] / tot["50"]["padded"] for k, v in tot.items()},
           "per_query_padded": {q: {k: v[k]["padded"] for k in v} for q, v in per.items()},
           "reproduces_b_r1_receipt": True, "note": "counts only; formula identical to the RP1 runtime receipt"}
    Path(out).write_text(json.dumps(res, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({"totals": tot, "share": res["share_of_r50_padded"]}))


if __name__ == "__main__":
    main(*sys.argv[1:6])

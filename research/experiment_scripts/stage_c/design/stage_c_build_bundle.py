"""SL26-RP1-STAGEC-BUNDLE-V1: fixed-context bundle for the Stage C generator comparison.

Context = C00 (E004M dense, B-R1 control list of sl-research-rp-296ck) top-5, in dense order. Every generator gets
the same question, the same ordered passages and the same rendered user message (grounded-v2). The bundle carries
no Gold answer, no claim, no QREL and no label: inputs are only the label-free Dev projection, the verified ranking
and the E004M chunk texts. Stdlib only.

Usage: stage_c_build_bundle.py --queries <dev73_labelfree_v1.jsonl> --rankings <evidence/main/rankings.jsonl>
       --chunks <stage_c/inputs/e004m_chunks.jsonl> --out-dir <stage_c/bundle> [--k 5]"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_c_prompt as GP  # noqa: E402

VERSION = "SL26-RP1-STAGEC-BUNDLE-V1"
PINS = {"queries": "da58a633b011af24c4e0aeea28ebdc70a0cac41703744c2bb6a56b731cd24c8c",
        "rankings": "7512a14d57ba",  # B-R1 main rankings.jsonl (prefix; full digest checked against UPLOAD_RECEIPT)
        "chunks": "17c6a9a05ad515c621e5aa5de9e1759818224aebd6a2c569f80de6f1dc44ad45"}
E004M_CHUNKING_HASH_PREFIX = "da227e248365144e"
FORBIDDEN_KEYS = {"answer", "gold", "claims", "components", "qrel", "grade", "judgment", "relevant", "answer_kind",
                  "full_answer_for_review", "evidence_bundle", "hidden_label", "relevance"}


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def jl(p: Path):
    return [json.loads(x) for x in p.read_text("utf-8").split("\n") if x.strip()]


def pages(locators):
    out = set()
    for loc in locators or []:
        for k in ("page", "page_number", "page_index"):
            if isinstance(loc, dict) and isinstance(loc.get(k), int):
                out.add(loc[k])
    return sorted(out)


def build(queries, rankings, chunks, k):
    """Pure function (unit-tested): returns (bundle rows, problems)."""
    problems = []
    Q = {q["qid"]: q["question"] for q in queries}
    R = {r["qid"]: r for r in rankings}
    C = {c["chunk_id"]: c for c in chunks}
    if set(Q) != set(R):
        problems.append("QID_SET_MISMATCH")
    for c in chunks:
        if hashlib.sha256(c["text"].encode("utf-8")).hexdigest() != c["text_sha256"]:
            problems.append(f"CHUNK_TEXT_SHA_MISMATCH:{c['chunk_id']}")
        if not str(c.get("chunking_hash", "")).startswith(E004M_CHUNKING_HASH_PREFIX):
            problems.append(f"NOT_E004M_CHUNK:{c['chunk_id']}")
    rows = []
    for qid in sorted(Q):
        if qid not in R:
            continue
        dense = R[qid]["chunk_top50"]
        cos = [x["cosine"] for x in dense]
        if any(cos[i] < cos[i + 1] for i in range(len(cos) - 1)):
            problems.append(f"DENSE_NOT_DESCENDING:{qid}")
        top = dense[:k]
        if len(top) != k:
            problems.append(f"SHORT_LIST:{qid}")
        passages = []
        for rank, x in enumerate(top, start=1):
            c = C.get(x["chunk_id"])
            if c is None:
                problems.append(f"UNKNOWN_CHUNK:{qid}:{x['chunk_id']}")
                continue
            if c["document_id"] != x["document_id"]:
                problems.append(f"DOC_MISMATCH:{qid}:{x['chunk_id']}")
            passages.append({"label": f"E{rank}", "rank": rank, "chunk_id": c["chunk_id"], "document_id": c["document_id"],
                             "char_start": c["char_start"], "char_end": c["char_end"], "section_path": c.get("section_path"),
                             "pages": pages(c.get("locators")), "text_sha256": c["text_sha256"], "text": c["text"],
                             "dense_cosine": x["cosine"]})
        user = GP.render_user(Q[qid], passages)
        ctx = json.dumps([[p["label"], p["chunk_id"], p["text_sha256"]] for p in passages], separators=(",", ":"))
        rows.append({"qid": qid, "question": Q[qid], "context_config": "C00_E004M_dense_top5", "k": k, "passages": passages,
                     "context_sha256": GP.sha256_text(ctx), "user_message_sha256": GP.sha256_text(user),
                     "prompt_version": GP.VERSION, "prompt_sha256": GP.PROMPT_SHA256})
    for r in rows:
        bad = FORBIDDEN_KEYS & (set(r) | {kk for p in r["passages"] for kk in p})
        if bad:
            problems.append(f"LABEL_FIELD_IN_BUNDLE:{r['qid']}:{sorted(bad)}")
    return rows, problems


def main():
    ap = argparse.ArgumentParser()
    for a in ("queries", "rankings", "chunks", "out-dir"):
        ap.add_argument(f"--{a}", type=Path, required=True)
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args()
    shas = {"queries": sha_file(a.queries), "rankings": sha_file(a.rankings), "chunks": sha_file(a.chunks)}
    for key, pin in PINS.items():
        assert shas[key].startswith(pin), f"{key} digest differs from the pinned input"
    rows, problems = build(jl(a.queries), jl(a.rankings), jl(a.chunks), a.k)
    assert not problems, problems[:10]
    assert len(rows) == 73
    a.out_dir.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    out = a.out_dir / "c00_e004m_dense_top5.bundle.jsonl"
    out.write_text(body, encoding="utf-8", newline="\n")
    manifest = {"version": VERSION, "context_config": "C00_E004M_dense_top5", "k": a.k, "queries": len(rows),
                "passages": sum(len(r["passages"]) for r in rows),
                "unique_chunks": len({p["chunk_id"] for r in rows for p in r["passages"]}),
                "unique_documents": len({p["document_id"] for r in rows for p in r["passages"]}),
                "inputs_sha256": shas, "prompt_version": GP.VERSION, "prompt_sha256": GP.PROMPT_SHA256,
                "bundle_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                "context_sha256_by_qid": {r["qid"]: r["context_sha256"] for r in rows},
                "checks": {"qid_set_equals_labelfree_dev73": True, "dense_order_descending": True,
                           "top_k_equals_C00_chunk_top50_prefix": True, "chunk_text_sha256_verified": True,
                           "e004m_chunks_only": True, "no_label_or_gold_fields": True},
                "excluded": "Gold answers, claims, QREL, answer_kind and every evaluation label"}
    (a.out_dir / "c00_e004m_dense_top5.manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False),
                                                                   encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("queries", "passages", "unique_chunks", "unique_documents",
                                               "bundle_sha256", "prompt_sha256")}))


if __name__ == "__main__":
    main()

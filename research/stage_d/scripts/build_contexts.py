"""SL26-RP1-STAGED-CONTEXT-V1: build the C01 and C11 contexts from frozen rankings, and re-derive C00 as a positive control.

C00 = E004M dense top-5 (frozen Stage C input, reused). C01 = R30 rerank top-5 on E004M chunks. C11 = R30 rerank top-5 on TOK512
chunks. Packing for all arms: longest prefix of the top-5, in ranking order, whose rendered evidence is <= 4096 Qwen3 tokens.
Stop before the first passage that does not fit: no cut, no skip, no padding, no deduplication, no re-ordering. Labels E1..E5 = rank.
Evidence tokens = tokens(full rendered prompt) - tokens(same prompt without evidence). No label, Gold or QREL is read here."""
import hashlib, json, statistics, sys
from pathlib import Path
from tokenizers import Tokenizer
D = Path(__file__).resolve().parents[1]; R = D.parent
sys.path.insert(0, str(R/"scripts"))
import stage_c_prompt as GP
from stage_c_build_bundle import FORBIDDEN_KEYS, pages
VERSION, BUDGET, TOPK, WINDOW, OUT = "SL26-RP1-STAGED-CONTEXT-V1", 4096, 5, 8192, 512
sha = lambda b: hashlib.sha256(b).hexdigest()
PIN = {"queries": (None, "da58a633b011af24c4e0aeea28ebdc70a0cac41703744c2bb6a56b731cd24c8c"),
       "e004m": (R/"stage_c/inputs/e004m_chunks.jsonl", "17c6a9a05ad515c621e5aa5de9e1759818224aebd6a2c569f80de6f1dc44ad45"),
       "tok512": (D/"inputs/tok512_chunks.jsonl", "49c837e5a08bc00a93d1f6cdf9ad1b4821c11a8bb962c2e2eb3530930ec69c29"),
       "tokenizer": (D/"inputs/qwen3_tokenizer.json", "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"),
       "c00_items": (R/"stage_c/execution/inputs/stagec_inputs_dev73_c00_v1.jsonl", "936479caa252b0fa22d13857794e7633a0a4e1cc20c50bf968e74f25a29f7988"),
       "c00_bundle": (R/"stage_c/bundle/c00_e004m_dense_top5.bundle.jsonl", "ec62977122d3c3ea03b0555cae711a6cdc71aa5a2f325de03a6e2e4f020741e6")}
RANK = {"C00": R/"evidence/main/rankings.jsonl", "C01": R/"br2/evidence/d30_main/rankings.jsonl", "C11": R/"br6/evidence/c11_main/rankings.jsonl"}
NAME = {"C00": "C00_E004M_dense_top5", "C01": "C01_E004M_R30_top5_4096", "C11": "C11_TOK512_R30_top5_4096"}
CHUNKHASH = {"e004m": "da227e248365144e", "tok512": "d582fb62f5729bbb"}
rows = lambda b: [json.loads(x) for x in b.decode("utf8").split("\n") if x.strip()]

def main():
    assert __debug__
    data = {k: p.read_bytes() for k, (p, _) in PIN.items() if p}
    for k, b in data.items(): assert sha(b) == PIN[k][1], k
    listed = {l.split("  ", 1)[1].strip(): l[:64] for l in (R/"SHA256SUMS_STAGE_B.txt").read_text("utf8").splitlines()}
    rank = {}
    for a, p in RANK.items():
        assert sha(p.read_bytes()) == listed[p.relative_to(R).as_posix()], p
        rank[a] = {r["qid"]: r for r in rows(p.read_bytes())}
        assert len(rank[a]) == 73
    tok = Tokenizer.from_str(data["tokenizer"].decode())
    n = lambda s: len(tok.encode(s, add_special_tokens=False).ids)
    c00 = rows(data["c00_items"]); order = [x["item_key"] for x in c00]
    bundle = {r["qid"]: r for r in rows(data["c00_bundle"])}
    raw = next((R/"stage_c/execution_cpu/full/raw/G010B/final").rglob("rendered_prompts.jsonl"))
    prompt00 = {r["item_key"]: r["prompt"] for r in rows(raw.read_bytes())}
    head, tail = prompt00[order[0]].split(c00[0]["user"])
    assert all(prompt00[x["item_key"]] == head+x["user"]+tail and x["system"] == GP.SYSTEM_PROMPT for x in c00)
    chunks = {}
    for k in ("e004m", "tok512"):
        cs = rows(data[k])
        assert all(sha(c["text"].encode()) == c.get("text_sha256", sha(c["text"].encode())) and c["chunking_hash"].startswith(CHUNKHASH[k]) for c in cs)
        chunks[k] = {c["chunk_id"]: c for c in cs}; assert len(chunks[k]) == len(cs)
    report = {"version": VERSION, "budget": BUDGET, "top_k": TOPK, "order_sha256": sha("\n".join(order).encode()), "arms": {}}
    sets = {}
    for arm in RANK:
        pool = chunks["tok512" if arm == "C11" else "e004m"]; items, bund, stats = [], [], []
        for q in order:
            r = rank[arm][q]; question = bundle[q]["question"]
            top = r["chunk_top50"][:TOPK] if arm == "C00" else r["rerank"]["chunk_top10"][:TOPK]
            if arm != "C00": assert all(top[i]["rerank_score"] >= top[i+1]["rerank_score"] for i in range(TOPK-1)) and r["rerank"]["candidate_depth"] == 30
            assert len({x["chunk_id"] for x in top}) == TOPK
            base = n(head+GP.render_user(question, [])+tail); ps, used = [], 0
            for i, x in enumerate(top, 1):
                c = pool[x["chunk_id"]]; assert c["document_id"] == x["document_id"]
                p = {"label": f"E{i}", "rank": i, "chunk_id": c["chunk_id"], "document_id": c["document_id"], "char_start": c["char_start"],
                     "char_end": c["char_end"], "section_path": c.get("section_path"), "pages": pages(c.get("locators")),
                     "text_sha256": sha(c["text"].encode()), "text": c["text"]}
                p.update({"dense_cosine": x["cosine"]} if arm == "C00" else {"rerank_score": x["rerank_score"], "dense_rank": x["dense_rank"]})
                t = n(head+GP.render_user(question, ps+[p])+tail)-base
                if t > BUDGET: break
                ps.append(p); used = t
            assert ps
            user = GP.render_user(question, ps); full = n(head+user+tail); assert full+OUT <= WINDOW
            ctx = sha(json.dumps([[p["label"], p["chunk_id"], p["text_sha256"]] for p in ps], separators=(",", ":")).encode())
            items.append({"context_sha256": ctx, "item_key": q, "system": GP.SYSTEM_PROMPT, "user": user, "user_message_sha256": GP.sha256_text(user)})
            row = {"qid": q, "question": question, "context_config": NAME[arm], "k": len(ps), "passages": ps, "context_sha256": ctx,
                   "user_message_sha256": GP.sha256_text(user), "prompt_version": GP.VERSION, "prompt_sha256": GP.PROMPT_SHA256}
            assert not FORBIDDEN_KEYS & (set(row) | {k for p in ps for k in p}); bund.append(row)
            stats.append({"qid": q, "evidence_tokens": used, "unused_budget": BUDGET-used, "prompt_tokens": full, "passages": len(ps),
                          "documents": len({p["document_id"] for p in ps}), "dropped_chunk_ids": [x["chunk_id"] for x in top[len(ps):]],
                          "prompt_sha256": sha((head+user+tail).encode())})
        dump = lambda v: "".join(json.dumps(x, ensure_ascii=False, sort_keys=True)+"\n" for x in v).encode()
        sets[arm] = {s["qid"]: s["prompt_sha256"] for s in stats}
        if arm == "C00":  # positive control: must reproduce the frozen Stage C input byte for byte
            assert dump(items) == data["c00_items"] and dump(sorted(bund, key=lambda r: r["qid"])) == data["c00_bundle"], "C00 not reproduced"
        else:
            (D/f"contexts/{arm}.items.jsonl").write_bytes(dump(items)); (D/f"contexts/{arm}.bundle.jsonl").write_bytes(dump(bund))
        (D/f"contexts/{arm}.packing.jsonl").write_bytes(dump(stats))
        f = lambda k: dict(min=min(v := sorted(s[k] for s in stats)), mean=round(statistics.mean(v), 2), p95=v[68], max=v[-1], sum=sum(v))
        report["arms"][arm] = {"config": NAME[arm], "items_sha256": sha(dump(items)), "bundle_sha256": sha(dump(bund)), "ranking_sha256": sha(RANK[arm].read_bytes()),
            **{k: f(k) for k in ("evidence_tokens", "unused_budget", "prompt_tokens", "passages", "documents")}, "budget_bound_questions": sum(bool(s["dropped_chunk_ids"]) for s in stats)}
    report["identical_prompts"] = {f"{a}={b}": sum(sets[a][q] == sets[b][q] for q in order) for a, b in (("C00", "C01"), ("C00", "C11"), ("C01", "C11"))}
    report["inputs_sha256"] = {k: v[1] for k, v in PIN.items()}
    (D/"contexts/CONTEXT_REPORT.json").write_text(json.dumps(report, indent=1), "utf8"); print(json.dumps(report, indent=1))
main()

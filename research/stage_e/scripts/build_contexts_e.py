"""SL26-RP1-STAGE-E-CONTEXT-V1: prompts for the 7 approved conditions. Same packing as Stage D (longest rank-order prefix within the budget).
G021 generates only the questions whose prompt differs from C00. No label, Gold, QREL or score is read."""
import json, sys, types
from pathlib import Path
E = Path(__file__).resolve().parents[1]; R = E.parent; D = R/"stage_d"
src = (D/"scripts/build_contexts.py").read_text("utf8").rstrip(); assert src.endswith("\nmain()")
sys.path.insert(0, str(R/"scripts")); b = types.ModuleType("bc"); b.__file__ = str(D/"scripts/build_contexts.py"); exec(compile(src[:-6], b.__file__, "exec"), b.__dict__)
GP, sha, rows = b.GP, b.sha, b.rows; B = R.parent/"gcp_stage_a_20261209/evidence"
RANK = {"G001": ("e000_official/gcp_evidence", "658a4d42b54aff1fa8c339241982902de124bd42b71b1f5b12642ec8d486699c"), "G002": ("b2_official/runs/E001L", "c47063f1b7cb98408a57891e1d0e1144f27f25f0ffd7163383f04b1e749e616b"),
        "G003": ("b2_official/runs/E002R", "e6f1be5caac1c156867d2dbc23de42c5cdd0d10050b05aab37a9ed287e798251"), "G005": ("b2_official/runs/E004Q", "099451e4125b3920ff29c9f0c792fe2c232e0655bef8701e7944f0905a01bc42")}
SWAP = {"G023": ("mỗi câu khẳng định trong answer phải có ít nhất một nhãn nguồn dạng [E1] của khối evidence chứa thông tin đó",
                 "có thể kèm nhãn nguồn dạng [E1] của khối evidence chứa thông tin đó, không bắt buộc"),
        "G024": ("Nếu không khối evidence nào chứa thông tin trả lời câu hỏi, đặt insufficient=true, answer=null và citations=[]",
                 "Chỉ đặt insufficient=true, answer=null và citations=[] khi không khối evidence nào chứa thông tin liên quan trực tiếp đến câu hỏi; nếu có thông tin cho một phần câu hỏi thì phải trả lời phần đó")}
NAME = dict(G021="E004M dense top-5, evidence budget 1500", G023="C00, citation optional", G024="C00, narrow abstention", G001="E000 dense E5 top-5", G002="E001L BM25 top-5", G003="E002R hybrid RRF top-5", G005="E004Q dense Qwen3 top-5")

def build():
    data = {k: p.read_bytes() for k, (p, _) in b.PIN.items() if p}
    for k, v in data.items(): assert sha(v) == b.PIN[k][1], k
    raw0 = b.RANK["C00"].read_bytes(); assert sha(raw0) == "7512a14d57ba0b05acf0730f6259aebfba6af18ff116b635d67516dd37470900"
    rank = {"C00": {r["qid"]: r for r in rows(raw0)}}
    for a, (p, h) in RANK.items(): v = (B/p/"rankings.jsonl").read_bytes(); assert sha(v) == h, a; rank[a] = {r["qid"]: r for r in rows(v)}
    tok = b.Tokenizer.from_str(data["tokenizer"].decode()); n = lambda s: len(tok.encode(s, add_special_tokens=False).ids)
    c00 = rows(data["c00_items"]); order = [x["item_key"] for x in c00]; bundle = {r["qid"]: r for r in rows(data["c00_bundle"])}; pool = {c["chunk_id"]: c for c in rows(data["e004m"])}
    p0 = {r["item_key"]: r["prompt"] for r in rows(next((R/"stage_c/execution_cpu/full/raw/G010B/final").rglob("rendered_prompts.jsonl")).read_bytes())}
    head, tail = p0[order[0]].split(c00[0]["user"]); assert head.count(GP.SYSTEM_PROMPT) == 1 and all(set(r) == set(order) for r in rank.values())
    out, report = {}, {}
    for arm in ("C00", *NAME):
        system = GP.SYSTEM_PROMPT
        if arm in SWAP: x, y = SWAP[arm]; assert system.count(x) == 1; system = system.replace(x, y)
        h = head.replace(GP.SYSTEM_PROMPT, system); budget = 1500 if arm == "G021" else 4096; items, bund, stats = [], [], []
        spec = sha(json.dumps(GP.PROMPT_SPEC|{"version": GP.VERSION if arm not in SWAP else f"{GP.VERSION}-{arm.lower()}", "system": system}, ensure_ascii=False, sort_keys=True).encode())
        assert (spec == GP.PROMPT_SHA256) == (arm not in SWAP)
        for q in order:
            question = bundle[q]["question"]; top = rank[arm if arm in RANK else "C00"][q]["chunk_top50"][:5]; assert len({x["chunk_id"] for x in top}) == 5
            base = n(h+GP.render_user(question, [])+tail); ps, used = [], 0
            for i, x in enumerate(top, 1):
                c = pool[x["chunk_id"]]; assert c["document_id"] == x["document_id"]
                p = {"label": f"E{i}", "rank": i, "chunk_id": c["chunk_id"], "document_id": c["document_id"], "char_start": c["char_start"], "char_end": c["char_end"],
                     "section_path": c.get("section_path"), "pages": b.pages(c.get("locators")), "text_sha256": sha(c["text"].encode()), "text": c["text"]}
                t = n(h+GP.render_user(question, ps+[p])+tail)-base
                if t > budget: break
                ps.append(p); used = t
            assert ps; user = GP.render_user(question, ps); full = h+user+tail; m = n(full); assert m+512 <= 8192
            ctx = sha(json.dumps([[p["label"], p["chunk_id"], p["text_sha256"]] for p in ps], separators=(",", ":")).encode()); same = full == p0[q]
            item = {"context_sha256": ctx, "item_key": q, "system": system, "user": user, "user_message_sha256": GP.sha256_text(user)}
            if not same: items.append(item)
            bund.append({"qid": q, "question": question, "context_config": NAME.get(arm, "C00"), "k": len(ps), "passages": ps, "context_sha256": ctx, "user_message_sha256": item["user_message_sha256"], "prompt_version": GP.VERSION, "prompt_sha256": spec})
            stats.append({"qid": q, "evidence_tokens": used, "prompt_tokens": m, "passages": len(ps), "documents": len({p["document_id"] for p in ps}), "prompt_sha256": sha(full.encode()), "reuse_c00": same})
            assert not b.FORBIDDEN_KEYS & (set(bund[-1]) | {k for p in ps for k in p})
        if arm == "C00": assert not items and [s["prompt_sha256"] for s in stats] == [r["prompt_sha256"] for r in rows((D/"contexts/C00.packing.jsonl").read_bytes())]; continue
        dump = lambda v: "".join(json.dumps(x, ensure_ascii=False, sort_keys=True)+"\n" for x in v).encode()
        out[f"{arm}.items.jsonl"], out[f"{arm}.bundle.jsonl"], out[f"{arm}.packing.jsonl"] = dump(items), dump(bund), dump(stats); t = [s["evidence_tokens"] for s in stats]
        report[arm] = dict(name=NAME[arm], new_items=len(items), reused_c00=73-len(items), items_sha256=sha(out[f"{arm}.items.jsonl"]), bundle_sha256=sha(out[f"{arm}.bundle.jsonl"]), evidence_mean=round(sum(t)/73, 2), evidence_max=max(t),
                           budget_bound=sum(s["passages"] < 5 for s in stats), max_prompt=max(s["prompt_tokens"] for s in stats), system_sha256=sha(system.encode()), prompt_sha256=spec, prompt_version=GP.VERSION if arm not in SWAP else f"{GP.VERSION}-{arm.lower()}")
    assert {a: r["new_items"] for a, r in report.items()} == dict(G021=46, G023=73, G024=73, G001=73, G002=73, G003=73, G005=73); return out, report

if __name__ == "__main__":
    out, report = build(); f = E/"contexts/CONTEXT_REPORT.json"
    if sys.argv[1:] == ["write"]:
        for k, v in out.items(): (E/"contexts"/k).open("xb").write(v)
        f.open("x", encoding="utf8").write(json.dumps(report, indent=1, ensure_ascii=False))
    assert all((E/"contexts"/k).read_bytes() == v for k, v in out.items()) and json.loads(f.read_text("utf8")) == report; print(json.dumps(report, indent=1, ensure_ascii=False))

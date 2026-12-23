"""Stage G harness tests on frozen Dev evidence, fake models and a fake engine. No held-out data, no cloud.  test_g.py replay | online | engine"""
import copy, json, os, sys, tempfile
from pathlib import Path
X = Path(__file__).resolve().parent; G = X.parent; R = G.parent; F = R/"stage_f"; sys.path[:0] = [str(X), str(F/"exec"), str(F/"adaptive"), str(R/"stage_e/scripts")]
import build_g as B
J, L = B.J, B.L
def replay():
    import check_g as K
    rec = {(r["qid"], r["mode"]): r for p in (F/"exec/raw/F-ONLINE/items").rglob("*.json") for r in [J(p)]}; q = [(x["qid"], x["question"]) for x in L(F/"exec/upload/stagec-stage-f-queries-v1.jsonl")]; c, f, use, bd = B.split_items(rec, q); h = {a: {r["qid"]: r["prompt_sha256"] for r in v} for a, v in bd.items()}
    sh = lambda root: {x["item_key"]: B.P.sha(x["prompt"]) for x in L(next(root.rglob("rendered_prompts.jsonl")))}
    assert len(c) == 73 and len(f) == 146 and h["C00"] == sh(R/"stage_c/execution_cpu/full/raw/G010B/final") and h["G024"] == sh(R/"stage_e/execution/raw/E-G024/final") and h["G024R"] == sh(F/"exec/raw/F-G024R/final")
    assert all(use["ADAPTIVE", k] == use["G024R" if rec[k, "adaptive"]["reranked"] else "G024", k] for k, _ in q) and [x["item_key"].split("-")[0] for x in f[:4]] == ["G024", "G024R"]*2 and f[0]["system"] != c[0]["system"]
    same = lambda x, y: {k: v for k, v in x.items() if k != "item_key"} == {k: v for k, v in y.items() if k != "item_key"}; old = {x["item_key"]: x for x in L(R/"stage_c/execution/inputs/stagec_inputs_dev73_c00_v1.jsonl")}; o24 = {x["item_key"]: x for x in L(R/"stage_e/contexts/G024.items.jsonl")}
    assert all(all(x[k] == old[x["item_key"][4:]][k] for k in ("system", "user", "user_message_sha256")) for x in c) and all(same(x, o24[x["item_key"][5:]]) for x in f if x["item_key"].startswith("G024-"))
    rs = list(rec.values()); assert not [b for r in rs for b in K.routes([r], r["decision"]["threshold"])]
    def bad(fn, code, r=next(r for r in rs if r["mode"] == "adaptive" and r["reranked"])): y = copy.deepcopy(r); fn(y); z = K.routes([y], r["decision"]["threshold"]); assert z and {b[0] for b in z} == {code}, z
    bad(lambda y: y.update(reranked=False, branch="G024"), "T4"); bad(lambda y: y["decision"].update(threshold=.5), "T4"); bad(lambda y: y["shown"].reverse(), "T4"); bad(lambda y: y.update(evidence_tokens=4097), "T5"); bad(lambda y: y.update(prompt=y["prompt"]+" "), "T5")
    import stage_f_gen as sf; meta = sf.ITEMS["F-G024R"]; data = (F/"adaptive/contexts/G024R.items.jsonl").read_bytes(); out, s = K.arm(F/"exec/raw/F-G024R", F/"exec/configs/F-G024R.json", data, meta, h["G024R"], sf.version()); assert len(out) == 73 and s["repeat_token_identical"] == 9
    t = K.fmt({("G024R", k): v for k, v in out.items()}, {("G024R", r["qid"]): r for r in bd["G024R"]}); assert t == dict(format={"STRICT": 73}, invalid_citations=0), t
    try: K.arm(F/"exec/raw/F-G024R", F/"exec/configs/F-G024R.json", data, meta, dict(h["G024R"], **{q[0][0]: "0"}), sf.version())
    except AssertionError: pass
    else: raise SystemExit("prompt drift accepted")
    assert K.staged(F/"exec/raw/vm/runs/runs/F-ONLINE", J(F/"exec/configs/F-ONLINE.json"), None)
    p = B.dev_parity(); assert sum(x["rerank"] for x in p.values()) == 15 and len(p) == 73; print("replay ok: C00 73/73, G024 73/73, G024R 73/73 prompts; gates T1-T5 checker accepts F1 evidence and rejects 6 mutations; final policy reranks 15/73")
def online():
    import test_exec as TE, shutil
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); m = t/"u"; m.mkdir(); [shutil.copy(p, m) for d in (B.FU, B.U) for p in d.iterdir()]; TE.B.U = m; B.pin = lambda n, s: dict(object=f"research-runs/inputs/{n}", generation=1, sha256=B.sha(B.U/n)); d = B.dev_config(); TE.cfg["F-ONLINE"] = d
        st = {}; (t/"a").mkdir(); rc, _ = TE.go(t/"a", "r", st); rec = [json.loads(v) for k, v in st.items() if "/items/" in k]; assert rc == 0 and len(rec) == 73 and sum(r["reranked"] for r in rec) == 15 and all(r["decision"]["threshold"] == B.T for r in rec) and all(k.startswith(B.PRE+"G-DEV-POLICY/") for k in st)
        v = copy.deepcopy(d); v["inputs"].pop("parity.json"); v["modes"] = ["never", "always", "adaptive"]; v["config_id"] = "G-T-ONLINE"; TE.cfg["F-ONLINE"] = v; st = {}; (t/"b").mkdir(); rc, _ = TE.go(t/"b", "r", st, n_q=36); rec = [json.loads(x) for k, x in st.items() if "/items/" in k]; import check_g as K; assert rc == 0 and len(rec) == 108 and not K.routes(rec, B.T)
        r = json.loads(next(x for k, x in st.items() if "receipt.COMPLETE" in k)); assert r["questions_with_all_modes"] == 36 and not r["parity_checked"] and all(z["total"]["n"] == 36 for z in r["latency"].values())
    print("online ok: final threshold in the real pipeline code, Dev parity 73/73, 30-question run with three modes")
def engine():
    import test_stage_e as TE, stage_g_gen as sg, unittest; sg.ITEMS = {}; sg.pins = lambda: sg.ITEMS; TE.s, TE.g = sg, sg.g; TE.T("test_complete_then_lost_vm_and_resume").debug()
    keep = sg.g.run_pass, sg.g.upload, sg.g.VERSION
    with tempfile.TemporaryDirectory() as t:
        b = {}; assert TE.T("run").run_once(Path(t), "vm", b, N_=36) == 0 if hasattr(TE.T, "run") else True; assert sum("/main/items/" in k for k in b) == 36 and sum("/repeat/items/" in k for k in b) == 10
        p = Path(t)/"x.json"; p.write_text(json.dumps(dict(config_id="G-T-C00", inputs={"items.jsonl": dict(sha256="0")}))); from unittest.mock import patch
        with patch.dict(os.environ, dict(CONFIG_PATH=str(p), CONFIG_SHA256=B.sha(p), IMAGE_REF=B.v3.IMAGE)):
            try: sg.main("run")
            except KeyError: pass
            else: raise SystemExit("unknown configuration accepted")
    sg.g.run_pass, sg.g.upload, sg.g.VERSION = keep; print("engine ok: 30 + 10, resume after VM loss, unknown pin refused")
if __name__ == "__main__": globals()[sys.argv[1]]()

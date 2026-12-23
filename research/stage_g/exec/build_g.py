"""Configs, bundles and startup script for Stage G Validation. build_g.py dev | v_inputs | v_online | v_items | v_gen
Uploads are create-only; exec/remote_<step>.json = {name: GCS generation} is written after each upload."""
import copy, json, sys, tarfile
from pathlib import Path
X = Path(__file__).resolve().parent; G = X.parent; R = G.parent; F = R/"stage_f"; C = R/"stage_c/execution_cpu"; sys.path[:0] = [str(X), str(F/"adaptive"), str(C/"full"), str(C/"scripts"), str(R/"scripts")]
import v3, pipeline as P, items_from_online as IO, stage_c_prompt as GP
sha = v3.g.sha_file; J = lambda p: json.loads(p.read_text("utf8")); L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]; U, FU = X/"upload", F/"exec/upload"; RUN = "STAGEC-G-V001-V1-20261224"; PRE = f"research-runs/GCP_RESEARCH_RP1/{RUN}/"
POLICY = J(F/"FINAL_ADAPTIVE_POLICY.json"); T = POLICY["threshold"]; assert POLICY["signal"] == "margin12" and T == J(F/"evaluation/F1_RESULT.json")["final_threshold"] and POLICY["pipeline_sha256"] == sha(F/"adaptive/pipeline.py")
FO = J(F/"exec/configs/F-ONLINE.json")
def pin(name, step): p = U/name; return dict(object=f"research-runs/inputs/{name}", generation=J(X/f"remote_{step}.json")[name], sha256=sha(p))
def dev_parity():
    """F1 parity evidence with the routes of the final policy. The threshold is applied to the frozen Stage A cosines, not to the new run."""
    f = J(FU/"stagec-stage-f-parity-v2.json"); return {q: r | dict(rerank=r["dense"][0]["cosine"]-r["dense"][1]["cosine"] < T) for q, r in f.items()}
def online(cid, n, inputs, modes):
    c = {k: copy.deepcopy(FO[k]) for k in ("bucket", "model_files")}; i = {k: FO["inputs"][k] for k in ("chunks.jsonl", "vectors.jsonl", "frame.json")} | inputs
    return c | dict(config_id=cid, experiment=cid, output_prefix=PRE+cid+"/", expected_items=n, inputs=i, thresholds={"global": T, "source": "FINAL_ADAPTIVE_POLICY.json"}, modes=modes)
def dev_config(gens=None): p = "stagec-stage-g-dev-policy-parity-v1.json"; return online("G-DEV-POLICY", 73, {"queries.jsonl": FO["inputs"]["queries.jsonl"], "parity.json": pin(p, "dev")}, ["adaptive"])
def v_config(): return online("G-V-ONLINE", 30, {"queries.jsonl": pin("stagec-stage-g-v001-queries-v1.jsonl", "v_online")}, ["never", "always", "adaptive"])
def frames():
    """Prompt frames of C00 and G024, cut from the rendered prompts of Stage C and Stage E."""
    out = {}
    for a, items, root in (("C00", R/"stage_c/execution/inputs/stagec_inputs_dev73_c00_v1.jsonl", R/"stage_c/execution_cpu/full/raw/G010B/final"), ("G024", R/"stage_e/contexts/G024.items.jsonl", R/"stage_e/execution/raw/E-G024/final")):
        full = {x["item_key"]: x["prompt"] for x in L(next(root.rglob("rendered_prompts.jsonl")))}; assert a != "C00" or sha(items) == v3.DEV; it = {x["item_key"]: x for x in L(items)}; q = min(full); head, tail = full[q].split(it[q]["user"]); assert all(full[k] == head+it[k]["user"]+tail for k in full); out[a] = (head, tail)
    fr = J(FU/"stagec-stage-f-frame-v1.json"); assert out["G024"] == (fr["head"], fr["tail"]); return out
def swap(): sys.path.insert(0, str(R/"stage_e/scripts")); import build_contexts_e as e; return e.SWAP["G024"]
def split_items(records, questions):
    """Unique generation items. Family order alternates G024 and G024R by question, so the ten repeats cover both."""
    it, use, bd = IO.items(records, questions, frames(), swap(), ("C00", "G024", "G024R", "ADAPTIVE")); by = {x["item_key"]: x for x in it}; c = [by[use["C00", q]] for q, _ in questions]; fam = list(dict.fromkeys(use[a, q] for q, _ in questions for a in ("G024", "G024R"))); assert all(use["ADAPTIVE", q] in fam for q, _ in questions) and len(c)+len(fam) == len(it)
    return c, [by[k] for k in fam], use, bd
def gen_config(cid, base, n, step="v_gen"):
    a = copy.deepcopy(base); a.update(amendment="SL26-RP1-STAGE-G-PROTOCOL-V3", experiment=cid, config_id=cid, output_prefix=PRE+cid+"/", expected_items=n, inputs={"items.jsonl": pin(f"stagec-stage-g-v001-{cid[4:].lower()}-items-v1.jsonl", step)}); assert a["repeat_first_n"] == 10; return a
BASE = {"G-V-C00": C/"full/configs/G010B.json", "G-V-G024F": R/"stage_e/execution/configs/E-G024.json"}
def bundle(step, cfgs):
    d = X/f"configs_{step}"; d.mkdir(exist_ok=True); lines = []
    for k, c in cfgs.items(): p = d/f"{k}.json"; p.write_bytes(json.dumps(c, sort_keys=True, indent=1).encode()); lines.append(sha(p)+"  "+p.name)
    (d/"CONFIG_SHA256SUMS.txt").write_bytes(("\n".join(lines)+"\n").encode()); H = R/"../../../../ScholarLens-StageA-Remediation/research/stage_a_harness/reranker.py"; fs = [C/"scripts/stagec_gen_cpu.py", C/"scripts/stagec_probe.py", C/"full/v3.py", F/"adaptive/pipeline.py", F/"adaptive/adapters.py", F/"adaptive/online.py", R/"scripts/stage_c_prompt.py", H]+([X/"stage_g_gen.py", X/"items_g.json"] if step == "v_gen" else [])
    with tarfile.open(X/f"bundle_{step}.tgz", "w:gz") as t:
        for f in fs: t.add(f, "scripts/"+f.name)
        t.add(d, "configs")
    print(step, "bundle", sha(X/f"bundle_{step}.tgz"))
def startup():
    head, sep, _ = (R/"stage_e/execution/startup.sh").read_bytes().partition(b"for arm in $PLAN; do"); assert sep; (X/"startup_g.sh").write_bytes(head+(X/"sequence_g.sh").read_bytes().replace(b"\r\n", b"\n"))
def w(n, b): U.mkdir(exist_ok=True); (U/n).write_bytes(b); print(n, len(b), sha(U/n)[:12])
if __name__ == "__main__":
    s = sys.argv[1]
    if s == "dev_inputs": w("stagec-stage-g-dev-policy-parity-v1.json", json.dumps(dev_parity()).encode()); startup()
    elif s == "dev": bundle("dev", {"G-DEV-POLICY": dev_config()})
    elif s == "v_online": bundle("v_online", {"G-V-ONLINE": v_config()})
    elif s == "v_items":
        q = [(x["qid"], x["question"]) for x in L(U/"stagec-stage-g-v001-queries-v1.jsonl")]; rec = {(r["qid"], r["mode"]): r for p in (X/"raw/G-V-ONLINE/items").rglob("*.json") for r in [J(p)]}; assert len(rec) == 90; c, f, use, bd = split_items(rec, q); pins = {}
        for cid, xs in (("G-V-C00", c), ("G-V-G024F", f)): n = f"stagec-stage-g-v001-{cid[4:].lower()}-items-v1.jsonl"; w(n, "".join(json.dumps(x, ensure_ascii=False, sort_keys=True)+"\n" for x in xs).encode()); pins[cid] = dict(sha256=sha(U/n), n=len(xs))
        (X/"items_g.json").write_bytes(json.dumps(pins, indent=1).encode()); D = G/"validation"; D.mkdir(exist_ok=True); (D/"USE.json").write_text(json.dumps([[a, q, k] for (a, q), k in use.items()]), "utf8"); [(D/f"{a}.bundle.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False)+"\n" for x in v), "utf8", newline="\n") for a, v in bd.items()]; print(pins, "answers", len(use), "generations", len(c)+len(f))
    elif s == "v_gen": pn = J(X/"items_g.json"); bundle("v_gen", {k: gen_config(k, J(b), pn[k]["n"]) for k, b in BASE.items()})

"""Configs, bundle and startup script for Stage F1. Needs exec/remote_inputs.json = {local name: GCS generation}, written after the approved create-only upload.
build_f.py inputs   writes the label-free upload set | build_f.py build"""
import copy, json, sys, tarfile
from pathlib import Path
X = Path(__file__).resolve().parent; F = X.parent; R = F.parent; C = R/"stage_c/execution_cpu"; sys.path[:0] = [str(X), str(F/"adaptive"), str(C/"full"), str(C/"scripts"), str(R/"scripts")]
import stage_f_gen as s, pipeline as P
sha = s.g.sha_file; J = lambda p: json.loads(p.read_text("utf8")); L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]; U = X/"upload"; RUN = "STAGEC-F-ADAPTIVE-V1-20261223"
SRC = {"stagec-stage-f-g024r-items-v1.jsonl": F/"adaptive/contexts/G024R.items.jsonl", "stagec-stage-f-chunks-v1.jsonl": R/"stage_c/inputs/e004m_chunks.jsonl", "stagec-stage-f-vectors-v1.jsonl": R.parent/"gcp_stage_a_20261209/evidence/b2_official/runs/E004M/chunk_vectors.jsonl"}
def inputs():
    U.mkdir(exist_ok=True); b = L(R/"stage_e/contexts/G024.bundle.jsonl"); d = {r["qid"]: r for r in L(R/"evidence/main/rankings.jsonl")}; k = {r["qid"]: r["rerank"] for r in L(R/"br2/evidence/d30_main/rankings.jsonl")}; route = J(F/"evaluation/F0_RESULT.json")
    p0 = next((R/"stage_e/execution/raw/E-G024/final").rglob("rendered_prompts.jsonl")); it = {x["item_key"]: x for x in L(R/"stage_e/contexts/G024.items.jsonl")}; full = {x["item_key"]: x["prompt"] for x in L(p0)}; q0 = b[0]["qid"]; head, tail = full[q0].split(it[q0]["user"]); assert all(full[q] == head+it[q]["user"]+tail for q in full)
    p24, p24r = ({x["qid"]: x["prompt_sha256"] for x in L(p)} for p in (R/"stage_e/contexts/G024.packing.jsonl", F/"adaptive/contexts/G024R.packing.jsonl"))
    w = lambda n, v: (U/n).write_bytes(v); w("stagec-stage-f-queries-v1.jsonl", "".join(json.dumps(dict(qid=x["qid"], question=x["question"]), ensure_ascii=False)+"\n" for x in b).encode()); w("stagec-stage-f-frame-v1.json", json.dumps(dict(head=head, tail=tail), ensure_ascii=False).encode())
    w("stagec-stage-f-parity-v2.json", json.dumps({q: dict(dense=[dict(chunk_id=c["chunk_id"], cosine=c["cosine"]) for c in d[q]["chunk_top50"]], r30=[c["chunk_id"] for c in k[q]["chunk_top50"][:30]], r30_score=[c["rerank_score"] for c in k[q]["chunk_top50"][:30]], prompt=dict(G024=p24[q], G024R=p24r[q]), rerank=bool(route["routes_primary"][q])) for q in d}).encode())
    for n, p in SRC.items(): w(n, p.read_bytes())
    print({p.name: (p.stat().st_size, sha(p)[:12]) for p in sorted(U.iterdir())})
def config(gens):
    pin = lambda n: dict(object=f"research-runs/inputs/{n}", generation=gens[n], sha256=sha(U/n)); base = J(R/"stage_e/execution/configs/E-G024.json"); pre = f"research-runs/GCP_RESEARCH_RP1/{RUN}/"; items = "stagec-stage-f-g024r-items-v1.jsonl"; assert sha(U/items) == s.ITEMS["F-G024R"]["sha256"]
    a = copy.deepcopy(base); a.update(amendment="SL26-RP1-STAGE-F1-PROTOCOL-V1", experiment="F-G024R", config_id="F-G024R", output_prefix=pre+"F-G024R/", expected_items=73, inputs={"items.jsonl": pin(items)})
    m = J(R/"config/E041R-RP1-D30.config.json")["models"]; f = {f"{d}/{n}": {k: x[k] for k in ("object", "generation", "sha256")} for d, i in (("bge-m3", "BAAI/bge-m3"), ("reranker", "BAAI/bge-reranker-v2-m3")) for n, x in m[i]["files"].items()}; f["qwen/tokenizer.json"] = base["model_files"]["tokenizer.json"]
    r = J(F/"evaluation/F0_RESULT.json"); o = dict(bucket=base["bucket"], config_id="F-ONLINE", experiment="F-ONLINE", output_prefix=pre+"F-ONLINE/", expected_items=73, model_files=f, inputs={n: pin(f"stagec-stage-f-{n.split('.')[0]}-{'v2' if n == 'parity.json' else 'v1'}.{n.split('.')[1]}") for n in ("chunks.jsonl", "vectors.jsonl", "queries.jsonl", "frame.json", "parity.json")},
        thresholds=dict(by_question={q: r["primary"]["thresholds"][str(k)] for q, k in r["folds"].items()}, source="F0 primary, out-of-fold, for parity and latency only"), modes=["never", "always", "adaptive"]); return {"F-G024R": a, "F-ONLINE": o}
def build():
    gens = J(X/"remote_inputs.json"); (X/"configs").mkdir(exist_ok=True); lines = []
    for k, c in config(gens).items(): p = X/f"configs/{k}.json"; p.write_bytes(json.dumps(c, sort_keys=True, indent=1).encode()); lines.append(sha(p)+"  "+p.name)
    (X/"configs/CONFIG_SHA256SUMS.txt").write_bytes(("\n".join(lines)+"\n").encode()); H = R/"../../../../ScholarLens-StageA-Remediation/research/stage_a_harness/reranker.py"
    with tarfile.open(X/"bundle.tgz", "w:gz") as t:
        for f in (C/"scripts/stagec_gen_cpu.py", C/"scripts/stagec_probe.py", C/"full/v3.py", X/"stage_f_gen.py", X/"items_f.json", F/"adaptive/pipeline.py", F/"adaptive/adapters.py", F/"adaptive/online.py", R/"scripts/stage_c_prompt.py", H): t.add(f, "scripts/"+f.name)
        t.add(X/"configs", "configs")
    startup(); print("bundle", sha(X/"bundle.tgz"), "startup", sha(X/"startup_f.sh"))
def startup():
    head, sep, _ = (R/"stage_e/execution/startup.sh").read_bytes().partition(b"for arm in $PLAN; do"); assert sep; (X/"startup_f.sh").write_bytes(head+(X/"sequence_f.sh").read_bytes().replace(b"\r\n", b"\n"))
if __name__ == "__main__": dict(inputs=inputs, build=build, startup=startup)[sys.argv[1]]()

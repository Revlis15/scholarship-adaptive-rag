"""SL26-RP1-ADAPTIVE-ONLINE-V2: retrieval, routing and reranking with real models inside the pinned vLLM CPU image (torch and transformers only).
online.py stage | online.py run.  Dev parity gate first; only per-stage timings, routes and prompts are written. No generation here."""
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stagec_gen_cpu as g
import adapters as A, pipeline as P, stage_c_prompt as GP
def pct(v, p): v = sorted(v); return v[min(len(v)-1, int(p*len(v)))]
def main(cmd, embedder=A.Embedder, scorer=A.Scorer, count=None):
    cfg, h = g.load_config()
    if cmd == "stage": return g.main_stage()
    W = Path(os.environ["STAGEC_WORK"]); I, M = W/"inputs", W/"model"; out = Path(os.environ["RUN_DIR"]); fp = P.sha(h+P.sha(Path(P.__file__).read_bytes())+P.sha(Path(A.__file__).read_bytes())+P.sha(Path(__file__).read_bytes())+str(os.environ.get("IMAGE_REF")))
    idx, texts = A.load_index(I/"chunks.jsonl", I/"vectors.jsonl", {n: cfg["inputs"][n]["sha256"] for n in ("chunks.jsonl", "vectors.jsonl")}); fr = json.loads((I/"frame.json").read_text("utf8")); qs = A.rows(I/"queries.jsonl")
    assert len(qs) == cfg["expected_items"] == len({q["qid"] for q in qs}) and set(qs[0]) == {"qid", "question"}  # label-free
    if count is None: from tokenizers import Tokenizer; tk = Tokenizer.from_file(str(M/"qwen/tokenizer.json")); count = lambda s: len(tk.encode(s, add_special_tokens=False).ids)
    t = time.perf_counter(); em = embedder(M/"bge-m3"); sc = scorer(M/"reranker", Path(__file__).resolve().parent); load = time.perf_counter()-t; dl = float(os.environ["DEADLINE_EPOCH"]); pack = P.Packer(fr["head"], fr["tail"], GP.render_user, count)
    th = cfg["thresholds"]; pipe = lambda q: P.Pipeline(em, idx, texts, sc, P.Policy(th["by_question"][q["qid"]] if "by_question" in th else th["global"]), pack); up = lambda n, o: g.upload(cfg["bucket"], cfg["output_prefix"]+n, P.canon(o).encode())
    for q in qs[:3]: pipe(q).prepare(q["qid"], q["question"], "always")  # warm-up, not recorded
    modes = cfg["modes"]; rec = []; ok = True; frozen = json.loads((I/"parity.json").read_text("utf8")) if "parity.json" in cfg["inputs"] else None; bad = []; j = P.Journal(out/"journal", fp)
    for i, q in enumerate(qs):  # the order of the configurations rotates with the question, so drift of the host hits all of them equally
        for mode in modes[i % len(modes):]+modes[:i % len(modes)]:
            had = j.get(q["qid"], mode); r, ok = P.run(pipe(q), [(q["qid"], q["question"])], (mode,), j, dl)
            if not ok: break
            rec += r; bad += A.parity(r, frozen) if frozen else []
            if had is None and not isinstance(up(f"items/{mode}/{q['qid']}.json", j.get(q["qid"], mode)), int): raise P.Stop("CREATE_CONFLICT")
            if bad: break
        if not ok or bad: break
    full = {q["qid"] for q in qs if sum(r["qid"] == q["qid"] for r in rec) == len(modes)}; S = lambda rs: {k: dict(n=len(v), mean=sum(v)/len(v), p50=pct(v, .5), p95=pct(v, .95)) for k in ("embed", "dense", "route", "rerank", "pack", "total") if (v := [sum(r["seconds"].values()) if k == "total" else r["seconds"][k] for r in rs])}
    import torch, transformers
    status = "PARITY_FAILED" if bad else "COMPLETE" if ok else "DEADLINE"; rc = dict(status=status, fingerprint=fp, load_seconds=load, versions=dict(torch=torch.__version__, transformers=transformers.__version__, threads=torch.get_num_threads()), parity_checked=bool(frozen), parity_problems=bad, parity=A.parity_detail(rec, frozen) if frozen and rec else None, records=len(rec), questions_with_all_modes=len(full), latency={m: S([r for r in rec if r["mode"] == m and r["qid"] in full]) for m in modes}, reranked={m: sum(r["reranked"] for r in rec if r["mode"] == m) for m in modes})
    up(f"receipt.{status}.{g.ATTEMPT}.json", rc); print(json.dumps(rc)); return dict(COMPLETE=0, DEADLINE=3).get(status, 1)
if __name__ == "__main__": sys.exit(main(sys.argv[1]))

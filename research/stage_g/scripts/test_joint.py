"""Dry run of packets, blinding checks, aggregation, analysis and independent recomputation with RANDOM synthetic judgments in a temp folder. No real judgment exists or is read; no quality is shown."""
import hashlib, os, random, tempfile
from pathlib import Path
import joint_data as D, packets_g as K, final_g as F, recompute_g as RC
import stagec_gas as gas
rng = random.Random(5); keep = D.E
with tempfile.TemporaryDirectory() as t:
    out = Path(t); m = K.main(out); print("packets", m); D.E = out; os.chdir(D.R/"stage_c/evaluation"); import audit_l as Q; D.point(Q); Q.check()
    def judge(x):
        ab = x["answer"]["insufficient"]; return dict(item_id=x["item_id"], abstention=(("appropriate" if x["gold_expected_behaviour"] == "ABSTAIN" else "inappropriate") if ab else "not_abstained"), required_claims=[dict(index=c["index"], status=rng.choice(gas.CLAIM_STATUS), supported_by_context=rng.random() < .7) for c in x["gold_required_claims"]], answer_claims=[] if ab else [dict(claim="x", support="supported", cited_labels=["E1"], citation_supports=True)], context_sufficiency="sufficient", conflict_handling="n/a", vietnamese_usability=2, rationale="synthetic")
    sealed, ctx, sent = {}, [], []
    for j in ("sonnet", "luna1", "luna2", "luna3"):
        sealed[j] = {}; c, h = {}, {}; d = out/"inbox"/("sonnet" if j == "sonnet" else f"luna_pass{j[-1]}/packets"); d.mkdir(parents=True)
        for w, ps in (("main", Q.main), ("repeat", Q.repeat)):
            for p in ps:
                ys = []
                for line in p.read_bytes().splitlines(): x = D.json.loads(line); y = judge(x); ys.append(y); sealed[j][w, x["item_id"]] = y; c[w, x["item_id"]] = f"{j}{w}{x['item_id']}"; h[w, x["item_id"]] = hashlib.sha256(line).hexdigest()
                (d/(p.stem+".judgments.jsonl")).write_text("".join(D.json.dumps(y)+"\n" for y in ys), "utf8")
        if j != "sonnet": ctx.append(c); sent.append(h)
    r = F.analyse(out, sealed, D.L(out/"TREATMENT_MAPPING_SEALED.jsonl"), ctx, sent); assert r["pooled"]["official"]["contrasts"]["sonnet"]["G024-C00"]["n_pairs"] == 66 and r["luna_reliability"]["missing"] == 0 and r["by_split"]["TEST"]["questions"] == 36
    print("clusters", r["clusters"], "excluded", r["shared_source_exclusion"]["excluded"], "left", r["shared_source_exclusion"]["questions"]); RC.E = out; import io, contextlib; b = io.StringIO()
    with contextlib.redirect_stdout(b): RC.main()
    print("synthetic recompute:", b.getvalue().splitlines()[-1])
    # one item without a valid Luna judgment in one pass: reported, leaves the Luna side only
    i = next(k for k in sealed["luna2"] if k[0] == "main" and k[1] not in {y for w, y in sealed["luna2"] if w == "repeat"}); sealed["luna2"].pop(i); o2 = out/"b"; o2.mkdir(); r = F.analyse(o2, sealed, D.L(out/"TREATMENT_MAPPING_SEALED.jsonl"), ctx, sent); c = r["pooled"]["official"]; assert r["luna_reliability"]["missing"] == 1 and len(c["luna_missing"]) == 1 and c["contrasts"]["sonnet"]["G024-C00"]["n_pairs"] == 66 and c["contrasts"]["luna"]["G024-C00"]["n_pairs"] == 65; D.E = keep; os.chdir(D.G); print("joint dry run ok")

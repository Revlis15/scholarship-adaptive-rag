"""Post-seal only. Cross-check direct GAS, aligned pairs, repeats, interaction and durations."""
from pathlib import Path
from statistics import mean
from datetime import datetime
from math import isclose
import sys, json
sys.path.insert(0,str(Path('sol').resolve()))
import dev as d
import analysis as a
from dev import read,sha,DEST
root=Path("final_c")
receipt=read(root/"verified_395.json")
assert __debug__ and receipt["completed"]==395
folders={"claude":d.claude()[0],"codex":DEST/"packets"}
for k,f in folders.items():
    assert sha(f/"SEALED_SHA256SUMS.txt")==receipt["claude" if k=="claude" else "sol"]
judges={k:a.accept(f,k) for k,f in folders.items()}
assert judges["claude"].keys()==judges["codex"].keys()
assert read(DEST/"release.json")==d.release()[1]
results=read(DEST/"analysis.json")
m={(x["config"],x["qid"]):x["item_id"] for x in a.rows(a.mapping)}
assert len(m)==len(set(m.values()))==365
q=sorted(k for arm,k in m if arm=="G010B")
assert len(q)==73
items={x["item_id"]:x for p in a.dev for x in a.rows(p)}
assert set(items)==set(m.values())
def score(r,j):
    if r["generation_failure"]:return 0
    if items[j["item_id"]]["gold_expected_behaviour"]=="ABSTAIN":
        return int(j["abstention"]=="appropriate")
    return mean((1 if y["status"]=="correct" else .5 if y["status"]=="partial" else 0)
                 if y["supported_by_context"] else 0 for y in j["required_claims"])
diff={}
for k,data in judges.items():
    v={}
    rep=[]
    for arm in a.ARMS:
        j0={r["qid"]:r for r in a.rows(a.H/f"full/j000/{arm}.j000.jsonl")}
        assert sorted(j0)==q
        v[arm]=[]
        for key in q:
            iid=m[arm,key]
            g=score(j0[key],data["main",iid])
            v[arm].append(g)
            if ("repeat",iid) in data:
                rep.append(abs(g-score(j0[key],data["repeat",iid])))
        got=results[k]["arms"][arm]["metrics"]
        assert got["gas_n"]==73 and got["judge_failures"]==0
        assert isclose(mean(v[arm]),got["gas"],abs_tol=1e-12)
    assert len(rep)==30 and sorted(rep)==sorted(results[k]["repeat_abs_gas"])
    for x,y in a.gas.DECLARED_CONTRASTS:
        assert a.gas.paired(v[x],v[y])==results[k]["contrasts"][x+"-"+y]
    diff[k]=v
delta={}
for arm in a.ARMS:
    x,y=diff["claude"][arm],diff["codex"][arm]
    assert a.gas.paired(x,y)==results["claude_minus_codex"][arm]
    delta[arm]=[b-c for b,c in zip(y,x,strict=True)]
common=[mean(delta[k][i] for k in a.ARMS[:4]) for i in range(73)]
assert a.gas.paired(delta["G010E"],common)==results["exploratory_interaction"]
review={}
for iid in results["disagreement_review_ids"]:
    x,y=[j["main",iid] for j in judges.values()]
    tags=[]
    if x["abstention"]!=y["abstention"]:tags.append("abstention")
    if x["context_sufficiency"]!=y["context_sufficiency"]:tags.append("context_sufficiency")
    if len(x["answer_claims"])!=len(y["answer_claims"]):tags.append("claim_count")
    for field in ("status","supported_by_context"):
        if any({c["index"]:c[field] for c in x["required_claims"]}[c["index"]]!=c[field] for c in y["required_claims"]):
            tags.append(field)
    assert tags
    review[iid]=tags
assert len(review)==15
times=[]
for f in sorted((DEST/"events").glob("*/*/worker.stdout")):
    r=read(f)
    times.append([datetime.fromisoformat(r[u]) for u in ("started","ended")])
duration=lambda seq:(seq[-1][1]-seq[0][0]).total_seconds()
assert len(times)==395
out=dict(analysis_sha256=sha(DEST/"analysis.json"),paired_contrasts_reverified=10,
         common_questions=73,diagnostic_labels=review,
         repeat_mae={k:mean(results[k]["repeat_abs_gas"]) for k in judges},
         active_segments_seconds=[duration(times[:150]),duration(times[150:])],
         time_between_segments=(times[150][0]-times[149][1]).total_seconds(),
         first_after_reset=times[150][0].isoformat(),
         total_worker_seconds=sum((end-start).total_seconds() for start,end in times))
d.persist(root/"verified_analysis.json",d.encode(out))
print("Verified",out["analysis_sha256"],out["active_segments_seconds"],out["repeat_mae"])

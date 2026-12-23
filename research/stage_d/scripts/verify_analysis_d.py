"""Independent recomputation from the sealed files: does not import the scorer or analyze_d. GAS formula from 02_EVALUATION_RUBRIC section 4."""
import json, random
from pathlib import Path
D=Path(__file__).resolve().parents[1]; E=D.parent/"stage_c/evaluation"
L=lambda p:[json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
M=L(D/"evaluation/TREATMENT_MAPPING_SEALED.jsonl"); kind={r["qid"]:r["gold_answer_kind"] for r in L(D/"evaluation/j000/C01.j000.jsonl")}
src={"sonnet":(E/"inbox/claude",D/"evaluation/inbox/sonnet"),"sol":(E/"inbox/dev_sol/packets",D/"evaluation/inbox/sol/packets")}
R=json.load(open(D/"evaluation/ANALYSIS.json",encoding="utf8")); worst=0
for k,(old,new) in src.items():
    J={}
    for f,pat in ((old,"dev_packet_*.judgments.jsonl"),(new,"main_packet_*.judgments.jsonl")):
        for p in f.glob(pat):
            for y in L(p): J[y["item_id"]]=y
    G={}
    for m in M:
        j=J[m["item_id"]]; q=m["qid"]
        if kind[q]=="ABSTENTION_OR_INSUFFICIENT_EVIDENCE": g=float(j["abstention"]=="appropriate")
        else: c=j["required_claims"]; g=sum({"correct":1,"partial":.5}.get(x["status"],0)*bool(x["supported_by_context"]) for x in c)/len(c)
        G[m["config"],q]=g
    qs=sorted(kind); print(k,{a:round(sum(G[a,q] for q in qs)/73,6) for a in ("C00","C01","C11")})
    for a,b in (("C01","C00"),("C11","C00"),("C11","C01")):
        d=[G[a,q]-G[b,q] for q in qs]; rng=random.Random(1103); B=sorted(sum(rng.choices(d,k=73))/73 for _ in range(10000)); c=R[k]["contrasts"][a+"-"+b]
        e=max(abs(sum(d)/73-c["absolute"]),abs(B[249]-c["paired_bootstrap_95"][0]),abs(B[9749]-c["paired_bootstrap_95"][1])); worst=max(worst,e); print(a,b,round(B[249],4),round(B[9749],4),"max diff",e)
print("OK" if worst<1e-9 else "MISMATCH")

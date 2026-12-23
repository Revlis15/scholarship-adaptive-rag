"""PREPARATION ONLY. Exact prompt counts for the proposed Stage E conditions, from frozen rankings. No generation, no judge, no score, no QREL is read."""
import json, sys
from pathlib import Path
R=Path(__file__).resolve().parents[1]; sys.path[:0]=[str(R/"stage_d/scripts")]
import types
b=types.ModuleType("bc"); b.__file__=str(R/"stage_d/scripts/build_contexts.py"); src=Path(b.__file__).read_text("utf8"); assert src.rstrip().endswith("\nmain()")
exec(compile(src.rstrip()[:-len("main()")],b.__file__,"exec"),b.__dict__)  # definitions only; never rewrites the frozen contexts
from tokenizers import Tokenizer
B=R.parent/"gcp_stage_a_20261209/evidence"; rows=b.rows; GP=b.GP
SRC=dict(G001=(B/"e000_official/gcp_evidence/rankings.jsonl","E000 dense e5"),G002=(B/"b2_official/runs/E001L/rankings.jsonl","E001L BM25"),
         G003=(B/"b2_official/runs/E002R/rankings.jsonl","E002R hybrid RRF"),G005=(B/"b2_official/runs/E004Q/rankings.jsonl","E004Q dense Qwen3"))
for k,(p,h) in b.PIN.items():
    if p: assert b.sha(p.read_bytes())==h
tok=Tokenizer.from_file(str(b.PIN["tokenizer"][0])); n=lambda s:len(tok.encode(s,add_special_tokens=False).ids)
c00=rows(b.PIN["c00_items"][0].read_bytes()); order=[x["item_key"] for x in c00]; user={x["item_key"]:x["user"] for x in c00}
bund={r["qid"]:r for r in rows(b.PIN["c00_bundle"][0].read_bytes())}; pool={c["chunk_id"]:c for c in rows(b.PIN["e004m"][0].read_bytes())}
raw=next((R/"stage_c/execution_cpu/full/raw/G010B/final").rglob("rendered_prompts.jsonl")); p0={r["item_key"]:r["prompt"] for r in rows(raw.read_bytes())}
head,tail=p0[order[0]].split(c00[0]["user"])
base=rows(b.RANK["C00"].read_bytes()); rank={"C00":{r["qid"]:r for r in base}}|{k:{r["qid"]:r for r in rows(p.read_bytes())} for k,(p,_) in SRC.items()}
RATE=(799.92+0)/73; REP=140.77; LOAD=175; HOUR=.65291352+150*.11/730

def pack(q,ids,budget):
    base_n=n(head+GP.render_user(bund[q]["question"],[])+tail); ps,used=[],0
    for i,c in enumerate(ids,1):
        x=[*ps,{"label":f"E{i}","rank":i,"text":pool[c]["text"]}]; t=n(head+GP.render_user(bund[q]["question"],x)+tail)-base_n
        if t>budget: break
        ps,used=x,t
    return head+GP.render_user(bund[q]["question"],ps)+tail,used,len(ps)
def top(k,q): return [x["chunk_id"] for x in rank[k][q]["chunk_top50"][:5]]
def grouped(k,q):
    x=rank[k][q]["chunk_top50"][:5]; o=list(dict.fromkeys(y["document_id"] for y in x)); return [y["chunk_id"] for d in o for y in x if y["document_id"]==d]
COND={**{k:(lambda q,k=k:pack(q,top(k,q),4096)) for k in ("C00",*SRC)},**{f"G021@{t}":(lambda q,t=t:pack(q,top("C00",q),t)) for t in (1500,3000,6000)},
      "G022 reversed":lambda q:pack(q,top("C00",q)[::-1],4096),"G022 grouped":lambda q:pack(q,grouped("C00",q),4096)}
out={}
for k,f in COND.items():
    r={q:f(q) for q in order}; new=sum(r[q][0]!=p0[q] for q in order); t=[v[1] for v in r.values()]
    out[k]=dict(source=SRC.get(k,("","E004M top-5"))[1],new_prompts=new,identical_to_C00=73-new,evidence_mean=round(sum(t)/73,1),evidence_max=max(t),fewer_than_5=sum(v[2]<5 for v in r.values()),no_passage=sum(v[2]==0 for v in r.values()),
        est_run_hours=round((LOAD+new*RATE*(sum(t)/73+316)/1885+REP)/3600,3) if new else 0)
assert out["C00"]["new_prompts"]==0 and out["G021@3000"]["new_prompts"]==out["G021@6000"]["new_prompts"]==0
for k,(p,_) in SRC.items(): out[k]["ranking_sha256"]=b.sha(p.read_bytes())
out["_usd_per_hour"]=HOUR; (Path(__file__).parent/"STAGE_E_SIZING.json").write_text(json.dumps(out,indent=1,ensure_ascii=False),"utf8")
for k,v in out.items(): print(k,v)

"""Historical C00 token accounting only. No weights or inference."""
from pathlib import Path
import json,hashlib,sys,statistics,urllib.request
from tokenizers import Tokenizer
sys.path.insert(0,str(Path("../../scripts").resolve()))
import stage_c_prompt as gp

read=lambda p:json.loads(p.read_bytes())
digest=lambda data:hashlib.sha256(data).hexdigest()
profile=read(Path("../tokenizer_meta/stage_c_token_profile.json"))
expected=profile["families"]["qwen3"]
pin=profile["files_sha256"]["qwen3/tokenizer.json"]
url="https://huggingface.co/Qwen/Qwen3-8B/resolve/b968826d9c46dd6066d109eabc6255188de91218/tokenizer.json"
data=urllib.request.urlopen(url,timeout=50).read() if len(sys.argv)==1 else Path(sys.argv[1]).read_bytes()
assert digest(data)==pin
tok=Tokenizer.from_str(data.decode())
count=lambda text:len(tok.encode(text,add_special_tokens=False).ids)
root=Path("../execution_cpu/full/raw")
bundle=next(Path("../bundle").glob("*.bundle.jsonl")).read_bytes()
assert digest(bundle)==profile["bundle_sha256"] and gp.PROMPT_SHA256==profile["prompt_sha256"]
rows=[json.loads(x) for x in bundle.splitlines()]
def prompts(a):
    return [json.loads(x)["prompt"] for x in next((root/a).rglob("rendered_prompts.jsonl")).read_bytes().splitlines()][:73]
texts=prompts("G010B")
assert all(prompts("G010"+a)==texts for a in "ACD")
stats=[]
for r in rows:
    question=gp.render_user(r["question"],[])
    user=gp.render_user(r["question"],r["passages"])
    t,=[s for s in texts if user in s]
    base=count(t.replace(user,question))
    stats.append(dict(prompt=count(t),passages=sum(count(p["text"]) for p in r["passages"]),
        system=count(gp.SYSTEM_PROMPT),question=count(r["question"]),wrapped_question=count(question),
        non_evidence=base,evidence_rendered=count(t)-base,window_remaining_4096=8192-base-4096-512))
def metrics(k):
    v=sorted(x[k] for x in stats)
    return dict(n=len(v),min=min(v),mean=round(statistics.mean(v),2),p95=v[68],max=max(v),sum=sum(v))
out={k:metrics(k) for k in stats[0]}
assert out["prompt"]["sum"]==expected["rendered_prompt_tokens"]["sum"]
assert out["passages"]["sum"]==expected["context_passage_tokens_top5"]["sum"]
assert out["system"]["max"]==expected["system_prompt_tokens"]
print(out)
with Path("final_c/C00_TOKEN_ACCOUNTING.json").open("x") as f:
    json.dump(dict(metrics=out,tokenizer=pin,bundle=digest(bundle)),f,indent=2)

"""Q4: did every Sonnet context receive every packet line and every prompt/schema line? Sol gets its item on stdin; its request hash is checked instead."""
import base64, json, re
import sonnet_f as S
c, Q, D = S.c, S.Q, S.D; tot = gaps = 0; runs = {}
for f in sorted(c.EVID.glob("*/*/attempt_*/guest_stdout.json")):
    run = f.parts[-3]; job = json.loads(f.read_bytes())["job"]; text = []
    if not job.get("output"): continue
    for l in base64.b64decode(job["stream"]).splitlines():
        e = json.loads(l)
        if e.get("type") == "user" and isinstance(e["message"]["content"], list):
            for x in e["message"]["content"]:
                if x.get("type") == "tool_result": k = x["content"]; text.append(k if isinstance(k, str) else "".join(y.get("text", "") for y in k))
    seen = {re.sub(r"^\s*\d+(\t|→)", "", l) for t in text for l in t.split("\n")}; base = run.removesuffix("_retry1")
    want = next(p for p in Q.main+Q.repeat if p.stem == base).read_text("utf8").split("\n")[:-1]
    if run != base: ids = {json.loads(x)["item_id"] for x in base64.b64decode(job["output"]).splitlines()}; want = [x for x in want if json.loads(x)["item_id"] in ids]
    miss = [json.loads(x)["item_id"] for x in want if x not in seen]; pm = sum(l not in seen for p in (c.audit.prompt, c.audit.schema) for l in p.read_text("utf8").splitlines() if l.strip())
    tot += len(want); gaps += len(miss)+pm; runs[run] = dict(items=len(want), missing=miss, prompt_schema=pm)
json.dump(dict(items=tot, gaps=gaps, runs=runs), open(D/"evaluation/READ_COVERAGE.json", "w"), indent=1); print(tot, "items, gaps", gaps, [k for k, v in runs.items() if v["missing"] or v["prompt_schema"]])

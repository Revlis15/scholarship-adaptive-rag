"""Did every judge context actually receive every byte of its packet lines and of the prompt/schema? Prints counts only."""
import base64, json, re
import controller as c
tot = bad = 0; res = {}
for f in sorted(c.EVID.glob("*/*/attempt_*/guest_stdout.json")):
    phase, run = f.parts[-4], f.parts[-3]
    j = json.loads(f.read_bytes())["job"]
    text = []
    for l in base64.b64decode(j["stream"]).splitlines():
        e = json.loads(l)
        if e.get("type") == "user" and isinstance(e["message"]["content"], list):
            for x in e["message"]["content"]:
                if x.get("type") == "tool_result":
                    k = x["content"]; text.append(k if isinstance(k, str) else "".join(y.get("text", "") for y in k))
    seen = {re.sub(r"^\s*\d+(\t|→)", "", l) for t in text for l in t.split("\n")}
    base = run.removesuffix("_retry1")
    src = next(p for p in c.audit.cal+c.audit.dev+c.audit.repeat if p.stem == base)
    want = src.read_text("utf8").splitlines()
    if run != base:
        ids = {json.loads(x)["item_id"] for x in want} & {json.loads(x)["item_id"] for x in base64.b64decode(j["output"]).splitlines()}
        want = [x for x in want if json.loads(x)["item_id"] in ids]
    miss = [json.loads(x)["item_id"] for x in want if x not in seen]
    pm = sum(1 for p in (c.audit.prompt, c.audit.schema) for l in p.read_text("utf8").splitlines() if l.strip() and l not in seen)
    res[phase+"/"+run] = dict(items=len(want), missing_items=miss, missing_prompt_schema_lines=pm); tot += len(want); bad += len(miss)+pm
json.dump(dict(items=tot, gaps=bad, runs=res), open(c.HERE/"READ_COVERAGE.json", "w"), indent=1)
print(tot, "items checked, gaps", bad); [print(k, v) for k, v in res.items() if v["missing_items"] or v["missing_prompt_schema_lines"]]

"""Read-only verification of the sealed Claude Dev set, independent of seal.py. Never prints judgments or scores."""
import base64, collections, hashlib, json, zipfile
import controller as c
R, h = c.audit.read, lambda b: hashlib.sha256(b).hexdigest()
z = zipfile.ZipFile(c.ROOT/"packages/claude_dev.zip")
assert h((c.ROOT/"packages/claude_dev.zip").read_bytes()).startswith("0d4c22d2")
lines = dict(reversed(l.split("  ", 1)) for l in (c.OUT_DEV/"SEALED_SHA256SUMS.txt").read_text().splitlines())
names = [n for n in z.namelist() if n.endswith(".jsonl")]
assert len(names) == 17 and set(lines) == {n[:-6]+s for n in names for s in (".judgments.jsonl", ".receipt.json")}
tot, cal, sess, out, main = collections.Counter(), collections.Counter(), [], {}, set()
keys = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens", "thinkingTokens")
for n in names:
    st = n[:-6]; raw = (c.OUT_DEV/(st+".judgments.jsonl")).read_bytes(); r = R(c.OUT_DEV/(st+".receipt.json"))
    assert h(raw) == lines[st+".judgments.jsonl"] == r["output_sha256"] and h((c.OUT_DEV/(st+".receipt.json")).read_bytes()) == lines[st+".receipt.json"]
    items = [json.loads(x) for x in z.read(n).splitlines()]; js = [json.loads(x) for x in raw.splitlines()]
    assert [x["item_id"] for x in items] == [y["item_id"] for y in js] and all(c.item_check(x, y) for x, y in zip(items, js))
    if n.startswith("dev"): main |= {x["item_id"] for x in items}
    a = c.HERE/r["attempt"]; rev = R(a/"review.json"); j = json.loads((a/"guest_stdout.json").read_bytes())["job"]
    orig = {json.loads(l)["item_id"]: l for l in base64.b64decode(j["output"]).splitlines() if l.strip()}
    t = r["technical_retry"]; redo = set(t["items"]) if t else set()
    assert all(orig[json.loads(l)["item_id"]] == l for l in raw.splitlines() if json.loads(l)["item_id"] not in redo)
    if t:
        retryrows = {y["item_id"]: y for y in map(json.loads, base64.b64decode(json.loads((c.EVID/"dev"/(st+"_retry1")/"attempt_01/guest_stdout.json").read_bytes())["job"]["output"]).splitlines())}
        assert all(next(y for y in js if y["item_id"] == i) == retryrows[i] for i in redo)
        by = {x["item_id"]: x for x in items}
        for i in redo:
            y = json.loads(orig[i]) if i in orig else None
            t.setdefault("reasons", {})[i] = "MISSING_OR_NOT_JSON" if y is None else c.validator.check(y) or "required_claims.index"
    sess += r["contexts"]; tot["judgments"] += len(js)
    out[st] = dict(count=len(js), started=r["started"], ended=r["ended"], seconds=round(rev["duration_ms"]/1000), usage=r["usage"][c.MODEL], technical_retry=t)
revs = {p: R(p) for p in c.EVID.glob("dev/*/attempt_*/review.json")}
for d in revs.values():
    for k in keys: tot[k] += d["model_usage"][c.MODEL][k]
for p in c.EVID.glob("calibration/*/attempt_*/review.json"):
    for k in keys: cal[k] += R(p)["model_usage"][c.MODEL][k]
assert len(set(sess)) == 17 and tot["judgments"] == 395 and len(main) == 365
denied = [t for d in revs.values() for t in d["tools"] if t["error"]]
never = [p.parent.name+"/"+p.name for p in c.EVID.glob("dev/*/attempt_*") if not (p/"gate.json").exists()]
last = max(revs.values(), key=lambda d: d["time"])["rate_limit"]
s = dict(model=c.MODEL, reasoning=c.EFFORT, cli=c.CLI, serving_snapshot="UNVERIFIED", dispatched_requests=len(revs), problems=[d["problems"] for d in revs.values() if d["problems"]],
         models=sorted({m for d in revs.values() for m in d["models"]}), reserved_never_dispatched=never, denied_tool_calls=len(denied),
         denied_paths=dict(collections.Counter(t["tool"]+" "+("own output" if t["path"].endswith(".judgments.jsonl") else t["path"]) for t in denied)),
         dev_totals=dict(tot), calibration_totals=dict(cal), quota_after=last["unifiedWindows"], overage=last["overageStatus"], paid_api_or_extra_usage=False,
         seal_sha256=h((c.OUT_DEV/"SEALED_SHA256SUMS.txt").read_bytes()), window=[min(v["started"] for v in out.values()), max(v["ended"] for v in out.values())], packets=out)
c.save(c.HERE/"CLAUDE_DEV_USAGE_SUMMARY.json", s)
print(json.dumps({k: v for k, v in s.items() if k != "packets"}, indent=1)); print({k: v["technical_retry"] for k, v in out.items() if v["technical_retry"]})

"""Run from stage_c/evaluation with python -B. Read historical inputs only."""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

if not __debug__:
    raise RuntimeError("verification requires assertions")
C = Path("..").resolve()
E = C/"execution"
J = E/"judge"
H = C/"execution_cpu"
D = H/"full/evaluation/packets"
K = J/"packets_calibration"
agent = C.parents[4]/".claude/agents/sl-stage-c-judge.md"
prompt = C/"judge/JUDGE_PROMPT_V2_1.md"
schema = C/"judge/JUDGE_OUTPUT_SCHEMA_V2.json"
key = J/"CAL_KEY_SEALED.jsonl"
mapping = D.parent/"TREATMENT_MAPPING_SEALED.jsonl"
cal = [K/f"cal_run{i}.jsonl" for i in range(1,4)]+[K/"cal_order_probe.jsonl"]
dev = sorted(D.glob("dev_packet_*.jsonl"))
repeat = sorted(D.glob("repeat_packet_*.jsonl"))
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
read = lambda p: json.loads(p.read_bytes())
rows = lambda p: [json.loads(l) for l in p.read_bytes().splitlines()]
sys.path.insert(0,str(E/"scripts"))


def integrity():
    err = read(H/"freeze_integrity/SC_FREEZE_ERRATA_01_BLOCKER_DIFF.json")
    old = {"V2":{"scripts/stagec_eq5_ref.py","scripts/stagec_gen_cpu.py","scripts/test_stagec_gen_cpu.py","vm/pilot_vm.sh"},
           "V2_1":{"08a_AMENDMENT_V2_1_CHANGELOG.md","scripts/stagec_eq5_ref.py","vm/pilot_vm.sh"},
           "V2_2":{"scripts/collect_pilot_results.py"}}
    result = {}
    manifests = [x for x in C.rglob("*SHA256*txt") if "evaluation" not in x.relative_to(C).parts]+[D/"PACKAGE_SHA256SUMS.txt",C.parent/"preprocessing/SHA256SUMS_PP_PHASE1_FREEZE.txt"]
    for f in sorted(manifests):
        bad = {}
        lines=f.read_text("utf-8-sig").splitlines()
        for line in lines:
            digest,name=line.split(None,1)
            if name.startswith("AGENT:"):
                p=agent
            elif f.name=="SHA256SUMS_RAW.txt":
                p=f.parent/"raw"/name
            else:
                p=next(b/name for b in f.parents if (b/name).is_file())
            if sha(p)!=digest:
                bad[name]=dict(expected=digest,observed=sha(p))
        allowed=set()
        if f.name=="SHA256SUMS_STAGE_C_JUDGE_CAL.txt":
            allowed={err["file"]}
            assert bad[err["file"]]==dict(expected=err["recorded_sha256"],observed=err["current_sha256"])
        for v,expected in old.items():
            if f.name==f"SHA256SUMS_STAGE_C_EXEC_AMENDMENT_{v}_CPU.txt":
                allowed=expected
        assert set(bad)==allowed,(f.name,list(bad))
        result[f.name]=dict(total=len(lines),matched=len(lines)-len(bad),sha256=sha(f),historical=bad)
    assert result["SHA256SUMS_STAGE_C_FULL.txt"]["matched"]==514
    assert result["SHA256SUMS_STAGE_C_EXEC_FREEZE.txt"]["matched"]==37
    assert sha(agent)==sha(C/"judge/sl-stage-c-judge.agent.md")
    assert sha(prompt)=="44b77007d548508b4ee51070f71578db33db9b685cae488a99bebb26c35a0edd"
    assert sha(schema)=="94952a7f6fe2662e3fcfe64b03bbc57ccd2aa9645d5ff98afd56e213a1f8cc2c"
    return result


def calibration():
    import stagec_calibration as sc
    fx=C.parents[1]/"claude_gcp_standardization_20261209/11_JUDGE_CALIBRATION_SET_V2.synthetic.jsonl"
    assert sha(fx)=="9bf97c36e5f3f1996b6f73bda2f170fea90d03da8cd74b975c125e2fff548897"
    fixtures=sorted(rows(fx),key=lambda x:x["blind_position"])
    assert len(fixtures)==40
    files=read(K/"CAL_PACKETS_MANIFEST.json")["files"]
    for p in cal+[key]:
        assert sha(p)==files[p.name]
    ids=set(sc.order_probe_ids(fixtures))
    assert rows(key)==[dict(item_id=f"CAL-{f['blind_position']:02d}",fixture_id=f["fixture_id"],hidden_label=f["hidden_label"]) for f in fixtures]
    for p in cal:
        rev=p==cal[-1]
        prefix="CALR" if rev else "CAL"
        assert rows(p)==[dict(item_id=f"{prefix}-{f['blind_position']:02d}",**sc.adapt(f,reverse=rev))
                         for f in fixtures if not rev or f["fixture_id"] in ids]
    rec=read(J/"claude/JUDGE_RUN_RECORD_claude.json")
    out={}
    for folder,runs in (("claude","runs"),("claude_v21","runs_v21")):
        hist=J/folder
        expected=read(next(hist.glob("CALIBRATION_RESULT*.json")))
        assert len(rec[runs])==4
        for packet,r in zip(cal,rec[runs],strict=True):
            assert r["items"]==r["written"]==len(rows(packet)) and Path(r["packet"]).name==packet.name
            if runs=="runs_v21":
                assert r["prompt_id_confirmed"]=="SL26-RP1-JUDGE-PROMPT-V2.1"
        # Frozen scorer, capture result without rewriting any historical receipt.
        import io,contextlib
        from unittest.mock import patch
        import stagec_eval_calibration as evaluator
        with patch.object(sys,"argv",["score",str(hist),str(key),"capture.json",expected["judge"]]), \
             patch.object(Path,"write_text") as write,contextlib.redirect_stdout(io.StringIO()):
            evaluator.main()
        actual=json.loads(write.call_args.args[0])
        assert actual==expected,(folder,[k for k in actual if actual[k]!=expected.get(k)])
        assert all(not v["problems"] for v in actual["files"].values()) and not actual["order_probe"]["problems"]
        out[folder]={k:actual[k] for k in ("status","detected_per_run","critical_misses","stability","order_probe","missed")}
    return out


def inspect_packets():
    import stagec_judge_packets as jp
    danger=re.compile(r"(?i)G010[A-E]|qwen|alibaba|openai|gpt[-_ ]?oss|chatgpt|anthropic|claude|BF16|W8A16|FP8|MXFP4|H26Q-|J000|SL26-|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)(?:\+84|0)[35789](?:[ .-]?\d){8}(?!\d)|api[_-]?key|bearer |password|AIza|sk-proj-|gs://|[a-z]:\\\\")
    for p in cal+dev+repeat:
        assert not danger.search(p.read_text("utf8")),p.name
        for x in rows(p):
            assert set(x)==set("answer gold_expected_behaviour gold_required_claims item_id passages question".split())
            assert set(x["answer"])=={"answer","citations","insufficient"}
            assert all(set(q)=={"label","text"} for q in x["passages"])
            assert all(set(q)=={"claim","index"} for q in x["gold_required_claims"])
            assert re.fullmatch(r"CALR?-\d\d" if p in cal else r"SCJ-[0-9a-f]{10}",x["item_id"])
    assert [len(rows(p)) for p in dev+repeat]==[25]*14+[15,25,5]
    main=[x for p in dev for x in rows(p)]
    m=rows(mapping)
    assert len({x["item_id"] for x in main})==365
    assert [x["item_id"] for x in main]==[x["item_id"] for x in m]
    meta=read(D/"PACKETS_MANIFEST.json")
    assert meta["mapping_sha256"]==sha(mapping)
    assert all(meta["packets"][p.name]["sha256"]==sha(p) for p in dev)
    pairs={(x["config"],x["qid"]) for x in read(J/"REPEATABILITY_SAMPLE_V1.json")["pairs"]}
    assert len(pairs)==30
    assert [x for p in repeat for x in rows(p)]==[x for x,y in zip(main,m) if (y["config"],y["qid"]) in pairs]
    bundle=next((C/"bundle").glob("*.jsonl"))
    b={r["qid"]:r for r in rows(bundle)}
    goldfile=C.parents[2]/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl"
    assert sha(goldfile)=="e4f4c52dd98d89c6005aaa32b70c532c67993795a05cef82f744ac84bfd37ef9"
    gold=jp.gold_view(bundle,goldfile)
    scores={}
    for a in jp.CONFIGS:
        rr=rows(H/f"full/j000/{a}.j000.jsonl")
        assert len(rr)==73 and {x["qid"] for x in rr}==set(b)
        assert all(x["config"]==a and not x["generation_failure"] and x["format"]=="STRICT" for x in rr)
        scores.update({(a,x["qid"]):x["parsed"] for x in rr})
    assert {(x["config"],x["qid"]) for x in m}==set(scores)
    for x,y in zip(main,m,strict=True):
        q=y["qid"]
        assert x["answer"]==scores[y["config"],q]
        assert x["question"]==b[q]["question"]
        assert x["passages"]==[{k:p[k] for k in ("label","text")} for p in b[q]["passages"]]
        assert x["gold_expected_behaviour"]==jp.BEHAVIOUR[gold[q]["answer_kind"]]
        assert x["gold_required_claims"]==([] if x["gold_expected_behaviour"]=="ABSTAIN" else
            [dict(index=i,claim=t["factual_component"]) for i,t in enumerate(gold[q]["components"],1)])
    return dict(calibration=140,dev=len(main),repeat=len(pairs),leak_flags=0)


def package(name,packets):
    files=[prompt,schema,*packets]
    records={f.name:f.read_bytes() for f in files}
    records["PACKAGE_SHA256SUMS.txt"]="".join(sha(f)+"  "+f.name+"\n" for f in files).encode()
    target=Path("packages")/(name+".zip")
    target.parent.mkdir(exist_ok=True)
    if not target.exists():
        with zipfile.ZipFile(target,"x") as z:
            for k,data in records.items():
                z.writestr(zipfile.ZipInfo(k),data,zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(target) as z:
        assert z.namelist()==list(records) and not z.comment
        for f in z.infolist():
            assert not f.extra and not f.comment and z.read(f)==records[f.filename]
    return dict(sha256=sha(target),files={k:hashlib.sha256(v).hexdigest() for k,v in records.items()})


if __name__=="__main__":
    audit=integrity()
    results=calibration()
    counts=inspect_packets()
    packages={name:package(name,p) for name,p in [("codex_calibration",cal),("claude_dev",dev+repeat),("codex_dev",dev+repeat)]}
    report=dict(manifests=audit,counts=counts,packages=packages,private_refs={p.name:sha(p) for p in [key,mapping,agent]})
    for name,obj in [("FREEZE_INTEGRITY.json",report),("CLAUDE_RECHECK.json",results)]:
        data=json.dumps(obj,indent=2,ensure_ascii=False).encode()
        if Path(name).exists():
            assert Path(name).read_bytes()==data
        else:
            Path(name).write_bytes(data)
    print(counts,{k:v["sha256"] for k,v in packages.items()})

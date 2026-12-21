"""Offline V3 QA, run from execution_cpu after mirroring the run."""
import json
import sys
import os
from collections import Counter
from pathlib import Path
import v3 as v

g = v.g
root = Path("full")
scripts = Path("../execution/scripts").resolve()
sys.path.insert(0,str(scripts))
import stagec_run_j000 as j

def read(path):
    return json.loads(path.read_bytes())

def jl(path):
    return [json.loads(x) for x in path.read_bytes().splitlines()]

def qa(a):
    base = root/"raw"/a
    config = root/"configs"/(a+".json")
    cfg = read(config)
    receipt, = (base/"receipts").glob("run_receipt.*.json")
    r = read(receipt)
    assert r["status"]=="COMPLETED" and r["config_sha256"]==g.sha_file(config)
    assert r["version"]=="V3-"+g.sha_file(root/"v3.py")+"-"+g.sha_file(Path(g.__file__))
    g.VERSION = r["version"]
    os.environ["IMAGE_REF"] = v.IMAGE
    st = r["steps"]["staging"]
    assert st["status"]=="PASS" and r["environment"]["image_ref"]==v.IMAGE
    for group in ("model_files","inputs"):
        for k, pin in cfg[group].items():
            file = st["files"][group+"/"+k]
            assert file["ok"] and all(pin[t]==file[t] for t in ("generation","sha256"))
    fp = g.fingerprint(cfg,g.sha_file(config),st)
    assert r["run_fingerprint"] == fp and r["steps"]["eq2_token_counts"]["status"]=="PASS"
    out = base/"final"/r["attempt"]
    for k,m in r["outputs"].items():
        assert g.sha_file(out/k)==m["sha256"]
    prompts = jl(out/"rendered_prompts.jsonl")
    assert [x["item_key"] for x in prompts]==list(inputs)
    hashes = {x["item_key"]:g.sha_bytes(x["prompt"].encode()) for x in prompts}
    results = {}
    phases = {}
    for phase,n in (("main",73),("repeat",10)):
        expected = list(inputs)[:n]
        records = jl(out/phase/"generations.jsonl")
        assert [x["item_key"] for x in records]==expected
        assert sorted(x.stem for x in (base/phase/"items").glob("*.json"))==sorted(expected)
        for row in records:
            k = row["item_key"]
            item = inputs[k]
            check = read(base/phase/"items"/(k+".json"))
            assert check==g.Store.seal(check)
            assert len(check.pop("prompt_token_ids"))==row["prompt_tokens"] and check==row
            assert row["run_fingerprint"]==fp and row["prompt_sha256"]==hashes[k]
            assert row["experiment"]==a and row["pass"]==phase
            assert row["user_message_sha256"]==item["user_message_sha256"]
            assert all(row[t]==z for t,z in v.extra(item,cfg,row["raw_text"]).items() if t!="retry_history")
            assert row["output_tokens"]==len(row["output_token_ids"])
            text=row["raw_text"]
            if a=="G010E":
                text,analysis=g.split_harmony(text)
                assert row["final_channel_found"]==(text is not None) and row["reasoning_text"]==analysis
            assert row["answer_text"]==(text or "")
        phases[phase]=records
        results[phase]=dict(n=n,finish=Counter(x["finish_reason"] for x in records),
            json_parseable=sum(x["json_parseable"] for x in records),
            final_missing=sum(x.get("final_channel_found") is False for x in records),
            prompt=sum(x["prompt_tokens"] for x in records),output=sum(x["output_tokens"] for x in records),
            timing=sum(bool(x.get("timing")) for x in records),wall_s=r["steps"]["pass_"+phase]["seconds_this_attempt"])
    results["same_tokens"]=sum(x["output_token_ids"]==y["output_token_ids"] for x,y in zip(phases["main"],phases["repeat"]))
    results["load_s"]=r["steps"]["model_load"]["seconds"]
    results["peak_gib"]=r["host_mem_peak_gib"]
    results["precision"]={k:r["precision"].get(k) for k in ("activation_dtype","kv_cache_dtype_effective","quantization_method")}
    results["probe_ok"]="loaded_model" in r["precision"]
    return results,out/"main"/"generations.jsonl"

inputs={x["item_key"]:x for x in v.check_inputs(Path("../execution/inputs/stagec_inputs_dev73_c00_v1.jsonl").read_bytes())}

if __name__=="__main__":
    assert __debug__
    arms=sys.argv[1:]
    verified={a:qa(a) for a in arms}
    if len(arms)<5:
        for a,(result,_) in verified.items():
            print(a,result["main"]["n"],result["repeat"]["n"],"sealed")
        sys.exit()
    assert arms==j.P.CONFIGS
    goldroot=Path("../../../../dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended")
    gold,qrel=goldroot/"GOLDEN_CORE.jsonl",goldroot/"QREL_DOCUMENT_LEVEL.jsonl"
    assert g.sha_file(gold)=="e4f4c52dd98d89c6005aaa32b70c532c67993795a05cef82f744ac84bfd37ef9"
    assert g.sha_file(qrel)=="29a674a33661f7f8663fa0ee6ec4854fc40dd9873fb6d2a493997ed1f81a129b"
    bundle=next(Path("../bundle").glob("*.jsonl"))
    score=root/"j000"
    summary={}
    sample=read(Path("../execution/judge/REPEATABILITY_SAMPLE_V1.json"))["pairs"]
    for a,(result,gen) in verified.items():
        sys.argv=list(map(str,["j000",bundle,gold,qrel,gen,a,score]))
        j.main()
        scores=jl(score/(a+".j000.jsonl"))
        valid={x["qid"] for x in scores if not x["generation_failure"]}
        result.update(formats=Counter(x["format"] for x in scores),eligible=len(valid),
            invalid_citations=sum(x.get("citation_valid") is False for x in scores),
            judge_repeats=sum(x["config"]==a and x["qid"] in valid for x in sample))
        summary[a]=result
    Path("STAGE_C_GENERATION_SUMMARY.json").write_bytes(json.dumps(summary,indent=2).encode())
    # Use the frozen script's directory layout without duplicating generations.
    import tempfile,shutil
    with tempfile.TemporaryDirectory() as tmp:
        for a,(_,gen) in verified.items():
            (Path(tmp)/a).mkdir()
            shutil.copyfile(gen,Path(tmp)/a/"generations.jsonl")
        j.P.dev(bundle,gold,score,tmp,root/"evaluation"/"packets")

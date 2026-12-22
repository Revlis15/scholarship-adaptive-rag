"""Coordinator-side Dev intake. Never invoke a judge or alter a judgment."""
from pathlib import Path
import argparse
import json
import re
from audit import dev, repeat, sha, prompt, schema, rows, read, integrity, inspect_packets
import stagec_judge_schema as validator

CONFIRM="SL26-RP1-JUDGE-PROMPT-V2.1"


def validate(packet,output,provider="codex"):
    expected=rows(packet)
    values=rows(output)
    if len(expected)!=len(values):
        raise ValueError("missing or extra rows")
    seen=set()
    for x,y in zip(expected,values,strict=True):
        if validator.check(y) or y["item_id"]!=x["item_id"] or y["item_id"] in seen:
            raise ValueError("schema, duplicate or order")
        seen.add(y["item_id"])
        if sorted(c["index"] for c in y["required_claims"])!=list(range(1,len(x["gold_required_claims"])+1)):
            raise ValueError("claim index")
        if provider=="codex" and len(y["rationale"].split())>60:
            raise ValueError("prompt compliance review")
    return values


def inspect(folder,provider,packets):
    pairs={}
    files={}
    sessions=set()
    for p in packets:
        output=folder/(p.stem+".judgments.jsonl")
        record=folder/(p.stem+".receipt.json")
        r=read(record)
        assert r["provider"]==provider and r["model"] and r["cli_version"]
        assert r["packet_sha256"]==sha(p) and r["output_sha256"]==sha(output)
        assert r["prompt_sha256"]==sha(prompt) and r["schema_sha256"]==sha(schema)
        assert r["confirmed_prompt"]==CONFIRM and r["technical_error"] is None
        assert r["started"] and r["started"]<=r["ended"] and r["run_id"]==p.stem
        values=validate(p,output,provider)
        assert r["count"]==len(values)
        if provider=="codex":
            assert r["model"]=="gpt-6.2-sol" and r["reasoning"]=="medium"
            assert len(r["contexts"])==len(values)
        else:
            assert r["alias"]==r["model"]=="claude-sonnet-5-5" and r["reasoning"]=="medium" and len(r["contexts"])==1
        for context in r["contexts"]:
            if context:
                assert re.fullmatch("[0-9a-f]{64}",context) and context not in sessions
                sessions.add(context)
        for y in values:
            key=("repeat" if p.name.startswith("repeat_") else "main",y["item_id"])
            if key in pairs:
                raise ValueError("duplicate within pass")
            pairs[key]=y
        for f in (output,record):
            files[f.name]=sha(f)
    return pairs,files


def accept(folder,provider,create=False):
    data,files=inspect(folder,provider,dev+repeat)
    assert len(data)==395 and sum(k[0]=="main" for k in data)==365
    manifest=folder/"SEALED_SHA256SUMS.txt"
    content="".join(files[k]+"  "+k+"\n" for k in sorted(files)).encode()
    if create:
        with manifest.open("xb") as f:
            f.write(content)
    if manifest.read_bytes()!=content:
        raise ValueError("seal mismatch")
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("judge",choices=["claude","codex"])
    parser.add_argument("directory",type=Path)
    parser.add_argument("--seal",action="store_true")
    args=parser.parse_args()
    integrity()
    inspect_packets()
    got=accept(args.directory,args.judge,args.seal)
    print(len(got),sha(args.directory/"SEALED_SHA256SUMS.txt"))

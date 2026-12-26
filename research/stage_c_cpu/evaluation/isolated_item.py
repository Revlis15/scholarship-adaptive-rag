"""Single-use Codex worker for an independently isolated host. No repository imports.
Receive only one blinded input over stdin, return receipt and raw output over stdout.
The operator must supply isolation and check subscription eligibility before launch.
"""
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

digest = lambda data: hashlib.sha256(data).hexdigest()
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
PROMPT = "44b77007d548508b4ee51070f71578db33db9b685cae488a99bebb26c35a0edd"
SCHEMA = "94952a7f6fe2662e3fcfe64b03bbc57ccd2aa9645d5ff98afd56e213a1f8cc2c"


def main():
    if not __debug__ or os.getenv("STAGEC_ISOLATED_INCLUDED") != "YES":
        raise SystemExit("requires isolated single-use context and confirmed included usage")
    if any(os.getenv(k) for k in ("OPENAI_API_KEY","CODEX_API_KEY","OPENAI_BASE_URL","CODEX_THREAD_ID")):
        raise SystemExit("unexpected API override or parent session")
    cli = shutil.which("codex.cmd" if os.name=="nt" else "codex")
    cfg = tomllib.loads((Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))/"config.toml").read_text("utf8"))
    model, effort = cfg["model"],cfg["model_reasoning_effort"]
    if (model,effort)!=("gpt-6.3-astra","medium") or cfg.get("model_provider","openai")!="openai":
        raise SystemExit("judge configuration drift")
    status = subprocess.run([cli,"login","status"],capture_output=True,check=True)
    if b"Logged in using ChatGPT" not in status.stdout+status.stderr:
        raise SystemExit("subscription login required")
    req = json.load(sys.stdin.buffer)
    p,s,line = (base64.b64decode(req[k],validate=True) for k in ("prompt","schema","line"))
    assert digest(p)==PROMPT and digest(s)==SCHEMA and len(line.splitlines())==1
    item = json.loads(line)
    assert set(item)==set("item_id question passages answer gold_expected_behaviour gold_required_claims".split())
    body = p+b"\n\n## Item\n"+line
    rec = dict(provider="OpenAI",model=model,reasoning=effort,serving_snapshot=None,
               cli=subprocess.check_output([cli,"--version"],text=True).strip(),
               item_id=item["item_id"],prompt_sha256=PROMPT,schema_sha256=SCHEMA,
               input_sha256=digest(line),request_sha256=digest(body),started=now(),
               session_sha256=None,usage=None,technical_error=None)
    with tempfile.TemporaryDirectory() as tmp:
        dest=Path(tmp)/"out.json"
        (Path(tmp)/"JUDGE_OUTPUT_SCHEMA_V2.json").write_bytes(s)
        cmd=[cli,"exec","--ephemeral","--skip-git-repo-check","-s","read-only",
             "--output-schema","JUDGE_OUTPUT_SCHEMA_V2.json","--json","-o","out.json","-"]
        run=subprocess.run(cmd,input=body,cwd=tmp,capture_output=True)
        for event in run.stdout.splitlines():
            try:
                e=json.loads(event)
            except ValueError:
                continue
            if e.get("thread_id"):
                rec["session_sha256"]=digest(e["thread_id"].encode())
            if e.get("usage"):
                rec["usage"]=e["usage"]
            if e.get("item",{}).get("type") in ("command_execution","mcp_tool_call","web_search","file_change"):
                rec["technical_error"]="TOOL_ACTIVITY_REVIEW"
        raw=dest.read_bytes() if dest.exists() else b""
        if run.returncode or not raw:
            rec["technical_error"]="PROVIDER_OR_EXECUTION_STOP"
        if any(x in run.stderr.lower() for x in (b"fallback model",b"switched to",b"rate limit",b"usage limit")):
            rec["technical_error"]="LIMIT_OR_MODEL_REVIEW"
        rec.update(ended=now(),exit_code=run.returncode,output_sha256=digest(raw),raw=base64.b64encode(raw).decode())
        print(json.dumps(rec))


if __name__=="__main__":
    main()

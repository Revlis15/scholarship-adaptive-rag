"""Materialize Sol v1 from sealed evaluation sources without editing Astra."""
from pathlib import Path
import hashlib
import datetime

here=Path(__file__).resolve().parent
root=here.parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert __debug__
for file,h in [('SHA256SUMS.txt','4249dafcabe4ab152f23b8dba632afb98ed2f0f59ffa00570f54d433a8a4a6e8'),
               ('SHA256SUMS_JUDGE_ISOLATION.txt','996854c9f91618bf6d181665db5accf23169caed1f1ca43928fb2864ab69789c')]:
    assert sha(root/file)==h
    for entry in (root/file).read_text().splitlines():
        digest,name=entry.split("  ",1)
        assert sha(root/name)==digest
def derive(name,*edits):
    src=root/name
    txt=src.read_bytes().replace(b'gpt-6.3-astra',b'gpt-6.2-sol')
    for old,new in edits:
        assert old.encode() in txt,old
        txt=txt.replace(old.encode(),new.encode())
    with (here/src.name).open('xb') as f:
        f.write(txt)

derive('isolated_item.py')
derive('calibrate.py',('from isolated_item import','sys.path.insert(1,str(Path(__file__).resolve().parents[1]))\nfrom isolated_item import'))
derive('isolation/judge.toml')
derive('isolation/linux.py',('HERE.parent/"isolated_item.py"','HERE/"isolated_item.py"'),
       (sha(root/'isolated_item.py'),sha(here/'isolated_item.py')))
derive('isolation/check.py',('        return out','''        out["medium_supported"]=any(m.get("id")==m.get("model")=="gpt-6.2-sol" and
            any(a.get("reasoningEffort")=="medium" for a in m["supportedReasoningEfforts"]) for m in models)
        out["exact_model_listed"] &= out["medium_supported"]
        return out'''))
derive('isolation/bridge.cmd')
derive('isolation/bridge.py',('inbox/cal','inbox/cal_sol'),('isolation/linux.py','sol/linux.py'),
       ('sys.path.insert(0,str(ROOT))','sys.path[:0]=[str(HERE),str(ROOT)]'),
       ('paths=[ROOT/"isolated_item.py",ROOT/"calibrate.py"','paths=[HERE/"isolated_item.py",HERE/"calibrate.py",HERE/"CODEX_SOL_MODEL_CHANGE_AMENDMENT.md"'),
       (sha(root/'isolated_item.py'),sha(here/'isolated_item.py')),
       (sha(root/'calibrate.py'),sha(here/'calibrate.py')))
derive('isolation/run_verified.py',('"calibrate.py"','"sol/calibrate.py"'),('"inbox/cal"','"inbox/cal_sol"'))
derive('isolation/test_bridge.py')
derive('seal.py',('r["alias"]=="opus"','r["alias"]==r["model"]=="claude-sonnet-5-5" and r["reasoning"]=="medium"'),
       ('def validate(packet,output):','def validate(packet,output,provider="codex"):'),
       ('if len(y["rationale"].split())>60:', 'if provider=="codex" and len(y["rationale"].split())>60:'),
       ('values=validate(p,output)','values=validate(p,output,provider)'))
derive('analysis.py')
derive('isolation/postcheck.py',('controller_interruption_recovered=1','controller_interruption_recovered=len(list(events.rglob("*.restored.json")))'),('proposed equal weights A-D, owner confirmation pending before analysis','owner approved equal weights A-D'),('n==995 and sha(seal)=="f92e68d8dd02ba7819488000f67dd0b7f28c5147624b757a9f326f6ff4d72577"','n>=140'),('STAGE_C_DUAL_JUDGE_READY_FOR_INDEPENDENT_EVALUATION','STAGE_C_SOL_CALIBRATION_PASSED'))
with (here/'CODEX_SOL_MODEL_CHANGE_AMENDMENT.md').open('x',encoding='utf8') as f:
    f.write(f"""# SL26-RP1 Sol v1 · {datetime.datetime.now(datetime.timezone.utc).isoformat()}

Owner request before any Sol judgment. Controller Astra medium for orchestration only.
Team CLI 0.179.0 gpt-6.2-sol medium replaces Astra only upon independent PASS_TECHNICAL_CHECK.
Serving snapshot UNVERIFIED. No fallback. Prior Astra seal f92e68d8dd02ba7819488000f67dd0b7f28c5147624b757a9f326f6ff4d72577 retained.
judge.toml SHA256 {sha(here/'judge.toml')}, isolated_item.py {sha(here/'isolated_item.py')}.
Frozen 06/07 and 17/21 apply unchanged, V2.1 prompt, V2 schema, scorer, rubric and sequence
40+40+40+20 in {sha(root/'packages/codex_calibration.zip')}. Require complete valid schema,
>=34 in each round, zero critical misses and stability >=0.90. Report probe without extra threshold.
No tuning or quality retries. Stop on failure. PROVISIONAL_NOT_HUMAN_VALIDATED.
Dev conditional on verified Claude seal, isolation, quota, same Sol pin and passed calibration.
Owner approved equal A–D weights on common questions for D_Qwen before any analysis. B baseline, E exploratory.
""")

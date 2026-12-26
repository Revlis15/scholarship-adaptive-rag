"""Verify sealed research inputs, then write or compare checksums. No provider call."""
from pathlib import Path
import sys, json
sys.path.insert(0,str(Path("sol").resolve()))
import dev as d
from dev import DEST,read,sha,postcheck
from unittest.mock import patch
sys.path.insert(0,str(Path("final_c").resolve()))
import reviewed
assert __debug__
root=Path("final_c")
f=read(root/"verified_395.json")
assert f["completed"]==f["attempts"]==395 and f["main"]==365 and f["repeat"]==30
assert read(root/"verified_analysis.json")["analysis_sha256"]==sha(DEST/"analysis.json")
assert sha(root/"DECISIONS.md")=="0326b64b3ff1a742786930bf0ab5fd933f31429a6f5abd89c2ad392945bf7fe8"
assert f["claude"]==read(Path("claude_sonnet/CLAUDE_DEV_USAGE_SUMMARY.json"))["seal_sha256"]
assert f["sol"]==sha(DEST/"packets/SEALED_SHA256SUMS.txt")
with patch.object(d.seal,"validate",reviewed.validate):
    assert d.release()[1]==read(DEST/"release.json")
    assert set(d.seal.accept(DEST/"packets","codex"))==set(d.seal.accept(Path("inbox/claude"),"claude"))
audit=d.audit.integrity()
for m,n in [("SHA256SUMS_CODEX_SOL.txt",36),("claude_sonnet/SHA256SUMS_CLAUDE_EVIDENCE.txt",181),
            ("inbox/cal_sol/SHA256SUMS.txt",993),("inbox/cal/SHA256SUMS.txt",995)]:
    assert postcheck.manifest(Path(m))==n
out=Path('inbox/dev_sol')
data=read(out/"analysis.json")
for judge in ("claude","codex"):
    j=data[judge]
    assert all(x["metrics"]["gas_n"]==73 for x in j["arms"].values())
    assert len(j["contrasts"])==5 and len(j["repeat_abs_gas"])==30
    assert all(x["n_pairs"]==73 and x["dropped_pairs"]==0 for x in j["contrasts"].values())
    assert all(j["contrasts"]["G010"+arm+"-G010B"]["paired_bootstrap_95"][0]<=0 for arm in "ACD")
assert set(data["disagreement_review_ids"])==set(read(root/"disagreement_labels.json"))
def manifest(files,target):
    content="".join(sha(p)+"  "+p.as_posix()+"\n" for p in sorted(set(files)))
    if target.exists():
        assert target.read_bytes()==content.encode()
    else:
        with target.open("xb") as fp:fp.write(content.encode())
    for line in target.read_text().splitlines():
        h,k=line.split("  ",1)
        assert sha(Path(k))==h
    print(target,len(content.splitlines()),sha(target))

cpu=Path("../execution_cpu")
prep=[root/n for n in ("STAGE_D_E_APPROVAL.md","C00_TOKEN_ACCOUNTING.json","token_budget.py")]
freeze=root/"STAGE_C_RESEARCH_FREEZE.sha256"
plan=root/"SHA256SUMS_PREPARATION.txt"
files=[f for f in root.iterdir() if f.is_file() and f not in prep+[freeze,plan]]
for base in [out,Path("inbox/claude")]:
    files.extend(p for p in base.rglob("*") if p.is_file())
files.extend([cpu/"SHA256SUMS_STAGE_C_FULL.txt",cpu/"full/SHA256SUMS_RAW.txt",d.audit.mapping,d.audit.prompt,d.audit.schema,
              Path("../execution/SHA256SUMS_STAGE_C_EXEC_FREEZE.txt"),d.audit.E/"scripts/stagec_gas.py",
              Path("claude_sonnet/SHA256SUMS_CLAUDE_EVIDENCE.txt"),Path("claude_sonnet/SHA256SUMS_CLAUDE_FREEZE.txt"),
              Path("SHA256SUMS_CODEX_SOL.txt"),Path("SHA256SUMS.txt"),Path("sol/SOL_FREEZE.json"),Path("inbox/cal_sol/SHA256SUMS.txt"),
              Path("packages/claude_dev.zip"),Path("packages/codex_dev.zip")])
import os
manifest([Path(os.path.relpath(p)) for p in files],freeze)
manifest(prep,plan)

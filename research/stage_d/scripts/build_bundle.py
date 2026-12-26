"""Freeze the two Stage D configs against the Stage C G010B config and build bundle + startup script. Usage: build_bundle.py <gen C01> <gen C11>"""
import copy, hashlib, json, sys, tarfile, io
from pathlib import Path
D = Path(__file__).resolve().parents[1]; C = D.parent/"stage_c/execution_cpu"; X = D/"execution"
sys.path[:0] = [str(D/"scripts"), str(C/"full"), str(C/"scripts")]
import stage_d_gen as s
sha = s.g.sha_file; RUN = "STAGEC-D-CTX-V1-20261223"
for l in (C/"SHA256SUMS_STAGE_C_FULL.txt").read_text().splitlines():
    h, n = l.split(None, 1)
    if n.strip("*") in ("full/v3.py", "scripts/stagec_gen_cpu.py", "scripts/stagec_probe.py", "full/configs/G010B.json", "full/startup.sh"): assert sha(C/n.strip("*")) == h, n
base = json.loads((C/"full/configs/G010B.json").read_bytes()); lines = []
for (arm, pin), gen in zip(s.ITEMS.items(), sys.argv[1:3], strict=True):
    a = arm[2:]; assert sha(D/f"contexts/{a}.items.jsonl") == pin
    c = copy.deepcopy(base)
    c.update(amendment="SL26-RP1-STAGE-D-CONTEXT-PROTOCOL-V1", experiment=arm, config_id=arm, output_prefix=f"research-runs/GCP_RESEARCH_RP1/{RUN}/{arm}/",
             inputs={"items.jsonl": dict(object=f"research-runs/inputs/stagec-stage-d-{a.lower()}-items-v1.jsonl", generation=int(gen), sha256=pin)})
    assert {k for k in c if c[k] != base[k]} == {"amendment", "experiment", "config_id", "output_prefix", "inputs"} and set(c) == set(base)
    f = X/f"configs/{arm}.json"; f.write_bytes(json.dumps(c, sort_keys=True, indent=1).encode()); lines.append(sha(f)+"  "+f.name)
(X/"configs/CONFIG_SHA256SUMS.txt").write_bytes(("\n".join(lines)+"\n").encode())
with tarfile.open(X/"bundle.tgz", "w:gz") as t:
    for f in (C/"scripts/stagec_gen_cpu.py", C/"scripts/stagec_probe.py", C/"full/v3.py", D/"scripts/stage_d_gen.py"): t.add(f, "scripts/"+f.name)
    t.add(X/"configs", "configs")
    for f in (X/"restore").glob("D-*/*/items/*.json") if (X/"restore").exists() else []: t.add(f, f.relative_to(X).as_posix())
head, sep, _ = (C/"full/startup.sh").read_bytes().replace(b"\r\n", b"\n").partition(b"for arm in $PLAN; do"); assert sep
(X/"startup.sh").write_bytes(head+(D/"scripts/sequence.sh").read_bytes().replace(b"\r\n", b"\n"))
print("bundle", sha(X/"bundle.tgz"), "startup", sha(X/"startup.sh")); print("\n".join(lines))

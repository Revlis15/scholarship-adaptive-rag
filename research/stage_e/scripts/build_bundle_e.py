"""Freeze the seven configs against the Stage C G010B config; build bundle and startup script."""
import copy, json, sys, tarfile
from pathlib import Path
E = Path(__file__).resolve().parents[1]; C = E.parent/"stage_c/execution_cpu"; X = E/"execution"; sys.path[:0] = [str(E/"scripts"), str(C/"full"), str(C/"scripts")]
import stage_e_gen as s
sha = s.g.sha_file; RUN = "STAGEC-E-FIXED-V1-20261223"; J = lambda p: json.loads(p.read_bytes()); gens = J(X/"item_generations.json"); rep = J(E/"contexts/CONTEXT_REPORT.json"); lines = []
for l in (C/"SHA256SUMS_STAGE_C_FULL.txt").read_text().splitlines():
    h, n = l.split(None, 1)
    if n.strip("*") in ("full/v3.py", "scripts/stagec_gen_cpu.py", "scripts/stagec_probe.py", "full/configs/G010B.json", "full/startup.sh"): assert sha(C/n.strip("*")) == h, n
base = J(C/"full/configs/G010B.json")
for arm, pin in s.ITEMS.items():
    a = arm[2:]; r = rep[a]; assert sha(E/f"contexts/{a}.items.jsonl") == pin["sha256"] == r["items_sha256"] and pin["n"] == r["new_items"]; c = copy.deepcopy(base)
    c.update(amendment="SL26-RP1-STAGE-E-PROTOCOL-V1", experiment=arm, config_id=arm, output_prefix=f"research-runs/GCP_RESEARCH_RP1/{RUN}/{arm}/", expected_items=pin["n"],
             inputs={"items.jsonl": dict(object=f"research-runs/inputs/stagec-stage-e-{a.lower()}-items-v1.jsonl", generation=gens[a], sha256=pin["sha256"])}, prompt_sha256=r["prompt_sha256"], prompt_version=r["prompt_version"], system_sha256=r["system_sha256"])
    f = X/f"configs/{arm}.json"; f.write_bytes(json.dumps(c, sort_keys=True, indent=1).encode()); lines.append(sha(f)+"  "+f.name)
(X/"configs/CONFIG_SHA256SUMS.txt").write_bytes(("\n".join(lines)+"\n").encode())
with tarfile.open(X/"bundle.tgz", "w:gz") as t:
    for f in (C/"scripts/stagec_gen_cpu.py", C/"scripts/stagec_probe.py", C/"full/v3.py", E/"scripts/stage_e_gen.py", E/"scripts/items_e.json"): t.add(f, "scripts/"+f.name)
    t.add(X/"configs", "configs")
    for f in (X/"restore").glob("E-*/*/items/*.json") if (X/"restore").exists() else []: t.add(f, f.relative_to(X).as_posix())
head, sep, _ = (C/"full/startup.sh").read_bytes().replace(b"\r\n", b"\n").partition(b"for arm in $PLAN; do"); assert sep
(X/"startup.sh").write_bytes(head+(E/"scripts/sequence.sh").read_bytes()); print("bundle", sha(X/"bundle.tgz"), "startup", sha(X/"startup.sh"))

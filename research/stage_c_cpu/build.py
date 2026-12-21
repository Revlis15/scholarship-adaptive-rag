"""Run from execution_cpu. Bundle only verified harness and configs."""
import json
import tarfile
from pathlib import Path
from v3 import DEV, PREFIX, check_inputs, guard, g

root = Path("full")
guard(27000)
manifest = Path("../execution/inputs/INPUTS_MANIFEST.json")
data = manifest.with_name("stagec_inputs_dev73_c00_v1.jsonl")
assert json.loads(manifest.read_bytes())[data.name] == dict(items=73, sha256=DEV)
rows = check_inputs(data.read_bytes())
bundle = [json.loads(x) for x in next(Path("../bundle").glob("*.jsonl")).read_bytes().splitlines()]
assert [(x["item_key"],x["context_sha256"],x["user_message_sha256"]) for x in rows] == [
    (x["qid"],x["context_sha256"],x["user_message_sha256"]) for x in bundle]
pins = json.loads(Path("../execution/models/STAGEC_MODEL_PINS.json").read_bytes())["models"]
for line in next(Path().glob("SHA*V2_2*")).read_text().splitlines():
    sha, name = line.split()
    if name != "scripts/collect_pilot_results.py":
        assert g.sha_file(Path(name)) == sha, name
configs = root/"configs"
configs.mkdir(exist_ok=True)
lines = []
for a in sorted(pins):
    c = json.loads(Path("configs",a+".json").read_bytes())
    assert pins[a]["revision"] == c["revision"] and pins[a]["model_id"] == c["model_id"]
    assert all(x["system_sha256"] == c["system_sha256"] for x in [json.loads(manifest.read_bytes())])
    c.update(amendment="SL26-RP1-STAGE-C-EXEC-AMENDMENT-V3-CPU-FULL", experiment=a, mode="full-cpu",
             expected_items=73, repeat_first_n=10, eq5_items=0, output_prefix=PREFIX+a+"/",
             inputs={"items.jsonl":dict(object="research-runs/inputs/stagec-inputs-dev73-c00-v1.jsonl",
                                        generation=1797436262129946, sha256=DEV)})
    f = configs/(a+".json")
    f.write_bytes(json.dumps(c, sort_keys=True,indent=1).encode())
    lines.append(g.sha_file(f)+"  "+f.name)
assert len(lines)==5
(configs/"CONFIG_SHA256SUMS.txt").write_bytes(("\n".join(lines)+"\n").encode())
with tarfile.open(root/"bundle.tgz","w:gz") as t:
    for f in [Path("scripts/stagec_gen_cpu.py"),Path("scripts/stagec_probe.py"),root/"v3.py"]:
        t.add(f,"scripts/"+f.name)
    t.add(configs,"configs")
    if (root/"restore").exists():
        for f in (root/"restore").glob("G010?/*/items/*.json"):
            t.add(f,f.relative_to(root).as_posix())
s = Path("vm/pilot_vm.sh").read_text().split("for step in $PLAN; do")[0]
s = s.replace('say "loaded id=', '''[ "$(docker image inspect --format '{{.Id}}' "$IMG_LOCAL")" = "$cfg" ] || return 1
  say "loaded id=''')
s = s.replace('  start_c "$name" "$@"','''  start_c "$name" "$@" || return 125
  say "$name started after $(( $(date +%s) - ts ))s"
  (while docker top "sc-$name" -eo pid,rss,comm >> "$W/logs/mem.tsv" 2>/dev/null; do echo "sample $(date +%s)" >> "$W/logs/mem.tsv"; sleep 15; done) &''')
s += (root/"sequence.sh").read_text()
(root/"startup.sh").write_bytes(s.encode())
print("bundle",g.sha_file(root/"bundle.tgz"),"startup",g.sha_file(root/"startup.sh"))

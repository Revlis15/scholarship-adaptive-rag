"""SL26-RP1-STAGEG-GEN-V1: held-out conditions on the unchanged Stage C V3 CPU harness. Only pins, counts and the version string differ from v3.py."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import v3
g = v3.g
PINS = HERE/"items_g.json"  # {"G-T-C00": {"sha256": ..., "n": 30}, "G-T-G024F": {...}}
pins = lambda: json.loads(PINS.read_bytes())
version = lambda: "G1-"+"-".join(g.sha_file(p) for p in (Path(__file__), PINS, Path(v3.__file__), Path(g.__file__)))
def main(cmd):
    g.VERSION, g.run_pass, g.upload = version(), v3.run_pass, v3.strict_upload
    cfg, _ = g.load_config(); pin = pins()[cfg["config_id"]]
    if os.environ["IMAGE_REF"] != v3.IMAGE or cfg["inputs"]["items.jsonl"]["sha256"] != pin["sha256"] or cfg["expected_items"] != pin["n"]: raise SystemExit("pin")
    if cmd == "stage": return g.main_stage()
    v3.check_inputs((Path(os.environ["STAGEC_WORK"])/"inputs/items.jsonl").read_bytes(), pin["sha256"], pin["n"])
    rc = g.main_run(["main", "repeat"]); r = json.loads((Path(os.environ["RUN_DIR"])/f"run_receipt.{g.ATTEMPT}.json").read_bytes())
    ok = rc == 0 and r["steps"]["eq2_token_counts"]["status"] == "PASS" and r["steps"].get("pass_repeat", {}).get("items") == 10 and all(isinstance(x, int) for x in r["uploads"].values())
    return 0 if ok else 1
if __name__ == "__main__": sys.exit(main(sys.argv[1]))

"""SL26-RP1-STAGED-GEN-V1: Stage D context block on the unchanged Stage C V3 CPU harness.
Only the input pin and the version string differ from v3.py: same staging, prompt rendering, sampling, Store, restore, upload, passes."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import v3
g = v3.g
ITEMS = {"D-C01": "aae18be83dc23b38fd3e40b86a672d1037dac758f6171ca75e522d608259501d",
         "D-C11": "2bc37060648f5718f3f4b5b34d44c9d97a9cafdb9a931768aa3515b609169d36"}
version = lambda: "D1-"+g.sha_file(Path(__file__))+"-"+g.sha_file(Path(v3.__file__))+"-"+g.sha_file(Path(g.__file__))

def main(cmd):
    g.VERSION, g.run_pass, g.upload = version(), v3.run_pass, v3.strict_upload
    cfg, _ = g.load_config()
    pin = ITEMS[cfg["config_id"]]
    if os.environ["IMAGE_REF"] != v3.IMAGE or cfg["inputs"]["items.jsonl"]["sha256"] != pin:
        raise SystemExit("pin")
    if cmd == "stage":
        return g.main_stage()
    v3.check_inputs((Path(os.environ["STAGEC_WORK"])/"inputs/items.jsonl").read_bytes(), pin)
    rc = g.main_run(["main", "repeat"])
    r = json.loads((Path(os.environ["RUN_DIR"])/f"run_receipt.{g.ATTEMPT}.json").read_bytes())
    ok = rc == 0 and r["steps"]["eq2_token_counts"]["status"] == "PASS" and r["steps"].get("pass_repeat", {}).get("items") == 10 \
        and all(isinstance(x, int) for x in r["uploads"].values())
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

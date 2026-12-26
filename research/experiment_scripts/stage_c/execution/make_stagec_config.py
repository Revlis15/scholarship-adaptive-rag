"""SL26-RP1-STAGEC-CONFIG-V1: immutable per-execution config for the Stage C generation harness.

Pins every model file at the GCS generation recorded in the fetched MANIFEST.json and checks it against the Hugging Face
pin list (size + SHA-256 or git blob id); pins the input file at its uploaded generation. The decoding block is the
frozen 00_STAGE_C_PLAN §5 setting. Refuses to overwrite an existing config.
Usage: make_stagec_config.py <experiment> <model_pins.json> <manifest.json (downloaded)> <manifest_generation>
                             <inputs_object> <inputs_generation> <inputs_sha256> <expected_items> <system_sha256> <out.json>"""
import json
import sys
from pathlib import Path

MODEL_OF = {"G010A": "G010A", "G010B": "G010B", "G010C": "G010C", "G010D": "G010D", "G010E": "G010E",
            "C-P0-Q8FP8": "G010C", "C-P0-GPTOSS": "G010E"}
DECODING_QWEN = {"temperature": 0.0, "top_p": 1.0, "max_tokens": 512, "seed": 20261209, "skip_special_tokens": True}
DECODING_GPTOSS = {"temperature": 0.0, "top_p": 1.0, "max_tokens": 2048, "seed": 20261209, "skip_special_tokens": False}
DTYPE = {"G010A": "bfloat16", "G010B": "bfloat16", "G010C": "auto", "G010D": "auto", "G010E": "auto"}


def main():
    (exp, pins_p, man_p, man_gen, in_obj, in_gen, in_sha, n_items, sys_sha, out) = sys.argv[1:11]
    out = Path(out)
    assert not out.exists(), "config exists; configs are immutable"
    cfg_id = MODEL_OF[exp]
    pin = json.loads(Path(pins_p).read_text("utf-8"))["models"][cfg_id]
    man = json.loads(Path(man_p).read_text("utf-8"))
    mid, rev = pin["model_id"], pin["revision"]
    assert man["model_id"] == mid and man["revision"] == rev
    assert set(man["files"]) == set(pin["files"]), "manifest file set differs from the pin list"
    files = {}
    for name, f in sorted(man["files"].items()):
        p = pin["files"][name]
        assert f["hub_match"] is True and f["bytes"] == p["bytes"] and isinstance(f["generation"], int)
        if p["sha256"]:
            assert f["sha256"] == p["sha256"], name
        files[name] = {"object": f"models/{mid}/{rev}/{name}", "generation": f["generation"], "sha256": f["sha256"]}
    gptoss = cfg_id == "G010E"
    cfg = {"version": "SL26-RP1-STAGEC-CONFIG-V1", "bucket": "scholarlens-dev-research-sl26", "experiment": exp,
           "mode": "pilot" if exp.startswith("C-P0") else "generation", "config_id": cfg_id, "model_id": mid, "revision": rev,
           "family": "gpt-oss" if gptoss else "qwen3",
           "manifest": {"object": f"models/{mid}/{rev}/MANIFEST.json", "generation": int(man_gen)},
           "model_files": files,
           "inputs": {"items.jsonl": {"object": in_obj, "generation": int(in_gen), "sha256": in_sha}},
           "expected_items": int(n_items), "system_sha256": sys_sha, "prompt_version": "grounded-v2",
           "prompt_sha256": "ffe10a4dd6937833d098045adde09f3d964e1aa9aecd89f2d5a950b6567bd090",
           "engine": {"max_model_len": 8192, "gpu_memory_utilization": 0.90, "seed": 20261209, "dtype": DTYPE[cfg_id]},
           "template_kwargs": {"reasoning_effort": "low"} if gptoss else {"enable_thinking": False},
           "decoding": DECODING_GPTOSS if gptoss else DECODING_QWEN,
           "repeat_first_n": 10 if not exp.startswith("C-P0") else 9,
           "output_prefix": f"research-runs/GCP_RESEARCH_RP1/STAGEC-{exp}/"}
    out.write_text(json.dumps(cfg, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    print(json.dumps({"experiment": exp, "model": mid, "files": len(files), "out": str(out)}))


if __name__ == "__main__":
    main()

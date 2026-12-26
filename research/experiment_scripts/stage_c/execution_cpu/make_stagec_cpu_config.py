"""SL26-RP1-STAGEC-CPU-CONFIG-V2: per-arm config for the CPU pilot, derived from the frozen config generator.

Runs the frozen execution/scripts/make_stagec_config.py unchanged (all pin/manifest/SHA assertions included) into a
temporary file, then applies only the environment amendment V2-CPU: drop gpu_memory_utilization, keep engine
statistics on for timing, set the pilot experiment name / output prefix, and add the tokenizer pins (EQ-2) from
tokenizer_meta/stage_c_token_profile.json. decoding, template_kwargs, dtype, max_model_len, seed, model files and
inputs are carried over byte-for-byte in value.
Usage: make_stagec_cpu_config.py <arm G010A..E> <out.json>"""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SC = HERE.parents[1]  # stage_c/
EX = SC / "execution"
INPUTS = ("research-runs/inputs/stagec-inputs-pilot-synthetic-v1.jsonl", "1797436269218527",
          "28a19ebe6a1ee6cbf8b2e399f60983792e85d1a4ea12d1bf5615f4e8d2f4761a", "9")
SYSTEM_SHA = "370c0aefba8d5aee72075942d40f736234a49da38b2c2daa867e8b9f05d2efcc"
RUN = "STAGEC-C-P0-CPU-20261220"


def main():
    arm, out = sys.argv[1], Path(sys.argv[2])
    assert not out.exists(), "config exists; configs are immutable"
    gens = dict(line.split()[0::2] for line in (EX / "models/manifests/MANIFEST_GENERATIONS.txt").read_text().splitlines()
                if line.strip())
    with tempfile.TemporaryDirectory() as td:
        v1 = Path(td) / "v1.json"
        subprocess.run([sys.executable, str(EX / "scripts/make_stagec_config.py"), arm, str(EX / "models/STAGEC_MODEL_PINS.json"),
                        str(EX / f"models/manifests/{arm}.MANIFEST.json"), gens[arm], *INPUTS, SYSTEM_SHA, str(v1)], check=True)
        v1_bytes = v1.read_bytes()
    cfg = json.loads(v1_bytes)
    prof = json.loads((SC / "tokenizer_meta/stage_c_token_profile.json").read_text("utf-8"))["files_sha256"]
    fam = "gptoss/" if cfg["family"] == "gpt-oss" else "qwen3/"
    tok_files = {"tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt", "chat_template.jinja",
                 "special_tokens_map.json"}  # generation_config.json is not a tokenizer file (FP8 repos ship their own)
    tok = {k[len(fam):]: v for k, v in prof.items() if k.startswith(fam) and k[len(fam):] in tok_files}
    for name, sha in tok.items():
        assert cfg["model_files"][name]["sha256"] == sha, f"{name}: model pin differs from tokenizer profile"
    engine = {k: v for k, v in cfg["engine"].items() if k != "gpu_memory_utilization"}
    engine["disable_log_stats"] = False
    cfg.update({"version": "SL26-RP1-STAGEC-CPU-CONFIG-V2", "amendment": "SL26-RP1-STAGE-C-EXEC-AMENDMENT-V2-CPU",
                "derived_from": {"generator": "SL26-RP1-STAGEC-CONFIG-V1", "sha256": hashlib.sha256(v1_bytes).hexdigest(),
                                 "removed_engine_keys": ["gpu_memory_utilization"], "added_engine_keys": ["disable_log_stats"]},
                "experiment": f"C-P0-CPU-{arm}", "mode": "pilot-cpu", "engine": engine, "repeat_first_n": 9,
                "eq5_items": 9, "tokenizer_sha256": tok,
                "cpu_runtime": {"VLLM_CPU_KVCACHE_SPACE": "8", "VLLM_CPU_OMP_THREADS_BIND": "auto"},
                "output_prefix": f"research-runs/GCP_RESEARCH_RP1/{RUN}/{arm}/"})
    out.write_text(json.dumps(cfg, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    print(json.dumps({"arm": arm, "files": len(cfg["model_files"]), "dtype": engine["dtype"],
                      "decoding": cfg["decoding"], "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}))


if __name__ == "__main__":
    main()

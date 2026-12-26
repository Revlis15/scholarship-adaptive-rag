"""SL26-RP1-STAGEC-GEN-V1: Stage C generation harness (C-P0 pilot and G010A-E), run in the pinned vLLM image on a
Cloud Run L4 job inside the research VPC (no internet; GCS via Private Google Access).

Flow: read the config (env CONFIG_B64, SHA-256 checked by the bootstrap) -> stage every pinned model file and input
object at its exact generation into /tmp and re-verify SHA-256 (any difference stops the run before the model loads)
-> check each user message against its frozen SHA-256 -> render the chat with the model's own template (Qwen3:
enable_thinking=False; gpt-oss: reasoning_effort=low) -> one greedy pass over all items (temperature 0, top_p 1,
seed 20261209) -> a separate greedy re-generation of the first 10 items, compared byte for byte -> upload outputs
with ifGenerationMatch=0 and UPLOAD_RECEIPT.json last. Only the final channel of gpt-oss is the answer; its analysis
channel is kept for audit and never scored. Generation never sees Gold, claims, QREL or labels."""
import base64
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "SL26-RP1-STAGEC-GEN-V1"
CFG = json.loads(base64.b64decode(os.environ["CONFIG_B64"]))
EXEC = os.environ.get("CLOUD_RUN_EXECUTION", "local")
BUCKET = CFG["bucket"]
WORK = Path(os.environ.get("STAGEC_WORK", "/tmp/stagec"))
HARMONY_FINAL = re.compile(r"<\|channel\|>final<\|message\|>(.*?)(?:<\|return\|>|<\|end\|>|<\|call\|>|$)", re.S)
HARMONY_ANALYSIS = re.compile(r"<\|channel\|>analysis<\|message\|>(.*?)(?:<\|end\|>|<\|start\|>|$)", re.S)


def log(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


def token():
    req = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                                 headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def download(obj, generation, dest, expect_sha):
    """Exact-generation media download, streamed to disk, SHA-256 re-verified."""
    q = urllib.parse.urlencode({"alt": "media", "generation": str(generation)})
    url = f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/{urllib.parse.quote(obj, safe='')}?{q}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {token()}"}),
                                        timeout=300) as r, open(dest, "wb") as fh:
                h = hashlib.sha256()
                while True:
                    piece = r.read(16 * 1024 * 1024)
                    if not piece:
                        break
                    h.update(piece)
                    fh.write(piece)
            break
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(5)
    return h.hexdigest() == expect_sha, h.hexdigest()


def upload(obj, data: bytes, ctype="application/octet-stream"):
    q = urllib.parse.urlencode({"uploadType": "media", "name": obj, "ifGenerationMatch": "0"})
    req = urllib.request.Request(f"https://storage.googleapis.com/upload/storage/v1/b/{BUCKET}/o?{q}", data=data, method="POST",
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=300) as r:
        return int(json.loads(r.read())["generation"])


def stage(pins, root):
    receipt, ok = {}, True
    for name, p in sorted(pins.items()):
        good, digest = download(p["object"], p["generation"], root / name, p["sha256"])
        receipt[name] = {"object": p["object"], "generation": p["generation"], "sha256": digest, "ok": good}
        ok &= good
    return ok, receipt


class GpuSampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak_mib, self.stop = 0, False

    def run(self):
        while not self.stop:
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
                self.peak_mib = max(self.peak_mib, max(int(x) for x in out if x.strip()))
            except Exception:  # noqa: BLE001 - sampling is best effort
                pass
            time.sleep(1)


def split_harmony(raw):
    finals = HARMONY_FINAL.findall(raw)
    analysis = HARMONY_ANALYSIS.findall(raw)
    return (finals[-1].strip() if finals else None), "\n".join(a.strip() for a in analysis)


def env_record():
    rec = {"python": sys.version.split()[0], "platform": platform.platform()}
    try:
        rec["nvidia_smi"] = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                                            "--format=csv,noheader"], capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as e:  # noqa: BLE001
        rec["nvidia_smi"] = f"unavailable: {e!r}"
    import torch
    import vllm
    rec.update({"vllm": vllm.__version__, "torch": torch.__version__, "torch_cuda": torch.version.cuda,
                "cuda_available": torch.cuda.is_available(),
                "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                "capability": list(torch.cuda.get_device_capability(0)) if torch.cuda.is_available() else None,
                "image_ref": os.environ.get("IMAGE_REF")})
    return rec


def main():
    t_start = time.time()
    out_prefix = f"{CFG['output_prefix']}{EXEC}/"
    report = {"version": VERSION, "experiment": CFG["experiment"], "mode": CFG["mode"], "execution": EXEC,
              "config_sha256": os.environ.get("CONFIG_SHA256"), "steps": {}}
    files = {}

    def finish(status):
        report["status"] = status
        report["wall_seconds"] = round(time.time() - t_start, 1)
        files["run_receipt.json"] = json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True).encode()
        up = {}
        for name, data in files.items():
            up[name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                        "generation": upload(out_prefix + name, data)}
        upload(out_prefix + "UPLOAD_RECEIPT.json", json.dumps(up, indent=1, sort_keys=True).encode(), "application/json")
        log(MODE=CFG["mode"], EXPERIMENT=CFG["experiment"], STATUS=status, wall_s=report["wall_seconds"], prefix=out_prefix)
        return 0 if status == "COMPLETED" else 1

    try:
        report["environment"] = env_record()
    except Exception as e:  # noqa: BLE001
        report["steps"]["environment"] = {"status": "FAIL", "error": repr(e)[:500]}
        return finish("STOPPED_ENVIRONMENT")
    log(step="environment", **{k: report["environment"].get(k) for k in ("vllm", "torch_cuda", "device", "nvidia_smi")})

    t = time.time()
    m_ok, m_rec = stage(CFG["model_files"], WORK / "model")
    i_ok, i_rec = stage(CFG["inputs"], WORK / "inputs")
    report["steps"]["staging"] = {"status": "PASS" if m_ok and i_ok else "FAIL", "seconds": round(time.time() - t, 1),
                                  "model_files": m_rec, "inputs": i_rec,
                                  "model_bytes": sum((WORK / "model" / n).stat().st_size for n in CFG["model_files"])}
    log(step="staging", status=report["steps"]["staging"]["status"], seconds=report["steps"]["staging"]["seconds"])
    if not (m_ok and i_ok):
        return finish("STOPPED_STAGING_DIGEST")

    items = [json.loads(x) for x in (WORK / "inputs" / "items.jsonl").read_text("utf-8").splitlines() if x.strip()]
    bad = [it["item_key"] for it in items
           if hashlib.sha256(it["user"].encode("utf-8")).hexdigest() != it["user_message_sha256"]
           or hashlib.sha256(it["system"].encode("utf-8")).hexdigest() != CFG["system_sha256"]]
    report["steps"]["inputs"] = {"status": "PASS" if not bad and len(items) == CFG["expected_items"] else "FAIL",
                                 "items": len(items), "sha_mismatch": bad}
    if report["steps"]["inputs"]["status"] != "PASS":
        return finish("STOPPED_INPUT_CHECK")

    from vllm import LLM, SamplingParams
    sampler = GpuSampler()
    sampler.start()
    t = time.time()
    try:
        llm = LLM(model=str(WORK / "model"), tokenizer=str(WORK / "model"), **CFG["engine"])
    except Exception as e:  # noqa: BLE001 - incompatibility is a result, not a retry trigger
        report["steps"]["model_load"] = {"status": "FAIL", "seconds": round(time.time() - t, 1), "error": repr(e)[-1500:]}
        sampler.stop = True
        return finish("STOPPED_MODEL_LOAD")
    report["steps"]["model_load"] = {"status": "PASS", "seconds": round(time.time() - t, 1),
                                     "gpu_peak_mib_after_load": sampler.peak_mib}
    log(step="model_load", seconds=report["steps"]["model_load"]["seconds"])

    tok = llm.get_tokenizer()
    prompts = []
    for it in items:
        msgs = [{"role": "system", "content": it["system"]}, {"role": "user", "content": it["user"]}]
        prompts.append(tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, **CFG["template_kwargs"]))
    d = CFG["decoding"]
    sp = SamplingParams(temperature=d["temperature"], top_p=d["top_p"], max_tokens=d["max_tokens"], seed=d["seed"],
                        skip_special_tokens=d["skip_special_tokens"])

    t = time.time()
    outs = llm.generate(prompts, sp, use_tqdm=False)
    gen_s = max(time.time() - t, 1e-6)
    rows = []
    for it, pr, o in zip(items, prompts, outs):
        c = o.outputs[0]
        raw = c.text
        row = {"item_key": it["item_key"], "experiment": CFG["experiment"], "prompt_sha256": hashlib.sha256(pr.encode("utf-8")).hexdigest(),
               "user_message_sha256": it["user_message_sha256"], "prompt_tokens": len(o.prompt_token_ids),
               "output_tokens": len(c.token_ids), "finish_reason": c.finish_reason, "raw_text": raw}
        if CFG["family"] == "gpt-oss":
            final, analysis = split_harmony(raw)
            row.update({"answer_text": final if final is not None else "", "final_channel_found": final is not None,
                        "reasoning_text": analysis, "reasoning_tokens": len(tok.encode(analysis, add_special_tokens=False)) if analysis else 0})
        else:
            row["answer_text"] = raw
        rows.append(row)
    report["steps"]["generation"] = {"status": "PASS", "seconds": round(gen_s, 2), "items": len(rows),
                                     "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
                                     "output_tokens": sum(r["output_tokens"] for r in rows),
                                     "finish_reasons": {k: sum(r["finish_reason"] == k for r in rows) for k in {r["finish_reason"] for r in rows}},
                                     "mean_seconds_per_item_batched": round(gen_s / max(1, len(rows)), 3),
                                     "output_tokens_per_second": round(sum(r["output_tokens"] for r in rows) / gen_s, 1)}
    log(step="generation", **{k: report["steps"]["generation"][k] for k in ("seconds", "output_tokens", "finish_reasons")})

    k = CFG["repeat_first_n"]
    t = time.time()
    rep = llm.generate(prompts[:k], sp, use_tqdm=False)
    same = [o.outputs[0].text == rows[i]["raw_text"] for i, o in enumerate(rep)]
    report["steps"]["greedy_repeat"] = {"n": k, "identical": sum(same), "rate": sum(same) / k if k else None,
                                        "differing_items": [rows[i]["item_key"] for i, s in enumerate(same) if not s],
                                        "seconds": round(time.time() - t, 2),
                                        "note": "<100% is a batch-nondeterminism limitation, never a rerun reason"}
    repeat_rows = [{"item_key": rows[i]["item_key"], "raw_text": o.outputs[0].text, "identical": same[i]} for i, o in enumerate(rep)]
    sampler.stop = True
    report["gpu"] = {"peak_memory_used_mib_nvidia_smi": sampler.peak_mib,
                     "gpu_memory_utilization_setting": CFG["engine"].get("gpu_memory_utilization"),
                     "note": "vLLM pre-allocates the KV cache, so the peak reflects the utilization setting, not the model's need"}
    files["generations.jsonl"] = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8")
    files["greedy_repeat.jsonl"] = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in repeat_rows).encode("utf-8")
    files["rendered_prompts.jsonl"] = "".join(json.dumps({"item_key": it["item_key"], "prompt": p}, ensure_ascii=False) + "\n"
                                              for it, p in zip(items, prompts)).encode("utf-8")
    return finish("COMPLETED")


if __name__ == "__main__":
    sys.exit(main())

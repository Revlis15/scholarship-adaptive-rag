"""SL26-RP1-STAGEC-EQ5-REF-V1: EQ-5 numerical reference for the CPU pilot (synthetic items only).

Loads the same staged checkpoint with Hugging Face transformers (eager, CPU) in a fresh process after vLLM has exited,
teacher-forces prompt+generated tokens recorded by stagec_gen_cpu.py, and compares per position with the vLLM
prompt_logprobs (eq5_vllm.jsonl): top-1 agreement and |delta log p| of the generated token. Thresholds (amendment
V2-CPU EQ-5): top-1 agreement >= 0.99, median |delta| <= 0.02, p99 |delta| <= 0.2. If transformers cannot load the
checkpoint on CPU in its stored format, a dequantizing load is attempted and recorded; if that also fails the result is
REFERENCE_NOT_FEASIBLE. Nothing here changes generation outputs."""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

VERSION = "SL26-RP1-STAGEC-EQ5-REF-V2"  # V2: manual block-FP8 / MXFP4 dequant reference (no accelerate in image)
TH = {"top1_agreement_min": 0.99, "median_abs_delta_max": 0.02, "p99_abs_delta_max": 0.2}


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


FP4_E2M1 = [0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, -0.0, -0.5, -1.0, -1.5, -2.0, -3.0, -4.0, -6.0]


def manual_reference(model_dir, torch):
    """Independent BF16 reference of the stored checkpoint without transformers quantizers: build the model on the meta
    device, allocate it empty, then copy every checkpoint tensor in, dequantizing on the way:
      block FP8 (e4m3, weight_scale_inv per [128,128] block): w = fp8.float() * scale (block-broadcast) -> bf16
      MXFP4 (gpt-oss *_blocks uint8 nibbles low-first, *_scales e8m0): w = e2m1_lut[nibble] * 2**(scale-127),
      laid out [E, rows, cols] then transposed to the transformers expert layout.
    Rotary modules are rebuilt (their buffers are not in the checkpoint); every model parameter must be assigned."""
    from safetensors import safe_open
    from transformers import AutoConfig, AutoModelForCausalLM
    cfg = AutoConfig.from_pretrained(str(model_dir))
    q = getattr(cfg, "quantization_config", None) or {}
    q = q if isinstance(q, dict) else q.to_dict()
    if hasattr(cfg, "quantization_config"):
        del cfg.quantization_config
    with torch.device("meta"):
        try:
            model = AutoModelForCausalLM.from_config(cfg, dtype=torch.bfloat16)
        except TypeError:
            model = AutoModelForCausalLM.from_config(cfg, torch_dtype=torch.bfloat16)
    model = model.to_empty(device="cpu").to(torch.bfloat16)
    params = dict(model.named_parameters())
    idx = {}
    for f in sorted(model_dir.glob("*.safetensors")):
        with safe_open(str(f), framework="pt") as fh:
            for k in fh.keys():
                idx[k] = f

    def get(k):
        with safe_open(str(idx[k]), framework="pt") as fh:
            return fh.get_tensor(k)

    lut = torch.tensor(FP4_E2M1, dtype=torch.float32)
    block = q.get("weight_block_size") or [128, 128]
    assigned, unused, kinds = set(), [], {"fp8_block_dequant": 0, "mxfp4_dequant": 0, "copied": 0}
    for k in sorted(idx):
        if k.endswith("_scale_inv") or k.endswith("_scales"):
            continue
        if k.endswith("_blocks"):
            base = k[: -len("_blocks")]
            blocks, scales = get(k).to(torch.uint8), get(base + "_scales").to(torch.int32) - 127
            *pre, g, b = blocks.shape
            out = torch.empty(*pre, g, b * 2, dtype=torch.float32)
            out[..., 0::2] = lut[(blocks & 0x0F).long()]
            out[..., 1::2] = lut[(blocks >> 4).long()]
            out = torch.ldexp(out, scales.unsqueeze(-1).to(torch.float32)).reshape(*pre, g * b * 2)
            t, name, kinds["mxfp4_dequant"] = out.transpose(1, 2).contiguous(), base, kinds["mxfp4_dequant"] + 1
        elif k + "_scale_inv" in idx:
            w, sc = get(k).to(torch.float32), get(k + "_scale_inv").to(torch.float32)
            sc = sc.repeat_interleave(block[0], 0)[: w.shape[0]].repeat_interleave(block[1], 1)[:, : w.shape[1]]
            t, name, kinds["fp8_block_dequant"] = w * sc, k, kinds["fp8_block_dequant"] + 1
        else:
            t, name, kinds["copied"] = get(k), k, kinds["copied"] + 1
        if name not in params:
            unused.append(name)
            continue
        if tuple(params[name].shape) != tuple(t.shape):
            raise RuntimeError(f"shape mismatch {name}: model {tuple(params[name].shape)} vs checkpoint {tuple(t.shape)}")
        with torch.no_grad():
            params[name].copy_(t.to(params[name].dtype))
        assigned.add(name)
    if getattr(cfg, "tie_word_embeddings", False) and "lm_head.weight" in params and "lm_head.weight" not in assigned:
        model.tie_weights()
        assigned.add("lm_head.weight")
    missing = sorted(set(params) - assigned)
    if missing:
        raise RuntimeError(f"parameters not assigned from checkpoint: {missing[:10]} (+{max(0, len(missing) - 10)})")
    rebuilt = []
    for mname, mod in list(model.named_modules()):
        if type(mod).__name__.endswith("RotaryEmbedding"):
            parent = model.get_submodule(mname.rsplit(".", 1)[0]) if "." in mname else model
            setattr(parent, mname.rsplit(".", 1)[-1], type(mod)(config=cfg))
            rebuilt.append(mname)
    return model, {"quantization_config": q, "tensors": kinds, "unused_checkpoint_tensors": unused[:20],
                   "rotary_rebuilt": rebuilt, "params_assigned": len(assigned)}


def main():
    raw = Path(os.environ["CONFIG_PATH"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == os.environ["CONFIG_SHA256"], "config SHA-256 mismatch"
    cfg = json.loads(raw)
    model_dir = Path(os.environ["STAGEC_WORK"]) / "model"
    run_dir = Path(os.environ["RUN_DIR"])
    rep = {"version": VERSION, "experiment": cfg["experiment"], "thresholds": TH}
    t0 = time.time()
    vl = [json.loads(x) for x in (run_dir / "eq5_vllm.jsonl").read_text("utf-8").splitlines() if x.strip()]
    rows = {p.stem: json.loads(p.read_text("utf-8")) for p in (run_dir / "main" / "items").glob("*.json")}

    import torch
    from transformers import AutoModelForCausalLM
    import transformers
    torch.set_num_threads(os.cpu_count() or 8)
    rep["env"] = {"torch": torch.__version__, "transformers": transformers.__version__, "threads": torch.get_num_threads()}
    dtype = torch.bfloat16
    load_mode, model = "stored_format", None
    try:
        model = AutoModelForCausalLM.from_pretrained(str(model_dir), torch_dtype=dtype, low_cpu_mem_usage=True)
    except Exception as e:  # noqa: BLE001
        rep["load_error_stored_format"] = repr(e)[-1200:]
        try:
            q = json.loads((model_dir / "config.json").read_text("utf-8")).get("quantization_config") or {}
            kw = {}
            if q.get("quant_method") == "fp8":
                from transformers import FineGrainedFP8Config
                kw["quantization_config"] = FineGrainedFP8Config(dequantize=True)
            elif q.get("quant_method") == "mxfp4":
                from transformers import Mxfp4Config
                kw["quantization_config"] = Mxfp4Config(dequantize=True)
            model = AutoModelForCausalLM.from_pretrained(str(model_dir), torch_dtype=dtype, low_cpu_mem_usage=True, **kw)
            load_mode = "dequantized_to_bf16"
        except Exception as e2:  # noqa: BLE001
            rep["load_error_dequantized"] = repr(e2)[-1200:]
    if model is None:
        try:
            model, rep["manual_load"] = manual_reference(model_dir, torch)
            load_mode = "manual_dequant_to_bf16"
        except Exception as e3:  # noqa: BLE001
            rep["load_error_manual"] = repr(e3)[-1500:]
    if model is None:
        rep.update(status="REFERENCE_NOT_FEASIBLE", seconds=round(time.time() - t0, 1))
        return write(run_dir, cfg, rep)
    model.eval()
    dts = {}
    for _, p in model.named_parameters():
        dts[str(p.dtype)] = dts.get(str(p.dtype), 0) + 1
    rep.update(load_mode=load_mode, load_seconds=round(time.time() - t0, 1), hf_param_dtypes=dts)

    deltas, agree, total, greedy_match, per_item = [], 0, 0, 0, []
    for v in vl:
        r = rows[v["item_key"]]
        ids = r["prompt_token_ids"] + r["output_token_ids"]
        t = time.time()
        with torch.inference_mode():
            logits = model(torch.tensor([ids])).logits[0]
        start = v["prompt_len"]
        lp = torch.log_softmax(logits[start - 1:len(ids) - 1].float(), dim=-1)
        item_d, item_agree = [], 0
        for k, (tok, v_act, v_top, _v_top_lp) in enumerate(v["positions"]):
            h_act = float(lp[k, tok])
            h_top = int(torch.argmax(lp[k]))
            if v_act is not None:
                item_d.append(abs(h_act - v_act))
            item_agree += int(h_top == v_top)
            greedy_match += int(h_top == tok)
        deltas += item_d
        agree += item_agree
        total += len(v["positions"])
        per_item.append({"item_key": v["item_key"], "positions": len(v["positions"]), "top1_agree": item_agree,
                         "max_abs_delta": max(item_d) if item_d else None, "seconds": round(time.time() - t, 1)})
    m = {"positions": total, "top1_agreement": agree / total if total else None,
         "hf_argmax_equals_generated_token": greedy_match / total if total else None,
         "median_abs_delta": pct(deltas, 0.5), "p99_abs_delta": pct(deltas, 0.99), "max_abs_delta": max(deltas) if deltas else None}
    ok = (m["top1_agreement"] is not None and m["top1_agreement"] >= TH["top1_agreement_min"]
          and m["median_abs_delta"] <= TH["median_abs_delta_max"] and m["p99_abs_delta"] <= TH["p99_abs_delta_max"])
    rep.update(metrics=m, per_item=per_item, status="PASS" if ok else "FAIL", seconds=round(time.time() - t0, 1))
    return write(run_dir, cfg, rep)


def write(run_dir, cfg, rep):
    data = json.dumps(rep, indent=1, sort_keys=True).encode()
    (run_dir / "eq5_ref_report.json").write_bytes(data)
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        os.environ.setdefault("RUN_DIR", str(run_dir))
        from stagec_gen_cpu import upload
        upload(cfg["bucket"], f"{cfg['output_prefix']}eq5/eq5_ref_report.{int(time.time())}.json", data)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"upload_error": repr(e)}), flush=True)
    print(json.dumps({"EQ5_REF": rep.get("status"), "metrics": rep.get("metrics")}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

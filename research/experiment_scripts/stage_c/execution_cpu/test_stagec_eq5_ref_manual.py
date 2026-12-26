import sys, json, tempfile, importlib
from pathlib import Path
import torch
from safetensors.torch import save_file
sys.path.insert(0, sys.argv[1])
R = importlib.import_module("stagec_eq5_ref")
from transformers import Qwen3Config, Qwen3ForCausalLM, GptOssConfig, GptOssForCausalLM
torch.manual_seed(0)

def fp8_case(d):
    cfg = Qwen3Config(vocab_size=512, hidden_size=256, intermediate_size=384, num_hidden_layers=2, num_attention_heads=4,
                      num_key_value_heads=2, head_dim=64, tie_word_embeddings=False)
    m = Qwen3ForCausalLM(cfg).to(torch.bfloat16)
    sd, expect = {}, {}
    for k, v in m.state_dict().items():
        if v.dim() == 2 and ".layers." in k and k.endswith(".weight"):
            w = v.float(); N, K = w.shape
            sc = torch.zeros((N + 127) // 128, (K + 127) // 128)
            q = torch.empty_like(w)
            for i in range(sc.shape[0]):
                for j in range(sc.shape[1]):
                    blk = w[i*128:(i+1)*128, j*128:(j+1)*128]
                    sc[i, j] = blk.abs().max() / 448.0
                    q[i*128:(i+1)*128, j*128:(j+1)*128] = blk / sc[i, j]
            f8 = q.to(torch.float8_e4m3fn)
            sd[k], sd[k + "_scale_inv"] = f8, sc
            s_full = sc.repeat_interleave(128, 0)[:N].repeat_interleave(128, 1)[:, :K]
            expect[k] = (f8.float() * s_full).to(torch.bfloat16)
        else:
            sd[k] = v.contiguous(); expect[k] = v
    cfgd = cfg.to_dict(); cfgd["quantization_config"] = {"quant_method": "fp8", "fmt": "e4m3", "activation_scheme": "dynamic", "weight_block_size": [128, 128]}
    (d / "config.json").write_text(json.dumps(cfgd)); save_file(sd, str(d / "model.safetensors"))
    model, info = R.manual_reference(d, torch)
    bad = [k for k, p in model.named_parameters() if not torch.equal(p.data, expect[k].to(p.dtype))]
    out = model(torch.tensor([[1, 2, 3, 4, 5]])).logits
    return {"info": info["tensors"], "rotary": info["rotary_rebuilt"], "mismatch": bad, "finite": bool(torch.isfinite(out).all())}

def mxfp4_case(d):
    cfg = GptOssConfig(vocab_size=512, hidden_size=64, intermediate_size=64, num_hidden_layers=2, num_attention_heads=4,
                       num_key_value_heads=2, head_dim=16, num_local_experts=4, num_experts_per_tok=2, tie_word_embeddings=False,
                       layer_types=["sliding_attention", "full_attention"])
    m = GptOssForCausalLM(cfg).to(torch.bfloat16)
    sd, expect = {}, {}
    lut = torch.tensor(R.FP4_E2M1)
    for k, v in m.state_dict().items():
        if k.endswith("experts.gate_up_proj") or k.endswith("experts.down_proj"):
            E, A, Bdim = v.shape            # HF layout [E, in, out]; checkpoint packs [E, out, in/32, 16]
            rows, cols = Bdim, A
            blocks = torch.randint(0, 256, (E, rows, cols // 32, 16), dtype=torch.uint8)
            scales = torch.randint(120, 130, (E, rows, cols // 32), dtype=torch.uint8)
            vals = torch.empty(E, rows, cols // 32, 32)
            vals[..., 0::2] = lut[(blocks & 0xF).long()]; vals[..., 1::2] = lut[(blocks >> 4).long()]
            vals = vals * (2.0 ** (scales.float() - 127)).unsqueeze(-1)
            expect[k] = vals.reshape(E, rows, cols).transpose(1, 2).to(torch.bfloat16)
            sd[k + "_blocks"], sd[k + "_scales"] = blocks, scales
        else:
            sd[k] = v.contiguous(); expect[k] = v
    cfgd = cfg.to_dict(); cfgd["quantization_config"] = {"quant_method": "mxfp4"}
    (d / "config.json").write_text(json.dumps(cfgd)); save_file(sd, str(d / "model.safetensors"))
    model, info = R.manual_reference(d, torch)
    bad = [k for k, p in model.named_parameters() if not torch.equal(p.data, expect[k].to(p.dtype))]
    out = model(torch.tensor([[1, 2, 3, 4, 5]])).logits
    return {"info": info["tensors"], "rotary": info["rotary_rebuilt"], "mismatch": bad, "finite": bool(torch.isfinite(out).all())}

for name, fn in (("fp8_block", fp8_case), ("mxfp4", mxfp4_case)):
    with tempfile.TemporaryDirectory() as td:
        print(name, json.dumps(fn(Path(td))))

"""SL26-RP1-STAGEC-TOKENS-V1: prompt token workload of the fixed-context bundle under each generator's real tokenizer
and chat template (tokenizer/template files only, pinned revisions; no weights). Also chunk-level token lengths of
E004M and TOK512 under the generator tokenizer, needed for the Stage D equal-token-budget design. Writes counts only.

Usage: stage_c_token_profile.py --bundle <bundle.jsonl> --qwen3 <dir> --gptoss <dir> --e004m <chunks> --tok512 <chunks>
       --out <json>"""
import argparse
import hashlib
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_c_prompt as GP  # noqa: E402
from transformers import AutoTokenizer  # noqa: E402

ap = argparse.ArgumentParser()
for k in ("bundle", "qwen3", "gptoss", "e004m", "tok512", "out"):
    ap.add_argument(f"--{k}", type=Path, required=True)
a = ap.parse_args()


def jl(p):
    return [json.loads(x) for x in p.read_text("utf-8").split("\n") if x.strip()]


def stats(v):
    v = sorted(v)
    q = lambda f: v[min(len(v) - 1, int(round(f * (len(v) - 1))))]  # noqa: E731
    return {"n": len(v), "min": v[0], "mean": round(st.mean(v), 1), "p50": q(.5), "p95": q(.95), "max": v[-1],
            "sum": sum(v)}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


rows = jl(a.bundle)
toks = {"qwen3": AutoTokenizer.from_pretrained(str(a.qwen3), local_files_only=True, trust_remote_code=False),
        "gpt_oss": AutoTokenizer.from_pretrained(str(a.gptoss), local_files_only=True, trust_remote_code=False)}
gptoss_template = (a.gptoss / "chat_template.jinja").read_text("utf-8")
rep = {"version": "SL26-RP1-STAGEC-TOKENS-V1", "prompt_sha256": GP.PROMPT_SHA256,
       "files_sha256": {f"{d.name}/{f.name}": sha(f) for d in (a.qwen3, a.gptoss) for f in sorted(d.iterdir())},
       "bundle_sha256": sha(a.bundle), "families": {}}
for fam, tok in toks.items():
    n_prompt, n_ctx = [], []
    for r in rows:
        msgs = [{"role": "system", "content": GP.SYSTEM_PROMPT},
                {"role": "user", "content": GP.render_user(r["question"], r["passages"])}]
        if fam == "qwen3":
            ids = tok.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, enable_thinking=False)
            text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            assert "<think>\n\n</think>" in text, "Qwen3 non-thinking template did not insert the empty think block"
        else:
            ids = tok.apply_chat_template(msgs, chat_template=gptoss_template, tokenize=True, add_generation_prompt=True,
                                          reasoning_effort="low")
            text = tok.apply_chat_template(msgs, chat_template=gptoss_template, tokenize=False,
                                           add_generation_prompt=True, reasoning_effort="low")
            assert "Reasoning: low" in text and "<|start|>developer" in text, "harmony template did not render as expected"
        if not isinstance(ids, list):  # transformers 5 returns a BatchEncoding
            ids = ids["input_ids"]
        assert ids and isinstance(ids[0], int), "unexpected apply_chat_template output"
        n_prompt.append(len(ids))
        n_ctx.append(sum(len(tok(p["text"], add_special_tokens=False)["input_ids"]) for p in r["passages"]))
    chunk_len = {}
    for name, path in (("E004M", a.e004m), ("TOK512", a.tok512)):
        chunk_len[name] = stats([len(tok(c["text"], add_special_tokens=False)["input_ids"]) for c in jl(path)])
    rep["families"][fam] = {"rendered_prompt_tokens": stats(n_prompt), "context_passage_tokens_top5": stats(n_ctx),
                            "system_prompt_tokens": len(tok(GP.SYSTEM_PROMPT, add_special_tokens=False)["input_ids"]),
                            "chunk_tokens": chunk_len}
a.out.write_text(json.dumps(rep, indent=1), encoding="utf-8")
print(json.dumps({f: {k: d[k] for k in ("rendered_prompt_tokens", "context_passage_tokens_top5",
                                           "system_prompt_tokens")} for f, d in rep["families"].items()}, indent=1))
print(json.dumps({f: d["chunk_tokens"] for f, d in rep["families"].items()}))

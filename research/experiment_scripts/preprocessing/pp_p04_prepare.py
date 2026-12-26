"""SL26-RP1-PP-P04-PREP-V1: inputs and workload for P04 (LLM-generated chunk context), no model call.

For every E004M chunk, the contextualizer sees only its own frozen document (whole document when it fits the
document budget, otherwise a contiguous window of E004M windows centred on the chunk) and the chunk text. No Gold,
QREL, questions or labels. The generated context is stored as RETRIEVAL_CONTEXT_GENERATED, never as evidence; the
embedder input becomes "<context>\n\n<E004M chunk text>". Contextualizer = the Stage C baseline generator (Qwen3-8B
BF16 @b968826d on GCP L4 vLLM, greedy, thinking off), so all inference of the studied RAG system stays on GCP.

Usage: python -I pp_p04_prepare.py <qwen3_tokenizer_dir> <out_dir>
"""
from __future__ import annotations

import glob
import hashlib
import json
import statistics
import sys
from pathlib import Path

PH = Path(r"D:\VSC\Đồ án 2026\SCHOLARLENS_CODEX_HANDOFF_20261123\local_execution_20261123\phase11_research_initialization")
DOCS = PH.parent / "dataset_final_acceptance" / "frozen_evaluation" / "SL26-HISTORICAL-EVAL-FROZEN-V1" / "research_corpus" / "documents"
CHUNKS = PH / "research_profile_20261215" / "stage_c" / "inputs" / "e004m_chunks.jsonl"
DOC_BUDGET = 6000      # Qwen3 tokens of document context (max_model_len 8192 leaves room for chunk + prompt + output)
MAX_OUTPUT = 96        # generated context tokens (1-2 sentences)
SYSTEM = ("Bạn hỗ trợ lập chỉ mục tìm kiếm cho tài liệu học bổng. Chỉ dùng thông tin có trong tài liệu được cung cấp; "
          "không thêm số liệu, điều kiện, thời hạn hay tên chương trình không có trong tài liệu.")
USER = ("<document>\n{document}\n</document>\n\nĐoạn cần đặt vào ngữ cảnh:\n<chunk>\n{chunk}\n</chunk>\n\n"
        "Viết một hoặc hai câu ngắn (tối đa 60 từ) cho biết đoạn trên thuộc tài liệu, chương trình học bổng và năm hoặc "
        "kỳ tuyển nào, và đoạn đó nói về phần nội dung nào của tài liệu. Chỉ trả lời câu ngữ cảnh, không giải thích.")
DECODING = {"temperature": 0.0, "top_p": 1.0, "seed": 20261209, "max_tokens": MAX_OUTPUT, "enable_thinking": False,
            "model": "Qwen/Qwen3-8B@b968826d", "engine": "vLLM offline, BF16, GCP L4, prefix caching on"}


def main(tok_dir: Path, out_dir: Path) -> None:
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(str(tok_dir), local_files_only=True)
    chunks = [json.loads(l) for l in CHUNKS.read_text(encoding="utf-8").splitlines() if l.strip()]
    docs = {}
    for p in sorted(glob.glob(str(DOCS / "*.json"))):
        d = json.load(open(p, encoding="utf-8"))
        docs[d["source_id"]] = "\n".join(b["text"].strip() for b in d["blocks"] if b["text"].strip())
    by_doc = {}
    for c in chunks:
        by_doc.setdefault(c["document_id"], []).append(c)
    n = lambda t: len(tok(t, add_special_tokens=False)["input_ids"])  # noqa: E731
    rows, prompt_toks, unique_prefix, windowed = [], [], 0, 0
    prefixes = set()
    for sid, cs in by_doc.items():
        full = docs[sid]
        full_n = n(full)
        for c in cs:
            if full_n <= DOC_BUDGET:
                ctx = full
            else:  # contiguous E004M windows around the chunk until the budget is reached
                windowed += 1
                lo = hi = c["ordinal"]
                while True:
                    grow = False
                    for cand in ((lo - 1, hi), (lo, hi + 1)):
                        a, b = cand
                        if a < 0 or b >= len(cs):
                            continue
                        if n(full[a * 1200:(b + 1) * 1200]) <= DOC_BUDGET:
                            lo, hi, grow = a, b, True
                    if not grow:
                        break
                ctx = full[lo * 1200:(hi + 1) * 1200]
            msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER.format(document=ctx, chunk=c["text"])}]
            rendered = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
            k = n(rendered)
            prompt_toks.append(k)
            h = hashlib.sha256(ctx.encode()).hexdigest()
            if h not in prefixes:
                prefixes.add(h)
                unique_prefix += n(ctx)
            rows.append({"chunk_id": c["chunk_id"], "document_id": sid, "ordinal": c["ordinal"], "context_window_sha256": h,
                         "messages": msgs, "rendered_prompt_tokens": k})
    out_dir.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (out_dir / "P04.inputs.jsonl").write_text(body, encoding="utf-8")
    spec = {"spec_id": "SL26-RP1-PP-P04-PREP-V1", "system": SYSTEM, "user_template": USER, "decoding": DECODING,
            "doc_budget_tokens": DOC_BUDGET, "inputs_sha256": hashlib.sha256(body.encode()).hexdigest(),
            "inputs_rows": len(rows), "forbidden_inputs": ["Gold", "QREL", "questions", "answers", "labels"],
            "output_role": "RETRIEVAL_CONTEXT_GENERATED (not evidence, never cited)",
            "embed_text": "<generated context>\\n\\n<E004M chunk text>",
            "acceptance_checks": ["non-empty, <= 96 tokens", "every number/date in the context appears in the source document",
                                  "no programme name absent from the document", "repeat 20 chunks: identical output (greedy)"],
            "workload": {"calls": len(rows), "prompt_tokens_total": sum(prompt_toks),
                         "prompt_tokens_mean": round(statistics.mean(prompt_toks), 1), "prompt_tokens_max": max(prompt_toks),
                         "unique_document_prefix_tokens": unique_prefix, "chunks_with_windowed_document": windowed,
                         "output_tokens_cap_total": len(rows) * MAX_OUTPUT}}
    (out_dir / "P04_PREP_SPEC.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(spec["workload"]))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))

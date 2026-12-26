"""Stage F packet checks, independent judge = Luna, on top of the frozen Stage C audit module (read-only). Import after chdir to stage_c/evaluation."""
import json, re, sys
from pathlib import Path
D = Path(__file__).resolve().parents[1]; ROOT = D.parent/"stage_c/evaluation"; E = D/"evaluation"
sys.path.insert(0, str(ROOT))
import audit as A
main, repeat = (sorted((E/"packets").glob(f"{k}_packet_*.jsonl")) for k in ("main", "repeat"))
DANGER = re.compile(r"(?i)G010[A-E]|G02[1-4]|E00[0-4][LMQR]?|BM25|qwen|alibaba|openai|gpt[-_ ]?oss|chatgpt|anthropic|claude|BF16|W8A16|MXFP4|H26Q-|RC1Q-|J000|SL26-|TOK512|E004M|rerank|api[_-]?key|sk-proj-|gs://")
def check():
    m = A.read(E/"PACKETS_MANIFEST.json"); assert set(m["packets"]) == {p.name for p in main+repeat} and m["mapping_sha256"] == A.sha(E/"TREATMENT_MAPPING_SEALED.jsonl")
    for p in main+repeat:
        assert A.sha(p) == m["packets"][p.name]["sha256"] and not DANGER.search(p.read_text("utf8")), p.name
        for x in A.rows(p):
            assert set(x) == set("answer gold_expected_behaviour gold_required_claims item_id passages question".split()) and re.fullmatch("SCJ-[0-9a-f]{10}", x["item_id"])
            assert set(x["answer"]) == {"answer", "citations", "insufficient"} and [q["label"] for q in x["passages"]] == [f"E{i}" for i in range(1, len(x["passages"])+1)] and len(x["passages"]) <= 5
            assert all(set(q) == {"label", "text"} for q in x["passages"]) and all(set(q) == {"claim", "index"} for q in x["gold_required_claims"])
    a, b = ([x["item_id"] for p in ps for x in A.rows(p)] for ps in (main, repeat))
    assert len(set(a)) == len(a) == m["main"] and len(set(b)) == len(b) == m["repeat"]
    assert A.sha(A.prompt) == "44b77007d548508b4ee51070f71578db33db9b685cae488a99bebb26c35a0edd" and A.sha(A.schema) == "94952a7f6fe2662e3fcfe64b03bbc57ccd2aa9645d5ff98afd56e213a1f8cc2c"
    return m
def seal(folder, provider, create=False):
    """Frozen validity rules of sol/seal.py for the Stage F packets. Rationale > 60 words is counted, never edited or rejected."""
    import stagec_judge_schema as V
    conf = {"claude": ("claude-sonnet-5-5", "medium"), "codex": ("gpt-6-luna", "medium")}[provider]; m = check(); data, files, seen, notes = {}, {}, set(), 0
    for p in main+repeat:
        o, rf = folder/(p.stem+".judgments.jsonl"), folder/(p.stem+".receipt.json"); r = A.read(rf); xs, ys = A.rows(p), A.rows(o)
        assert (r["model"], r["reasoning"]) == conf and r["provider"] == provider and r["cli_version"] and r["technical_error"] is None and r["run_id"] == p.stem
        assert r["packet_sha256"] == A.sha(p) and r["output_sha256"] == A.sha(o) and r["prompt_sha256"] == A.sha(A.prompt) and r["schema_sha256"] == A.sha(A.schema) and r["count"] == len(xs) == len(ys)
        assert len(r["contexts"]) == (1 if provider == "claude" else len(xs)) and all(re.fullmatch("[0-9a-f]{64}", c) and c not in seen for c in r["contexts"]); seen |= set(r["contexts"])
        for x, y in zip(xs, ys, strict=True):
            assert not V.check(y) and y["item_id"] == x["item_id"] and sorted(c["index"] for c in y["required_claims"]) == list(range(1, len(x["gold_required_claims"])+1))
            notes += len(y["rationale"].split()) > 60; data["repeat" if p in repeat else "main", y["item_id"]] = y
        files |= {f.name: A.sha(f) for f in (o, rf)}
    assert len(data) == m["main"]+m["repeat"]; s = folder/"SEALED_SHA256SUMS.txt"; body = "".join(files[k]+"  "+k+"\n" for k in sorted(files)).encode()
    if create: s.open("xb").write(body)
    assert s.read_bytes() == body, "seal mismatch"
    return data, A.sha(s), notes

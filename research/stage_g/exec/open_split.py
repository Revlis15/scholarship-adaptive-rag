"""Opens ONE split, label-free: only question id and question text leave the Golden file. Prints counts and a hash, never content. Final Test is refused by this version."""
import hashlib, json, sys
from pathlib import Path
X = Path(__file__).resolve().parent; G = X.parent; R = G.parent
def rows(split):
    p = next(q/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended/GOLDEN_CORE.jsonl" for q in X.parents if (q/"dataset_final_acceptance").exists()); assert hashlib.sha256(p.read_bytes()).hexdigest() == "e4f4c52dd98d89c6005aaa32b70c532c67993795a05cef82f744ac84bfd37ef9"
    return sorted((dict(qid=r["question_id"], question=r["question"]) for l in p.read_text("utf8").split("\n") if l.strip() and (r := json.loads(l))["frozen_split"] == split), key=lambda r: r["qid"])
if __name__ == "__main__":
    if sys.argv[1:] != ["VALIDATION"]: raise SystemExit("only VALIDATION is approved")
    for l in (G/"SHA256SUMS_G_PREOPEN_FREEZE.txt").read_text("utf8").splitlines(): h, n = l.split("  ", 1); assert hashlib.sha256((G/n).read_bytes()).hexdigest() == h, n
    assert json.loads((G/"DEV_POLICY_PARITY.json").read_text("utf8"))["status"] == "PASS"
    v = rows("VALIDATION"); assert len(v) == 30 == len({x["qid"] for x in v}); (X/"upload").mkdir(exist_ok=True); p = X/"upload/stagec-stage-g-v001-queries-v1.jsonl"; p.open("xb").write("".join(json.dumps(x, ensure_ascii=False)+"\n" for x in v).encode()); print("opened VALIDATION", len(v), hashlib.sha256(p.read_bytes()).hexdigest())

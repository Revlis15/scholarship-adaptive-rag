"""Synthetic parity: GCP (B2 digest) rankings vs local docker rehearsal (same image build, same synthetic inputs).
Compares per query the top-10 chunk IDs (order) and the max absolute score difference. Diagnostic only, not a result metric.
usage: python b2_parity.py <exp>=<gcp run short id> ...   writes evidence/b2/gcp/parity_gcp_vs_local.json"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def rows(p):
    return {r["qid"]: r for r in map(json.loads, p.read_text("utf-8").splitlines())}


def top(r):
    return [(c.get("chunk_id"), c.get("cosine", c.get("score"))) for c in r["chunk_top10"]]


def main():
    out = {}
    for arg in sys.argv[1:]:
        eid, short = arg.split("=")
        g = rows(HERE / "evidence/b2/gcp/runs" / short / "rankings.jsonl")
        loc = rows(HERE / "evidence/b2/local_rehearsal" / eid / "rankings.jsonl")
        assert set(g) == set(loc)
        same, dmax = 0, 0.0
        for q in g:
            a, b = top(g[q]), top(loc[q])
            same += [x for x, _ in a] == [x for x, _ in b]
            dmax = max([dmax] + [abs(x - y) for (_, x), (_, y) in zip(a, b) if x is not None and y is not None])
        out[eid] = {"queries": len(g), "top10_identical": same, "max_abs_score_diff": dmax}
        print(eid, out[eid])
    (HERE / "evidence/b2/gcp/parity_gcp_vs_local.json").write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")


if __name__ == "__main__":
    main()

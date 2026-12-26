"""Independent hand-derived synthetic metric expectations. No corpus data."""

import json
from math import isclose, log2

from e000_metrics import aggregate, evaluate, score


def main():
    assert __debug__
    primary, secondary = "docs_from_top10_chunks", "unique_docs_from_top50_chunks"
    grades = {"a": 3, "b": 2, "c": 1, "z": 0}
    chunks = ["a"] * 8 + ["unknown", "b", "z", "c"]
    out = evaluate(chunks, grades)
    assert [row["document_id"] for row in out[primary]["documents"]] == ["a", "unknown", "b"]
    assert out[primary]["documents"][1]["judgment"] == "UNJUDGED"
    assert out[secondary]["documents"][3]["judgment"] == 0
    assert out[primary]["unique_depth"] == 3 and out[secondary]["unique_depth"] == 5
    assert isclose(out[primary]["duplicate_rate"], 0.7)
    assert out[primary]["unjudged_documents"] == 1
    ideal = 3 + 2 / log2(3) + 1 / 2
    for track, recall, dcg in ((primary, 2 / 3, 4), (secondary, 1, 4 + 1 / log2(6))):
        values = out[track]["metrics"]
        assert values["doc_recall_at_5"] == recall
        assert values["doc_mrr_best_at_10"] == 1
        assert isclose(values["doc_ndcg_linear_at_10"], dcg / ideal)
    assert score(["b", "unknown", "a"], grades)["doc_mrr_best_at_10"] == 1 / 3
    assert score(["b"], grades)["doc_mrr_best_at_10"] == 0
    assert all(v == 0 for v in score([], grades).values())
    assert all(v is None for v in score(["z"], {"z": 0}).values())
    assert score(["a", "z", "u1", "u2", "u3", "b"], grades)["doc_recall_at_5"] == 1 / 3
    sums = aggregate([score([], grades), score(["a"], grades), score(["z"], {"z": 0})])
    assert sums["doc_recall_at_5"] == {"value": 1 / 6, "numerator": 1 / 3, "denominator": 2}
    for action in (lambda: score(["a", "a"], grades), lambda: evaluate(["a"] * 51, grades)):
        try:
            action()
        except ValueError:
            continue
        raise AssertionError("invalid input accepted")
    print(json.dumps({"status": "PASS", "fixture": "SYNTHETIC_INDEPENDENT_EXPECTATIONS",
                      "coverage": ["two_series", "duplicates", "known_grade_zero", "unjudged",
                                   "short_depth", "best_grade_mrr", "missing_positive_hit",
                                   "no_positive", "empty_success", "macro_denominator", "invalid_shape"]}))


if __name__ == "__main__":
    main()

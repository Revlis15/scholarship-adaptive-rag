"""SL26-RP1-STAGEC-GAS-V1: executable Grounded Answer Score and claim-level secondary metrics (SC-C01).

Frozen before any Dev generation output exists. Formula and weights are those of 02_EVALUATION_RUBRIC.md §4:
  answerable item: mean over Gold required claims of
      1.0  status == correct  AND supported_by_context
      0.5  status == partial  AND supported_by_context
      0.0  otherwise (missing, contradicted, or the claim is not supported by the supplied context)
  ABSTAIN item (answer_kind ABSTENTION_OR_INSUFFICIENT_EVIDENCE): 1.0 if abstention == appropriate else 0.0
  config GAS = mean over the 73 Dev items.
Failure taxonomy (never silently dropped):
  GENERATION_FAILURE  output not scorable (J000 format INVALID, empty/missing gpt-oss final channel): GAS = 0, counted
                      in the 73-item mean for every item kind.
  JUDGE_FAILURE       the judge returned no schema-valid judgment, or one whose required_claims indices are not exactly
                      1..n, after one re-judge: GAS = None (reported count; the primary mean uses the items that have a
                      value and the count is stated next to it).
  INFRASTRUCTURE_FAILURE  an execution that did not complete; it produces no items and is handled by the C-RR row.
Paired comparison: wave1.paired convention (Random(1103), 10 000 resamples, percentile [249], [9749]) over items where
both configs have a value. Stdlib only."""
from random import Random
from statistics import mean

VERSION = "SL26-RP1-STAGEC-GAS-V1"
ABSTAIN_KIND = "ABSTENTION_OR_INSUFFICIENT_EVIDENCE"
CLAIM_STATUS = ("correct", "partial", "missing", "contradicted")


def judgment_problems(j, n_required, schema_check):
    """None if the judgment is usable for scoring this item, else a reason string."""
    if j is None:
        return "NO_JUDGMENT"
    errs = schema_check(j)
    if errs:
        return "SCHEMA_INVALID:" + ";".join(errs[:3])
    idx = sorted(c["index"] for c in j["required_claims"])
    if idx != list(range(1, n_required + 1)):
        return f"REQUIRED_CLAIM_INDICES:{idx[:10]}!=1..{n_required}"
    return None


def claim_credit(c):
    if not c["supported_by_context"]:
        return 0.0
    return {"correct": 1.0, "partial": 0.5}.get(c["status"], 0.0)


def score_item(answer_kind, n_required, generation_failure, judgment, schema_check):
    """-> dict with gas, failure class and secondary metrics for one (config, question)."""
    abstain_item = answer_kind == ABSTAIN_KIND
    r = {"answer_kind": answer_kind, "abstain_item": abstain_item, "n_required": n_required}
    if generation_failure:
        r.update({"failure": "GENERATION_FAILURE", "gas": 0.0})
        return r
    if abstain_item:  # no Gold claims are sent for ABSTAIN items; only schema validity is required
        problem = "NO_JUDGMENT" if judgment is None else (
            ("SCHEMA_INVALID:" + ";".join(schema_check(judgment)[:3])) if schema_check(judgment) else None)
    else:
        problem = judgment_problems(judgment, n_required, schema_check)
    if problem:
        r.update({"failure": "JUDGE_FAILURE", "judge_problem": problem, "gas": None})
        return r
    j = judgment
    claims = sorted(j["required_claims"], key=lambda c: c["index"])
    ac = j["answer_claims"]
    r["failure"] = None
    if abstain_item:
        r["gas"] = 1.0 if j["abstention"] == "appropriate" else 0.0
    else:
        r["gas"] = sum(claim_credit(c) for c in claims) / n_required
        r["correctness"] = sum({"correct": 1.0, "partial": 0.5}.get(c["status"], 0.0) for c in claims) / n_required
        r["correct_strict"] = sum(c["status"] == "correct" for c in claims) / n_required
        r["completeness"] = sum(c["status"] in ("correct", "partial") for c in claims) / n_required
        r["required_contradicted"] = sum(c["status"] == "contradicted" for c in claims)
        r["correct_but_not_in_context"] = sum(c["status"] == "correct" and not c["supported_by_context"] for c in claims)
    r["answer_claims"] = len(ac)
    r["faithfulness"] = (sum(c["support"] == "supported" for c in ac) / len(ac)) if ac else None
    r["unsupported_claims"] = sum(c["support"] == "unsupported" for c in ac)
    r["contradicted_claims"] = sum(c["support"] == "contradicted" for c in ac)
    cited = [c["citation_supports"] for c in ac if c["citation_supports"] is not None]
    r["citation_support_precision"] = (sum(cited) / len(cited)) if cited else None
    r["uncited_claims"] = sum(not c["cited_labels"] for c in ac)
    r["abstention"] = j["abstention"]
    r["judge_abstained"] = j["abstention"] in ("appropriate", "inappropriate")
    r["context_sufficiency"] = j["context_sufficiency"]
    r["conflict_handling"] = j["conflict_handling"]
    r["vietnamese_usability"] = j["vietnamese_usability"]
    return r


def _m(vals):
    v = [x for x in vals if x is not None]
    return (mean(v) if v else None), len(v)


def aggregate(items):
    """items: list of score_item dicts for one config (73 expected)."""
    n = len(items)
    gas_vals = [r["gas"] for r in items]
    out = {"version": VERSION, "items": n,
           "generation_failures": sum(r["failure"] == "GENERATION_FAILURE" for r in items),
           "judge_failures": sum(r["failure"] == "JUDGE_FAILURE" for r in items)}
    out["gas"], out["gas_n"] = _m(gas_vals)
    ans = [r for r in items if not r["abstain_item"]]
    abst = [r for r in items if r["abstain_item"]]
    out["gas_answerable"], _ = _m(r["gas"] for r in ans)
    out["gas_abstain_items"], _ = _m(r["gas"] for r in abst)
    ok = [r for r in items if r["failure"] is None]
    for k in ("correctness", "correct_strict", "completeness", "faithfulness", "citation_support_precision",
              "vietnamese_usability"):
        out[k], out[k + "_n"] = _m(r.get(k) for r in ok)
    for k in ("unsupported_claims", "contradicted_claims", "required_contradicted", "correct_but_not_in_context",
              "uncited_claims"):
        out[k + "_per_item"], _ = _m(r.get(k) for r in ok)
    tp = sum(r["abstain_item"] and r["judge_abstained"] for r in ok)
    fp = sum((not r["abstain_item"]) and r["judge_abstained"] for r in ok)
    fn = sum(r["abstain_item"] and not r["judge_abstained"] for r in ok)
    out["abstention_judge"] = {"TP": tp, "FP": fp, "FN": fn, "precision": tp / (tp + fp) if tp + fp else None,
                               "recall": tp / (tp + fn) if tp + fn else None}
    conf = [r for r in ok if r["answer_kind"] == "SOURCE_CONFLICT"]
    out["conflict_acknowledged_rate"] = (sum(r["conflict_handling"] == "acknowledged" for r in conf) / len(conf)) if conf else None
    return out


def paired(current, parent):
    """wave1.paired convention on aligned lists; pairs with a None on either side are dropped (count reported)."""
    pairs = [(a, b) for a, b in zip(current, parent, strict=True) if a is not None and b is not None]
    differences = [a - b for a, b in pairs]
    rng = Random(1103)
    boot = sorted(mean(rng.choices(differences, k=len(differences))) for _ in range(10_000))
    delta = mean(differences)
    return {"absolute": delta, "n_pairs": len(pairs), "dropped_pairs": len(current) - len(pairs),
            "improved": sum(d > 1e-14 for d in differences), "declined": sum(d < -1e-14 for d in differences),
            "unchanged": sum(abs(d) <= 1e-14 for d in differences),
            "paired_bootstrap_95": [boot[249], boot[9749]],
            "classification": ("CI_EXCLUDES_ZERO_POSITIVE" if boot[249] > 0 else
                               "CI_EXCLUDES_ZERO_NEGATIVE" if boot[9749] < 0 else "NOT_ESTABLISHED_CI_CONTAINS_ZERO")}


DECLARED_CONTRASTS = [("G010A", "G010B"), ("G010C", "G010B"), ("G010D", "G010B"), ("G010E", "G010B"), ("G010D", "G010C")]

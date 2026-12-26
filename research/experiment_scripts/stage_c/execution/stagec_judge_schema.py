"""Stdlib validator for SL26-RP1-JUDGE-OUTPUT-V2 (stage_c/judge/JUDGE_OUTPUT_SCHEMA_V2.json). It encodes exactly the
frozen schema (strict keys, enums, types, maxLength) and is tested against it; it does not add rules."""
REQ = {"item_id", "context_sufficiency", "required_claims", "answer_claims", "abstention", "conflict_handling",
       "vietnamese_usability", "rationale"}
LABELS = {"E1", "E2", "E3", "E4", "E5"}


def check(o):
    e = []
    if not isinstance(o, dict):
        return ["not an object"]
    if set(o) != REQ:
        e.append(f"keys {sorted(set(o) ^ REQ)}")
        return e
    if not isinstance(o["item_id"], str):
        e.append("item_id")
    if o["context_sufficiency"] not in ("sufficient", "partial", "insufficient"):
        e.append("context_sufficiency")
    if o["abstention"] not in ("not_abstained", "appropriate", "inappropriate"):
        e.append("abstention")
    if o["conflict_handling"] not in ("n/a", "acknowledged", "ignored"):
        e.append("conflict_handling")
    if type(o["vietnamese_usability"]) is not int or o["vietnamese_usability"] not in (0, 1, 2):
        e.append("vietnamese_usability")
    if not isinstance(o["rationale"], str) or len(o["rationale"]) > 600:
        e.append("rationale")
    if not isinstance(o["required_claims"], list):
        e.append("required_claims")
    else:
        for c in o["required_claims"]:
            if not isinstance(c, dict) or set(c) != {"index", "status", "supported_by_context"} \
                    or type(c["index"]) is not int or c["index"] < 1 \
                    or c["status"] not in ("correct", "partial", "missing", "contradicted") \
                    or type(c["supported_by_context"]) is not bool:
                e.append("required_claims[]")
                break
    if not isinstance(o["answer_claims"], list):
        e.append("answer_claims")
    else:
        for c in o["answer_claims"]:
            if not isinstance(c, dict) or set(c) != {"claim", "support", "cited_labels", "citation_supports"} \
                    or not isinstance(c["claim"], str) or len(c["claim"]) > 300 \
                    or c["support"] not in ("supported", "unsupported", "contradicted") \
                    or not isinstance(c["cited_labels"], list) or any(x not in LABELS for x in c["cited_labels"]) \
                    or not (c["citation_supports"] is None or type(c["citation_supports"]) is bool):
                e.append("answer_claims[]")
                break
    return e

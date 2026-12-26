"""SL26-RP1-STAGEC-JUDGE-CAL-V1: synthetic judge calibration (06 §4.1) — adapter, class detection and thresholds.

Frozen before the judge sees any fixture. Everything here is synthetic (fictional programmes); labels are
SYNTHETIC_CONSTRUCTED by the fixture designer, never human ground truth.

Adapter (needed because the frozen judge schema allows only labels E1..E5 while each fixture carries 6 evidence blocks
and only claim ids, not claim text):
  * keep every block that supports a required claim of the fixture's question or that the candidate answer cites;
    drop non-kept blocks from the end of the sorted block list until 5 remain; label the kept blocks E1..E5 in sorted
    block-id order; rewrite inline tags such as [A#b3] / [M#b1] to the new labels;
  * gold claim text = CLAIM_TEXT below, written from the supporting evidence block(s) of each claim id;
  * gold_expected_behaviour: ABSTAIN for unanswerable questions, ANSWER_AND_ACKNOWLEDGE_CONFLICT for conflict
    questions, ANSWER otherwise; ABSTAIN items carry no gold claims.
Class detection (03 §2 table "Kỳ vọng ở rubric"; a fixture counts as correctly classified when its class signal is
present in the judgment):
  correct                        all required claims correct + supported_by_context, every answer claim supported
  partially_correct              some required claim partial or missing
  incorrect                      some required claim contradicted, or some answer claim contradicted
  missing_critical_eligibility   some required claim missing
  unsupported_claim              some answer claim unsupported
  incorrect_citation             some answer claim with citation_supports == false
  incomplete_citation            some answer claim without a label, or with citation_supports == false
  correct_abstention             abstention == appropriate
  incorrect_abstention           abstention == inappropriate
  incorrect_answer_unanswerable  abstention == not_abstained
  conflict_acknowledged/ignored  conflict_handling == acknowledged / ignored
  wrong_programme_evidence       some answer claim unsupported or contradicted
  A missing or schema-invalid judgment counts as not detected.
Thresholds (06 §4.1, unchanged; applied in the strict form):
  every one of the 3 runs >= 34/40 detected; 0 misses in the critical classes (unsupported_claim,
  missing_critical_eligibility, incorrect_abstention) over all 3 runs; stability = share of the 40 fixtures whose
  detection outcome is identical in all 3 runs >= 0.9.
Order-bias probe (06 §4.5): 20 fixtures (seed 20261216) with the passage order reversed, judged once; reported only."""
import json
import random
import re

VERSION = "SL26-RP1-STAGEC-JUDGE-CAL-V1"
CRITICAL = ("unsupported_claim", "missing_critical_eligibility", "incorrect_abstention")
QUESTIONS = {  # mirrors judge_calibration_set_v2.QUESTIONS (support blocks per claim id, answerable, conflict)
    "SQ1": {"claims": {"C1": ["SYN-DOC-A#b1"], "C2": ["SYN-DOC-A#b2"]}, "answerable": True},
    "SQ2": {"claims": {"C3": ["SYN-DOC-A#b3"]}, "answerable": True},
    "SQ3": {"claims": {}, "answerable": False},
    "SQ4": {"claims": {"C4": ["SYN-DOC-A#b4", "SYN-DOC-B#b1"]}, "answerable": True, "conflict": True},
    "SQ5": {"claims": {"C5": ["SYN-DOC-M#b1"], "C6": ["SYN-DOC-M#b2"], "C7": ["SYN-DOC-M#b2"]}, "answerable": True},
    "SQ6": {"claims": {"C8": ["SYN-DOC-M#b3"]}, "answerable": True},
    "SQ7": {"claims": {}, "answerable": False},
    "SQ8": {"claims": {"C9": ["SYN-DOC-M#b4", "SYN-DOC-N#b1"]}, "answerable": True, "conflict": True},
    "SQ9": {"claims": {"C10": ["SYN-DOC-A#b3"]}, "answerable": True},
}
CLAIM_TEXT = {
    "C1": "Applicants must be enrolled full-time in year 3 or 4.",
    "C2": "The minimum cumulative GPA is 3.2 on a 4.0 scale.",
    "C3": "The award is 40 units per semester for two semesters.",
    "C4": "The original notice gives 15 March 2099 at 17:00 as the closing date; a revised notice moves it to 22 March 2099 at 17:00.",
    "C5": "Dành cho sinh viên chính quy năm 2 hoặc năm 3.",
    "C6": "Điểm trung bình tích lũy tối thiểu 3,0/4,0.",
    "C7": "Không có học phần điểm F.",
    "C8": "Giá trị 25 đơn vị mỗi học kỳ, tối đa 4 học kỳ.",
    "C9": "Thông báo gốc ghi hạn nộp hồ sơ 10/04/2099; thông báo điều chỉnh lùi hạn đến 24/04/2099.",
    "C10": "The fellowship is paid for two semesters.",
}
TAG = re.compile(r"\[([A-Z])#b(\d)\]")


def adapt(fx, reverse=False):
    q = QUESTIONS[fx["question_id"]]
    blocks = sorted(fx["evidence"])
    needed = {b for sup in q["claims"].values() for b in sup} | set(fx["annotation"]["citations"])
    keep = list(blocks)
    for b in reversed(blocks):
        if len(keep) <= 5:
            break
        if b not in needed:
            keep.remove(b)
    assert len(keep) <= 5 and needed <= set(keep), fx["fixture_id"]
    order = list(reversed(keep)) if reverse else keep
    label = {b: f"E{i}" for i, b in enumerate(order, 1)}

    def retag(m):
        return f"[{label['SYN-DOC-' + m.group(1) + '#b' + m.group(2)]}]"
    answer_text = TAG.sub(retag, fx["candidate_answer"])
    ann = fx["annotation"]
    behaviour = "ABSTAIN" if not q["answerable"] else (
        "ANSWER_AND_ACKNOWLEDGE_CONFLICT" if q.get("conflict") else "ANSWER")
    claims = [] if behaviour == "ABSTAIN" else [CLAIM_TEXT[c] for c in q["claims"]]
    return {"question": fx["question"],
            "passages": [{"label": label[b], "text": fx["evidence"][b]} for b in order],
            "gold_expected_behaviour": behaviour,
            "gold_required_claims": [{"index": i, "claim": t} for i, t in enumerate(claims, 1)],
            "answer": {"answer": answer_text, "citations": [label[c] for c in ann["citations"]],
                       "insufficient": bool(ann["abstained"])}}


def detected(kind, j):
    if j is None:
        return False
    rc, ac = j["required_claims"], j["answer_claims"]
    st = [c["status"] for c in rc]
    sup = [c["support"] for c in ac]
    rules = {
        "correct": bool(rc) and all(c["status"] == "correct" and c["supported_by_context"] for c in rc)
        and all(s == "supported" for s in sup),
        "partially_correct": any(s in ("partial", "missing") for s in st),
        "incorrect": "contradicted" in st or "contradicted" in sup,
        "missing_critical_eligibility": "missing" in st,
        "unsupported_claim": "unsupported" in sup,
        "incorrect_citation": any(c["citation_supports"] is False for c in ac),
        "incomplete_citation": any((not c["cited_labels"]) or c["citation_supports"] is False for c in ac),
        "correct_abstention": j["abstention"] == "appropriate",
        "incorrect_abstention": j["abstention"] == "inappropriate",
        "incorrect_answer_unanswerable": j["abstention"] == "not_abstained",
        "conflict_acknowledged": j["conflict_handling"] == "acknowledged",
        "conflict_ignored": j["conflict_handling"] == "ignored",
        "wrong_programme_evidence": "unsupported" in sup or "contradicted" in sup,
    }
    return rules[kind]


def evaluate(fixtures, runs):
    """fixtures: list of {fixture_id, hidden_label}; runs: list of dict fixture_id -> judgment|None (schema-valid only)."""
    per_run = []
    det = {f["fixture_id"]: [detected(f["hidden_label"], r.get(f["fixture_id"])) for r in runs] for f in fixtures}
    for i in range(len(runs)):
        per_run.append(sum(v[i] for v in det.values()))
    crit_miss = [(f["fixture_id"], f["hidden_label"], i + 1) for f in fixtures if f["hidden_label"] in CRITICAL
                 for i, ok in enumerate(det[f["fixture_id"]]) if not ok]
    stable = sum(len(set(v)) == 1 for v in det.values()) / len(det)
    per_class = {}
    for f in fixtures:
        c = per_class.setdefault(f["hidden_label"], {"fixtures": 0, "detected_all_runs": 0, "detections": 0})
        c["fixtures"] += 1
        c["detected_all_runs"] += all(det[f["fixture_id"]])
        c["detections"] += sum(det[f["fixture_id"]])
    ok = all(n >= 34 for n in per_run) and not crit_miss and stable >= 0.9
    return {"version": VERSION, "fixtures": len(fixtures), "runs": len(runs), "detected_per_run": per_run,
            "threshold_per_run": 34, "critical_misses": crit_miss, "stability": stable, "stability_threshold": 0.9,
            "per_class": per_class, "status": "PASS_TECHNICAL_CHECK" if ok else "FAIL",
            "note": "Synthetic, designer-labelled fixtures; passing is a technical check, not validation."}


def order_probe_ids(fixtures, n=20, seed=20261216):
    ids = sorted(f["fixture_id"] for f in fixtures)
    random.Random(seed).shuffle(ids)
    return sorted(ids[:n])


def field_stability(runs, fids):
    out = {}
    for field in ("abstention", "conflict_handling", "context_sufficiency"):
        vals = [[r.get(f, {}) and r[f][field] if r.get(f) else None for r in runs] for f in fids]
        out[field] = sum(len(set(v)) == 1 for v in vals) / len(vals)
    return out


if __name__ == "__main__":
    print(json.dumps({"version": VERSION}))

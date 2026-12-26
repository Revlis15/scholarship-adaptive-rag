"""Evaluate one judge's synthetic calibration runs with the frozen rules of stagec_calibration.py (no new rules here).
Usage: stagec_eval_calibration.py <judge_dir> <cal_key_sealed.jsonl> <out.json> [judge_name]
Expects <judge_dir>/cal_run1..3.judgments.jsonl and optionally cal_order_probe.judgments.jsonl."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stagec_calibration as CAL  # noqa: E402
import stagec_judge_schema as S  # noqa: E402


def load(p, expected_ids):
    """-> (dict item_id -> valid judgment, problems). Lines that are not schema-valid count as missing."""
    out, problems = {}, []
    if not p.exists():
        return out, [f"MISSING_FILE:{p.name}"]
    for n, line in enumerate(p.read_text("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            o = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line{n}:JSON")
            continue
        errs = S.check(o)
        if errs:
            problems.append(f"line{n}:{o.get('item_id') if isinstance(o, dict) else '?'}:{errs[:2]}")
            continue
        if o["item_id"] in out:
            problems.append(f"DUPLICATE:{o['item_id']}")
            continue
        out[o["item_id"]] = o
    missing = sorted(set(expected_ids) - set(out))
    extra = sorted(set(out) - set(expected_ids))
    if missing:
        problems.append(f"MISSING_ITEMS:{missing}")
    if extra:
        problems.append(f"UNEXPECTED_ITEMS:{extra}")
    return out, problems


def main():
    jdir, key_p, out_p = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    judge = sys.argv[4] if len(sys.argv) > 4 else jdir.name
    key = [json.loads(x) for x in key_p.read_text("utf-8").splitlines() if x.strip()]
    by_item = {k["item_id"]: k for k in key}
    runs, files = [], {}
    for r in (1, 2, 3):
        p = jdir / f"cal_run{r}.judgments.jsonl"
        got, probs = load(p, by_item)
        files[p.name] = {"sha256": hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None, "problems": probs}
        runs.append({by_item[i]["fixture_id"]: j for i, j in got.items()})
    fixtures = [{"fixture_id": k["fixture_id"], "hidden_label": k["hidden_label"]} for k in key]
    res = CAL.evaluate(fixtures, runs)
    res["judge"] = judge
    res["files"] = files
    res["field_stability"] = CAL.field_stability(runs, [f["fixture_id"] for f in fixtures])
    res["missed"] = {f["fixture_id"]: {"label": f["hidden_label"],
                                       "runs_detected": [CAL.detected(f["hidden_label"], r.get(f["fixture_id"])) for r in runs]}
                     for f in fixtures if not all(CAL.detected(f["hidden_label"], r.get(f["fixture_id"])) for r in runs)}
    pp = jdir / "cal_order_probe.judgments.jsonl"
    if pp.exists():
        probe_key = {f"CALR-{k['item_id'].split('-')[1]}": k for k in key}
        got, probs = load(pp, [i for i in probe_key if probe_key[i]["fixture_id"] in set(CAL.order_probe_ids(fixtures))])
        agree, n = 0, 0
        for iid, j in got.items():
            fx = probe_key[iid]
            base = runs[0].get(fx["fixture_id"])
            n += 1
            agree += CAL.detected(fx["hidden_label"], j) == CAL.detected(fx["hidden_label"], base)
        res["order_probe"] = {"items": n, "detection_same_as_run1": agree, "rate": agree / n if n else None,
                              "detected_reversed": sum(CAL.detected(probe_key[i]["hidden_label"], j) for i, j in got.items()),
                              "problems": probs, "sha256": hashlib.sha256(pp.read_bytes()).hexdigest(),
                              "note": "reported only; no threshold was declared"}
    out_p.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("judge", "status", "detected_per_run", "critical_misses", "stability")}
                     | {"order_probe": res.get("order_probe", {}).get("rate")}))


if __name__ == "__main__":
    main()

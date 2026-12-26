"""SL26-RP1-STAGEC-INPUTS-V1: generator input files for Stage C (label-free).

dev   : one row per Dev question from the frozen C00 bundle. The user message is re-rendered with grounded-v2 and must
        equal the bundle's user_message_sha256 byte for byte; the system prompt is the frozen grounded-v2 system text.
pilot : C-P0 synthetic fixture questions only (fictional programmes from the judge calibration set; no HUST corpus,
        Gold, QREL or Dev text). Each of the 9 synthetic questions gets the first 5 evidence blocks of its programme
        set (sorted ids) as E1..E5.
Usage: stagec_build_inputs.py <bundle.jsonl> <calibration.jsonl> <out_dir>"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2].parent / "scripts"))
import stage_c_prompt as GP  # noqa: E402

BUNDLE_SHA = "ec629771"


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def main():
    bundle_p, cal_p, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    body = bundle_p.read_bytes()
    assert hashlib.sha256(body).hexdigest().startswith(BUNDLE_SHA), "bundle digest differs from the frozen C00 bundle"
    assert GP.PROMPT_SHA256.startswith("ffe10a4d"), "grounded-v2 prompt changed"
    rows = [json.loads(x) for x in body.decode("utf-8").splitlines() if x.strip()]
    dev = []
    for r in rows:
        user = GP.render_user(r["question"], r["passages"])
        assert sha(user) == r["user_message_sha256"], r["qid"]
        dev.append({"item_key": r["qid"], "system": GP.SYSTEM_PROMPT, "user": user, "user_message_sha256": sha(user),
                    "context_sha256": r["context_sha256"]})
    assert len(dev) == 73
    cal = [json.loads(x) for x in cal_p.read_text("utf-8").splitlines() if x.strip()]
    seen, pilot = set(), []
    for c in sorted(cal, key=lambda c: c["question_id"]):
        if c["question_id"] in seen:
            continue
        seen.add(c["question_id"])
        blocks = sorted(c["evidence"])[:5]
        passages = [{"label": f"E{i}", "rank": i, "text": c["evidence"][b]} for i, b in enumerate(blocks, 1)]
        user = GP.render_user(c["question"], passages)
        pilot.append({"item_key": f"SYN-{c['question_id']}", "system": GP.SYSTEM_PROMPT, "user": user,
                      "user_message_sha256": sha(user), "synthetic": True})
    out.mkdir(parents=True, exist_ok=True)
    res = {}
    for name, data in (("stagec_inputs_dev73_c00_v1.jsonl", dev), ("stagec_inputs_pilot_synthetic_v1.jsonl", pilot)):
        text = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in data)
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        res[name] = {"items": len(data), "sha256": sha(text)}
    res["system_sha256"] = sha(GP.SYSTEM_PROMPT)
    res["prompt_sha256"] = GP.PROMPT_SHA256
    (out / "INPUTS_MANIFEST.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res))


if __name__ == "__main__":
    main()

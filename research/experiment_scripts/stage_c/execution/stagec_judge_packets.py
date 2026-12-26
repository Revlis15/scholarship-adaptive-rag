"""SL26-RP1-STAGEC-JUDGE-PACKETS-V1: blinded judge packets for Stage C (shared by the Claude and Codex judges).

Commands
  repeat-sample <bundle> <gold_core> <out.json>
      Fixed 30 (config, qid) pairs for the repeatability check (06 §4.4), drawn with Random(20261216) BEFORE any Dev
      output exists: per config 3 DIRECT, 1 MULTI_SOURCE, 1 ABSTENTION, plus 1 SOURCE_CONFLICT for G010A/C/E and
      1 more MULTI_SOURCE for G010B/D.
  dev <bundle> <gold_core> <j000_dir> <gen_dir> <out_dir>
      One item per (config, qid) whose output is scorable (generation failures are not sent; they score 0 in GAS).
      Item ids are random ("SCJ-" + 10 hex, Random(20261216)); the order is shuffled with the same seed; packets of 25.
      The mapping item_id -> (config, qid) is written to a separate file that is never given to a judge.
      Self-identification strings in answers are replaced by [REDACTED_SYSTEM_IDENTITY] and counted.
  calibration <fixtures.jsonl> <out_dir>
      3 identical calibration packets (40 items, fixed blind order) + the 20-item reversed-order probe packet.
Packet item: item_id, question, passages[{label, text}], gold_expected_behaviour, gold_required_claims[{index, claim}],
answer{answer, citations, insufficient}. No model, config, J000 score, QREL or other judge output is included."""
import hashlib
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stagec_calibration as CAL  # noqa: E402

VERSION = "SL26-RP1-STAGEC-JUDGE-PACKETS-V1"
CONFIGS = ["G010A", "G010B", "G010C", "G010D", "G010E"]
SEED = 20261216
PACKET_SIZE = 25
IDENTITY = re.compile(r"(?i)\b(qwen\w*|qwq|alibaba|tongyi|openai|chatgpt|gpt-oss\w*|gpt-?\d[\w.-]*|anthropic|claude)\b")
BEHAVIOUR = {"ABSTENTION_OR_INSUFFICIENT_EVIDENCE": "ABSTAIN", "SOURCE_CONFLICT": "ANSWER_AND_ACKNOWLEDGE_CONFLICT",
             "DIRECT": "ANSWER", "MULTI_SOURCE": "ANSWER"}


def jl(p):
    return [json.loads(x) for x in Path(p).read_text("utf-8").splitlines() if x.strip()]


def write_jl(p, rows):
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    Path(p).write_text(text, encoding="utf-8", newline="\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def gold_view(bundle_p, gold_p):
    """Gold restricted to the 73 Dev qids of the bundle; other splits are filtered out on read and never kept."""
    dev = {r["qid"] for r in jl(bundle_p)}
    g = {}
    for line in Path(gold_p).read_text("utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["question_id"] in dev:
            g[r["question_id"]] = {"answer_kind": r["answer_kind"],
                                   "components": [{"factual_component": c["factual_component"]} for c in r["components"]]}
    assert set(g) == dev and len(g) == 73
    return g


def repeat_sample(bundle_p, gold_p, out_p):
    g = gold_view(bundle_p, gold_p)
    by_kind = {}
    for q in sorted(g):
        by_kind.setdefault(g[q]["answer_kind"], []).append(q)
    rng = random.Random(SEED)
    plan = {c: {"DIRECT": 3, "MULTI_SOURCE": 1, "ABSTENTION_OR_INSUFFICIENT_EVIDENCE": 1} for c in CONFIGS}
    for c in ("G010A", "G010C", "G010E"):
        plan[c]["SOURCE_CONFLICT"] = 1
    for c in ("G010B", "G010D"):
        plan[c]["MULTI_SOURCE"] += 1
    pairs = []
    for c in CONFIGS:
        for kind, n in sorted(plan[c].items()):
            pairs += [{"config": c, "qid": q, "answer_kind": kind} for q in rng.sample(by_kind[kind], n)]
    assert len(pairs) == 30
    Path(out_p).write_text(json.dumps({"version": VERSION, "seed": SEED, "drawn_before_outputs": True,
                                       "pairs": pairs}, indent=1), encoding="utf-8")
    print(json.dumps({"pairs": len(pairs)}))


def scrub(text):
    n = len(IDENTITY.findall(text or ""))
    return (IDENTITY.sub("[REDACTED_SYSTEM_IDENTITY]", text) if text else text), n


def dev(bundle_p, gold_p, j000_dir, gen_dir, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bundle = {r["qid"]: r for r in jl(bundle_p)}
    g = gold_view(bundle_p, gold_p)
    items, scrubs, not_sent = [], 0, []
    for c in CONFIGS:
        j000 = {r["qid"]: r for r in jl(Path(j000_dir) / f"{c}.j000.jsonl")}
        gens = {r["item_key"]: r for r in jl(Path(gen_dir) / c / "generations.jsonl")}
        for qid in sorted(bundle):
            jr = j000[qid]
            if jr["generation_failure"]:
                not_sent.append({"config": c, "qid": qid, "reason": jr["generation_failure_reason"]})
                continue
            obj = jr["parsed"]
            ans, n = scrub(obj["answer"])
            scrubs += n
            kind = g[qid]["answer_kind"]
            claims = [] if BEHAVIOUR[kind] == "ABSTAIN" else [
                {"index": i, "claim": comp["factual_component"]} for i, comp in enumerate(g[qid]["components"], 1)]
            items.append({"_config": c, "_qid": qid, "question": bundle[qid]["question"],
                          "passages": [{"label": p["label"], "text": p["text"]} for p in bundle[qid]["passages"]],
                          "gold_expected_behaviour": BEHAVIOUR[kind], "gold_required_claims": claims,
                          "answer": {"answer": ans, "citations": obj["citations"], "insufficient": obj["insufficient"]}})
    rng = random.Random(SEED)
    rng.shuffle(items)
    ids = set()
    mapping = []
    for it in items:
        while True:
            iid = "SCJ-" + "".join(rng.choice("0123456789abcdef") for _ in range(10))
            if iid not in ids:
                ids.add(iid)
                break
        mapping.append({"item_id": iid, "config": it.pop("_config"), "qid": it.pop("_qid")})
        it["item_id"] = iid
    packets = {}
    for k in range(0, len(items), PACKET_SIZE):
        name = f"dev_packet_{k // PACKET_SIZE + 1:02d}.jsonl"
        packets[name] = {"items": len(items[k:k + PACKET_SIZE]), "sha256": write_jl(out / name, items[k:k + PACKET_SIZE])}
    msha = write_jl(out.parent / "TREATMENT_MAPPING_SEALED.jsonl", mapping)
    man = {"version": VERSION, "seed": SEED, "items": len(items), "packets": packets, "not_sent_generation_failures": not_sent,
           "identity_strings_redacted": scrubs, "mapping_file": "TREATMENT_MAPPING_SEALED.jsonl (not part of Package A)",
           "mapping_sha256": msha}
    (out / "PACKETS_MANIFEST.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    print(json.dumps({k: man[k] for k in ("items", "identity_strings_redacted")} | {"packets": len(packets), "not_sent": len(not_sent)}))


def calibration(fx_p, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fx = sorted(jl(fx_p), key=lambda f: f["blind_position"])
    items, key = [], []
    for f in fx:
        a = CAL.adapt(f)
        iid = f"CAL-{f['blind_position']:02d}"
        items.append({"item_id": iid, **a})
        key.append({"item_id": iid, "fixture_id": f["fixture_id"], "hidden_label": f["hidden_label"]})
    res = {}
    for r in (1, 2, 3):
        res[f"cal_run{r}.jsonl"] = write_jl(out / f"cal_run{r}.jsonl", items)
    probe_ids = set(CAL.order_probe_ids(fx))
    probe = [{"item_id": f"CALR-{f['blind_position']:02d}", **CAL.adapt(f, reverse=True)} for f in fx if f["fixture_id"] in probe_ids]
    res["cal_order_probe.jsonl"] = write_jl(out / "cal_order_probe.jsonl", probe)
    res["CAL_KEY_SEALED.jsonl"] = write_jl(out.parent / "CAL_KEY_SEALED.jsonl", key)
    (out / "CAL_PACKETS_MANIFEST.json").write_text(json.dumps({"version": VERSION, "files": res, "items": len(items),
                                                                "probe_items": len(probe)}, indent=1), encoding="utf-8")
    print(json.dumps({"items": len(items), "probe": len(probe)}))


if __name__ == "__main__":
    cmd = sys.argv[1]
    {"repeat-sample": repeat_sample, "dev": dev, "calibration": calibration}[cmd](*sys.argv[2:])

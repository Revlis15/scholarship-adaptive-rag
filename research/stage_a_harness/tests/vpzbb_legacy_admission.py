#!/usr/bin/env python3
"""D-4C: real-mode pre-download admission of the exact historical E004M checkpoint (vpzbb) against the real research bucket.

Read-only. The bucket is accessed through ``gcloud storage`` with the operator's credentials, wrapped in ObservedBucket so
every content read is recorded with its class. Writes nothing to GCS. Case A (no legacy policy) must deny before any
protected read; case B (exact legacy policy) must allow, and only then are db.dump / roles.sql / manifest.json read by
pinned generation into ``--dest`` for the containerised restore check (exp_gcp --phase restore, network none).
usage: vpzbb_legacy_admission.py --dest DIR --out RESULT.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent.parent / "src")]
import admission_gate as ag  # noqa: E402
import exp_config as C  # noqa: E402
import ledger_freshness as lf  # noqa: E402
import metadata_guard as mg  # noqa: E402

BUCKET = "scholarlens-dev-research-sl26"
TRUST = {"object": "approvals/trust/trusted_keys.json", "generation": 1796884845038037,
         "sha256": "0345e4e8f1595bcc9e4b5528596216e76b5fdad3cde0244430be3aa5b4394c3c"}
LEDGER = "approvals/revocations/ledger.json"  # authoritative: read only
PIPELINE = {"object": "approvals/e004m-gcp-epoch8/pipeline.json", "generation": 1796960375366718,
            "sha256": "418507aa7954ee3a41d8534841e97c7381f595fe127826c2f7929ea8ad6c0324"}
VP = "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3"
PIN = mg.LEGACY_CHECKPOINTS[VP]
GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")


class _Blob:
    def __init__(self, name, generation):
        self.name, self.generation = name, int(generation)

    def download_as_bytes(self):
        r = subprocess.run([GCLOUD, "storage", "cat", f"gs://{BUCKET}/{self.name}#{self.generation}"], capture_output=True)
        if r.returncode != 0:
            raise OSError("download failed")
        return r.stdout


class GcloudBucket:
    """Minimal read-only bucket: metadata lookup (live or by generation) and media download by generation."""

    def get_blob(self, name, generation=None):
        url = f"gs://{BUCKET}/{name}" + (f"#{generation}" if generation is not None else "")
        r = subprocess.run([GCLOUD, "storage", "objects", "describe", url, "--format=value(generation)"],
                           capture_output=True, text=True)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        return _Blob(name, r.stdout.strip())


def expectation(policy):
    s = C.EXPERIMENTS["E004M"]
    return ag.Expectation("E004M", "real", s["payload_sha256"], s["allowlist_id"], s["index_id"], s["pipeline_config_hash"],
                          C.MANIFEST_SHA256, C.CORPUS_LABEL, C.EPOCH, C.DOCUMENTS, parent=None, owner_key_id=C.OWNER_KEY_ID,
                          owner_fingerprint=C.OWNER_FINGERPRINT, legacy_policy=policy)


def decide(policy):
    restore = {"record_pin": {"object": PIN["prefix"] + "checkpoint.json", "generation": PIN["checkpoint_generation"], "sha256": VP},
               "prefix": PIN["prefix"]}
    pins = {"pipeline.json": PIPELINE}
    classes = ag.classify_pins(pins, {TRUST["object"]: "authority", LEDGER: "authority"})
    for n, c in (("checkpoint.json", "control"), ("allowlist.signed.json", "control"), ("db.dump", "protected"),
                 ("roles.sql", "protected"), ("manifest.json", "protected")):
        classes[PIN["prefix"] + n] = c
    ob = ag.ObservedBucket(GcloudBucket(), classes)
    ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(ob, LEDGER))
    d = ag.admit(ob, pins, expectation(policy), trust_pin=TRUST, ledger=ledger, restore_checkpoint=restore)
    return d, ob, ledger, restore


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    res = {"schema": "sl26-remediation-legacy-vpzbb-v1", "checkpoint_json_sha256": VP, "prefix": PIN["prefix"], "cases": []}
    for case, policy in (("no_legacy_policy", None), ("exact_legacy_policy", mg.LEGACY_POLICY)):
        d, ob, ledger, restore = decide(policy)
        rec = {"case": case, "status": d.status, "code": d.code, "detail": d.detail, "decided_at_utc": d.decided_at_utc,
               "checkpoint_record": d.checks.get("checkpoint_record"), "approval": d.checks.get("approval"),
               "ledger": d.checks.get("ledger"), "reads_before_decision": ob.summary(),
               "protected_reads_before_decision": len(ob.protected_reads())}
        if d.status == "ALLOWED":
            a.dest.mkdir(parents=True, exist_ok=True)
            ck, inp = a.dest / "ck", a.dest / "in"
            ck.mkdir(exist_ok=True)
            inp.mkdir(exist_ok=True)
            raw = ag.read_pinned(ob, restore["record_pin"], "checkpoint.json")
            (ck / "checkpoint.json").write_bytes(raw)
            r = json.loads(raw)
            for name, g in r["object_generations"].items():
                (ck / name).write_bytes(ag.read_pinned(ob, {"object": PIN["prefix"] + name, "generation": g, "sha256": r["files"][name]}, name))
            (inp / "pipeline.json").write_bytes(ag.read_pinned(ob, PIPELINE, "pipeline"))
            (inp / "trust.json").write_bytes(ag.read_pinned(ob, TRUST, "trust"))
            snap = ledger.current()
            (inp / "ledger.json").write_bytes(snap.data if hasattr(snap, "data") else ob.get_blob(LEDGER, generation=snap.generation).download_as_bytes())
            prot = [x for x in ob.content_reads() if x["class"] == "protected"]
            dec_t = max(x["t"] for x in ob.reads if x["op"] == "read" and x["class"] != "protected")
            rec["protected_reads_after_decision"] = [{"object": x["object"].rsplit("/", 1)[1], "generation": x["generation"]} for x in prot]
            rec["staged_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ck.iterdir())}
            rec["first_protected_read_after_last_control_read_s"] = round(min(x["t"] for x in prot) - dec_t, 3) if prot else None
        res["cases"].append(rec)
        print(json.dumps({"case": case, "status": d.status, "code": d.code, "protected_before": len(ob.protected_reads())}))
    a.out.write_text(json.dumps(res, indent=1, sort_keys=True, default=str), "utf-8")


if __name__ == "__main__":
    main()

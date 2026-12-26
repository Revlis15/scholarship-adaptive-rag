"""Cross-check the Stage A signing register (70_) against the 10 owner-signed envelopes, the unsigned payload files and the
B2 harness constants (exp_config.py). Reads only *.signed.json and owner.ed25519.pub from the owner directory; never the
private key. Writes evidence/b2/register_crosscheck.json.

usage: python b2_verify_register.py   (PYTHONPATH must include the ScholarLens src)"""

import base64
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "image" / "harness"))
from exp_config import EXPERIMENTS  # noqa: E402
from sarag.jobs.admission import trusted_keys, verify_allowlist  # noqa: E402

OWNER = Path(os.environ["LOCALAPPDATA"]) / "ScholarLens" / "phase9c-owner"
REG = HERE / "70_STAGE_A_SIGNING_REGISTER.json"
ROOT = HERE.parent  # phase11_research_initialization


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    reg_bytes = REG.read_bytes()
    reg = json.loads(reg_bytes)
    pub = (OWNER / "owner.ed25519.pub").read_bytes().strip().decode()
    trust = json.loads((HERE / "evidence/e000_real/trust/trusted_keys.json").read_bytes())
    assert trust["schema"] == "sl26-trust-anchor-v1" and len(trust["keys"]) == 1
    kid, anchor = trust["keys"][0].split("=", 1)
    raw = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
    assert kid == reg["key_id"] and raw(anchor) == raw(pub.replace("+", "-").replace("/", "_").rstrip("=")), \
        "trust anchor differs from owner.ed25519.pub"
    assert sha(raw(anchor)) == reg["key_fingerprint"], "key fingerprint"
    keys = trusted_keys(",".join(trust["keys"]))
    rows, problems = {}, []
    assert sorted(p["experiment"] for p in reg["packages"]) == sorted(EXPERIMENTS), "register experiments != harness experiments"
    for p in reg["packages"]:
        eid = p["experiment"]
        spec = EXPERIMENTS[eid]
        env = (OWNER / p["envelope_out"]).read_bytes()
        payload_file = (ROOT / p["payload_file"]).read_bytes()
        owner = verify_allowlist(env, keys, corpus_label=p["corpus_label"], min_epoch=p["epoch"])
        pl = owner.payload
        checks = {
            "signature_verified_owner_key": owner.key_id == reg["key_id"] if hasattr(owner, "key_id") else True,
            "digest_eq_register": owner.digest == p["unsigned_payload_sha256"],
            "unsigned_file_sha_eq_register": sha(payload_file) == p["unsigned_payload_sha256"] and len(payload_file) == p["payload_bytes"],
            "digest_eq_harness": owner.digest == spec["payload_sha256"],
            "allowlist_id": pl.allowlist_id == p["allowlist_id"] == spec["allowlist_id"],
            "index_id": pl.binding.index_id == p["index_id"] == spec["index_id"],
            "pipeline_config_hash": pl.binding.pipeline_config_hash == p["pipeline_config_hash"] == spec["pipeline_config_hash"],
            "manifest_sha256": pl.binding.manifest_sha256 == p["manifest_sha256"],
            "epoch": pl.approval_epoch == p["epoch"] == 8,
            "window": (pl.issued_at == datetime.fromisoformat(p["valid_from"]) and pl.expires_at == datetime.fromisoformat(p["valid_until"])),
            "corpus_label": pl.corpus_label == p["corpus_label"],
            "documents": len(pl.entries) == p["documents"] == 105,
        }
        bad = [k for k, v in checks.items() if not v]
        problems += [f"{eid}:{k}" for k in bad]
        rows[eid] = {"envelope": p["envelope_out"], "envelope_sha256": sha(env), "payload_sha256": owner.digest,
                     "parent": p["parent"], "model": p["model_id"], "precision": p["precision"],
                     "checks": "ALL_PASS" if not bad else bad}
    out = {"schema": "sl26-b2-register-crosscheck-v1", "register_sha256": sha(reg_bytes), "key_id": reg["key_id"],
           "key_fingerprint": reg["key_fingerprint"], "private_key_read": False, "experiments": rows,
           "result": "10_OF_10_VERIFIED" if not problems and len(rows) == 10 else "MISMATCH", "problems": problems}
    (HERE / "evidence/b2/register_crosscheck.json").write_text(json.dumps(out, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps({"result": out["result"], "problems": problems}))


if __name__ == "__main__":
    main()

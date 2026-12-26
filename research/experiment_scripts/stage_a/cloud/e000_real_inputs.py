"""E000@GCP real inputs: pre-upload controls (default) and, only after the owner-signed envelope exists and every B1 gate
passed, the upload itself (--upload). Runs locally with the E000 venv (PYTHONPATH=<source 45816586>/src).

Builds exactly what the B1 runtime stages (same layout e000_gcp.check_inventory accepts):
  corpus/sanitized-extended/manifest.json + 105 sanitized documents   -> gs://BUCKET/corpus/sanitized-extended/
  catalog/ release controls (9 files, counts/digests only)            -> gs://BUCKET/corpus/controls/sl26-historical-v1/
  queries.jsonl (73 Extended Development questions: qid, question, groups only) -> gs://BUCKET/queries/e000-dev/
  pipeline.json, approval.signed.json                                  -> gs://BUCKET/approvals/e000-gcp-epoch8/
QREL, Gold answers, Validation/Test and RAW are never read into the upload set (the Dev question list is derived
locally from GOLDEN_CORE with only question text and the two group labels kept).

usage: python e000_real_inputs.py --check  --out <stage_a>/40_E000_PREUPLOAD_CONTROLS.json
       python e000_real_inputs.py --upload --signed <e000-gcp.epoch8.signed.json> --out <receipt.json>"""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

PHASE11 = Path(__file__).resolve().parents[2]
CHECKPOINT = PHASE11.parent
sys.path.insert(0, str(PHASE11))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "image" / "harness"))

from sarag.adapters.gold_release import HISTORICAL_V1, load_gold_catalogs, reconstruct_local_gold_marker  # noqa: E402
from sarag.contracts.ids import canonical_json, sha256_hex  # noqa: E402
from sarag.jobs.admission import AllowlistPayload  # noqa: E402
from sarag.jobs.gold_integration import integration_controls, manifest_bytes  # noqa: E402

from e000_gcp import REAL, REAL_CATALOG, e000_config  # noqa: E402  (the runtime's own constants and config)

BUCKET = "scholarlens-dev-research-sl26"
SNAPSHOT = CHECKPOINT / "dataset_final_acceptance/frozen_evaluation" / HISTORICAL_V1.version
RECEIPTS = CHECKPOINT / "medallion_remediation/GOLD_SYNC_RECEIPTS.json"
SANITIZED = CHECKPOINT / "local_elt_pilot_phase10b/real-pilot/inputs/sanitized-extended"
UNSIGNED = PHASE11 / "claude_gcp_standardization_20261209/14_GCP_UNSIGNED_PACKAGES/E000"
OWNER_FP = "76b97f1cdcfd95d73cf02c0998bde331586fa350635718d2c7f4d87d01ceb35a"
DEST = {"corpus/": "corpus/", "catalog/": "corpus/controls/sl26-historical-v1/", "queries.jsonl": "queries/e000-dev/queries.jsonl",
        "pipeline.json": "approvals/e000-gcp-epoch8/pipeline.json", "approval.signed.json": "approvals/e000-gcp-epoch8/e000-gcp.epoch8.signed.json"}


def gcs_name(staged):
    for prefix, dest in DEST.items():
        if staged == prefix or staged.startswith(prefix):
            return dest + staged[len(prefix):] if prefix.endswith("/") else dest
    raise KeyError(staged)


def build():
    """Return {staged_name: bytes} plus the control evidence. Every check mirrors e000_gcp.controls()."""
    files, ev = {}, {}
    unsigned = (UNSIGNED / "allowlist-v2.unsigned.json").read_bytes()
    assert unsigned == canonical_json(json.loads(unsigned)) and sha256_hex(unsigned) == REAL["payload_sha256"]
    payload = AllowlistPayload.model_validate_json(unsigned)
    marker = reconstruct_local_gold_marker(RECEIPTS.read_bytes())
    catalog = load_gold_catalogs(SNAPSHOT, marker, HISTORICAL_V1.marker_generation)["EXTENDED_INTERNAL"]
    manifest, base, original = integration_controls(catalog, issued_at=payload.issued_at, expires_at=payload.expires_at, epoch=REAL["epoch"])
    raw_manifest = manifest_bytes(manifest)
    config = e000_config(base)
    ev["payload_sha256"] = sha256_hex(unsigned)
    ev["manifest_sha256"] = sha256_hex(raw_manifest)
    ev["pipeline_config_hash"] = config.config_hash
    ev["entries_equal_catalog_projection"] = payload.entries == original.entries and payload.parsers == original.parsers
    ev["binding"] = payload.binding.model_dump(mode="json")
    assert ev["manifest_sha256"] == REAL["manifest_sha256"] == payload.binding.manifest_sha256
    assert ev["pipeline_config_hash"] == REAL["pipeline_config_hash"] == payload.binding.pipeline_config_hash
    assert (UNSIGNED / "pipeline.json").read_bytes() == canonical_json(config.model_dump(mode="json"))
    assert ev["entries_equal_catalog_projection"] and len(manifest.documents) == REAL["documents"] == 105
    assert payload.binding.index_id == REAL["index_id"] and payload.allowlist_id == REAL["allowlist_id"]
    assert payload.corpus_label == catalog.elt_corpus_label == REAL["corpus_label"] and payload.remote_embedding is None
    files[f"corpus/{payload.binding.manifest_key}"] = raw_manifest
    for e in payload.entries:
        data = (SANITIZED / Path(e.input_ref).name).read_bytes()
        assert sha256_hex(data) == e.sha256, f"sanitized bytes differ: {e.document_id}"
        files[f"corpus/{e.input_ref}"] = data
    assert len(list(SANITIZED.iterdir())) == 105
    for name in sorted(REAL_CATALOG):
        files[f"catalog/{name}"] = (RECEIPTS if name == "GOLD_SYNC_RECEIPTS.json" else SNAPSHOT / name).read_bytes()
    from e000_execution import evidence_inputs  # pinned frozen projection; only question text + groups are kept
    dev, _qrels, proj = evidence_inputs({e.document_id for e in payload.entries})
    del _qrels
    files["queries.jsonl"] = b"".join(canonical_json({"qid": q, "question": t, "groups": g}) + b"\n" for q, (t, g) in dev.items())
    assert len(dev) == REAL["queries"] == 73
    files["pipeline.json"] = canonical_json(config.model_dump(mode="json"))
    ev["queries_sha256"] = sha256_hex(files["queries.jsonl"])
    ev["query_source_projection_sha256"] = proj
    ev["query_fields"] = sorted({k for line in files["queries.jsonl"].splitlines() for k in json.loads(line)})
    # Content screen: none of the upload set may carry QREL rows, Gold answers, Val/Test questions or RAW bytes.
    banned_keys = {"answer", "gold_answer", "answers", "qrels", "relevance", "lineage", "required_source_ids", "frozen_split"}
    for name, data in files.items():
        if name.endswith(".jsonl"):
            for line in data.splitlines():
                assert not banned_keys & set(json.loads(line)), f"banned field in {name}"
    ev["banned_field_screen"] = sorted(banned_keys)
    return files, ev


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--upload", action="store_true")
    ap.add_argument("--signed", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    files, ev = build()
    plan = {n: {"gcs_object": gcs_name(n), "sha256": sha256_hex(d), "bytes": len(d)} for n, d in sorted(files.items())}
    counts = {"corpus_documents": sum(n.startswith("corpus/sanitized-extended/") and not n.endswith("/manifest.json") for n in plan), "manifest": 1,
              "release_controls": sum(n.startswith("catalog/") for n in plan), "queries": REAL["queries"], "pipeline": 1}
    if args.check:
        args.out.write_text(json.dumps({"status": "PREUPLOAD_CONTROLS_PASS", "controls": ev, "counts": counts, "planned_objects": plan,
                                        "not_uploaded": "approval.signed.json (owner signature pending)",
                                        "upload_performed": False}, indent=1, sort_keys=True), "utf-8")
        print(json.dumps({"status": "PREUPLOAD_CONTROLS_PASS", "counts": counts}))
        return
    # --upload: only with the owner-signed envelope whose payload is byte-identical to the approved digest.
    from sarag.jobs.admission import trusted_keys, verify_allowlist
    signed = args.signed.read_bytes()
    pub = json.loads((Path(__file__).resolve().parents[1] / "evidence/e000_real/trust/trusted_keys.json").read_bytes())["keys"][0]
    v = verify_allowlist(signed, trusted_keys(pub), corpus_label=REAL["corpus_label"], min_epoch=REAL["epoch"])
    assert v.digest == REAL["payload_sha256"] and v.key_id == "owner-research-v1"
    files["approval.signed.json"] = signed
    receipt = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in sorted(files.items()):
            p = Path(tmp) / "f"
            p.write_bytes(data)
            obj = gcs_name(name)
            subprocess.run(["gcloud", "storage", "cp", "--no-clobber", str(p), f"gs://{BUCKET}/{obj}"], check=True, capture_output=True)
            meta = json.loads(subprocess.run(["gcloud", "storage", "objects", "describe", f"gs://{BUCKET}/{obj}", "--format=json"],
                                             check=True, capture_output=True, text=True).stdout)
            receipt[name] = {"object": obj, "generation": int(meta["generation"]), "sha256": sha256_hex(data), "bytes": len(data)}
    pins = {"schema": "sl26-e000-input-pins-v1", "mode": "real", "objects": receipt}
    args.out.write_text(json.dumps(pins, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({"uploaded": len(receipt)}))


if __name__ == "__main__":
    main()

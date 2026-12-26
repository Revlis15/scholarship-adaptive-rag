"""Re-verify the 11 GCP unsigned packages and write the full digest register (no digest shortening).
Run from phase11_research_initialization with the E000 venv: .venv-e000/Scripts/python.exe -I <this>"""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path("../../../ScholarLens-Phase11-Local/src").resolve()))
from sarag.contracts.ids import canonical_json
from sarag.jobs.admission import AllowlistPayload
from sarag.pipeline.config import PipelineConfig
root = Path("claude_gcp_standardization_20261209/14_GCP_UNSIGNED_PACKAGES")
reg = json.load(open(root / "GCP_PACKAGE_REGISTER.json", encoding="utf-8"))
rows, ok = [], True
for r in reg:
    e, d = r["experiment"], root / r["experiment"]
    raw = (d / "allowlist-v2.unsigned.json").read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    canon = raw == canonical_json(json.loads(raw))
    p = AllowlistPayload.model_validate_json(raw)
    pipe = PipelineConfig.model_validate_json((d / "pipeline.json").read_bytes())
    good = (sha == r["payload_sha256"] and canon and pipe.config_hash == p.binding.pipeline_config_hash
            and p.binding.index_id == r["cloud_index_id"] and p.remote_embedding is None and len(p.entries) == 105)
    ok &= good
    rows.append({"experiment": e, "planned_execution_id": f"gcp-{e.lower()}-a1", "index_id": p.binding.index_id,
                 "allowlist_id": p.allowlist_id, "manifest_key": p.binding.manifest_key, "manifest_sha256": p.binding.manifest_sha256,
                 "pipeline_config_hash": p.binding.pipeline_config_hash, "unsigned_payload_sha256": sha,
                 "model_id": pipe.embedding.model_id if pipe.embedding else None,
                 "model_revision": pipe.embedding.revision if pipe.embedding else None,
                 "execution_profile": r["execution_profile"], "precision": r["precision"], "parent": r.get("parent_cloud"),
                 "epoch": p.approval_epoch, "valid_from": p.issued_at.isoformat(), "valid_until": p.expires_at.isoformat(),
                 "corpus_label": p.corpus_label, "corpus_class": p.corpus_class, "namespace": p.namespace,
                 "documents": len(p.entries), "remote_embedding": p.remote_embedding, "canonical_file": canon, "verified": good})
Path("gcp_stage_a_20261209/12_GCP_PACKAGE_DIGEST_REGISTER.json").write_text(
    json.dumps({"verified_utc": "2026-12-09", "all_verified": ok, "packages": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
print("ALL_VERIFIED", ok, len(rows))
sys.exit(0 if ok else 1)

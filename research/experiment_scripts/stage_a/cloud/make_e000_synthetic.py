"""Build the synthetic E000@GCP input set (B1 harness verification). Synthetic corpus, catalog and queries; approvals
signed with EPHEMERAL synthetic keys generated here and discarded (never written). The owner key is not used.

usage: python make_e000_synthetic.py <out_dir>     (PYTHONPATH=<source 45816586>/src)
Writes <out_dir>/inputs/... (staged layout) and <out_dir>/ledger.v1.json, ledger.v2.json, trust.json, SUMMARY.json."""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "image" / "harness"))

from sarag.adapters.gold import GoldBinding, GoldCatalog  # noqa: E402
from sarag.contracts.ids import canonical_json, sha256_hex  # noqa: E402
from sarag.jobs.admission import RunBinding, generate_key, sign_allowlist  # noqa: E402
from sarag.jobs.gold_integration import integration_controls, manifest_bytes  # noqa: E402

VERSION = "synthetic-gcp-e000-b1"
KEY_ID = "synthetic-e000-b1"
INDEX = "sl26-gcp-e000-synthetic-b1"
ALLOW = "sl26-gcp-e000-synthetic-b1-allow"
EPOCH = 8
TOPICS = [
    ("Học bổng trao đổi mùa thu", "Synthetic exchange scholarship covers tuition for one semester and requires GPA 3.2."),
    ("Học bổng nghiên cứu sau đại học", "Synthetic graduate research grant pays a monthly stipend of 100 units for twelve months."),
    ("Hỗ trợ sinh viên khó khăn", "Synthetic hardship support is reviewed every quarter by a synthetic committee."),
    ("Chương trình thực tập quốc tế", "Synthetic internship programme accepts applications until 07/02/2099 at noon."),
    ("Học bổng tài năng trẻ", "Synthetic young talent award requires two recommendation letters and a portfolio."),
    ("Quy định gia hạn học bổng", "Synthetic renewal rule: holders keep the award if they complete thirty credits."),
]
QUERIES = [
    ("SYN-Q01", "Học bổng trao đổi yêu cầu GPA bao nhiêu?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q02", "How much is the monthly research stipend?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q03", "Hạn nộp hồ sơ thực tập quốc tế là khi nào?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q04", "What documents does the young talent award need?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q05", "Điều kiện gia hạn học bổng là gì?", ["answer_kind:synthetic", "cohort:synthetic"]),
]


def document(i, title, fact):
    filler = (f"{title}. {fact} Đây là văn bản tổng hợp dùng cho kiểm thử, không phải dữ liệu thật. "
              f"This paragraph is synthetic filler for chunking checks number {i}. ") * 9
    blocks = [{"kind": "heading", "text": title, "locator": {"page": 1, "bbox": [10, 10, 300, 30], "unit": "pdf_points"}},
              {"kind": "paragraph", "text": fact + " " + filler, "locator": {"page": 1, "bbox": [10, 40, 500, 700], "unit": "pdf_points"}},
              {"kind": "paragraph", "text": filler, "locator": {"page": 2, "bbox": [10, 40, 500, 700], "unit": "pdf_points"}}]
    return canonical_json({"source_id": f"SYNDOC-{i:03d}", "edition": f"synthetic-edition-{i}", "blocks": blocks})


def main():
    out = Path(sys.argv[1])
    inputs = out / "inputs"
    from e000_gcp import e000_config  # same function the runtime uses
    docs = {f"SYNDOC-{i:03d}": document(i, t, f) for i, (t, f) in enumerate(TOPICS, 1)}
    bindings = [{"document_id": d, "edition": f"synthetic-edition-{int(d[-3:])}", "sha256": sha256_hex(b),
                 "input_ref": f"sanitized-extended/{d}.json", "bytes": len(b), "research_admission": "APPROVED_INTERNAL",
                 "privacy": "APPROVED_FOR_EXACT_SANITIZED_BYTES", "publication": "PENDING_SEPARATE"} for d, b in docs.items()]
    spec = {"snapshot_version": VERSION, "approval_digest": sha256_hex(b"synthetic-gcp-e000-b1-catalog"), "bindings": bindings}
    catalog = GoldCatalog(VERSION, "EXTENDED_INTERNAL", spec["approval_digest"], {b["document_id"]: GoldBinding(**b) for b in bindings})
    now = datetime.now(UTC).replace(microsecond=0)
    issued, expires = now - timedelta(hours=1), now + timedelta(days=4)
    manifest, base, original = integration_controls(catalog, issued_at=issued, expires_at=expires, epoch=EPOCH)
    raw_manifest = manifest_bytes(manifest)
    config = e000_config(base)
    priv, pub = generate_key()
    other_priv, _ = generate_key()

    def payload(allowlist_id=ALLOW, index_id=INDEX, iss=issued, exp=expires):
        p = original.model_copy(update={"allowlist_id": allowlist_id, "issued_at": iss, "expires_at": exp,
                                        "binding": RunBinding(manifest_key=original.binding.manifest_key,
                                                              manifest_sha256=sha256_hex(raw_manifest),
                                                              pipeline_config_hash=config.config_hash, index_id=index_id)})
        return p.model_dump(mode="json", by_alias=True)

    files = {
        "approval.signed.json": sign_allowlist(payload(), priv, KEY_ID),
        "negatives/expired.signed.json": sign_allowlist(payload(iss=now - timedelta(days=5), exp=now - timedelta(days=1)), priv, KEY_ID),
        "negatives/untrusted.signed.json": sign_allowlist(payload(), other_priv, KEY_ID),
        "negatives/revoked_target.signed.json": sign_allowlist(payload(allowlist_id=ALLOW + "-revoked"), priv, KEY_ID),
        "negatives/unsealed.signed.json": sign_allowlist(payload(allowlist_id=ALLOW + "-unsealed", index_id=INDEX + "-unsealed"), priv, KEY_ID),
        "pipeline.json": canonical_json(config.model_dump(mode="json")),
        "queries.jsonl": b"".join(canonical_json({"qid": q, "question": t, "groups": g}) + b"\n" for q, t, g in QUERIES),
        "catalog/synthetic_catalog.json": canonical_json(spec),
        f"corpus/{original.binding.manifest_key}": raw_manifest,
        **{f"corpus/sanitized-extended/{d}.json": b for d, b in docs.items()},
    }
    del priv, other_priv  # never persisted
    approval_digest = sha256_hex(json.dumps(payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())
    from sarag.jobs.admission import verify_allowlist, trusted_keys
    v = verify_allowlist(files["approval.signed.json"], trusted_keys(f"{KEY_ID}={pub}"), corpus_label=catalog.elt_corpus_label, min_epoch=EPOCH)
    expect = {"payload_sha256": v.digest, "allowlist_id": ALLOW, "index_id": INDEX, "manifest_sha256": sha256_hex(raw_manifest),
              "pipeline_config_hash": config.config_hash, "corpus_label": catalog.elt_corpus_label, "epoch": EPOCH,
              "documents": len(docs), "queries": len(QUERIES)}
    files["synthetic_expect.json"] = canonical_json(expect)
    for name, data in files.items():
        (inputs / name).parent.mkdir(parents=True, exist_ok=True)
        (inputs / name).write_bytes(data)
    trust = canonical_json({"schema": "sl26-trust-anchor-v1", "keys": [f"{KEY_ID}={pub}"], "purpose": "synthetic B1 harness verification only"})
    (out / "trust.json").write_bytes(trust)
    revoke_probe = {"kind": "ALLOWLIST", "value": ALLOW + "-revoked", "reason": "synthetic negative: revoked approval"}
    (out / "ledger.v1.json").write_bytes(canonical_json({"schema": "sl26-revocation-ledger-v1", "entries": [revoke_probe]}))
    (out / "ledger.v2.json").write_bytes(canonical_json({"schema": "sl26-revocation-ledger-v1", "entries": [
        revoke_probe, {"kind": "ALLOWLIST", "value": ALLOW, "reason": "synthetic live revocation after restore"}]}))
    (out / "SUMMARY.json").write_bytes(canonical_json({"expect": expect, "key_id": KEY_ID, "public_key": pub,
                                                       "private_keys_persisted": False, "issued_at": issued.isoformat(),
                                                       "expires_at": expires.isoformat(), "files": {n: sha256_hex(d) for n, d in files.items()},
                                                       "approval_digest_check": approval_digest == v.digest}))
    print(json.dumps(expect))


if __name__ == "__main__":
    main()

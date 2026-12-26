"""Build the synthetic input sets for the B2 unified harness (synthetic E2E). Synthetic corpus, catalog and queries; every
approval is signed with an EPHEMERAL synthetic key generated here and discarded (never written). The owner key is not used.

One shared synthetic catalog (so parent chunk sets are reusable) and 11 sets:
  sets/E000/   synthetic parent for E001L/E002R, run by the unchanged e000 mode (e000_gcp.py synthetic)
  sets/<EXP>/  one per experiment of 70_STAGE_A_SIGNING_REGISTER, run by the exp mode (exp_gcp.py synthetic)
Each set's pipeline is produced by the same functions as the runtime (e000_config + derive_config); its hash must equal
the owner-signed pipeline hash of the experiment. Documents carry explicit headings (h1/h2), HTML table rows and
heading-free documents so that fixed, overlap and section-aware chunking are all exercised.

usage: python make_b2_synthetic.py <out_dir>     (PYTHONPATH=<source 45816586>/src)"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

HARNESS = Path(__file__).resolve().parents[1] / "image" / "harness"
sys.path.insert(0, str(HARNESS))

from sarag.adapters.gold import GoldBinding, GoldCatalog  # noqa: E402
from sarag.adapters.parsers.gold_json import GoldJsonImporter  # noqa: E402
from sarag.contracts.ids import canonical_json, sha256_hex  # noqa: E402
from sarag.jobs.admission import RunBinding, generate_key, sign_allowlist, trusted_keys, verify_allowlist  # noqa: E402
from sarag.jobs.elt import parser_key  # noqa: E402
from sarag.jobs.gold_integration import integration_controls, manifest_bytes  # noqa: E402

from e000_gcp import e000_config  # noqa: E402
from exp_config import EXPERIMENTS, derive_config  # noqa: E402
from gold_structure import GoldStructuralJsonImporter  # noqa: E402

VERSION = "synthetic-gcp-b2"
KEY_ID = "synthetic-b2"
EPOCH = 8
TOPICS = [
    ("Học bổng trao đổi mùa thu", "Synthetic exchange scholarship covers tuition for one semester and requires GPA 3.2.", "pdf_h"),
    ("Học bổng nghiên cứu sau đại học", "Synthetic graduate research grant pays a monthly stipend of 100 units for twelve months.", "html_table"),
    ("Hỗ trợ sinh viên khó khăn", "Synthetic hardship support is reviewed every quarter by a synthetic committee.", "plain"),
    ("Chương trình thực tập quốc tế", "Synthetic internship programme accepts applications until 07/02/2099 at noon.", "pdf_h"),
    ("Học bổng tài năng trẻ", "Synthetic young talent award requires two recommendation letters and a portfolio.", "html_table"),
    ("Quy định gia hạn học bổng", "Synthetic renewal rule: holders keep the award if they complete thirty credits.", "plain"),
]
QUERIES = [
    ("SYN-Q01", "Học bổng trao đổi yêu cầu GPA bao nhiêu?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q02", "How much is the monthly research stipend?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q03", "Hạn nộp hồ sơ thực tập quốc tế là khi nào?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q04", "What documents does the young talent award need?", ["answer_kind:synthetic", "cohort:synthetic"]),
    ("SYN-Q05", "Điều kiện gia hạn học bổng là gì?", ["answer_kind:synthetic", "cohort:synthetic"]),
]


def _pdf(page, y):
    return {"page": page, "bbox": [10, y, 500, y + 200], "unit": "pdf_points"}


def document(i, title, fact, shape):
    filler = (f"{title}. {fact} Đây là văn bản tổng hợp dùng cho kiểm thử, không phải dữ liệu thật. "
              f"This paragraph is synthetic filler for chunking checks number {i}. ") * 5
    if shape == "pdf_h":
        blocks = [{"kind": "h1", "text": title, "locator": _pdf(1, 10)},
                  {"kind": "paragraph", "text": fact + " " + filler, "locator": _pdf(1, 220)},
                  {"kind": "h2", "text": f"Điều kiện và hồ sơ {i}", "locator": _pdf(2, 10)},
                  {"kind": "paragraph", "text": filler, "locator": _pdf(2, 220)},
                  {"kind": "h2", "text": f"Quyền lợi {i}", "locator": _pdf(3, 10)},
                  {"kind": "paragraph", "text": "Synthetic benefit section. " + filler, "locator": _pdf(3, 220)}]
    elif shape == "html_table":
        rows = [{"kind": "tr", "text": f"Hạng mục {r} | Giá trị giả lập {r * 10} đơn vị | {fact}",
                 "locator": f"/html/body/table[1]/tr[{r}]"} for r in range(1, 9)]
        blocks = ([{"kind": "h1", "text": title, "locator": "/html/body/h1[1]"},
                   {"kind": "paragraph", "text": fact + " " + filler, "locator": "/html/body/p[1]"}]
                  + rows + [{"kind": "h2", "text": f"Ghi chú {i}", "locator": "/html/body/h2[1]"},
                            {"kind": "paragraph", "text": filler, "locator": "/html/body/p[2]"}])
    else:  # no explicit heading: section:UNKNOWN
        blocks = [{"kind": "paragraph", "text": title + ". " + fact + " " + filler, "locator": _pdf(1, 10)},
                  {"kind": "paragraph", "text": filler, "locator": _pdf(2, 10)}]
    return canonical_json({"source_id": f"SYNDOC-{i:03d}", "edition": f"synthetic-edition-{i}", "blocks": blocks})


def main():
    out = Path(sys.argv[1])
    docs = {f"SYNDOC-{i:03d}": document(i, t, f, s) for i, (t, f, s) in enumerate(TOPICS, 1)}
    bindings = [{"document_id": d, "edition": f"synthetic-edition-{int(d[-3:])}", "sha256": sha256_hex(b),
                 "input_ref": f"sanitized-extended/{d}.json", "bytes": len(b), "research_admission": "APPROVED_INTERNAL",
                 "privacy": "APPROVED_FOR_EXACT_SANITIZED_BYTES", "publication": "PENDING_SEPARATE"} for d, b in docs.items()]
    spec = {"snapshot_version": VERSION, "approval_digest": sha256_hex(b"synthetic-gcp-b2-catalog"), "bindings": bindings}
    catalog = GoldCatalog(VERSION, "EXTENDED_INTERNAL", spec["approval_digest"], {b["document_id"]: GoldBinding(**b) for b in bindings})
    now = datetime.now(UTC).replace(microsecond=0)
    issued, expires = now - timedelta(hours=1), now + timedelta(days=4)
    manifest, base, original = integration_controls(catalog, issued_at=issued, expires_at=expires, epoch=EPOCH)
    raw_manifest = manifest_bytes(manifest)
    e000 = e000_config(base)
    priv, pub = generate_key()
    other_priv, _ = generate_key()
    keys = trusted_keys(f"{KEY_ID}={pub}")
    gold_key = parser_key(GoldJsonImporter(catalog))
    struct_key = parser_key(GoldStructuralJsonImporter(catalog))
    shared = {
        "queries.jsonl": b"".join(canonical_json({"qid": q, "question": t, "groups": g}) + b"\n" for q, t, g in QUERIES),
        "catalog/synthetic_catalog.json": canonical_json(spec),
        f"corpus/{original.binding.manifest_key}": raw_manifest,
        **{f"corpus/sanitized-extended/{d}.json": b for d, b in docs.items()},
    }

    def payload(allow, index, config, pkey, iss=issued, exp=expires):
        p = original.model_copy(update={"allowlist_id": allow, "issued_at": iss, "expires_at": exp, "parsers": {"application/json": pkey},
                                        "binding": RunBinding(manifest_key=original.binding.manifest_key,
                                                              manifest_sha256=sha256_hex(raw_manifest),
                                                              pipeline_config_hash=config.config_hash, index_id=index)})
        return p.model_dump(mode="json", by_alias=True)

    sets, summary, revoked = {}, {}, []
    plan = [("E000", None)] + [(e, EXPERIMENTS[e]) for e in EXPERIMENTS]
    for eid, exp in plan:
        index = f"sl26-gcp-{eid.lower()}-synthetic-b2"
        allow = index + "-allow"
        config = e000 if exp is None else derive_config(e000, eid)
        pkey = struct_key if exp and exp["parser"] == "structure" else gold_key
        files = {
            "approval.signed.json": sign_allowlist(payload(allow, index, config, pkey), priv, KEY_ID),
            "negatives/expired.signed.json": sign_allowlist(payload(allow, index, config, pkey, now - timedelta(days=5),
                                                                    now - timedelta(days=1)), priv, KEY_ID),
            "negatives/untrusted.signed.json": sign_allowlist(payload(allow, index, config, pkey), other_priv, KEY_ID),
            "negatives/revoked_target.signed.json": sign_allowlist(payload(allow + "-revoked", index, config, pkey), priv, KEY_ID),
            "negatives/unsealed.signed.json": sign_allowlist(payload(allow + "-unsealed", index + "-unsealed", config, pkey), priv, KEY_ID),
            "pipeline.json": canonical_json(config.model_dump(mode="json")),
            **shared,
        }
        v = verify_allowlist(files["approval.signed.json"], keys, corpus_label=catalog.elt_corpus_label, min_epoch=EPOCH)
        expect = {"payload_sha256": v.digest, "allowlist_id": allow, "index_id": index, "manifest_sha256": sha256_hex(raw_manifest),
                  "pipeline_config_hash": config.config_hash, "corpus_label": catalog.elt_corpus_label, "epoch": EPOCH,
                  "documents": len(docs), "queries": len(QUERIES)}
        if exp is not None:
            assert config.config_hash == exp["pipeline_config_hash"], f"{eid}: synthetic pipeline differs from the signed pipeline"
            expect |= {"experiment": eid, "synthetic": True}
            if exp["parent"]:
                par = summary[exp["parent"]]["expect"]
                expect["parent_pins"] = {k: par[k] for k in ("payload_sha256", "allowlist_id", "index_id", "pipeline_config_hash")}
        files["synthetic_expect.json"] = canonical_json(expect)
        sets[eid] = files
        revoked.append({"kind": "ALLOWLIST", "value": allow + "-revoked", "reason": "synthetic negative: revoked approval"})
        summary[eid] = {"expect": expect, "parser_key": pkey, "files": {n: sha256_hex(d) for n, d in files.items()}}
    del priv, other_priv  # never persisted
    for eid, files in sets.items():
        for name, data in files.items():
            target = out / "sets" / eid / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    trust = canonical_json({"schema": "sl26-trust-anchor-v1", "keys": [f"{KEY_ID}={pub}"], "purpose": "synthetic B2 harness verification only"})
    (out / "trust.json").write_bytes(trust)
    (out / "ledger.json").write_bytes(canonical_json({"schema": "sl26-revocation-ledger-v1", "entries": revoked}))
    live = [{"kind": "ALLOWLIST", "value": summary[e]["expect"]["allowlist_id"], "reason": "synthetic live revocation after restore"}
            for e in ("E004M", "E021H")]
    (out / "ledger-revoked.json").write_bytes(canonical_json({"schema": "sl26-revocation-ledger-v1", "entries": revoked + live}))
    (out / "SUMMARY.json").write_bytes(canonical_json({"sets": summary, "key_id": KEY_ID, "public_key": pub, "private_keys_persisted": False,
                                                       "issued_at": issued.isoformat(), "expires_at": expires.isoformat(),
                                                       "gold_parser_key": gold_key, "structure_parser_key": struct_key}))
    print(json.dumps({e: s["expect"]["pipeline_config_hash"][:12] for e, s in summary.items()}))


if __name__ == "__main__":
    main()

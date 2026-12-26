"""B4 approved-configuration recomputation (local, offline; no database, no Docker, no QREL, no official run).

For one experiment, rebuild from the frozen sanitized corpus and the signed pipeline exactly what the runtime chunked:
  catalog -> manifest (integration_controls) -> derive_config(E000 pipeline, eid) == signed pipeline hash and bytes
  parser (gold JSON, or the vendored structural parser pinned by git blob) -> segments -> make_chunker(config.chunking)
Reports chunk_ids_sha256 (same formula as the runtime receipt), chunk count, per-document distribution, character
lengths, section scopes (section-aware), overlap/locator properties, and per-chunk token counts with the tokenizer whose
bytes are pinned against the runtime model-cache receipt (truncation = count > max_seq_length, runtime definition).

This is CONFIGURATION verification (class A) for experiments without a local reference; it is not replication.
Validated before B4 on E004M (fresh BGE fixed 1200/0) and E001 (structural, e5) against their official GCP receipts.

usage: python -s b4_config_check.py <EXP> --tokenizer-dir <dir> --model-cache <b0_model_cache.json> --out out.json"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PH = HERE.parent
CHECKPOINT = PH.parent
sys.path.insert(0, str(HERE / "image" / "harness"))

import e000_gcp as base  # noqa: E402  (offline env before torch/transformers)
from exp_config import EXPERIMENTS, GOLD_PARSER_KEY, STRUCTURE_BLOB, STRUCTURE_PARSER_KEY, derive_config  # noqa: E402
from sarag.adapters.gold_release import HISTORICAL_V1, load_gold_catalogs, reconstruct_local_gold_marker  # noqa: E402
from sarag.adapters.parsers.gold_json import GoldJsonImporter  # noqa: E402
from sarag.contracts.ids import canonical_json, sha256_hex  # noqa: E402
from sarag.jobs.admission import AllowlistPayload  # noqa: E402
from sarag.jobs.elt import parser_key  # noqa: E402
from sarag.jobs.gold_integration import integration_controls  # noqa: E402
from sarag.pipeline.chunkers import Segment, make_chunker  # noqa: E402

SNAPSHOT = CHECKPOINT / "dataset_final_acceptance/frozen_evaluation" / HISTORICAL_V1.version
RECEIPTS = CHECKPOINT / "medallion_remediation/GOLD_SYNC_RECEIPTS.json"
SANITIZED = CHECKPOINT / "local_elt_pilot_phase10b/real-pilot/inputs/sanitized-extended"
UNSIGNED = PH / "claude_gcp_standardization_20261209/14_GCP_UNSIGNED_PACKAGES"
TOKENIZER_FILES = ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model")


def git_blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def stats(xs):
    xs = sorted(xs)
    return {"count": len(xs), "min": xs[0], "max": xs[-1], "mean": sum(xs) / len(xs), "p50": xs[len(xs) // 2]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exp")
    ap.add_argument("--tokenizer-dir", type=Path, required=True)
    ap.add_argument("--model-cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    eid, spec = a.exp, EXPERIMENTS[a.exp]
    unsigned = (UNSIGNED / eid / "allowlist-v2.unsigned.json").read_bytes()
    assert sha256_hex(unsigned) == spec["payload_sha256"], "unsigned package differs from the signed digest"
    p = AllowlistPayload.model_validate_json(unsigned)
    marker = reconstruct_local_gold_marker(RECEIPTS.read_bytes())
    catalog = load_gold_catalogs(SNAPSHOT, marker, HISTORICAL_V1.marker_generation)["EXTENDED_INTERNAL"]
    manifest, cfg_base, _ = integration_controls(catalog, issued_at=p.issued_at, expires_at=p.expires_at, epoch=p.approval_epoch)
    config = derive_config(base.e000_config(cfg_base), eid)
    pipe = (UNSIGNED / eid / "pipeline.json").read_bytes()
    assert pipe == canonical_json(config.model_dump(mode="json")) and config.config_hash == spec["pipeline_config_hash"]
    if spec["parser"] == "structure":
        data = (HERE / "image" / "harness" / "gold_structure.py").read_bytes()
        assert git_blob(data) == STRUCTURE_BLOB, "vendored structural parser differs from the pinned commit"
        from gold_structure import GoldStructuralJsonImporter
        parser, want_key = GoldStructuralJsonImporter(catalog), STRUCTURE_PARSER_KEY
    else:
        parser, want_key = GoldJsonImporter(catalog), GOLD_PARSER_KEY
    pkey = parser_key(parser)
    assert pkey == want_key and p.parsers == {"application/json": pkey}, "signed parser key"
    emb = config.embedding
    runtime = json.loads(a.model_cache.read_bytes())["models"][emb.model_id]
    assert runtime["revision"] == emb.revision
    pinned = {}
    for f in TOKENIZER_FILES:
        q = a.tokenizer_dir / f
        if q.exists() or f in runtime["files"]:
            got = sha256_hex(q.read_bytes())
            assert got == runtime["files"][f]["sha256"], f"tokenizer file {f} differs from the runtime model cache"
            pinned[f] = got
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(str(a.tokenizer_dir), local_files_only=True)
    chunker = make_chunker(config.chunking)
    rows, per_doc, scopes, kinds = [], {}, Counter(), Counter()
    overlap_ok, locator_ok = 0, 0
    for doc in manifest.documents:
        raw = (SANITIZED / Path(doc.raw_key).name).read_bytes()
        assert sha256_hex(raw) == doc.sha256, f"sanitized bytes differ: {doc.document_id}"
        segments = parser.import_segments(raw, doc.document_id)
        segs = [Segment(s["text"], s["locator"], s["kind"], tuple(s["section_path"]), tuple(s.get("source_locators") or ()))
                for s in segments]
        kinds.update(s.kind for s in segs)
        chunks = chunker.chunk(doc.document_id, pkey, segs)
        per_doc[doc.document_id] = len(chunks)
        for c in chunks:
            ords = [loc["block_ordinal"] for loc in c.locators]
            locator_ok += bool(ords) and all(0 <= o < len(segs) for o in ords) and ords == sorted(ords)
            if config.chunking.strategy == "section_aware":
                paths = {tuple(segs[o].section_path) for o in ords}
                assert len(paths) == 1, "section-aware chunk crosses a section scope"
                scopes["UNKNOWN" if next(iter(paths))[0] == "section:UNKNOWN" else "EXPLICIT"] += 1
            rows.append(c)
        if config.chunking.overlap_chars:
            # consecutive fixed-size chunks of one document share the configured character overlap (where both are full)
            for x, y in zip(chunks, chunks[1:]):
                overlap_ok += x.text[-config.chunking.overlap_chars:] == y.text[:config.chunking.overlap_chars]
    ids = sorted(c.chunk_id for c in rows)
    assert len(set(ids)) == len(ids)
    lengths = [len(t) for t in tok([emb.passage_prefix + c.text for c in rows], truncation=False)["input_ids"]]
    truncated = sorted(({"chunk_id": c.chunk_id, "text_sha256": c.text_sha256, "tokens_before_truncation": n}
                        for c, n in zip(rows, lengths) if n > emb.max_seq_length), key=lambda t: t["chunk_id"])
    multi = sum(1 for n in per_doc.values() if n > 1)
    out = {"schema": "sl26-b4-config-recompute-v1", "experiment": eid, "payload_sha256": spec["payload_sha256"],
           "pipeline_config_hash": config.config_hash, "chunking": config.chunking.model_dump(mode="json"),
           "chunking_hash": config.chunking.config_hash, "parser_key": pkey,
           "parser": "structural (vendored, git blob " + STRUCTURE_BLOB + ")" if spec["parser"] == "structure" else "gold_json",
           "documents": len(manifest.documents), "chunks": len(rows), "chunk_ids_sha256": sha256_hex(canonical_json(ids)),
           "chunk_set_sha256": sha256_hex("\n".join(f"{c.chunk_id}|{c.text_sha256}" for c in sorted(rows, key=lambda c: c.chunk_id)).encode()),
           "chunks_per_document": stats(list(per_doc.values())), "documents_with_multiple_chunks": multi,
           "chunk_characters": stats([len(c.text) for c in rows]), "segment_kinds": dict(sorted(kinds.items())),
           "section_scopes": dict(scopes) if config.chunking.strategy == "section_aware" else None,
           "locators_valid_ordered": locator_ok, "overlap_pairs_exact": overlap_ok if config.chunking.overlap_chars else None,
           "overlap_pairs_total": sum(max(0, n - 1) for n in per_doc.values()) if config.chunking.overlap_chars else None,
           "model_id": emb.model_id, "revision": emb.revision, "dimension": emb.dimension, "max_seq_length": emb.max_seq_length,
           "passage_prefix": emb.passage_prefix, "tokenizer_files_sha256": pinned, "tokenizer_class": type(tok).__name__,
           "truncation_side": tok.truncation_side, "padding_side": tok.padding_side,
           "policy": "count > max_seq_length; runtime encodes with truncation to max_seq_length",
           "document_input_tokens": stats(lengths), "token_count_max": max(lengths), "truncated": truncated,
           "truncated_count": len(truncated)}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({k: out[k] for k in ("experiment", "chunks", "chunk_ids_sha256", "truncated_count", "token_count_max",
                                          "section_scopes", "overlap_pairs_exact", "overlap_pairs_total")}))


if __name__ == "__main__":
    main()

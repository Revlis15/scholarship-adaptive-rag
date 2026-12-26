"""SL26-RP1-BR5-PROFILE-V1: B-R5 offline token profiling and chunk-set build (no model weights, no cloud). Dev only.

1. Re-parses the frozen Extended corpus (the exact E004M@GCP staged catalog + corpus objects, generation/sha256-pinned) with
   the Stage A GoldJsonImporter and re-chunks it with the E004M fixed-size config: the chunk-ID set must equal the sealed
   vpzbb set (chunk_ids_sha256) -- proof that the local parse is the control's parse.
2. Counts the E004M chunks with the pinned BGE-M3 tokenizer (57aacf85) as the embedder sees them; locates the truncated
   chunk(s) (document, segments, tail size) and the Dev queries that judge that document (QREL read here, offline only).
3. Builds the TOK512 chunk set (TokenWindowChunker 510+2 / 64) twice (determinism) and checks provenance: chunk text = the
   stripped source slice, locators = segments touched, every non-whitespace character covered, no cross-document text, no
   empty chunk, unique IDs, final-text token count <= 512 with special tokens.
4. Writes chunks.jsonl (the pinned cloud input: chunk text + provenance) and profile.json (no text).
Usage: br5_profile.py --inputs <staged dir> --pipeline <E004M pipeline.json> --tokenizer <dir> --out <new dir>
Env: PYTHONPATH=<worktree>/src, SL26_HARNESS=<worktree>/research/stage_a_harness. Never prints corpus or query text.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

HARNESS = Path(os.environ["SL26_HARNESS"])
sys.path.insert(0, str(HARNESS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

VERSION = "SL26-RP1-BR5-PROFILE-V1"
E004M = {"chunk_ids_sha256": "346c09f7ecd587d7cee01c1a5d634e05f90f4c4da0d6b77d69691b1e6489ee0a", "chunks": 438,
         "pipeline_sha256": None}
E021O = {"chunks": 469, "document_input_tokens": {"count": 469, "max": 617, "mean": 272.95095948827293, "min": 42,
                                                  "p50": 278.0, "p95": 351.0}, "truncated_chunks": 1}
TOKENIZER_FILES = {"tokenizer.json": "21106b6d7dab2952", "sentencepiece.bpe.model": "cfc8146abe2a0488",
                   "special_tokens_map.json": "8c785abebea9ae32", "tokenizer_config.json": "a62b2b6784f99025"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def padded(lengths: list, batch: int = 4) -> int:
    return sum(max(lengths[i:i + batch]) * len(lengths[i:i + batch]) for i in range(0, len(lengths), batch))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", type=Path, required=True)
    ap.add_argument("--pipeline", type=Path, required=True)
    ap.add_argument("--tokenizer", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--control-out", type=Path, help="optional: write the E004M chunk rows (local parity fixture)")
    a = ap.parse_args()
    import cloud_smoke as CS
    for n, (_, digest, size) in ((n, v) for n, v in CS.BGE_M3["files"].items() if n in TOKENIZER_FILES):
        if sha((a.tokenizer / n).read_bytes()) != digest:
            raise SystemExit(f"tokenizer file {n} differs from the BGE-M3 57aacf85 pin")
    import e000_gcp as base
    from exp_config import GOLD_PARSER_KEY, MANIFEST_SHA256
    from sarag.adapters.parsers.gold_json import GoldJsonImporter
    from sarag.contracts.ids import canonical_json
    from sarag.jobs.elt import SourceManifest, parser_key
    from sarag.pipeline.chunkers import Segment, make_chunker
    from sarag.pipeline.config import PipelineConfig
    from transformers import AutoTokenizer
    import token_chunker as TC

    tok = AutoTokenizer.from_pretrained(str(a.tokenizer), local_files_only=True)
    catalog = base.load_catalog(a.inputs, "real", None)
    raw_manifest = (a.inputs / "corpus" / "sanitized-extended" / "manifest.json").read_bytes()
    if sha(raw_manifest) != MANIFEST_SHA256:
        raise SystemExit("manifest digest")
    manifest = SourceManifest.model_validate_json(raw_manifest)
    parser = GoldJsonImporter(catalog)
    pkey = parser_key(parser)
    if pkey != GOLD_PARSER_KEY:
        raise SystemExit("parser key")
    config = PipelineConfig.model_validate_json(a.pipeline.read_bytes())
    if config.embedding.model_id != TC.TOKENIZER[0] or config.embedding.revision != TC.TOKENIZER[1] or \
            config.embedding.passage_prefix != "" or config.embedding.max_seq_length != 512 or config.chunking.strategy != "fixed_size":
        raise SystemExit("pipeline is not the E004M BGE-M3 fixed-size pipeline")
    control_chunker = make_chunker(config.chunking)
    tcfg = TC.TokenWindowConfig()
    tchunker = TC.TokenWindowChunker(tcfg, tok)

    def ntok(text: str) -> int:
        return len(tok(text, add_special_tokens=True, truncation=False)["input_ids"])

    docs, control, treat, treat2, problems = {}, [], [], [], []
    doc_tokens, windows_by_doc = {}, {}
    for doc in manifest.documents:
        data = (a.inputs / "corpus" / doc.raw_key).read_bytes()
        if sha(data) != doc.sha256:
            raise SystemExit(f"corpus digest {doc.document_id}")
        segs = [Segment(s["text"], s["locator"], s["kind"], tuple(s["section_path"]), tuple(s.get("source_locators") or ()))
                for s in parser.import_segments(data, doc.document_id)]
        text, owners = TC.document_text(segs)
        docs[doc.document_id] = (segs, text, owners)
        doc_tokens[doc.document_id] = len(tok(text, add_special_tokens=False, truncation=False)["input_ids"]) if text else 0
        control += control_chunker.chunk(doc.document_id, pkey, segs)
        wins = tchunker.windows(text)
        windows_by_doc[doc.document_id] = wins
        tc = tchunker.chunk(doc.document_id, pkey, segs)
        treat += tc
        treat2 += TC.TokenWindowChunker(tcfg, tok).chunk(doc.document_id, pkey, segs)
        # ---- provenance checks (per document)
        nonempty = [w for w in wins if text[w.start:w.end].strip()]
        if len(nonempty) != len(tc):
            problems.append(f"{doc.document_id}: window/chunk count")
            continue
        covered = [False] * len(text)
        for w, c in zip(nonempty, tc):
            if c.text != text[w.start:w.end].strip():
                problems.append(f"{c.chunk_id[:12]}: text is not the source slice")
            if c.locators != [segs[i].locator for i in sorted(set(owners[w.start:w.end]))]:
                problems.append(f"{c.chunk_id[:12]}: locators")
            if c.document_id != doc.document_id or c.text not in text:
                problems.append(f"{c.chunk_id[:12]}: cross-document")
            if ntok(c.text) != w.input_tokens or w.input_tokens > tcfg.max_input_tokens:
                problems.append(f"{c.chunk_id[:12]}: final-text tokens")
            for k in range(w.start, w.end):
                covered[k] = True
        lost = sum(1 for k, ch in enumerate(text) if not covered[k] and not ch.isspace())
        if lost:
            problems.append(f"{doc.document_id}: {lost} non-whitespace characters not covered")
        if text.strip() and not tc:
            problems.append(f"{doc.document_id}: document without chunks")
    ids = [c.chunk_id for c in control]
    control_ok = sha(canonical_json(sorted(ids))) == E004M["chunk_ids_sha256"] and len(ids) == E004M["chunks"]
    if not control_ok:
        raise SystemExit("local re-parse does not reproduce the sealed E004M chunk set")
    tids = [c.chunk_id for c in treat]
    if tids != [c.chunk_id for c in treat2]:
        problems.append("chunk IDs not deterministic")
    if len(set(tids)) != len(tids):
        problems.append("duplicate chunk IDs")
    if any(not c.text.strip() for c in treat):
        problems.append("empty chunk")
    dup_text = sum(n - 1 for n in Counter((c.document_id, c.text) for c in treat).values() if n > 1)
    # ---- E004M token counts (as embedded: passage_prefix "", special tokens included, no truncation)
    ctl_len = {c.chunk_id: ntok(c.text) for c in control}
    trunc = []
    import evaluate_research_rp1  # noqa: F401  sets the frozen evaluator paths (V5, Stage A scripts)
    import evaluate_exp_gcp as G
    grades = G.qrels()[0]
    for c in control:
        n = ctl_len[c.chunk_id]
        if n > 512:
            segs, text, owners = docs[c.document_id]
            enc = tok(c.text, add_special_tokens=True, truncation=False, return_offsets_mapping=True)
            cut_char = enc["offset_mapping"][511][0]  # first character of the first dropped token (position 512 = </s> slot)
            lost_segments = sorted({i for i in range(len(segs)) if segs[i].locator in c.locators})
            covering = [t.chunk_id[:12] for t in treat if t.document_id == c.document_id and c.text[cut_char:].strip()[:40] in t.text]
            trunc.append({"chunk_id": c.chunk_id, "document_id": c.document_id, "ordinal": c.ordinal, "input_tokens": n,
                          "tokens_dropped": n - 512, "chars": len(c.text), "chars_dropped": len(c.text) - cut_char,
                          "segment_kinds": dict(Counter(docs[c.document_id][0][i].kind for i in lost_segments)),
                          "segments": len(lost_segments),
                          "dev_queries_judging_document": sorted([q for q, g in grades.items() if g.get(c.document_id, 0) > 0]),
                          "dev_queries_judging_document_grades": sorted({g[c.document_id] for q, g in grades.items()
                                                                          if g.get(c.document_id, 0) > 0}),
                          "dropped_tail_present_in_tok512_chunk": covering})
    # ---- statistics
    by_doc_ctl = Counter(c.document_id for c in control)
    by_doc_tr = Counter(c.document_id for c in treat)
    tr_len = [ntok(c.text) for c in treat]
    content_tokens = sum(w.last_token - w.first_token for ws in windows_by_doc.values() for w in ws
                         if docs and True)
    total_doc_tokens = sum(doc_tokens.values())

    def pad_by_doc(chunks, lengths):
        out, i = 0, 0
        for d in [x.document_id for x in manifest.documents]:
            ls = [lengths[c.chunk_id] for c in chunks if c.document_id == d]
            out += padded([min(n, 512) for n in ls])
        return out
    tr_len_map = {c.chunk_id: n for c, n in zip(treat, tr_len)}
    prof = {
        "version": VERSION, "tokenizer": {"id": TC.TOKENIZER[0], "revision": TC.TOKENIZER[1], "files_match_pin": True},
        "config": {"strategy": tcfg.strategy, "max_input_tokens": tcfg.max_input_tokens, "content_tokens": tcfg.content_tokens,
                   "special_tokens": tcfg.special_tokens, "overlap_tokens": tcfg.overlap_tokens, "chunking_hash": tcfg.config_hash},
        "special_tokens_verified": {"empty_text_tokens": ntok(""), "bos": tok.bos_token, "eos": tok.eos_token},
        "corpus": {"documents": len(manifest.documents), "manifest_sha256": MANIFEST_SHA256, "parser_key": pkey,
                   "document_content_tokens": base.stats(list(doc_tokens.values())), "total_document_content_tokens": total_doc_tokens,
                   "documents_without_text": sum(1 for v in docs.values() if not v[1].strip())},
        "control_E004M": {"reproduced_sealed_chunk_set": control_ok, "chunks": len(control),
                          "input_tokens": base.stats(list(ctl_len.values())), "total_input_tokens": sum(ctl_len.values()),
                          "total_input_tokens_after_truncation": sum(min(n, 512) for n in ctl_len.values()),
                          "truncated_chunks": len(trunc), "truncated": trunc,
                          "chunks_per_document": base.stats(list(by_doc_ctl.values())),
                          "padded_tokens_batch4_by_document": pad_by_doc(control, ctl_len)},
        "secondary_E021O_from_receipt": E021O,
        "treatment_TOK512": {"chunks": len(treat), "input_tokens": base.stats(tr_len), "total_input_tokens": sum(tr_len),
                             "total_window_content_tokens": content_tokens,
                             "overlap_overhead_tokens": content_tokens - total_doc_tokens,
                             "overlap_overhead_share": (content_tokens - total_doc_tokens) / total_doc_tokens,
                             "chunks_over_limit": sum(n > 512 for n in tr_len), "max_input_tokens_seen": max(tr_len),
                             "windows_shrunk": sum(1 for ws in windows_by_doc.values() for w in ws
                                                   if w.last_token - w.first_token < tcfg.content_tokens and
                                                   w is not ws[-1]),
                             "chunks_per_document": base.stats(list(by_doc_tr.values())),
                             "documents_with_one_chunk": sum(1 for n in by_doc_tr.values() if n == 1),
                             "padded_tokens_batch4_by_document": pad_by_doc(treat, tr_len_map),
                             "duplicate_texts_within_document": dup_text,
                             "chunk_ids_sha256": sha(canonical_json(sorted(tids))), "deterministic_rebuild": tids == [c.chunk_id for c in treat2]},
        "per_document": {d: {"content_tokens": doc_tokens[d], "e004m_chunks": by_doc_ctl.get(d, 0), "tok512_chunks": by_doc_tr.get(d, 0)}
                         for d in sorted(docs)},
        "problems": problems, "status": "PASS" if not problems else "FAIL"}
    a.out.mkdir(parents=True, exist_ok=False)
    with (a.out / "chunks.jsonl").open("wb") as fh:
        for c, n in zip(treat, tr_len):
            w = [x for x in windows_by_doc[c.document_id] if docs[c.document_id][1][x.start:x.end].strip()][c.ordinal]
            fh.write(canonical_json({**c.to_json(), "char_start": w.start, "char_end": w.end, "input_tokens": n}) + b"\n")
    prof["chunks_jsonl_sha256"] = sha((a.out / "chunks.jsonl").read_bytes())
    if a.control_out:  # test fixture only (local container parity of the index/search path on the E004M chunks)
        with a.control_out.open("xb") as fh:
            for c in control:
                fh.write(canonical_json({**c.to_json(), "char_start": 0, "char_end": 0, "input_tokens": ctl_len[c.chunk_id]}) + b"\n")
    (a.out / "profile.json").write_text(json.dumps(prof, indent=1, sort_keys=True, default=str), "utf-8")
    brief = {k: prof[k] for k in ("status", "problems", "chunks_jsonl_sha256")}
    brief["control"] = {k: prof["control_E004M"][k] for k in ("reproduced_sealed_chunk_set", "chunks", "input_tokens",
                                                               "truncated_chunks", "padded_tokens_batch4_by_document",
                                                               "total_input_tokens")}
    brief["treatment"] = {k: v for k, v in prof["treatment_TOK512"].items()}
    brief["truncated"] = [{k: v for k, v in t.items() if k != "chunk_id"} for t in trunc]
    print(json.dumps(brief, indent=1, default=str))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())

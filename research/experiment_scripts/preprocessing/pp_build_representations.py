"""SL26-RP1-PP-REPR-V2: derived chunk representations for the preprocessing study (offline, 0 USD).

Every treatment keeps the E004M windows (FixedSizeChunker 1200/0, recovered exactly from the ordinal), so chunk
membership and document coverage equal the control; only the text given to the embedder changes. This isolates
the preprocessing effect from chunk-boundary effects (the chunking studies of Stage A/B are not repeated).

Arms (all deterministic, no LLM, no Gold/QREL input):
  P01  window-preserving cleaning: drop page-number-only blocks, PDF running header/footer blocks and blocks whose whole
       text is one navigation/share/related label (exact match, not a heading or table row, no digit); delete sanitation
       masks ([REDACTED_*], [*_WITHHELD] ...); collapse whitespace. (V2, review 16/12: the V1 substring rules also caught
       table rows, headings and programme list items with conditions/deadlines; they are no longer used.)
  P02  metadata header: "Tài liệu: <title>\nNăm: <years>\nMục: <governing heading>\n\n" + E004M text. Title omitted when it
       equals the source ID; years only from the title, else from an edition label that is not an audit/publication date
       stamp (HUST_PUBLICATION_AUDIT_*); nothing is inferred.
  P02P placebo for P02: same header format, fields taken from another document (seeded derangement).
  P03  table header context: chunks holding rows of a table whose first row lies outside the chunk get
       "Hàng đầu bảng: <first row>\n" before the E004M text.
  P06  P01 + P02 + P03 combined (header, table line, cleaned text).
Each output row follows the research_rp CHUNK_KEYS schema (``text`` = exact embedder input). A provenance sidecar
maps every derived chunk to its E004M parent and separates evidence text, cleaned text, metadata prefix and table
context. Corpus text stays local (never uploaded by this script, never committed).

Usage: python -I pp_build_representations.py <profile_json> <tokenizer_dir> <out_dir>
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import random
import re
import sys
import unicodedata
from pathlib import Path

PH = Path(r"D:\VSC\Đồ án 2026\SCHOLARLENS_CODEX_HANDOFF_20261123\local_execution_20261123\phase11_research_initialization")
SRC = Path(r"D:\VSC\Đồ án 2026\ScholarLens-Phase11-Gold-Structure\src")
FROZEN = PH.parent / "dataset_final_acceptance" / "frozen_evaluation" / "SL26-HISTORICAL-EVAL-FROZEN-V1"
DOCS = FROZEN / "research_corpus" / "documents"
CHUNKS = PH / "research_profile_20261215" / "stage_c" / "inputs" / "e004m_chunks.jsonl"
CHUNKS_SHA256 = "17c6a9a0"
WINDOW = 1200
PLACEBO_SEED = 20261216
ARMS = ("P01", "P02", "P02P", "P03", "P06")

NAV_EXACT = re.compile(r"(trang chủ|home|tin tức|news|giới thiệu|liên hệ|contact|contact us|đăng nhập|login|tìm kiếm|search|menu|"
                       r"sitemap|chia sẻ|share|in bài|print|bình luận|tin liên quan|bài viết liên quan|các tin khác|tin khác|"
                       r"xem thêm|read more|related posts|related articles|tin mới nhất|bài viết mới|đọc nhiều)", re.I)
NAV_KINDS_EXCLUDED = re.compile(r"h[1-6]|tr|th|td|metadata")
AUDIT_EDITION = re.compile(r"^HUST_PUBLICATION_AUDIT_", re.I)
NOISE_SHORT_V1_UNUSED = re.compile(r"^(trang chủ|home|tin tức|news|giới thiệu|liên hệ|contact|đăng nhập|login|tìm kiếm|search|menu|sitemap)\b"
                         r"|(trang chủ|home)\s*(»|>|/|›)"
                         r"|\b(chia sẻ|share|facebook|twitter|linkedin|zalo|in bài|print this|bình luận|comment)\b", re.I)
RELATED = re.compile(r"(tin liên quan|bài viết liên quan|các tin khác|tin khác|xem thêm|related (posts|articles|news)|read more|tin mới nhất|bài viết mới|đọc nhiều)", re.I)
PAGE_NO = re.compile(r"^(trang|page)?\s*\d{1,3}(\s*(/|of|trên)\s*\d{1,3})?$", re.I)
MASK = re.compile(r"\[(?:REDACTED|WITHHELD|CONTACT|PERSONAL|URL_REFERENCE)[^\]]*\]|\[[A-Z_]*WITHHELD[A-Z_]*\]", re.I)
YEAR = re.compile(r"(?<!\d)20(1\d|2\d)(?!\d)")
SPEC = {
    "spec_id": "SL26-RP1-PP-REPR-V2", "window": "E004M FixedSizeChunker 1200/0 windows, unchanged membership",
    "noise_block_rules": {"page_number_only": PAGE_NO.pattern,
                          "nav_label_exact": "fullmatch of " + NAV_EXACT.pattern + " after stripping punctuation/separators; kind not h1-6/tr/th/td/metadata; no digit",
                          "pdf_running_text": "digit-masked text on >=max(3,50%) pages of a >=3-page document"},
    "mask_rule": MASK.pattern,
    "header_template": "Tài liệu: {title}\\nNăm: {years}\\nMục: {heading}\\n\\n (lines with empty field omitted)",
    "metadata_rules": "title omitted if equal to source_id; years = 20xx in title, else in edition unless edition matches "
                      + AUDIT_EDITION.pattern + "; heading = last h1-h6 at or before the chunk first block",
    "table_template": "Hàng đầu bảng: {first_row}\\n", "placebo_seed": PLACEBO_SEED,
}


def nk(t: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", t or "").casefold().split())


def chunking_hash(arm: str) -> str:
    return hashlib.sha256(json.dumps({"arm": arm, **SPEC}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def noise_blocks(d: dict) -> set[int]:
    out = set()
    pages = collections.defaultdict(list)
    for i, b in enumerate(d["blocks"]):
        t = b["text"].strip()
        label = re.sub(r"[\s|»>/›:·•\-–—.,;!?()\[\]]+", " ", t).strip()
        if PAGE_NO.fullmatch(t) or (label and NAV_EXACT.fullmatch(label) and not NAV_KINDS_EXCLUDED.fullmatch(b["kind"])
                                    and not re.search(r"\d", t)):
            out.add(i)
        pg = b.get("page") or (b["locator"].get("page") if isinstance(b["locator"], dict) else None)
        if pg:
            pages[pg].append(i)
    if len(pages) >= 3:
        occ = collections.defaultdict(set)
        for pg, ids in pages.items():
            for i in ids:
                occ[re.sub(r"\d+", "#", nk(d["blocks"][i]["text"]))].add(pg)
        thr = max(3, int(0.5 * len(pages)))
        rep = {k for k, v in occ.items() if len(v) >= thr and len(k) >= 2}
        out |= {i for ids in pages.values() for i in ids if re.sub(r"\d+", "#", nk(d["blocks"][i]["text"])) in rep}
    return out


def concat_with_owners(d: dict) -> tuple[str, list[int]]:
    text, owners = "", []
    for i, b in enumerate(d["blocks"]):
        piece = b["text"].strip()
        if not piece:
            continue
        if text:
            text += "\n"
            owners.append(i)
        text += piece
        owners.extend([i] * len(piece))
    return text, owners


def tidy_lines(t: str) -> str:
    lines = [" ".join(x.split()) for x in t.split("\n")]
    return "\n".join(x for x in lines if x).strip()


def table_key(b: dict) -> str | None:
    if b["kind"] != "tr":
        return None
    L = b["locator"]
    if isinstance(L, dict) and "table" in L:
        return f"pdf:{L.get('page')}:{L.get('table')}"
    if isinstance(L, str):
        m = re.search(r"(/[^\s]+/table(?:\[\d+\])?)/(?:[^/]+/)*tr(?:\[\d+\])?$", L.split("#", 1)[-1])
        if m:
            return "html:" + L.split("#", 1)[0] + m.group(1)
    return None


def main(profile_path: Path, tok_dir: Path, out_dir: Path) -> None:
    sys.path.insert(0, str(SRC))
    from sarag.contracts.ids import content_id
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained(str(tok_dir))
    raw = CHUNKS.read_bytes()
    assert hashlib.sha256(raw).hexdigest().startswith(CHUNKS_SHA256)
    parents = [json.loads(l) for l in raw.decode("utf-8").splitlines() if l.strip()]
    docs = {}
    for p in sorted(glob.glob(str(DOCS / "*.json"))):
        d = json.load(open(p, encoding="utf-8"))
        docs[d["source_id"]] = d
    # parent identity check: recompute every E004M chunk_id with the chunker recipe
    for c in parents:
        ident = {k: c[k] for k in ("document_id", "parser_key", "chunking_hash", "ordinal", "text_sha256", "locators")}
        assert content_id("pipeline_chunk", ident) == c["chunk_id"], c["chunk_id"][:12]

    meta = {}
    for sid, d in docs.items():
        ty = sorted({"20" + y for y in YEAR.findall(d.get("title") or "")})
        ed = d.get("edition") or ""
        ey = [] if AUDIT_EDITION.match(ed) else sorted({"20" + y for y in YEAR.findall(ed)})
        years, ysrc = (ty, "title") if ty else ((ey, "edition") if ey else ([], None))
        meta[sid] = {"title": " ".join((d.get("title") or "").split()) if (d.get("title") or "").strip() != sid else "",
                     "years": ", ".join(years), "year_source": ysrc}
    ids = sorted(docs)
    rng = random.Random(PLACEBO_SEED)
    while True:  # derangement: no document keeps its own metadata
        perm = ids[:]
        rng.shuffle(perm)
        if all(a != b for a, b in zip(ids, perm)):
            break
    placebo_of = dict(zip(ids, perm))

    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {}
    for arm in ARMS:
        ch = chunking_hash(arm)
        rows, prov = [], []
        per_doc_ord = collections.Counter()
        dropped = []
        for c in parents:
            sid = c["document_id"]
            d = docs[sid]
            T, owners = concat_with_owners(d)
            s, e = c["ordinal"] * WINDOW, min(c["ordinal"] * WINDOW + WINDOW, len(T))
            assert T[s:e].strip() == c["text"]
            ords = sorted({l["block_ordinal"] for l in c["locators"]})
            evidence = c["text"]
            body = evidence
            removed, masks = [], 0
            if arm in ("P01", "P06"):
                nb = noise_blocks(d)
                kept = "".join(ch_ for ch_, o in zip(T[s:e], owners[s:e]) if o not in nb)
                removed = sorted(nb & set(ords))
                masks = len(MASK.findall(kept))
                body = tidy_lines(MASK.sub(" ", kept))
            header = ""
            if arm in ("P02", "P02P", "P06"):
                src = placebo_of[sid] if arm == "P02P" else sid
                m = meta[src]
                sd = docs[src]
                if arm == "P02P":  # placebo heading: a heading of the placebo document at the same relative position
                    hs = [i for i, b in enumerate(sd["blocks"]) if re.fullmatch(r"h[1-6]", b["kind"]) and b["text"].strip()]
                    heading = sd["blocks"][hs[min(len(hs) - 1, c["ordinal"])]]["text"].strip() if hs else ""
                else:
                    hs = [i for i, b in enumerate(d["blocks"]) if re.fullmatch(r"h[1-6]", b["kind"]) and b["text"].strip() and i <= ords[0]]
                    heading = d["blocks"][hs[-1]]["text"].strip() if hs else ""
                heading = " ".join(MASK.sub(" ", heading).split())
                lines = [f"Tài liệu: {m['title']}" if m["title"] else "", f"Năm: {m['years']}" if m["years"] else "",
                         f"Mục: {heading}" if heading else ""]
                header = "\n".join(x for x in lines if x)
            table_line = ""
            if arm in ("P03", "P06"):
                rows_by_table = collections.defaultdict(list)
                for i, b in enumerate(d["blocks"]):
                    k = table_key(b)
                    if k:
                        rows_by_table[k].append(i)
                firsts = []
                for k, rws in rows_by_table.items():
                    if set(rws) & set(ords) and rws[0] not in ords:
                        firsts.append(" ".join(MASK.sub(" ", d["blocks"][rws[0]]["text"]).split()))
                table_line = "\n".join(f"Hàng đầu bảng: {x}" for x in firsts if x)
            parts = [x for x in (header, table_line) if x]
            text = ("\n".join(parts) + "\n\n" + body) if parts else body
            text = text.strip()
            if not body.strip():
                dropped.append(c["chunk_id"][:12])
                continue
            ordinal = per_doc_ord[sid]
            per_doc_ord[sid] += 1
            tsha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            ident = {"document_id": sid, "parser_key": c["parser_key"], "chunking_hash": ch, "ordinal": ordinal,
                     "text_sha256": tsha, "locators": c["locators"]}
            cid = content_id("pipeline_chunk", ident)
            ntok = len(tok([text], truncation=False)["input_ids"][0])
            rows.append({"chunk_id": cid, "document_id": sid, "ordinal": ordinal, "text": text, "text_sha256": tsha,
                         "locators": c["locators"], "section_path": [], "chunking_hash": ch, "parser_key": c["parser_key"],
                         "char_start": s, "char_end": e, "input_tokens": ntok})
            prov.append({"chunk_id": cid, "arm": arm, "parent_chunk_id": c["chunk_id"], "parent_text_sha256": c["text_sha256"],
                         "document_id": sid, "window_chars": [s, e],
                         "evidence_text_sha256": c["text_sha256"],
                         "cleaned_text_sha256": hashlib.sha256(body.encode()).hexdigest() if body != evidence else None,
                         "metadata_prefix": header or None,
                         "metadata_source": ("PLACEBO_OTHER_DOCUMENT:" + placebo_of[sid]) if arm == "P02P" and header else ("DOCUMENT_METADATA" if header else None),
                         "year_source": meta[placebo_of[sid] if arm == "P02P" else sid]["year_source"] if header else None,
                         "header_tokens": (len(tok([header], truncation=False)["input_ids"][0]) - 2) if header else 0,
                         "table_context_label": "NEUTRAL_FIRST_ROW_NOT_VERIFIED_AS_HEADER" if table_line else None,
                         "locator_complete": all(("bbox" in l and "page" in l) or isinstance(l.get("locator"), str) for l in c["locators"]),
                         "char_offsets_source": "recovered: ordinal*1200 over blocks joined by newline (E004M export has 0/0)",
                         "table_context": table_line or None,
                         "removed_noise_block_ordinals": removed, "masks_removed": masks,
                         "llm_generated_context": None,
                         "role": "RETRIEVAL_REPRESENTATION_ONLY; evidence = parent E004M text at its locators"})
        body_bytes = b"".join(json.dumps(r, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n" for r in rows)
        (out_dir / f"{arm}.chunks.jsonl").write_bytes(body_bytes)
        (out_dir / f"{arm}.provenance.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in prov), encoding="utf-8")
        toks = sorted(r["input_tokens"] for r in rows)
        changed = sum(1 for r, c in zip(rows, [p for p in parents if p["chunk_id"][:12] not in dropped]) if r["text"] != c["text"])
        stats[arm] = {
            "chunks": len(rows), "documents": len({r["document_id"] for r in rows}), "dropped_empty": dropped,
            "chunks_text_changed": changed, "chunking_hash": ch,
            "chunks_jsonl_sha256": hashlib.sha256(body_bytes).hexdigest(),
            "chunk_ids_sha256": hashlib.sha256(json.dumps(sorted(r["chunk_id"] for r in rows), separators=(",", ":")).encode()).hexdigest(),
            "tokens": {"total": sum(toks), "mean": round(sum(toks) / len(toks), 1), "p95": toks[int(0.95 * (len(toks) - 1))], "max": toks[-1]},
            "truncated_gt_512": sum(1 for t in toks if t > 512),
            "noise_blocks_removed": sum(len(p["removed_noise_block_ordinals"]) for p in prov),
            "masks_removed": sum(p["masks_removed"] for p in prov),
            "chunks_with_header": sum(1 for p in prov if p["metadata_prefix"]),
            "chunks_with_table_context": sum(1 for p in prov if p["table_context"]),
            "header_tokens": (lambda h: {"n": len(h), "mean": round(sum(h) / len(h), 1), "p50": h[len(h) // 2],
                                         "p95": h[int(0.95 * (len(h) - 1))], "max": h[-1]} if h else None)(
                sorted(p["header_tokens"] for p in prov if p["header_tokens"])),
            "locators_incomplete_chunks": sum(1 for p in prov if not p["locator_complete"]),
        }
    ptok = sorted(c["input_tokens"] for c in parents)
    stats["P00"] = {"chunks": len(parents), "documents": len({c["document_id"] for c in parents}), "chunks_jsonl_sha256": hashlib.sha256(raw).hexdigest(),
                    "tokens": {"total": sum(ptok), "mean": round(sum(ptok) / len(ptok), 1), "p95": ptok[int(0.95 * (len(ptok) - 1))], "max": ptok[-1]},
                    "truncated_gt_512": sum(1 for t in ptok if t > 512), "note": "control E004M@GCP vpzbb; not re-embedded"}
    meta_summary = {"documents": len(meta),
                    "title_omitted_equals_source_id": sorted(s for s, m in meta.items() if not m["title"]),
                    "year_source": dict(collections.Counter(str(m["year_source"]) for m in meta.values())),
                    "edition_audit_stamp_docs_not_used_for_year": sorted(s for s, d in docs.items() if AUDIT_EDITION.match(d.get("edition") or ""))}
    manifest = {"spec": SPEC, "spec_sha256": hashlib.sha256(json.dumps(SPEC, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                "metadata_summary": meta_summary, "placebo_map": placebo_of, "arms": stats,
                "privacy": "chunk/provenance files contain corpus text: local only; manifest holds hashes and counts"}
    (out_dir / "REPRESENTATIONS_MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({a: {k: v for k, v in s.items() if k not in ("chunks_jsonl_sha256", "chunk_ids_sha256", "chunking_hash", "dropped_empty")} for a, s in stats.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))

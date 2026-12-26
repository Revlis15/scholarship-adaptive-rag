"""SL26-RP1-PP-PROFILE-V1: quality profile of the frozen Extended corpus (105 docs) and the
E004M chunk set (438 chunks).

Read-only over frozen inputs. Output contains counts, rates, document/chunk IDs and block
ordinals only, never corpus or query text. Every detector is a deterministic rule written
below; its definition is copied into the output so a reviewer can re-derive each number.

Usage: python -I pp_profile_corpus.py <out_json>
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path

PH = Path(r"D:\VSC\Đồ án 2026\SCHOLARLENS_CODEX_HANDOFF_20261123\local_execution_20261123\phase11_research_initialization")
FROZEN = PH.parent / "dataset_final_acceptance" / "frozen_evaluation" / "SL26-HISTORICAL-EVAL-FROZEN-V1"
DOCS = FROZEN / "research_corpus" / "documents"
CHUNKS = PH / "research_profile_20261215" / "stage_c" / "inputs" / "e004m_chunks.jsonl"
CHUNKS_SHA = "17c6a9a0"  # prefix pinned in stage_c bundle manifest

# ---------------------------------------------------------------- detectors (rules)
VI = "a-zà-ỹđ"
R = {
    "nav_menu": re.compile(r"^(trang chủ|home|tin tức|news|giới thiệu|liên hệ|contact|đăng nhập|login|tìm kiếm|search|menu|sitemap)\b", re.I),
    "breadcrumb": re.compile(r"(trang chủ|home)\s*(»|>|/|›)", re.I),
    "share_social": re.compile(r"\b(chia sẻ|share|facebook|twitter|linkedin|zalo|in bài|print this|bình luận|comment)\b", re.I),
    "related_articles": re.compile(r"(tin liên quan|bài viết liên quan|các tin khác|tin khác|xem thêm|related (posts|articles|news)|read more|tin mới nhất|bài viết mới|đọc nhiều)", re.I),
    "footer_contact": re.compile(r"(©|copyright|bản quyền|all rights reserved)", re.I),
    "post_meta": re.compile(r"(lượt xem|views?:|cập nhật lúc|posted on|đăng ngày|ngày đăng)", re.I),
    "page_number_only": re.compile(r"^(trang|page)?\s*\d{1,3}(\s*(/|of|trên)\s*\d{1,3})?$", re.I),
    "redaction_mask": re.compile(r"\[(REDACTED|WITHHELD|CONTACT|PERSONAL|URL_REFERENCE)[^\]]*\]", re.I),
    "zero_width": re.compile("[\u200b-\u200f\u2060\ufeff]"),
    "nbsp": re.compile("[\u00a0\u202f\u2007]"),
    "soft_hyphen": re.compile("\u00ad"),
    "replacement_char": re.compile("\ufffd"),
    "mojibake": re.compile(r"(Ã[\u0080-\u00bf]|Â[\u0080-\u00bf]|Ä‘|áº|á»|Æ°|â€)"),
    "hyphen_break": re.compile(rf"[{VI}]-\s[{VI}]"),
    "double_space": re.compile(r"\S  +\S"),
    "space_before_punct": re.compile(r"\w\s+[,.;:!?](\s|$)"),
    "missing_space_after_punct": re.compile(rf"[{VI}][,;][{VI}]", re.I),
    "old_tone_style": re.compile(r"(oà|oá|oả|oã|oạ|uỳ|uý|uỷ|uỹ|uỵ|oè|oé|oẻ|oẽ|oẹ)", re.I),
    "new_tone_style": re.compile(r"(òa|óa|ỏa|õa|ọa|ùy|úy|ủy|ũy|ụy|òe|óe|ỏe|õe|ọe)", re.I),
    "year": re.compile(r"(?<!\d)20(1\d|2\d)(?!\d)"),
    "footnote_marker": re.compile(r"(\(\*+\)|(?<!\w)\*{1,3}(?=\s|$)|\(\d\)\s*$|^\s*(ghi chú|lưu ý|note|notes)\s*[:：])", re.I),
}
BOILERPLATE_SHORT_MAX = 80  # nav/share/post_meta rules only count on short blocks
HTML_TABLE = re.compile(r"(?P<table>/[^\s]+/table(?:\[\d+\])?)/(?:[^/]+/)*tr(?:\[\d+\])?\Z")


def norm_key(t: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", t).casefold().split())


def digit_mask(t: str) -> str:
    return re.sub(r"\d+", "#", norm_key(t))


def shingles(t: str, k: int = 5) -> set[str]:
    w = norm_key(t).split()
    return {" ".join(w[i:i + k]) for i in range(max(1, len(w) - k + 1))} if w else set()


def jacc(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def contain(a: set, b: set) -> float:
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def table_key(b: dict, ordinal: int) -> str | None:
    if b["kind"] != "tr":
        return None
    L = b["locator"]
    if isinstance(L, dict) and "table" in L:
        return f"pdf:{L.get('page')}:{L.get('table')}"
    if isinstance(L, str):
        s = L.split("#", 1)[-1]
        m = HTML_TABLE.fullmatch(s)
        if m:
            return "html:" + L.split("#", 1)[0] + m["table"]
    return f"tr:unknown:{ordinal}"


def pct(n, d):
    return round(n / d, 4) if d else None


def dist(xs):
    xs = sorted(xs)
    if not xs:
        return {}
    q = lambda p: xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]
    return {"n": len(xs), "min": xs[0], "p50": q(.5), "mean": round(statistics.mean(xs), 2), "p95": q(.95), "max": xs[-1]}


def main(out: Path) -> None:
    paths = sorted(glob.glob(str(DOCS / "*.json")))
    docs = {}
    for p in paths:
        d = json.load(open(p, encoding="utf-8"))
        docs[d["source_id"]] = d
    assert len(docs) == 105, len(docs)
    chunk_bytes = CHUNKS.read_bytes()
    assert hashlib.sha256(chunk_bytes).hexdigest().startswith(CHUNKS_SHA)
    chunks = [json.loads(l) for l in chunk_bytes.decode("utf-8").splitlines() if l.strip()]
    assert len(chunks) == 438

    # ------------------------------------------------------------ document / block level
    prof = {}
    blocks_all = []  # (doc, ordinal, block)
    for sid, d in docs.items():
        for i, b in enumerate(d["blocks"]):
            blocks_all.append((sid, i, b))
    nblocks = len(blocks_all)
    total_chars = sum(len(b["text"]) for _, _, b in blocks_all)

    # cross-document repeated blocks (data-driven boilerplate)
    by_text = collections.defaultdict(set)
    for sid, i, b in blocks_all:
        k = norm_key(b["text"])
        if len(k) >= 3:
            by_text[k].add(sid)
    rep3 = {k for k, s in by_text.items() if len(s) >= 3}
    rep2 = {k for k, s in by_text.items() if len(s) == 2}
    rep_blocks3 = [(sid, i) for sid, i, b in blocks_all if norm_key(b["text"]) in rep3]
    rep_blocks2 = [(sid, i) for sid, i, b in blocks_all if norm_key(b["text"]) in rep2]

    rule_hits = collections.defaultdict(list)
    for sid, i, b in blocks_all:
        t = b["text"]
        short = len(t) <= BOILERPLATE_SHORT_MAX
        for name in ("nav_menu", "breadcrumb", "share_social", "post_meta"):
            if short and R[name].search(t):
                rule_hits[name].append((sid, i, len(t)))
        for name in ("related_articles", "footer_contact"):
            if R[name].search(t) and len(t) <= 200:
                rule_hits[name].append((sid, i, len(t)))
        if R["page_number_only"].fullmatch(t.strip()):
            rule_hits["page_number_only"].append((sid, i, len(t)))

    def summarize(hits):
        return {"blocks": len(hits), "docs": len({h[0] for h in hits}), "chars": sum(h[2] for h in hits),
                "doc_ids": sorted({h[0] for h in hits})}

    boiler = {k: summarize(v) for k, v in rule_hits.items()}
    boiler["cross_doc_repeated_block_ge3_docs"] = {
        "distinct_texts": len(rep3), "blocks": len(rep_blocks3), "docs": len({s for s, _ in rep_blocks3}),
        "chars": sum(len(docs[s]["blocks"][i]["text"]) for s, i in rep_blocks3),
        "top_by_doc_count": sorted(([len(by_text[k]), len(k), hashlib.sha256(k.encode()).hexdigest()[:12]] for k in rep3), reverse=True)[:15],
        "note": "Each entry: [docs sharing it, normalized length, sha256 prefix of normalized text]; text not exported.",
    }
    boiler["cross_doc_repeated_block_2_docs"] = {"distinct_texts": len(rep2), "blocks": len(rep_blocks2), "docs": len({s for s, _ in rep_blocks2})}
    short_blocks = [(s, i) for s, i, b in blocks_all if len(b["text"].strip()) < 20]
    boiler["short_blocks_lt20_chars"] = {"blocks": len(short_blocks), "share_of_blocks": pct(len(short_blocks), nblocks)}

    # PDF repeated header/footer by page
    pdf_hf = {"docs_with_pages": 0, "docs_with_repeated_running_text": [], "blocks": 0, "chars": 0}
    for sid, d in docs.items():
        pages = collections.defaultdict(list)
        for i, b in enumerate(d["blocks"]):
            pg = b.get("page") or (b["locator"].get("page") if isinstance(b["locator"], dict) else None)
            if pg:
                pages[pg].append((i, b))
        if len(pages) < 3:
            if pages:
                pdf_hf["docs_with_pages"] += 1
            continue
        pdf_hf["docs_with_pages"] += 1
        occ = collections.defaultdict(set)
        for pg, bl in pages.items():
            for i, b in bl:
                occ[digit_mask(b["text"])].add(pg)
        thr = max(3, int(0.5 * len(pages)))
        rep = {k for k, v in occ.items() if len(v) >= thr and len(k) >= 2}
        if rep:
            hits = [(i, b) for bl in pages.values() for i, b in bl if digit_mask(b["text"]) in rep]
            pdf_hf["docs_with_repeated_running_text"].append({"doc": sid, "pages": len(pages), "patterns": len(rep), "blocks": len(hits)})
            pdf_hf["blocks"] += len(hits)
            pdf_hf["chars"] += sum(len(b["text"]) for _, b in hits)

    # Unicode / encoding / whitespace / hyphenation
    uni = collections.Counter()
    uni_docs = collections.defaultdict(set)
    non_nfc_blocks = 0
    compat_blocks = 0
    combining_after_nfc = 0
    ctrl = 0
    pua = 0
    for sid, i, b in blocks_all:
        t = b["text"]
        if not unicodedata.is_normalized("NFC", t):
            non_nfc_blocks += 1
            uni_docs["non_nfc"].add(sid)
        nf = unicodedata.normalize("NFC", t)
        if unicodedata.normalize("NFKC", nf) != nf and not R["nbsp"].search(nf):
            compat_blocks += 1
            uni_docs["nfkc_differs"].add(sid)
        combining_after_nfc += sum(1 for c in nf if unicodedata.category(c) == "Mn")
        ctrl += sum(1 for c in t if unicodedata.category(c) == "Cc" and c not in "\n\t")
        pua += sum(1 for c in t if unicodedata.category(c) == "Co")
        for name in ("zero_width", "nbsp", "soft_hyphen", "replacement_char", "mojibake", "hyphen_break", "double_space",
                     "space_before_punct", "missing_space_after_punct", "old_tone_style", "new_tone_style", "redaction_mask"):
            n = len(R[name].findall(t))
            if n:
                uni[name] += n
                uni_docs[name].add(sid)
        if t != t.strip():
            uni["leading_trailing_ws_blocks"] += 1
            uni_docs["leading_trailing_ws_blocks"].add(sid)
        if "\n" in t:
            uni["blocks_with_newline"] += 1
    mixed_tone_docs = sorted(uni_docs["old_tone_style"] & uni_docs["new_tone_style"])

    # broken sentences across consecutive PDF line blocks
    broken = 0
    broken_docs = set()
    pdf_line_pairs = 0
    for sid, d in docs.items():
        bl = d["blocks"]
        for a, b in zip(bl, bl[1:]):
            if a["kind"] in ("line", "pdf_text") and b["kind"] in ("line", "pdf_text"):
                pdf_line_pairs += 1
                ta, tb = a["text"].strip(), b["text"].strip()
                if ta and tb and not re.search(r"[.:;!?)\]”\"]$", ta) and re.match(rf"[{VI}]", tb):
                    broken += 1
                    broken_docs.add(sid)

    # metadata completeness
    meta = {"title_empty": [], "title_equals_id": [], "no_year_in_title_or_edition": [], "has_metadata_blocks": [],
            "has_headings": [], "title_absent_from_body": [], "title_words_lt50pct_in_body": [], "profiles": collections.Counter(d["profile"] for d in docs.values())}
    doc_years = {}
    for sid, d in docs.items():
        title = (d.get("title") or "").strip()
        if not title:
            meta["title_empty"].append(sid)
        if title == sid:
            meta["title_equals_id"].append(sid)
        yrs = set(R["year"].findall(title + " " + (d.get("edition") or "")))
        doc_years[sid] = {"20" + y for y in yrs}
        if not yrs:
            meta["no_year_in_title_or_edition"].append(sid)
        if any(b["kind"] == "metadata" for b in d["blocks"]):
            meta["has_metadata_blocks"].append(sid)
        if any(re.fullmatch(r"h[1-6]", b["kind"]) for b in d["blocks"]):
            meta["has_headings"].append(sid)
        body = norm_key(" ".join(b["text"] for b in d["blocks"]))
        if title and norm_key(title) not in body:
            meta["title_absent_from_body"].append(sid)
        tw = {w for w in norm_key(title).split() if len(w) >= 3 and not w.isdigit()}
        if tw and len(tw & set(body.split())) / len(tw) < 0.5:
            meta["title_words_lt50pct_in_body"].append(sid)
    meta_out = {k: ({"n": len(v), "ids": v} if isinstance(v, list) else dict(v)) for k, v in meta.items()}

    # exact / near duplicate documents and cross-edition repetition
    doc_text = {sid: "\n".join(b["text"].strip() for b in d["blocks"] if b["text"].strip()) for sid, d in docs.items()}
    doc_sh = {sid: shingles(t) for sid, t in doc_text.items()}
    exact_doc = collections.defaultdict(list)
    for sid, t in doc_text.items():
        exact_doc[hashlib.sha256(norm_key(t).encode()).hexdigest()].append(sid)
    ids = sorted(docs)
    pairs = []
    for a_i, a in enumerate(ids):
        for b in ids[a_i + 1:]:
            j, c = jacc(doc_sh[a], doc_sh[b]), contain(doc_sh[a], doc_sh[b])
            if c >= 0.3:
                pairs.append({"a": a, "b": b, "jaccard5": round(j, 3), "containment5": round(c, 3),
                              "a_years": sorted(doc_years[a]), "b_years": sorted(doc_years[b])})
    pairs.sort(key=lambda x: -x["containment5"])

    # ------------------------------------------------------------ chunk level (E004M)
    concat = {}
    block_span = {}
    for sid, d in docs.items():
        text, spans = "", {}
        for i, b in enumerate(d["blocks"]):
            piece = b["text"].strip()
            if not piece:
                continue
            if text:
                text += "\n"
            spans[i] = (len(text), len(text) + len(piece))
            text += piece
        concat[sid], block_span[sid] = text, spans
    recon_ok = 0
    ch = collections.Counter()
    ch_ids = collections.defaultdict(list)
    tok = [c["input_tokens"] for c in chunks]
    chars = [len(c["text"]) for c in chunks]
    per_doc_chunks = collections.Counter(c["document_id"] for c in chunks)
    exact_chunk = collections.defaultdict(list)
    for c in chunks:
        exact_chunk[c["text_sha256"]].append(c["chunk_id"])
    tables_in_chunks = collections.defaultdict(set)
    table_rows = collections.defaultdict(list)
    for sid, d in docs.items():
        for i, b in enumerate(d["blocks"]):
            k = table_key(b, i)
            if k:
                table_rows[(sid, k)].append(i)
    for c in chunks:
        sid = c["document_id"]
        T = concat[sid]
        # char_start/char_end are not populated in the E004M export (all 0); FixedSizeChunker(1200/0)
        # windows are recovered exactly from the ordinal.
        if c["char_start"] == 0 and c["char_end"] == 0:
            ch["char_offsets_unset"] += 1
        s = c["ordinal"] * 1200
        e = min(s + 1200, len(T))
        if T[s:e].strip() == c["text"]:
            recon_ok += 1
        ords = sorted({l["block_ordinal"] for l in c["locators"]})
        bl = docs[sid]["blocks"]
        title = (docs[sid].get("title") or "").strip()
        tl = norm_key(c["text"])
        # start / end boundary quality
        if s > 0 and T[s - 1].isalnum() and T[s].isalnum():
            ch["starts_mid_word"] += 1; ch_ids["starts_mid_word"].append(c["chunk_id"][:12])
        if e < len(T) and T[e - 1].isalnum() and T[e].isalnum():
            ch["ends_mid_word"] += 1; ch_ids["ends_mid_word"].append(c["chunk_id"][:12])
        starts_block = any(sp[0] == s for sp in block_span[sid].values())
        ends_block = any(sp[1] == e for sp in block_span[sid].values()) or e >= len(T)
        if not starts_block:
            ch["starts_inside_block"] += 1
        if not ends_block:
            ch["ends_inside_block"] += 1
        # programme / cycle context
        title_words = {w for w in norm_key(title).split() if len(w) >= 3 and not w.isdigit()}
        chunk_words = set(tl.split())
        if title and norm_key(title) in tl:
            ch["contains_full_title"] += 1
        if title_words and len(title_words & chunk_words) / len(title_words) < 0.5:
            ch["lt50pct_title_words"] += 1
        cy = set("20" + y for y in R["year"].findall(c["text"]))
        if not cy:
            ch["no_year_token"] += 1
        if doc_years[sid] and not (cy & doc_years[sid]):
            ch["missing_doc_cycle_year"] += 1; ch_ids["missing_doc_cycle_year"].append(c["chunk_id"][:12])
        if c["ordinal"] > 0:
            ch["non_first_chunks"] += 1
        # section context
        headings = [i for i, b in enumerate(bl) if re.fullmatch(r"h[1-6]", b["kind"]) and b["text"].strip()]
        if headings:
            ch["chunks_in_docs_with_headings"] += 1
            prev = [h for h in headings if h < ords[0]]
            inside = [h for h in headings if ords[0] <= h <= ords[-1]]
            if prev and not inside:
                ch["governing_heading_outside_chunk"] += 1
            if not prev and not inside:
                ch["no_heading_before_or_in_chunk"] += 1
        if not c["section_path"]:
            ch["empty_section_path"] += 1
        # tables
        for o in ords:
            k = table_key(bl[o], o)
            if k:
                tables_in_chunks[(sid, k)].add(c["chunk_id"])
        rows_here = [o for o in ords if bl[o]["kind"] == "tr"]
        if rows_here:
            ch["chunks_with_table_rows"] += 1
            for (tsid, k), rows in table_rows.items():
                if tsid == sid and set(rows) & set(rows_here) and rows[0] not in ords:
                    ch["table_rows_without_first_row"] += 1; ch_ids["table_rows_without_first_row"].append(c["chunk_id"][:12])
                    break
        # rows cut by chunk boundary
        for o in (ords[0], ords[-1]):
            if bl[o]["kind"] == "tr":
                a, b_ = block_span[sid][o]
                if a < s or b_ > e:
                    ch["row_cut_by_boundary"] += 1
                    break
        # footnotes
        if R["footnote_marker"].search(c["text"]):
            ch["chunks_with_footnote_or_note_marker"] += 1
        if any(bl[o]["kind"] == "metadata" for o in ords):
            ch["chunks_with_metadata_block"] += 1
        if R["redaction_mask"].search(c["text"]):
            ch["chunks_with_redaction_mask"] += 1
        if any(norm_key(bl[o]["text"]) in rep3 for o in ords):
            ch["chunks_with_cross_doc_repeated_block"] += 1
        # locator completeness
        if all(("bbox" in l and "page" in l) or isinstance(l.get("locator"), str) for l in c["locators"]):
            ch["locators_complete"] += 1
        else:
            ch_ids["locators_incomplete"].append(c["chunk_id"][:12])
    # review adjustment 1 (16/12): a chunk is cut mid-word at >=1 end = union; both ends = intersection
    _sm, _em = set(ch_ids["starts_mid_word"]), set(ch_ids["ends_mid_word"])
    ch["mid_word_at_least_one_end"] = len(_sm | _em)
    ch["mid_word_both_ends"] = len(_sm & _em)
    tables_multi = {k: v for k, v in tables_in_chunks.items() if len(v) > 1}

    # near-duplicate chunks (5-gram shingles)
    csh = {c["chunk_id"]: shingles(c["text"]) for c in chunks}
    cdoc = {c["chunk_id"]: c["document_id"] for c in chunks}
    near = []
    cid = [c["chunk_id"] for c in chunks]
    for i, a in enumerate(cid):
        for b in cid[i + 1:]:
            j = jacc(csh[a], csh[b])
            if j >= 0.5:
                near.append((a, b, j))
    near_cross = [x for x in near if cdoc[x[0]] != cdoc[x[1]]]
    near_chunks_any = {x for p in near for x in p[:2]}

    profile = {
        "profile_id": "SL26-RP1-PP-PROFILE-V1",
        "inputs": {"snapshot": "SL26-HISTORICAL-EVAL-FROZEN-V1", "documents": len(docs), "blocks": nblocks, "block_chars": total_chars,
                   "e004m_chunks_sha256": hashlib.sha256(chunk_bytes).hexdigest(), "chunks": len(chunks)},
        "privacy": "Counts, rates, document IDs, chunk-ID prefixes and hash prefixes only. No corpus/query text.",
        "detector_rules": {k: v.pattern for k, v in R.items()} | {
            "boilerplate_short_max_chars": BOILERPLATE_SHORT_MAX,
            "cross_doc_repeated": "NFKC+casefold+whitespace-collapsed block text shared by >=3 documents",
            "pdf_running_text": "digit-masked normalized block text on >=max(3,50%) pages of a >=3-page document",
            "broken_sentence": "consecutive line/pdf_text blocks; previous lacks terminal punctuation and next starts lowercase",
            "near_duplicate": "word 5-gram shingle Jaccard >= 0.5 (chunks); containment >= 0.3 (documents)",
            "governing_heading_outside_chunk": "document has h1-h6 blocks; a heading precedes the chunk's first block but none lies inside the chunk",
            "table_rows_without_first_row": "chunk holds rows of a table whose first row (header proxy) is not in the chunk",
        },
        "document_level": {
            "block_kinds": dict(collections.Counter(b["kind"] for _, _, b in blocks_all).most_common()),
            "blocks_per_doc": dist([len(d["blocks"]) for d in docs.values()]),
            "chars_per_doc": dist([len(t) for t in doc_text.values()]),
            "html_boilerplate_and_noise": boiler,
            "pdf_running_header_footer": pdf_hf,
            "ocr": {"ocr_in_pipeline": False,
                    "note": "parse_phase3.pdf_text rejects textless/scanned pages (PDF_SCAN_OR_TEXTLESS_PAGES_*); 2 raster documents use FULL_VISUAL_DOCUMENT_SECTION_TRANSCRIPTION (manual/agent visual transcription), not OCR.",
                    "visual_transcription_docs": sorted(s for s, d in docs.items() if d["profile"].startswith("FULL_VISUAL")),
                    "replacement_chars": uni["replacement_char"], "control_chars": ctrl, "private_use_chars": pua,
                    "mojibake_hits": uni["mojibake"]},
            "unicode": {"non_nfc_blocks": non_nfc_blocks, "non_nfc_docs": sorted(uni_docs["non_nfc"]),
                        "nfkc_differs_blocks_excl_nbsp": compat_blocks, "nfkc_differs_docs": sorted(uni_docs["nfkc_differs"]),
                        "combining_marks_after_nfc": combining_after_nfc,
                        "zero_width": uni["zero_width"], "zero_width_docs": sorted(uni_docs["zero_width"]),
                        "nbsp": uni["nbsp"], "nbsp_docs": len(uni_docs["nbsp"]), "soft_hyphen": uni["soft_hyphen"],
                        "old_tone_style_hits": uni["old_tone_style"], "new_tone_style_hits": uni["new_tone_style"],
                        "docs_mixing_tone_styles": mixed_tone_docs},
            "whitespace_and_breaks": {"double_space": uni["double_space"], "space_before_punct": uni["space_before_punct"],
                                      "missing_space_after_punct": uni["missing_space_after_punct"],
                                      "leading_trailing_ws_blocks": uni["leading_trailing_ws_blocks"],
                                      "blocks_with_newline": uni["blocks_with_newline"],
                                      "hyphenation_breaks": uni["hyphen_break"], "hyphenation_docs": sorted(uni_docs["hyphen_break"]),
                                      "pdf_consecutive_line_pairs": pdf_line_pairs, "broken_sentence_pairs": broken,
                                      "broken_sentence_docs": sorted(broken_docs)},
            "redaction_masks": {"hits": uni["redaction_mask"], "docs": len(uni_docs["redaction_mask"])},
            "metadata": meta_out,
            "exact_duplicate_documents": [v for v in exact_doc.values() if len(v) > 1],
            "near_duplicate_document_pairs_containment_ge_0_3": pairs,
            "near_duplicate_document_pairs_containment_ge_0_8": sum(1 for p in pairs if p["containment5"] >= 0.8),
        },
        "chunk_level_e004m": {
            "reconstruction_from_frozen_blocks": f"{recon_ok}/{len(chunks)}",
            "chunker": "FixedSizeChunker size_chars=1200 overlap=0 over blocks joined by '\\n' (sarag.pipeline.chunkers)",
            "chunks_per_doc": dist(list(per_doc_chunks.values())),
            "single_chunk_docs": sum(1 for v in per_doc_chunks.values() if v == 1),
            "chars": dist(chars), "bge_m3_input_tokens": dist(tok),
            "truncated_gt_512": sum(1 for t in tok if t > 512),
            "counts": dict(ch), "rates": {k: pct(v, len(chunks)) for k, v in ch.items()},
            "id_prefixes": {k: v for k, v in ch_ids.items()},
            "tables": {"tables_total": len(table_rows), "tables_spanning_gt1_chunk": len(tables_multi),
                       "rows_total": sum(len(v) for v in table_rows.values())},
            "exact_duplicate_chunk_groups": [v for v in exact_chunk.values() if len(v) > 1],
            "near_duplicate_chunk_pairs_j_ge_0_5": len(near), "near_duplicate_pairs_cross_document": len(near_cross),
            "near_duplicate_pairs_j_ge_0_8": sum(1 for x in near if x[2] >= 0.8),
            "chunks_in_any_near_duplicate_pair": len(near_chunks_any),
            "near_duplicate_cross_doc_pairs": [{"a": a[:12], "b": b[:12], "doc_a": cdoc[a], "doc_b": cdoc[b], "jaccard5": round(j, 3)}
                                               for a, b, j in sorted(near_cross, key=lambda x: -x[2])[:40]],
        },
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(profile, ensure_ascii=False, indent=1, default=list), encoding="utf-8")
    print(json.dumps({"recon": profile["chunk_level_e004m"]["reconstruction_from_frozen_blocks"], "counts": dict(ch)}, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

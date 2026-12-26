"""SL26-RP1-PP-SUBGROUPS-V1: pre-registered analysis subgroups for the 73 Extended Dev queries and
the link between E004M ranking failures and the corpus issues found by pp_profile_corpus.

Evaluation-side only. Gold question/answer text is read locally to assign subgroups by the
regex rules below; nothing derived from Gold is ever written into a chunk representation.
Outputs hold query IDs, document IDs and counts only.

Usage: python -I pp_dev_subgroups.py <profile_json> <out_subgroups_json> <out_linkage_json>
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

PH = Path(r"D:\VSC\Đồ án 2026\SCHOLARLENS_CODEX_HANDOFF_20261123\local_execution_20261123\phase11_research_initialization")
FROZEN = PH.parent / "dataset_final_acceptance" / "frozen_evaluation" / "SL26-HISTORICAL-EVAL-FROZEN-V1"
EXT = FROZEN / "benchmark" / "extended"
DOCS = FROZEN / "research_corpus" / "documents"
DEV = PH / "stage_b_r1_gate_closure_20261212" / "evidence" / "ra03" / "dev73_labelfree_v1.jsonl"
RANKINGS = PH / "research_profile_20261215" / "evidence" / "main" / "rankings.jsonl"
CHUNKS = PH / "research_profile_20261215" / "stage_c" / "inputs" / "e004m_chunks.jsonl"

# Intent patterns reused verbatim from corpus_golden_dependency_rc2/build_rc2.py::intent (RC2 release
# rule, applied to the diacritic-folded question). Primary label = first match (RC2 semantics);
# secondary = every matching label.
INTENT_RC2 = (
    ("TIME", r"\b(?:han|khi nao|ngay nao|bao lau|thoi gian|thang may|dot nao)\b"),
    ("FUNDING", r"\b(?:hoc phi|tai tro|trieu|usd|stipend|chi phi|mien phi|tien|tro cap)\b"),
    ("ELIGIBILITY", r"\b(?:doi tuong|dieu kien|duoc nhan|co nhan|gpa|cpa|ielts|du dieu kien)\b"),
    ("PROCESS", r"\b(?:ho so|thu tuc|nop|dang ky|de cu|mau don)\b"),
)
RULES = {k: v for k, v in INTENT_RC2}


def fold(t: str) -> str:
    n = " ".join(unicodedata.normalize("NFKC", t or "").casefold().split()).replace("đ", "d")
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", n) if not unicodedata.combining(c)).split())

TABLE_LOC = re.compile(r"(/tr(\[\d+\])?(/|$|\s)|table|w:tr|\brow\b)", re.I)


def nk(t: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", t or "").casefold().split())


def main(profile_path: Path, out_sub: Path, out_link: Path) -> None:
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    dev = [json.loads(l) for l in DEV.read_text(encoding="utf-8").splitlines() if l.strip()]
    dev_ids = [r.get("qid") or r.get("question_id") for r in dev]
    assert len(dev_ids) == 73 and None not in dev_ids
    gold = {}
    for l in (EXT / "GOLDEN_CORE.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(l)
        if r["question_id"] in dev_ids:
            gold[r["question_id"]] = r
    assert set(gold) == set(dev_ids)
    qrel_doc = collections.defaultdict(set)
    for l in (EXT / "QREL_DOCUMENT_LEVEL.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(l)
        if r["qid"] in gold and r["relevance"] > 0:
            qrel_doc[r["qid"]].add(r["docid"])
    claim_locs = collections.defaultdict(list)
    for l in (EXT / "QREL_CLAIM_LEVEL.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(l)
        if r["question_id"] in gold:
            claim_locs[r["question_id"]].append(r.get("frozen_locator") or "")

    near_pairs = [p for p in profile["document_level"]["near_duplicate_document_pairs_containment_ge_0_3"] if p["containment5"] >= 0.5]
    family = collections.defaultdict(set)
    for p in near_pairs:
        family[p["a"]].add(p["b"]); family[p["b"]].add(p["a"])
    family03 = collections.defaultdict(set)
    for p in profile["document_level"]["near_duplicate_document_pairs_containment_ge_0_3"]:
        family03[p["a"]].add(p["b"]); family03[p["b"]].add(p["a"])
    docs = {}
    for p in glob.glob(str(DOCS / "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        docs[d["source_id"]] = d
    table_q: set[str] = set()

    sub = collections.defaultdict(list)
    for q in dev_ids:
        g = gold[q]
        fq = fold(g["question"])
        hits = [name for name, rx in INTENT_RC2 if re.search(rx, fq)]
        sub["intent_rc2_primary:" + (hits[0] if hits else "POLICY_OR_PROGRAMME_CONTEXT")].append(q)
        for name in hits:
            sub["intent_any:" + name].append(q)
        # table evidence: a Gold evidence excerpt of this query lies inside a tr/table block
        for comp in g.get("components", []):
            for ev in comp.get("evidence_options", []):
                d = docs.get(ev.get("source_id"))
                ex = nk(ev.get("excerpt"))[:60]
                if d and ex and any(b["kind"] in ("tr", "table") and ex in nk(b["text"]) for b in d["blocks"]):
                    table_q.add(q)
        locs = claim_locs[q] + [e.get("locator", "") for c in g.get("components", []) for e in c.get("evidence_options", [])]
        if q in table_q or any(TABLE_LOC.search(l if isinstance(l, str) else json.dumps(l)) for l in locs if l):
            sub["table_evidence"].append(q)
        if any(d in family for d in qrel_doc[q]):
            sub["near_duplicate_family_c05"].append(q)
        if any(d in family03 for d in qrel_doc[q]):
            sub["programme_or_cycle_disambiguation"].append(q)
        sub["answer_kind:" + g["answer_kind"]].append(q)

    # E004M dense failures (Series A: documents from top-10 chunks, first-occurrence order)
    ranks = {r["qid"]: r for r in (json.loads(l) for l in RANKINGS.read_text(encoding="utf-8").splitlines() if l.strip())}
    assert set(ranks) == set(dev_ids)
    fail = collections.defaultdict(list)
    first_rank = {}
    for q in dev_ids:
        top50 = sorted(ranks[q]["chunk_top50"], key=lambda x: (-x["cosine"], x["chunk_id"]))
        docs50 = list(dict.fromkeys(x["document_id"] for x in top50))
        docs10 = list(dict.fromkeys(x["document_id"] for x in top50[:10]))
        pos = qrel_doc[q]
        fr = next((i + 1 for i, d in enumerate(docs10) if d in pos), None)
        first_rank[q] = fr
        if not pos & set(docs50):
            fail["no_positive_doc_in_top50_chunks"].append(q)
        elif fr is None:
            fail["positive_only_beyond_top10_chunks"].append(q)
        elif fr > 5:
            fail["first_positive_doc_rank_gt5"].append(q)
        if fr is None or fr > 1:
            fail["first_positive_not_rank1"].append(q)
        if pos and not set(docs10[:5]) >= pos and fr is not None:
            fail["partial_positive_coverage_at5"].append(q)

    # chunk-side properties of positive documents
    docs = {}
    for p in glob.glob(str(DOCS / "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        docs[d["source_id"]] = d
    chunks = [json.loads(l) for l in CHUNKS.read_text(encoding="utf-8").splitlines() if l.strip()]
    yr = re.compile(r"(?<!\d)20(1\d|2\d)(?!\d)")
    doc_prop = {}
    by_doc = collections.defaultdict(list)
    for c in chunks:
        by_doc[c["document_id"]].append(c)
    for sid, cs in by_doc.items():
        title = nk(docs[sid].get("title"))
        tw = {w for w in title.split() if len(w) >= 3 and not w.isdigit()}
        years = {"20" + y for y in yr.findall((docs[sid].get("title") or "") + " " + (docs[sid].get("edition") or ""))}
        lack_title = sum(1 for c in cs if tw and len(tw & set(nk(c["text"]).split())) / len(tw) < 0.5)
        lack_year = sum(1 for c in cs if years and not ({"20" + y for y in yr.findall(c["text"])} & years))
        doc_prop[sid] = {"chunks": len(cs), "lack_title_share": round(lack_title / len(cs), 3),
                         "lack_cycle_year_share": round(lack_year / len(cs), 3) if years else None,
                         "near_duplicate_family": sorted(family.get(sid, []))}

    failing = set(fail["no_positive_doc_in_top50_chunks"]) | set(fail["positive_only_beyond_top10_chunks"]) | set(fail["first_positive_doc_rank_gt5"])

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 3) if xs else None

    linkage = {"failing_queries_series_a": sorted(failing), "n_failing": len(failing)}
    for label, qs in (("failing", failing), ("passing", set(dev_ids) - failing)):
        pos_docs = [d for q in qs for d in qrel_doc[q]]
        linkage[label] = {
            "queries": len(qs), "positive_doc_pairs": len(pos_docs),
            "mean_lack_title_share": mean([doc_prop[d]["lack_title_share"] for d in pos_docs if d in doc_prop]),
            "mean_lack_cycle_year_share": mean([doc_prop[d]["lack_cycle_year_share"] for d in pos_docs if d in doc_prop]),
            "positive_docs_in_near_dup_family": sum(1 for d in pos_docs if doc_prop.get(d, {}).get("near_duplicate_family")),
            "mean_chunks_per_positive_doc": mean([doc_prop[d]["chunks"] for d in pos_docs if d in doc_prop]),
            "subgroup_counts": {k: len(set(v) & qs) for k, v in sub.items()},
        }
    linkage["per_failing_query"] = [
        {"qid": q, "first_positive_rank_a": first_rank[q], "positive_docs": sorted(qrel_doc[q]),
         "subgroups": sorted(k for k, v in sub.items() if q in v),
         "positive_doc_props": {d: doc_prop.get(d) for d in sorted(qrel_doc[q])}}
        for q in sorted(failing)]

    out_sub.parent.mkdir(parents=True, exist_ok=True)
    out_sub.write_text(json.dumps({
        "subgroups_id": "SL26-RP1-PP-SUBGROUPS-V1",
        "status": "PRE_REGISTERED_BEFORE_ANY_PREPROCESSING_RUN",
        "rules": RULES | {"table_evidence": TABLE_LOC.pattern,
                          "table_evidence_excerpt": "a Gold evidence excerpt (first 60 normalized chars) lies inside a tr/table block of its source document",
                          "programme_or_cycle_disambiguation": "a positive document has another corpus document with word 5-gram containment >= 0.3 (same programme family / another notice round)",
                          "near_duplicate_family_c05": "same with containment >= 0.5"},
        "rule_scope": "intent_rc2_primary reuses build_rc2.intent (first match on folded question); intent_any = every matching RC2 pattern; other groups multi-label",
        "dev_query_ids_sha256": hashlib.sha256("\n".join(sorted(dev_ids)).encode()).hexdigest(),
        "subgroups": {k: sorted(v) for k, v in sorted(sub.items())},
        "sizes": {k: len(v) for k, v in sorted(sub.items())},
        "e004m_failure_sets": {k: sorted(v) for k, v in fail.items()},
        "e004m_failure_sizes": {k: len(v) for k, v in fail.items()},
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    out_link.write_text(json.dumps(linkage, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: len(v) for k, v in sorted(sub.items())}), json.dumps({k: len(v) for k, v in fail.items()}))
    print(json.dumps({k: linkage[k] for k in ("failing", "passing")}, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))

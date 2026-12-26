"""SL26-RP1-J000-V1: deterministic answer scorer for Stage C-G (always run; the anchor next to the judge).

Per item it needs the bundle row (labels -> chunk/document), the raw generator text and, offline only, the Gold view of
the question (answer_kind, required components) and the document-level QREL positives. It measures only what is
deterministic: output format, abstention, citation validity and consistency, citation-to-relevant-document support
(document-level proxy), sentence citation coverage, recall of Gold number tokens (critical-fact proxy), Vietnamese
proxy, length, and whether the supplied context contains any relevant document (context-sufficiency proxy).
Claim-level correctness, completeness and faithfulness are NOT decided here: that is the rubric (judge + human).
Stdlib only; no network."""
import json
import re
import unicodedata

VERSION = "SL26-RP1-J000-V1"
ABSTAIN_KIND = "ABSTENTION_OR_INSUFFICIENT_EVIDENCE"
KEYS = {"answer", "citations", "insufficient"}
LABEL = re.compile(r"^E[1-9][0-9]{0,2}$")
INLINE = re.compile(r"\[(E[0-9]+)\]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)
VI_CHARS = set("ăâđêôơưĂÂĐÊÔƠƯ")
VI_TONES = {"̀", "́", "̃", "̉", "̣"}


def parse(raw):
    """-> (obj|None, format_status). STRICT: the whole text is the schema object; RECOVERED: one fenced or embedded
    object with the exact schema; INVALID otherwise. Content scoring uses STRICT and RECOVERED alike."""
    text = (raw or "").strip()
    for status, candidate in (("STRICT", text), ("RECOVERED", _unwrap(text))):
        if candidate is None:
            continue
        try:
            obj = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        if _schema_ok(obj):
            return obj, status
    return None, "INVALID"


def _unwrap(text):
    m = FENCE.match(text)
    if m:
        return m.group(1)
    i, j = text.find("{"), text.rfind("}")
    return text[i:j + 1] if 0 <= i < j else None


def _schema_ok(o):
    return (isinstance(o, dict) and set(o) == KEYS and isinstance(o["insufficient"], bool)
            and (o["answer"] is None or isinstance(o["answer"], str))
            and isinstance(o["citations"], list) and all(isinstance(c, str) for c in o["citations"]))


def number_tokens(text):
    """Canonical number forms: as written with ',' -> '.', and with every separator removed."""
    out = set()
    for t in NUMBER.findall(text or ""):
        out.add(t.replace(",", "."))
        out.add(re.sub(r"[.,]", "", t))
    return out


def gold_numbers(components):
    """One entry per distinct number token written in the Gold components (as-written canonical form)."""
    seen = []
    for c in components:
        for t in NUMBER.findall(c.get("factual_component", "")):
            key = t.replace(",", ".")
            if key not in seen:
                seen.append(key)
    return seen


def vietnamese_proxy(text):
    words = re.findall(r"[^\W\d_]+", text or "")
    if not words:
        return None
    def vi(w):
        d = unicodedata.normalize("NFD", w)
        return any(ch in VI_CHARS for ch in w) or any(ch in VI_TONES for ch in d)
    return sum(vi(w) for w in words) / len(words)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+", text or "") if len(s.strip()) >= 12]


def score_item(bundle_row, raw, gold=None, positive_docs=None):
    labels = {p["label"]: p for p in bundle_row["passages"]}
    obj, fmt = parse(raw)
    r = {"qid": bundle_row["qid"], "j000": VERSION, "format": fmt, "format_valid": fmt != "INVALID"}
    if obj is None:
        r.update({"abstained": None, "content_scorable": False})
    else:
        answer = obj["answer"] or ""
        abstained = bool(obj["insufficient"]) or not answer.strip()
        declared = list(dict.fromkeys(obj["citations"]))
        inline = list(dict.fromkeys(INLINE.findall(answer)))
        used = list(dict.fromkeys(declared + inline))
        invalid = [c for c in used if not LABEL.match(c) or c not in labels]
        sents = sentences(answer)
        r.update({"content_scorable": True, "abstained": abstained,
                  "inconsistent_abstention": bool(obj["insufficient"]) and bool(answer.strip()),
                  "citations_declared": declared, "citations_inline": inline,
                  "invalid_citations": invalid, "citation_valid": not invalid,
                  "citation_declared_equals_inline": set(declared) == set(inline),
                  "answer_without_citation": (not abstained) and not used,
                  "sentences": len(sents),
                  "sentence_citation_coverage": (sum(bool(INLINE.search(s)) for s in sents) / len(sents)) if sents else None,
                  "answer_chars": len(answer), "vietnamese_word_share": vietnamese_proxy(answer)})
        if positive_docs is not None:
            valid = [c for c in used if c in labels]
            rel = [labels[c]["document_id"] in positive_docs for c in valid]
            r["cited_relevant_doc_share"] = (sum(rel) / len(rel)) if rel else None
    if positive_docs is not None:
        r["context_has_relevant_doc"] = any(p["document_id"] in positive_docs for p in bundle_row["passages"])
        r["context_relevant_labels"] = [p["label"] for p in bundle_row["passages"] if p["document_id"] in positive_docs]
    if gold is not None:
        answerable = gold["answer_kind"] != ABSTAIN_KIND
        r["gold_answer_kind"] = gold["answer_kind"]
        r["gold_answerable"] = answerable
        if r.get("abstained") is not None:
            r["abstention_outcome"] = {(False, True): "TP", (True, True): "FP",
                                       (False, False): "FN", (True, False): "TN"}[(answerable, r["abstained"])]
        nums = gold_numbers(gold.get("components", []))
        r["gold_number_tokens"] = len(nums)
        if nums and obj is not None and not r["abstained"]:
            have = number_tokens(obj["answer"])
            r["gold_number_recall"] = sum((n in have) or (re.sub(r"[.]", "", n) in have) for n in nums) / len(nums)
        elif nums:
            r["gold_number_recall"] = 0.0
    return r


def aggregate(items):
    def mean(key, pred=lambda r: True):
        v = [r[key] for r in items if pred(r) and r.get(key) is not None]
        return (sum(v) / len(v)) if v else None, len(v)
    n = len(items)
    out = {"j000": VERSION, "items": n,
           "format_strict_rate": sum(r["format"] == "STRICT" for r in items) / n,
           "format_valid_rate": sum(r["format_valid"] for r in items) / n}
    oc = [r.get("abstention_outcome") for r in items]
    tp, fp, fn = oc.count("TP"), oc.count("FP"), oc.count("FN")
    out["abstention"] = {"TP": tp, "FP": fp, "FN": fn, "TN": oc.count("TN"),
                         "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None}
    scorable = lambda r: r.get("content_scorable") and not r.get("abstained")  # noqa: E731
    for k in ("citation_valid", "citation_declared_equals_inline", "answer_without_citation"):
        v = [r[k] for r in items if scorable(r)]
        out[k + "_rate"] = (sum(v) / len(v)) if v else None
    for k in ("sentence_citation_coverage", "cited_relevant_doc_share", "vietnamese_word_share", "answer_chars"):
        out[k] = dict(zip(("mean", "n"), mean(k, scorable)))
    out["gold_number_recall"] = dict(zip(("mean", "n"), mean("gold_number_recall",
                                                             lambda r: r.get("gold_number_tokens", 0) > 0
                                                             and r.get("gold_answerable"))))
    out["context_has_relevant_doc_rate"] = (sum(bool(r.get("context_has_relevant_doc")) for r in items) / n)
    return out

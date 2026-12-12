"""SA-10: data minimisation for the inference runtime.

Stage A's runtime query object carried ``groups`` (derived from Gold diagnostic labels) next to ``qid`` and ``question``;
the runners searched only on the question but copied the groups into the rankings. From Stage B the runtime receives
exactly ``qid`` and ``question``. ``answer_kind``, cohort, groups, QREL, Gold answers and any diagnostic label stay with the
offline evaluator, which joins them by ``qid`` after the run. Historical Stage A input objects are not changed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

RUNTIME_QUERY_SCHEMA = "sl26-runtime-queries-v1"
RUNTIME_QUERY_KEYS = frozenset({"qid", "question"})
# Never allowed in the runtime object (non-exhaustive: anything outside RUNTIME_QUERY_KEYS is refused anyway).
EVALUATOR_ONLY = frozenset({"groups", "answer_kind", "cohort", "qrel", "qrels", "gold", "gold_answer", "answer",
                            "relevant", "relevance", "judgments", "split", "difficulty", "labels"})


class RuntimeInputDenied(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


def project_runtime_queries(rows: list[dict]) -> bytes:
    """Offline step (operator side): build the runtime object from the evaluator's query file. Only qid/question."""
    seen, out = set(), []
    for r in rows:
        qid, q = r.get("qid"), r.get("question")
        if not isinstance(qid, str) or not qid or not isinstance(q, str) or not q.strip():
            raise RuntimeInputDenied("DENY_QUERY_FIELDS", "qid/question")
        if qid in seen:
            raise RuntimeInputDenied("DENY_QUERY_FIELDS", "duplicate qid")
        seen.add(qid)
        out.append({"qid": qid, "question": q})
    return b"".join(json.dumps(r, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n" for r in out)


def load_runtime_queries(path: Path, expected_count: int, expected_sha256: str | None = None) -> list[dict]:
    """Runtime side: refuse any field other than qid/question, before any query is encoded."""
    data = Path(path).read_bytes()
    if expected_sha256 is not None and hashlib.sha256(data).hexdigest() != expected_sha256:
        raise RuntimeInputDenied("DENY_QUERY_OBJECT", "sha256")
    rows = [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]
    for r in rows:
        keys = set(r)
        if keys != RUNTIME_QUERY_KEYS:
            leaked = sorted(keys & EVALUATOR_ONLY)
            raise RuntimeInputDenied("DENY_EVALUATOR_LABEL_IN_RUNTIME" if leaked else "DENY_QUERY_FIELDS",
                                     ",".join(leaked) or "fields")
        if not isinstance(r["question"], str) or not r["question"].strip():
            raise RuntimeInputDenied("DENY_QUERY_FIELDS", "empty question")
    if len(rows) != expected_count or len({r["qid"] for r in rows}) != len(rows):
        raise RuntimeInputDenied("DENY_QUERY_FIELDS", "count/duplicates")
    return rows


def _is_digest(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def load_runtime_queries_strict(path: Path, *, expected_count: int, expected_sha256: str | None,
                                expected_qids_sha256: str | None) -> list[dict]:
    """Stage B (RA-03): mandatory strict contract, no fallback. The digest and the qid set are required; the bytes must be
    the canonical serialization (``project_runtime_queries``). Order of checks gives the most specific code:
    digest present -> labels/fields -> count/duplicates -> qid set (split) -> canonical bytes -> SHA-256 (text)."""
    if not _is_digest(expected_sha256) or not _is_digest(expected_qids_sha256):
        raise RuntimeInputDenied("DENY_QUERY_DIGEST_MISSING", "pinned digest")
    data = Path(path).read_bytes()
    try:
        rows = [json.loads(line) for line in data.decode("utf-8").split("\n") if line]
    except (ValueError, UnicodeDecodeError):
        raise RuntimeInputDenied("DENY_QUERY_FIELDS", "not JSONL") from None
    for r in rows:
        if not isinstance(r, dict):
            raise RuntimeInputDenied("DENY_QUERY_FIELDS", "row")
        keys = set(r)
        if keys != RUNTIME_QUERY_KEYS:
            leaked = sorted(keys & EVALUATOR_ONLY)
            raise RuntimeInputDenied("DENY_EVALUATOR_LABEL_IN_RUNTIME" if leaked else "DENY_QUERY_FIELDS",
                                     ",".join(leaked) or "fields")
        if not isinstance(r["qid"], str) or not r["qid"] or not isinstance(r["question"], str) or not r["question"].strip():
            raise RuntimeInputDenied("DENY_QUERY_FIELDS", "qid/question")
    qids = [r["qid"] for r in rows]
    if len(rows) != expected_count or len(set(qids)) != len(qids):
        raise RuntimeInputDenied("DENY_QUERY_FIELDS", "count/duplicates")
    if hashlib.sha256("\n".join(sorted(qids)).encode("utf-8")).hexdigest() != expected_qids_sha256:
        raise RuntimeInputDenied("DENY_QUERY_SPLIT", "qid set differs from the approved Development set")
    if data != project_runtime_queries(rows):
        raise RuntimeInputDenied("DENY_QUERY_OBJECT", "non-canonical serialization")
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise RuntimeInputDenied("DENY_QUERY_DIGEST", "query object differs from the approved digest")
    return rows


def ranking_row_is_label_free(row: dict) -> bool:
    """Regression check for published rankings: no evaluator-only field anywhere at the top level."""
    return not (set(row) & EVALUATOR_ONLY)

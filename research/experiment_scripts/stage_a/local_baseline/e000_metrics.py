"""Frozen document-projection evaluator for the owner-approved E000 run."""

from __future__ import annotations

from collections.abc import Sequence
from math import fsum, log2

SERIES = {"docs_from_top10_chunks": 10, "unique_docs_from_top50_chunks": 50}
METRICS = ("doc_recall_at_5", "doc_mrr_best_at_10", "doc_ndcg_linear_at_10")


def project(ranked_documents: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(ranked_documents))


def labels(ranked: Sequence[str], grades: dict[str, int]) -> list[dict[str, str | int]]:
    return [
        {"document_id": doc, "judgment": grades[doc] if doc in grades else "UNJUDGED"}
        for doc in ranked
    ]


def _dcg(grades: Sequence[int]) -> float:
    return fsum(grade / log2(rank + 1) for rank, grade in enumerate(grades, start=1))


def score(ranked: Sequence[str], grades: dict[str, int]) -> dict[str, float | None]:
    if len(ranked) != len(set(ranked)) or any(grade not in (0, 1, 2, 3) for grade in grades.values()):
        raise ValueError("expected unique documents and frozen grades 0–3")
    positive = {doc: grade for doc, grade in grades.items() if grade > 0}
    if not positive:
        return dict.fromkeys(METRICS)
    top_grades = [grades.get(doc, 0) for doc in ranked[:10]]
    best = max(positive.values())
    first = next((i for i, grade in enumerate(top_grades, 1) if grade == best), None)
    ideal = sorted(positive.values(), reverse=True)[:10]
    return {
        "doc_recall_at_5": sum(doc in positive for doc in ranked[:5]) / len(positive),
        "doc_mrr_best_at_10": 1 / first if first else 0.0,
        "doc_ndcg_linear_at_10": _dcg(top_grades) / _dcg(ideal),
    }


def evaluate(ranked_documents: Sequence[str], grades: dict[str, int]) -> dict:
    if len(ranked_documents) > 50:
        raise ValueError("more than the approved 50 candidates")
    result = {}
    for name, limit in SERIES.items():
        chunks = ranked_documents[:limit]
        documents = project(chunks)
        result[name] = {
            "documents": labels(documents, grades),
            "metrics": score(documents, grades),
            "chunk_count": len(chunks),
            "unique_depth": len(documents),
            "duplicate_rate": 1 - len(documents) / len(chunks) if chunks else None,
            "unjudged_chunks": sum(doc not in grades for doc in chunks),
            "unjudged_documents": sum(doc not in grades for doc in documents),
        }
    return result


def aggregate(scores: Sequence[dict[str, float | None]]) -> dict:
    result = {}
    for name in METRICS:
        observed = [values[name] for values in scores if values[name] is not None]
        numerator = fsum(observed)
        result[name] = {
            "value": numerator / len(observed) if observed else None,
            "numerator": numerator,
            "denominator": len(observed),
        }
    return result

"""Exploratory retrieval metrics over chunk-level qrels. Pure functions; no model, no file.

A span counts as evidence in this index only when the Gold mapper could place it there by
containment (FULL_SINGLE_CHUNK or SPLIT_ACROSS_CHUNKS). Numerators and denominators are reported
together, and a case whose evidence is not in the index is never mixed silently with one whose
evidence is.
"""

from __future__ import annotations

import csv
import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

MAPPED = frozenset({"FULL_SINGLE_CHUNK", "SPLIT_ACROSS_CHUNKS"})


@dataclass(frozen=True)
class SpanQrel:
    case_id: str
    source_id: str
    span_no: str
    grade: int
    status: str
    chunk_ids: tuple[str, ...]

    @property
    def mapped(self) -> bool:
        return self.status in MAPPED and bool(self.chunk_ids)


def read_qrels(path: Path) -> dict[str, list[SpanQrel]]:
    """``01_chunk_qrels_proposed.csv`` of the Gold mapper. Absence pairs (grade 0) carry no span."""
    by_case: dict[str, list[SpanQrel]] = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            by_case[row["case_id"]].append(
                SpanQrel(
                    row["case_id"],
                    row["source_id"],
                    row["span_no"],
                    int(row["grade"] or 0),
                    row["mapping_status"],
                    tuple(c for c in row["chunk_ids"].split(";") if c),
                )
            )
    return dict(by_case)


def positive(spans: Iterable[SpanQrel]) -> list[SpanQrel]:
    return [s for s in spans if s.grade > 0]


def coverage_class(spans: Sequence[SpanQrel]) -> str:
    """FULL: every positive span is in this index. PARTIAL: some are. NONE: none. NO_POSITIVE: the
    Gold gives this case no positive span (an abstention or absence case)."""
    wanted = positive(spans)
    if not wanted:
        return "NO_POSITIVE"
    mapped = sum(s.mapped for s in wanted)
    if mapped == len(wanted):
        return "FULL"
    return "PARTIAL" if mapped else "NONE"


def chunk_grades(spans: Iterable[SpanQrel]) -> dict[str, int]:
    grades: dict[str, int] = {}
    for span in spans:
        if span.mapped:
            for chunk in span.chunk_ids:
                grades[chunk] = max(grades.get(chunk, 0), span.grade)
    return grades


def recall_at(ranked: Sequence[str], spans: Sequence[SpanQrel], k: int) -> int | None:
    """1 if a chunk of a grade-2 span is in the top k; None if no grade-2 span is mapped."""
    wanted = {c for c, g in chunk_grades(spans).items() if g == 2}
    if not wanted:
        return None
    return int(bool(wanted & set(ranked[:k])))


def evidence_recall_at(ranked: Sequence[str], spans: Sequence[SpanQrel], k: int) -> float | None:
    """Share of the positive spans with at least one chunk in the top k. An unmapped span counts in
    the denominator and can never be found. None if the case has no positive span."""
    wanted = positive(spans)
    if not wanted:
        return None
    top = set(ranked[:k])
    return sum(bool(top & set(s.chunk_ids)) for s in wanted if s.mapped) / len(wanted)


def reciprocal_rank_at(ranked: Sequence[str], spans: Sequence[SpanQrel], k: int) -> float | None:
    grades = chunk_grades(spans)
    if not grades:
        return None
    best = max(grades.values())
    for rank, chunk in enumerate(ranked[:k], start=1):
        if grades.get(chunk) == best:
            return 1 / rank
    return 0.0


def ndcg_at(ranked: Sequence[str], spans: Sequence[SpanQrel], k: int) -> float | None:
    grades = chunk_grades(spans)
    if not grades:
        return None
    gain = sum(grades.get(c, 0) / math.log2(i + 2) for i, c in enumerate(ranked[:k]))
    ideal = sorted(grades.values(), reverse=True)[:k]
    return gain / sum(g / math.log2(i + 2) for i, g in enumerate(ideal))


@dataclass(frozen=True)
class Rate:
    numerator: float
    denominator: int

    @property
    def value(self) -> float | None:
        return self.numerator / self.denominator if self.denominator else None

    def as_dict(self) -> dict[str, float | int | None]:
        value = self.value
        return {
            "numerator": round(self.numerator, 6),
            "denominator": self.denominator,
            "value": None if value is None else round(value, 4),
        }


def mean_rate(values: Iterable[float | int | None]) -> Rate:
    known = [v for v in values if v is not None]
    return Rate(math.fsum(known), len(known))


def percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[round(q) - 1]


def retrieval_summary(
    rankings: Mapping[str, Sequence[str]],
    qrels: Mapping[str, Sequence[SpanQrel]],
    cases: Iterable[str],
) -> dict[str, dict[str, float | int | None]]:
    cases = list(cases)
    summary: dict[str, dict[str, float | int | None]] = {}
    for k in (5, 10):
        summary[f"recall@{k}"] = mean_rate(
            recall_at(rankings[c], qrels.get(c, ()), k) for c in cases
        ).as_dict()
        summary[f"evidence_recall@{k}"] = mean_rate(
            evidence_recall_at(rankings[c], qrels.get(c, ()), k) for c in cases
        ).as_dict()
        summary[f"mrr@{k}"] = mean_rate(
            reciprocal_rank_at(rankings[c], qrels.get(c, ()), k) for c in cases
        ).as_dict()
        summary[f"ndcg@{k}"] = mean_rate(
            ndcg_at(rankings[c], qrels.get(c, ()), k) for c in cases
        ).as_dict()
    return summary

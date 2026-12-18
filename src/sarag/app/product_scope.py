"""Product functional layer over the served index (PFR-01/02/03), version ``PRODUCT_SCOPE_VERSION``.

Product only. The frozen research pipeline, its configurations, corpora and indexes are not
changed: this layer decides WHICH admitted members of the served index dense retrieval may return
for one question, and adds public source metadata to citations. Its inputs are

* the product source metadata (``ProductSources``), a versioned JSON file built from the source
  registry (programme and cycle of each source document, only from registry records, never from
  title similarity; the official URL only where the registry ties it to the indexed bytes), and
* the words of the served documents (``doc_terms``), read from the index at load time.

Evidence eligibility (``resolve``):

* **scope**: a programme chosen in the UI limits evidence to that programme's documents; a cycle
  limits it to the documents bound to that cycle, or, when none is bound, to the programme's
  documents not bound to another cycle (reported as ``PROGRAMME_FALLBACK``, not a cycle filter);
* **named entities**: a question that names something (a capitalised term or acronym that is
  specific to some documents) may only be answered from documents that mention it. A document that
  never names the university or programme asked about is not evidence about it. A name absent from
  every served document ends the request (``ENTITY_NOT_FOUND``) before any model call;
* **conflict**: a name that identifies one other programme, asked under a different chosen
  programme, is not answered silently from the chosen one (``SCOPE_CONFLICT``), unless the question
  compares (then both sets are eligible, retrieved per group so neither crowds the other out);
* **follow-up**: without a chosen programme and without a name, a follow-up inherits the programme
  of the previous verified answer (server-recorded provenance), when that answer used one programme.

``GENERIC_SHARE`` is corpus statistics (a term in more than a quarter of the documents names no
particular programme), not a similarity threshold on answers.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PRODUCT_SCOPE_VERSION = "sl-product-scope-v1"
METADATA_FORMAT = "sl-product-source-metadata"
SCOPE_ID = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,31}$")  # the BFF's programme/cycle ID pattern
GENERIC_SHARE = 0.25
# Sentence-initial words are capitalised by grammar; common English openers are never names.
OPENERS = frozenset(
    [
        "hello",
        "hi",
        "hey",
        "please",
        "thanks",
        "thank",
        "what",
        "which",
        "where",
        "when",
        "why",
        "how",
        "does",
        "did",
        "can",
        "could",
        "would",
        "should",
        "will",
        "tell",
        "give",
        "show",
        "list",
        "are",
        "was",
        "were",
        "the",
        "this",
        "that",
        "there",
    ]
)
COMPARISON = ("so sanh", "compare", "khac nhau", "giong nhau", "doi chieu", "versus", " vs ")
VERIFIED_LINK = frozenset({"VERIFIED_EXACT_DOCUMENT", "VERIFIED_SOURCE_WITH_VERSION_LIMITATION"})
LINK_KINDS = frozenset({"DIRECT", "LANDING_PAGE"})
_TOKEN = re.compile(r"\w+", re.UNICODE)
_SENTENCE_END = re.compile(r"[.!?]\s*$")


def fold(text: str) -> str:
    """Lower case without Vietnamese diacritics (đ -> d): "Đại học" == "dai hoc"."""
    t = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in t if not unicodedata.combining(ch)).lower()


def terms(text: str) -> frozenset[str]:
    return frozenset(w for w in _TOKEN.findall(fold(text)) if len(w) >= 3 and not w.isdigit())


@dataclass(frozen=True)
class SourceMeta:
    programmes: tuple[str, ...]
    cycle: str | None = None
    published: str | None = None
    url: str | None = None
    url_kind: str | None = None
    verification: str = "URL_UNAVAILABLE"


class ProductSources:
    """The product source metadata of one served index (``index_id``)."""

    def __init__(self, index_id: str, sources: Mapping[str, SourceMeta]) -> None:
        self.index_id = index_id
        self._sources = dict(sources)

    @classmethod
    def from_json(cls, data: Mapping[str, Any], index_id: str) -> ProductSources:
        if data.get("format") != METADATA_FORMAT or data.get("version") != "1":
            raise ValueError("PRODUCT_SOURCES_FORMAT")
        if data.get("index_id") != index_id:
            raise ValueError("PRODUCT_SOURCES_INDEX_MISMATCH")
        out: dict[str, SourceMeta] = {}
        for doc, m in dict(data.get("sources") or {}).items():
            programmes = tuple(p for p in m.get("programmes") or () if SCOPE_ID.match(str(p)))
            cycle = m.get("cycle")
            url, kind = m.get("url"), m.get("url_kind")
            verified = m.get("verification") in VERIFIED_LINK and kind in LINK_KINDS
            if not (verified and _https(url)):
                url, kind = None, None
            published = m.get("published")
            out[str(doc)] = SourceMeta(
                programmes=programmes,
                cycle=cycle if isinstance(cycle, str) and SCOPE_ID.match(cycle) else None,
                published=published if _iso_date(published) else None,
                url=url,
                url_kind=kind,
                verification=str(m.get("verification") or "URL_UNAVAILABLE"),
            )
        return cls(index_id, out)

    @classmethod
    def load(cls, path: str | Path, index_id: str) -> ProductSources:
        return cls.from_json(json.loads(Path(path).read_text(encoding="utf-8")), index_id)

    def programmes_of(self, document_id: str) -> tuple[str, ...]:
        m = self._sources.get(document_id)
        return m.programmes if m else ()

    def cycle_of(self, document_id: str) -> str | None:
        m = self._sources.get(document_id)
        return m.cycle if m else None

    def programme_docs(self, programme_id: str, documents: Iterable[str]) -> set[str]:
        return {d for d in documents if programme_id in self.programmes_of(d)}

    def public_source(self, document_id: str) -> dict[str, Any] | None:
        """What a citation may show about its document: the official link only when verified."""
        m = self._sources.get(document_id)
        if m is None:
            return None
        out: dict[str, Any] = {
            "published": m.published,
            "url": None,
            "url_kind": None,
            "host": None,
        }
        if m.url and m.url_kind:
            out.update(url=m.url, url_kind=m.url_kind, host=urlparse(m.url).netloc)
            # An HTML page was captured at a point in time; the live page may have changed since.
            out["version_note"] = m.verification == "VERIFIED_SOURCE_WITH_VERSION_LIMITATION"
        return out


def _https(url: object) -> bool:
    if not isinstance(url, str) or len(url) > 2000:
        return False
    p = urlparse(url)
    return p.scheme == "https" and bool(p.netloc) and not p.username and not p.password


def _iso_date(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is not None


@dataclass(frozen=True)
class Entity:
    text: str  # the user's own words (folded), shown back in the scope note
    docs: frozenset[str]  # served documents that mention it; empty: named nowhere


def entities(query: str, doc_terms: Mapping[str, frozenset[str]]) -> list[Entity]:
    """Names in the question: runs of capitalised words (an acronym counts), each reduced to the
    terms specific to some documents. A run whose specific terms co-occur in no document is split
    into one entity per term (two names side by side)."""
    n = len(doc_terms)
    cap = max(1, int(GENERIC_SHARE * n))

    def docs_of(t: str) -> frozenset[str]:
        return frozenset(d for d, ts in doc_terms.items() if t in ts)

    runs: list[list[tuple[str, str, bool]]] = []
    current: list[tuple[str, str, bool]] = []
    initial = True
    pos = 0
    for m in _TOKEN.finditer(query):
        raw = m.group(0)
        gap = query[pos : m.start()]
        pos = m.end()
        if _SENTENCE_END.search(gap):
            initial = True
        folded = fold(raw)
        capital = raw[:1].isupper()
        usable = capital and len(folded) >= 3 and not folded.isdigit()
        # A sentence-initial word is capitalised by grammar: it can be a name only if it is plain
        # ASCII (a foreign name or acronym), never a Vietnamese word, and not an English opener.
        if usable and initial and (not raw.isascii() or folded in OPENERS):
            usable = False
        if usable and current and gap.strip():  # punctuation between words ends a name
            runs.append(current)
            current = []
        if usable:
            current.append((raw, folded, initial))
        elif current:
            runs.append(current)
            current = []
        initial = False
    if current:
        runs.append(current)

    out: list[Entity] = []
    for run in runs:
        specific: list[tuple[str, frozenset[str]]] = []
        unknown: list[str] = []
        for _raw, folded, _first in run:
            d = docs_of(folded)
            if not d:
                unknown.append(folded)
            elif len(d) <= cap:
                specific.append((folded, d))
        if specific:
            common = frozenset.intersection(*(d for _, d in specific))
            if common:
                out.append(Entity(" ".join(t for t, _ in specific), common))
            else:
                out.extend(Entity(t, d) for t, d in specific)
        elif unknown:
            out.append(Entity(" ".join(unknown), frozenset()))
    return out


def comparing(query: str) -> bool:
    q = f" {fold(query)} "
    return any(k in q for k in COMPARISON)


@dataclass(frozen=True)
class ScopeDecision:
    """``groups``: None = every served document; otherwise retrieval runs per group (each a set of
    eligible documents) and the hits are interleaved. ``reason``: an ABSTAIN reason before
    retrieval (no model call)."""

    groups: tuple[frozenset[str], ...] | None
    reason: str | None = None
    applied: str = "NONE"
    programme_id: str | None = None
    cycle_id: str | None = None
    cycle_filter: str | None = None
    entities: tuple[str, ...] = ()
    not_found: tuple[str, ...] = ()
    comparison: bool = False
    eligible: frozenset[str] | None = field(default=None)

    @property
    def history_scope(self) -> frozenset[str] | None:
        """Documents an earlier answer must touch to stay in the prompt: only under a programme
        the learner chose (switching programme drops answers about the old one). A name in the
        question narrows evidence, not the conversation (follow-ups and comparisons keep it)."""
        return self.eligible if self.applied.startswith("PROGRAMME") else None

    def public(self) -> dict[str, Any]:
        return {
            "version": PRODUCT_SCOPE_VERSION,
            "applied": self.applied,
            "programme_id": self.programme_id,
            "cycle_id": self.cycle_id,
            "cycle_filter": self.cycle_filter,
            "entities": list(self.entities),
            "not_found": list(self.not_found),
            "comparison": self.comparison,
        }


def resolve(
    query: str,
    *,
    programme_id: str | None,
    cycle_id: str | None,
    inherited: str | None,
    doc_terms: Mapping[str, frozenset[str]],
    sources: ProductSources | None,
) -> ScopeDecision:
    served = frozenset(doc_terms)
    names = entities(query, doc_terms)
    unknown = tuple(e.text for e in names if not e.docs)
    known = [e for e in names if e.docs]
    compare = comparing(query)
    chosen = programme_id

    def make(
        groups: tuple[frozenset[str], ...] | None,
        reason: str | None,
        applied: str,
        *,
        cycle_filter: str | None = None,
        labels: tuple[str, ...] = (),
        not_found: tuple[str, ...] = (),
        eligible: frozenset[str] | None = None,
    ) -> ScopeDecision:
        return ScopeDecision(
            groups,
            reason,
            applied,
            chosen,
            cycle_id,
            cycle_filter,
            labels,
            not_found,
            compare,
            eligible,
        )

    if unknown:
        return make(
            None,
            "ENTITY_NOT_FOUND",
            "ENTITY",
            labels=tuple(e.text for e in known),
            not_found=unknown,
        )

    scope: frozenset[str] | None = None
    applied, cycle_filter = "NONE", None
    if programme_id is not None:
        if sources is None:
            # No product metadata for this index: the programme cannot be applied; said so.
            applied = "UNAVAILABLE"
        else:
            docs = sources.programme_docs(programme_id, served)
            applied = "PROGRAMME"
            if cycle_id is not None:
                bound = {d for d in docs if sources.cycle_of(d) == cycle_id}
                if bound:
                    docs, cycle_filter = bound, "CYCLE"
                else:
                    docs = {d for d in docs if sources.cycle_of(d) in (None, cycle_id)}
                    cycle_filter = "PROGRAMME_FALLBACK"
            if not docs:
                return make(None, "SCOPE_NO_SOURCES", applied, cycle_filter=cycle_filter)
            scope = frozenset(docs)
    elif inherited is not None and sources is not None and not known:
        docs = sources.programme_docs(inherited, served)
        if docs:
            scope, applied = frozenset(docs), "INHERITED"
            chosen = inherited

    if not known:
        groups0 = None if scope is None else (scope,)
        return make(groups0, None, applied, cycle_filter=cycle_filter, eligible=scope)

    within = scope if scope is not None else served
    groups: list[frozenset[str]] = []
    outside: list[Entity] = []
    for e in known:
        g = e.docs & within
        if g:
            groups.append(g)
        else:
            outside.append(e)
    labels = tuple(e.text for e in known)
    if outside:
        # Only under a chosen programme can a known name fall outside ``within``.
        identifying = [e for e in outside if _one_other_programme(e, sources, programme_id)]
        if identifying and (groups or compare):
            if not groups and scope is not None:
                groups.append(scope)  # "compare with X" under a chosen programme: its side too
            groups.extend(e.docs for e in identifying)  # comparison: both sides eligible
            applied += "+COMPARISON"
        elif identifying:
            return make(None, "SCOPE_CONFLICT", applied, cycle_filter=cycle_filter, labels=labels)
        elif not groups:
            return make(
                None, "ENTITY_NOT_IN_SCOPE", applied, cycle_filter=cycle_filter, labels=labels
            )
    unique = tuple(dict.fromkeys(groups))
    eligible = frozenset().union(*unique)
    if applied == "NONE":
        applied = "ENTITY"
    return make(unique, None, applied, cycle_filter=cycle_filter, labels=labels, eligible=eligible)


def _one_other_programme(e: Entity, sources: ProductSources | None, chosen: str | None) -> bool:
    """A name identifies another programme when every document mentioning it belongs to one and
    the same programme, which is not the chosen one (metadata needed; otherwise it is not)."""
    if sources is None:
        return False
    progs = {p for d in e.docs for p in sources.programmes_of(d)}
    return len(progs) == 1 and chosen not in progs


def inherited_programme(
    history: Sequence[Mapping[str, Any]], index_ref: str | None, sources: ProductSources | None
) -> str | None:
    """The programme of the newest verified answer in the history, if it used exactly one."""
    if sources is None:
        return None
    for h in reversed(history):
        if h.get("role") != "assistant" or h.get("index") != index_ref:
            continue
        docs = h.get("sources") or ()
        progs = {p for d in docs for p in sources.programmes_of(d)}
        return next(iter(progs)) if len(progs) == 1 else None
    return None


def interleave(lists: Sequence[Sequence[tuple[str, float]]], k: int) -> list[tuple[str, float]]:
    """Round-robin merge by rank, first occurrence wins: each group keeps its best hits."""
    out: list[tuple[str, float]] = []
    seen: set[str] = set()
    for i in range(max((len(x) for x in lists), default=0)):
        for lst in lists:
            if i < len(lst) and lst[i][0] not in seen:
                seen.add(lst[i][0])
                out.append(lst[i])
    return out[:k]

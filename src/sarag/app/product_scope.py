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
  of the previous verified answer (server-recorded provenance), when that answer used one programme;
* **premise** (PDA-05): the question's premise is checked against verified catalogue facts carried
  by metadata v2 (country, programme type, cycles, audience of the Explore programme). A
  contradiction (wrong country or programme type, a cycle of another programme) ends the request
  (``PREMISE_CONFLICT``) with the verified fact, so the UI can ask; a year outside the catalogue's
  cycles, an audience outside the verified level or a country absent from the catalogue is a note
  shown with the answer. No programme or institution name is known to the code.

Metadata v2 (PDA-02) adds the Explore programme of a source (by registry record, same source ID or
same official URL of the same raw bytes), several cycles per source, and the catalogue facts.
Version 1 files still load.

``GENERIC_SHARE`` is corpus statistics (a term in more than a quarter of the documents names no
particular programme), not a similarity threshold on answers.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PRODUCT_SCOPE_VERSION = "sl-product-scope-v2"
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
    cycles: tuple[str, ...] = ()
    published: str | None = None
    url: str | None = None
    url_kind: str | None = None
    verification: str = "URL_UNAVAILABLE"
    # v2: the Explore programmes this source maps to (by registry or official-URL evidence)
    explore: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProgrammeInfo:
    """Verified catalogue facts of an Explore programme (the published snapshot), used to check a
    question's premise; never to answer it."""

    name: str
    country: str | None = None
    level: str | None = None
    kind: str | None = None  # exchange | degree | research
    cycles: tuple[tuple[str, str, str], ...] = ()  # (cycle_id, label, kind)


class ProductSources:
    """The product source metadata of one served index (``index_id``)."""

    def __init__(
        self,
        index_id: str,
        sources: Mapping[str, SourceMeta],
        programmes: Mapping[str, ProgrammeInfo] | None = None,
    ) -> None:
        self.index_id = index_id
        self._sources = dict(sources)
        self.programmes = dict(programmes or {})

    @classmethod
    def from_json(cls, data: Mapping[str, Any], index_id: str) -> ProductSources:
        version = data.get("version")
        if data.get("format") != METADATA_FORMAT or version not in ("1", "2"):
            raise ValueError("PRODUCT_SOURCES_FORMAT")
        if data.get("index_id") != index_id:
            raise ValueError("PRODUCT_SOURCES_INDEX_MISMATCH")
        out: dict[str, SourceMeta] = {}
        for doc, m in dict(data.get("sources") or {}).items():
            cycles = (
                _ids(m.get("cycles"))
                if version == "2"
                else _ids([m.get("cycle")] if m.get("cycle") else [])
            )
            url, kind = m.get("url"), m.get("url_kind")
            verified = m.get("verification") in VERIFIED_LINK and kind in LINK_KINDS
            if not (verified and _https(url)):
                url, kind = None, None
            published = m.get("published")
            out[str(doc)] = SourceMeta(
                programmes=_ids(m.get("programmes")),
                cycles=cycles,
                published=published if _iso_date(published) else None,
                url=url,
                url_kind=kind,
                verification=str(m.get("verification") or "URL_UNAVAILABLE"),
                explore=_ids(m.get("explore_programmes")),
            )
        infos: dict[str, ProgrammeInfo] = {}
        for pid, p in dict(data.get("programmes") or {}).items():
            if not SCOPE_ID.match(str(pid)) or not isinstance(p, Mapping):
                continue
            cyc = tuple(
                (str(c), _text(v.get("label")) or "", _text(v.get("kind")) or "")
                for c, v in sorted(dict(p.get("cycles") or {}).items())
                if SCOPE_ID.match(str(c)) and isinstance(v, Mapping)
            )
            infos[str(pid)] = ProgrammeInfo(
                name=_text(p.get("name")) or str(pid),
                country=_text(p.get("country")),
                level=_text(p.get("level")),
                kind=_text(p.get("type")),
                cycles=cyc,
            )
        return cls(index_id, out, infos)

    @classmethod
    def load(cls, path: str | Path, index_id: str) -> ProductSources:
        return cls.from_json(json.loads(Path(path).read_text(encoding="utf-8")), index_id)

    def programmes_of(self, document_id: str) -> tuple[str, ...]:
        m = self._sources.get(document_id)
        return m.programmes if m else ()

    def subject_programmes_of(self, document_id: str) -> tuple[str, ...]:
        """The programme identity a document speaks for: its Explore programme(s) when mapped,
        otherwise its registry programme(s). One notice indexed under a registry ID and listed in
        Explore under another is one programme, not two."""
        m = self._sources.get(document_id)
        if m is None:
            return ()
        return m.explore or m.programmes

    def cycles_of(self, document_id: str) -> tuple[str, ...]:
        m = self._sources.get(document_id)
        return m.cycles if m else ()

    def programme_docs(self, programme_id: str, documents: Iterable[str]) -> set[str]:
        return {
            d
            for d in documents
            if programme_id in self.programmes_of(d)
            or programme_id in self.subject_programmes_of(d)
        }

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


def _ids(xs: Any) -> tuple[str, ...]:
    return tuple(str(x) for x in xs or () if SCOPE_ID.match(str(x)))


def _text(v: Any) -> str | None:
    return v if isinstance(v, str) and 0 < len(v) <= 200 else None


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


# PDA-05: a general gazetteer of country names (Vietnamese and English), not tied to any test or
# programme. Three kinds of match, to keep common Vietnamese words from reading as countries:
#   folded   unambiguous names, also typed without diacritics ("han quoc", "japan");
#   accented names whose folded form is a common phrase ("ăn đồ" folds to "an do"): as written;
#   cued     one-syllable names that are also common words (Pháp "law", Ý "idea", Đức, Nga...
#            are names too): only after a place word ("ở Pháp", "sang Úc", "nước Ý").
COUNTRIES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    # canonical name as in the Explore snapshot: (folded, accented, cued)
    "Hàn Quốc": (("han quoc", "korea"), (), ()),
    "Nhật Bản": (("nhat ban", "japan"), (), ("nhật",)),
    "Trung Quốc": (("trung quoc", "china"), (), ()),
    "Đài Loan": (("dai loan", "taiwan"), (), ()),
    "Singapore": (("singapore",), (), ()),
    "Hoa Kỳ": (("hoa ky", "united states", "usa"), (), ("mỹ",)),
    "Canada": (("canada",), (), ()),
    "Úc": (("australia",), (), ("úc",)),
    "Anh": (("vuong quoc anh", "united kingdom", "england"), (), ("anh",)),
    "Pháp": (("france",), (), ("pháp",)),
    "Đức": (("germany",), (), ("đức",)),
    "Ý": (("italy", "italia"), (), ("ý",)),
    "Áo": (("austria",), (), ("áo",)),
    "Bồ Đào Nha": (("bo dao nha", "portugal"), (), ()),
    "Tây Ban Nha": (("tay ban nha", "spain"), (), ()),
    "Hà Lan": (("netherlands",), ("hà lan",), ()),
    "Bỉ": (("belgium",), (), ("bỉ",)),
    "Thụy Điển": (("thuy dien", "sweden"), (), ()),
    "Thụy Sĩ": (("thuy si", "switzerland"), (), ()),
    "Phần Lan": (("phan lan", "finland"), (), ()),
    "Na Uy": (("na uy", "norway"), (), ()),
    "Đan Mạch": (("dan mach", "denmark"), (), ()),
    "Ba Lan": (("poland",), ("ba lan",), ()),
    "Séc": (("czech",), (), ("séc",)),
    "Hungary": (("hungary",), (), ()),
    "Nga": (("russia",), (), ("nga",)),
    "Ấn Độ": (("india",), ("ấn độ",), ()),
    "Thái Lan": (("thai lan", "thailand"), (), ()),
    "Malaysia": (("malaysia",), (), ()),
    "Indonesia": (("indonesia",), (), ()),
    "Philippines": (("philippines",), (), ()),
    "New Zealand": (("new zealand",), (), ()),
}
PLACE_CUES = frozenset({"ở", "tại", "nước", "sang", "đến", "tới", "du học"})
POSTGRAD = ("thac si", "tien si", "sau dai hoc", "nghien cuu sinh", "master", "phd", "postgraduate")
UNDERGRAD = ("cu nhan", "undergraduate", "sinh vien nam", "dai hoc nam")
DEGREE_WORDS = ("lay bang", "cap bang", "hoc toan khoa", "degree")
EXCHANGE_WORDS = ("trao doi", "exchange")
PROGRAMME_KINDS = frozenset({"exchange", "degree", "research"})
_YEAR = re.compile(r"(?<!\d)(20[1-3]\d)(?!\d)")


def _has(text: str, phrases: Iterable[str]) -> bool:
    return any(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", text) for p in phrases)


def countries(query: str) -> tuple[str, ...]:
    """Countries named in the question (canonical names), in gazetteer order."""
    folded = fold(query)
    lower = unicodedata.normalize("NFC", query).lower()
    words = _TOKEN.findall(lower)
    cued = {w for prev, w in pairwise(words) if prev in PLACE_CUES}
    cued |= {
        w for a, b, w in zip(words, words[1:], words[2:], strict=False) if f"{a} {b}" in PLACE_CUES
    }
    return tuple(
        c
        for c, (plain, accented, cue) in COUNTRIES.items()
        if _has(folded, plain) or _has(lower, accented) or any(w in cued for w in cue)
    )


def years(text: str) -> frozenset[int]:
    return frozenset(int(y) for y in _YEAR.findall(text))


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
    # PDA-05: premise findings from verified catalogue metadata (conflicts or notes), public
    premise: tuple[dict[str, Any], ...] = ()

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
            "premise": [dict(p) for p in self.premise],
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
        premise: tuple[dict[str, Any], ...] = (),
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
            premise or notes,
        )

    notes: tuple[dict[str, Any], ...] = ()

    # PDA-05: the question's premise against verified catalogue metadata, before retrieval. The
    # subject is the chosen programme, else the one the names identify, else the inherited one.
    # A country attached to a named programme ("X ở Y") is checked for each name, comparisons too.
    if sources is not None:
        clash = tuple(
            {
                "programme_id": pid,
                "programme": sources.programmes[pid].name,
                "kind": "COUNTRY",
                "verified": sources.programmes[pid].country,
                "asked": list(asked),
            }
            for pid, asked in bound_countries(query, known, sources)
            if sources.programmes[pid].country and sources.programmes[pid].country not in asked
        )
        if clash:
            # D2-05: the other premises of the same question are checked too and reported with
            # the conflict (a wrong level next to a wrong country), so none is left implied.
            who = programme_id or str(clash[0]["programme_id"])
            more, more_notes = (
                check_premise(query, who, cycle_id, sources) if not compare else ((), ())
            )
            return make(
                None,
                "PREMISE_CONFLICT",
                "PROGRAMME" if programme_id else "ENTITY",
                labels=tuple(e.text for e in known),
                premise=(
                    *clash,
                    *(c for c in more if c["kind"] != "COUNTRY"),
                    *more_notes,
                ),
            )
    if sources is not None and not compare:
        subject = programme_id or named_programme(known, sources)
        if subject is None and not known and inherited in sources.programmes:
            subject = inherited
        conflicts, notes = check_premise(query, subject, cycle_id, sources)
        if conflicts:
            return make(
                None,
                "PREMISE_CONFLICT",
                "PROGRAMME" if programme_id else "ENTITY",
                labels=tuple(e.text for e in known),
                premise=(*conflicts, *notes),  # D2-05: the notes too, nothing left implied
            )
        if subject in sources.programmes:
            # a country checked against the catalogue is a verified premise, not a missing name
            unknown = tuple(u for u in unknown if not countries(u))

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
                bound = {d for d in docs if cycle_id in sources.cycles_of(d)}
                if bound:
                    docs, cycle_filter = bound, "CYCLE"
                else:
                    docs = {
                        d
                        for d in docs
                        if not sources.cycles_of(d) or cycle_id in sources.cycles_of(d)
                    }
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
        # Two sides only if the question compares or also names the chosen programme: a word like
        # "GPA" that some of its documents contain does not make "GPA at another university" one.
        own = any(e not in outside and _names_programme(e, sources, programme_id) for e in known)
        if identifying and (compare or own):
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


def named_programme(known: Sequence[Entity], sources: ProductSources) -> str | None:
    """The one catalogue programme the names in a question identify: every name that identifies a
    single programme identifies the same one (names found in several programmes say nothing)."""
    found: set[str] = set()
    for e in known:
        pid = _catalogue_programme(e, sources)
        if pid is not None:
            found.add(pid)
    return next(iter(found)) if len(found) == 1 else None


def _catalogue_programmes(e: Entity, sources: ProductSources) -> frozenset[str]:
    """The catalogue programmes a name belongs to: at least half of the documents mentioning it are
    mapped to the catalogue (documents known only under a registry ID neither identify nor
    contradict); otherwise none."""
    mapped = {
        d: [p for p in sources.subject_programmes_of(d) if p in sources.programmes] for d in e.docs
    }
    if 2 * sum(1 for ps in mapped.values() if ps) < len(e.docs):
        return frozenset()
    return frozenset(p for ps in mapped.values() for p in ps)


def _catalogue_programme(e: Entity, sources: ProductSources) -> str | None:
    """The one catalogue programme a name identifies, if it is a single one."""
    progs = _catalogue_programmes(e, sources)
    return next(iter(progs)) if len(progs) == 1 else None


def _country_programme(e: Entity, sources: ProductSources) -> str | None:
    """A programme that fixes the country of a name. An institution with several programmes (all of
    them in one verified country) still has a verified country, so "X ở Y" is still checked."""
    progs = _catalogue_programmes(e, sources)
    where = {sources.programmes[p].country for p in progs}
    return min(progs) if progs and len(where) == 1 and None not in where else None


def _fold_map(text: str) -> tuple[str, list[int]]:
    """The folded text and, for each folded character, its index in ``text``."""
    out: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text):
        f = fold(ch)
        out.append(f)
        idx.extend([i] * len(f))
    return "".join(out), idx


def bound_countries(
    query: str, known: Sequence[Entity], sources: ProductSources
) -> list[tuple[str, tuple[str, ...]]]:
    """(programme, countries) for each name that identifies a catalogue programme and is followed,
    before the next name, by a place phrase ("X ở Y", "X đều ở Y", "X tại Y"): the country the
    question attaches to that programme. Used where several programmes are named."""
    text = unicodedata.normalize("NFC", query)
    folded, idx = _fold_map(text)
    spans = []
    for e in known:
        if countries(e.text):
            continue  # a country named in the question is the premise, not a programme name
        m = re.search(rf"(?<!\w){re.escape(e.text)}(?!\w)", folded)
        if m:
            spans.append((m.start(), m.end(), e))
    spans.sort(key=lambda s: s[0])
    out = []
    for i, (_, end, e) in enumerate(spans):
        pid = _country_programme(e, sources)
        if pid is None or end >= len(idx):
            continue
        stop = idx[spans[i + 1][0]] if i + 1 < len(spans) else len(text)
        segment = re.split(r"[,;:.?!]", text[idx[end] : stop])[0]
        head = _TOKEN.findall(segment.lower())[:3]
        if any(w in PLACE_CUES for w in head):
            found = countries(segment)
            if found:
                out.append((pid, found))
    return out


def check_premise(
    query: str, subject: str | None, cycle_id: str | None, sources: ProductSources
) -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    """(conflicts, notes). A conflict states a fact of the catalogue that contradicts the
    question (answering would accept a false premise): ABSTAIN and ask. A note is shown with the
    answer (the fact is relevant but the question may not assert the opposite). Only verified
    catalogue fields are used; no fact is inferred from a title or a year in a document name."""
    asked_countries = countries(query)
    info = sources.programmes.get(subject) if subject else None
    if info is None:
        catalogue = {p.country for p in sources.programmes.values() if p.country}
        missing = [c for c in asked_countries if c not in catalogue]
        note = (
            {"kind": "COUNTRY_NOT_IN_CATALOGUE", "asked": missing}
            if catalogue and missing
            else None
        )
        return (), ((note,) if note else ())
    base = {"programme_id": subject, "programme": info.name}
    conflicts: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    folded = fold(query)
    if info.country and asked_countries and info.country not in asked_countries:
        conflicts.append(
            {**base, "kind": "COUNTRY", "verified": info.country, "asked": list(asked_countries)}
        )
    asked_kind = (
        "degree"
        if _has(folded, DEGREE_WORDS)
        else "exchange"
        if _has(folded, EXCHANGE_WORDS)
        else None
    )
    if (
        info.kind in PROGRAMME_KINDS
        and asked_kind is not None
        and asked_kind != info.kind
        and "exchange" in (asked_kind, info.kind)
    ):
        conflicts.append(
            {**base, "kind": "PROGRAMME_TYPE", "verified": info.kind, "asked": asked_kind}
        )
    cycle_ids = [c for c, _, _ in info.cycles]
    if cycle_id is not None and cycle_ids and cycle_id not in cycle_ids:
        conflicts.append(
            {
                **base,
                "kind": "CYCLE_NOT_IN_PROGRAMME",
                "asked": cycle_id,
                "verified": [lab for _, lab, _ in info.cycles],
            }
        )
    asked_years = years(query)
    target = [(c, lab) for c, lab, _ in info.cycles if cycle_id is None or c == cycle_id]
    target_years = frozenset().union(*(years(lab) for _, lab in target)) if target else frozenset()
    if asked_years and target_years and not asked_years & target_years:
        notes.append(
            {
                **base,
                "kind": "CYCLE_YEAR",
                "asked": sorted(asked_years),
                "verified": [lab for _, lab in target],
            }
        )
    level = fold(info.level or "")
    if level and "chua xac minh" not in level:
        post = ("thac si", "tien si", "sau dai hoc", "nghien cuu sinh")
        postgrad_only = _has(folded, POSTGRAD) and not _has(level, post)
        undergrad_only = _has(folded, UNDERGRAD) and not _has(level, ("dai hoc", "cu nhan"))
        if postgrad_only or undergrad_only:
            notes.append({**base, "kind": "AUDIENCE", "verified": info.level})
    return tuple(conflicts), tuple(notes)


def _names_programme(e: Entity, sources: ProductSources | None, pid: str | None) -> bool:
    """A name of this programme: it identifies only this one, or is in its catalogue name."""
    if sources is None or pid is None:
        return False
    if {p for d in e.docs for p in sources.subject_programmes_of(d)} == {pid}:
        return True
    if pid not in sources.programmes:
        return False
    if _catalogue_programmes(e, sources) == {pid}:
        return True
    name = fold(sources.programmes[pid].name)
    return re.search(rf"(?<!\w){re.escape(e.text)}(?!\w)", name) is not None


def _one_other_programme(e: Entity, sources: ProductSources | None, chosen: str | None) -> bool:
    """A name identifies another programme when every document mentioning it belongs to one and
    the same programme, or to programmes that all carry the name in the catalogue, and none of them
    is the chosen one (metadata needed; otherwise it is not)."""
    if sources is None:
        return False
    progs = {p for d in e.docs for p in sources.subject_programmes_of(d)}
    if chosen in progs:
        return False
    if len(progs) == 1:
        return True
    # A name shared by several programmes identifies them when all of them are in one verified
    # country and at least one carries it in its catalogue name (an institution, or a programme
    # that an overview notice of the same family repeats). A common word that notices share is not
    # in a name; a name the chosen programme carries itself is not another programme.
    listed = _catalogue_programmes(e, sources)
    word = re.compile(rf"(?<!\w){re.escape(e.text)}(?!\w)")
    names = {
        p: word.search(fold(sources.programmes[p].name))
        for p in (*listed, chosen)
        if p in sources.programmes
    }
    if len(listed) < 2 or names.get(chosen or "") or not any(names[p] for p in listed):
        return False
    return _country_programme(e, sources) is not None or all(names[p] for p in listed)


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
        progs = {p for d in docs for p in sources.subject_programmes_of(d)}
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

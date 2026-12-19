"""D2 UAT-2: tie the cited evidence to the answer's checkable facts, deterministically.

The model (Gemini) may list its sources only in the ``citations`` array and write no inline
``[E1]`` marker, and the API used to show the first 300 characters of each cited chunk. So a
citation did not show the sentence that supports the claim. Here, without a model call:

* ``facts``: the dates (as ``YYYY-MM-DD``) and the amounts (3+ digits) a text states;
* ``best_excerpt``: a verbatim window of the cited chunk, cut at sentence boundaries, chosen for
  the answer's facts (then its words); nothing is added except "…" where text is left out;
* ``bind_markers``: only when the answer has no inline marker at all, a sentence gets the label
  of a cited item that states every fact of that sentence verbatim **with the same meaning**: a
  date of the same kind (deadline, opening, registration close, programme period; the rules of
  web/lib/r3/deadline.mjs), the same call/round when the sentence names one, an amount next to
  the same words, and the sentence's names (Porto, Minho) present in the source. Otherwise the
  sentence stays unmarked: nothing is guessed, and only labels the model itself cited are used.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from collections.abc import Mapping, Sequence

_DATE = re.compile(
    # "Ngày 20/2/20268. …": the sanitized text glued the next list number ("8.") to the year
    r"(?P<gd>\d{1,2})/(?P<gm>\d{1,2})/(?P<gy>\d{4})(?=\d{1,2}\.(?:\s|\[|$))"
    r"|(?P<iy>\d{4})-(?P<im>\d{1,2})-(?P<id>\d{1,2})"
    r"|(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})(?:[/.-](?P<y>\d{4}))?(?![\d/.-]*\d)"
    r"|(?P<vd>\d{1,2})\s+tháng\s+(?P<vm>\d{1,2})(?:\s*(?:năm|,)?\s*(?P<vy>\d{4}))?",
    re.IGNORECASE,
)
_AMOUNT = re.compile(
    r"(?<![\d.,/-])\d{1,3}(?:[.,]\d{3})+(?![\d.,]?\d)"  # 12.000.000
    r"|(?<![\d.,/-])\d{3,11}(?![\d/.,-]?\d)"  # 850, 1735
)
_MACHINE = re.compile(r"(?<!\d)\d{12,}(?!\d)")
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|\n+")
_WORD = re.compile(r"\w+", re.UNICODE)
INLINE = re.compile(r"\[E[0-9]+\]")
EXCERPT_CHARS = 360


def _valid(y: int | None, m: int, d: int) -> bool:
    if not 1 <= m <= 12 or d < 1:
        return False
    days = [
        31,
        29 if y is None or (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ]
    return d <= days[m - 1]


def _dates(text: str) -> list[tuple[str, int, int]]:
    """(iso, start, end); a date without a year takes the year of a later date in the text."""
    years: list[int | None] = []
    rest: list[tuple[int, int, int, int]] = []
    for mt in _DATE.finditer(text):
        g = mt.groupdict()
        y = g["gy"] or g["iy"] or g["y"] or g["vy"]
        m = g["gm"] or g["im"] or g["m"] or g["vm"]
        d = g["gd"] or g["id"] or g["d"] or g["vd"]
        if m is None or d is None:
            continue
        year = int(y) if y else None
        if not _valid(year, int(m), int(d)):
            continue
        years.append(year)
        rest.append((int(m), int(d), mt.start(), mt.end()))
    for i in range(len(years) - 2, -1, -1):
        if years[i] is None and years[i + 1] is not None:
            years[i] = years[i + 1]
    out = []
    for year, (mo, day, s, e) in zip(years, rest, strict=True):
        iso = f"{year:04d}-{mo:02d}-{day:02d}" if year else f"--{mo:02d}-{day:02d}"
        out.append((iso, s, e))
    return out


def facts(text: str | None) -> set[str]:
    """Dates (``YYYY-MM-DD``, or ``--MM-DD`` without a year) and amounts of 3+ digits."""
    if not text:
        return set()
    clean = _blank_machine(text)
    dates = _dates(clean)
    out = {iso for iso, _, _ in dates}
    spans = [(s, e) for _, s, e in dates]
    for mt in _AMOUNT.finditer(clean):
        if any(s <= mt.start() < e for s, e in spans):
            continue
        digits = re.sub(r"\D", "", mt.group())
        if 3 <= len(digits) <= 11 and not (len(digits) == 4 and digits.startswith(("19", "20"))):
            out.add(digits)  # a bare year is not an amount
    return out


def _covers(chunk_facts: set[str], wanted: set[str]) -> set[str]:
    hit = set()
    for f in wanted:
        if f in chunk_facts or (f.startswith("--") and any(c.endswith(f[1:]) for c in chunk_facts)):
            hit.add(f)
        elif not f.startswith("--") and f[:4].isdigit() and f"--{f[5:]}" in chunk_facts:
            hit.add(f)  # the source wrote the day without the year
    return hit


def _sentences(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for mt in _SENTENCE_END.finditer(text):
        if mt.start() > start:
            spans.append((start, mt.start()))
        start = mt.end()
    if start < len(text):
        spans.append((start, len(text)))
    return [(s, e) for s, e in spans if text[s:e].strip()]


def best_excerpt(chunk: str, answer: str | None, limit: int = EXCERPT_CHARS) -> str:
    """A verbatim window of ``chunk`` for ``answer``: the sentence with most of the answer's
    facts (then of its words) and its neighbours, within ``limit`` characters."""
    text = chunk or ""
    spans = _sentences(text)
    if not spans:
        return ""
    want = facts(answer)
    words = {w.lower() for w in _WORD.findall(answer or "") if len(w) > 2 and not w.isdigit()}

    def score(span: tuple[int, int]) -> tuple[int, int]:
        s = text[span[0] : span[1]].strip()
        hit = len(_covers(facts(s), want))
        # page furniture: a heading marker, a table rule, a page number, a machine number
        letters = sum(ch.isalpha() for ch in s)
        if not hit and (s.startswith("#") or letters < 4 or _MACHINE.fullmatch(s)):
            return (-1, -1)
        return (hit, len(words & {w.lower() for w in _WORD.findall(s)}))

    best = max(range(len(spans)), key=lambda i: score(spans[i]))
    if score(spans[best]) <= (0, 0):
        best = next((i for i, sp in enumerate(spans) if score(sp) >= (0, 0)), 0)
    lo, hi = best, best
    while True:  # grow around the best sentence while it fits
        grew = False
        if (
            hi + 1 < len(spans)
            and spans[hi + 1][1] - spans[lo][0] <= limit
            and score(spans[hi + 1]) >= (0, 0)
        ):
            hi, grew = hi + 1, True
        if lo > 0 and spans[hi][1] - spans[lo - 1][0] <= limit and score(spans[lo - 1]) >= (0, 0):
            lo, grew = lo - 1, True
        if not grew:
            break
    start, end = spans[lo][0], spans[hi][1]
    if end - start > limit:  # one long sentence: keep the part around the first fact found
        s = text[start:end]
        at = next((m.start() for m in _DATE.finditer(s) if _covers(facts(m.group()), want)), 0)
        a = max(0, min(at - limit // 3, len(s) - limit))
        cut = s[a : a + limit]
        return ("…" if a or start else "") + cut.strip() + "…"
    body = text[start:end].strip()
    return ("…" if start > 0 else "") + body + ("…" if end < len(text.rstrip()) else "")


def supported_facts(chunk: str, answer: str | None) -> list[str]:
    """The answer's facts that the cited chunk states verbatim (sorted)."""
    return sorted(_covers(facts(chunk), facts(answer)))


def _blank_machine(text: str) -> str:
    """Machine numbers (page-data IDs, timestamps) blanked, keeping every offset."""
    return _MACHINE.sub(lambda m: " " * len(m.group()), text)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.replace("đ", "d").replace("Đ", "D").lower()


# What a date is for, from the closest label before it: the same rules as web/lib/r3/deadline.mjs
# (KINDS, RANGE, LIMITS), so the API binds a source only where the page would read the same kind.
_KINDS = [
    ("PUBLISHED", r"\b(cong bo|ban hanh|dang tai|dang ngay|ngay ky|ky ngay|cap nhat)\b"),
    (
        "PROGRAMME",
        r"\b(bat dau|ket thuc) (chuong trinh|trao doi|khoa hoc|hoc ky|ky hoc|mobility|du an"
        r"|chuyen di|thuc tap)|khoi hanh|nhap hoc|thoi gian (thuc hien|trao doi|hoc tap|dien ra)"
        r"|ngay (di|ve|den)|bat dau (hoc|di)|mobility\b",
    ),
    ("OPENS", r"\b(mo dang ky|bat dau dang ky|bat dau nhan ho so|mo cong|mo nhan ho so|tu ngay)\b"),
    ("REG_CLOSE", r"\b(ket thuc dang ky|ket thuc nhan ho so|dong dang ky|dong cong)\b"),
    (
        "DUE",
        r"\b(han nop|han chot|han cuoi|han dang ky|han ung tuyen|het han|truoc ngay|cham nhat"
        r"|deadline|thoi han)\b",
    ),
]
_LIMITS = re.compile(r"\b(han che|gioi han|han muc|han quoc|tieng han|nguoi han)\b")
_RANGE = re.compile(r"^\s*(?:-|–|—|den|toi|den het|den ngay)\s*(?:ngay\s*)?$")
_CYCLE = re.compile(
    r"\b([1-9])(?:st|nd|rd|th)\s+call\b|\bcall\s*([1-9])\b|\b(?:dot|vong)\s*([1-9])\b"
)
_NAME = re.compile(r"\b[A-ZĐ][^\W\d_]{2,}\b|\b[A-Z]{2,}[0-9]+\b")
# Capitalised words that name no programme, place or partner.
_GENERIC = frozenset(
    {
        *("and", "application", "bong", "cac", "call", "cho", "chuong", "dai", "doi", "for"),
        *("gian", "guide", "han", "hoc", "khi", "nam", "neu", "ngay", "nguon", "nhung", "of"),
        *("sinh", "staff", "students", "tai", "thang", "the", "theo", "thoi", "trao", "trinh"),
        *("truong", "universidad", "universidade", "universita", "universitat", "universite"),
        *("university", "vien", "voi"),
    }
)


def _kind_before(segment: str) -> str:
    s = _LIMITS.sub(" ", _fold(segment))
    best, at = "RECORDED", -1
    for kind, rx in _KINDS:
        for m in re.finditer(rx, s):
            if m.start() >= at:
                at, best = m.start(), kind
    return best


def _date_sites(text: str) -> list[tuple[str, int, int, str]]:
    """(iso, start, end, kind) of every date: kind from the closest label within 60 characters
    before it; "A – B" / "từ A đến B" is one window, A opening and B closing."""
    dates = _dates(_blank_machine(text))
    kinds: list[str] = []
    for i, (_, s, _e) in enumerate(dates):
        prev_end = dates[i - 1][2] if i else 0
        if i and _RANGE.match(_fold(text[prev_end:s])):
            prev = kinds[i - 1]
            if prev in ("PROGRAMME", "PUBLISHED"):
                kinds.append(prev)
                continue
            kinds[i - 1] = "OPENS"
            kinds.append("REG_CLOSE" if prev == "REG_CLOSE" else "DUE")
            continue
        kinds.append(_kind_before(text[max(prev_end, s - 60) : s]))
    return [(iso, s, e, k) for (iso, s, e), k in zip(dates, kinds, strict=True)]


def _amount_sites(text: str) -> list[tuple[str, int, int]]:
    clean = _blank_machine(text)
    spans = [(s, e) for _, s, e in _dates(clean)]
    out = []
    for mt in _AMOUNT.finditer(clean):
        if any(s <= mt.start() < e for s, e in spans):
            continue
        digits = re.sub(r"\D", "", mt.group())
        if 3 <= len(digits) <= 11 and not (len(digits) == 4 and digits.startswith(("19", "20"))):
            out.append((digits, mt.start(), mt.end()))
    return out


def _same_date(a: str, b: str) -> bool:
    return a == b or ((a.startswith("--") or b.startswith("--")) and a[-6:] == b[-6:])


def _cycle(segment: str) -> str | None:
    """The closest call/round number in ``segment`` ("1st Call", "đợt 2"), if any."""
    found = [next(g for g in m.groups() if g) for m in _CYCLE.finditer(_fold(segment))]
    return found[-1] if found else None


def _bigrams(segment: str) -> set[tuple[str, str]]:
    words = [w for w in re.findall(r"[^\W\d_]+", _fold(segment)) if len(w) > 1]
    return set(itertools.pairwise(words))


_CLAUSE_END = re.compile(r"[.;!?\n](?!\d)")


def _context(text: str, s: int, e: int) -> set[tuple[str, str]]:
    """Word pairs within 40 characters of a number, inside its own clause only."""
    before = _CLAUSE_END.split(text[max(0, s - 40) : s])[-1]
    after = _CLAUSE_END.split(text[e : e + 40])[0]
    return _bigrams(before) | _bigrams(after)


def _names(sentence: str) -> set[str]:
    out = set()
    for i, m in enumerate(_NAME.finditer(sentence)):
        word = _fold(m.group())
        if word in _GENERIC or (i == 0 and m.start() == len(sentence) - len(sentence.lstrip())):
            continue
        out.add(word)
    return out


def _supports(sentence: str, chunk: str, doc_words: frozenset[str] = frozenset()) -> bool:
    """Does ``chunk`` state every fact of ``sentence`` with the same meaning? The sentence's names
    must appear in the chunk or elsewhere in the same document (``doc_words``: its folded words;
    a guide names its university on other pages than its deadline table)."""
    s_dates, s_amounts = _date_sites(sentence), _amount_sites(sentence)
    if not s_dates and not s_amounts:
        return False  # nothing checkable: a claim without a date or number is never auto-bound
    folded_chunk = _fold(chunk)
    names = _names(sentence)
    if names and not any(n in folded_chunk or n in doc_words for n in names):
        return False  # another programme or partner
    c_dates = _date_sites(chunk)
    cycle = _cycle(sentence)
    for iso, _s, _e, kind in s_dates:
        ok = False
        for c_iso, cs, _ce, c_kind in c_dates:
            if not _same_date(iso, c_iso) or c_kind != kind:
                continue
            if cycle is not None and _cycle(chunk[max(0, cs - 120) : cs]) != cycle:
                continue
            ok = True
            break
        if not ok:
            return False
    c_amounts = _amount_sites(chunk)
    for digits, s, e in s_amounts:
        near = _context(sentence, s, e)
        if not any(d == digits and near & _context(chunk, cs, ce) for d, cs, ce in c_amounts):
            return False
    return True


def bind_markers(
    answer: str,
    cited: Sequence[tuple[str, str]],
    doc_words: Mapping[str, frozenset[str]] | None = None,
) -> tuple[str, dict[str, int]]:
    """Inline markers for an answer that has none: a sentence gets ``[Ek]`` of each cited item
    that supports all its facts with the same meaning (``_supports``). Returns the text and, per
    label, how many sentences got it."""
    if not answer or INLINE.search(answer) or not cited:
        return answer, {}
    out: list[str] = []
    last = 0
    bound: dict[str, int] = {}
    for s, e in _sentences(answer):
        sentence = answer[s:e]
        words = doc_words or {}
        labels = [lb for lb, text in cited if _supports(sentence, text, words.get(lb, frozenset()))]
        labels = labels[:2]
        out.append(answer[last:s])
        if labels:
            body = sentence.rstrip()
            tail = ""
            while body and body[-1] in ".!?;:":
                tail, body = body[-1] + tail, body[:-1]
            marks = " ".join(f"[{lb}]" for lb in labels)
            out.append(f"{body} {marks}{tail}{sentence[len(sentence.rstrip()) :]}")
            for lb in labels:
                bound[lb] = bound.get(lb, 0) + 1
        else:
            out.append(sentence)
        last = e
    out.append(answer[last:])
    return "".join(out), bound

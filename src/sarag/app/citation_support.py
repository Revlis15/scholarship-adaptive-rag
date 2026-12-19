"""D2 UAT-2: tie the cited evidence to the answer's checkable facts, deterministically.

The model (Gemini) may list its sources only in the ``citations`` array and write no inline
``[E1]`` marker, and the API used to show the first 300 characters of each cited chunk. So a
citation did not show the sentence that supports the claim. Here, without a model call:

* ``facts``: the dates (as ``YYYY-MM-DD``) and the amounts (3+ digits) a text states;
* ``best_excerpt``: a verbatim window of the cited chunk, cut at sentence boundaries, chosen for
  the answer's facts (then its words); nothing is added except "…" where text is left out;
* ``bind_markers``: only when the answer has no inline marker at all, a sentence gets the label
  of a cited item whose text contains every fact of that sentence verbatim. A sentence without
  such facts, or whose facts no cited item contains, stays unmarked: nothing is guessed, and
  only labels the model itself cited are used.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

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
    clean = _MACHINE.sub(" ", text)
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


def bind_markers(answer: str, cited: Sequence[tuple[str, str]]) -> tuple[str, dict[str, int]]:
    """Inline markers for an answer that has none: a sentence gets ``[Ek]`` of each cited item
    whose text contains all its facts. Returns the text and, per label, how many sentences."""
    if not answer or INLINE.search(answer) or not cited:
        return answer, {}
    chunk_facts = [(label, facts(text)) for label, text in cited]
    out: list[str] = []
    last = 0
    bound: dict[str, int] = {}
    for s, e in _sentences(answer):
        sentence = answer[s:e]
        want = facts(sentence)
        labels = [lb for lb, cf in chunk_facts if want and _covers(cf, want) == want][:2]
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

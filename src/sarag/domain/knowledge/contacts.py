"""Contact e-mail classification and dense-index masking (D675).

Source documents, clean text and the internal chunk snapshot are never changed: provenance needs
them. What changes is what leaves the snapshot: index inputs carry no address at all; the LLM
prompt, citation excerpts and answers carry no person-named address. A role mailbox may later go to
an exact-lookup index, if the owner opts in.

Classification fails closed: an address is ROLE only when its whole local part is made of known
function words. Anything else counts as PERSON_NAMED, so an unknown address is protected. A
character the rule does not know is never dropped to make the rest of the address look like a role.

Known limits, no policy decided: a space before a dot ("a@b .edu"), words instead of symbols
("a at b dot edu"), a host without a dot ("a@localhost") and a comma for a dot ("a@b,edu").

Recognition (v5, RIR-02/05/08) starts from each "@" and reads outwards, once, so its cost is linear
in the text and no count of blanks can step around it. The whole local part is read before anything
is classified: a mailbox never loses its first half to a separator and turns into a role suffix.

An address may be shown only through ``published_contacts`` (owner decision, 2026-11-05), which
needs evidence of why the document published it. The class PERSON_NAMED never proves that an
address may be shown.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

# v3: letters of any script, full-width @, "[at]" and "(at)", space or line break around "@" or
# after the first dot, and a local part wrapped over a line. PDF text breaks addresses these ways.
# v4: any run of blanks there, zero-width characters included (IR-03), and a local part is a role
# only if every character of it is understood (IR-02).
# v5: read outwards from the "@", linear, with no limit on blanks. "/", "|", "\\", "{" and "}" no
# longer end a local part, and a quoted or bracketed local part is recognised.
# v6: also mask Vietnamese phone contacts in outbound text and bind that rule to the index pin.
RULE_VERSION = "contacts-v6"
MASK = "[EMAIL]"
PHONE_MASK = "[PHONE]"
# No phone number has owner-approved disclosure in the current corpus. Limit the match to
# Vietnamese mobile/area-code shapes. Currency amounts and ordinary dates stay intact.
# These are outbound redactions only: immutable source text remains provenance evidence.
_PHONE = re.compile(
    r"(?<![\w])(?:\+84|0)[\s.\-]?(?:[35789](?:[\s.\-]?\d){8}"
    r"|2(?:[\s.\-]?\d){8,10})(?![\w])",
    re.IGNORECASE,
)
_CURRENCY_AFTER = re.compile(r"\s*(?:vnd|vnđ|đồng|đ)\b", re.IGNORECASE)


def mask_phone_contacts(text: str) -> str:
    """Hide unapproved public phone contacts in embeddings, prompts and citations.

    We do not remove phone text from the original RAW or canonical provenance.
    A phone-shaped money amount followed by a currency unit is not a phone.
    """

    def replace(match: re.Match[str]) -> str:
        return match.group(0) if _CURRENCY_AFTER.match(text, match.end()) else PHONE_MASK

    return _PHONE.sub(replace, text)


_INVISIBLE = "\u200b\u200c\u200d\u2060\ufeff\u00ad"
_BLANK_CLASS = rf"\s{_INVISIBLE}"
_AT = re.compile(r"[@＠]|\[at\]|\(at\)", re.IGNORECASE)
_KNOWN_ENDING = (
    r"(?:com|org|net|edu|ac|de|fr|pt|vn|jp|kr|tw|cn|it|uk|eu|at|es|nl|ch|se|no|fi|us|ca|au)"
)
_LABEL = rf"[\w\-\u0300-\u036f{_INVISIBLE}]+"
_DOMAIN = re.compile(
    rf"{_LABEL}(?:(?:\.{_LABEL}|\.[{_BLANK_CLASS}]+{_KNOWN_ENDING}\b)+"
    rf"|\.[{_BLANK_CLASS}]+[a-z]{{2,3}}\b)",
    re.IGNORECASE,
)
# What ends a local part. Anything else belongs to it, so a character this rule did not foresee
# cannot cut an address in two and leave its first half outside the match.
_LOCAL_STOP = frozenset('@＠()[]<>:;,"•●▪·…–—“”‘’«»。，；：（）【】《》、')
_CLOSING = {")": "(", "]": "[", ">": "<", '"': '"'}
_WRAPPED_PREFIX = re.compile(r"[\w%+\-]+\.\n")
_SEPARATOR = re.compile(rf"[{_BLANK_CLASS}]+")
_AT_FORM = re.compile(r"\[at\]|\(at\)|＠", re.IGNORECASE)
_ROLE_WORDS = frozenset(
    {
        "admission",
        "admissions",
        "admin",
        "apply",
        "contact",
        "edu",
        "education",
        "enquiries",
        "exchange",
        "global",
        "help",
        "helpdesk",
        "igses",
        "inbound",
        "incoming",
        "info",
        "international",
        "intl",
        "mobility",
        "office",
        "oia",
        "outgoing",
        "outbound",
        "registrar",
        "scholarship",
        "scholarships",
        "secretariat",
        "student",
        "students",
        "support",
        "welcome",
    }
)
_MAX_WRAPPED = 256  # how far back a closing bracket or a wrapped first line is looked for
# The whole local part: plain ASCII words joined by one separator. Nothing is skipped.
_ROLE_LOCAL = re.compile(r"[a-z]+(?:[._+\-][a-z]+)*")
_WORD_JOIN = re.compile(r"[._+\-]")


class ContactClass(StrEnum):
    ROLE = "ROLE"
    PERSON_NAMED = "PERSON_NAMED"  # includes every address the rule cannot recognise as a role


@dataclass(frozen=True)
class ContactRecord:
    """No plain address: a digest for de-duplication and a mask for a human to orient."""

    address_sha256: str
    masked: str
    domain: str
    contact_class: ContactClass
    rule_version: str = RULE_VERSION


def _is_role_local(local: str) -> bool:
    local = local.lower()
    if _ROLE_LOCAL.fullmatch(local) is None:
        return False
    words = _WORD_JOIN.split(local)
    if all(w in _ROLE_WORDS for w in words):
        return True
    # A glued form such as "igsesadmissions": a known word that fills the rest of the local part.
    return len(words) == 1 and any(words[0] == a + b for a in _ROLE_WORDS for b in _ROLE_WORDS)


def canonical_address(address: str) -> str:
    return _AT_FORM.sub("@", _SEPARATOR.sub("", address))


def classify_email(address: str) -> ContactClass:
    local = canonical_address(address).split("@", 1)[0]
    return ContactClass.ROLE if _is_role_local(local) else ContactClass.PERSON_NAMED


def record_for(address: str) -> ContactRecord:
    address = canonical_address(address)
    local, domain = address.split("@", 1)
    return ContactRecord(
        address_sha256=hashlib.sha256(address.lower().encode()).hexdigest(),
        masked=f"{local[:1]}***@{domain}",
        domain=domain.lower(),
        contact_class=classify_email(address),
    )


@dataclass(frozen=True)
class _Found:
    start: int
    end: int
    wrapped: bool  # the local part is quoted or bracketed: never a plain role mailbox


def _is_blank(char: str) -> bool:
    return char.isspace() or char in _INVISIBLE


def _opening(text: str, closing: str, floor: int, end: int) -> int:
    """The bracket opening ``closing`` on the same line, or -1. Looks back a bounded distance."""
    low = max(floor, end - _MAX_WRAPPED)
    position = text.rfind(_CLOSING[closing], low, end)
    return position if position >= 0 and "\n" not in text[position:end] else -1


def _local_start(text: str, floor: int, end: int) -> tuple[int, bool] | None:
    """Where the local part ending at ``end`` begins, or None when nothing precedes the "@".

    A run of local characters stops at the previous "@", so each is read at most once."""
    if end <= floor:
        return None
    if text[end - 1] in _CLOSING:
        opening = _opening(text, text[end - 1], floor, end - 1)
        return (opening, True) if opening >= 0 else None
    start = end
    # An invisible character inside a local part is part of it, never a place to cut the address.
    while start > floor and not text[start - 1].isspace() and text[start - 1] not in _LOCAL_STOP:
        start -= 1
    if start == end:
        return None
    if start > floor and text[start - 1] in _CLOSING:  # "(alice)info@...": not plainly "info"
        opening = _opening(text, text[start - 1], floor, start - 1)
        if opening >= 0:
            return opening, True
    if start >= 2 and text[start - 2 : start] == ".\n":
        low = max(floor, start - _MAX_WRAPPED)
        for prefix in _WRAPPED_PREFIX.finditer(text, low, start):
            if prefix.end() == start:
                return prefix.start(), False
    return start, False


def _addresses(text: str) -> Iterator[_Found]:
    floor = 0
    for at in _AT.finditer(text):
        if at.start() < floor:
            continue
        right = at.end()
        while right < len(text) and _is_blank(text[right]):
            right += 1
        domain = _DOMAIN.match(text, right)
        if domain is None:
            continue
        left = at.start()
        while left > floor and _is_blank(text[left - 1]):
            left -= 1
        local = _local_start(text, floor, left)
        if local is None:
            continue
        floor = domain.end()
        yield _Found(local[0], domain.end(), local[1])


def find_emails(text: str) -> list[str]:
    return [text[f.start : f.end] for f in _addresses(text)]


def _replace(text: str, keep: Callable[[_Found], bool]) -> str:
    pieces: list[str] = []
    done = 0
    for found in _addresses(text):
        pieces.append(text[done : found.start])
        pieces.append(text[found.start : found.end] if keep(found) else MASK)
        done = found.end
    pieces.append(text[done:])
    return "".join(pieces)


def mask_for_embedding(text: str) -> str:
    """No personal email or phone contact reaches dense or lexical index inputs."""
    return mask_phone_contacts(_replace(text, lambda _: False))


def normal_address(address: str) -> str:
    return canonical_address(address).lower()


def mask_person_contacts(text: str, *, disclosed: Collection[str] = ()) -> str:
    """What leaves the system (LLM prompt, citation, answer): a person-named address never does,
    unless its normal form is in ``disclosed``, which only ``published_contacts`` produces. An
    address the rule cannot recognise as a function mailbox counts as person-named."""

    def keep(found: _Found) -> bool:
        address = text[found.start : found.end]
        if not found.wrapped and classify_email(address) is ContactClass.ROLE:
            return True
        return normal_address(address) in disclosed

    return mask_phone_contacts(_replace(text, keep))


_CONTACT_CUE = re.compile(
    r"liên hệ|đầu mối|thư điện tử|e-?mail|cán bộ|phòng|contact|coordinator|officer|office|secretar",
    re.IGNORECASE,
)
_CUE_WINDOW = 120
_NOT_STAFF_HOST = re.compile(r"(?:^|\.)(?:sis|student|students|sv|alumni)\.", re.IGNORECASE)
_COUNTRY_ACADEMIC = re.compile(r"\.(?:edu|ac|gov|org|com)\.[a-z]{2}$", re.IGNORECASE)
# More addresses than this in one passage reads as a roster, not as a point of contact.
MAX_PUBLISHED_IN_PASSAGE = 4


def publisher_domain(url: str) -> str | None:
    """The organisation's domain from a source's URL: ``a.hust.edu.vn`` gives ``hust.edu.vn``."""
    host = (urlsplit(url).hostname or "").lower()
    labels = host.split(".")
    if len(labels) < 2:
        return None
    return ".".join(labels[-3:] if _COUNTRY_ACADEMIC.search(host) else labels[-2:])


def published_contacts(text: str, publisher: str | None) -> frozenset[str]:
    """Addresses this passage shows as an official point of contact (owner decision, 2026-11-05).

    The evidence is where and how it was published: the domain is the publisher's own, the host is
    not a student or alumni one, the text around it presents a contact, and the passage is not a
    roster. Anything else stays undetermined and is masked. Only for the text of a known source; a
    question typed by a user has no provenance and never goes through this."""
    if publisher is None:
        return frozenset()
    found = list(_addresses(text))
    if len({normal_address(text[f.start : f.end]) for f in found}) > MAX_PUBLISHED_IN_PASSAGE:
        return frozenset()
    published = set()
    for item in found:
        address = normal_address(text[item.start : item.end])
        domain = address.rsplit("@", 1)[-1]
        if item.wrapped or _NOT_STAFF_HOST.search(domain + "."):
            continue
        if domain != publisher and not domain.endswith("." + publisher):
            continue
        before = text[max(0, item.start - _CUE_WINDOW) : item.start]
        after = text[item.end : item.end + _CUE_WINDOW]
        if _CONTACT_CUE.search(before) or _CONTACT_CUE.search(after):
            published.add(address)
    return frozenset(published)


class ContactMaskingPolicy:
    """Index input policy (D675): no address enters the dense or lexical index. Exact lookup, for
    any kind of address, stays off until the owner decides."""

    __slots__ = ()  # no instance can carry its own ``apply``
    policy_id = f"{RULE_VERSION}/all-addresses"

    def apply(self, text: str) -> str:
        return mask_for_embedding(text)


def trusted_policy_pin(policy: object) -> str | None:
    """What a signed build config binds: this exact implementation and the digest of its rule.
    An object that only states the same ``policy_id`` is not this policy (IR-01). A new policy
    becomes trusted by changing this code, not by what it says about itself."""
    if type(policy) is not ContactMaskingPolicy:
        return None
    rule = json.dumps(
        {
            "version": RULE_VERSION,
            "at": _AT.pattern,
            "domain": _DOMAIN.pattern,
            "flags": int(_DOMAIN.flags),
            "local_stop": sorted(_LOCAL_STOP),
            "mask": MASK,
            "phone_mask": PHONE_MASK,
            "phone_pattern": _PHONE.pattern,
            "phone_flags": int(_PHONE.flags),
            "currency_exception": _CURRENCY_AFTER.pattern,
        },
        sort_keys=True,
    )
    digest = hashlib.sha256(rule.encode()).hexdigest()
    return f"{ContactMaskingPolicy.policy_id}@sha256:{digest}"

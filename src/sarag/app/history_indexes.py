"""Stored answers of earlier corpus snapshots (F2 across a cutover).

A stored RAG answer names the index it was answered from (``<index_id>@<identity>``) and every
document it depended on; the BFF shows it again only while the API confirms all of them. The API
answers from one index. After a cutover the indexes served before stay available here for that
confirmation and for nothing else: this module has no search, returns no text and is never used
for retrieval, for prompt history or for a new answer.

Configuration, one entry per earlier snapshot (nothing in the code depends on a snapshot):

    SARAG_RAG_HISTORY_INDEXES = "<index_id>@<identity>[=<ENV NAME OF ITS DATABASE URL>][,...]"

Without ``=NAME`` the index is in the database of the served index. The name must start with
``SARAG_RAG_HISTORY_DATABASE_URL`` (a read-only role). The pinned identity is the publication
decision for that index, as for the served one.

A document is confirmed only when BOTH hold now:

* the earlier index is intact (SEALED, same identity, member set and content), its approval is not
  revoked and the document is still admitted in it (the decision of ``PgIndexSearch.authorize``);
* the policy of the served index's database does not deny it: no revocation there covers the
  earlier approval, and the document, if known there, is admitted there. A source revoked today is
  therefore not shown again because an old snapshot still holds it.

An index that is not configured confirms nothing; an index that cannot be checked is an error (503).
In both cases the BFF withholds the answer, as before.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from sarag.storage.postgres import PgIndexSearch, index_identity

URL_ENV_PREFIX = "SARAG_RAG_HISTORY_DATABASE_URL"
_ENTRY = re.compile(
    r"(?P<index>[A-Za-z0-9._-]{1,80})@(?P<identity>[0-9a-f]{64})(?:=(?P<env>[A-Z0-9_]{1,80}))?"
)


class HistoryIndexError(RuntimeError):
    """An earlier index cannot be used for confirmation. ``str()`` is a stable code."""


class CurrentPolicy(Protocol):
    """The served index (``PgRag``): what the policy in force denies."""

    @property
    def index_ref(self) -> str | None: ...

    def denied_now(
        self, allowlist_id: str, approval_epoch: int, documents: Sequence[str]
    ) -> tuple[bool, set[str]]: ...


class HistoryIndex:
    """One earlier index: which documents of it are still admitted. No other operation."""

    def __init__(
        self, url: str, index_id: str, identity: str, *, connect: Callable[[str], Any] | None = None
    ) -> None:
        self.index_ref = f"{index_id}@{identity}"
        self._url, self._index_id, self._identity = url, index_id, identity
        self._connect = connect
        self._lock = threading.Lock()
        self._conn: Any = None
        self._reader: PgIndexSearch | None = None

    def _open(self) -> PgIndexSearch:
        if self._reader is not None and not self._conn.closed:
            return self._reader
        self._reader = None
        if self._connect is None:
            from sarag.storage.postgres import connect

            conn = connect(self._url)
        else:
            conn = self._connect(self._url)
        try:
            conn.autocommit = True
            conn.execute("SET default_transaction_read_only = on")
            reader = PgIndexSearch(conn, self._index_id)
            if reader.state != "SEALED":
                raise HistoryIndexError("INDEX_NOT_SEALED")
            if index_identity(reader.binding_sha256 or "", reader.member_digest or "") != (
                self._identity
            ):
                raise HistoryIndexError("INDEX_IDENTITY_MISMATCH")
            if reader.members_digest_now() != reader.member_digest:
                raise HistoryIndexError("INDEX_MEMBERS_CHANGED")
            if reader.content_digest is None or (
                reader.content_digest_now() != reader.content_digest
            ):
                raise HistoryIndexError("INDEX_CONTENT_CHANGED")
        except Exception:
            conn.close()
            raise
        self._conn, self._reader = conn, reader
        return reader

    def warm(self) -> None:
        with self._lock:
            self._open()

    def admitted(self, documents: Sequence[str]) -> tuple[str, int, set[str]]:
        """(allowlist, approval epoch, the documents still admitted), policy read now."""
        with self._lock:
            reader = self._open()
            _, state, floor, revoked = reader.policy()
            allowlist = str(reader.binding.get("allowlist_id", ""))
            epoch = int(reader.binding.get("approval_epoch", 0))
            if state != "SEALED" or revoked or epoch < floor:
                raise HistoryIndexError("INDEX_APPROVAL_REVOKED")
            return allowlist, epoch, reader.authorize([], list(documents))[1]


class HistoryIndexes:
    """The configured earlier indexes, confirmed under the policy in force."""

    def __init__(self, indexes: Sequence[HistoryIndex], current: CurrentPolicy) -> None:
        self._by_ref = {i.index_ref: i for i in indexes}
        self._current = current

    def __contains__(self, index_ref: str) -> bool:
        return index_ref in self._by_ref

    def warm(self) -> list[str]:
        """Opens every index ahead of the first question about it; returns the ones that failed
        (their answers stay withheld; the served index and its readiness do not depend on them)."""
        failed = []
        for ref, index in self._by_ref.items():
            try:
                index.warm()
            except Exception:  # the message may name a database
                failed.append(ref)
        return failed

    def admitted_documents(self, index_ref: str, documents: Sequence[str]) -> list[str]:
        allowlist, epoch, admitted = self._by_ref[index_ref].admitted(documents)
        # Read after the earlier index: a revocation committed meanwhile is seen here.
        approval_denied, denied = self._current.denied_now(allowlist, epoch, documents)
        if approval_denied:
            raise HistoryIndexError("INDEX_APPROVAL_REVOKED")
        return sorted(admitted - denied)


def configured_history(
    env: Mapping[str, str], current: CurrentPolicy, current_url: str, current_index: str | None
) -> HistoryIndexes | None:
    """From ``SARAG_RAG_HISTORY_INDEXES``; malformed or incomplete configuration does not start.
    ``current_index`` (``<index_id>@<identity>`` of the served index) must not be listed."""
    raw = env.get("SARAG_RAG_HISTORY_INDEXES", "").strip()
    if not raw:
        return None
    indexes: dict[str, HistoryIndex] = {}
    for entry in raw.split(","):
        m = _ENTRY.fullmatch(entry.strip())
        if m is None:
            raise RuntimeError("SARAG_RAG_HISTORY_INDEXES: malformed entry")
        url, name = current_url, m["env"]
        if name is not None:
            if not name.startswith(URL_ENV_PREFIX) or not env.get(name):
                raise RuntimeError("SARAG_RAG_HISTORY_INDEXES: database URL not configured")
            url = env[name]
        index = HistoryIndex(url, m["index"], m["identity"])
        if index.index_ref in indexes or index.index_ref == current_index:
            raise RuntimeError("SARAG_RAG_HISTORY_INDEXES: index listed twice or served now")
        indexes[index.index_ref] = index
    return HistoryIndexes(list(indexes.values()), current)

"""C2: one generation per dispatched reservation, for every API instance and across restarts.

The BFF moves a budget reservation to DISPATCHED and signs its ID (``rid``), the token allowance,
the generation mode and the SHA-256 of the exact request body into a short-lived assertion. The API
consumes that assertion here, atomically, after verifying it and the body digest and before any
retrieval or model call: the first ``INSERT`` of a ``jti``/``rid`` wins, every later one (another
instance, a restart, a concurrent duplicate) is refused. Nothing is held open across the model call.

``PgReplayStore`` writes ``replay.assertions`` through its own minimal database role (INSERT,
SELECT, DELETE on that table only), so the RAG connection stays read-only. If the store cannot be
reached the API refuses generation (fail closed). ``InMemoryReplayStore`` is for one process only
(tests, a local single-process run); it is never chosen implicitly.
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol


class ReplayUnavailable(Exception):
    """The consumption could not be recorded; nothing may be generated."""


class ReplayStore(Protocol):
    def consume(
        self,
        *,
        jti: str,
        rid: str,
        principal: str,
        body_sha256: str,
        generation: str | None,
        expires_at: int,
    ) -> bool:
        """True exactly once per ``jti`` and per ``rid``; ``ReplayUnavailable`` on any failure."""
        ...


class InMemoryReplayStore:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._seen: dict[str, int] = {}
        self._clock = clock
        self._lock = threading.Lock()

    def consume(
        self,
        *,
        jti: str,
        rid: str,
        principal: str,
        body_sha256: str,
        generation: str | None,
        expires_at: int,
    ) -> bool:
        with self._lock:
            now = self._clock()
            self._seen = {k: e for k, e in self._seen.items() if e > now - 600}
            keys = (f"jti:{jti}", f"rid:{rid}")
            if any(k in self._seen for k in keys):
                return False
            for k in keys:
                self._seen[k] = expires_at
            return True


class PgReplayStore:
    """One autocommit connection, serialised by a lock; reopened after a failure."""

    CLEANUP_EVERY = 200

    def __init__(self, url: str, *, connect: Callable[[str], Any] | None = None) -> None:
        self._url = url
        self._connect = connect
        self._conn: Any = None
        self._lock = threading.Lock()
        self._writes = 0

    def _open(self) -> Any:
        if self._conn is None or self._conn.closed:
            if self._connect is not None:
                self._conn = self._connect(self._url)
            else:
                from sarag.storage.postgres import connect

                self._conn = connect(self._url)
            self._conn.autocommit = True
        return self._conn

    def consume(
        self,
        *,
        jti: str,
        rid: str,
        principal: str,
        body_sha256: str,
        generation: str | None,
        expires_at: int,
    ) -> bool:
        with self._lock:
            try:
                conn = self._open()
                row = conn.execute(
                    "INSERT INTO replay.assertions"
                    " (jti, rid, principal, body_sha256, generation, expires_at)"
                    " VALUES (%s, %s, %s, %s, %s, to_timestamp(%s))"
                    " ON CONFLICT DO NOTHING RETURNING jti",
                    (jti, rid, principal, body_sha256, generation, expires_at),
                ).fetchone()
                self._writes += 1
                if self._writes % self.CLEANUP_EVERY == 0:
                    # Long expired only: an assertion older than this is refused by its exp anyway.
                    conn.execute(
                        "DELETE FROM replay.assertions"
                        " WHERE expires_at < now() - interval '15 minutes'"
                    )
            except Exception:  # connection, permission, schema: never generate without a record
                if self._conn is not None:
                    with contextlib.suppress(Exception):  # already failing; best effort
                        self._conn.close()
                self._conn = None
                raise ReplayUnavailable("replay store unavailable") from None
            return row is not None

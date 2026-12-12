"""SA-02: authoritative revocation ledger with bounded freshness, rollback detection and dependency (parent) revocation.

Stage A read the GCS ledger once while staging and then relied on the copy applied to the job database. This module keeps
the authoritative object as the source of truth for the whole execution:

* ``AuthoritativeLedger.refresh`` reads the live object (generation + bytes in one consistent read), refuses a lower
  generation, a changed body under the same generation and any removed entry (the ledger is append-only), and refuses a
  generation below the floor pinned in the job configuration.
* ``AuthoritativeLedger.current`` fails closed (``DENY_LEDGER_STALE``) once the last successful authoritative check is older
  than ``max_staleness`` seconds (owner proposal: 60 s). Freshness is measured from the time of the successful read on a
  monotonic clock, never from the object's last-modified time.
* A transient read failure keeps the last good snapshot only until it goes stale; a rollback or a schema violation is
  sticky: the ledger stays denied for the rest of the execution.
* ``chain_decision`` applies the ledger to an approval and all of its ancestors (parent reuse is transitive). An unrelated
  allowlist in the ledger has no effect.
* ``LedgerMonitor`` refreshes in a background thread and publishes the state to a file that the experiment subprocess reads
  before every protected step (``FreshnessGate``). This is application-level enforcement inside one container: it does not
  stop a malicious process holding the same credentials from reading the bucket (see doc 03 of the remediation).

No document text, key or signature is ever logged; denial codes are stable strings.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

LEDGER_SCHEMA = "sl26-revocation-ledger-v1"
STATE_SCHEMA = "sl26-ledger-freshness-state-v1"
MAX_STALENESS_S = 60.0
REFRESH_INTERVAL_S = 15.0
KINDS = ("ALLOWLIST", "EPOCH_FLOOR")


class LedgerDenied(Exception):
    """A stable reason code (never content)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


def parse_ledger(data: bytes) -> tuple[tuple[str, str], ...]:
    try:
        doc = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        raise LedgerDenied("DENY_LEDGER_SCHEMA", "not JSON") from None
    if not isinstance(doc, dict) or doc.get("schema") != LEDGER_SCHEMA or not isinstance(doc.get("entries"), list):
        raise LedgerDenied("DENY_LEDGER_SCHEMA", "schema")
    out = set()
    for e in doc["entries"]:
        if not isinstance(e, dict) or e.get("kind") not in KINDS or e.get("value") in (None, ""):
            raise LedgerDenied("DENY_LEDGER_SCHEMA", "entry")
        if e["kind"] == "EPOCH_FLOOR" and not str(e["value"]).isdigit():
            raise LedgerDenied("DENY_LEDGER_SCHEMA", "epoch floor")
        out.add((e["kind"], str(e["value"])))
    return tuple(sorted(out))


@dataclass(frozen=True)
class LedgerSnapshot:
    generation: int
    sha256: str
    entries: tuple[tuple[str, str], ...]
    checked_monotonic: float
    checked_utc: str

    @property
    def epoch_floor(self) -> int:
        return max((int(v) for k, v in self.entries if k == "EPOCH_FLOOR"), default=0)

    @property
    def revoked(self) -> frozenset[str]:
        return frozenset(v for k, v in self.entries if k == "ALLOWLIST")

    def record(self) -> dict:
        return {"generation": self.generation, "sha256": self.sha256, "entries": [list(e) for e in self.entries],
                "checked_utc": self.checked_utc}


def _utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class AuthoritativeLedger:
    """``source()`` returns ``(generation, bytes)`` of the live authoritative object, read consistently (GCS: read the
    live generation, then download exactly that generation)."""

    def __init__(self, source: Callable[[], tuple[int, bytes]], *, max_staleness: float = MAX_STALENESS_S,
                 min_generation: int = 0, clock: Callable[[], float] = time.monotonic) -> None:
        self._source, self._max, self._floor, self._clock = source, float(max_staleness), int(min_generation), clock
        self._last: LedgerSnapshot | None = None
        self._sticky: LedgerDenied | None = None
        self._lock = threading.Lock()
        self.history: list[dict] = []  # evidence: every check, with generation and outcome (no content)

    def _log(self, outcome: str, generation: int | None = None, detail: str = "") -> None:
        self.history.append({"at_utc": _utc(), "outcome": outcome, "generation": generation, "detail": detail[:120]})

    def refresh(self) -> LedgerSnapshot:
        with self._lock:
            if self._sticky is not None:
                raise self._sticky
            try:
                generation, data = self._source()
                generation = int(generation)
            except Exception as e:  # noqa: BLE001  any read failure: unknown policy
                self._log("DENY_LEDGER_UNAVAILABLE", None, type(e).__name__)
                raise LedgerDenied("DENY_LEDGER_UNAVAILABLE", type(e).__name__) from None
            try:
                entries = parse_ledger(data)
                sha = hashlib.sha256(data).hexdigest()
                last = self._last
                if generation < self._floor:
                    raise LedgerDenied("DENY_LEDGER_ROLLBACK", f"generation {generation} below pinned floor {self._floor}")
                if last is not None:
                    if generation < last.generation:
                        raise LedgerDenied("DENY_LEDGER_ROLLBACK", f"generation {generation} < {last.generation}")
                    if generation == last.generation and sha != last.sha256:
                        raise LedgerDenied("DENY_LEDGER_ROLLBACK", "same generation, different bytes")
                    if not set(last.entries) <= set(entries):
                        raise LedgerDenied("DENY_LEDGER_ROLLBACK", "entries removed from an append-only ledger")
            except LedgerDenied as e:
                self._sticky = e
                self._log(e.code, generation, e.detail)
                raise
            snap = LedgerSnapshot(generation, sha, entries, self._clock(), _utc())
            self._last = snap
            self._log("OK", generation)
            return snap

    def current(self) -> LedgerSnapshot:
        """The last authoritative snapshot if it is still fresh; otherwise deny (fail closed)."""
        with self._lock:
            if self._sticky is not None:
                raise self._sticky
            last = self._last
            if last is None:
                raise LedgerDenied("DENY_LEDGER_UNAVAILABLE", "never read")
            age = self._clock() - last.checked_monotonic
            if age > self._max:
                raise LedgerDenied("DENY_LEDGER_STALE", f"{age:.1f}s > {self._max:.0f}s")
            return last

    def age(self) -> float | None:
        return None if self._last is None else self._clock() - self._last.checked_monotonic


# ---------------------------------------------------------------- approvals and their dependencies
@dataclass(frozen=True)
class ApprovalNode:
    """One signed approval in a dependency chain. ``parent`` is the approval whose index this one reuses."""

    allowlist_id: str
    epoch: int
    issued_at: datetime
    expires_at: datetime
    payload_sha256: str
    parent: ApprovalNode | None = None

    @classmethod
    def from_verified(cls, verified, parent: ApprovalNode | None = None) -> ApprovalNode:
        p = verified.payload
        return cls(p.allowlist_id, p.approval_epoch, p.issued_at, p.expires_at, verified.digest, parent)

    def chain(self) -> Iterator[tuple[int, ApprovalNode]]:
        node, depth, seen = self, 0, set()
        while node is not None:
            if node.payload_sha256 in seen:
                raise LedgerDenied("DENY_DEPENDENCY_CYCLE")
            seen.add(node.payload_sha256)
            yield depth, node
            node, depth = node.parent, depth + 1

    def ids(self) -> list[str]:
        return [n.allowlist_id for _, n in self.chain()]


def chain_decision(node: ApprovalNode, snapshot: LedgerSnapshot, now: datetime | None = None) -> str:
    """ALLOWED, or LedgerDenied: the approval itself (DENY_REVOKED / DENY_EXPIRED) or any ancestor
    (DENY_PARENT_REVOKED / DENY_PARENT_EXPIRED). Only the chain's own allowlist IDs and the epoch floor matter."""
    when = now or datetime.now(UTC)
    for depth, n in node.chain():
        prefix = "DENY_" if depth == 0 else "DENY_PARENT_"
        if n.allowlist_id in snapshot.revoked or n.epoch < snapshot.epoch_floor:
            raise LedgerDenied(prefix + "REVOKED", f"depth {depth}")
        if not n.issued_at <= when < n.expires_at:
            raise LedgerDenied(prefix + "EXPIRED", f"depth {depth}")
    return "ALLOWED"


# ---------------------------------------------------------------- driver thread -> state file -> experiment subprocess
def write_state(path: Path, state: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, sort_keys=True), "utf-8")
    os.replace(tmp, path)  # atomic on POSIX and Windows


@dataclass
class LedgerMonitor:
    """Refreshes the authoritative ledger every ``interval`` seconds and publishes the state file.
    The state carries the wall-clock time of the last successful authoritative check (``checked_epoch``)."""

    ledger: AuthoritativeLedger
    state_path: Path
    interval: float = REFRESH_INTERVAL_S
    wall: Callable[[], float] = time.time
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _last_ok_wall: float | None = None
    errors: int = 0

    def tick(self) -> dict:
        try:
            snap = self.ledger.refresh()
            self._last_ok_wall = self.wall()
            state = {"schema": STATE_SCHEMA, "status": "OK", **snap.record(), "checked_epoch": self._last_ok_wall}
        except LedgerDenied as e:
            # Transient: keep publishing the last good snapshot with its original check time (it goes stale on its own).
            # Sticky (rollback/schema): publish the denial.
            last = self.ledger._last  # noqa: SLF001
            if e.code == "DENY_LEDGER_UNAVAILABLE" and last is not None and self._last_ok_wall is not None:
                state = {"schema": STATE_SCHEMA, "status": "OK", **last.record(), "checked_epoch": self._last_ok_wall,
                         "last_error": e.code}
            else:
                state = {"schema": STATE_SCHEMA, "status": e.code, "checked_epoch": self._last_ok_wall}
        write_state(self.state_path, state)
        return state

    def start(self) -> None:
        self.tick()

        def loop():
            while not self._stop.wait(self.interval):
                try:
                    self.tick()
                except Exception:  # noqa: BLE001  the thread must survive (e.g. a state-file replace racing a reader on
                    # Windows); nothing new is published, so the gate fails closed once the last state is stale
                    self.errors += 1
        self._thread = threading.Thread(target=loop, name="ledger-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)


class FreshnessGate:
    """Experiment-subprocess side: read the published state before a protected step. Denies if the state is missing,
    unreadable, not OK, older than ``max_staleness`` or older than a generation already seen (rollback)."""

    def __init__(self, state_path: Path, node: ApprovalNode, *, max_staleness: float = MAX_STALENESS_S,
                 wall: Callable[[], float] = time.time, clock: Callable[[], datetime] | None = None) -> None:
        self.path, self.node, self.max, self.wall = Path(state_path), node, float(max_staleness), wall
        self.clock = clock or (lambda: datetime.now(UTC))
        self._seen_generation = -1
        self.checks: list[dict] = []

    def snapshot(self) -> LedgerSnapshot:
        try:
            state = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            raise LedgerDenied("DENY_LEDGER_UNAVAILABLE", "state file") from None
        if state.get("schema") != STATE_SCHEMA:
            raise LedgerDenied("DENY_LEDGER_UNAVAILABLE", "state schema")
        if state.get("status") != "OK":
            raise LedgerDenied(str(state.get("status") or "DENY_LEDGER_UNAVAILABLE"))
        age = self.wall() - float(state["checked_epoch"])
        if age > self.max:
            raise LedgerDenied("DENY_LEDGER_STALE", f"{age:.1f}s")
        if int(state["generation"]) < self._seen_generation:
            raise LedgerDenied("DENY_LEDGER_ROLLBACK", "state generation went back")
        self._seen_generation = int(state["generation"])
        entries = tuple(sorted((k, str(v)) for k, v in state["entries"]))
        return LedgerSnapshot(int(state["generation"]), state["sha256"], entries, 0.0, state["checked_utc"])

    def check(self, step: str) -> LedgerSnapshot:
        try:
            snap = self.snapshot()
            chain_decision(self.node, snap, self.clock())
        except LedgerDenied as e:
            self.checks.append({"step": step, "outcome": e.code, "at_utc": _utc()})
            raise
        self.checks.append({"step": step, "outcome": "ALLOWED", "generation": snap.generation, "at_utc": _utc()})
        return snap


class LiveAuthority:
    """Driver side (RA-01): the approval chain against the bounded-freshness authoritative ledger that the monitor thread
    keeps refreshing. Used before and after every protected read while staging: an in-flight read may complete, but its
    bytes are kept only if this check passes after the read (otherwise they are discarded unwritten)."""

    def __init__(self, ledger: AuthoritativeLedger, node: ApprovalNode, *,
                 clock: Callable[[], datetime] | None = None) -> None:
        self.ledger, self.node = ledger, node
        self.clock = clock or (lambda: datetime.now(UTC))
        self.checks: list[dict] = []

    def check(self, step: str) -> LedgerSnapshot:
        try:
            snap = self.ledger.current()
            chain_decision(self.node, snap, self.clock())
        except LedgerDenied as e:
            self.checks.append({"step": step, "outcome": e.code, "at_utc": _utc()})
            raise
        self.checks.append({"step": step, "outcome": "ALLOWED", "generation": snap.generation, "at_utc": _utc()})
        return snap


class FreshRevocationSource:
    """A ``sarag.jobs.admission.RevocationSource`` for ``ApprovalPolicy``: every call first passes the freshness gate
    (any denial raises, which ``ApprovalPolicy`` turns into DENY_POLICY_UNAVAILABLE: fail closed), then merges the
    authoritative ledger with the job database. A revoked ancestor revokes this approval too."""

    def __init__(self, inner, gate: FreshnessGate, step: str = "policy") -> None:
        self.inner, self.gate, self.step = inner, gate, step

    def revocations(self) -> tuple[int, frozenset[str]]:
        snap = self.gate.check(self.step)
        floor, revoked = self.inner.revocations() if self.inner is not None else (0, frozenset())
        return max(floor, snap.epoch_floor), frozenset(revoked) | snap.revoked

"""SA-01: owner admission before any research-document or parent-data byte is read from the bucket.

Stage A staged every pinned object (corpus, release controls, queries, parent dump) and only then let the experiment
subprocess verify the Ed25519 approval. This gate runs in the driver before staging:

1. read the authority objects: the trust anchor (generation + SHA-256 pinned in the job configuration) and the live
   authoritative revocation ledger (``ledger_freshness.AuthoritativeLedger``);
2. read the control objects only: the signed approval, the pipeline, and for parent reuse / restore the parent's signed
   approval and checkpoint record (each by pinned generation + SHA-256; none of them holds document text);
3. verify signature, trusted key and fingerprint, epoch, validity window, payload digest and every binding (index,
   pipeline, manifest, namespace, parser, corpus class, no remote embedding) against the constants of the experiment,
   the parent approval and checkpoint record, and the approval chain against the ledger;
4. check the protected inventory against the signed approval: every corpus pin must be exactly an approved entry (input
   key and SHA-256), the manifest pin the signed manifest; release controls, queries and parent files by allow-list;
5. only then return ALLOWED. The caller stages the protected objects afterwards and the existing generation/SHA-256
   checks and the subprocess controls still run.

``ObservedBucket`` records every object read with its class (authority / control / protected / unknown), so a denial is
shown together with the reads that happened before it (read-observation evidence). This is application-level evidence;
the cloud proposal adds GCS Data Access audit logs as the out-of-process observation.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ledger_freshness import ApprovalNode, AuthoritativeLedger, LedgerDenied, chain_decision

CONTROL_PIN_NAMES = frozenset({"approval.signed.json", "pipeline.json", "synthetic_expect.json",
                               "parent/allowlist.signed.json", "parent/checkpoint.json"})
PARENT_FILES = ("checkpoint.json", "db.dump", "roles.sql", "allowlist.signed.json", "manifest.json")
REAL_CATALOG = frozenset({"GOLD_SYNC_RECEIPTS.json", "SNAPSHOT_MANIFEST.json", "OWNER_APPROVAL_RECORD.json",
                          "SourceManifest.jsonl", "SOURCE_APPROVAL_BINDINGS.jsonl", "ELT_SANITIZED_HANDOFF_MAPPING.jsonl",
                          "LINEAGE.json", "config/strict.json", "config/extended.json"})
SYNTHETIC_CATALOG = frozenset({"synthetic_catalog.json"})
SYNTHETIC_NEGATIVES = frozenset({"negatives/expired.signed.json", "negatives/untrusted.signed.json",
                                 "negatives/revoked_target.signed.json", "negatives/unsealed.signed.json"})
RUNTIME_QUERIES = "queries.jsonl"


class AdmissionStop(Exception):
    """Pre-download admission denied; ``code`` is stable and content-free."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------- read observation
@dataclass
class ObservedBucket:
    """Wraps a ``google.cloud.storage.Bucket`` (or a test double with ``get_blob(name, generation=None)``). Every
    content read is recorded with the class of the object. Metadata lookups are recorded as ``meta``."""

    bucket: Any
    classes: dict[str, str] = field(default_factory=dict)  # object name -> authority|control|protected
    reads: list[dict] = field(default_factory=list)

    def classify(self, name: str) -> str:
        return self.classes.get(name, "unknown")

    def get_blob(self, name: str, generation: int | None = None, timeout: float | None = None):
        kw = {} if timeout is None else {"timeout": timeout}  # A-02: the metadata request is bounded as well
        blob = self.bucket.get_blob(name, generation=generation, **kw) if generation is not None else self.bucket.get_blob(name, **kw)
        self.reads.append({"op": "meta", "object": name, "class": self.classify(name), "t": time.time(), "timeout": timeout})
        return None if blob is None else _ObservedBlob(blob, self, name)

    def blob(self, name: str):  # writes go to the real bucket unchanged
        return self.bucket.blob(name)

    def content_reads(self, cls: str | None = None) -> list[dict]:
        return [r for r in self.reads if r["op"] == "read" and (cls is None or r["class"] == cls)]

    def protected_reads(self) -> list[dict]:
        return [r for r in self.reads if r["op"] == "read" and r["class"] in ("protected", "unknown")]

    def summary(self) -> dict:
        by: dict[str, int] = {}
        for r in self.reads:
            if r["op"] == "read":
                by[r["class"]] = by.get(r["class"], 0) + 1
        return {"content_reads_by_class": dict(sorted(by.items())), "protected_reads": len(self.protected_reads()),
                "objects_read": [{"object": r["object"], "class": r["class"]} for r in self.reads if r["op"] == "read"]}


class _ObservedBlob:
    def __init__(self, blob, owner: ObservedBucket, name: str) -> None:
        self._blob, self._owner, self._name = blob, owner, name
        self.generation = blob.generation

    def _note(self) -> None:
        self._owner.reads.append({"op": "read", "object": self._name, "class": self._owner.classify(self._name),
                                  "generation": self.generation, "t": time.time()})

    def download_as_bytes(self, **kw) -> bytes:
        self._note()
        return self._blob.download_as_bytes(**kw)

    def download_to_filename(self, filename: str) -> None:
        self._note()
        self._blob.download_to_filename(filename)


def classify_pins(pins: dict[str, dict], authority_objects: dict[str, str]) -> dict[str, str]:
    """Object name -> class. A protected object that is also listed as control is protected (never relaxed)."""
    classes = dict(authority_objects)
    for name, pin in pins.items():
        cls = "control" if name in CONTROL_PIN_NAMES else "protected"
        if classes.get(pin["object"]) == "protected":
            continue
        classes[pin["object"]] = cls
    return classes


def read_pinned(b: ObservedBucket, pin: dict, label: str, timeout: float | None = None, remaining=None) -> bytes:
    """``timeout`` (A-02): the storage client's per-request timeout. ``remaining()`` (acceptance A-02): the remaining
    budget is re-read before the metadata request AND again before the content request; neither starts without budget,
    and each request's timeout is the budget left at its start (a slow metadata lookup shortens the content timeout)."""
    if remaining is not None:
        timeout = remaining()
        if timeout is not None and timeout <= 0:
            raise AdmissionStop("DENY_STAGING_DEADLINE", f"{label}: no budget before the metadata request")
    blob = b.get_blob(pin["object"], generation=int(pin["generation"]), **({} if timeout is None else {"timeout": timeout}))
    if blob is None:
        raise AdmissionStop("DENY_OBJECT_MISSING", label)
    if int(blob.generation) != int(pin["generation"]):
        raise AdmissionStop("DENY_GENERATION", label)
    if remaining is not None:
        timeout = remaining()
        if timeout is not None and timeout <= 0:
            raise AdmissionStop("DENY_STAGING_DEADLINE", f"{label}: no budget before the content request")
    data = blob.download_as_bytes() if timeout is None else blob.download_as_bytes(timeout=timeout)
    if hashlib.sha256(data).hexdigest() != pin["sha256"]:
        raise AdmissionStop("DENY_SHA256", label)
    return data


def gcs_ledger_source(b, obj: str):
    """Live generation, then exactly that generation: generation and bytes always belong together."""
    def read() -> tuple[int, bytes]:
        meta = b.get_blob(obj)
        if meta is None:
            raise FileNotFoundError(obj)
        blob = b.get_blob(obj, generation=int(meta.generation))
        return int(blob.generation), blob.download_as_bytes()
    return read


# ---------------------------------------------------------------- the decision
@dataclass
class Expectation:
    """What the job may run: constants of the experiment (real) or the labelled synthetic expectation."""

    experiment: str
    mode: str
    payload_sha256: str
    allowlist_id: str
    index_id: str
    pipeline_config_hash: str
    manifest_sha256: str
    corpus_label: str
    epoch: int
    documents: int
    parent: dict | None = None  # parent constants: payload_sha256, allowlist_id, index_id, pipeline_config_hash, ...
    owner_key_id: str | None = None
    owner_fingerprint: str | None = None
    queries_sha256: str | None = None  # Stage B: pre-registered runtime query object
    legacy_policy: str | None = None  # D-4C: metadata_guard.LEGACY_POLICY to admit an exact pinned Stage A checkpoint
    # Stage B-R1 (RA-02/RA-03): pinned root checkpoints (root-only parent, chain depth <= 1) and the exact runtime query
    # object. None outside the B-R1 scope (Stage A behaviour unchanged).
    root_checkpoints: dict | None = None
    queries_object: str | None = None


@dataclass
class AdmissionDecision:
    status: str
    code: str
    detail: str = ""
    checks: dict = field(default_factory=dict)
    node: ApprovalNode | None = None
    decided_at_utc: str = ""

    def record(self) -> dict:
        return {"status": self.status, "code": self.code, "detail": self.detail, "checks": self.checks,
                "decided_at_utc": self.decided_at_utc,
                "approval_chain": None if self.node is None else self.node.ids()}


def _trust_keys(data: bytes, expect: Expectation):
    from sarag.contracts.ids import sha256_hex
    from sarag.jobs.admission import trusted_keys
    import base64
    doc = json.loads(data)
    if doc.get("schema") != "sl26-trust-anchor-v1" or not doc.get("keys"):
        raise AdmissionStop("DENY_TRUST_ANCHOR", "schema")
    fps = {}
    for entry in doc["keys"]:
        kid, pub = entry.split("=", 1)
        fps[kid] = sha256_hex(base64.urlsafe_b64decode(pub + "=" * (-len(pub) % 4)))
    if expect.mode == "real":
        if fps != {expect.owner_key_id: expect.owner_fingerprint}:
            raise AdmissionStop("DENY_UNTRUSTED_KEY", "real mode trusts exactly the owner key")
    elif not all(k.startswith("synthetic-") for k in fps) or (expect.owner_fingerprint in fps.values()):
        raise AdmissionStop("DENY_UNTRUSTED_KEY", "synthetic mode never trusts the owner key")
    return trusted_keys(",".join(doc["keys"])), fps


def _verify(envelope: bytes, keys, expect: Expectation, now: datetime, label: str):
    from sarag.jobs.admission import AdmissionDenied, verify_allowlist
    try:
        return verify_allowlist(envelope, keys, corpus_label=expect.corpus_label, min_epoch=expect.epoch, now=now)
    except AdmissionDenied as e:
        raise AdmissionStop(e.code, label) from None


def admit(b: ObservedBucket, pins: dict[str, dict], expect: Expectation, *, trust_pin: dict,
          ledger: AuthoritativeLedger, now: datetime | None = None, restore_checkpoint: dict | None = None
          ) -> AdmissionDecision:
    """Pre-download admission. ``pins``: name -> {object, generation, sha256} for the run inputs. ``restore_checkpoint``:
    for a restore job, {"record_pin": pin of checkpoint.json, "prefix": object prefix}; the checkpoint's own allowlist is
    then the control object and db.dump/roles.sql are protected."""
    when = now or datetime.now(UTC)
    checks: dict[str, Any] = {}
    try:
        if restore_checkpoint is not None and expect.root_checkpoints is not None:
            raise AdmissionStop("DENY_ROUTE_EXCLUDED", "B-R1 excludes the standalone restore route")  # RA-01, before any read
        # 1. authority
        keys, fps = _trust_keys(read_pinned(b, trust_pin, "trust"), expect)
        checks["trust_anchor"] = {"keys": fps, "generation": int(trust_pin["generation"])}
        try:
            snap = ledger.refresh()
        except LedgerDenied as e:
            raise AdmissionStop(e.code, e.detail) from None
        checks["ledger"] = snap.record()
        # 2-3. control objects and bindings
        if restore_checkpoint is None:
            envelope = read_pinned(b, pins["approval.signed.json"], "approval")
        else:
            rec_raw = read_pinned(b, restore_checkpoint["record_pin"], "checkpoint.json")
            rec = json.loads(rec_raw)
            gens = rec.get("object_generations") or {}
            if set(gens) != set(PARENT_FILES) - {"checkpoint.json"}:
                raise AdmissionStop("DENY_CHECKPOINT_RECORD", "object set")
            al_pin = {"object": restore_checkpoint["prefix"] + "allowlist.signed.json",
                      "generation": gens["allowlist.signed.json"], "sha256": rec["files"]["allowlist.signed.json"]}
            envelope = read_pinned(b, al_pin, "checkpoint allowlist")
            if rec.get("approval_digest") != expect.payload_sha256 or rec.get("allowlist_id") != expect.allowlist_id \
                    or rec.get("index", {}).get("index_id") != expect.index_id:
                raise AdmissionStop("DENY_CHECKPOINT_RECORD", "approval/index")
            checks["checkpoint_record"] = {"sha256": restore_checkpoint["record_pin"]["sha256"],
                                           "generation": int(restore_checkpoint["record_pin"]["generation"]),
                                           "integrity": _checkpoint_integrity_class(
                                               rec, restore_checkpoint["record_pin"], restore_checkpoint["prefix"], gens, expect)}
        owner = _verify(envelope, keys, expect, when, "approval")
        p = owner.payload
        if owner.digest != expect.payload_sha256:
            raise AdmissionStop("DENY_APPROVAL_BINDING", "payload digest")
        if (p.allowlist_id, p.binding.index_id, p.binding.pipeline_config_hash, p.binding.manifest_sha256) != (
                expect.allowlist_id, expect.index_id, expect.pipeline_config_hash, expect.manifest_sha256):
            raise AdmissionStop("DENY_APPROVAL_BINDING", "index/pipeline/manifest")
        if expect.mode == "real" and p.corpus_class != "research":
            raise AdmissionStop("DENY_APPROVAL_BINDING", "corpus class")
        if p.remote_embedding is not None:
            raise AdmissionStop("DENY_APPROVAL_BINDING", "remote embedding")
        if len(p.entries) != expect.documents:
            raise AdmissionStop("DENY_APPROVAL_BINDING", "document count")
        checks["approval"] = {"payload_sha256": owner.digest, "key_id": owner.key_id, "epoch": p.approval_epoch,
                              "window": [p.issued_at.isoformat(), p.expires_at.isoformat()]}
        if "pipeline.json" not in pins:
            raise AdmissionStop("DENY_APPROVAL_BINDING", "pipeline missing")
        from sarag.pipeline.config import PipelineConfig
        cfg = PipelineConfig.model_validate_json(read_pinned(b, pins["pipeline.json"], "pipeline"))
        if cfg.config_hash != p.binding.pipeline_config_hash:
            raise AdmissionStop("DENY_APPROVAL_BINDING", "pipeline bytes")
        parent_node = None
        if expect.parent is not None:
            parent_node = _admit_parent(b, pins, expect, keys, when, checks, restore=restore_checkpoint is not None)
        node = ApprovalNode.from_verified(owner, parent_node)
        if expect.root_checkpoints is not None:  # B-R1 (RA-02): child alone or child + one approved root
            from stage_b_r1 import ScopeDenied, check_chain_depth
            try:
                checks["chain_depth"] = check_chain_depth(node, expect.root_checkpoints)
            except ScopeDenied as e:
                raise AdmissionStop(e.code, e.detail) from None
        # live ledger on the whole chain (self + ancestors)
        try:
            chain_decision(node, snap, when)
        except LedgerDenied as e:
            raise AdmissionStop(e.code, e.detail) from None
        # 4. protected inventory, by name, against the signed approval
        if restore_checkpoint is None:
            checks["protected_inventory"] = _inventory(pins, owner, expect)
        decision = AdmissionDecision("ALLOWED", "ALLOWED", checks=checks, node=node)
    except AdmissionStop as e:
        decision = AdmissionDecision("DENIED", e.code, e.detail, checks=checks)
    except Exception as e:  # noqa: BLE001  anything unexpected denies (fail closed)
        decision = AdmissionDecision("DENIED", "DENY_ADMISSION_ERROR", type(e).__name__, checks=checks)
    decision.decided_at_utc = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return decision


def _admit_parent(b, pins, expect, keys, when, checks, *, restore: bool) -> ApprovalNode:
    """Parent approval (signed) + parent checkpoint record, both control objects; the dump stays unread."""
    want = expect.parent
    if "parent/allowlist.signed.json" not in pins:
        raise AdmissionStop("DENY_PARENT", "parent approval missing")
    parent = _verify(read_pinned(b, pins["parent/allowlist.signed.json"], "parent approval"), keys, expect, when, "parent")
    if parent.digest != want["payload_sha256"] or parent.payload.binding.index_id != want["index_id"] \
            or parent.payload.allowlist_id != want["allowlist_id"] \
            or parent.payload.binding.pipeline_config_hash != want["pipeline_config_hash"]:
        raise AdmissionStop("DENY_PARENT", "parent approval binding")
    if restore:
        # A restored child keeps depending on its parent: the parent's signed approval must still be in force; the
        # parent checkpoint itself is not read.
        checks["parent"] = {"payload_sha256": parent.digest, "index_id": want["index_id"], "checkpoint_prefix": None}
        return ApprovalNode.from_verified(parent)
    if "parent/checkpoint.json" not in pins:
        raise AdmissionStop("DENY_PARENT", "parent checkpoint record missing")
    raw = read_pinned(b, pins["parent/checkpoint.json"], "parent checkpoint")
    if want.get("checkpoint_json_sha256") and hashlib.sha256(raw).hexdigest() != want["checkpoint_json_sha256"]:
        raise AdmissionStop("DENY_PARENT", "parent checkpoint record pin")
    rec = json.loads(raw)
    if expect.root_checkpoints is not None:  # B-R1 (RA-02): exactly a pinned root with explicit verified lineage
        from stage_b_r1 import ScopeDenied, check_root_parent
        try:
            checks["root_parent"] = check_root_parent(pins["parent/checkpoint.json"], rec, parent_spec=want,
                                                      legacy_policy=expect.legacy_policy, roots=expect.root_checkpoints)
        except ScopeDenied as e:
            raise AdmissionStop(e.code, e.detail) from None
    if rec.get("approval_digest") != want["payload_sha256"] or rec.get("index", {}).get("index_id") != want["index_id"]:
        raise AdmissionStop("DENY_PARENT", "parent checkpoint record")
    for key in ("binding_sha256", "member_digest", "content_digest", "index_identity"):
        if key in want and rec["index"].get(key) != want[key]:
            raise AdmissionStop("DENY_PARENT", f"parent {key}")
    prefix = pins["parent/checkpoint.json"]["object"].rsplit("/", 1)[0] + "/"
    for name in PARENT_FILES:
        pin = pins.get(f"parent/{name}")
        if pin is None or pin["object"] != prefix + name:
            raise AdmissionStop("DENY_PARENT", f"parent/{name} outside the parent checkpoint")
        if name not in ("checkpoint.json",) and pin["sha256"] != rec["files"].get(name):
            raise AdmissionStop("DENY_PARENT", f"parent/{name} differs from the checkpoint record")
        if name != "checkpoint.json" and int(pin["generation"]) != int(rec["object_generations"][name]):
            raise AdmissionStop("DENY_PARENT", f"parent/{name} generation")
    integrity = _checkpoint_integrity_class(rec, pins["parent/checkpoint.json"], prefix, rec["object_generations"], expect)
    checks["parent"] = {"payload_sha256": parent.digest, "index_id": want["index_id"], "checkpoint_prefix": prefix,
                        "checkpoint_integrity": integrity}
    return ApprovalNode.from_verified(parent)


def _checkpoint_integrity_class(rec: dict, record_pin: dict, prefix: str, generations: dict, expect: Expectation) -> str:
    """D-4C: a checkpoint without ``document_integrity`` is admitted only if it is an exact pinned legacy checkpoint
    (record SHA-256, prefix, every generation, files, approval, index) and the legacy policy is explicitly selected."""
    from metadata_guard import INTEGRITY_VERSION, IntegrityDenied, legacy_identity
    got = rec.get("document_integrity")
    if got is not None:
        if got.get("version") != INTEGRITY_VERSION or not got.get("digest"):
            raise AdmissionStop("DENY_INTEGRITY_VERSION", "checkpoint integrity evidence")
        return "VERSIONED"
    try:
        legacy_identity(record_pin["sha256"], rec, expect.legacy_policy, prefix=prefix,
                        generations={**generations, "checkpoint.json": record_pin["generation"]})
    except IntegrityDenied as e:
        raise AdmissionStop(e.code, "legacy checkpoint") from None
    return "LEGACY_PINNED"


def _inventory(pins: dict[str, dict], owner, expect: Expectation) -> dict:
    p = owner.payload
    entries = {f"corpus/{e.input_ref}": e for e in p.entries}
    manifest_name = f"corpus/{p.binding.manifest_key}"
    catalog = REAL_CATALOG if expect.mode == "real" else SYNTHETIC_CATALOG
    seen_entries, counts = set(), {"corpus": 0, "manifest": 0, "catalog": 0, "queries": 0, "parent": 0, "synthetic": 0}
    for name, pin in pins.items():
        if name in CONTROL_PIN_NAMES:
            continue
        if name == manifest_name:
            if pin["sha256"] != p.binding.manifest_sha256:
                raise AdmissionStop("DENY_INVENTORY", "manifest pin differs from the signed manifest")
            counts["manifest"] += 1
        elif name.startswith("corpus/"):
            e = entries.get(name)
            if e is None or pin["sha256"] != e.sha256:
                raise AdmissionStop("DENY_INVENTORY", "corpus pin is not an approved entry")
            seen_entries.add(name)
            counts["corpus"] += 1
        elif name.startswith("catalog/") and name[len("catalog/"):] in catalog:
            counts["catalog"] += 1
        elif name == RUNTIME_QUERIES:
            if expect.root_checkpoints is not None:  # B-R1 (RA-03): digest and exact object are mandatory
                if not expect.queries_sha256 or len(expect.queries_sha256) != 64 or not expect.queries_object:
                    raise AdmissionStop("DENY_QUERY_DIGEST_MISSING", "runtime queries not pinned")
                if pin["object"] != expect.queries_object:
                    raise AdmissionStop("DENY_INVENTORY", "runtime queries object differs from the approved object")
            if expect.queries_sha256 is not None and pin["sha256"] != expect.queries_sha256:
                raise AdmissionStop("DENY_INVENTORY", "runtime queries differ from the registered object")
            counts["queries"] += 1
        elif name.startswith("parent/") and expect.parent is not None and name[len("parent/"):] in PARENT_FILES:
            counts["parent"] += 1
        elif expect.mode == "synthetic" and name in SYNTHETIC_NEGATIVES:
            counts["synthetic"] += 1
        else:
            raise AdmissionStop("DENY_INVENTORY", "unexpected input")
    if seen_entries != set(entries) or counts["manifest"] != 1 or counts["queries"] != 1:
        raise AdmissionStop("DENY_INVENTORY", "approved inputs missing")
    return counts


def stage_after_admission(b: ObservedBucket, pins: dict[str, dict], dest: Path, decision: AdmissionDecision, *,
                          authorize=None, deadline_s: float | None = None, clock=time.monotonic) -> dict:
    """Stage protected objects only with an ALLOWED decision (defence in depth against a caller bug).

    RA-01: ``authorize(step)`` (driver: ``LiveAuthority.check`` on the monitored authoritative ledger) runs before every
    object read and again after it; bytes of a read during which authority lapsed are discarded unwritten. ``deadline_s``
    bounds the whole staging. A-02: the remaining budget is checked BEFORE every read (no read starts at or past the
    deadline), each read gets a storage-client timeout no larger than the remaining budget, and the budget is checked again
    after the read (a read that overran is discarded unwritten)."""
    if decision.status != "ALLOWED":
        raise AdmissionStop("DENY_NOT_ADMITTED", decision.code)
    started = clock()

    def remaining():
        return None if deadline_s is None else deadline_s - (clock() - started)

    def gate(step):
        if authorize is None:
            return
        try:
            authorize(step)
        except LedgerDenied as e:
            raise AdmissionStop(e.code, step) from None

    receipt = {}
    for name, pin in sorted(pins.items()):
        left = remaining()
        if left is not None and left <= 0:
            raise AdmissionStop("DENY_STAGING_DEADLINE", "no staging budget left before the read")
        gate("stage_pre_read")
        left = remaining()
        if left is not None and left <= 0:
            raise AdmissionStop("DENY_STAGING_DEADLINE", "no staging budget left before the read")
        data = read_pinned(b, pin, name, remaining=remaining if deadline_s is not None else None)
        if deadline_s is not None and clock() - started > deadline_s:
            raise AdmissionStop("DENY_STAGING_DEADLINE", "staging exceeded its bound")
        gate("stage_post_read")
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        receipt[name] = {"object": pin["object"], "generation": int(pin["generation"]), "sha256": pin["sha256"],
                         "bytes": len(data)}
    return receipt

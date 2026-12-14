"""Synthetic, isolated fixtures for the Stage A remediation tests.

Everything here is generated in memory: throwaway Ed25519 keys named ``synthetic-*`` (never the owner key), a fake bucket
with object generations, labelled synthetic documents, an isolated test ledger object. Nothing touches GCS, Cloud SQL,
the authoritative ledger or the frozen dataset.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import generate_key, sign_allowlist

INTEGRITY = "sl26-document-integrity-v1"  # metadata_guard.INTEGRITY_VERSION (checkpoints written by the remediated harness)

LABEL = "synthetic-remediation-corpus"
EPOCH = 3
NS = "sanitized-extended/"
TEST_LEDGER = "b0/remediation/test-ledger.json"  # never approvals/revocations/ledger.json
TRUST = "b0/remediation/trust.json"
_gen = itertools.count(1_000_001)


class FakeBlob:
    def __init__(self, name, generation, data, bucket=None):
        self.name, self.generation, self._data, self._bucket = name, generation, data, bucket
        self.size = None if data is None else len(data)

    def download_as_bytes(self, **kw):
        if self._bucket is not None:
            self._bucket.read_kwargs.append({**kw, "_object": self.name})
        return self._data

    def download_to_filename(self, filename, **kw):
        if self._bucket is not None:
            self._bucket.read_kwargs.append({**kw, "_object": self.name})
        Path(filename).write_bytes(self._data)

    # create-only writes (if_generation_match=0), as the GCS client
    def _write(self, data, if_generation_match=None, **kw):
        b = self._bucket
        if b is None:
            raise AssertionError("read-only blob")
        if b.write_hook is not None:
            b.write_hook(self.name, kw)
        if if_generation_match != 0:
            raise AssertionError("writes must be create-only")
        if self.name in b.objects:
            raise FileExistsError(self.name)
        self.generation, self._data = b.put(self.name, data), data
        b.writes.append({"object": self.name, "generation": self.generation, "kwargs": kw})

    def upload_from_filename(self, filename, **kw):
        self._write(Path(filename).read_bytes(), **kw)

    def upload_from_string(self, data, **kw):
        self._write(data.encode() if isinstance(data, str) else data, **kw)


class FakeBucket:
    """Object versions keyed by generation; ``get_blob(name)`` returns the live (latest) generation."""

    def __init__(self):
        self.objects: dict[str, dict[int, bytes]] = {}
        self.unavailable: set[str] = set()
        self.writes: list[dict] = []
        self.read_kwargs: list[dict] = []
        self.meta_kwargs: list[dict] = []
        self.write_hook = None  # called before every write: (name, kwargs)

    def blob(self, name):
        return FakeBlob(name, None, None, self)

    def put(self, name, data: bytes) -> int:
        g = next(_gen)
        self.objects.setdefault(name, {})[g] = data
        return g

    def delete(self, name):
        self.objects.pop(name, None)

    def get_blob(self, name, generation=None, **kw):
        self.meta_kwargs.append({**kw, "_object": name})
        if name in self.unavailable:
            raise ConnectionError("synthetic outage")
        versions = self.objects.get(name)
        if not versions:
            return None
        g = max(versions) if generation is None else int(generation)
        return FakeBlob(name, g, versions[g], self) if g in versions else None

    def pin(self, name) -> dict:
        g = max(self.objects[name])
        return {"object": name, "generation": g, "sha256": hashlib.sha256(self.objects[name][g]).hexdigest()}


def ledger_bytes(entries) -> bytes:
    return json.dumps({"schema": "sl26-revocation-ledger-v1",
                       "entries": [{"kind": k, "value": v, "reason": "synthetic test"} for k, v in entries]},
                      sort_keys=True).encode()


def pipeline_bytes(mutate=None):
    from sarag.jobs.cli import load_pipeline
    d = load_pipeline("smoke-hashing").model_dump(mode="json")
    if mutate:
        mutate(d)
    from sarag.pipeline.config import PipelineConfig
    cfg = PipelineConfig.model_validate(d)
    return canonical_json(cfg.model_dump(mode="json")), cfg.config_hash


def synthetic_doc(i: int) -> bytes:
    return json.dumps({"synthetic": True, "doc": i, "text": f"Synthetic scholarship notice {i}."}).encode()


def manifest_doc(docs):
    return {"manifest_version": 1, "corpus_label": LABEL, "documents": [
        {"document_id": f"syn-doc-{i}", "raw_key": f"{NS}docs/d{i}.json", "sha256": hashlib.sha256(b).hexdigest(),
         "mime": "application/json", "admission": "ADMITTED", "title": f"Synthetic {i}", "url": f"https://example.invalid/{i}",
         "metadata": {"edition": "2026", "programme_id": f"P{i}", "tier": "T1", "language": "vi", "synthetic": True}}
        for i, b in docs.items()]}


def payload(*, allowlist_id, index_id, manifest_sha, pipeline_hash, entries, issued=None, expires=None, epoch=EPOCH):
    now = datetime.now(UTC)
    return {"schema": "sarag-elt-allowlist-v2", "allowlist_id": allowlist_id, "corpus_label": LABEL, "corpus_class": "research",
            "namespace": NS, "approval_epoch": epoch,
            "issued_at": (issued or now - timedelta(minutes=5)).isoformat(),
            "expires_at": (expires or now + timedelta(hours=2)).isoformat(),
            "binding": {"manifest_key": f"{NS}manifest.json", "manifest_sha256": manifest_sha,
                        "pipeline_config_hash": pipeline_hash, "index_id": index_id},
            "parsers": {"application/json": "syn-parser"}, "entries": entries}


@dataclass
class World:
    """One synthetic experiment: child approval (optionally reusing a parent checkpoint), inputs, trust, test ledger."""

    with_parent: bool = True
    bucket: FakeBucket = field(default_factory=FakeBucket)
    key_id: str = "synthetic-owner"

    def __post_init__(self):
        self.private, self.public = generate_key()
        self.other_private, self.other_public = generate_key()
        self.docs = {i: synthetic_doc(i) for i in range(3)}
        self.manifest = manifest_doc(self.docs)
        self.manifest_raw = json.dumps(self.manifest, sort_keys=True).encode()
        self.manifest_sha = hashlib.sha256(self.manifest_raw).hexdigest()
        self.pipeline_raw, self.pipeline_hash = pipeline_bytes()
        self.entries = [{"document_id": f"syn-doc-{i}", "input_ref": f"{NS}docs/d{i}.json",
                         "sha256": hashlib.sha256(b).hexdigest(), "mime": "application/json", "edition": "2026",
                         "admission": "ADMITTED", "privacy": "APPROVED"} for i, b in self.docs.items()]
        self.child = dict(allowlist_id="syn-child-gcpresearch", index_id="syn-child-idx")
        self.parent = dict(allowlist_id="syn-parent-gcpresearch", index_id="syn-parent-idx")
        b = self.bucket
        self.trust_raw = json.dumps({"schema": "sl26-trust-anchor-v1", "keys": [f"{self.key_id}={self.public}"],
                                     "purpose": "synthetic remediation tests"}).encode()
        b.put(TRUST, self.trust_raw)
        self._trust_pin = b.pin(TRUST)  # the job configuration pins it once
        b.put(TEST_LEDGER, ledger_bytes([]))
        self.pins = {}
        self.set_approval()
        self.pins["pipeline.json"] = self.put("approvals/syn/pipeline.json", self.pipeline_raw)
        self.pins[f"corpus/{NS}manifest.json"] = self.put(f"corpus/{NS}manifest.json", self.manifest_raw)
        for i, data in self.docs.items():
            self.pins[f"corpus/{NS}docs/d{i}.json"] = self.put(f"corpus/{NS}docs/d{i}.json", data)
        self.pins["catalog/synthetic_catalog.json"] = self.put("corpus/controls/syn/synthetic_catalog.json", b'{"synthetic":true}')
        self.pins["queries.jsonl"] = self.put("queries/syn/queries.jsonl", b'{"qid":"q1","question":"Synthetic?"}\n')
        if self.with_parent:
            self.set_parent()

    def put(self, name, data):
        self.bucket.put(name, data)
        return self.bucket.pin(name)

    def sign(self, p, private=None, key_id=None):
        return sign_allowlist(p, private or self.private, key_id or self.key_id)

    def child_payload(self, **kw):
        return payload(allowlist_id=kw.pop("allowlist_id", self.child["allowlist_id"]),
                       index_id=kw.pop("index_id", self.child["index_id"]), manifest_sha=kw.pop("manifest_sha", self.manifest_sha),
                       pipeline_hash=kw.pop("pipeline_hash", self.pipeline_hash), entries=kw.pop("entries", self.entries), **kw)

    def set_approval(self, envelope=None):
        self.envelope = envelope or self.sign(self.child_payload())
        self.pins["approval.signed.json"] = self.put("approvals/syn/child.signed.json", self.envelope)
        self.digest = sha256_hex(canonical_json(json.loads(self.envelope)["payload"]))

    def set_parent(self, envelope=None, record_mutate=None, prefix="db-state/exp/syn-parent/run1/"):
        p = payload(allowlist_id=self.parent["allowlist_id"], index_id=self.parent["index_id"], manifest_sha=self.manifest_sha,
                    pipeline_hash=self.pipeline_hash, entries=self.entries)
        self.parent_envelope = envelope or self.sign(p)
        self.parent_digest = sha256_hex(canonical_json(json.loads(self.parent_envelope)["payload"]))
        files = {"db.dump": b"SYNTHETIC-PGDUMP", "roles.sql": b"-- synthetic roles", "manifest.json": self.manifest_raw,
                 "allowlist.signed.json": self.parent_envelope}
        gens, shas = {}, {}
        for name, data in files.items():
            pin = self.put(prefix + name, data)
            gens[name], shas[name] = pin["generation"], pin["sha256"]
            self.pins[f"parent/{name}"] = pin
        rec = {"approval_digest": self.parent_digest, "allowlist_id": self.parent["allowlist_id"],
               "index": {"index_id": self.parent["index_id"], "binding_sha256": "b" * 64, "member_digest": "m" * 64,
                         "content_digest": "c" * 64, "index_identity": "i" * 64}, "files": shas, "object_generations": gens,
               "document_integrity": {"version": INTEGRITY, "digest": "d" * 64}}
        if record_mutate:
            record_mutate(rec)
        raw = json.dumps(rec, sort_keys=True).encode()
        self.pins["parent/checkpoint.json"] = self.put(prefix + "checkpoint.json", raw)
        self.parent_record_sha = hashlib.sha256(raw).hexdigest()

    def expectation(self, **kw):
        from admission_gate import Expectation
        parent = None
        if self.with_parent:
            parent = {"payload_sha256": self.parent_digest, "allowlist_id": self.parent["allowlist_id"],
                      "index_id": self.parent["index_id"], "pipeline_config_hash": self.pipeline_hash,
                      "checkpoint_json_sha256": self.parent_record_sha, "binding_sha256": "b" * 64}
        base = dict(experiment="SYN", mode="synthetic", payload_sha256=self.digest, allowlist_id=self.child["allowlist_id"],
                    index_id=self.child["index_id"], pipeline_config_hash=self.pipeline_hash, manifest_sha256=self.manifest_sha,
                    corpus_label=LABEL, epoch=EPOCH, documents=len(self.docs), parent=parent,
                    owner_fingerprint="f" * 64)
        base.update(kw)
        return Expectation(**base)

    def trust_pin(self):
        return dict(self._trust_pin)

    def revoke(self, kind, value):
        g = max(self.bucket.objects[TEST_LEDGER])
        cur = json.loads(self.bucket.objects[TEST_LEDGER][g])["entries"]
        self.bucket.put(TEST_LEDGER, ledger_bytes([(e["kind"], e["value"]) for e in cur] + [(kind, value)]))

    def checkpoint_for_restore(self, prefix="db-state/exp/syn/run9/", mutate=None):
        """A child checkpoint (as uploaded by a completed run) for the restore path."""
        files = {"db.dump": b"SYNTHETIC-CHILD-DUMP", "roles.sql": b"-- roles", "manifest.json": self.manifest_raw,
                 "allowlist.signed.json": self.envelope}
        gens, shas = {}, {}
        for name, data in files.items():
            pin = self.put(prefix + name, data)
            gens[name], shas[name] = pin["generation"], pin["sha256"]
        rec = {"approval_digest": self.digest, "allowlist_id": self.child["allowlist_id"],
               "index": {"index_id": self.child["index_id"]}, "files": shas, "object_generations": gens,
               "document_integrity": {"version": INTEGRITY, "digest": "d" * 64}}
        if mutate:
            mutate(rec)
        return {"record_pin": self.put(prefix + "checkpoint.json", json.dumps(rec).encode()), "prefix": prefix}

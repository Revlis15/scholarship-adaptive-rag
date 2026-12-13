"""E041R owner-authorized deployment binding (C-01, brief §15 (B)).

The Ed25519 allowlist (A) protects the pipeline and the admission scope. This binding (B) is a second owner-signed object
that pins what the allowlist cannot: the source and harness bytes, the registry digest (checked by the read-only preflight
and the job template; a running container cannot read its own digest), the child/parent envelopes, the query object, the
parent checkpoint, the input pins, the exact model generations, trust and ledger identity, the job command/env/profile,
the output destination, the evaluator/protocol/membership hashes and the publication schema.

It lives OUTSIDE the image (no circular image identity): the job configuration pins it by object + generation + SHA-256
(DEPLOYMENT_BINDING_OBJECT/GENERATION/SHA256), and the runtime accepts it only if it is signed by the trust anchor's key
(the owner key in real mode; synthetic-* keys in synthetic mode), and only if the running harness bytes and the job
environment equal what the owner signed. A job configuration that points to another binding needs another owner
signature; an operator cannot substitute one. The runtime checks run before any model, corpus or query read.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = "sl26-e041r-deployment-binding-v1"
ENVELOPE_SCHEMA = "sl26-signed-deployment-binding-v1"
PUBLICATION_SCHEMA = "sl26-e041r-publication-commit-v1"
# Parent approval E004M (payload f3f1c147…, signed window [2026-12-10, 2026-12-24) exclusive): a real binding never outlives it.
PARENT_NOT_AFTER = datetime(2026, 12, 24, tzinfo=UTC)
ENV_OBJECT, ENV_GENERATION, ENV_SHA256 = "DEPLOYMENT_BINDING_OBJECT", "DEPLOYMENT_BINDING_GENERATION", "DEPLOYMENT_BINDING_SHA256"
# Environment entries that must equal the binding (the job's own pins and limits). RUN_ID/CLOUD_RUN_* are per-execution.
BOUND_ENV = ("EXP_ID", "EXP_MODE", "RUNTIME_SCOPE", "BUCKET", "INPUT_PIN_OBJECT", "INPUT_PIN_GENERATION", "INPUT_PIN_SHA256",
             "TRUST_OBJECT", "TRUST_GENERATION", "TRUST_SHA256", "REVOCATION_OBJECT", "LEDGER_REFRESH_S",
             "LEDGER_MAX_STALENESS_S", "LEDGER_MIN_GENERATION", "LEGACY_INTEGRITY_POLICY", "TASK_TIMEOUT_S",
             "PUBLICATION_RESERVE_S", "STAGE_DEADLINE_S", "RESTORE_TIMEOUT_S", "PUBLISH_WRITE_TIMEOUT_S")
TOP_KEYS = {"schema", "binding_id", "experiment", "mode", "issued_at", "expires_at", "source", "image", "harness_sha256",
            "allowlist", "queries", "parent_checkpoint", "input_pins", "trust", "ledger", "models", "job", "output",
            "evaluator", "protocol", "membership", "publication_schema"}


class BindingDenied(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def payload_sha256(payload: dict) -> str:
    return hashlib.sha256(canonical(payload)).hexdigest()


def _keys(trust_bytes: bytes, mode: str, owner_key_id: str, owner_fp: str):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    doc = json.loads(trust_bytes)
    if doc.get("schema") != "sl26-trust-anchor-v1" or not doc.get("keys"):
        raise BindingDenied("DENY_BINDING_TRUST", "trust anchor schema")
    keys, fps = {}, {}
    for entry in doc["keys"]:
        kid, pub = entry.split("=", 1)
        raw = base64.urlsafe_b64decode(pub + "=" * (-len(pub) % 4))
        fps[kid] = hashlib.sha256(raw).hexdigest()
        keys[kid] = Ed25519PublicKey.from_public_bytes(raw)
    if mode == "real":
        if fps != {owner_key_id: owner_fp}:
            raise BindingDenied("DENY_BINDING_UNTRUSTED_KEY", "real mode trusts exactly the owner key")
    elif not all(k.startswith("synthetic-") for k in fps) or owner_fp in fps.values():
        raise BindingDenied("DENY_BINDING_UNTRUSTED_KEY", "synthetic mode never trusts the owner key")
    return keys


def verify_envelope(envelope: bytes, trust_bytes: bytes, *, mode: str, owner_key_id: str, owner_fp: str,
                    now: datetime | None = None, not_after: datetime | None = None) -> dict:
    """Signature, schema, mode, validity window (never beyond ``not_after``: the parent's expiry). Returns the payload."""
    keys = _keys(trust_bytes, mode, owner_key_id, owner_fp)
    try:
        env = json.loads(envelope, object_pairs_hook=_no_dup)
        payload, sig = env["payload"], env["signature"]
        if not (env.get("schema") == ENVELOPE_SCHEMA and set(env) == {"schema", "payload", "signature"}):
            raise AssertionError()
        if not (sig["alg"] == "Ed25519" and set(sig) == {"alg", "key_id", "value"}):
            raise AssertionError()
    except (ValueError, KeyError, TypeError, AssertionError):
        raise BindingDenied("DENY_BINDING_FORMAT", "envelope") from None
    key = keys.get(sig["key_id"])
    if key is None:
        raise BindingDenied("DENY_BINDING_UNTRUSTED_KEY", "key id")
    from cryptography.exceptions import InvalidSignature
    try:
        key.verify(base64.urlsafe_b64decode(sig["value"] + "=" * (-len(sig["value"]) % 4)), canonical(payload))
    except (InvalidSignature, ValueError):
        raise BindingDenied("DENY_BINDING_SIGNATURE") from None
    if set(payload) != TOP_KEYS or payload["schema"] != SCHEMA or payload["experiment"] != "E041R" or payload["mode"] != mode:
        raise BindingDenied("DENY_BINDING_FORMAT", "payload keys/schema/experiment/mode")
    if payload["publication_schema"] != PUBLICATION_SCHEMA:
        raise BindingDenied("DENY_BINDING_FORMAT", "publication schema")
    when = now or datetime.now(UTC)
    start, end = datetime.fromisoformat(payload["issued_at"]), datetime.fromisoformat(payload["expires_at"])
    if not (start <= when < end):
        raise BindingDenied("DENY_BINDING_EXPIRED", "outside the validity window")
    if not_after is not None and end > not_after:
        raise BindingDenied("DENY_BINDING_WINDOW", "binding outlives its parent approval")
    return payload


def _no_dup(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def harness_digests(harness: Path) -> dict:
    """SHA-256 of every file of the image harness (tests excluded; they are not in the image)."""
    return {p.relative_to(harness).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(harness.rglob("*")) if p.is_file() and "__pycache__" not in p.parts
            and p.relative_to(harness).parts[0] != "tests"}


def check_runtime(payload: dict, *, harness: Path, env=None) -> dict:
    """What a running container can verify itself: its harness bytes and its job environment."""
    env = os.environ if env is None else env
    got = harness_digests(harness)
    if got != payload["harness_sha256"]:
        raise BindingDenied("DENY_BINDING_HARNESS", "running harness differs from the signed harness")
    bound = payload["job"]["env"]
    if set(bound) != set(BOUND_ENV):
        raise BindingDenied("DENY_BINDING_FORMAT", "bound environment keys")
    diff = sorted(k for k in BOUND_ENV if env.get(k) != bound[k])
    if diff:
        raise BindingDenied("DENY_BINDING_ENV", ",".join(diff))
    pins = payload["input_pins"]
    if (pins["object"], str(pins["generation"]), pins["sha256"]) != (bound["INPUT_PIN_OBJECT"], bound["INPUT_PIN_GENERATION"],
                                                                     bound["INPUT_PIN_SHA256"]):
        raise BindingDenied("DENY_BINDING_INPUT_PINS")
    t = payload["trust"]
    if (t["object"], str(t["generation"]), t["sha256"]) != (bound["TRUST_OBJECT"], bound["TRUST_GENERATION"], bound["TRUST_SHA256"]):
        raise BindingDenied("DENY_BINDING_TRUST", "trust pins")
    if payload["ledger"]["object"] != bound["REVOCATION_OBJECT"]:
        raise BindingDenied("DENY_BINDING_LEDGER")
    return {"harness_files": len(got), "env_keys": len(BOUND_ENV)}


# ---------------------------------------------------------------- exact model generation pins (C-01)
def model_plan(payload_models: dict, image_pins: dict, wanted: set[str], file_bytes: dict | None = None) -> dict:
    """Validated before any I/O: exact model set, revision, filename set and count, object names under the revision prefix
    (no substitution), each file's SHA-256 equal to the image pin where the image pins one, sizes where pinned."""
    if set(payload_models) != set(wanted):
        raise BindingDenied("DENY_MODEL_PINS", "model set")
    plan = {}
    for model_id in sorted(wanted):
        p, img = payload_models[model_id], image_pins.get(model_id)
        if img is None or set(p) != {"revision", "manifest", "files"} or p["revision"] != img["revision"]:
            raise BindingDenied("DENY_MODEL_PINS", f"{model_id} revision")
        prefix = f"models/{model_id}/{p['revision']}/"
        if set(p["files"]) != set(img["files"]) or len(p["files"]) != len(img["files"]):
            raise BindingDenied("DENY_MODEL_PINS", f"{model_id} file set")
        m = p["manifest"]
        if set(m) != {"object", "generation", "sha256", "bytes"} or m["object"] != prefix + "MANIFEST.json":
            raise BindingDenied("DENY_MODEL_PINS", f"{model_id} manifest object")
        for name, f in p["files"].items():
            if set(f) != {"object", "generation", "sha256", "bytes"} or f["object"] != prefix + name:
                raise BindingDenied("DENY_MODEL_PINS", f"{model_id} object substitution")
            if not (isinstance(f["generation"], int) and f["generation"] > 0 and isinstance(f["bytes"], int) and f["bytes"] >= 0):
                raise BindingDenied("DENY_MODEL_PINS", f"{model_id} generation/size")
            if img["files"][name] is not None and img["files"][name] != f["sha256"]:
                raise BindingDenied("DENY_MODEL_PINS", f"{model_id} {name} hash differs from the image pin")
            if file_bytes and model_id in file_bytes and file_bytes[model_id].get(name) not in (None, f["bytes"]):
                raise BindingDenied("DENY_MODEL_PINS", f"{model_id} {name} size differs from the image pin")
        plan[model_id] = {"prefix": prefix, **p}
    return plan


def check_manifest(model_id: str, pin: dict, data: bytes) -> None:
    """The exact-generation MANIFEST bytes: SHA-256/size pinned, same model/revision, same file set, hashes and sizes."""
    if hashlib.sha256(data).hexdigest() != pin["manifest"]["sha256"] or len(data) != pin["manifest"]["bytes"]:
        raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} manifest bytes")
    man = json.loads(data)
    if man.get("model_id") != model_id or man.get("revision") != pin["revision"]:
        raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} manifest identity")
    if set(man["files"]) != set(pin["files"]):
        raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} manifest file set")
    for name, f in pin["files"].items():
        if man["files"][name]["sha256"] != f["sha256"] or man["files"][name]["bytes"] != f["bytes"] or \
                man["files"][name].get("hub_match") is not True:
            raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} {name}")

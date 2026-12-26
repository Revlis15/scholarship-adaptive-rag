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
import re
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = "sl26-e041r-deployment-binding-v1"
ENVELOPE_SCHEMA = "sl26-signed-deployment-binding-v1"
PUBLICATION_SCHEMA = "sl26-e041r-publication-commit-v1"
# Parent approval E004M (payload f3f1c147…, signed window [2026-12-10, 2026-12-24) exclusive): a real binding never outlives it.
PARENT_NOT_AFTER = datetime(2026, 12, 24, tzinfo=UTC)
ENV_OBJECT, ENV_GENERATION, ENV_SHA256 = "DEPLOYMENT_BINDING_OBJECT", "DEPLOYMENT_BINDING_GENERATION", "DEPLOYMENT_BINDING_SHA256"
# Environment entries that must equal the binding (the job's own pins and limits). RUN_ID/CLOUD_RUN_* are per-execution.
# TASK_SAFETY_S is bound (acceptance A-02): the safety reserve of the one absolute task deadline cannot be substituted.
BOUND_ENV = ("EXP_ID", "EXP_MODE", "RUNTIME_SCOPE", "BUCKET", "INPUT_PIN_OBJECT", "INPUT_PIN_GENERATION", "INPUT_PIN_SHA256",
             "TRUST_OBJECT", "TRUST_GENERATION", "TRUST_SHA256", "REVOCATION_OBJECT", "LEDGER_REFRESH_S",
             "LEDGER_MAX_STALENESS_S", "LEDGER_MIN_GENERATION", "LEGACY_INTEGRITY_POLICY", "TASK_TIMEOUT_S", "TASK_SAFETY_S",
             "PUBLICATION_RESERVE_S", "STAGE_DEADLINE_S", "RESTORE_TIMEOUT_S", "PUBLISH_WRITE_TIMEOUT_S")
# Real mode: the reviewed timing policy is immutable code, not only signed configuration (acceptance A-02 / §6).
REAL_TIMING = {"TASK_TIMEOUT_S": "4800", "TASK_SAFETY_S": "60", "PUBLICATION_RESERVE_S": "300", "STAGE_DEADLINE_S": "900",
               "PUBLISH_WRITE_TIMEOUT_S": "120", "LEDGER_REFRESH_S": "15", "LEDGER_MAX_STALENESS_S": "60"}
# Real mode: exact identities the binding must name (acceptance C-01 / B-01).
REAL = {"project": "scholarlens-dev", "region": "asia-southeast1", "bucket": "scholarlens-dev-research-sl26",
        "job": "sl-research-b-r1-e041r", "service_account": "sl-research-job@scholarlens-dev.iam.gserviceaccount.com",
        "models": {"BAAI/bge-m3": "57aacf8560157b7c1d4f771ce1a199877aeeec74",
                   "BAAI/bge-reranker-v2-m3": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"},
        "namespaces": {"queries": "queries/stage-b-r1/", "approvals": "approvals/stage-b-r1/",
                       "input_pins": "approvals/stage-b-r1/pins/", "parent_checkpoint": "db-state/exp/e004m/"},
        "trust_object": "approvals/trust/trusted_keys.json", "ledger_object": "approvals/revocations/ledger.json"}
H64 = re.compile(r"^[0-9a-f]{64}$")
H40 = re.compile(r"^[0-9a-f]{40}$")
BINDING_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{2,79}$")
PLACEHOLDERS = {"TBD", "TODO", "TBA", "FIXME", "XXX", "PLACEHOLDER", "CHANGEME", "UNKNOWN", "NONE", "NULL", "N/A", "LATEST"}
NULLABLE = {("job", "command")}  # the only fields that may be JSON null (the image entrypoint is used)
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
        assert env.get("schema") == ENVELOPE_SCHEMA and set(env) == {"schema", "payload", "signature"}
        assert sig["alg"] == "Ed25519" and set(sig) == {"alg", "key_id", "value"}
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
    validate_payload(payload, mode=mode)  # C-01: the same strict validator as the generator, before any model I/O
    return payload


# ---------------------------------------------------------------- shared strict validator (C-01; generator + runtime)
def _posint(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _hex(v) -> bool:
    return isinstance(v, str) and bool(H64.match(v))


def _placeholder(s: str) -> bool:
    t = s.strip().upper()
    return not t or t in PLACEHOLDERS or bool(re.search(r"<[^<>]*>|\{\{|\bTBD\b|\bTODO\b|\bPLACEHOLDER\b", s, re.I))


def _walk(x, path=()):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _walk(v, path + (k,))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _walk(v, path + (i,))
    else:
        yield path, x


def pinned_objects(payload: dict) -> dict[str, set]:
    """object name -> {(generation, sha256|None)} for every object the binding pins (any section)."""
    out: dict[str, set] = {}

    def visit(x):
        if isinstance(x, dict):
            if isinstance(x.get("object"), str) and "generation" in x:
                out.setdefault(x["object"], set()).add((x["generation"], x.get("sha256")))
            for v in x.values():
                visit(v)
        elif isinstance(x, list):
            for v in x:
                visit(v)
    visit(payload)
    pc = payload.get("parent_checkpoint") or {}
    if isinstance(pc.get("prefix"), str) and "checkpoint_generation" in pc:
        out.setdefault(pc["prefix"] + "checkpoint.json", set()).add((pc["checkpoint_generation"], pc.get("record_sha256")))
    return out


def payload_problems(payload: dict, *, mode: str, image_pins: dict | None = None) -> list[str]:
    """Every structural problem of a binding payload (empty list = structurally valid). Structural validity is NOT
    authority: the generator additionally requires readback evidence for each fact; the runtime requires the owner
    signature and then reads each object at exactly the pinned generation."""
    p: list[str] = []
    if not isinstance(payload, dict) or set(payload) != TOP_KEYS:
        return ["payload keys"]
    for path, v in _walk(payload):
        where = "/".join(map(str, path))
        key = path[-1] if path else ""
        if v is None:
            if tuple(path) not in NULLABLE:
                p.append(f"{where}: null")
            continue
        if isinstance(v, float):
            p.append(f"{where}: float")  # no float field exists in a binding
        if isinstance(v, str) and _placeholder(v):
            p.append(f"{where}: placeholder")
        if path and path[0] == "harness_sha256" and len(path) == 2:
            if not _hex(v):
                p.append(f"{where}: not a SHA-256")
            continue
        if not isinstance(key, str):
            continue
        if key == "sha256" or (key.endswith("_sha256") and key != "qids_sha256_definition") or key == "owner_fingerprint":
            if not _hex(v) or v == "0" * 64:
                p.append(f"{where}: not a SHA-256")
        elif key == "generation" or key.endswith("_generation"):
            if not _posint(v):
                p.append(f"{where}: generation must be a positive integer")
        elif key == "bytes":
            if not _posint(v):
                p.append(f"{where}: bytes must be a positive integer")
        elif key in ("registry_digest", "local_image_id"):
            if not (isinstance(v, str) and v.startswith("sha256:") and _hex(v[7:]) and v[7:] != "0" * 64):
                p.append(f"{where}: not an OCI digest")
    if not (isinstance(payload["binding_id"], str) and BINDING_ID.match(payload["binding_id"])):
        p.append("binding_id: format")
    try:
        start, end = datetime.fromisoformat(payload["issued_at"]), datetime.fromisoformat(payload["expires_at"])
        if start.tzinfo is None or end.tzinfo is None or not start < end:
            p.append("window: order/timezone")
    except (TypeError, ValueError):
        start = end = None
        p.append("window: timestamps")
    # one object, one identity across all sections (cross-binding pin consistency)
    for obj, ids in pinned_objects(payload).items():
        gens = {g for g, _ in ids}
        shas = {s for _, s in ids if s is not None}
        if len(gens) > 1 or len(shas) > 1:
            p.append(f"{obj}: pinned with different generations/hashes in two sections")
    # models: exact, non-empty, revision-scoped object names
    models = payload["models"]
    if not isinstance(models, dict):
        p.append("models: not an object")
        models = {}
    for mid, m in models.items():
        if not isinstance(m, dict) or set(m) != {"revision", "manifest", "files"}:
            p.append(f"models/{mid}: keys")
            continue
        rev = m["revision"]
        if not (isinstance(rev, str) and H40.match(rev)):
            p.append(f"models/{mid}: revision is not an immutable commit")
        prefix = f"models/{mid}/{rev}/"
        man = m["manifest"]
        if not isinstance(man, dict) or set(man) != {"object", "generation", "sha256", "bytes"} or \
                man.get("object") != prefix + "MANIFEST.json":
            p.append(f"models/{mid}: manifest identity")
        files = m["files"]
        if not isinstance(files, dict) or not files:
            p.append(f"models/{mid}: empty file set")
            files = {}
        for name, f in files.items():
            if not isinstance(name, str) or not name or name.startswith("/") or ".." in name.split("/") or name == "MANIFEST.json":
                p.append(f"models/{mid}: file name {name!r}")
            if not isinstance(f, dict) or set(f) != {"object", "generation", "sha256", "bytes"} or f.get("object") != prefix + str(name):
                p.append(f"models/{mid}/{name}: object identity")
        if image_pins is not None:
            img = image_pins.get(mid)
            if img is None or img.get("revision") != rev or set(files) != set(img.get("files") or {}):
                p.append(f"models/{mid}: revision/file set differs from the image")
            else:
                for name, f in files.items():
                    if img["files"][name] is not None and isinstance(f, dict) and f.get("sha256") != img["files"][name]:
                        p.append(f"models/{mid}/{name}: hash differs from the image pin")
    job = payload["job"] if isinstance(payload["job"], dict) else {}
    env = job.get("env") if isinstance(job.get("env"), dict) else {}
    if set(env) != set(BOUND_ENV):
        p.append("job/env: bound keys")
    try:
        ip, tr = payload["input_pins"], payload["trust"]
        if (ip["object"], str(ip["generation"]), ip["sha256"]) != (env.get("INPUT_PIN_OBJECT"), env.get("INPUT_PIN_GENERATION"),
                                                                    env.get("INPUT_PIN_SHA256")):
            p.append("input_pins: differ from the bound environment")
        if (tr["object"], str(tr["generation"]), tr["sha256"]) != (env.get("TRUST_OBJECT"), env.get("TRUST_GENERATION"),
                                                                    env.get("TRUST_SHA256")):
            p.append("trust: differs from the bound environment")
        if payload["ledger"]["object"] != env.get("REVOCATION_OBJECT"):
            p.append("ledger: differs from the bound environment")
    except (KeyError, TypeError):
        p.append("input_pins/trust/ledger: identity fields")
    if env.get("EXP_MODE") not in (None, mode):
        p.append("job/env/EXP_MODE: differs from the binding mode")
    if mode == "real":
        p += _real_problems(payload, job, env, end)
    return p


def _real_problems(payload, job, env, end) -> list[str]:
    p = []
    want = {"project": REAL["project"], "region": REAL["region"], "name": REAL["job"], "service_account": REAL["service_account"],
            "task_count": 1, "parallelism": 1, "max_retries": 0, "task_timeout_s": 4800}
    for k, v in want.items():
        if job.get(k) != v or isinstance(job.get(k), bool):
            p.append(f"job/{k}: expected {v!r}")
    if env.get("BUCKET") != REAL["bucket"]:
        p.append("job/env/BUCKET: not the sanctioned bucket")
    for k, v in REAL_TIMING.items():
        if env.get(k) != v:
            p.append(f"job/env/{k}: expected {v}")
    img = payload["image"] if isinstance(payload["image"], dict) else {}
    if job.get("image") != f"{img.get('repository')}@{img.get('registry_digest')}":
        p.append("job/image: not repository@registry_digest")
    ns = REAL["namespaces"]
    try:
        checks = [(payload["queries"]["object"], ns["queries"]),
                  (payload["allowlist"]["child_envelope"]["object"], ns["approvals"]),
                  (payload["allowlist"]["pipeline"]["object"], ns["approvals"]),
                  (payload["input_pins"]["object"], ns["input_pins"]),
                  (payload["parent_checkpoint"]["prefix"], ns["parent_checkpoint"])]
        for obj, prefix in checks:
            if not (isinstance(obj, str) and obj.startswith(prefix) and ".." not in obj):
                p.append(f"{obj}: outside {prefix}")
        if payload["trust"]["object"] != REAL["trust_object"] or payload["ledger"]["object"] != REAL["ledger_object"]:
            p.append("trust/ledger: not the authoritative objects")
    except (KeyError, TypeError):
        p.append("namespaces: identity fields")
    models = payload["models"] if isinstance(payload["models"], dict) else {}
    if set(models) != set(REAL["models"]) or any((models[m] or {}).get("revision") != r for m, r in REAL["models"].items() if m in models):
        p.append("models: exact model set and revisions")
    ev, pr = payload["evaluator"] or {}, payload["protocol"] or {}
    av = ev.get("audit_verifier") or {} if isinstance(ev, dict) else {}
    if not (isinstance(ev, dict) and isinstance(ev.get("version"), str) and _hex(ev.get("sha256"))
            and isinstance(av.get("version"), str) and _hex(av.get("sha256"))):
        p.append("evaluator: version/sha256/audit_verifier")
    if not (isinstance(pr, dict) and isinstance(pr.get("id"), str) and _hex(pr.get("sha256"))):
        p.append("protocol: id/sha256 (exact protocol bytes)")
    if not _hex((payload["membership"] or {}).get("sha256")):
        p.append("membership: sha256")
    if (payload["output"] or {}).get("evidence_prefix") != "evidence/exp/e041r/{run_id}/":
        p.append("output: evidence prefix")
    if end is not None and end > PARENT_NOT_AFTER:
        p.append("window: beyond the parent expiry")
    return p


def validate_payload(payload: dict, *, mode: str, image_pins: dict | None = None) -> None:
    problems = payload_problems(payload, mode=mode, image_pins=image_pins)
    if problems:
        raise BindingDenied("DENY_BINDING_FACTS", "; ".join(problems[:6]))


def cross_check_inputs(payload: dict, objects: dict, *, mode: str) -> dict:
    """C-01 cross-binding pins: the input inventory actually read (the pinned input-pins document) uses exactly the
    generations/hashes the signed binding names. Runs before any protected read."""
    pinned = pinned_objects(payload)
    matched = 0
    for name, pin in objects.items():
        for g, s in pinned.get(pin.get("object"), ()):
            matched += 1
            if int(pin["generation"]) != int(g) or (s is not None and pin.get("sha256") != s):
                raise BindingDenied("DENY_BINDING_INPUT_MISMATCH", name)
    if mode == "real":
        required = {"approval.signed.json": payload["allowlist"]["child_envelope"], "pipeline.json": payload["allowlist"]["pipeline"],
                    "queries.jsonl": payload["queries"]}
        for name, want in required.items():
            got = objects.get(name) or {}
            if (got.get("object"), got.get("generation"), got.get("sha256")) != (want["object"], want["generation"], want["sha256"]):
                raise BindingDenied("DENY_BINDING_INPUT_MISMATCH", name)
    return {"objects": len(objects), "cross_pinned": matched}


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
    if payload.get("mode") == "real":  # immutable timing policy (TASK_SAFETY_S=60 and the reviewed bounds)
        policy = sorted(k for k, v in REAL_TIMING.items() if bound.get(k) != v or env.get(k) != v)
        if policy:
            raise BindingDenied("DENY_BINDING_TIMING_POLICY", ",".join(policy))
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
        if not p["files"] or not img["files"]:
            raise BindingDenied("DENY_MODEL_PINS", f"{model_id} empty file set")
        m = p["manifest"]
        if not isinstance(m, dict) or set(m) != {"object", "generation", "sha256", "bytes"} or m["object"] != prefix + "MANIFEST.json":
            raise BindingDenied("DENY_MODEL_PINS", f"{model_id} manifest object")
        # acceptance C-01: malformed MANIFEST scalars are refused here, before the metadata/content read of the MANIFEST
        if not (_posint(m["generation"]) and _posint(m["bytes"]) and _hex(m["sha256"])):
            raise BindingDenied("DENY_MODEL_PINS", f"{model_id} manifest generation/size/sha256")
        for name, f in p["files"].items():
            if not isinstance(f, dict) or set(f) != {"object", "generation", "sha256", "bytes"} or f["object"] != prefix + name:
                raise BindingDenied("DENY_MODEL_PINS", f"{model_id} object substitution")
            if not (_posint(f["generation"]) and _posint(f["bytes"]) and _hex(f["sha256"])):
                raise BindingDenied("DENY_MODEL_PINS", f"{model_id} generation/size/sha256")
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
    try:
        man = json.loads(data, object_pairs_hook=_no_dup)
        assert isinstance(man, dict) and isinstance(man.get("files"), dict)
    except (ValueError, AssertionError):
        raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} manifest JSON") from None
    if man.get("model_id") != model_id or man.get("revision") != pin["revision"]:
        raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} manifest identity")
    if set(man["files"]) != set(pin["files"]):
        raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} manifest file set")
    for name, f in pin["files"].items():
        if man["files"][name]["sha256"] != f["sha256"] or man["files"][name]["bytes"] != f["bytes"] or \
                man["files"][name].get("hub_match") is not True:
            raise BindingDenied("DENY_MODEL_MANIFEST", f"{model_id} {name}")

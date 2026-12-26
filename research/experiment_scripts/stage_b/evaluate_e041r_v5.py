"""SL26-E041R-EVAL-V5 (freeze candidate; V1-V4 are kept unchanged as history).

V5 = V4 + the residual gate closure of the targeted independent acceptance (15/12):
  * mandatory post-run audit SL26-E041R-POST-RUN-AUDIT-V3 (exact generation of every pinned object access with
    authoritative version-listing corroboration, authoritative RunJob service/method/principal, per-export collection-start
    watermark);
  * the exact audit policy now also carries the pinned generations (every {object, generation} of the signed binding and
    of the pinned input-pins document, plus the binding object itself; never the live ledger) and the pinned RunJob
    principal digests (official: protocol file post_run_audit.run_principals_sha256, verified as the binding's protocol
    bytes; empty -> the audit is INCOMPLETE);
  * the read-only collector records, per export, query start/completion, the requested window, status/pagination, entry
    count and the SHA-256 of the exported bytes; it lists the versions of every pinned object first and starts the Data
    Access query one ingestion grace period after that listing.
Science, decision rule, metrics, bootstrap, the effective-template checks and every V4 check are unchanged.

V4 text follows.

SL26-E041R-EVAL-V4 (freeze candidate; V1, V2 and V3 are kept unchanged as history).

V4 = V3 + the three-blocker closure of the independent acceptance (14/12):
  blocker 1  mandatory post-run audit SL26-E041R-POST-RUN-AUDIT-V2 (coverage watermark, exact positive controls, exact
             object policy derived here from the authenticated binding, the pinned input-pins document and the publication
             manifest, all-bucket service-account scope, ledger generation must exist by the marker's server time);
  blocker 2  the effective execution template = the signed STATIC template (image, command, args, env, service account,
             task/parallelism/retries/timeout, CPU/memory, execution environment, VPC network interface, egress) + exactly
             the three DEPLOYMENT_BINDING_* transport variables derived from the verified binding locator (object,
             generation, SHA-256 of the envelope bytes). The binding never contains the transport values (no circular
             hash). Cloud Run quantities are normalized (8 == 8000m; 16Gi == 17179869184). The same functions
             (effective_template / expected_template / template_problems) are used by the binding generator's preflight.
The science, decision rule, metrics, bootstrap and every V3 check are unchanged.

V3 text follows.

V3 = V2 + the delta-review corrections of 13/12: B-01 full execution identity (binding <-> Cloud Run execution <->
marker <-> receipts: bucket, region, job, execution, task index/attempt 0, taskCount/parallelism 1, maxRetries 0, SA,
exact image, command/args/env, timeout), --bucket must be the binding's sanctioned bucket, marker server timeCreated
inside the binding/child/parent windows and the execution, protocol file bytes = binding protocol SHA-256; mandatory
authenticated post-run audit (post_run_audit_v1, pinned by the binding) BEFORE any QREL; B-02 exact recursive types and a
type-sensitive canonical comparison of both top-10 arrays against their top-50 prefix. B-03 is unchanged.

V2 text: fixes B-01 (official authorization and publication evidence), B-02 (exact QID/schema/ranking integrity) and B-03 (paired
denominator) of the independent focused review. The scientific design is unchanged: Series A docs_from_top10_chunks and
Series B unique_docs_from_top50_chunks (e000_metrics, frozen), primary = Series A nDCG@10 (linear), paired bootstrap
wave1.paired (10 000 resamples, Random(1103), percentile CI95), same-execution control vs treatment, same decision rule.

Two separate modes:
  official  -- reads ONLY from the authoritative store (GCS object generations, read-only) and the Cloud Run execution
               description; trusts only the owner key (pinned fingerprint) through the owner-signed deployment binding;
               synthetic keys are refused. Nothing local or self-made is a trust anchor.
  selftest  -- synthetic in-memory store with synthetic-* keys; can never enter official mode.

Order (official): 1 binding signature/schema/window -> 2 evaluator/protocol/membership/projection identity -> 3 commit
marker (exact generation) -> 4 execution identity (project, job, execution, image digest, success, one task) -> 5 upload
receipt + publication record (COMMITTED, same marker) -> 6 every committed artifact (object, generation, SHA-256, size) ->
7 inference receipt (completed, 73/73, scope, approvals, parent/index identity, spec) -> 8 rankings (strict JSON, recursive
schema allowlist, exact 73 QIDs, candidate integrity against the sealed E004M membership, control order/tie policy,
treatment order, full-record top-10, no addition/removal/substitution). Only a COMPLETE gate calls the QREL loader; any
failure returns an explicit status, produces no aggregate, and the CLI exits non-zero.

Usage:
  evaluate_e041r_v5.py selftest [--out <dir>]
  evaluate_e041r_v5.py official --bucket B --binding-object O --binding-generation G --run-id R --execution E
                                --projection <dev73_labelfree_v1.jsonl> --membership <e004m_membership_v1.json>
                                --protocol <protocol file named by the binding> --out <dir>
                                (after an authorized run only; never with synthetic material; through the approved
                                offline launcher run_evaluator_v5_offline.ps1)
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PH = HERE.parent.parent  # phase11_research_initialization
for p in (PH, PH / "wave1", HERE):
    sys.path.insert(0, str(p))

from e000_metrics import METRICS, SERIES, evaluate  # noqa: E402  frozen
from wave1 import paired  # noqa: E402  frozen bootstrap (Random(1103), 10 000)

import post_run_audit_v3 as AUDIT  # noqa: E402  pinned by the binding (evaluator.audit_verifier)

VERSION = "SL26-E041R-EVAL-V5"
# Blocker 2: transport variables (= harness deployment_binding.ENV_OBJECT/ENV_GENERATION/ENV_SHA256). Their values are
# derived from the verified binding locator; they are never part of the signed payload.
TRANSPORT_ENV = ("DEPLOYMENT_BINDING_OBJECT", "DEPLOYMENT_BINDING_GENERATION", "DEPLOYMENT_BINDING_SHA256")
ANNOTATION_ENV, ANNOTATION_NET, ANNOTATION_EGRESS = ("run.googleapis.com/execution-environment",
                                                     "run.googleapis.com/network-interfaces",
                                                     "run.googleapis.com/vpc-access-egress")
FORBIDDEN_ANNOTATIONS = ("run.googleapis.com/vpc-access-connector", "run.googleapis.com/cloudsql-instances")
CONTAINER_KEYS = frozenset({"image", "command", "args", "env", "resources"})
TASK_SPEC_KEYS = frozenset({"containers", "maxRetries", "serviceAccountName", "timeoutSeconds", "sandboxes", "volumes"})
SA_EMAIL = "sl-research-job@scholarlens-dev.iam.gserviceaccount.com"
TASK_TIMEOUT = 4800
PROTOCOL_ID = "SL26-E041R-PROTOCOL-V1"
SPEC_SHA256 = "e461ed513314fb1e0834b85041d643eeb8264720687d98cb8737b07b31ba3e2c"
PRIMARY = ("docs_from_top10_chunks", "doc_ndcg_linear_at_10")
SCOPE = "sl26-stage-b-r1-v1"
BINDING_SCHEMA, ENVELOPE_SCHEMA = "sl26-e041r-deployment-binding-v1", "sl26-signed-deployment-binding-v1"
MARKER_SCHEMA = "sl26-e041r-publication-commit-v1"
DEPTH, FINAL, BATCH = 50, 10, 4
REQUIRED_ARTIFACTS = {"rankings.jsonl", "exp_receipt.json"}
OPTIONAL_ARTIFACTS = {"query_vectors.jsonl", "chunk_vectors.jsonl"}
NA_REASON = "NO_POSITIVE_JUDGMENT: e000_metrics returns None for every metric of a QID whose QREL has no positive document"
# Official constants (image / reviewed evidence). Selftest substitutes synthetic values through Context; official never does.
OFFICIAL = {
    "owner_key_id": "owner-research-v1",
    "owner_fingerprint": "76b97f1cdcfd95d73cf02c0998bde331586fa350635718d2c7f4d87d01ceb35a",
    "queries": 73,
    "dev_raw_sha256": "da58a633b011af24c4e0aeea28ebdc70a0cac41703744c2bb6a56b731cd24c8c",
    "dev_qids_sha256": "f62ab0e95385dae4f24c411dd2499bf44d109b954b974bad32c36efd164d86f3",
    "dev_object": "queries/stage-b-r1/dev73-labelfree-v1.jsonl",
    "membership_sha256": "5c8bf4ded7352ac53386b07f2e81ac42ccb75f88be716b0256714ea3220afa52",
    "membership_chunks": 438,
    "parent_payload_sha256": "f3f1c14714ad476b7aff08a2afe58bdcb57ec87d60ddf930c8eaa77386d26288",
    "parent_allowlist_id": "sl26-gcp-wave2-e004m-extended-v1-gcpresearch",
    "parent_index_id": "sl26-gcp-wave2-e004m-extended-v1",
    "parent_index_identity": "14c140b25e857f9b5487146c20309f58743642b7a425142b7d55d9963c1d565e",
    "child_allowlist_id": "sl26-gcp-b-r1-e041r-e004m-ext-v1-gcpresearch",
    "child_index_id": "sl26-gcp-b-r1-e041r-e004m-ext-v1",
    "pipeline_config_hash": "5ca369fea93c8c1e61f2e6e2bbf18e4d1b1cb2e1b39fddd0e16b97e8736a68d4",
    "project": "scholarlens-dev",
    "trust_object": "approvals/trust/trusted_keys.json",
    "trust_generation": 1796884845038037,
    "trust_sha256": "0345e4e8f1595bcc9e4b5528596216e76b5fdad3cde0244430be3aa5b4394c3c",
    "mode": "real",
    # V3: the sanctioned deployment (binding must equal these; the execution must equal the binding)
    "bucket": "scholarlens-dev-research-sl26",
    "region": "asia-southeast1",
    "job": "sl-research-b-r1-e041r",
    "service_account": SA_EMAIL,
    "ledger_object": "approvals/revocations/ledger.json",
    "approval_epoch": 8,
    "parent_issued_at": "2026-12-10T00:00:00+00:00",
    "parent_expires_at": "2026-12-24T00:00:00+00:00",
    # V4 (blocker 2): the sanctioned resource and network profile of the static template
    "cpu": "8", "memory": "16Gi", "execution_environment": "gen2",
    "network_interfaces": [{"network": "sl-research-vpc", "subnetwork": "sl-research-sg", "tags": ["sl-research"]}],
    "vpc_egress": "all-traffic",
}
E004M_RANKINGS = ("gcp_stage_a_20261209/evidence/b2_official/runs/E004M/rankings.jsonl",
                  "1ba7470b67025da9ebed328a287be6bfa0a4a58833928f0568dc6c91841af8fa")
E004Q_RANKINGS = ("gcp_stage_a_20261209/evidence/b2_official/runs/E004Q/rankings.jsonl",
                  "099451e4125b3920ff29c9f0c792fe2c232e0655bef8701e7944f0905a01bc42")
EXPECTED_SUBSETS = {"stage_a_15": 15, "ranking_failure_11": 11}
NEAR_TIE = 1e-6
# Recursive schema allowlist of a runtime ranking row (exp_gcp.run_queries, dense mode, E041R). Every key is required.
LATENCY_KEYS = frozenset({"policy_pre", "preprocess", "encode", "dense", "lexical", "fusion", "rerank", "authorize",
                          "policy_post", "search_legs", "total", "contract"})
MEASURE_CONTRACT = "SL26-MEASURE-V1"
ROW_KEYS = frozenset({"qid", "status", "retrieval_mode", "chunk_top50", "chunk_top10", "union_chunk_depth", "latency_ms",
                      "control_latency_ms", "rerank", "query_tokens_before_truncation"})
CONTROL_KEYS = frozenset({"chunk_id", "document_id", "cosine"})
TREAT_KEYS = frozenset({"chunk_id", "rerank_score", "dense_rank", "document_id"})
RERANK_KEYS = frozenset({"spec_sha256", "chunk_top50", "chunk_top10", "membership_sha256", "pairs", "pairs_truncated", "ties",
                         "timing"})
TIMING_KEYS = frozenset({"tokenize_ms", "inference_ms", "sort_ms", "authorize_ms", "batches", "hydrate_ms", "diagnostic_ms"})


class IntegrityFailure(Exception):
    def __init__(self, boundary: str, code: str, detail: str = "") -> None:
        super().__init__(f"{boundary}:{code}:{detail}")
        self.boundary, self.code, self.detail = boundary, code, detail


def fail(boundary, code, detail=""):
    raise IntegrityFailure(boundary, code, detail)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate JSON key")
        out[k] = v
    return out


def _const(name):
    raise ValueError(f"non-finite JSON constant {name}")


def strict_json(data: bytes, boundary: str):
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_const)
    except (ValueError, UnicodeDecodeError) as e:
        fail(boundary, "STRICT_JSON", str(e)[:80])


def strict_object(data: bytes, boundary: str) -> dict:
    x = strict_json(data, boundary)
    if not isinstance(x, dict):
        fail(boundary, "NOT_AN_OBJECT", type(x).__name__)
    return x


def strict_jsonl(data: bytes, boundary: str) -> list:
    text = data.decode("utf-8", errors="strict")
    if not text.endswith("\n"):
        fail(boundary, "STRICT_JSONL", "missing final newline")
    lines = text.split("\n")[:-1]
    if any(not line.strip() for line in lines):
        fail(boundary, "STRICT_JSONL", "blank line")
    return [strict_json(line.encode(), boundary) for line in lines]


def num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def integer(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def qids_digest(qids) -> str:
    return sha("\n".join(sorted(qids)).encode("utf-8"))


def membership_digest(ids) -> str:
    return sha("\n".join(sorted(ids)).encode("utf-8"))


def audit_verifier_sha256() -> str:
    return sha(Path(AUDIT.__file__).read_bytes())


class Context:
    """Constants + trust for one mode. Official: OFFICIAL constants only. Synthetic: constants of the synthetic world."""

    def __init__(self, mode: str, constants: dict, evaluator_sha256: str, *, bucket: str | None = None,
                 protocol: bytes | None = None) -> None:
        assert mode in ("official", "synthetic")
        if mode == "official" and constants is not OFFICIAL:
            raise ValueError("official mode uses the reviewed constants only")
        if mode == "synthetic" and constants.get("owner_fingerprint") == OFFICIAL["owner_fingerprint"]:
            raise ValueError("synthetic mode never trusts the owner key")
        self.mode, self.c, self.evaluator_sha256 = mode, constants, evaluator_sha256
        # V3: the bucket the evaluator reads (CLI --bucket) and the protocol file bytes (CLI --protocol). Synthetic
        # defaults: the synthetic world's bucket and protocol bytes.
        self.bucket = constants["bucket"] if bucket is None else bucket
        self.protocol = constants.get("protocol_bytes", b"") if protocol is None else protocol
        self.audit_sha256 = audit_verifier_sha256()


# ---------------------------------------------------------------- 1. deployment binding (owner-signed, pinned generation)
def verify_binding(ctx: Context, envelope: bytes, trust: dict, now: datetime) -> dict:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    env = strict_object(envelope, "binding")
    if not isinstance(env, dict) or set(env) != {"schema", "payload", "signature"} or env["schema"] != ENVELOPE_SCHEMA:
        fail("binding", "FORMAT")
    sig, payload = env["signature"], env["payload"]
    if set(sig) != {"alg", "key_id", "value"} or sig["alg"] != "Ed25519":
        fail("binding", "FORMAT", "signature block")
    pub = trust.get(sig["key_id"])
    if pub is None:
        fail("binding", "UNTRUSTED_KEY")
    raw = base64.urlsafe_b64decode(pub + "=" * (-len(pub) % 4))
    fp = sha(raw)
    if ctx.mode == "official" and (sig["key_id"], fp) != (ctx.c["owner_key_id"], ctx.c["owner_fingerprint"]):
        fail("binding", "UNTRUSTED_KEY", "official mode trusts exactly the owner key")
    if ctx.mode == "synthetic" and (not sig["key_id"].startswith("synthetic-") or fp == OFFICIAL["owner_fingerprint"]):
        fail("binding", "UNTRUSTED_KEY", "synthetic mode never uses the owner key")
    try:
        Ed25519PublicKey.from_public_bytes(raw).verify(base64.urlsafe_b64decode(sig["value"] + "=" * (-len(sig["value"]) % 4)),
                                                       canonical(payload))
    except (InvalidSignature, ValueError):
        fail("binding", "SIGNATURE")
    if payload.get("schema") != BINDING_SCHEMA or payload.get("experiment") != "E041R" or payload.get("mode") != ctx.c["mode"]:
        fail("binding", "FORMAT", "schema/experiment/mode")
    # The evaluation itself may run after the window; the execution must have started inside it (checked at step 4).
    return payload, (datetime.fromisoformat(payload["issued_at"]), datetime.fromisoformat(payload["expires_at"]))


# ---------------------------------------------------------------- 2. fixed identities
def check_identities(ctx: Context, b: dict, projection: bytes, membership: bytes):
    c = ctx.c
    ev = b.get("evaluator") or {}
    if ev.get("version") != VERSION or ev.get("sha256") != ctx.evaluator_sha256:
        fail("identity", "EVALUATOR", "binding names another evaluator")
    av = ev.get("audit_verifier") or {}
    if (av.get("version"), av.get("sha256")) != (AUDIT.VERSION, ctx.audit_sha256):
        fail("identity", "AUDIT_VERIFIER", "binding names another post-run audit verifier")
    pr = b.get("protocol") or {}
    if pr.get("id") != PROTOCOL_ID or not isinstance(pr.get("sha256"), str) or sha(ctx.protocol) != pr["sha256"]:
        fail("identity", "PROTOCOL", "protocol id or exact protocol bytes differ from the binding")
    # V3: the sanctioned deployment. CLI --bucket == binding env BUCKET == the reviewed bucket; job identity == reviewed.
    j, env = b.get("job") or {}, (b.get("job") or {}).get("env") or {}
    if not (ctx.bucket == env.get("BUCKET") == c["bucket"]):
        fail("identity", "BUCKET", "evaluator bucket, binding bucket and the sanctioned bucket differ")
    if (j.get("project"), j.get("region"), j.get("name"), j.get("service_account"), j.get("task_count"), j.get("parallelism"),
            j.get("max_retries"), j.get("task_timeout_s")) != (c["project"], c["region"], c["job"], c["service_account"], 1, 1, 0,
                                                              TASK_TIMEOUT) or any(isinstance(j.get(k), bool) for k in (
                                                                  "task_count", "parallelism", "max_retries", "task_timeout_s")):
        fail("identity", "JOB_IDENTITY")
    if (j.get("cpu"), j.get("memory"), j.get("execution_environment"), j.get("network_interfaces"), j.get("vpc_egress")) != (
            c["cpu"], c["memory"], c["execution_environment"], c["network_interfaces"], c["vpc_egress"]):
        fail("identity", "JOB_IDENTITY", "resource/network profile differs from the sanctioned static template")
    if any(k in env or k in (j.get("unbound_env") or {}) for k in TRANSPORT_ENV):
        fail("identity", "JOB_IDENTITY", "the signed static template must not carry the binding transport variables")
    if not isinstance(j.get("image"), str) or j["image"].rsplit("@", 1)[-1] != (b.get("image") or {}).get("registry_digest"):
        fail("identity", "JOB_IMAGE")
    if (b.get("ledger") or {}).get("object") != c["ledger_object"] or env.get("REVOCATION_OBJECT") != c["ledger_object"]:
        fail("identity", "LEDGER_PIN")
    if sha(membership) != c["membership_sha256"] or (b.get("membership") or {}).get("sha256") != c["membership_sha256"]:
        fail("identity", "MEMBERSHIP_PIN")
    q = b.get("queries") or {}
    if sha(projection) != c["dev_raw_sha256"] or (q.get("sha256"), q.get("qids_sha256"), q.get("count"), q.get("object")) != (
            c["dev_raw_sha256"], c["dev_qids_sha256"], c["queries"], c["dev_object"]):
        fail("identity", "PROJECTION_PIN")
    a = b.get("allowlist") or {}
    if (a.get("parent_payload_sha256"), a.get("spec_sha256"), a.get("pipeline_config_hash"), a.get("child_allowlist_id"),
            a.get("parent_allowlist_id"), a.get("child_index_id")) != (
            c["parent_payload_sha256"], SPEC_SHA256, c["pipeline_config_hash"], c["child_allowlist_id"],
            c["parent_allowlist_id"], c["child_index_id"]):
        fail("identity", "ALLOWLIST_BINDING")
    if not isinstance(a.get("child_payload_sha256"), str) or len(a["child_payload_sha256"]) != 64:
        fail("identity", "ALLOWLIST_BINDING", "child payload digest")
    pc = b.get("parent_checkpoint") or {}
    if (pc.get("index_id"), pc.get("index_identity")) != (c["parent_index_id"], c["parent_index_identity"]):
        fail("identity", "PARENT_BINDING")
    if b.get("publication_schema") != MARKER_SCHEMA:
        fail("identity", "PUBLICATION_SCHEMA")
    tr = b.get("trust") or {}
    if (tr.get("object"), str(tr.get("generation")), tr.get("sha256")) != (c["trust_object"], str(c["trust_generation"]), c["trust_sha256"]):
        fail("identity", "TRUST_PIN")
    if (b.get("job") or {}).get("project") != c["project"]:
        fail("identity", "PROJECT")
    # projection rows: exactly {qid, question}, 73 unique non-blank QIDs, digest of the QID set
    rows = strict_jsonl(projection, "projection")
    qids = []
    for r in rows:
        if not isinstance(r, dict) or set(r) != {"qid", "question"} or not isinstance(r["qid"], str) or not r["qid"].strip():
            fail("projection", "SCHEMA")
        qids.append(r["qid"])
    if len(qids) != c["queries"] or len(set(qids)) != len(qids) or qids_digest(qids) != c["dev_qids_sha256"]:
        fail("projection", "QID_SET")
    mem = strict_object(membership, "membership")
    if mem.get("schema") != "sl26-e041r-membership-v1" or mem.get("index_identity") != c["parent_index_identity"] or \
            len(mem.get("chunks") or {}) != c["membership_chunks"]:
        fail("membership", "FORMAT")
    return set(qids), mem["chunks"]


# ---------------------------------------------------------------- 3-7. publication evidence (authoritative store)
def read_exact(store, obj: str, generation: int, boundary: str) -> bytes:
    live = store.describe(obj)
    if live is None:
        fail(boundary, "OBJECT_MISSING", obj)
    if int(live["generation"]) != int(generation):
        fail(boundary, "GENERATION_MISMATCH", obj)
    data = store.read(obj, int(generation))
    if data is None or len(data) != int(live["size"]):
        fail(boundary, "SIZE_MISMATCH", obj)
    return data


def verify_publication(ctx: Context, store, *, binding_object: str, binding_generation: int, trust: dict, run_id: str,
                       execution: str, projection: bytes, membership: bytes, now: datetime | None = None):
    """Returns (rows by qid, report) only for a COMPLETE gate; raises IntegrityFailure otherwise. Never reads QREL."""
    now = now or datetime.now(UTC)
    envelope = read_exact(store, binding_object, binding_generation, "binding")
    b, window = verify_binding(ctx, envelope, trust, now)
    dev_qids, chunk_doc = check_identities(ctx, b, projection, membership)
    input_gens = input_pin_objects(store, b, ctx)
    input_objects = set(input_gens)
    prefix = b["output"]["evidence_prefix"].replace("{run_id}", run_id)
    if not run_id.endswith("-" + execution) or "/" in run_id:
        fail("marker", "RUN_ID")
    # 3. commit marker
    mobj = prefix + "results/PUBLICATION_COMMIT.json"
    live = store.describe(mobj)
    if live is None:
        fail("marker", "MARKER_MISSING")
    marker_bytes = read_exact(store, mobj, int(live["generation"]), "marker")
    m = strict_object(marker_bytes, "marker")
    if m.get("schema") != MARKER_SCHEMA or m.get("outcome") != "COMMITTED" or m.get("experiment") != "E041R" or \
            m.get("mode") != ctx.c["mode"]:
        fail("marker", "NOT_COMMITTED")
    if (m.get("run_id"), m.get("execution"), m.get("project")) != (run_id, execution, ctx.c["project"]):
        fail("marker", "WRONG_EXECUTION")
    if m.get("job") != b["job"]["name"] or m.get("bucket") != ctx.bucket:
        fail("marker", "WRONG_JOB", "marker job/bucket differ from the binding")
    if (m.get("task_index"), m.get("task_attempt")) != ("0", "0"):
        fail("marker", "TASK_IDENTITY", "only task 0, attempt 0 may publish")
    db = m.get("deployment_binding") or {}
    if (db.get("object"), db.get("generation"), db.get("sha256")) != (binding_object, int(binding_generation), sha(envelope)):
        fail("marker", "WRONG_BINDING")
    if (db.get("payload_sha256"), db.get("binding_id")) != (sha(canonical(b)), b.get("binding_id")):
        fail("marker", "WRONG_BINDING", "payload digest/binding id")
    if (m.get("authority") or {}).get("ledger_object") != b["ledger"]["object"]:
        fail("marker", "LEDGER_IDENTITY")
    marker_time = live.get("time_created")
    if not isinstance(marker_time, str):
        fail("marker", "SERVER_TIME_MISSING")
    marker_t = datetime.fromisoformat(marker_time.replace("Z", "+00:00"))
    child = child_window(store, b)
    windows = {"binding": window, "child": child,
               "parent": (datetime.fromisoformat(ctx.c["parent_issued_at"]), datetime.fromisoformat(ctx.c["parent_expires_at"]))}
    for name, (lo, hi) in windows.items():
        if not lo <= marker_t < hi:
            fail("marker", "OUTSIDE_AUTHORIZATION_WINDOW", name)
    if m.get("spec_sha256") != SPEC_SHA256:
        fail("marker", "SPEC")
    if m.get("approval_chain") != [ctx.c["child_allowlist_id"], ctx.c["parent_allowlist_id"]]:
        fail("marker", "APPROVAL_CHAIN")
    auth = m.get("authority") or {}
    if not integer(auth.get("ledger_generation")) or auth["ledger_generation"] < int((b.get("ledger") or {}).get("min_generation", 0)) \
            or str(auth.get("trust_generation")) != str((b.get("trust") or {}).get("generation")):
        fail("marker", "AUTHORITY")
    inf = m.get("inference") or {}
    if (inf.get("status"), inf.get("expected"), inf.get("successful")) != ("COMPLETED", ctx.c["queries"], ctx.c["queries"]):
        fail("marker", "PARTIAL_OUTPUT")
    # 4. execution identity (V3: the whole effective template against the signed binding)
    ex = store.execution(execution)
    if ex is None:
        fail("execution", "MISSING")
    started, finished, image, template_sha = check_execution(ctx, ex, execution, b, window, locator={
        "object": binding_object, "generation": int(binding_generation), "sha256": sha(envelope)})
    if not started <= marker_t <= finished:
        fail("marker", "OUTSIDE_EXECUTION", "marker server time outside the execution")
    # 5. upload receipt + publication record
    rec_obj = prefix + "UPLOAD_RECEIPT.json"
    lr = store.describe(rec_obj)
    if lr is None:
        fail("upload_receipt", "MISSING")
    upload = strict_object(read_exact(store, rec_obj, int(lr["generation"]), "upload_receipt"), "upload_receipt")
    for name in ("exp_publication.json", "exp_summary.json"):
        if name not in upload:
            fail("upload_receipt", "INCOMPLETE", name)
    pub_bytes = read_exact(store, prefix + "exp_publication.json", int(upload["exp_publication.json"]["generation"]), "publication")
    if sha(pub_bytes) != upload["exp_publication.json"]["sha256"]:
        fail("publication", "CHECKSUM_MISMATCH")
    pub = strict_object(pub_bytes, "publication")
    if pub.get("status") != "COMMITTED":
        fail("publication", "DENIED_OR_UNCOMMITTED", str(pub.get("status")))
    if (pub.get("marker") or {}).get("generation") != int(live["generation"]) or (pub.get("marker") or {}).get("sha256") != sha(marker_bytes):
        fail("publication", "MARKER_MISMATCH")
    summ_bytes = read_exact(store, prefix + "exp_summary.json", int(upload["exp_summary.json"]["generation"]), "summary")
    if sha(summ_bytes) != upload["exp_summary.json"]["sha256"] or strict_object(summ_bytes, "summary").get("status") != "PASS":
        fail("summary", "NOT_PASS")
    # 6. committed artifacts: exact object, generation, SHA-256, size
    arts = m.get("artifacts") or {}
    if not REQUIRED_ARTIFACTS <= set(arts) or not set(arts) <= REQUIRED_ARTIFACTS | OPTIONAL_ARTIFACTS:
        fail("artifacts", "SET")
    blobs = {}
    for name, a in sorted(arts.items()):
        if a.get("object") != prefix + "results/" + name:
            fail("artifacts", "DESTINATION", name)
        data = read_exact(store, a["object"], int(a["generation"]), "artifacts")
        if sha(data) != a.get("sha256") or len(data) != a.get("bytes"):
            fail("artifacts", "CHECKSUM_MISMATCH", name)
        blobs[name] = data
    # 7. inference receipt
    r = strict_object(blobs["exp_receipt.json"], "receipt")
    i = r.get("inference") or {}
    if r.get("status") != "EXP_INFERENCE_COMPLETED" or i.get("status") != "COMPLETED" or \
            (i.get("expected"), i.get("successful")) != (ctx.c["queries"], ctx.c["queries"]) or i.get("failed") not in ([], None):
        fail("receipt", "NOT_COMPLETED")
    if r.get("scope") != SCOPE or r.get("experiment") != "E041R" or r.get("mode") != ctx.c["mode"]:
        fail("receipt", "SCOPE")
    e = r.get("expect") or {}
    if (e.get("payload_sha256"), e.get("index_id"), e.get("pipeline_config_hash")) != (
            b["allowlist"]["child_payload_sha256"], ctx.c["child_index_id"], ctx.c["pipeline_config_hash"]):
        fail("receipt", "WRONG_BINDING")
    par = r.get("parent") or {}
    if par.get("state") != "RESTORED_VERIFIED" or (par.get("index") or {}).get("index_identity") != ctx.c["parent_index_identity"] \
            or par.get("approval_digest") != ctx.c["parent_payload_sha256"]:
        fail("receipt", "PARENT_IDENTITY")
    if (r.get("checkpoint") or {}).get("status") != "NOT_EXPORTED_BY_SCOPE":
        fail("receipt", "CHECKPOINT_EXPORTED")
    if (r.get("reranker_runtime") or {}).get("spec_sha256") != SPEC_SHA256:
        fail("receipt", "SPEC")
    # 8. rankings
    rows = check_rankings(blobs["rankings.jsonl"], dev_qids, chunk_doc)
    policy = {"read_objects": sorted(protected_reads(b) | input_objects | {binding_object}),
              "read_prefixes": sorted(protected_prefixes(b)),
              "write_objects": sorted({a["object"] for a in arts.values()} | {mobj, rec_obj} | {prefix + n for n in upload}),
              "pinned_generations": pinned_generations(b, input_gens, binding_object, int(binding_generation)),
              "run_principals_sha256": run_principals(ctx)}
    expected = {"project": ctx.c["project"], "region": ctx.c["region"], "bucket": ctx.bucket, "job": b["job"]["name"],
                "execution": execution, "task_index": "0", "task_attempt": "0", "run_id": run_id,
                "service_account": b["job"]["service_account"], "image": image, "template_sha256": template_sha,
                "binding": {"object": binding_object, "generation": int(binding_generation), "sha256": sha(envelope),
                            "payload_sha256": sha(canonical(b))},
                "marker": {"object": mobj, "generation": int(live["generation"]), "sha256": sha(marker_bytes),
                           "time_created": marker_t.isoformat()},
                "ledger": {"object": b["ledger"]["object"], "min_generation": int(b["ledger"]["min_generation"]),
                           "marker_generation": auth["ledger_generation"]},
                "chain": {"ids": [ctx.c["child_allowlist_id"], ctx.c["parent_allowlist_id"]], "epoch": ctx.c["approval_epoch"]},
                "binding_issued_at": window[0].isoformat(),
                "execution_start": started.isoformat(), "execution_completion": finished.isoformat(),
                **policy, "policy_sha256": AUDIT.policy_sha256(policy)}
    return rows, {"binding_payload_sha256": sha(canonical(b)),
                  "binding_object": {"object": binding_object, "generation": int(binding_generation), "sha256": sha(envelope)},
                  "marker": {"object": mobj, "generation": int(live["generation"]), "sha256": sha(marker_bytes),
                             "time_created": marker_t.isoformat()},
                  "rankings": {k: arts["rankings.jsonl"][k] for k in ("object", "generation", "sha256", "bytes")},
                  "execution": execution, "image": image, "template_sha256": template_sha,
                  "ledger_generation": auth["ledger_generation"], "audit_expected": expected}


def child_window(store, b: dict):
    """The child allowlist envelope at the exact generation the binding pins; its payload digest must be the binding's."""
    ce = (b.get("allowlist") or {}).get("child_envelope") or {}
    if not isinstance(ce.get("object"), str) or not integer(ce.get("generation")):
        fail("identity", "CHILD_ENVELOPE_PIN")
    data = read_exact(store, ce["object"], ce["generation"], "child_envelope")
    if sha(data) != ce.get("sha256"):
        fail("child_envelope", "CHECKSUM_MISMATCH")
    p = strict_object(data, "child_envelope").get("payload") or {}
    if sha(canonical(p)) != b["allowlist"]["child_payload_sha256"]:
        fail("child_envelope", "PAYLOAD_DIGEST")
    return datetime.fromisoformat(p["issued_at"]), datetime.fromisoformat(p["expires_at"])


def protected_reads(b: dict) -> set:
    """Every object the job may GET: the exact pins of the signed binding (nothing else)."""
    out = {b["trust"]["object"], b["ledger"]["object"], b["queries"]["object"], b["input_pins"]["object"]}
    out |= {b["allowlist"]["child_envelope"]["object"], b["allowlist"]["pipeline"]["object"]}
    if isinstance((b["allowlist"].get("parent_envelope") or {}).get("object"), str):
        out.add(b["allowlist"]["parent_envelope"]["object"])  # the chain verification reads the parent envelope
    for m in (b.get("models") or {}).values():
        out.add(m["manifest"]["object"])
        out |= {f["object"] for f in m["files"].values()}
    return out


def protected_prefixes(b: dict) -> set:
    """V4: no approvals/ prefix (exact objects only). The one bounded prefix is the parent checkpoint of the one
    historical execution the binding names (its record pins the files the restore reads)."""
    out = set()
    pc = b.get("parent_checkpoint") or {}
    if isinstance(pc.get("prefix"), str):
        out.add(pc["prefix"])
    return out


def input_pin_objects(store, b: dict, ctx) -> dict:
    """V4 (blocker 1): the input-pins document at the exact generation and SHA-256 the binding pins; every object it names
    (including the corpus inputs) is part of the exact read policy. Nothing else is inferred from a prefix."""
    ip = b.get("input_pins") or {}
    if not isinstance(ip.get("object"), str) or not integer(ip.get("generation")) or not isinstance(ip.get("sha256"), str):
        fail("identity", "INPUT_PINS_PIN")
    data = read_exact(store, ip["object"], ip["generation"], "input_pins")
    if sha(data) != ip["sha256"]:
        fail("input_pins", "CHECKSUM_MISMATCH")
    doc = strict_object(data, "input_pins")
    objs = doc.get("objects")
    if doc.get("schema") != "sl26-exp-input-pins-v1" or doc.get("experiment") != "E041R" or doc.get("mode") != ctx.c["mode"] or \
            not isinstance(objs, dict) or not objs:
        fail("input_pins", "FORMAT")
    out = {}
    for name, pin in objs.items():
        if not isinstance(pin, dict) or not isinstance(pin.get("object"), str) or not integer(pin.get("generation")) or \
                pin["generation"] <= 0 or not isinstance(pin.get("sha256"), str) or len(pin["sha256"]) != 64:
            fail("input_pins", "FORMAT", str(name))
        if pin["object"] in out and out[pin["object"]] != pin["generation"]:
            fail("input_pins", "FORMAT", "one object pinned at two generations")
        out[pin["object"]] = pin["generation"]
    return out


def pinned_generations(b: dict, input_gens: dict, binding_object: str, binding_generation: int) -> dict:
    """V5: every exact {object, generation} pin of the signed binding and of the pinned input-pins document, plus the
    binding object itself. The live revocation ledger carries no generation pin and is never included."""
    pins = {}

    def add(o, g):
        if o in pins and pins[o] != g:
            fail("identity", "PIN_CONFLICT", o)
        pins[o] = g

    def walk(v):
        if isinstance(v, dict):
            if isinstance(v.get("object"), str) and integer(v.get("generation")):
                add(v["object"], int(v["generation"]))
            for w in v.values():
                walk(w)
        elif isinstance(v, list):
            for w in v:
                walk(w)
    walk(b)
    for o, g in input_gens.items():
        add(o, int(g))
    add(binding_object, int(binding_generation))
    if b["ledger"]["object"] in pins:
        fail("identity", "LEDGER_PINNED", "the live ledger must not carry a generation pin")
    return pins


def run_principals(ctx) -> list:
    """V5: the pinned SHA-256 digests of the principals allowed to start the execution (RunJob). Official: from the
    protocol file (its bytes are the binding's protocol SHA-256). Synthetic: the synthetic world's constants."""
    v = None
    if ctx.mode == "official":
        try:
            v = (json.loads(ctx.protocol.decode("utf-8")).get("post_run_audit") or {}).get("run_principals_sha256")
        except (ValueError, UnicodeDecodeError, AttributeError):
            v = None
    else:
        v = ctx.c.get("run_principals_sha256")
    if not isinstance(v, list) or not all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in v):
        return []
    return sorted(set(v))


# ---------------------------------------------------------------- effective template (blocker 2)
_CPU_SUFFIX = {"": 1000, "m": 1}
_MEM_SUFFIX = {"": 1, "k": 10**3, "M": 10**6, "G": 10**9, "T": 10**12, "Ki": 2**10, "Mi": 2**20, "Gi": 2**30, "Ti": 2**40}


_QTY = re.compile(r"^([0-9]+(?:\.[0-9]+)?)(m|k|M|G|T|Ki|Mi|Gi|Ti)?$")


def _quantity(q, table):
    """Kubernetes/Cloud Run quantity string -> integer base units (CPU: millicores, memory: bytes); None if not exact
    (no bool/number/blank/exponent/negative/unknown suffix; fractional base units are refused)."""
    from decimal import Decimal
    m = _QTY.match(q) if isinstance(q, str) else None
    if not m or (m.group(2) or "") not in table:
        return None
    v = Decimal(m.group(1)) * table[m.group(2) or ""]
    return int(v) if v == v.to_integral_value() and v > 0 else None


def cpu_millicores(q):
    return _quantity(q, _CPU_SUFFIX)


def memory_bytes(q):
    return _quantity(q, _MEM_SUFFIX)


def _env_entries(container: dict):
    env = container.get("env") or []
    out = {}
    if not isinstance(env, list):
        return None
    for e in env:
        if not isinstance(e, dict) or set(e) - {"name", "value"} or e.get("name") in out or not isinstance(e.get("value"), str):
            return None
        out[e["name"]] = e["value"]
    return out


def effective_template(desc: dict, kind: str) -> dict:
    """Normalized effective template of a Cloud Run v1 Execution (kind 'execution') or Job (kind 'job') description, from
    the authoritative fields only. Unparseable parts are recorded as problems, never defaulted."""
    md = desc.get("metadata") or {}
    if kind == "execution":
        spec = desc.get("spec") or {}
        ann = md.get("annotations") or {}
        task_count, parallelism = spec.get("taskCount"), spec.get("parallelism")
        tspec = (spec.get("template") or {}).get("spec") or {}
    else:
        tmpl = (desc.get("spec") or {}).get("template") or {}
        ann = (tmpl.get("metadata") or {}).get("annotations") or {}
        task_count, parallelism = (tmpl.get("spec") or {}).get("taskCount"), (tmpl.get("spec") or {}).get("parallelism")
        tspec = ((tmpl.get("spec") or {}).get("template") or {}).get("spec") or {}
    problems = []
    containers = tspec.get("containers") or []
    c0 = containers[0] if isinstance(containers, list) and len(containers) == 1 and isinstance(containers[0], dict) else {}
    if len(containers) != 1:
        problems.append("TEMPLATE_CONTAINERS")
    if set(c0) - CONTAINER_KEYS or set(tspec) - TASK_SPEC_KEYS or tspec.get("volumes") or tspec.get("sandboxes"):
        problems.append("TEMPLATE_CONFIG")
    env = _env_entries(c0)
    if env is None:
        problems.append("TEMPLATE_ENV")
    res = c0.get("resources") or {}
    limits = res.get("limits") if isinstance(res, dict) else None
    if not isinstance(res, dict) or set(res) != {"limits"} or not isinstance(limits, dict) or set(limits) != {"cpu", "memory"}:
        problems.append("TEMPLATE_RESOURCES")
        limits = limits if isinstance(limits, dict) else {}
    try:
        net = json.loads(ann[ANNOTATION_NET]) if isinstance(ann.get(ANNOTATION_NET), str) else None
    except ValueError:
        net = None
    return {"image": c0.get("image"), "command": c0.get("command"), "args": c0.get("args"), "env": env,
            "cpu_millicores": cpu_millicores(limits.get("cpu")), "memory_bytes": memory_bytes(limits.get("memory")),
            "service_account": tspec.get("serviceAccountName"), "max_retries": tspec.get("maxRetries"),
            "timeout_seconds": tspec.get("timeoutSeconds"), "task_count": task_count, "parallelism": parallelism,
            "execution_environment": ann.get(ANNOTATION_ENV), "network_interfaces": net, "vpc_egress": ann.get(ANNOTATION_EGRESS),
            "forbidden_annotations": sorted(k for k in FORBIDDEN_ANNOTATIONS if k in ann), "problems": problems}


def expected_template(b: dict, locator: dict) -> dict:
    """The effective template a valid execution must have: the signed static template + exactly the three transport
    variables derived from the verified binding locator (object, generation, SHA-256 of the envelope bytes)."""
    j = b["job"]
    env = {**(j.get("unbound_env") or {}), **j["env"],
           TRANSPORT_ENV[0]: locator["object"], TRANSPORT_ENV[1]: str(int(locator["generation"])), TRANSPORT_ENV[2]: locator["sha256"]}
    return {"image": j["image"], "command": j.get("command"), "args": j.get("args"), "env": env,
            "cpu_millicores": cpu_millicores(j.get("cpu")), "memory_bytes": memory_bytes(j.get("memory")),
            "service_account": j["service_account"], "max_retries": j["max_retries"], "timeout_seconds": str(j["task_timeout_s"]),
            "task_count": j["task_count"], "parallelism": j["parallelism"], "execution_environment": j.get("execution_environment"),
            "network_interfaces": j.get("network_interfaces"), "vpc_egress": j.get("vpc_egress"), "forbidden_annotations": [],
            "problems": []}


def template_problems(got: dict, want: dict) -> list:
    """Ordered problem codes (empty = the effective template is exactly the expected one)."""
    out = list(got["problems"])
    if got["image"] != want["image"]:
        out.append("WRONG_IMAGE")
    if got["service_account"] != want["service_account"]:
        out.append("WRONG_SERVICE_ACCOUNT")
    if got["task_count"] != 1 or isinstance(got["task_count"], bool) or got["max_retries"] != 0 or isinstance(got["max_retries"], bool):
        out.append("NOT_SUCCEEDED")
    if got["parallelism"] != 1 or isinstance(got["parallelism"], bool) or isinstance(got["timeout_seconds"], bool) or \
            str(got["timeout_seconds"]) != want["timeout_seconds"]:
        out.append("TEMPLATE_LIMITS")
    env = got["env"] or {}
    if got["env"] is not None:
        if any(env.get(k) != want["env"][k] for k in TRANSPORT_ENV):
            out.append("TEMPLATE_BINDING_PIN")
        if got["command"] != want["command"] or got["args"] != want["args"] or \
                {k: v for k, v in env.items() if k not in TRANSPORT_ENV} != {k: v for k, v in want["env"].items() if k not in TRANSPORT_ENV}:
            out.append("TEMPLATE_CONFIG")
    elif got["command"] != want["command"] or got["args"] != want["args"]:
        out.append("TEMPLATE_CONFIG")
    if got["cpu_millicores"] is None or got["memory_bytes"] is None or want["cpu_millicores"] is None or \
            want["memory_bytes"] is None or (got["cpu_millicores"], got["memory_bytes"]) != (want["cpu_millicores"], want["memory_bytes"]):
        out.append("TEMPLATE_RESOURCES")
    if (got["execution_environment"], got["network_interfaces"], got["vpc_egress"]) != (
            want["execution_environment"], want["network_interfaces"], want["vpc_egress"]) or got["forbidden_annotations"]:
        out.append("TEMPLATE_NETWORK")
    return list(dict.fromkeys(out))


def _env_dict(container: dict):
    env = container.get("env") or []
    out = {}
    for e in env:
        if not isinstance(e, dict) or set(e) - {"name", "value"} or e.get("name") in out or not isinstance(e.get("value"), str):
            fail("execution", "TEMPLATE_ENV", "env entry shape/duplicate/secret reference")
        out[e["name"]] = e["value"]
    return out


def check_execution(ctx: Context, ex: dict, execution: str, b: dict, window, *, locator: dict):
    """Authoritative Cloud Run execution description against the signed binding (B-01) and, V4, against the whole
    effective template (signed static template + the three derived transport variables, normalized quantities)."""
    md = ex.get("metadata") or {}
    labels = md.get("labels") or {}
    spec = ex.get("spec") or {}
    st = ex.get("status") or {}
    tspec = (spec.get("template") or {}).get("spec") or {}
    containers = tspec.get("containers") or []
    j = b["job"]
    if md.get("name") != execution or labels.get("run.googleapis.com/job") != j["name"]:
        fail("execution", "WRONG_EXECUTION")
    if labels.get("cloud.googleapis.com/location") != j["region"]:  # the project is the describe call's own --project
        fail("execution", "WRONG_LOCATION")
    if len(containers) != 1:
        fail("execution", "TEMPLATE_CONTAINERS")
    c0 = containers[0]
    image = c0.get("image", "")
    if image != j["image"] or not image.endswith("@" + b["image"]["registry_digest"]):
        fail("execution", "WRONG_IMAGE")
    if tspec.get("serviceAccountName") != j["service_account"]:
        fail("execution", "WRONG_SERVICE_ACCOUNT")
    if spec.get("taskCount") != 1 or tspec.get("maxRetries") != 0:
        fail("execution", "NOT_SUCCEEDED", "taskCount/maxRetries")  # V2 code kept for these two
    if spec.get("parallelism") != 1 or isinstance(tspec.get("timeoutSeconds"), bool) or \
            str(tspec.get("timeoutSeconds")) != str(j["task_timeout_s"]):
        fail("execution", "TEMPLATE_LIMITS")
    unbound = j.get("unbound_env") or {}
    if not isinstance(unbound, dict) or set(unbound) & set(j["env"]):
        fail("identity", "JOB_IDENTITY", "unbound env overlaps the signed env")
    _env_dict(c0)  # shape/duplicate/secret reference (TEMPLATE_ENV) before the comparison
    got, want = effective_template(ex, "execution"), expected_template(b, locator)
    probs = template_problems(got, want)
    if probs:
        fail("execution", probs[0], ",".join(probs))
    completed = any(c.get("type") == "Completed" and c.get("status") == "True" for c in st.get("conditions") or [])
    if not completed or st.get("succeededCount") != 1 or st.get("failedCount") not in (None, 0) or \
            st.get("retriedCount") not in (None, 0) or st.get("cancelledCount") not in (None, 0):
        fail("execution", "NOT_SUCCEEDED")
    try:
        started = datetime.fromisoformat(st["startTime"].replace("Z", "+00:00"))
        finished = datetime.fromisoformat(st["completionTime"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, ValueError):
        fail("execution", "NOT_SUCCEEDED", "start/completion time")
    if not window[0] <= started < window[1]:
        fail("execution", "OUTSIDE_BINDING_WINDOW")
    template = {k: v for k, v in got.items() if k != "problems"}
    return started, finished, image, sha(canonical(template))


# ---------------------------------------------------------------- mandatory post-run audit (acceptance §5)
def audit_gate(ctx: Context, store, evidence: dict) -> dict:
    """Runs the pinned verifier on authoritative exports collected by this evaluator, then re-checks the receipt against
    the evaluator's own verified evidence. Anything but a bound PASS raises IntegrityFailure (no QREL)."""
    raw = store.audit_evidence(evidence["audit_expected"])
    if raw is None:
        fail("audit", "AUDIT_MISSING")
    rec = AUDIT.verify(raw, evidence["audit_expected"], verifier_sha256=ctx.audit_sha256, now=store.now())
    rec = store.audit_receipt_hook(rec)  # identity in official mode; selftest replays stale/foreign/altered receipts
    if not isinstance(rec, dict) or rec.get("schema") != AUDIT.RECEIPT_SCHEMA or rec.get("version") != AUDIT.VERSION or \
            rec.get("verifier_sha256") != ctx.audit_sha256:
        fail("audit", "AUDIT_VERIFIER_IDENTITY")
    x = evidence["audit_expected"]
    if not isinstance(rec.get("bound"), dict) or set(rec["bound"]) != set(AUDIT_BOUND) or \
            rec["bound"] != {k: x[k] for k in AUDIT_BOUND}:
        fail("audit", "AUDIT_NOT_BOUND", "receipt describes another execution, binding, marker or ledger")
    try:
        hashes = AUDIT.evidence_hashes(raw)
    except (KeyError, TypeError, AttributeError):
        hashes = None
    if hashes is not None and rec.get("evidence_sha256") != hashes:
        fail("audit", "EVIDENCE_HASH_MISMATCH")
    verdict = rec.get("verdict")
    if verdict != "PASS":
        fail("audit", {"FAIL": "AUDIT_FAIL", "INCOMPLETE": "AUDIT_INCOMPLETE", "PENDING_AUDIT": "PENDING_AUDIT"}.get(
            verdict, "AUDIT_VERDICT_UNKNOWN"), ",".join(rec.get("findings") or rec.get("incomplete") or rec.get("pending") or []))
    return rec


AUDIT_BOUND = AUDIT.BOUND


# ---------------------------------------------------------------- 8. ranking integrity (B-02)
def check_rankings(data: bytes, dev_qids: set, chunk_doc: dict) -> dict:
    raw = strict_jsonl(data, "rankings")
    qids = []
    for r in raw:  # QID integrity before any dictionary is built
        if not isinstance(r, dict) or not isinstance(r.get("qid"), str) or not r["qid"].strip():
            fail("rankings", "BLANK_QID")
        qids.append(r["qid"])
    if len(qids) != len(set(qids)):
        fail("rankings", "DUPLICATE_QID")
    if set(qids) - dev_qids:
        fail("rankings", "UNEXPECTED_QID")
    if dev_qids - set(qids):
        fail("rankings", "MISSING_QID")
    rows = {}
    for r in raw:
        check_row(r, chunk_doc)
        rows[r["qid"]] = r
    return rows


def _latency(x, where, rerank_present):
    if not isinstance(x, dict) or set(x) != LATENCY_KEYS:
        fail("rankings", "SCHEMA", where)
    if x["contract"] != MEASURE_CONTRACT or not all(v is None or (num(v) and v >= 0) for k, v in x.items() if k != "contract"):
        fail("rankings", "SCHEMA", where + " values")
    if rerank_present != (x["rerank"] is not None):
        fail("rankings", "SCHEMA", where + " rerank stage")


def check_row(r: dict, chunk_doc: dict) -> None:
    q = r.get("qid")
    if set(r) != ROW_KEYS:
        fail("rankings", "SCHEMA", f"{q} row keys")
    if r["status"] != "OK" or r["retrieval_mode"] != "dense":
        fail("rankings", "ROW_STATUS", q)
    if not integer(r["union_chunk_depth"]) or r["union_chunk_depth"] != DEPTH or not integer(r["query_tokens_before_truncation"]):
        fail("rankings", "SCHEMA", f"{q} scalars")
    _latency(r["latency_ms"], f"{q} latency", True)
    _latency(r["control_latency_ms"], f"{q} control latency", False)
    c = r["chunk_top50"]
    if not isinstance(c, list) or len(c) != DEPTH:
        fail("rankings", "CONTROL_DEPTH", q)
    for x in c:
        if not isinstance(x, dict) or set(x) != CONTROL_KEYS or not isinstance(x["chunk_id"], str) or \
                not isinstance(x["document_id"], str) or not isinstance(x["cosine"], float) or not num(x["cosine"]):
            fail("rankings", "SCHEMA", f"{q} control entry")
    ids = [x["chunk_id"] for x in c]
    if len(set(ids)) != DEPTH:
        fail("rankings", "DUPLICATE_CANDIDATE", f"{q} control")
    for x in c:
        if x["chunk_id"] not in chunk_doc:
            fail("rankings", "CANDIDATE_NOT_IN_INDEX", q)
        if x["document_id"] != chunk_doc[x["chunk_id"]]:
            fail("rankings", "WRONG_DOCUMENT_MAPPING", q)
    for a, b in zip(c, c[1:]):  # dense order: cosine non-increasing, equal cosine -> chunk_id ascending (SQL tie policy)
        if a["cosine"] < b["cosine"] or (a["cosine"] == b["cosine"] and a["chunk_id"] >= b["chunk_id"]):
            fail("rankings", "CONTROL_ORDER", q)
    if not isinstance(r["chunk_top10"], list) or canonical(r["chunk_top10"]) != canonical(c[:FINAL]):
        fail("rankings", "CONTROL_TOP10", q)  # V3: type-sensitive (True != 1, 1 != 1.0, extra/missing fields)
    rr = r["rerank"]
    if not isinstance(rr, dict) or set(rr) != RERANK_KEYS:
        fail("rankings", "SCHEMA", f"{q} rerank keys")
    if rr["spec_sha256"] != SPEC_SHA256 or not integer(rr["pairs"]) or rr["pairs"] != DEPTH or \
            rr["membership_sha256"] != membership_digest(ids):
        fail("rankings", "RERANK_BINDING", q)
    t = rr["chunk_top50"]
    if not isinstance(t, list) or len(t) != DEPTH:
        fail("rankings", "TREATMENT_DEPTH", q)
    for x in t:
        if not isinstance(x, dict) or set(x) != TREAT_KEYS or not isinstance(x["chunk_id"], str) or \
                not isinstance(x["document_id"], str):
            fail("rankings", "SCHEMA", f"{q} treatment entry")
        if not isinstance(x["rerank_score"], float) or not num(x["rerank_score"]):
            fail("rankings", "NON_FINITE_SCORE", q)
        if not integer(x["dense_rank"]) or not 1 <= x["dense_rank"] <= DEPTH:
            fail("rankings", "SCHEMA", f"{q} dense rank")
    tids = [x["chunk_id"] for x in t]
    if len(set(tids)) != DEPTH:
        fail("rankings", "DUPLICATE_CANDIDATE", f"{q} treatment")
    if set(tids) != set(ids):
        fail("rankings", "CANDIDATE_SUBSTITUTION", q)
    pos = {cid: i + 1 for i, cid in enumerate(ids)}
    for x in t:
        if x["dense_rank"] != pos[x["chunk_id"]]:
            fail("rankings", "DENSE_RANK", q)
        if x["document_id"] != chunk_doc[x["chunk_id"]]:
            fail("rankings", "WRONG_DOCUMENT_MAPPING", f"{q} treatment")
    for a, b in zip(t, t[1:]):  # treatment order: (-raw score, dense rank) strictly increasing
        if (-a["rerank_score"], a["dense_rank"]) >= (-b["rerank_score"], b["dense_rank"]):
            fail("rankings", "TREATMENT_ORDER", q)
    if not isinstance(rr["chunk_top10"], list) or canonical(rr["chunk_top10"]) != canonical(t[:FINAL]):
        fail("rankings", "TREATMENT_TOP10", q)  # V3: type-sensitive canonical comparison with the top-50 prefix
    if not integer(rr["ties"]) or rr["ties"] != DEPTH - len({x["rerank_score"] for x in t}):
        fail("rankings", "TIES", q)
    if not integer(rr["pairs_truncated"]) or not 0 <= rr["pairs_truncated"] <= DEPTH:
        fail("rankings", "SCHEMA", f"{q} truncation")
    tm = rr["timing"]
    if not isinstance(tm, dict) or set(tm) != TIMING_KEYS or not all(num(v) and v >= 0 for v in tm.values()) or \
            not integer(tm["batches"]) or tm["batches"] != math.ceil(DEPTH / BATCH):
        fail("rankings", "SCHEMA", f"{q} timing")


# ---------------------------------------------------------------- scientific evaluation (unchanged design; B-03 denominator)
def classify(effect, ci):
    lo, hi = ci
    if effect > 0 and lo > 0:
        return "EVIDENCE_OF_IMPROVEMENT_ON_DEV"
    if effect < 0 and hi < 0:
        return "EVIDENCE_OF_DEGRADATION_ON_DEV"
    if effect > 0:
        return "INCONCLUSIVE_IMPROVEMENT"
    return "BENEFIT_NOT_ESTABLISHED"


def docs(items):
    return [c["document_id"] for c in items]


def per_query(rows, grades, dev_qids):
    missing = sorted(dev_qids - set(grades))
    if missing:
        fail("qrel", "QID_MISSING", str(len(missing)))
    return {q: {"control": evaluate(docs(rows[q]["chunk_top50"]), grades[q]),
                "treatment": evaluate(docs(rows[q]["rerank"]["chunk_top50"]), grades[q])} for q in sorted(dev_qids)}


def compare(per, n_expected):
    """B-03: exactly n_expected paired observations for the primary endpoint; no silent drop, no imputation. A secondary N/A
    is allowed only under the preregistered policy (both arms None for the same QID: no positive judgment), and is reported
    with its QIDs, reason and denominator. Non-finite values and one-sided N/A are integrity failures."""
    if len(per) != n_expected:
        fail("denominator", "UNEXPECTED_DENOMINATOR", str(len(per)))
    res = {}
    for s in SERIES:
        res[s] = {}
        for m in METRICS:
            t_all = [(q, per[q]["treatment"][s]["metrics"][m], per[q]["control"][s]["metrics"][m]) for q in sorted(per)]
            na = []
            for q, t, c in t_all:
                if (t is None) != (c is None):
                    fail("denominator", "ONE_SIDED_NA", f"{s}/{m}")
                if t is None:
                    na.append(q)
                elif not (num(t) and num(c)):
                    fail("denominator", "NON_FINITE_METRIC", f"{s}/{m}")
            if (s, m) == PRIMARY and na:
                fail("denominator", "PRIMARY_NA", str(len(na)))
            pairs = [(t, c) for q, t, c in t_all if t is not None]
            if len(pairs) + len(na) != n_expected:
                fail("denominator", "UNEXPECTED_DENOMINATOR", f"{s}/{m}")
            if not pairs:
                res[s][m] = {"n": 0, "na_qids": na, "na_reason": NA_REASON}
                continue
            t, c = [a for a, _ in pairs], [b for _, b in pairs]
            p = paired(t, c)
            res[s][m] = {"n": len(pairs), "na_qids": na, "na_reason": NA_REASON if na else None, "control": sum(c) / len(c),
                         "treatment": sum(t) / len(t), **p, "classification": classify(p["absolute"], p["paired_bootstrap_95"])}
    prim = res[PRIMARY[0]][PRIMARY[1]]
    if prim["n"] != n_expected:
        fail("denominator", "PRIMARY_DENOMINATOR", str(prim["n"]))
    return res


def diagnostics(per, rows, grades):
    out = {}
    for branch in ("control", "treatment"):
        a = [per[q][branch]["docs_from_top10_chunks"] for q in per]
        b = [per[q][branch]["unique_docs_from_top50_chunks"] for q in per]
        out[branch] = {"duplicate_share_top10": sum(x["duplicate_rate"] for x in a) / len(a),
                       "unique_document_depth_top10": sum(x["unique_depth"] for x in a) / len(a),
                       "unjudged_share_top10_chunks": sum(x["unjudged_chunks"] for x in a) / sum(x["chunk_count"] for x in a),
                       "unique_document_depth_top50": sum(x["unique_depth"] for x in b) / len(b)}
    cov = []
    for q in per:
        pos = {d for d, g in grades[q].items() if g > 0}
        if pos:
            cov.append(len(pos & set(docs(rows[q]["chunk_top50"]))) / len(pos))
    out["candidate_coverage_at_50"] = {"mean": sum(cov) / len(cov) if cov else None, "n": len(cov),
                                       "identical_between_branches": True,
                                       "reason": "same 50 chunk IDs in both branches (checked in the integrity gate)"}
    return out


def subsets(e004m, e004q, grades):
    s15, s11 = [], []
    for q in sorted(e004m):
        g = grades[q]
        pos = {d for d, v in g.items() if v > 0}
        if not pos:
            continue
        rm = evaluate(docs(e004m[q]["chunk_top50"]), g)["docs_from_top10_chunks"]["metrics"]["doc_recall_at_5"]
        rq = evaluate(docs(e004q[q]["chunk_top50"]), g)["docs_from_top10_chunks"]["metrics"]["doc_recall_at_5"]
        if rm < 1 and rq < 1:
            s15.append(q)
            if pos <= set(docs(e004m[q]["chunk_top50"])):
                s11.append(q)
    return {"stage_a_15": s15, "ranking_failure_11": s11}


def subset_report(per, sets):
    out = {}
    for name, qids in sets.items():
        d = [per[q]["treatment"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"]
             - per[q]["control"]["docs_from_top10_chunks"]["metrics"]["doc_ndcg_linear_at_10"] for q in qids]
        r5 = [(per[q]["control"]["docs_from_top10_chunks"]["metrics"]["doc_recall_at_5"],
               per[q]["treatment"]["docs_from_top10_chunks"]["metrics"]["doc_recall_at_5"]) for q in qids]
        out[name] = {"n": len(qids), "expected_n": EXPECTED_SUBSETS[name], "n_matches_stage_a": len(qids) == EXPECTED_SUBSETS[name],
                     "mean_ndcg10_delta_series_a": sum(d) / len(d) if d else None,
                     "improved": sum(x > 1e-14 for x in d), "declined": sum(x < -1e-14 for x in d),
                     "full_recall5_rescued": sum(c < 1 <= t for c, t in r5), "full_recall5_lost": sum(t < 1 <= c for c, t in r5),
                     "role": "descriptive diagnostic only; not a tuning split; not confirmatory"}
    return out


def replication(rows, e004m):
    same_set = exact = 0
    worst = 0.0
    for q, r in rows.items():
        a, b = r["chunk_top50"], e004m[q]["chunk_top50"]
        same_set += {x["chunk_id"] for x in a} == {x["chunk_id"] for x in b}
        exact += [x["chunk_id"] for x in a] == [x["chunk_id"] for x in b]
        hist = {x["chunk_id"]: x["cosine"] for x in b}
        worst = max([worst] + [abs(x["cosine"] - hist[x["chunk_id"]]) for x in a if x["chunk_id"] in hist])
    n = len(rows)
    return {"top50_same_set_share": same_set / n, "top50_exact_order_share": exact / n, "max_abs_cosine_delta": worst,
            "within_near_tie_tolerance": worst <= NEAR_TIE,
            "role": "historical replication (descriptive), separate from the paired within-execution comparison"}


def historical(rel, digest):
    p = PH / rel
    data = p.read_bytes()
    if sha(data) != digest:
        fail("historical", "PIN", rel)
    out = {}
    for line in data.decode("utf-8").splitlines():
        if line.strip():
            r = strict_json(line.encode(), "historical")
            if r["qid"] in out:
                fail("historical", "DUPLICATE_QID", rel)
            out[r["qid"]] = r
    return out


def run(ctx: Context, store, *, qrel_loader, history_loader, **kw) -> dict:
    """The whole evaluation. QREL (qrel_loader) is called only after a COMPLETE integrity gate."""
    report = {"version": VERSION, "mode": ctx.mode, "spec_sha256": SPEC_SHA256, "evaluator_sha256": ctx.evaluator_sha256}
    try:
        rows, evidence = verify_publication(ctx, store, **kw)
    except IntegrityFailure as e:
        report.update(status="INTEGRITY_FAILURE", boundary=e.boundary, code=e.code, detail=e.detail, qrel_loaded=False,
                      scientific_outcome="NOT_EVALUATED_INTEGRITY_FAILURE")
        return report
    try:
        receipt = audit_gate(ctx, store, evidence)
    except IntegrityFailure as e:
        report.update(status="INTEGRITY_FAILURE", boundary=e.boundary, code=e.code, detail=e.detail, qrel_loaded=False,
                      scientific_outcome="NOT_EVALUATED_AUDIT_" + ("PENDING" if e.code == "PENDING_AUDIT" else "NOT_PASSED"))
        return report
    report["integrity"] = {"status": "COMPLETE", **{k: v for k, v in evidence.items() if k != "audit_expected"}}
    report["post_run_audit"] = receipt
    grades = qrel_loader()
    report["qrel_loaded"] = True
    try:
        dev = set(rows)
        per = per_query(rows, grades, dev)
        cmp_ = compare(per, ctx.c["queries"])
    except IntegrityFailure as e:
        report.update(status="EVALUATION_INTEGRITY_FAILURE", boundary=e.boundary, code=e.code, detail=e.detail,
                      scientific_outcome="NOT_EVALUATED_INTEGRITY_FAILURE")
        return report
    e004m, e004q = history_loader()
    report.update({
        "status": "EVALUATED",
        "primary": {"series": PRIMARY[0], "metric": PRIMARY[1], **cmp_[PRIMARY[0]][PRIMARY[1]]},
        "scientific_outcome": cmp_[PRIMARY[0]][PRIMARY[1]]["classification"],
        "secondary": cmp_, "diagnostics": diagnostics(per, rows, grades),
        "subsets": subset_report(per, subsets(e004m, e004q, grades)),
        "historical_replication": replication(rows, e004m),
        "notes": ["Dev only (73); exploratory; no Validation/Test; no Best Fixed selection",
                  "secondary classifications are descriptive; only the primary endpoint carries the decision rule"]})
    return report


# ---------------------------------------------------------------- official store (read-only gcloud)
AUDIT_LIMIT = 50000  # a result of exactly this many entries is treated as truncated (INCOMPLETE)
MAX_COLLECTOR_WAIT_S = 45 * 60  # longer waits are not slept: the audit is PENDING and is collected again later


class GcloudStore:
    """Read-only: object metadata/bytes at exact generations, the execution description, and the authoritative audit
    exports. Authenticated by the operator's gcloud credentials; nothing is written."""

    def __init__(self, bucket: str, project: str, region: str) -> None:
        self.bucket, self.project, self.region = bucket, project, region

    def _run(self, args, binary=False):
        r = subprocess.run(["gcloud", *args, "--project", self.project], capture_output=True, timeout=300)
        return r.stdout if r.returncode == 0 else None

    def describe(self, obj):
        out = self._run(["storage", "objects", "describe", f"gs://{self.bucket}/{obj}", "--raw", "--format=json"])
        if out is None:
            return None
        d = json.loads(out)
        return {"generation": int(d["generation"]), "size": int(d["size"]), "time_created": d.get("timeCreated")}

    def read(self, obj, generation):
        return self._run(["storage", "cat", f"gs://{self.bucket}/{obj}#{int(generation)}"], binary=True)

    def execution(self, name):
        out = self._run(["run", "jobs", "executions", "describe", name, "--region", self.region, "--format=json"])
        return None if out is None else json.loads(out)

    def now(self):
        return datetime.now(UTC)

    def audit_receipt_hook(self, rec):
        return rec

    def _logs(self, flt):
        """One export; gcloud pages internally. COMPLETE only for exit 0, a JSON list and fewer entries than the limit."""
        out = self._run(["logging", "read", flt, f"--limit={AUDIT_LIMIT}", "--order=asc", "--format=json"])
        if out is None:
            return None, {"status": "COLLECTOR_FAILED", "truncated": None, "pages_failed": 1}
        try:
            n = len(json.loads(out))
        except ValueError:
            return None, {"status": "COLLECTOR_UNPARSEABLE", "truncated": None, "pages_failed": 1}
        return out, {"status": "COMPLETE" if n < AUDIT_LIMIT else "LIMIT_REACHED", "truncated": n >= AUDIT_LIMIT,
                     "pages_failed": 0, "entries": n, "limit": AUDIT_LIMIT}

    def _timed(self, fn):
        s = datetime.now(UTC)
        out = fn()
        return out, s, datetime.now(UTC)

    def audit_evidence(self, x):
        """V5 authoritative exports (read-only). Order: (1) complete version listing (noncurrent included) of every pinned
        object and of the live ledger, after the observation period; (2) wait until one ingestion grace period after both
        the observation end and the listing; (3) Data Access (the sanctioned bucket, any principal, OR the job's service
        account, any bucket) over [start - 5 min, max(completion, marker, listing) + 5 min] and Admin Activity from
        min(binding issue, start - 10 min). Every export records its own query start/completion, requested window, status,
        entry count and SHA-256. None (AUDIT_MISSING) if anything cannot be read; an early query is PENDING_AUDIT."""
        from datetime import timedelta
        iso = lambda s: datetime.fromisoformat(s)  # noqa: E731
        obs_end = max(iso(x["execution_completion"]), iso(x["marker"]["time_created"]))
        if datetime.now(UTC) < obs_end:
            return None
        ov = {}
        ov_s = datetime.now(UTC)
        for o in sorted(x["pinned_generations"]):
            out = self._run(["storage", "ls", "-a", "--json", f"gs://{self.bucket}/{o}"])
            if out is None:
                return None
            ov[o] = out
        ov_f = datetime.now(UTC)
        lv, lv_s, lv_f = self._timed(lambda: self._run(["storage", "ls", "-a", "--json", f"gs://{self.bucket}/{x['ledger']['object']}"]))
        if lv is None:
            return None
        wait = (max(obs_end, ov_f) + AUDIT.INGESTION_GRACE - datetime.now(UTC)).total_seconds()
        if 0 < wait <= MAX_COLLECTOR_WAIT_S:
            time.sleep(wait + 5)
        floor_s = lambda d: d.astimezone(UTC).replace(microsecond=0)  # noqa: E731
        lo = floor_s(iso(x["execution_start"]) - timedelta(minutes=5))
        hi = floor_s(max(obs_end, ov_f) + timedelta(minutes=5)) + timedelta(seconds=1)
        alo = floor_s(min(iso(x["binding_issued_at"]), iso(x["execution_start"]) - timedelta(minutes=10)))
        z = lambda d: d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        win = {"data_access": {"start": lo.isoformat(), "end": hi.isoformat()},
               "admin_activity": {"start": alo.isoformat(), "end": hi.isoformat()}}
        (da, da_c), da_s, da_f = self._timed(lambda: self._logs(
            f'logName="projects/{self.project}/logs/cloudaudit.googleapis.com%2Fdata_access" '
            f'AND (resource.labels.bucket_name="{self.bucket}" OR '
            f'protoPayload.authenticationInfo.principalEmail="{x["service_account"]}") '
            f'AND timestamp>="{z(lo)}" AND timestamp<="{z(hi)}"'))
        (aa, aa_c), aa_s, aa_f = self._timed(lambda: self._logs(
            f'logName="projects/{self.project}/logs/cloudaudit.googleapis.com%2Factivity" '
            f'AND timestamp>="{z(alo)}" AND timestamp<="{z(hi)}"'))
        if da is None or aa is None:
            return None
        content = {}
        for v in json.loads(lv):
            g = str((v.get("metadata", v))["generation"])
            content[g] = self.read(x["ledger"]["object"], int(g))  # None if not readable -> INCOMPLETE when it matters
        da_c.update(scope=AUDIT.DATA_ACCESS_SCOPE, started_utc=da_s.isoformat(), completed_utc=da_f.isoformat(),
                    sha256=sha(da), requested_window=win["data_access"])
        aa_c.update(started_utc=aa_s.isoformat(), completed_utc=aa_f.isoformat(), sha256=sha(aa),
                    requested_window=win["admin_activity"])
        return {"schema": AUDIT.EVIDENCE_SCHEMA, "data_access": da, "admin_activity": aa, "ledger_versions": lv,
                "ledger_content": content, "object_versions": ov,
                "collector": {"data_access": da_c, "admin_activity": aa_c,
                              "ledger": {"status": "COMPLETE", "truncated": False, "pages_failed": 0,
                                         "started_utc": lv_s.isoformat(), "completed_utc": lv_f.isoformat(), "sha256": sha(lv)},
                              "object_versions": {"status": "COMPLETE", "truncated": False, "pages_failed": 0,
                                                  "started_utc": ov_s.isoformat(), "completed_utc": ov_f.isoformat(),
                                                  "sha256": {o: sha(b) for o, b in sorted(ov.items())}}},
                "window": win, "collected_utc": datetime.now(UTC).isoformat()}


def official_main(a) -> int:
    me = sha(Path(__file__).read_bytes())
    if a.bucket != OFFICIAL["bucket"]:  # before any read: only the sanctioned bucket
        print(json.dumps({"status": "INTEGRITY_FAILURE", "boundary": "identity", "code": "BUCKET"}))
        return 2
    ctx = Context("official", OFFICIAL, me, bucket=a.bucket, protocol=a.protocol.read_bytes())
    store = GcloudStore(a.bucket, OFFICIAL["project"], OFFICIAL["region"])
    tb = store.read(OFFICIAL["trust_object"], OFFICIAL["trust_generation"])  # exact generation, never the latest
    if tb is None or sha(tb) != OFFICIAL["trust_sha256"]:
        print(json.dumps({"status": "INTEGRITY_FAILURE", "boundary": "trust", "code": "TRUST_PIN"}))
        return 2
    td = strict_object(tb, "trust")
    if td.get("schema") != "sl26-trust-anchor-v1":
        print(json.dumps({"status": "INTEGRITY_FAILURE", "boundary": "trust", "code": "TRUST_FORMAT"}))
        return 2
    trust = dict(k.split("=", 1) for k in td["keys"])

    def qrels():
        sys.path.insert(0, str(PH / "gcp_stage_a_20261209" / "scripts"))
        import evaluate_exp_gcp as G  # frozen QREL path of Stage A (offline only)
        return G.qrels()[0]
    rep = run(ctx, store, qrel_loader=qrels, history_loader=lambda: (historical(*E004M_RANKINGS), historical(*E004Q_RANKINGS)),
              binding_object=a.binding_object, binding_generation=int(a.binding_generation), trust=trust, run_id=a.run_id,
              execution=a.execution, projection=a.projection.read_bytes(), membership=a.membership.read_bytes())
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "e041r_evaluation_v5.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps({"status": rep["status"], "outcome": rep.get("scientific_outcome"), "code": rep.get("code")}))
    return exit_code(rep)


def exit_code(rep: dict) -> int:
    """0 only for a scientific evaluation; every integrity failure exits 2 (usage errors exit 2 through argparse)."""
    return 0 if rep.get("status") == "EVALUATED" else 2


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("selftest")
    st.add_argument("--out", type=Path)
    of = sub.add_parser("official")
    for k in ("--bucket", "--binding-object", "--binding-generation", "--run-id", "--execution"):
        of.add_argument(k, required=True)
    for k in ("--projection", "--membership", "--protocol", "--out"):
        of.add_argument(k, type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "selftest":
        import evaluate_e041r_v5_selftest as T
        return T.selftest(sys.modules[__name__], a.out)
    return official_main(a)


if __name__ == "__main__":
    sys.exit(main())

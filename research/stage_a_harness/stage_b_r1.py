"""Stage B-R1 minimal gates (owner decision 12/12/2026 after the focused re-audit, findings RA-01/RA-02/RA-03/RA-04).

Scope chosen by the owner: E004M BGE-M3 as the only reference, exactly the official root checkpoint ``vpzbb``, one parent
level, dense top-50 candidates, cross-encoder reranking with a no-reranker control, the 105-document sanitized Extended
corpus and the 73 Extended Development questions. This module holds only the enforceable rules of that scope; it grants
nothing by itself (the owner-signed approval and the job configuration still decide).

* Route (RA-01): a B-R1 job runs only the driver ``exp`` route. The standalone restore routes (``exprestore``,
  ``restore``, ``e000restore``) and every other driver mode are refused for a B-R1 experiment ID and whenever the runtime
  configuration declares the B-R1 scope. The historical Stage A restore code stays for Stage A checkpoints only.
* Root-only parent (RA-02): the parent must be exactly a pinned, verified root checkpoint. Root status is proven by the
  pinned record (SHA-256, object, generation), an explicit ``"parent": null`` in that record and a parent experiment
  that is a fresh build; a missing field is never read as "root". The approval chain may be at most one level deep.
* Destination allowlist (RA-04): every runtime write of a B-R1 job goes under its own evidence prefix; B-R1 publishes no
  database checkpoint, so its outputs can never become a parent. Operator uploads use a separate exact list.
* Label-free runtime queries (RA-03): the runtime object is mandatory-strict (qid + question only), its SHA-256 and qid
  set are constants of the reviewed image; there is no fallback to the Stage A object with groups.
* Rerank boundary (RA-01): every reranking operation passes the live freshness gate first.

No document text, query text, key or signature is ever logged; denial codes are stable strings.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

SCOPE = "sl26-stage-b-r1-v1"
SCOPE_ENV = "RUNTIME_SCOPE"
# Proposed experiment ID for the paired B-R1 execution (control = dense top-50 of E004M, treatment = the same 50
# candidates reranked). Its signed constants are added to exp_config only after the owner freezes the configuration; until
# then exp_config has no such experiment and the image cannot run it (fail closed).
EXPERIMENTS = frozenset({"E041R"})
DRIVER_ROUTES = frozenset({"exp"})
MAX_PARENT_DEPTH = 1
ROOT_PARENT = "E004M"

# Verified lineage of the only root a B-R1 child may reuse: E004M@GCP official run vpzbb (fresh build: exp_config E004M has
# parent None; the stored record carries "parent": null; Stage A audit and doc 06 of the re-audit). Pinned like the D-4C
# legacy policy, which it also requires because this record predates document_integrity.
ROOT_CHECKPOINTS: dict[str, dict] = {
    "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3": {
        "experiment": "E004M", "execution": "sl-research-b2-vpzbb",
        "prefix": "db-state/exp/e004m/20261211T034106Z-sl-research-b2-vpzbb/",
        "checkpoint_generation": 1796960805140783,
        "approval_digest": "f3f1c14714ad476b7aff08a2afe58bdcb57ec87d60ddf930c8eaa77386d26288",
        "allowlist_id": "sl26-gcp-wave2-e004m-extended-v1-gcpresearch",
        "index_id": "sl26-gcp-wave2-e004m-extended-v1",
        "index_identity": "14c140b25e857f9b5487146c20309f58743642b7a425142b7d55d9963c1d565e",
        "legacy_policy": "sl26-legacy-checkpoint-v1",
    },
}

# RA-03: the label-free Development projection (73 qid/question rows, canonical JSONL). Values from
# stage_b_r1_gate_closure_20261212/03_RA03_LABEL_FREE_INPUT_MANIFEST.json; the object is uploaded only after owner
# authorization, under this exact name.
DEV_QUERIES = {
    "object": "queries/stage-b-r1/dev73-labelfree-v1.jsonl",
    "count": 73,
    "sha256": "da58a633b011af24c4e0aeea28ebdc70a0cac41703744c2bb6a56b731cd24c8c",
    "qids_sha256": "f62ab0e95385dae4f24c411dd2499bf44d109b954b974bad32c36efd164d86f3",
}

RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
# Operator-side uploads for B-R1 (inputs prepared locally; uploaded only after owner authorization). Exact objects only.
OPERATOR_DESTINATIONS = frozenset({
    DEV_QUERIES["object"],
    "approvals/stage-b-r1/e041r.signed.json",
    "approvals/stage-b-r1/pipeline.json",
    "approvals/stage-b-r1/pins/e041r-input-pins.json",
})


class ScopeDenied(Exception):
    """A B-R1 rule refused the action; ``code`` is stable and content-free."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


# ---------------------------------------------------------------- scope and route (RA-01)
def declared_scope(env: Mapping[str, str] | None = None) -> str | None:
    value = (os.environ if env is None else env).get(SCOPE_ENV) or None
    if value not in (None, SCOPE):
        raise ScopeDenied("DENY_SCOPE_UNKNOWN", "runtime scope")
    return value


def in_scope(eid: str | None, env: Mapping[str, str] | None = None) -> bool:
    return declared_scope(env) == SCOPE or eid in EXPERIMENTS


def assert_route(route: str, eid: str | None, env: Mapping[str, str] | None = None) -> bool:
    """Raise unless ``route`` may run. Returns True when the B-R1 scope applies."""
    scoped = in_scope(eid, env)
    if not scoped:
        return False
    if route not in DRIVER_ROUTES:
        raise ScopeDenied("DENY_ROUTE_EXCLUDED", route)
    if eid not in EXPERIMENTS:
        raise ScopeDenied("DENY_SCOPE_EXPERIMENT", "experiment outside the B-R1 scope")
    return True


# ---------------------------------------------------------------- root-only parent (RA-02)
def check_root_record(record_sha256: str, rec: dict, *, legacy_policy: str | None,
                      roots: Mapping[str, dict] | None = None) -> dict:
    """The parent checkpoint record is exactly a pinned root with explicit, verified lineage."""
    roots = ROOT_CHECKPOINTS if roots is None else roots
    root = roots.get(record_sha256)
    if root is None:
        raise ScopeDenied("DENY_PARENT_NOT_APPROVED_ROOT", "checkpoint record not pinned as a root")
    if "parent" not in rec:
        raise ScopeDenied("DENY_LINEAGE_UNKNOWN", "record has no parent field")
    if rec["parent"] is not None:
        raise ScopeDenied("DENY_PARENT_NOT_ROOT", "the parent has an ancestor")
    if (rec.get("experiment"), rec.get("approval_digest"), rec.get("allowlist_id"), (rec.get("index") or {}).get("index_id")) != (
            root["experiment"], root["approval_digest"], root["allowlist_id"], root["index_id"]):
        raise ScopeDenied("DENY_PARENT_SUBSTITUTION", "record identity")
    if root.get("index_identity") and (rec.get("index") or {}).get("index_identity") != root["index_identity"]:
        raise ScopeDenied("DENY_PARENT_SUBSTITUTION", "index identity")
    if root.get("legacy_policy") and legacy_policy != root["legacy_policy"]:
        raise ScopeDenied("DENY_COMPATIBILITY_POLICY_MISSING", "root requires its exact compatibility policy")
    return {"status": "ROOT_VERIFIED", "experiment": root["experiment"], "execution": root["execution"],
            "record_sha256": record_sha256}


def check_root_parent(record_pin: dict, rec: dict, *, parent_spec: dict, legacy_policy: str | None,
                      roots: Mapping[str, dict] | None = None) -> dict:
    """Pre-download form: also the exact object, generation and the expected parent constants."""
    roots = ROOT_CHECKPOINTS if roots is None else roots
    out = check_root_record(record_pin["sha256"], rec, legacy_policy=legacy_policy, roots=roots)
    root = roots[record_pin["sha256"]]
    if record_pin["object"] != root["prefix"] + "checkpoint.json" or int(record_pin["generation"]) != int(root["checkpoint_generation"]):
        raise ScopeDenied("DENY_PARENT_SUBSTITUTION", "checkpoint object/generation")
    if (parent_spec.get("payload_sha256"), parent_spec.get("allowlist_id"), parent_spec.get("index_id")) != (
            root["approval_digest"], root["allowlist_id"], root["index_id"]):
        raise ScopeDenied("DENY_PARENT_SUBSTITUTION", "parent approval constants")
    if parent_spec.get("checkpoint_json_sha256") not in (None, record_pin["sha256"]):
        raise ScopeDenied("DENY_PARENT_SUBSTITUTION", "parent checkpoint pin")
    return out


def check_chain_depth(node, roots: Mapping[str, dict] | None = None) -> int:
    """The approval chain is the child alone or the child plus one approved root (no grandparent)."""
    roots = ROOT_CHECKPOINTS if roots is None else roots
    chain = list(node.chain())
    depth = chain[-1][0]
    if depth > MAX_PARENT_DEPTH:
        raise ScopeDenied("DENY_PARENT_NOT_ROOT", f"chain depth {depth}")
    if depth == 1 and chain[1][1].payload_sha256 not in {r["approval_digest"] for r in roots.values()}:
        raise ScopeDenied("DENY_PARENT_NOT_APPROVED_ROOT", "parent approval")
    return depth


# ---------------------------------------------------------------- destinations (RA-04)
def runtime_destinations(eid: str, run_id: str, *, scoped: bool) -> tuple[str, ...]:
    """Prefixes a runtime job may create objects under. B-R1: evidence only (no checkpoint, so no reusable parent)."""
    if not RUN_ID_RE.match(run_id or ""):
        raise ScopeDenied("DENY_DESTINATION", "run id")
    evidence = f"evidence/exp/{eid.lower()}/{run_id}/"
    return (evidence,) if scoped else (evidence, f"db-state/exp/{eid.lower()}/{run_id}/")


def check_destination(name: str, prefixes: Sequence[str] = (), exact: frozenset[str] = frozenset()) -> str:
    """Exact object or a strict child of an approved prefix; no traversal, no empty segment."""
    parts = name.split("/")
    if not name or name.startswith("/") or any(p in ("", ".", "..") for p in parts) or "\\" in name:
        raise ScopeDenied("DENY_DESTINATION", "object name")
    if name in exact or any(name.startswith(p) and len(name) > len(p) for p in prefixes):
        return name
    raise ScopeDenied("DENY_DESTINATION", "outside the approved destinations")


class GuardedBucket:
    """Write side of a bucket: ``blob(name)`` only for approved destinations (checked before any write)."""

    def __init__(self, bucket, prefixes: Sequence[str] = (), exact: frozenset[str] = frozenset()) -> None:
        self._bucket, self.prefixes, self.exact = bucket, tuple(prefixes), frozenset(exact)
        self.writes: list[str] = []

    def blob(self, name: str):
        check_destination(name, self.prefixes, self.exact)
        self.writes.append(name)
        return self._bucket.blob(name)


# ---------------------------------------------------------------- label-free runtime queries (RA-03)
def qids_digest(qids: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(sorted(qids)).encode("utf-8")).hexdigest()


def load_dev_queries(path: Path, spec: Mapping | None = None) -> list[dict]:
    """Mandatory strict load for B-R1: no fallback, digest and qid set from the reviewed image."""
    import runtime_inputs
    spec = DEV_QUERIES if spec is None else spec
    return runtime_inputs.load_runtime_queries_strict(path, expected_count=int(spec["count"]), expected_sha256=spec["sha256"],
                                                      expected_qids_sha256=spec["qids_sha256"])


# ---------------------------------------------------------------- rerank boundary (RA-01)
def guarded_rerank(check: Callable[[str], object], candidates: Sequence[tuple[str, float]],
                   score: Callable[[list[str]], Sequence[float]], *, max_candidates: int = 50) -> list[tuple[str, float]]:
    """Rerank one query's candidates. ``check`` (the live freshness gate) runs before the model sees any candidate; a
    denial raises before scoring. Ties keep the dense order. Returns [(chunk_id, rerank_score)]."""
    check("rerank")
    ids = [cid for cid, _ in candidates]
    if not ids or len(ids) > max_candidates or len(set(ids)) != len(ids):
        raise ScopeDenied("DENY_RERANK_INPUT", "candidate list")
    scores = [float(s) for s in score(ids)]
    if len(scores) != len(ids):
        raise ScopeDenied("DENY_RERANK_INPUT", "score count")
    order = sorted(range(len(ids)), key=lambda i: (-scores[i], i))
    return [(ids[i], scores[i]) for i in order]


def describe() -> dict:
    """Content-free description of the enforced scope (evidence)."""
    return {"scope": SCOPE, "experiments": sorted(EXPERIMENTS), "driver_routes": sorted(DRIVER_ROUTES),
            "max_parent_depth": MAX_PARENT_DEPTH, "root_checkpoints": sorted(ROOT_CHECKPOINTS),
            "dev_queries": dict(DEV_QUERIES), "operator_destinations": sorted(OPERATOR_DESTINATIONS),
            "module_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


if __name__ == "__main__":
    print(json.dumps(describe(), indent=1, sort_keys=True))

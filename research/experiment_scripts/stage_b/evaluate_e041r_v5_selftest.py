"""Synthetic selftest of SL26-E041R-EVAL-V5 (residual gate closure, 15/12). Keeps EVERY V4 case (same mutation, same
expected boundary/code). The synthetic authoritative evidence has the audit-V3 shape: per-export query start/completion,
requested window and SHA-256, complete version listings of the pinned objects, and a pinned RunJob principal digest. Adds
the residual cases: exact pinned generation (explicit / corroborated / live ledger), authoritative RunJob service, method,
principal and overrides, and the per-export collection-start watermark (v5_*).

V4 text: Synthetic selftest of SL26-E041R-EVAL-V4 (three-blocker closure). Keeps EVERY V3 case (same mutation intent, same
expected boundary/code; the audit-evidence mutations are expressed on the V2 evidence shape) and adds the blocker-1 audit
cases (coverage watermark, collector completeness, exact positive controls, exact object policy, all-bucket SA scope,
ledger chronology) and the blocker-2 effective-template cases (three derived transport variables, normalized
CPU/memory, execution environment, VPC network interface, egress, overrides). Every integrity case must stop before the
QREL loader (sentinel); the positive worlds must still be EVALUATED.

V3 text: Synthetic selftest of SL26-E041R-EVAL-V3: an in-memory authoritative store (object generations with server
timeCreated), a synthetic-* signing key, a synthetic Dev projection, membership, rankings, receipts, an execution
description, a child allowlist envelope and synthetic authoritative audit exports. No QREL, Gold, corpus or real ranking is
read.

Keeps EVERY case of the V2 selftest (same mutation, same expected boundary/code) and adds the delta-review corrections:
full execution identity, marker job/task/attempt/bucket/ledger/payload/server time, CLI bucket, protocol bytes, audit
verifier pin, child/parent/binding windows, exact top-10 types, and the mandatory post-run audit (missing, FAIL,
INCOMPLETE, PENDING, stale/foreign/altered receipts, ledger ordering/rollback/revocation). Every integrity-gate case must
fail at its boundary and the QREL loader must never be called.

World.build(...) publishes NO audit evidence unless audit=... is given: the audit is an independent post-run step, not part
of the run's own publication (this keeps the delta-review mutations byte-identical)."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def cj(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def z(d):
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class MemStore:
    def __init__(self, now):
        self.o, self.ex, self._g, self.times = {}, {}, 1_000_000, {}
        self.t, self._now = now, now  # server time of the next put
        self.audit = None
        self.audit_receipt_hook = lambda rec: rec

    def put(self, name, data):
        self._g += 1
        self.o.setdefault(name, {})[self._g] = data
        self.times[self._g] = self.t
        return self._g

    def describe(self, name):
        v = self.o.get(name)
        if not v:
            return None
        g = max(v)
        tc = self.times.get(g)
        return {"generation": g, "size": len(v[g]), "time_created": z(tc) if tc else None}

    def read(self, name, generation):
        return self.o.get(name, {}).get(int(generation))

    def execution(self, name):
        return copy.deepcopy(self.ex.get(name))

    def now(self):
        return self._now

    def audit_evidence(self, x):
        return copy.deepcopy(self.audit)


LAT = ("policy_pre", "preprocess", "encode", "dense", "lexical", "fusion", "rerank", "authorize", "policy_post",
       "search_legs", "total")


def latency(rerank):
    out = {k: (None if k in ("lexical", "fusion") or (k == "rerank" and not rerank) else 1.0) for k in LAT}
    out["contract"] = "SL26-MEASURE-V1"
    return out


def make_row(E, qid, ids, doc_of, scores):
    c = [{"chunk_id": cid, "document_id": doc_of[cid], "cosine": 0.9 - i * 1e-3} for i, cid in enumerate(ids)]
    order = sorted(range(50), key=lambda i: (-scores[i], i))
    t = [{"chunk_id": ids[i], "rerank_score": float(scores[i]), "dense_rank": i + 1, "document_id": doc_of[ids[i]]} for i in order]
    return {"qid": qid, "status": "OK", "retrieval_mode": "dense", "chunk_top50": c, "chunk_top10": c[:10],
            "union_chunk_depth": 50, "latency_ms": latency(True), "control_latency_ms": latency(False),
            "query_tokens_before_truncation": 12,
            "rerank": {"spec_sha256": E.SPEC_SHA256, "chunk_top50": t, "chunk_top10": t[:10],
                       "membership_sha256": E.membership_digest(ids), "pairs": 50, "pairs_truncated": 0,
                       "ties": 50 - len(set(scores)),
                       "timing": {"tokenize_ms": 1.0, "inference_ms": 2.0, "sort_ms": 0.1, "authorize_ms": 0.1, "batches": 13,
                                  "hydrate_ms": 0.5, "diagnostic_ms": 0.2}}}


SA = "syn-research-job@syn-project.iam.example"
OPERATOR = "operator@example"
LEDGER = "syn/revocations/ledger.json"
BUCKET = "syn-bucket"


def log(t, principal, method, resource, service="storage.googleapis.com", status=None, response_name=None, lag=2):
    p = {"authenticationInfo": {"principalEmail": principal}, "methodName": method, "resourceName": resource,
         "serviceName": service, "status": status or {}}
    if response_name is not None:
        p["response"] = {"metadata": {"name": response_name}}
    return {"timestamp": z(t), "receiveTimestamp": z(t + timedelta(seconds=lag)), "logName": "syn", "protoPayload": p}


EX_NAME = "syn-e041r-x1"
INPUT_PINS = "approvals/stage-b-r1/pins/e041r-input-pins.json"
CORPUS = ("corpus/syn/chunks-000.jsonl", "corpus/syn/inventory.json")
NET = [{"network": "syn-vpc", "subnetwork": "syn-subnet", "tags": ["syn"]}]


def obj(name):
    return f"projects/_/buckets/{BUCKET}/objects/{name}"


def ledger_bytes(entries):
    return cj({"schema": "sl26-revocation-ledger-v1", "entries": [{"kind": k, "value": v} for k, v in entries]})


class World:
    """One complete synthetic E041R publication. ``build`` applies optional mutators at each layer, then publishes."""

    def __init__(self, E, evaluator_sha):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        self.E = E
        self.key = Ed25519PrivateKey.generate()
        pub = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.other = Ed25519PrivateKey.generate()
        opub = self.other.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.trust = {"synthetic-owner": b64(pub), "synthetic-other": b64(opub)}
        rng = random.Random(1103)
        self.doc_of = {f"syn-c{i:03d}": f"SYN-D{i // 2:03d}" for i in range(140)}
        self.qids = [f"SYN-{n:02d}" for n in range(73)]
        proj = b"".join(cj({"qid": q, "question": f"synthetic question {q}?"}) + b"\n" for q in self.qids)
        mem = cj({"schema": "sl26-e041r-membership-v1", "index_identity": "s" * 64, "chunks": self.doc_of})
        self.projection, self.membership = proj, mem
        self.now = datetime.now(UTC).replace(microsecond=0)
        self.c = dict(E.OFFICIAL, owner_key_id="synthetic-owner", owner_fingerprint=hashlib.sha256(pub).hexdigest(),
                      dev_raw_sha256=E.sha(proj), dev_qids_sha256=E.qids_digest(self.qids), dev_object="queries/syn/dev.jsonl",
                      membership_sha256=E.sha(mem), membership_chunks=len(self.doc_of), parent_index_identity="s" * 64,
                      project="syn-project", mode="synthetic", trust_object="syn/trust.json", trust_generation=5,
                      trust_sha256="5" * 64, bucket=BUCKET, region="syn-region", job="syn-job", service_account=SA,
                      ledger_object=LEDGER, approval_epoch=8, network_interfaces=NET,
                      run_principals_sha256=[hashlib.sha256(OPERATOR.encode()).hexdigest()],
                      parent_issued_at=(self.now - timedelta(days=4)).isoformat(),
                      parent_expires_at=(self.now + timedelta(days=4)).isoformat(),
                      protocol_bytes=b"SYNTHETIC PROTOCOL SL26-E041R-PROTOCOL-V1\n")
        self.evaluator_sha = evaluator_sha
        self.grades, self.ids = {}, {}
        for q in self.qids:  # the relevant document sits deep in the dense order; the reranker lifts it
            while True:  # the relevant document appears only deep in the dense order (not in the first 30)
                ids = rng.sample(sorted(self.doc_of), 50)
                rel = self.doc_of[ids[30]]
                if all(self.doc_of[x] != rel for x in ids[:30]):
                    break
            self.grades[q] = {rel: 3, self.doc_of[ids[0]]: 0}
            self.ids[q] = ids

    def arm(self, q, kind="improve"):
        """(dense order, raw scores). improve: relevant deep in dense, lifted; degrade: relevant first in dense, pushed last."""
        ids, rel = list(self.ids[q]), next(d for d, g in self.grades[q].items() if g > 0)
        if kind == "same":
            return ids, [float(50 - i) for i in range(50)]
        if kind == "degrade":
            ids.insert(0, ids.pop(30))
            return ids, [float(-i) if self.doc_of[c] != rel else -1000.0 for i, c in enumerate(ids)]
        return ids, [100.0 if self.doc_of[c] == rel else float(50 - i) for i, c in enumerate(ids)]

    def build(self, *, kind="improve", rows=None, raw=None, receipt=None, marker=None, publication=None, execution=None,
              binding=None, store_ops=None, sign_with=None, key_id="synthetic-owner", summary_status="PASS", child=None,
              audit=None, audit_receipt=None, input_pins=None):
        E, c, now = self.E, self.c, self.now
        start, marker_t, done = now - timedelta(hours=2), now - timedelta(hours=1), now - timedelta(minutes=55)
        st = MemStore(start - timedelta(hours=1))
        run_id, ex_name = "20261220T000000Z-syn-e041r-x1", "syn-e041r-x1"
        prefix = f"evidence/exp/e041r/{run_id}/"
        ch = {"schema": "sl26-allowlist-v1", "allowlist_id": c["child_allowlist_id"], "approval_epoch": 8,
              "issued_at": (now - timedelta(days=1)).isoformat(), "expires_at": (now + timedelta(days=1)).isoformat()}
        if child:
            child(ch)
        child_env = cj({"schema": "sl26-signed-allowlist-v1", "payload": ch, "signature": {"alg": "Ed25519", "key_id": "synthetic-owner", "value": "x"}})
        cg = st.put("approvals/stage-b-r1/e041r.signed.json", child_env)
        pg = st.put("approvals/stage-b-r1/pipeline.json", b"{}")
        pins_doc = cj({"schema": "sl26-exp-input-pins-v1", "experiment": "E041R", "mode": "synthetic", "objects": {
            "approval.signed.json": {"object": "approvals/stage-b-r1/e041r.signed.json", "generation": cg, "sha256": E.sha(child_env)},
            "pipeline.json": {"object": "approvals/stage-b-r1/pipeline.json", "generation": pg, "sha256": E.sha(b"{}")},
            "queries.jsonl": {"object": c["dev_object"], "generation": 1, "sha256": c["dev_raw_sha256"]},
            **{o.rsplit("/", 1)[-1]: {"object": o, "generation": 77 + i, "sha256": f"{i + 1}" * 64} for i, o in enumerate(CORPUS)}}})
        if input_pins:
            pins_doc = input_pins(pins_doc) or pins_doc
        ig = st.put(INPUT_PINS, pins_doc)
        env_vars = {"EXP_ID": "E041R", "EXP_MODE": "synthetic", "BUCKET": c["bucket"], "REVOCATION_OBJECT": LEDGER,
                    "TASK_TIMEOUT_S": "4800", "TASK_SAFETY_S": "60"}
        image = "syn/registry/img@sha256:" + "a" * 64
        b = {"schema": E.BINDING_SCHEMA, "binding_id": "syn-binding", "experiment": "E041R", "mode": "synthetic",
             "issued_at": (now - timedelta(days=1)).isoformat(), "expires_at": (now + timedelta(days=1)).isoformat(),
             "source": {}, "image": {"registry_digest": "sha256:" + "a" * 64}, "harness_sha256": {},
             "allowlist": {"child_payload_sha256": E.sha(E.canonical(ch)), "parent_payload_sha256": c["parent_payload_sha256"],
                           "spec_sha256": E.SPEC_SHA256, "pipeline_config_hash": c["pipeline_config_hash"],
                           "child_allowlist_id": c["child_allowlist_id"], "parent_allowlist_id": c["parent_allowlist_id"],
                           "child_index_id": c["child_index_id"],
                           "child_envelope": {"object": "approvals/stage-b-r1/e041r.signed.json", "generation": cg,
                                              "sha256": E.sha(child_env)},
                           "pipeline": {"object": "approvals/stage-b-r1/pipeline.json", "generation": pg, "sha256": E.sha(b"{}")}},
             "queries": {"object": c["dev_object"], "generation": 1, "sha256": c["dev_raw_sha256"],
                         "qids_sha256": c["dev_qids_sha256"], "count": 73},
             "parent_checkpoint": {"index_id": c["parent_index_id"], "index_identity": c["parent_index_identity"],
                                   "prefix": "db-state/exp/e004m/syn/"},
             "input_pins": {"object": INPUT_PINS, "generation": ig, "sha256": E.sha(pins_doc)},
             "trust": {"object": c["trust_object"], "generation": c["trust_generation"], "sha256": c["trust_sha256"]},
             "ledger": {"object": LEDGER, "min_generation": 0},
             "models": {"syn/model": {"manifest": {"object": "models/syn/model/r/MANIFEST.json"},
                                      "files": {"w": {"object": "models/syn/model/r/w"}}}},
             "job": {"project": c["project"], "region": c["region"], "name": "syn-job", "service_account": SA, "task_count": 1,
                     "parallelism": 1, "max_retries": 0, "task_timeout_s": 4800, "command": None, "args": ["exp"],
                     "image": image, "env": env_vars, "unbound_env": {"PROFILE": "synthetic-cpu"},
                     "cpu": "8", "memory": "16Gi", "execution_environment": "gen2", "network_interfaces": NET,
                     "vpc_egress": "all-traffic"},
             "output": {"evidence_prefix": "evidence/exp/e041r/{run_id}/"},
             "evaluator": {"version": E.VERSION, "sha256": self.evaluator_sha,
                           "audit_verifier": {"version": E.AUDIT.VERSION, "sha256": E.audit_verifier_sha256()}},
             "protocol": {"id": E.PROTOCOL_ID, "sha256": E.sha(c["protocol_bytes"])},
             "membership": {"sha256": c["membership_sha256"]}, "publication_schema": E.MARKER_SCHEMA}
        if binding:
            binding(b)
        key = sign_with or self.key
        env = cj({"schema": E.ENVELOPE_SCHEMA, "payload": b,
                  "signature": {"alg": "Ed25519", "key_id": key_id, "value": b64(key.sign(E.canonical(b)))}})
        bg = st.put("approvals/stage-b-r1/e041r-binding.signed.json", env)
        st.t = marker_t - timedelta(minutes=5)
        rws = [make_row(E, q, *self.arm(q, kind)[:1], self.doc_of, self.arm(q, kind)[1]) for q in self.qids]
        if rows:
            rws = rows(rws) or rws
        rank = b"".join(cj(r) + b"\n" for r in rws)
        if raw:
            rank = raw(rank)
        rec = {"status": "EXP_INFERENCE_COMPLETED", "experiment": "E041R", "mode": "synthetic", "scope": E.SCOPE,
               "inference": {"status": "COMPLETED", "expected": 73, "successful": 73, "failed": []},
               "expect": {"payload_sha256": b["allowlist"]["child_payload_sha256"], "index_id": c["child_index_id"],
                          "pipeline_config_hash": c["pipeline_config_hash"]},
               "parent": {"state": "RESTORED_VERIFIED", "approval_digest": c["parent_payload_sha256"],
                          "index": {"index_identity": c["parent_index_identity"]}},
               "checkpoint": {"status": "NOT_EXPORTED_BY_SCOPE"}, "reranker_runtime": {"spec_sha256": E.SPEC_SHA256}}
        rec_bytes = cj(rec)
        if receipt:
            rec_bytes = receipt(rec) or cj(rec)
        arts = {}
        for name, data in (("rankings.jsonl", rank), ("exp_receipt.json", rec_bytes), ("query_vectors.jsonl", b'{"q":1}\n')):
            o = prefix + "results/" + name
            arts[name] = {"object": o, "generation": st.put(o, data), "sha256": E.sha(data), "bytes": len(data)}
        m = {"schema": E.MARKER_SCHEMA, "experiment": "E041R", "mode": "synthetic", "outcome": "COMMITTED", "project": c["project"],
             "bucket": c["bucket"], "job": "syn-job", "execution": ex_name, "task_index": "0", "task_attempt": "0", "run_id": run_id,
             "deployment_binding": {"object": "approvals/stage-b-r1/e041r-binding.signed.json", "generation": bg,
                                    "sha256": E.sha(env), "payload_sha256": E.sha(E.canonical(b)), "binding_id": b["binding_id"]},
             "approval_chain": [c["child_allowlist_id"], c["parent_allowlist_id"]], "spec_sha256": E.SPEC_SHA256,
             "inference": {"status": "COMPLETED", "expected": 73, "successful": 73}, "artifacts": arts,
             "authority": {"ledger_object": LEDGER, "ledger_generation": 42, "trust_generation": "5",
                           "checked_utc": (marker_t - timedelta(seconds=2)).isoformat()}}
        mb = cj(m)
        if marker:
            res = marker(m)
            mb = None if res == "MISSING" else (res or cj(m))
        st.t = marker_t
        mg = st.put(prefix + "results/PUBLICATION_COMMIT.json", mb) if mb is not None else None
        st.t = marker_t + timedelta(seconds=20)
        pub = {"status": "COMMITTED", "marker": {"generation": mg, "sha256": E.sha(mb) if mb is not None else None}}
        pb = cj(pub)
        if publication:
            pb = publication(pub) or cj(pub)
        sb = cj({"status": summary_status})
        up = {}
        for name, data in (("exp_publication.json", pb), ("exp_summary.json", sb)):
            up[name] = {"generation": st.put(prefix + name, data), "sha256": E.sha(data)}
        st.put(prefix + "UPLOAD_RECEIPT.json", cj(up))
        transport = {"DEPLOYMENT_BINDING_OBJECT": "approvals/stage-b-r1/e041r-binding.signed.json",
                     "DEPLOYMENT_BINDING_GENERATION": str(bg), "DEPLOYMENT_BINDING_SHA256": E.sha(env)}
        ex = {"metadata": {"name": ex_name, "namespace": "123456", "labels": {"run.googleapis.com/job": "syn-job",
                                                                             "cloud.googleapis.com/location": c["region"]},
                           "annotations": {"run.googleapis.com/execution-environment": "gen2",
                                           "run.googleapis.com/network-interfaces": json.dumps(NET),
                                           "run.googleapis.com/vpc-access-egress": "all-traffic",
                                           "run.googleapis.com/client-name": "synthetic"}},
              "spec": {"taskCount": 1, "parallelism": 1,
                       "template": {"spec": {"maxRetries": 0, "timeoutSeconds": "4800", "serviceAccountName": SA,
                                             "containers": [{"image": image, "args": ["exp"],
                                                             "env": [{"name": k, "value": v} for k, v in
                                                                     {**env_vars, "PROFILE": "synthetic-cpu", **transport}.items()],
                                                             "resources": {"limits": {"cpu": "8", "memory": "16Gi"}}}]}}},
              "status": {"conditions": [{"type": "Completed", "status": "True"}], "succeededCount": 1,
                         "startTime": z(start), "completionTime": z(done)}}
        if execution:
            execution(ex)
        st.ex[ex_name] = ex
        st._now = now  # store_ops below still write at an in-execution server time (the harder rewrite case)
        if audit is not None:
            ev = self.audit_evidence(start, marker_t, done, prefix, bg, run_id,
                                     pins=self.pin_versions(st, b, pins_doc, bg, start))
            if callable(audit):
                audit(ev)
            st.audit = {k: (cj(v) if k in ("data_access", "admin_activity", "ledger_versions") else v) for k, v in ev.items()}
            for k in ("data_access", "admin_activity"):
                if isinstance((st.audit.get("collector") or {}).get(k), dict) and isinstance(ev.get(k), list):
                    st.audit["collector"][k]["entries"] = len(ev[k])
            if isinstance(ev.get("object_versions"), dict):
                st.audit["object_versions"] = {o: (v if isinstance(v, bytes) else cj(v)) for o, v in ev["object_versions"].items()}
            col = st.audit.get("collector")
            if isinstance(col, dict):  # V5: the collector's digests name the exported bytes ("AUTO" = computed here)
                for k, src_k in (("data_access", "data_access"), ("admin_activity", "admin_activity"), ("ledger", "ledger_versions")):
                    if isinstance(col.get(k), dict) and col[k].get("sha256") == "AUTO" and isinstance(st.audit.get(src_k), bytes):
                        col[k]["sha256"] = E.sha(st.audit[src_k])
                ovc = col.get("object_versions")
                if isinstance(ovc, dict) and ovc.get("sha256") == "AUTO" and isinstance(st.audit.get("object_versions"), dict):
                    ovc["sha256"] = {o: E.sha(v) for o, v in sorted(st.audit["object_versions"].items())}
            if callable(audit) and getattr(audit, "after", None):
                audit.after(st.audit)
        if audit_receipt:
            st.audit_receipt_hook = audit_receipt
        if store_ops:
            store_ops(st, prefix, arts)
        st.t = now
        return st, dict(binding_object="approvals/stage-b-r1/e041r-binding.signed.json", binding_generation=bg, trust=self.trust,
                        run_id=run_id, execution=ex_name, projection=self.projection, membership=self.membership)

    def pin_versions(self, st, b, pins_doc, bg, start):
        """V5: the complete version listing of every pinned object (one generation each, created before the start)."""
        pins = {}

        def walk(v):
            if isinstance(v, dict):
                if isinstance(v.get("object"), str) and isinstance(v.get("generation"), int) and not isinstance(v["generation"], bool):
                    pins[v["object"]] = v["generation"]
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        walk(b)
        try:
            walk(json.loads(pins_doc))
        except (ValueError, TypeError):
            pass
        pins["approvals/stage-b-r1/e041r-binding.signed.json"] = bg
        pins.pop(LEDGER, None)
        return {o: [{"metadata": {"generation": str(g), "timeCreated": z(st.times.get(g) or start - timedelta(hours=1))}}]
                for o, g in sorted(pins.items())}

    def audit_evidence(self, start, marker_t, done, prefix, bg, run_id, pins=None):
        """Authoritative-export shaped evidence of a clean execution (lists are JSON-encoded by build)."""
        s = start + timedelta(seconds=30)
        da = [log(s, SA, "storage.objects.get", obj("approvals/stage-b-r1/e041r-binding.signed.json")),
              log(s, SA, "storage.objects.get", obj(INPUT_PINS)),
              log(s, SA, "storage.objects.get", obj("approvals/stage-b-r1/pipeline.json")),
              *[log(s, SA, "storage.objects.get", obj(o)) for o in CORPUS],
              log(s, SA, "storage.objects.get", obj("syn/trust.json")),
              log(s, SA, "storage.objects.get", obj(LEDGER)),
              log(s, SA, "storage.objects.get", obj("approvals/stage-b-r1/e041r.signed.json")),
              log(s, SA, "storage.objects.get", obj("queries/syn/dev.jsonl")),
              log(s, SA, "storage.objects.get", obj("models/syn/model/r/w")),
              log(s, SA, "storage.objects.get", obj("db-state/exp/e004m/syn/checkpoint.json")),
              log(s, SA, "storage.objects.list", f"projects/_/buckets/{BUCKET}"),
              log(marker_t - timedelta(minutes=5), SA, "storage.objects.create", obj(prefix + "results/rankings.jsonl")),
              log(marker_t, SA, "storage.objects.create", obj(prefix + "results/PUBLICATION_COMMIT.json")),
              log(marker_t - timedelta(minutes=5), SA, "storage.objects.get", obj(prefix + "results/rankings.jsonl")),
              log(marker_t - timedelta(minutes=4), SA, "storage.objects.create", obj(prefix + "results/exp_receipt.json")),
              log(marker_t - timedelta(minutes=3), SA, "storage.objects.create", obj(prefix + "results/query_vectors.jsonl")),
              log(marker_t + timedelta(seconds=20), SA, "storage.objects.create", obj(prefix + "exp_publication.json")),
              log(marker_t + timedelta(seconds=21), SA, "storage.objects.create", obj(prefix + "exp_summary.json")),
              log(marker_t + timedelta(seconds=22), SA, "storage.objects.create", obj(prefix + "UPLOAD_RECEIPT.json"))]
        aa = [log(start - timedelta(seconds=30), "operator@example", "google.cloud.run.v1.Jobs.RunJob",
                  "namespaces/syn-project/jobs/syn-job", "run.googleapis.com", response_name=EX_NAME)]
        issued = self.now - timedelta(days=1)
        listed = done + timedelta(minutes=5)  # version listings after the observation end (max(done, marker))
        q_s, q_f = self.now - timedelta(minutes=10), self.now - timedelta(minutes=9)  # >= max(obs end, listing) + grace
        win = {"data_access": {"start": (start - timedelta(minutes=5)).isoformat(), "end": listed.isoformat()},
               "admin_activity": {"start": min(issued, start - timedelta(minutes=10)).isoformat(),
                                  "end": (done + timedelta(minutes=5)).isoformat()}}
        return {"schema": "sl26-e041r-post-run-audit-evidence-v3", "data_access": da, "admin_activity": aa,
                "ledger_versions": [{"metadata": {"generation": "42", "timeCreated": z(start - timedelta(days=1))}}],
                "ledger_content": {"42": ledger_bytes([])}, "object_versions": pins or {},
                "collector": {"data_access": {"status": "COMPLETE", "truncated": False, "pages_failed": 0, "entries": 0,
                                              "limit": 50000, "scope": "bucket_or_principal_all_buckets",
                                              "started_utc": q_s.isoformat(), "completed_utc": q_f.isoformat(),
                                              "sha256": "AUTO", "requested_window": win["data_access"]},
                              "admin_activity": {"status": "COMPLETE", "truncated": False, "pages_failed": 0, "entries": 0,
                                                 "limit": 50000, "started_utc": q_s.isoformat(),
                                                 "completed_utc": q_f.isoformat(), "sha256": "AUTO",
                                                 "requested_window": win["admin_activity"]},
                              "ledger": {"status": "COMPLETE", "truncated": False, "pages_failed": 0,
                                         "started_utc": listed.isoformat(), "completed_utc": listed.isoformat(), "sha256": "AUTO"},
                              "object_versions": {"status": "COMPLETE", "truncated": False, "pages_failed": 0,
                                                  "started_utc": (listed - timedelta(seconds=1)).isoformat(),
                                                  "completed_utc": listed.isoformat(), "sha256": "AUTO"}},
                "window": win, "collected_utc": self.now.isoformat()}


def add_version(ev, gen, t, entries):
    ev["ledger_versions"].append({"metadata": {"generation": str(gen), "timeCreated": z(t)}})
    ev["ledger_content"][str(gen)] = ledger_bytes(entries) if entries is not None else None
    ev["data_access"].append(log(t, "owner@example", "storage.objects.create", obj(LEDGER)))


def selftest(E, out=None):
    me = E.sha(Path(E.__file__).read_bytes())
    w = World(E, me)
    ctx = E.Context("synthetic", w.c, me)
    results = []

    def evaluate(case, expect_status, boundary=None, code=None, grades=None, qrel_expected=False, ctx_=None, **build):
        build.setdefault("audit", True)  # V3: a clean authoritative audit export unless the case says otherwise
        st, kw = w.build(**build)
        calls = []

        def qrel():
            calls.append(1)
            return grades if grades is not None else w.grades
        hist = lambda: ({q: {"chunk_top50": r["chunk_top50"]} for q, r in rows_for_hist(st, kw).items()},) * 2  # noqa: E731
        rep = E.run(ctx_ or ctx, st, qrel_loader=qrel, history_loader=hist, **kw)
        ok = rep["status"] == expect_status and (boundary is None or rep.get("boundary") == boundary) and \
            (code is None or rep.get("code") == code) and (bool(calls) == qrel_expected) and \
            (rep["status"] == "EVALUATED" or "primary" not in rep) and (E.exit_code(rep) == (0 if expect_status == "EVALUATED" else 2))
        results.append({"case": case, "status": rep["status"], "boundary": rep.get("boundary"), "code": rep.get("code"),
                        "qrel_loader_called": bool(calls), "outcome": rep.get("scientific_outcome"),
                        "primary_n": (rep.get("primary") or {}).get("n"), "exit_code": E.exit_code(rep), "pass": ok})
        return rep

    def rows_for_hist(st, kw):
        prefix = f"evidence/exp/e041r/{kw['run_id']}/results/rankings.jsonl"
        data = st.read(prefix, st.describe(prefix)["generation"])
        return {json.loads(line)["qid"]: json.loads(line) for line in data.decode().splitlines()}

    def first(f):
        def m(rows):
            f(rows[0])
            return rows
        return m

    # ---------------------------------------------------------------- positives (73 paired observations)
    rep = evaluate("positive_improvement", "EVALUATED", qrel_expected=True)
    assert rep["scientific_outcome"] == "EVIDENCE_OF_IMPROVEMENT_ON_DEV" and rep["primary"]["n"] == 73, rep.get("primary")
    assert rep["secondary"]["unique_docs_from_top50_chunks"]["doc_ndcg_linear_at_10"]["n"] == 73
    rep = evaluate("positive_degradation", "EVALUATED", qrel_expected=True, kind="degrade")
    assert rep["scientific_outcome"] == "EVIDENCE_OF_DEGRADATION_ON_DEV", rep["scientific_outcome"]
    rep = evaluate("positive_identical_branches", "EVALUATED", qrel_expected=True, kind="same")
    assert rep["scientific_outcome"] == "BENEFIT_NOT_ESTABLISHED"

    F = "INTEGRITY_FAILURE"
    # ---------------------------------------------------------------- review negatives (OFFLINE_REVIEW_RESULTS.json)
    evaluate("publication_denied", F, "publication", "DENIED_OR_UNCOMMITTED",
             publication=lambda p: p.update(status="DENIED"))
    evaluate("publication_uncommitted", F, "publication", "DENIED_OR_UNCOMMITTED",
             publication=lambda p: p.update(status="DENIED_UNCOMMITTED"))
    evaluate("publication_marker_missing", F, "marker", "MARKER_MISSING", marker=lambda m: "MISSING")
    evaluate("receipt_null", F, "receipt", "NOT_AN_OBJECT", receipt=lambda r: b"null")
    evaluate("receipt_not_completed", F, "receipt", "NOT_COMPLETED", receipt=lambda r: r.update(status="STOPPED_BEFORE_COMPLETION"))
    evaluate("receipt_other_execution", F, "artifacts", "DESTINATION",
             marker=lambda m: m["artifacts"]["exp_receipt.json"].update(
                 object=m["artifacts"]["exp_receipt.json"]["object"].replace("syn-e041r-x1", "syn-e041r-x0")))
    evaluate("marker_other_execution", F, "marker", "WRONG_EXECUTION", marker=lambda m: m.update(execution="syn-e041r-x0"))
    evaluate("marker_wrong_binding", F, "marker", "WRONG_BINDING", marker=lambda m: m["deployment_binding"].update(sha256="0" * 64))
    evaluate("receipt_wrong_binding", F, "receipt", "WRONG_BINDING", receipt=lambda r: r["expect"].update(payload_sha256="d" * 64))
    evaluate("duplicate_candidates_treatment", F, "rankings", "DUPLICATE_CANDIDATE",
             rows=first(lambda r: r["rerank"]["chunk_top50"].__setitem__(5, dict(r["rerank"]["chunk_top50"][4]))))
    evaluate("duplicate_candidates_control", F, "rankings", "DUPLICATE_CANDIDATE",
             rows=first(lambda r: r["chunk_top50"].__setitem__(5, dict(r["chunk_top50"][4]))))
    evaluate("qid_replacement", F, "rankings", "UNEXPECTED_QID", rows=first(lambda r: r.update(qid="SYN-99")))
    evaluate("duplicate_qid_parsing", F, "rankings", "DUPLICATE_QID", rows=lambda rs: rs + [copy.deepcopy(rs[0])])
    evaluate("duplicate_json_key", F, "rankings", "STRICT_JSON",
             raw=lambda b: b.replace(b'{"chunk_top10"', b'{"qid":"SYN-00","chunk_top10"', 1))
    evaluate("blank_qid", F, "rankings", "BLANK_QID", rows=first(lambda r: r.update(qid=" ")))
    evaluate("missing_query_record", F, "rankings", "MISSING_QID", rows=lambda rs: rs[1:])
    evaluate("wrong_document_mapping", F, "rankings", "WRONG_DOCUMENT_MAPPING", rows=first(lambda r: [
        x.update(document_id="SYN-D999") for x in r["chunk_top50"] + r["rerank"]["chunk_top50"] + r["chunk_top10"] +
        r["rerank"]["chunk_top10"] if x["chunk_id"] == r["chunk_top50"][0]["chunk_id"]]))
    evaluate("wrong_control_top10", F, "rankings", "CONTROL_TOP10",
             rows=first(lambda r: r.update(chunk_top10=[r["chunk_top50"][i] for i in (1, 0, 2, 3, 4, 5, 6, 7, 8, 9)])))
    evaluate("wrong_treatment_top10", F, "rankings", "TREATMENT_TOP10",
             rows=first(lambda r: r["rerank"].update(chunk_top10=r["rerank"]["chunk_top50"][1:11])))
    evaluate("increasing_scores", F, "rankings", "TREATMENT_ORDER",
             rows=first(lambda r: r["rerank"]["chunk_top50"][0].update(rerank_score=-1e9)))
    evaluate("control_order_increasing", F, "rankings", "CONTROL_ORDER",
             rows=first(lambda r: r["chunk_top50"][3].update(cosine=0.99)))

    def tie_wrong(r):  # equal scores, dense rank descending
        t = r["rerank"]["chunk_top50"]
        t[1]["rerank_score"] = t[0]["rerank_score"]
        if t[0]["dense_rank"] < t[1]["dense_rank"]:
            t[0], t[1] = t[1], t[0]
        r["rerank"]["chunk_top10"] = t[:10]
        r["rerank"]["ties"] = 50 - len({x["rerank_score"] for x in t})
    evaluate("wrong_tie_break_treatment", F, "rankings", "TREATMENT_ORDER", rows=first(tie_wrong))

    def control_tie_wrong(r):
        c = r["chunk_top50"]
        c[1]["cosine"] = c[0]["cosine"]
        if c[0]["chunk_id"] < c[1]["chunk_id"]:
            c[0], c[1] = c[1], c[0]
        r["chunk_top10"] = c[:10]
    evaluate("wrong_tie_break_control", F, "rankings", "CONTROL_ORDER", rows=first(control_tie_wrong))
    evaluate("unknown_label", F, "rankings", "SCHEMA", rows=first(lambda r: r.update(groups=["synthetic"])))
    evaluate("nested_label_treatment", F, "rankings", "SCHEMA",
             rows=first(lambda r: r["rerank"]["chunk_top50"][3].update(answer_kind="synthetic")))
    evaluate("nested_label_control", F, "rankings", "SCHEMA", rows=first(lambda r: r["chunk_top50"][3].update(cohort="x")))
    evaluate("nested_label_rerank", F, "rankings", "SCHEMA", rows=first(lambda r: r["rerank"].update(gold="x")))
    g = copy.deepcopy(w.grades)
    g["SYN-05"] = {k: 0 for k in g["SYN-05"]}  # no positive judgment -> every metric None for this QID
    evaluate("missing_metric_pair", "EVALUATION_INTEGRITY_FAILURE", "denominator", "PRIMARY_NA", grades=g, qrel_expected=True)
    g2 = {k: v for k, v in w.grades.items() if k != "SYN-07"}
    evaluate("qrel_qid_missing", "EVALUATION_INTEGRITY_FAILURE", "qrel", "QID_MISSING", grades=g2, qrel_expected=True)
    # ---------------------------------------------------------------- added negatives (brief §6)
    evaluate("marker_not_committed", F, "marker", "NOT_COMMITTED", marker=lambda m: m.update(outcome="DENIED"))
    evaluate("marker_publication_generation_mismatch", F, "publication", "MARKER_MISMATCH",
             publication=lambda p: p["marker"].update(generation=1))
    evaluate("marker_partial_output", F, "marker", "PARTIAL_OUTPUT", marker=lambda m: m["inference"].update(successful=72))
    evaluate("marker_rewritten_new_generation", F, "publication", "MARKER_MISMATCH",  # same bytes, newer generation
             store_ops=lambda st, p, a: st.put(p + "results/PUBLICATION_COMMIT.json", st.read(
                 p + "results/PUBLICATION_COMMIT.json", st.describe(p + "results/PUBLICATION_COMMIT.json")["generation"])))
    evaluate("marker_replaced_content", F, "marker", "NOT_COMMITTED",
             store_ops=lambda st, p, a: st.put(p + "results/PUBLICATION_COMMIT.json", b"{}"))
    evaluate("rankings_checksum_mismatch", F, "artifacts", "CHECKSUM_MISMATCH",
             marker=lambda m: m["artifacts"]["rankings.jsonl"].update(sha256="0" * 64))
    evaluate("rankings_generation_mismatch", F, "artifacts", "GENERATION_MISMATCH",
             store_ops=lambda st, p, a: st.put(a["rankings.jsonl"]["object"], b"substituted\n"))
    evaluate("rankings_size_mismatch", F, "artifacts", "CHECKSUM_MISMATCH",
             marker=lambda m: m["artifacts"]["rankings.jsonl"].update(bytes=1))
    evaluate("partial_failed_execution", F, "execution", "NOT_SUCCEEDED",
             execution=lambda e: e["status"].update(succeededCount=0, failedCount=1, conditions=[{"type": "Completed", "status": "False"}]))
    evaluate("partial_rankings_72", F, "rankings", "MISSING_QID", rows=lambda rs: rs[:72])
    evaluate("summary_not_pass", F, "summary", "NOT_PASS", summary_status="FAIL")
    evaluate("execution_with_retries", F, "execution", "NOT_SUCCEEDED",
             execution=lambda e: e["spec"]["template"]["spec"].update(maxRetries=1))
    evaluate("trust_pin_substituted", F, "identity", "TRUST_PIN", binding=lambda b: b["trust"].update(generation=6))
    evaluate("execution_missing", F, "execution", "MISSING", store_ops=lambda st, p, a: st.ex.clear())
    evaluate("wrong_image", F, "execution", "WRONG_IMAGE",
             execution=lambda e: e["spec"]["template"]["spec"]["containers"][0].update(image="syn/img@sha256:" + "b" * 64))
    evaluate("execution_outside_window", F, "execution", "OUTSIDE_BINDING_WINDOW",
             execution=lambda e: e["status"].update(startTime="2026-01-01T00:00:00Z"))
    evaluate("binding_other_key", F, "binding", "SIGNATURE", sign_with=w.other)
    evaluate("binding_untrusted_key_id", F, "binding", "UNTRUSTED_KEY", key_id="synthetic-unknown")
    evaluate("binding_tampered", F, "binding", "GENERATION_MISMATCH",
             store_ops=lambda st, p, a: st.put("approvals/stage-b-r1/e041r-binding.signed.json", b"{}"))
    evaluate("evaluator_substituted", F, "identity", "EVALUATOR", binding=lambda b: b["evaluator"].update(sha256="0" * 64))
    evaluate("projection_substituted", F, "identity", "PROJECTION_PIN", binding=lambda b: b["queries"].update(count=72))
    evaluate("membership_substituted", F, "identity", "MEMBERSHIP_PIN", binding=lambda b: b["membership"].update(sha256="0" * 64))
    evaluate("candidate_substitution", F, "rankings", "CANDIDATE_SUBSTITUTION",
             rows=first(lambda r: r["rerank"]["chunk_top50"][7].update(chunk_id=next(
                 c for c in sorted(w.doc_of) if c not in {x["chunk_id"] for x in r["chunk_top50"]}))))
    evaluate("candidate_removed", F, "rankings", "TREATMENT_DEPTH", rows=first(lambda r: r["rerank"]["chunk_top50"].pop()))
    evaluate("candidate_added", F, "rankings", "CONTROL_DEPTH", rows=first(lambda r: r["chunk_top50"].append(dict(r["chunk_top50"][0]))))
    evaluate("dense_rank_wrong", F, "rankings", "DENSE_RANK",
             rows=first(lambda r: r["rerank"]["chunk_top50"][-1].update(dense_rank=1 + (r["rerank"]["chunk_top50"][-1]["dense_rank"] % 50))))
    evaluate("candidate_not_in_index", F, "rankings", "CANDIDATE_NOT_IN_INDEX",
             rows=first(lambda r: [x.update(chunk_id="syn-unknown") for x in r["chunk_top50"][-1:]]))
    evaluate("nan_score_literal", F, "rankings", "STRICT_JSON", raw=lambda b: b.replace(b'"rerank_score":', b'"rerank_score":NaN,"x":', 1))
    evaluate("row_failed_status", F, "rankings", "SCHEMA", rows=first(lambda r: (r.clear(), r.update(qid="SYN-00", status="FAILED"))))
    evaluate("latency_contract_wrong", F, "rankings", "SCHEMA", rows=first(lambda r: r["latency_ms"].update(contract="X")))
    # ---------------------------------------------------------------- V3 additions (delta review 13/12)
    D = "evidence/exp/e041r/20261220T000000Z-syn-e041r-x1/"
    # B-01 marker identity
    evaluate("v3_marker_wrong_job", F, "marker", "WRONG_JOB", marker=lambda m: m.update(job="unbound-job"))
    evaluate("v3_marker_wrong_bucket", F, "marker", "WRONG_JOB", marker=lambda m: m.update(bucket="other-bucket"))
    evaluate("v3_marker_attempt_1", F, "marker", "TASK_IDENTITY", marker=lambda m: m.update(task_attempt="1"))
    evaluate("v3_marker_task_index_1", F, "marker", "TASK_IDENTITY", marker=lambda m: m.update(task_index="1"))
    evaluate("v3_marker_attempt_int", F, "marker", "TASK_IDENTITY", marker=lambda m: m.update(task_attempt=0))
    evaluate("v3_marker_ledger_object", F, "marker", "LEDGER_IDENTITY",
             marker=lambda m: m["authority"].update(ledger_object="unbound-ledger"))
    evaluate("v3_marker_binding_payload_digest", F, "marker", "WRONG_BINDING",
             marker=lambda m: m["deployment_binding"].update(payload_sha256="0" * 64))
    evaluate("v3_marker_binding_id", F, "marker", "WRONG_BINDING", marker=lambda m: m["deployment_binding"].update(binding_id="x"))
    evaluate("v3_marker_server_time_missing", F, "marker", "SERVER_TIME_MISSING",
             store_ops=lambda st, p, a: st.times.update({st.describe(p + "results/PUBLICATION_COMMIT.json")["generation"]: None}))
    evaluate("v3_marker_after_binding_expiry", F, "marker", "OUTSIDE_AUTHORIZATION_WINDOW",
             binding=lambda b: b.update(expires_at=(w.now - timedelta(minutes=90)).isoformat()))
    evaluate("v3_marker_after_child_expiry", F, "marker", "OUTSIDE_AUTHORIZATION_WINDOW",
             child=lambda ch: ch.update(expires_at=(w.now - timedelta(minutes=90)).isoformat()))
    evaluate("v3_marker_after_parent_expiry", F, "marker", "OUTSIDE_AUTHORIZATION_WINDOW",
             ctx_=E.Context("synthetic", dict(w.c, parent_expires_at=(w.now - timedelta(minutes=90)).isoformat()), me))
    evaluate("v3_marker_before_child_issue", F, "marker", "OUTSIDE_AUTHORIZATION_WINDOW",
             child=lambda ch: ch.update(issued_at=(w.now - timedelta(minutes=30)).isoformat()))
    evaluate("v3_marker_outside_execution", F, "marker", "OUTSIDE_EXECUTION",
             execution=lambda e: e["status"].update(completionTime=z(w.now - timedelta(minutes=70))))
    evaluate("v3_marker_rewritten_after_completion", F, "marker", "OUTSIDE_EXECUTION",
             store_ops=lambda st, p, a: (setattr(st, "t", w.now), st.put(p + "results/PUBLICATION_COMMIT.json", st.read(
                 p + "results/PUBLICATION_COMMIT.json", st.describe(p + "results/PUBLICATION_COMMIT.json")["generation"]))))
    evaluate("v3_child_envelope_checksum", F, "child_envelope", "CHECKSUM_MISMATCH",
             binding=lambda b: b["allowlist"]["child_envelope"].update(sha256="0" * 64))
    evaluate("v3_child_payload_digest", F, "child_envelope", "PAYLOAD_DIGEST",
             binding=lambda b: b["allowlist"].update(child_payload_sha256="c" * 64))
    # B-01 execution template identity
    tpl = lambda f: (lambda e: f(e["spec"]["template"]["spec"]))  # noqa: E731
    evaluate("v3_execution_wrong_sa", F, "execution", "WRONG_SERVICE_ACCOUNT", execution=tpl(lambda s: s.update(serviceAccountName="unexpected")))
    evaluate("v3_execution_wrong_location", F, "execution", "WRONG_LOCATION",
             execution=lambda e: e["metadata"]["labels"].update({"cloud.googleapis.com/location": "us-central1"}))
    evaluate("v3_execution_parallelism_2", F, "execution", "TEMPLATE_LIMITS", execution=lambda e: e["spec"].update(parallelism=2))
    evaluate("v3_execution_timeout", F, "execution", "TEMPLATE_LIMITS", execution=tpl(lambda s: s.update(timeoutSeconds="9000")))
    evaluate("v3_execution_task_count_2", F, "execution", "NOT_SUCCEEDED", execution=lambda e: e["spec"].update(taskCount=2))
    evaluate("v3_execution_args", F, "execution", "TEMPLATE_CONFIG", execution=tpl(lambda s: s["containers"][0].update(args=["exp", "--x"])))
    evaluate("v3_execution_command", F, "execution", "TEMPLATE_CONFIG", execution=tpl(lambda s: s["containers"][0].update(command=["sh"])))
    evaluate("v3_execution_env_extra", F, "execution", "TEMPLATE_CONFIG",
             execution=tpl(lambda s: s["containers"][0]["env"].append({"name": "EXTRA", "value": "1"})))
    evaluate("v3_execution_env_value", F, "execution", "TEMPLATE_CONFIG",
             execution=tpl(lambda s: s["containers"][0]["env"][2].update(value="other-bucket")))
    evaluate("v3_execution_env_secret_ref", F, "execution", "TEMPLATE_ENV",
             execution=tpl(lambda s: s["containers"][0]["env"].append({"name": "X", "valueFrom": {"secretKeyRef": {}}})))
    evaluate("v3_execution_env_duplicate", F, "execution", "TEMPLATE_ENV",
             execution=tpl(lambda s: s["containers"][0]["env"].append(dict(s["containers"][0]["env"][0]))))
    evaluate("v3_execution_two_containers", F, "execution", "TEMPLATE_CONTAINERS",
             execution=tpl(lambda s: s["containers"].append(dict(s["containers"][0]))))
    evaluate("v3_execution_image_not_binding", F, "execution", "WRONG_IMAGE",
             execution=tpl(lambda s: s["containers"][0].update(image="other/registry/img@sha256:" + "a" * 64)))
    evaluate("v3_execution_retried", F, "execution", "NOT_SUCCEEDED", execution=lambda e: e["status"].update(retriedCount=1))
    evaluate("v3_execution_cancelled", F, "execution", "NOT_SUCCEEDED", execution=lambda e: e["status"].update(cancelledCount=1))
    evaluate("v3_execution_no_completion_time", F, "execution", "NOT_SUCCEEDED", execution=lambda e: e["status"].pop("completionTime"))
    # B-01 deployment identity (binding vs sanctioned constants, CLI bucket, protocol bytes, audit verifier pin)
    evaluate("v3_cli_bucket_other", F, "identity", "BUCKET", ctx_=E.Context("synthetic", w.c, me, bucket="other-bucket"))
    evaluate("v3_binding_bucket_other", F, "identity", "BUCKET", binding=lambda b: b["job"]["env"].update(BUCKET="other-bucket"))
    evaluate("v3_binding_job_retries", F, "identity", "JOB_IDENTITY", binding=lambda b: b["job"].update(max_retries=1))
    evaluate("v3_binding_job_bool", F, "identity", "JOB_IDENTITY", binding=lambda b: b["job"].update(task_count=True))
    evaluate("v3_binding_job_sa", F, "identity", "JOB_IDENTITY", binding=lambda b: b["job"].update(service_account="x@y"))
    evaluate("v3_binding_job_image", F, "identity", "JOB_IMAGE", binding=lambda b: b["job"].update(image="syn/img:latest"))
    evaluate("v3_binding_ledger_object", F, "identity", "LEDGER_PIN", binding=lambda b: b["ledger"].update(object="x/ledger.json"))
    evaluate("v3_protocol_bytes_other", F, "identity", "PROTOCOL",
             ctx_=E.Context("synthetic", w.c, me, protocol=b"SYNTHETIC PROTOCOL (edited)\n"))
    evaluate("v3_protocol_sha_missing", F, "identity", "PROTOCOL", binding=lambda b: b["protocol"].pop("sha256"))
    evaluate("v3_audit_verifier_other", F, "identity", "AUDIT_VERIFIER",
             binding=lambda b: b["evaluator"]["audit_verifier"].update(sha256="0" * 64))
    # B-02 exact top-10 types (type-sensitive canonical comparison)
    def cp(f):  # mutate a COPY of entry 0 of the top-10 (top-10 entries share objects with the top-50 prefix)
        def g(lst):
            x = dict(lst[0])
            f(x)
            lst[0] = x
        return g
    t10 = lambda f: first(lambda r: cp(f)(r["rerank"]["chunk_top10"]))  # noqa: E731
    c10 = lambda f: first(lambda r: cp(f)(r["chunk_top10"]))  # noqa: E731
    evaluate("v3_top10_dense_rank_bool", F, "rankings", "TREATMENT_TOP10", kind="same", rows=first(
        lambda r: r["rerank"]["chunk_top10"].__setitem__(0, dict(r["rerank"]["chunk_top10"][0], dense_rank=True))))
    evaluate("v3_top10_dense_rank_float", F, "rankings", "TREATMENT_TOP10", rows=t10(lambda x: x.update(dense_rank=float(x["dense_rank"]))))
    evaluate("v3_top10_score_int", F, "rankings", "TREATMENT_TOP10", kind="same", rows=t10(lambda x: x.update(rerank_score=int(x["rerank_score"]))))
    evaluate("v3_top10_score_string", F, "rankings", "TREATMENT_TOP10", rows=t10(lambda x: x.update(rerank_score=str(x["rerank_score"]))))
    evaluate("v3_top10_score_null", F, "rankings", "TREATMENT_TOP10", rows=t10(lambda x: x.update(rerank_score=None)))
    evaluate("v3_top10_extra_field", F, "rankings", "TREATMENT_TOP10", rows=t10(lambda x: x.update(label=1)))
    evaluate("v3_top10_missing_field", F, "rankings", "TREATMENT_TOP10", rows=t10(lambda x: x.pop("document_id")))
    evaluate("v3_top10_document_other", F, "rankings", "TREATMENT_TOP10", rows=t10(lambda x: x.update(document_id="SYN-D999")))
    evaluate("v3_top10_not_list", F, "rankings", "TREATMENT_TOP10", rows=first(lambda r: r["rerank"].update(
        chunk_top10={str(i): x for i, x in enumerate(r["rerank"]["chunk_top10"])})))
    evaluate("v3_control_top10_cosine_string", F, "rankings", "CONTROL_TOP10", rows=c10(lambda x: x.update(cosine=str(x["cosine"]))))
    evaluate("v3_control_top10_extra_field", F, "rankings", "CONTROL_TOP10", rows=c10(lambda x: x.update(rank=1)))
    evaluate("v3_control_cosine_int", F, "rankings", "SCHEMA", rows=first(lambda r: [x.update(cosine=1) for x in r["chunk_top50"][:1] + r["chunk_top10"][:1]]))
    evaluate("v3_control_document_null", F, "rankings", "SCHEMA", rows=first(lambda r: [x.update(document_id=None) for x in r["chunk_top50"][-1:]]))
    evaluate("v3_treatment_score_int", F, "rankings", "NON_FINITE_SCORE", kind="same",
             rows=first(lambda r: r["rerank"]["chunk_top50"][-1].update(rerank_score=1)))
    evaluate("v3_pairs_float", F, "rankings", "RERANK_BINDING", rows=first(lambda r: r["rerank"].update(pairs=50.0)))
    evaluate("v3_batches_bool_float", F, "rankings", "SCHEMA", rows=first(lambda r: r["rerank"]["timing"].update(batches=13.0)))
    # §5 mandatory post-run audit
    A = lambda f: (lambda ev: f(ev))  # noqa: E731
    da = lambda f: A(lambda ev: f(ev["data_access"]))  # noqa: E731
    t_in = w.now - timedelta(minutes=100)
    evaluate("v3_audit_missing", F, "audit", "AUDIT_MISSING", audit=None)
    evaluate("v3_audit_labelled_get", F, "audit", "AUDIT_FAIL",
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.get", obj("gold/qrels_dev.json")))))
    evaluate("v3_audit_unexpected_get", F, "audit", "AUDIT_FAIL",
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.get", obj("evidence/exp/e004q/other/rankings.jsonl")))))
    evaluate("v3_audit_unexpected_write", F, "audit", "AUDIT_FAIL",
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.create", obj("approvals/stage-b-r1/e041r-binding.signed.json")))))
    evaluate("v3_audit_unexpected_principal", F, "audit", "AUDIT_FAIL",
             audit=da(lambda d: d.append(log(t_in, "someone@example", "storage.objects.get", obj(D + "results/rankings.jsonl")))))
    evaluate("v3_audit_historical_labelled_query_access", F, "audit", "AUDIT_FAIL",
             audit=da(lambda d: d.append(log(t_in, "someone@example", "storage.objects.get", obj("queries/stage-b-r1/dev73-labelled.jsonl")))))
    evaluate("v3_audit_iam_drift", F, "audit", "AUDIT_FAIL", audit=A(lambda ev: ev["admin_activity"].append(
        log(t_in, "operator@example", "SetIamPolicy", "projects/syn-project", "cloudresourcemanager.googleapis.com"))))
    evaluate("v3_audit_job_template_drift", F, "audit", "AUDIT_FAIL", audit=A(lambda ev: ev["admin_activity"].append(
        log(t_in, "operator@example", "google.cloud.run.v1.Jobs.ReplaceJob", "namespaces/syn-project/jobs/syn-job", "run.googleapis.com"))))
    evaluate("v3_audit_two_executions", F, "audit", "AUDIT_FAIL", audit=A(lambda ev: ev["admin_activity"].append(
        dict(ev["admin_activity"][0]))))
    evaluate("v3_audit_truncated", F, "audit", "AUDIT_INCOMPLETE",
             audit=A(lambda ev: ev["collector"]["data_access"].update(truncated=True)))
    evaluate("v3_audit_window_not_covered", F, "audit", "AUDIT_INCOMPLETE",
             audit=A(lambda ev: ev["window"]["data_access"].update(end=(w.now - timedelta(minutes=58)).isoformat())))
    evaluate("v3_audit_zero_events_not_absence", F, "audit", "AUDIT_INCOMPLETE", audit=A(lambda ev: ev.update(data_access=[])))
    evaluate("v3_audit_marker_event_missing", F, "audit", "AUDIT_INCOMPLETE",
             audit=da(lambda d: d.__setitem__(slice(None), [e for e in d if "PUBLICATION_COMMIT" not in e["protoPayload"]["resourceName"]])))
    evaluate("v3_audit_pending_ingestion", F, "audit", "PENDING_AUDIT",
             ctx_=None, audit=A(lambda ev: ev.update(data_access=[], collected_utc=(w.now - timedelta(minutes=40)).isoformat())),
             store_ops=lambda st, p, a: setattr(st, "_now", w.now - timedelta(minutes=40)))
    evaluate("v3_audit_runjob_missing", F, "audit", "AUDIT_INCOMPLETE", audit=A(lambda ev: ev.update(admin_activity=[])))
    mark = w.now - timedelta(hours=1)
    evaluate("v3_ledger_relevant_revocation_before_marker", F, "audit", "AUDIT_FAIL", audit=A(lambda ev: add_version(
        ev, 43, mark - timedelta(seconds=1), [("ALLOWLIST", w.c["child_allowlist_id"])])))
    evaluate("v3_ledger_parent_revocation_before_marker", F, "audit", "AUDIT_FAIL", audit=A(lambda ev: add_version(
        ev, 43, mark - timedelta(seconds=1), [("ALLOWLIST", w.c["parent_allowlist_id"])])))
    evaluate("v3_ledger_epoch_floor_before_marker", F, "audit", "AUDIT_FAIL", audit=A(lambda ev: add_version(
        ev, 43, mark - timedelta(seconds=1), [("EPOCH_FLOOR", "9")])))
    evaluate("v3_ledger_unreadable_generation", F, "audit", "AUDIT_INCOMPLETE", audit=A(lambda ev: add_version(
        ev, 43, mark - timedelta(seconds=1), None)))
    evaluate("v3_ledger_same_time_as_marker", F, "audit", "AUDIT_INCOMPLETE", audit=A(lambda ev: add_version(
        ev, 43, mark, [("ALLOWLIST", "unrelated-id")])))

    def rollback(ev):
        add_version(ev, 43, mark - timedelta(minutes=3), [("ALLOWLIST", "unrelated-id")])
        add_version(ev, 44, mark - timedelta(minutes=2), [])
    evaluate("v3_ledger_rollback", F, "audit", "AUDIT_INCOMPLETE", audit=A(rollback))
    evaluate("v3_ledger_ordering_inverted", F, "audit", "AUDIT_INCOMPLETE", audit=A(lambda ev: add_version(
        ev, 43, w.now - timedelta(days=2), [("ALLOWLIST", "unrelated-id")])))
    evaluate("v3_ledger_marker_generation_absent", F, "audit", "AUDIT_INCOMPLETE",
             marker=lambda m: m["authority"].update(ledger_generation=41))
    evaluate("v3_ledger_write_without_version", F, "audit", "AUDIT_INCOMPLETE", audit=da(lambda d: d.append(
        log(mark - timedelta(minutes=1), "owner@example", "storage.objects.create", obj(LEDGER)))))
    rep = evaluate("v3_ledger_unrelated_bump_before_marker", "EVALUATED", qrel_expected=True, audit=A(lambda ev: add_version(
        ev, 43, mark - timedelta(seconds=1), [("ALLOWLIST", "unrelated-id")])))
    assert rep["post_run_audit"]["reported"]["ledger_unrelated_changes_before_marker"] == [43], rep["post_run_audit"]
    rep = evaluate("v3_ledger_revocation_after_marker_reported", "EVALUATED", qrel_expected=True, audit=A(lambda ev: add_version(
        ev, 43, mark + timedelta(minutes=1), [("ALLOWLIST", w.c["child_allowlist_id"])])))
    assert rep["post_run_audit"]["authorization"] == {**rep["post_run_audit"]["authorization"], "historical_at_marker": "AUTHORIZED",
                                                      "current": "REVOKED_AFTER_PUBLICATION"}
    evaluate("v3_receipt_other_execution", F, "audit", "AUDIT_NOT_BOUND",
             audit_receipt=lambda r: {**r, "bound": {**r["bound"], "execution": "syn-e041r-x0"}})
    evaluate("v3_receipt_stale_marker", F, "audit", "AUDIT_NOT_BOUND",
             audit_receipt=lambda r: {**r, "bound": {**r["bound"], "marker": {**r["bound"]["marker"], "generation": 1}}})
    evaluate("v3_receipt_missing_bound_field", F, "audit", "AUDIT_NOT_BOUND",
             audit_receipt=lambda r: {**r, "bound": {k: v for k, v in r["bound"].items() if k != "ledger"}})
    evaluate("v3_receipt_evidence_hash", F, "audit", "EVIDENCE_HASH_MISMATCH",
             audit_receipt=lambda r: {**r, "evidence_sha256": {**r["evidence_sha256"], "data_access": "0" * 64}})
    evaluate("v3_receipt_other_verifier", F, "audit", "AUDIT_VERIFIER_IDENTITY",
             audit_receipt=lambda r: {**r, "verifier_sha256": "0" * 64})
    evaluate("v3_receipt_self_reported_pass", F, "audit", "AUDIT_VERIFIER_IDENTITY", audit_receipt=lambda r: {"verdict": "PASS"})
    v4_cases(E, w, evaluate, F, A, da, mark, me)
    v5_cases(E, w, evaluate, F, A, da, mark, me)
    results.append(harness_row_conformance(E, w))
    # ---------------------------------------------------------------- mode separation
    sep = []
    for label, f in (("official_with_synthetic_constants", lambda: E.Context("official", w.c, me)),
                     ("synthetic_with_owner_key", lambda: E.Context("synthetic", dict(w.c, owner_fingerprint=E.OFFICIAL["owner_fingerprint"]), me))):
        try:
            f()
            sep.append({"case": label, "pass": False})
        except ValueError:
            sep.append({"case": label, "pass": True})
    results += sep
    official_ctx = E.Context("official", E.OFFICIAL, me)
    st, kw = w.build(audit=True)
    calls = []
    rep = E.run(official_ctx, st, qrel_loader=lambda: calls.append(1), history_loader=lambda: ({}, {}), **kw)
    results.append({"case": "official_mode_refuses_synthetic_key", "status": rep["status"], "boundary": rep.get("boundary"),
                    "code": rep.get("code"), "qrel_loader_called": bool(calls),
                    "pass": rep["status"] == F and rep.get("code") == "UNTRUSTED_KEY" and not calls})
    failed = [r for r in results if not r["pass"]]
    summary = {"selftest": "PASS" if not failed else "FAIL", "version": E.VERSION, "evaluator_sha256": me,
               "selftest_sha256": E.sha(Path(__file__).read_bytes()), "cases": len(results),
               "negatives": sum(1 for r in results if r.get("status") in (F, "EVALUATION_INTEGRITY_FAILURE")),
               "mode_separation_and_conformance": sum(1 for r in results if r.get("status") not in (F, "EVALUATION_INTEGRITY_FAILURE", "EVALUATED")),
               "positives_73_paired": sum(1 for r in results if r.get("primary_n") == 73),
               "qrel_loader_called_on_integrity_failure": sum(1 for r in results if r.get("status") == F and r.get("qrel_loader_called")),
               "failed": failed, "results": results}
    if out:
        Path(out).mkdir(parents=True, exist_ok=False)
        (Path(out) / "selftest_results.json").write_text(json.dumps(summary, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({k: summary[k] for k in ("selftest", "cases", "negatives", "positives_73_paired",
                                              "qrel_loader_called_on_integrity_failure", "evaluator_sha256")}))
    if failed:
        print(json.dumps(failed, indent=1))
    return 0 if not failed else 1


def after(f):
    """An audit mutation applied to the evidence AFTER the collector metadata is filled (counts, limits)."""
    g = lambda ev: None  # noqa: E731
    g.after = f
    return g


def v4_cases(E, w, evaluate, F, A, da, mark, me):
    """Blocker 1 (audit V2) and blocker 2 (effective template) cases. Every integrity case stops before the QREL loader."""
    t_in = w.now - timedelta(minutes=100)
    start, done = w.now - timedelta(hours=2), w.now - timedelta(minutes=55)
    D = "evidence/exp/e041r/20261220T000000Z-syn-e041r-x1/"
    # ---- positive controls of the corrected design (valid evidence must still be accepted)
    rep = evaluate("v4_positive_corpus_inputs_and_list_reported", "EVALUATED", qrel_expected=True)
    assert rep["post_run_audit"]["reported"]["list_operations"], rep["post_run_audit"]
    assert rep["post_run_audit"]["positive_controls"]["run_job_correlated"] == 1
    rep = evaluate("v4_positive_template_write_before_run_reported", "EVALUATED", qrel_expected=True,
                   audit=A(lambda ev: ev["admin_activity"].append(log(start - timedelta(minutes=20), "operator@example",
                                                                       "google.cloud.run.v1.Jobs.ReplaceJob",
                                                                       "namespaces/syn-project/jobs/syn-job", "run.googleapis.com"))))
    assert rep["post_run_audit"]["reported"]["job_template_writes_before_run"], rep["post_run_audit"]
    evaluate("v4_positive_cpu_millicores_memory_bytes_normalized", "EVALUATED", qrel_expected=True, execution=lambda e: e["spec"][
        "template"]["spec"]["containers"][0].update(resources={"limits": {"cpu": "8000m", "memory": str(16 * 2**30)}}))
    evaluate("v4_positive_later_generation_after_marker_not_invalidating", "EVALUATED", qrel_expected=True,
             audit=A(lambda ev: add_version(ev, 43, mark + timedelta(minutes=2), [("ALLOWLIST", "unrelated-id")])))
    # ---- blocker 1: coverage watermark and collector completeness
    INC, PEN, FA = "AUDIT_INCOMPLETE", "PENDING_AUDIT", "AUDIT_FAIL"
    evaluate("v4_audit_collected_before_watermark_with_positives", F, "audit", PEN,
             audit=A(lambda ev: ev.update(collected_utc=(w.now - timedelta(minutes=54)).isoformat())),
             store_ops=lambda st, p, a: setattr(st, "_now", w.now - timedelta(minutes=54)))
    evaluate("v4_audit_collected_just_before_watermark", F, "audit", PEN,
             audit=A(lambda ev: ev.update(collected_utc=(done + timedelta(minutes=29)).isoformat())))
    evaluate("v4_audit_collected_in_future", F, "audit", INC,
             audit=A(lambda ev: ev.update(collected_utc=(w.now + timedelta(hours=1)).isoformat())))
    evaluate("v4_audit_data_access_window_starts_late", F, "audit", INC,
             audit=A(lambda ev: ev["window"]["data_access"].update(start=(start + timedelta(minutes=1)).isoformat())))
    evaluate("v4_audit_admin_window_misses_binding_issue", F, "audit", INC,
             audit=A(lambda ev: ev["window"]["admin_activity"].update(start=(start - timedelta(minutes=11)).isoformat())))
    evaluate("v4_audit_window_missing", F, "audit", INC, audit=A(lambda ev: ev["window"].pop("admin_activity")))
    evaluate("v4_audit_partial_retrieval_page_failed", F, "audit", INC,
             audit=A(lambda ev: ev["collector"]["data_access"].update(pages_failed=1)))
    evaluate("v4_audit_collector_failed_status", F, "audit", INC,
             audit=A(lambda ev: ev["collector"]["admin_activity"].update(status="COLLECTOR_FAILED")))
    evaluate("v4_audit_limit_reached", F, "audit", INC, audit=after(lambda ev: ev["collector"]["data_access"].update(limit=3)))
    evaluate("v4_audit_ledger_listing_partial", F, "audit", INC,
             audit=A(lambda ev: ev["collector"]["ledger"].update(status="PARTIAL")))
    evaluate("v4_audit_collector_status_missing", F, "audit", INC, audit=A(lambda ev: ev.pop("collector")))
    evaluate("v4_audit_bucket_only_scope", F, "audit", INC,
             audit=A(lambda ev: ev["collector"]["data_access"].update(scope="bucket_only")))
    evaluate("v4_audit_evidence_schema_v1", F, "audit", INC, audit=A(lambda ev: ev.update(schema="v1")))
    evaluate("v4_audit_receive_timestamp_missing", F, "audit", INC, audit=da(lambda d: d[0].pop("receiveTimestamp")))
    evaluate("v4_audit_event_timestamp_missing", F, "audit", INC, audit=da(lambda d: d[3].pop("timestamp")))
    evaluate("v4_audit_received_after_collection", F, "audit", INC,
             audit=da(lambda d: d[0].update(receiveTimestamp=z(w.now + timedelta(hours=2)))))
    evaluate("v4_audit_ingestion_lag_exceeds_grace", F, "audit", INC,
             audit=da(lambda d: d[0].update(receiveTimestamp=z(start + timedelta(minutes=45)))))
    # ---- blocker 1: exact positive controls
    rj = lambda f: A(lambda ev: f(ev["admin_activity"][0]["protoPayload"]))  # noqa: E731
    evaluate("v4_audit_runjob_failed_status", F, "audit", INC, audit=rj(lambda p: p.update(status={"code": 7})))
    evaluate("v4_audit_runjob_not_correlated", F, "audit", INC,
             audit=rj(lambda p: p.update(response={"metadata": {"name": "syn-e041r-x0"}})))
    evaluate("v4_audit_runjob_correlation_field_missing", F, "audit", INC, audit=rj(lambda p: p.pop("response")))
    evaluate("v4_audit_runjob_other_job", F, "audit", INC,
             audit=rj(lambda p: p.update(resourceName="namespaces/syn-project/jobs/other-job")))
    evaluate("v4_audit_runjob_outside_window", F, "audit", INC,
             audit=A(lambda ev: ev["admin_activity"][0].update(timestamp=z(start - timedelta(minutes=30)),
                                                               receiveTimestamp=z(start - timedelta(minutes=30)))))
    marker_entry = lambda ev: next(e for e in ev["data_access"] if e["protoPayload"]["resourceName"].endswith("PUBLICATION_COMMIT.json"))  # noqa: E731
    binding_entry = lambda ev: ev["data_access"][0]  # noqa: E731
    evaluate("v4_audit_marker_create_denied", F, "audit", INC,
             audit=A(lambda ev: marker_entry(ev)["protoPayload"].update(status={"code": 7})))
    evaluate("v4_audit_marker_create_wrong_principal", F, "audit", FA,
             audit=A(lambda ev: marker_entry(ev)["protoPayload"]["authenticationInfo"].update(principalEmail="other@example")))
    evaluate("v4_audit_marker_create_wrong_resource", F, "audit", FA,
             audit=A(lambda ev: marker_entry(ev)["protoPayload"].update(resourceName=obj(D + "results/PUBLICATION_COMMIT.json.tmp"))))
    evaluate("v4_audit_marker_create_wrong_time", F, "audit", INC,
             audit=A(lambda ev: marker_entry(ev).update(timestamp=z(mark - timedelta(minutes=10)))))
    evaluate("v4_audit_binding_read_denied", F, "audit", INC,
             audit=A(lambda ev: binding_entry(ev)["protoPayload"].update(status={"code": 7})))
    evaluate("v4_audit_binding_read_other_bucket", F, "audit", FA,
             audit=A(lambda ev: binding_entry(ev)["protoPayload"].update(
                 resourceName="projects/_/buckets/other-bucket/objects/approvals/stage-b-r1/e041r-binding.signed.json")))
    # ---- blocker 1: exact object policy and principal scope
    evaluate("v4_audit_get_unbound_approval", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.get", obj("approvals/stage-b-r1/unbound-synthetic.json")))))
    evaluate("v4_audit_get_corpus_not_pinned", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.get", obj("corpus/syn/chunks-001.jsonl")))))
    evaluate("v4_audit_denied_get_still_a_finding", F, "audit", FA, audit=da(lambda d: d.append(
        log(t_in, SA, "storage.objects.get", obj("evidence/exp/e004q/other/rankings.jsonl"), status={"code": 7}))))
    evaluate("v4_audit_delete_under_results", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.delete", obj(D + "extra")))))
    evaluate("v4_audit_delete_of_own_artifact", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.delete", obj(D + "results/rankings.jsonl")))))
    evaluate("v4_audit_create_unlisted_under_prefix", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.create", obj(D + "results/extra.jsonl")))))
    evaluate("v4_audit_create_over_input", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.create", obj(CORPUS[0])))))
    evaluate("v4_audit_patch_own_artifact", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.patch", obj(D + "results/rankings.jsonl")))))
    evaluate("v4_audit_list_on_object_resource", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, SA, "storage.objects.list", obj("gold/")))))
    evaluate("v4_audit_sa_other_bucket", F, "audit", FA, audit=da(lambda d: d.append(
        log(t_in, SA, "storage.objects.get", "projects/_/buckets/syn-other-gold/objects/qrels.json"))))
    evaluate("v4_audit_sa_list_other_bucket", F, "audit", FA, audit=da(lambda d: d.append(
        log(t_in, SA, "storage.objects.list", "projects/_/buckets/syn-other-raw"))))
    evaluate("v4_audit_sa_unclassified_service", F, "audit", INC, audit=da(lambda d: d.append(
        log(t_in, SA, "google.iam.credentials.v1.GenerateAccessToken", "projects/-/serviceAccounts/x", "iamcredentials.googleapis.com"))))
    evaluate("v4_audit_wrong_principal_reads_input", F, "audit", FA,
             audit=da(lambda d: d.append(log(t_in, "someone@example", "storage.objects.get", obj(CORPUS[0])))))
    evaluate("v4_audit_iam_key_created", F, "audit", FA, audit=A(lambda ev: ev["admin_activity"].append(
        log(t_in, "operator@example", "google.iam.admin.v1.CreateServiceAccountKey", "projects/syn-project/serviceAccounts/x",
            "iam.googleapis.com"))))
    evaluate("v4_audit_job_deleted", F, "audit", FA, audit=A(lambda ev: ev["admin_activity"].append(
        log(t_in, "operator@example", "google.cloud.run.v1.Jobs.DeleteJob", "namespaces/syn-project/jobs/syn-job", "run.googleapis.com"))))
    evaluate("v4_input_pins_rewritten_after_binding", F, "input_pins", "GENERATION_MISMATCH",
             store_ops=lambda st, p, a: st.put(INPUT_PINS, b"{}"))
    evaluate("v4_input_pins_wrong_mode", F, "input_pins", "FORMAT", input_pins=lambda d: cj({**json.loads(d), "mode": "real"}))
    evaluate("v4_input_pins_checksum", F, "input_pins", "CHECKSUM_MISMATCH",
             binding=lambda b: b["input_pins"].update(sha256="0" * 64))
    # ---- blocker 1: ledger chronology (marker server time, never client committed_utc)
    first_version = lambda f: A(lambda ev: f(ev["ledger_versions"][0]["metadata"]))  # noqa: E731
    evaluate("v4_ledger_marker_generation_created_after_marker", F, "audit", FA,
             audit=first_version(lambda m: m.update(timeCreated=z(w.now - timedelta(minutes=59)))))
    evaluate("v4_ledger_marker_generation_same_time_as_marker", F, "audit", INC,
             audit=first_version(lambda m: m.update(timeCreated=z(mark))))
    evaluate("v4_ledger_version_timestamp_missing", F, "audit", INC, audit=first_version(lambda m: m.pop("timeCreated")))
    evaluate("v4_ledger_duplicate_generation", F, "audit", INC, audit=A(lambda ev: ev["ledger_versions"].append(
        {"metadata": {"generation": "42", "timeCreated": z(start - timedelta(hours=30))}})))
    evaluate("v4_ledger_pre_marker_relevant_revocation", F, "audit", FA, audit=A(lambda ev: add_version(
        ev, 43, mark - timedelta(minutes=2), [("ALLOWLIST", w.c["child_allowlist_id"])])))
    evaluate("v4_ledger_marker_names_later_generation", F, "audit", FA,
             marker=lambda m: m["authority"].update(ledger_generation=43),
             audit=A(lambda ev: add_version(ev, 43, mark + timedelta(seconds=30), [])))
    evaluate("v4_ledger_marker_client_time_cannot_rescue", F, "audit", FA,
             marker=lambda m: m.update(committed_utc=z(w.now)),
             audit=first_version(lambda m: m.update(timeCreated=z(w.now - timedelta(minutes=59)))))
    # ---- blocker 2: effective template = signed static template + exactly 3 derived transport variables
    c0 = lambda f: (lambda e: f(e["spec"]["template"]["spec"]["containers"][0]))  # noqa: E731
    envs = lambda f: c0(lambda c: f(c["env"]))  # noqa: E731

    def drop(name):
        return envs(lambda e: e.__setitem__(slice(None), [x for x in e if x["name"] != name]))

    def setv(name, value):
        return envs(lambda e: [x.update(value=value) for x in e if x["name"] == name])
    X, BP = "execution", "TEMPLATE_BINDING_PIN"
    evaluate("v4_tpl_missing_transport_object", F, X, BP, execution=drop("DEPLOYMENT_BINDING_OBJECT"))
    evaluate("v4_tpl_missing_transport_generation", F, X, BP, execution=drop("DEPLOYMENT_BINDING_GENERATION"))
    evaluate("v4_tpl_missing_transport_sha256", F, X, BP, execution=drop("DEPLOYMENT_BINDING_SHA256"))
    evaluate("v4_tpl_wrong_transport_object", F, X, BP, execution=setv("DEPLOYMENT_BINDING_OBJECT", "approvals/stage-b-r1/other.json"))
    evaluate("v4_tpl_wrong_transport_generation", F, X, BP, execution=setv("DEPLOYMENT_BINDING_GENERATION", "1"))
    evaluate("v4_tpl_wrong_transport_digest", F, X, BP, execution=setv("DEPLOYMENT_BINDING_SHA256", "a" * 64))
    evaluate("v4_tpl_transport_duplicated", F, X, "TEMPLATE_ENV", execution=envs(lambda e: e.append(
        {"name": "DEPLOYMENT_BINDING_GENERATION", "value": "1"})))
    evaluate("v4_tpl_unexpected_env", F, X, "TEMPLATE_CONFIG", execution=envs(lambda e: e.append({"name": "GOOGLE_CLOUD_PROJECT",
                                                                                                   "value": "syn-project"})))
    evaluate("v4_tpl_unbound_env_missing", F, X, "TEMPLATE_CONFIG", execution=drop("PROFILE"))
    evaluate("v4_tpl_wrong_cpu", F, X, "TEMPLATE_RESOURCES", execution=c0(lambda c: c["resources"]["limits"].update(cpu="4")))
    evaluate("v4_tpl_wrong_memory", F, X, "TEMPLATE_RESOURCES", execution=c0(lambda c: c["resources"]["limits"].update(memory="32Gi")))
    evaluate("v4_tpl_memory_decimal_g_not_gi", F, X, "TEMPLATE_RESOURCES",
             execution=c0(lambda c: c["resources"]["limits"].update(memory="16G")))
    evaluate("v4_tpl_cpu_not_a_quantity", F, X, "TEMPLATE_RESOURCES", execution=c0(lambda c: c["resources"]["limits"].update(cpu=8)))
    evaluate("v4_tpl_resources_missing", F, X, "TEMPLATE_RESOURCES", execution=c0(lambda c: c.pop("resources")))
    evaluate("v4_tpl_resources_requests_override", F, X, "TEMPLATE_RESOURCES", execution=c0(lambda c: c["resources"].update(
        requests={"cpu": "1"})))
    evaluate("v4_tpl_command_override", F, X, "TEMPLATE_CONFIG", execution=c0(lambda c: c.update(command=["python"])))
    evaluate("v4_tpl_args_override", F, X, "TEMPLATE_CONFIG", execution=c0(lambda c: c.update(args=["exprestore"])))
    evaluate("v4_tpl_volume_mount", F, X, "TEMPLATE_CONFIG", execution=c0(lambda c: c.update(volumeMounts=[{"name": "x"}])))
    evaluate("v4_tpl_task_count_2", F, X, "NOT_SUCCEEDED", execution=lambda e: e["spec"].update(taskCount=2))
    evaluate("v4_tpl_parallelism_2", F, X, "TEMPLATE_LIMITS", execution=lambda e: e["spec"].update(parallelism=2))
    evaluate("v4_tpl_max_retries_1", F, X, "NOT_SUCCEEDED", execution=lambda e: e["spec"]["template"]["spec"].update(maxRetries=1))
    ann = lambda f: (lambda e: f(e["metadata"]["annotations"]))  # noqa: E731
    evaluate("v4_tpl_execution_environment_gen1", F, X, "TEMPLATE_NETWORK",
             execution=ann(lambda a: a.update({"run.googleapis.com/execution-environment": "gen1"})))
    evaluate("v4_tpl_network_interface_other_subnet", F, X, "TEMPLATE_NETWORK", execution=ann(lambda a: a.update({
        "run.googleapis.com/network-interfaces": json.dumps([{**NET[0], "subnetwork": "other"}])})))
    evaluate("v4_tpl_network_interface_missing", F, X, "TEMPLATE_NETWORK",
             execution=ann(lambda a: a.pop("run.googleapis.com/network-interfaces")))
    evaluate("v4_tpl_egress_private_ranges", F, X, "TEMPLATE_NETWORK",
             execution=ann(lambda a: a.update({"run.googleapis.com/vpc-access-egress": "private-ranges-only"})))
    evaluate("v4_tpl_vpc_connector_added", F, X, "TEMPLATE_NETWORK",
             execution=ann(lambda a: a.update({"run.googleapis.com/vpc-access-connector": "x"})))
    evaluate("v4_tpl_cloudsql_added", F, X, "TEMPLATE_NETWORK",
             execution=ann(lambda a: a.update({"run.googleapis.com/cloudsql-instances": "syn:region:pg"})))
    evaluate("v4_binding_static_template_carries_transport", F, "identity", "JOB_IDENTITY",
             binding=lambda b: b["job"]["env"].update(DEPLOYMENT_BINDING_GENERATION="1"))
    evaluate("v4_binding_cpu_not_sanctioned", F, "identity", "JOB_IDENTITY", binding=lambda b: b["job"].update(cpu="4"))
    evaluate("v4_binding_memory_not_sanctioned", F, "identity", "JOB_IDENTITY", binding=lambda b: b["job"].update(memory="32Gi"))
    evaluate("v4_binding_egress_not_sanctioned", F, "identity", "JOB_IDENTITY",
             binding=lambda b: b["job"].update(vpc_egress="private-ranges-only"))
    evaluate("v4_marker_project_missing", F, "marker", "WRONG_EXECUTION", marker=lambda m: m.update(project=None))


def v5_cases(E, w, evaluate, F, A, da, mark, me):
    """Residual gate closure (audit V3). Every invalid or incomplete case stops before the QREL loader."""
    INC, PEN, FA, OK = "AUDIT_INCOMPLETE", "PENDING_AUDIT", "AUDIT_FAIL", "EVALUATED"
    start, done = w.now - timedelta(hours=2), w.now - timedelta(minutes=55)
    t_in = w.now - timedelta(minutes=100)
    BO = "approvals/stage-b-r1/e041r-binding.signed.json"
    pin = lambda ev, o: int(ev["object_versions"][o][0]["metadata"]["generation"])  # noqa: E731
    read_of = lambda ev, o: next(e for e in ev["data_access"] if e["protoPayload"]["resourceName"] == obj(o)  # noqa: E731
                                 and e["protoPayload"]["methodName"] == "storage.objects.get")
    # ---- correction 1: exact object generation
    evaluate("v5_gen_explicit_matching_generation_accepted", OK, qrel_expected=True,
             audit=A(lambda ev: read_of(ev, BO)["protoPayload"].update(request={"generation": str(pin(ev, BO))})))
    evaluate("v5_gen_explicit_wrong_generation_binding_read", F, "audit", FA,
             audit=A(lambda ev: read_of(ev, BO)["protoPayload"].update(request={"generation": "999999"})))
    evaluate("v5_gen_explicit_wrong_generation_corpus_read", F, "audit", FA,
             audit=A(lambda ev: read_of(ev, CORPUS[0])["protoPayload"].update(request={"generation": str(pin(ev, CORPUS[0]) + 1)})))
    def with_request(entry, generation):
        entry["protoPayload"]["request"] = {"generation": generation}
        return entry
    evaluate("v5_gen_denied_attempt_wrong_generation", F, "audit", FA, audit=da(lambda d: d.append(
        with_request(log(t_in, SA, "storage.objects.get", obj(INPUT_PINS), status={"code": 5}), "1"))))
    evaluate("v5_gen_malformed_explicit_generation", F, "audit", INC,
             audit=A(lambda ev: read_of(ev, BO)["protoPayload"].update(request={"generation": "latest"})))
    evaluate("v5_gen_missing_without_version_listing", F, "audit", INC, audit=A(lambda ev: ev["object_versions"].pop(BO)))
    evaluate("v5_gen_missing_other_generation_exists", F, "audit", INC, audit=A(lambda ev: ev["object_versions"][BO].append(
        {"metadata": {"generation": "17", "timeCreated": z(start - timedelta(days=3))}})))
    evaluate("v5_gen_explicit_match_suffices_when_other_generation_exists", OK, qrel_expected=True, audit=A(lambda ev: (
        ev["object_versions"][BO].append({"metadata": {"generation": "17", "timeCreated": z(start - timedelta(days=3))}}),
        read_of(ev, BO)["protoPayload"].update(request={"generation": str(pin(ev, BO))}))))
    evaluate("v5_gen_pinned_generation_absent_from_listing", F, "audit", INC, audit=A(lambda ev: ev["object_versions"].__setitem__(
        BO, [{"metadata": {"generation": "17", "timeCreated": z(start - timedelta(days=3))}}])))
    evaluate("v5_gen_pinned_created_after_start", F, "audit", INC, audit=A(lambda ev: ev["object_versions"][BO][0]["metadata"].update(
        timeCreated=z(start + timedelta(minutes=1)))))
    evaluate("v5_gen_version_change_event_in_export", F, "audit", INC, audit=da(lambda d: d.append(
        log(start - timedelta(minutes=3), OPERATOR, "storage.objects.create", obj("approvals/stage-b-r1/pipeline.json")))))
    evaluate("v5_gen_listing_shape_invalid", F, "audit", INC, audit=A(lambda ev: ev["object_versions"].__setitem__(BO, [{"x": 1}])))
    evaluate("v5_gen_listing_collector_partial", F, "audit", INC,
             audit=A(lambda ev: ev["collector"]["object_versions"].update(status="PARTIAL")))
    evaluate("v5_gen_live_ledger_refresh_explicit_new_generation", OK, qrel_expected=True, audit=A(lambda ev: (
        add_version(ev, 43, mark - timedelta(minutes=10), [("ALLOWLIST", "unrelated-id")]),
        ev["data_access"].append(with_request(log(mark - timedelta(minutes=9), SA, "storage.objects.get", obj(LEDGER)), "43")))))
    evaluate("v5_gen_unrelated_object_generation_change_ignored", OK, qrel_expected=True, audit=da(lambda d: d.append(
        log(start - timedelta(minutes=3), OPERATOR, "storage.objects.create", obj("syn/unrelated/notes.json")))))
    # ---- correction 2: authoritative RunJob
    rj = lambda f: A(lambda ev: f(ev["admin_activity"][0]["protoPayload"]))  # noqa: E731
    evaluate("v5_runjob_valid_with_authorization_info", OK, qrel_expected=True,
             audit=rj(lambda p: p.update(authorizationInfo=[{"permission": "run.jobs.run", "granted": True,
                                                              "resource": "namespaces/syn-project/jobs/syn-job"}])))
    evaluate("v5_runjob_wrong_service", F, "audit", INC, audit=rj(lambda p: p.update(serviceName="not-run.synthetic")))
    evaluate("v5_runjob_service_missing", F, "audit", INC, audit=rj(lambda p: p.pop("serviceName")))
    evaluate("v5_runjob_method_not_exact", F, "audit", INC, audit=rj(lambda p: p.update(methodName="synthetic.Jobs.RunJob")))
    evaluate("v5_runjob_failed_operation", F, "audit", INC, audit=rj(lambda p: p.update(status={"code": 9})))
    evaluate("v5_runjob_wrong_execution", F, "audit", INC, audit=rj(lambda p: p.update(response={"metadata": {"name": "syn-e041r-x9"}})))
    evaluate("v5_runjob_unauthorized_principal", F, "audit", FA,
             audit=rj(lambda p: p["authenticationInfo"].update(principalEmail="intruder@example")))
    evaluate("v5_runjob_principal_is_job_service_account", F, "audit", FA,
             audit=rj(lambda p: p["authenticationInfo"].update(principalEmail=SA)))
    evaluate("v5_runjob_principal_missing", F, "audit", INC, audit=rj(lambda p: p.pop("authenticationInfo")))
    evaluate("v5_runjob_with_overrides", F, "audit", FA,
             audit=rj(lambda p: p.update(authorizationInfo=[{"permission": "run.jobs.runWithOverrides", "granted": True}])))
    evaluate("v5_runjob_principals_not_pinned", F, "audit", INC,
             ctx_=E.Context("synthetic", dict(w.c, run_principals_sha256=[]), me))
    rep_ = evaluate("v5_runjob_lookalike_reported_not_used", OK, qrel_expected=True, audit=A(lambda ev: ev["admin_activity"].append(
        log(start - timedelta(seconds=20), OPERATOR, "google.cloud.run.v1.Jobs.RunJob", "namespaces/syn-project/jobs/syn-job",
            "not-run.synthetic", response_name=EX_NAME))))
    assert rep_["post_run_audit"]["reported"]["runjob_lookalikes"], rep_["post_run_audit"]
    # ---- correction 3: per-export collection-start watermark
    col = lambda k, **kw: A(lambda ev: ev["collector"][k].update(**{a: (v.isoformat() if isinstance(v, datetime) else v)  # noqa: E731
                                                                   for a, v in kw.items()}))
    early = w.now - timedelta(minutes=39)
    evaluate("v5_wm_both_queries_started_before_watermark", F, "audit", PEN,
             audit=A(lambda ev: [ev["collector"][k].update(started_utc=early.isoformat()) for k in ("data_access", "admin_activity")]))
    evaluate("v5_wm_data_access_started_early_only", F, "audit", PEN, audit=col("data_access", started_utc=early))
    evaluate("v5_wm_admin_started_early_only", F, "audit", PEN, audit=col("admin_activity", started_utc=early))
    evaluate("v5_wm_data_access_before_listing_grace", F, "audit", PEN,
             audit=col("data_access", started_utc=w.now - timedelta(minutes=22)))
    evaluate("v5_wm_query_start_missing", F, "audit", INC, audit=A(lambda ev: ev["collector"]["data_access"].pop("started_utc")))
    evaluate("v5_wm_query_completion_missing", F, "audit", INC,
             audit=A(lambda ev: ev["collector"]["admin_activity"].pop("completed_utc")))
    evaluate("v5_wm_start_after_completion", F, "audit", INC,
             audit=col("data_access", started_utc=w.now - timedelta(minutes=5), completed_utc=w.now - timedelta(minutes=6)))
    evaluate("v5_wm_completion_after_bundle", F, "audit", INC,
             audit=A(lambda ev: ev.update(collected_utc=(w.now - timedelta(minutes=9, seconds=30)).isoformat())))
    evaluate("v5_wm_timestamp_naive", F, "audit", INC, audit=col("data_access", started_utc="2026-12-20T00:00:00"))
    evaluate("v5_wm_listing_before_observation_end", F, "audit", PEN,
             audit=col("object_versions", started_utc=done - timedelta(minutes=1)))
    evaluate("v5_wm_ledger_listing_before_observation_end", F, "audit", PEN,
             audit=col("ledger", started_utc=done - timedelta(minutes=1)))
    evaluate("v5_wm_window_does_not_cover_listing", F, "audit", INC,
             audit=col("object_versions", completed_utc=done + timedelta(minutes=6)))
    evaluate("v5_wm_requested_window_differs", F, "audit", INC,
             audit=A(lambda ev: ev["collector"]["data_access"].update(requested_window={"start": "x", "end": "y"})))
    evaluate("v5_wm_collector_digest_mismatch", F, "audit", INC,
             audit=after(lambda ev: ev["collector"]["data_access"].update(sha256="0" * 64)))
    evaluate("v5_wm_listing_digest_mismatch", F, "audit", INC,
             audit=after(lambda ev: ev["collector"]["object_versions"].update(sha256={})))
    evaluate("v5_wm_truncated_pages", F, "audit", INC, audit=col("admin_activity", truncated=True))
    evaluate("v5_wm_retrieval_error", F, "audit", INC, audit=col("data_access", status="COLLECTOR_FAILED"))
    evaluate("v5_wm_received_after_query_completion", F, "audit", INC,
             audit=da(lambda d: d[0].update(receiveTimestamp=z(w.now - timedelta(minutes=5)))))
    evaluate("v5_wm_recollected_after_watermark", OK, qrel_expected=True, audit=A(lambda ev: [ev["collector"][k].update(
        started_utc=(w.now - timedelta(minutes=3)).isoformat(), completed_utc=(w.now - timedelta(minutes=2)).isoformat())
        for k in ("data_access", "admin_activity")]))


def harness_row_conformance(E, w):
    """Drift guard: one row shaped by the REAL harness code (measurement.QueryClock, reranker.rerank_query with a fake scorer,
    the exp_gcp.run_queries row assembly) must pass check_row. Harness path: $SL26_HARNESS or the remediation worktree."""
    import os
    import sys
    h = Path(os.environ.get("SL26_HARNESS", r"D:\VSC\Đồ án 2026\ScholarLens-StageA-Remediation\research\stage_a_harness"))
    if not (h / "reranker.py").exists():
        return {"case": "harness_row_conformance", "status": "SKIPPED_NO_HARNESS", "pass": False}
    sys.path.insert(0, str(h))
    import measurement
    import reranker as RR
    q = w.qids[0]
    ids = w.ids[q]
    dense = [(cid, 0.9 - i * 1e-3) for i, cid in enumerate(ids)]
    clock = measurement.QueryClock()
    for stage in ("policy_pre", "encode", "dense", "authorize", "policy_post"):
        with clock.stage(stage):
            pass
    control_latency = clock.record()
    with clock.stage("rerank"):
        tr = RR.rerank_query("synthetic?", dense, {cid: "synthetic text " + cid for cid in ids},
                             lambda question, passages, timing: [float(len(p) % 7) + i * 1e-3 for i, p in enumerate(passages)],
                             lambda step: None)
    tr["timing"]["hydrate_ms"] = 0.1
    tr["pairs_truncated"] = 0
    tr["timing"]["diagnostic_ms"] = 0.1
    top = [{"chunk_id": cid, "document_id": w.doc_of[cid], "cosine": s} for cid, s in dense]
    ranked = [{**r, "document_id": w.doc_of[r["chunk_id"]]} for r in tr["chunk_top50"]]
    row = {"qid": q, "status": "OK", "retrieval_mode": "dense", "chunk_top50": top, "chunk_top10": top[:10],
           "union_chunk_depth": 50, "latency_ms": clock.record(), "control_latency_ms": control_latency,
           "rerank": {"spec_sha256": RR.SPEC_SHA256, "chunk_top50": ranked, "chunk_top10": ranked[:10],
                      **{k: tr[k] for k in ("membership_sha256", "pairs", "pairs_truncated", "ties", "timing")}},
           "query_tokens_before_truncation": 9}
    row = json.loads(json.dumps(row))
    try:
        E.check_row(row, w.doc_of)
        return {"case": "harness_row_conformance", "status": "CONFORMS", "pass": True}
    except E.IntegrityFailure as e:
        return {"case": "harness_row_conformance", "status": "DRIFT", "code": e.code, "detail": e.detail, "pass": False}

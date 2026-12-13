"""E000@GCP inference runtime (research venv, PYTHONPATH=/app/src:/opt/harness, application network guard on).

Reuses the official local E000 runner (phase11_research_initialization/e000_execution.py, source 45816586) for
the build, seal, read-back and the query loop, with three Stage A differences:
  * inputs come from a staging directory filled by driver.py from pinned GCS generations (bytes re-verified here);
  * QREL and Gold answers are NOT inputs: queries.jsonl holds only qid, question, groups. Rankings are written
    without judgments; evaluation runs separately (local, frozen QREL projection, e000_metrics.py);
  * trust anchor and revocation ledger are read from authoritative objects outside the checkpoint.

Modes: real      exact owner-signed E000 epoch-8 payload; every binding is a constant below.
       synthetic synthetic corpus/catalog/approvals signed with a synthetic key (never the owner key), plus the
                 negative suite. The synthetic path runs the same functions as the real path.
Prints one JSON line; never prints corpus text, credentials or query text."""

import argparse
import base64
import hashlib
import json
import math
import os
import platform
import secrets
import subprocess
import sys
import traceback
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean, quantiles
from time import perf_counter, process_time

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")

import psutil  # noqa: E402
import psycopg  # noqa: E402
import torch  # noqa: E402
from psycopg import sql  # noqa: E402
from psycopg.conninfo import conninfo_to_dict, make_conninfo  # noqa: E402

from sarag.adapters.blobstore import LocalBlobStore  # noqa: E402
from sarag.adapters.gold import NAMESPACES, GoldBinding, GoldCatalog, GoldDenied  # noqa: E402
from sarag.adapters.gold_release import HISTORICAL_V1, load_gold_catalogs, reconstruct_local_gold_marker  # noqa: E402
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter  # noqa: E402
from sarag.app.pg_rag import IndexBindingError, PgRag  # noqa: E402
from sarag.contracts.ids import canonical_json, sha256_hex  # noqa: E402
from sarag.jobs.admission import AdmissionDenied, AllowlistPayload, ApprovalPolicy, trusted_keys, verify_allowlist  # noqa: E402
from sarag.jobs.approve import approve_seal  # noqa: E402
from sarag.jobs.elt import run_elt  # noqa: E402
from sarag.jobs.gold_integration import integration_controls, manifest_bytes  # noqa: E402
from sarag.pipeline.chunkers import Segment, make_chunker  # noqa: E402
from sarag.pipeline.config import ChunkingConfig, EmbeddingConfig, RetrievalSettings  # noqa: E402
from sarag.pipeline.embedding import LocalModelEmbedder  # noqa: E402
from sarag.storage.postgres import PgIndexSearch, RagRepository, bootstrap_runtime_roles, connect, index_identity, migrate  # noqa: E402

CANDIDATE = "45816586d0f2899735f9fd7123539e7abd759eee"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
OWNER_KEY_ID = "owner-research-v1"
OWNER_FINGERPRINT = "76b97f1cdcfd95d73cf02c0998bde331586fa350635718d2c7f4d87d01ceb35a"
REAL = {  # owner-approved E000@GCP payload (packet 11, brief 09/12 §10); nothing here is configurable at runtime
    "payload_sha256": "fe6c746eee54e18e65061a95f7d77eaf50a3994e9356375f5de293be58e429f6",
    "allowlist_id": "sl26-gcp-e000-fixed-e5s-extended-v1-gcpresearch",
    "index_id": "sl26-gcp-e000-fixed-e5s-extended-v1",
    "manifest_sha256": "f777e6a8774d77961f8197260c6af6800510ef2718477f96746908d214ca6556",
    "pipeline_config_hash": "08ac13edf0f84d87f5201a890c3734b5b0ce202448e92715db6deec75d9e2d44",
    "corpus_label": "gold-sl26-historical-eval-frozen-v1-sanitized-extended",
    "epoch": 8, "documents": 105, "queries": 73,
}
QUERY_KEYS = {"qid", "question", "groups"}
TOP_LEVEL = {"approval.signed.json", "trust.json", "ledger.json", "pipeline.json", "queries.jsonl"}
REAL_CATALOG = {"GOLD_SYNC_RECEIPTS.json", "SNAPSHOT_MANIFEST.json", "OWNER_APPROVAL_RECORD.json", "SourceManifest.jsonl",
                "SOURCE_APPROVAL_BINDINGS.jsonl", "ELT_SANITIZED_HANDOFF_MAPPING.jsonl", "LINEAGE.json", "config/strict.json",
                "config/extended.json"}  # release controls only (load_gold_catalogs): no evaluation files, no RAW
SYNTHETIC_ONLY = {"synthetic_expect.json", "negatives/expired.signed.json", "negatives/untrusted.signed.json",
                  "negatives/revoked_target.signed.json", "negatives/unsealed.signed.json"}
WARMUPS = ("synthetic search warmup", "kiểm tra truy vấn khởi động", "synthetic final warmup")
ROLE_KINDS = ("app", "rag", "reader", "approver")


def save(path, data):
    path.write_text(json.dumps(data, indent=1, sort_keys=True, default=str), "utf-8")


def stats(values):
    if not values:
        return None
    percent = quantiles(values, n=100, method="inclusive") if len(values) > 1 else [values[0]] * 99
    return {"count": len(values), "min": min(values), "max": max(values), "mean": mean(values), "p50": percent[49], "p95": percent[94]}


def memory():
    info, ram = psutil.Process().memory_info(), psutil.virtual_memory()
    return {"rss_bytes": info.rss, "system_available_bytes": ram.available, "system_total_bytes": ram.total}


def outcome(fn):
    try:
        fn()
        return "ALLOWED"
    except psycopg.errors.InsufficientPrivilege:
        return "DENIED_PRIVILEGE"
    except AdmissionDenied as e:
        return f"DENIED_{getattr(e, 'code', 'ADMISSION')}"
    except GoldDenied as e:
        return f"DENIED_{e}"
    except IndexBindingError as e:
        return f"DENIED_{e}"
    except psycopg.OperationalError as e:
        return "DENIED_CONNECT" if "permission denied" in str(e) or "not permitted" in str(e) else f"ERROR_{type(e).__name__}"
    except psycopg.Error as e:
        return f"BLOCKED_{type(e).__name__}"
    except AssertionError as e:
        return f"REFUSED_{str(e)[:80]}"
    except Exception as e:  # noqa: BLE001 - anything else is an unexpected path, never counted as a denial
        return f"ERROR_{type(e).__name__}"


def url_with(base, **kw):
    return make_conninfo(**(conninfo_to_dict(base) | kw))


# ---------------------------------------------------------------- profile (GCP-CPU-V1/bench-v1, frozen)
def pin_cpu():
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    return {"torch_threads": torch.get_num_threads(), "torch_interop_threads": torch.get_num_interop_threads(),
            "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"), "MKL_NUM_THREADS": os.environ.get("MKL_NUM_THREADS"),
            "os_cpu_count": os.cpu_count(), "sched_affinity": len(os.sched_getaffinity(0)),
            "torch_version": torch.__version__, "tf32_matmul": torch.backends.cuda.matmul.allow_tf32,
            "cpu_model": next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                               if l.startswith("model name")), None),
            "platform": platform.platform(), "python": platform.python_version()}


# ---------------------------------------------------------------- trust, approval, catalog
def check_inventory(inputs, mode):
    """Exact input inventory: anything else (QREL, Gold answers, Validation/Test, RAW, extra files) stops the run."""
    names = {p.relative_to(inputs).as_posix() for p in inputs.rglob("*") if p.is_file()}
    catalog = {f"catalog/{n}" for n in (REAL_CATALOG if mode == "real" else {"synthetic_catalog.json"})}
    allowed = TOP_LEVEL | catalog | (SYNTHETIC_ONLY if mode == "synthetic" else set())
    corpus = {n for n in names if n.startswith("corpus/")}
    extra = sorted(names - allowed - corpus)
    if extra:
        raise AssertionError(f"unexpected staged inputs: {extra[:5]}")
    if not ((TOP_LEVEL | catalog) <= names):
        raise AssertionError("missing staged inputs")
    if not (all(n.startswith("corpus/sanitized-extended/") and n.endswith(".json") for n in corpus)):
        raise AssertionError("corpus outside namespace")
    return sorted(names)


def load_trust(inputs, mode):
    doc = json.loads((inputs / "trust.json").read_bytes())
    if not (doc.get("schema") == "sl26-trust-anchor-v1" and doc["keys"]):
        raise AssertionError("trust anchor schema")
    keys = {}
    for entry in doc["keys"]:
        kid, pub = entry.split("=", 1)
        fp = sha256_hex(base64.urlsafe_b64decode(pub + "=" * (-len(pub) % 4)))
        keys[kid] = fp
    if mode == "real":
        if not (keys == {OWNER_KEY_ID: OWNER_FINGERPRINT}):
            raise AssertionError("real mode trusts exactly the owner key with the pinned fingerprint")
    else:
        if not (all(k.startswith("synthetic-") for k in keys) and OWNER_FINGERPRINT not in keys.values()):
            raise AssertionError("synthetic mode never trusts the owner key")
    return trusted_keys(",".join(doc["keys"])), keys


def load_catalog(inputs, mode, expect):
    if mode == "real":
        root = inputs / "catalog"
        marker = reconstruct_local_gold_marker((root / "GOLD_SYNC_RECEIPTS.json").read_bytes())
        return load_gold_catalogs(root, marker, HISTORICAL_V1.marker_generation)["EXTENDED_INTERNAL"]
    spec = json.loads((inputs / "catalog" / "synthetic_catalog.json").read_bytes())
    if not (spec["snapshot_version"].startswith("synthetic-")):
        raise AssertionError("synthetic catalog must be labelled synthetic")
    bindings = {d["document_id"]: GoldBinding(**d) for d in spec["bindings"]}
    return GoldCatalog(spec["snapshot_version"], "EXTENDED_INTERNAL", spec["approval_digest"], bindings)


def e000_config(base):
    return base.model_copy(update={
        "pipeline_id": "e000-fixed-dense-multilingual-e5-small-extended",
        "chunking": ChunkingConfig(strategy="fixed_size", size_chars=1200, overlap_chars=0),
        "embedding": EmbeddingConfig(provider="sentence_transformers", model_id="intfloat/multilingual-e5-small", revision=REVISION,
                                     dimension=384, max_seq_length=512, query_prefix="query: ", passage_prefix="passage: ", batch_size=4),
        "retrieval": RetrievalSettings(mode="dense", dense_k=50, top_k=10),
    })


def controls(inputs, mode, keys, expect):
    """Every binding is recomputed from the catalog and compared with the signed payload and staged bytes."""
    envelope = (inputs / "approval.signed.json").read_bytes()
    catalog = load_catalog(inputs, mode, expect)
    owner = verify_allowlist(envelope, keys, corpus_label=expect["corpus_label"], min_epoch=expect["epoch"])
    p = owner.payload
    if not (owner.digest == expect["payload_sha256"]):
        raise AssertionError("signed payload digest")
    if not (p.allowlist_id == expect["allowlist_id"] and p.approval_epoch == expect["epoch"]):
        raise AssertionError()
    if not (p.corpus_label == catalog.elt_corpus_label == expect["corpus_label"]):
        raise AssertionError()
    if not (p.corpus_class == "research" and p.remote_embedding is None and p.namespace == "sanitized-extended/"):
        raise AssertionError()
    manifest, base, original = integration_controls(catalog, issued_at=p.issued_at, expires_at=p.expires_at, epoch=expect["epoch"])
    raw_manifest = (inputs / "corpus" / p.binding.manifest_key).read_bytes()
    if not (raw_manifest == manifest_bytes(manifest)):
        raise AssertionError("staged manifest differs from the catalog-derived manifest")
    if not (sha256_hex(raw_manifest) == p.binding.manifest_sha256 == expect["manifest_sha256"]):
        raise AssertionError()
    if not (len(manifest.documents) == expect["documents"] == len(p.entries)):
        raise AssertionError()
    if not (p.entries == original.entries and p.parsers == original.parsers):
        raise AssertionError()
    if not (p.binding.manifest_key == original.binding.manifest_key):
        raise AssertionError()
    config = e000_config(base)
    if not ((inputs / "pipeline.json").read_bytes() == canonical_json(config.model_dump(mode="json"))):
        raise AssertionError("pipeline bytes")
    if not (config.config_hash == p.binding.pipeline_config_hash == expect["pipeline_config_hash"]):
        raise AssertionError()
    if not (p.binding.index_id == expect["index_id"]):
        raise AssertionError()
    owner.check_run(manifest_key=p.binding.manifest_key, manifest_sha256=sha256_hex(raw_manifest), corpus_label=p.corpus_label,
                    pipeline_config_hash=config.config_hash, index_id=p.binding.index_id)
    return envelope, catalog, manifest, raw_manifest, config, owner


# ---------------------------------------------------------------- database (same layout as the local runner)
def setup_cluster(admin):
    migrator_pw = secrets.token_hex(24)
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(sql.SQL("CREATE ROLE sl_migrator LOGIN CREATEROLE PASSWORD {}").format(sql.Literal(migrator_pw)))
        c.execute("REVOKE CONNECT, TEMPORARY ON DATABASE postgres, template1 FROM PUBLIC")
    return migrator_pw


def setup_db(admin_url, migrator_password, name):
    """Copy of local_elt_pilot_phase10b/run_approved_local_hust_integration.setup_db (used by e000_execution.py)."""
    roles = {kind: f"sl_{kind}_{name}" for kind in ROLE_KINDS}
    passwords = {kind: secrets.token_hex(24) for kind in roles}
    with connect(admin_url) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {} OWNER sl_migrator TEMPLATE template0").format(sql.Identifier(name)))
    spec = conninfo_to_dict(admin_url) | {"dbname": name}
    with connect(make_conninfo(**spec)) as conn:
        conn.execute("CREATE EXTENSION vector")
    migrator = make_conninfo(**(spec | {"user": "sl_migrator", "password": migrator_password}))
    with connect(migrator) as conn:
        conn.execute("CREATE TABLE public.web_schema_migrations (name text PRIMARY KEY)")
        env = conn.execute("SELECT current_setting('server_version'), extversion FROM pg_extension WHERE extname = 'vector'").fetchone()
        if not (env[0].split()[0] == "17.12" and env[1] == "0.8.7"):
            raise AssertionError()
    applied = migrate(migrator)
    if not ([m[:4] for m in applied] == [f"000{i}" for i in range(1, 9)]):
        raise AssertionError()
    bootstrap_runtime_roles(migrator, **{f"{kind}_role": role for kind, role in roles.items()},
                            **{f"{kind}_password": pw for kind, pw in passwords.items()}, restrict_connect=True)
    urls = {kind: make_conninfo(**(spec | {"user": role, "password": passwords[kind]})) for kind, role in roles.items()}
    return urls, migrator, roles, {"postgres": env[0], "pgvector": env[1], "migrations": applied}


def apply_live_ledger(migrator, ledger):
    """Authoritative live ledger (outside any checkpoint) applied append-only by the operator role."""
    with psycopg.connect(migrator, autocommit=True) as m:
        have = {(k, v) for k, v in m.execute("SELECT kind, value FROM rag.approval_revocations").fetchall()}
        applied = []
        for e in ledger["entries"]:
            if (e["kind"], str(e["value"])) not in have:
                m.execute("INSERT INTO rag.approval_revocations(kind,value,reason) VALUES(%s,%s,%s)",
                          (e["kind"], str(e["value"]), e.get("reason", "live ledger")))
                applied.append([e["kind"], str(e["value"])])
    return applied


def stage(inputs, work, catalog, manifest, raw_manifest, owner, repo):
    """Local stage() with the staged GCS bytes as source; same allowlist/catalog checks, bytes re-hashed."""
    binding = owner.payload.binding
    manifest_path = work / binding.manifest_key
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_bytes(raw_manifest)
    policy = ApprovalPolicy(owner, source=repo)
    parser = GoldJsonImporter(catalog)
    for doc in manifest.documents:
        policy.assert_active()
        catalog.authorize(catalog.request(doc.document_id))
        entry = owner.check(document_id=doc.document_id, input_ref=doc.raw_key, sha256=doc.sha256, edition=doc.metadata.edition,
                            mime=doc.mime, admission=doc.admission, parser=owner.payload.parsers[doc.mime])
        file = work / entry.input_ref
        if not (file.parent == manifest_path.parent):
            raise AssertionError()
        data = (inputs / "corpus" / entry.input_ref).read_bytes()
        if not (sha256_hex(data) == entry.sha256):
            raise AssertionError(f"sha256 mismatch {entry.document_id}")
        file.write_bytes(data)
    if not (len(list(manifest_path.parent.iterdir())) == len(manifest.documents) + 1):
        raise AssertionError()
    return GoldEltInputStore(work, catalog, binding.manifest_key), parser


# ---------------------------------------------------------------- build + seal + independent read-back
def build(inputs, work, ctl, keys, admin, migrator_pw, ledger, receipt, expect):
    envelope, catalog, manifest, raw_manifest, config, owner = ctl
    binding = owner.payload.binding
    ev = receipt["index"] = {"index_id": binding.index_id, "state": "STARTED"}
    urls, migrator, roles, environment = setup_db(admin, migrator_pw, "sl_e000_gcp")
    ev["live_ledger_applied"] = apply_live_ledger(migrator, ledger)
    derived = work / "derived"
    derived.mkdir(parents=True)
    store = LocalBlobStore(derived)
    with connect(urls["rag"]) as writer:
        repo = RagRepository(writer)
        floor, revoked = repo.revocations()
        ApprovalPolicy(owner, source=repo, min_epoch=expect["epoch"]).assert_active()
        raw, parser = stage(inputs, work / "input", catalog, manifest, raw_manifest, owner, repo)
    ev["revocations_at_start"] = {"floor": floor, "revoked": sorted(revoked)}
    with connect(urls["approver"]) as approver:
        approval = approve_seal(approver, allowlist_bytes=envelope, keys=keys, manifest_bytes=raw_manifest,
                                manifest_key=binding.manifest_key, config=config, index_id=binding.index_id, min_epoch=expect["epoch"])
    if not (approval.recorded and approval.documents == len(catalog.bindings)):
        raise AssertionError()
    timings, failures = {"embedding_milliseconds": []}, []

    def log(level, event, **fields):
        if event == "embed DONE":
            timings["embedding_milliseconds"].append(fields["ms"])
        if level in ("ERROR", "WARNING"):
            failures.append({k: v for k, v in fields.items() if k in ("document_id", "step", "reason", "error")})

    model = LocalModelEmbedder(config.embedding)
    before, started, cpu = memory(), perf_counter(), process_time()
    with connect(urls["rag"]) as writer:
        repo = RagRepository(writer)
        run = run_elt(store=store, raw_store=raw, repo=repo, manifest_key=binding.manifest_key, config=config, embedder=model,
                      index_id=binding.index_id, allowlist=owner, policy=ApprovalPolicy(owner, source=repo, min_epoch=expect["epoch"]),
                      parsers={"application/json": parser}, log=log)
    timings["total_elapsed_seconds"] = perf_counter() - started
    timings["process_cpu_seconds"] = process_time() - cpu
    timings["embed_stage_seconds_rounded"] = sum(timings.pop("embedding_milliseconds")) / 1000
    ev.update(run=asdict(run), failures=failures)
    if not (run.status == "SUCCEEDED" and run.index_state == "SEALED"):
        raise AssertionError()
    if not (run.counts["documents:indexed"] == len(manifest.documents)):
        raise AssertionError()
    inner = model._inner
    if not (inner is not None and inner._model.device.type == "cpu"):
        raise AssertionError()
    pkey = owner.payload.parsers["application/json"]
    ids, docs, chunk_lengths, token_lengths = set(), set(catalog.bindings), [], []
    with connect(urls["reader"]) as conn:
        reader = PgIndexSearch(conn, binding.index_id)
        if not (reader.state == "SEALED" and reader.corpus_label == owner.payload.corpus_label):
            raise AssertionError()
        if not (reader.binding_sha256 == approval.binding_sha256):
            raise AssertionError()
        if not (reader.binding["manifest_sha256"] == binding.manifest_sha256):
            raise AssertionError()
        if not (reader.binding["pipeline_config_hash"] == config.config_hash):
            raise AssertionError()
        if not (reader.binding["namespace"] == owner.payload.namespace):
            raise AssertionError()
        if not (reader.model_key == config.embedding.model_key and reader._dim == 384):
            raise AssertionError()
        if not (reader.member_digest is not None and reader.member_digest == reader.members_digest_now()):
            raise AssertionError()
        if not (reader.content_digest is not None and reader.content_digest == reader.content_digest_now()):
            raise AssertionError()
        registry = {row[0]: row[1:] for row in conn.execute(
            "SELECT d.document_id,d.source_sha256,d.metadata,s.parser_key,m.added_run::text FROM rag.index_members m"
            " JOIN rag.chunk_sets s USING(chunk_set_id) JOIN rag.documents d USING(document_id) WHERE m.index_id=%s", (binding.index_id,))}
        if not (set(registry) == docs and len(registry) == len(manifest.documents)):
            raise AssertionError()
        chunker = make_chunker(config.chunking)
        for doc in manifest.documents:
            if not (registry[doc.document_id] == (doc.sha256, doc.metadata.model_dump(mode="json", exclude_none=True), pkey, run.run_id)):
                raise AssertionError()
            segments = parser.import_segments((work / "input" / doc.raw_key).read_bytes(), doc.document_id)
            body = store.read(f"parsed/{doc.sha256}/{pkey}.json")
            if not (json.loads(body)["segments"] == segments):
                raise AssertionError()
            chunks = chunker.chunk(doc.document_id, pkey, [Segment(s["text"], s["locator"], s["kind"], tuple(s["section_path"])) for s in segments])
            expected = {c.chunk_id: c for c in chunks}
            if not (expected and not ids.intersection(expected)):
                raise AssertionError()
            if not (reader.authorize(list(expected), [doc.document_id]) == (set(expected), {doc.document_id})):
                raise AssertionError()
            if not (reader.hydrate(list(expected)) == expected):
                raise AssertionError()
            ids.update(expected)
            chunk_lengths.extend(len(c.text) for c in chunks)
            token_lengths.extend(len(t) for t in inner._model.tokenizer([config.embedding.passage_prefix + c.text for c in chunks],
                                                                         truncation=False)["input_ids"])
        vectors = conn.execute(
            "SELECT e.chunk_id,vector_dims(e.embedding),vector_norm(e.embedding),e.embedding::text FROM rag.chunk_embeddings e"
            " JOIN rag.chunks c USING(chunk_id) JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s AND e.model_key=%s"
            " ORDER BY e.chunk_id", (binding.index_id, reader.model_key)).fetchall()
        if not (len(vectors) == len(ids) and {v[0] for v in vectors} == ids):
            raise AssertionError()
        if not (all(n == 384 and math.isfinite(norm) and abs(norm - 1) < 1e-6 for _, n, norm, _ in vectors)):
            raise AssertionError()
        if not (inner.embedded_inputs == len(ids)):
            raise AssertionError()
        if not (inner.truncated_inputs == sum(n > 512 for n in token_lengths)):
            raise AssertionError()
        with (work / "chunk_vectors.jsonl").open("w", encoding="utf-8") as out:
            for cid, _, norm, text in vectors:
                out.write(json.dumps({"chunk_id": cid, "norm": norm, "embedding": json.loads(text)}) + "\n")
        identity = index_identity(reader.binding_sha256, reader.member_digest)
        ev.update({
            "state": "SEALED_VERIFIED", "index_identity": identity, "binding_sha256": reader.binding_sha256,
            "member_digest": reader.member_digest, "content_digest": reader.content_digest, "documents": len(docs), "chunks": len(ids),
            "vectors": len(vectors), "model_key": reader.model_key, "manifest_sha256": binding.manifest_sha256,
            "chunk_ids_sha256": sha256_hex(canonical_json(sorted(ids))), "sanitized_locator_round_trip": "EXACT",
            "signature_sha256": sha256_hex(envelope), "owner_payload_sha256": owner.digest, "environment": environment, "timing": timings,
            "chunk_characters": stats(chunk_lengths), "document_input_tokens": stats(token_lengths),
            "truncated_chunks": inner.truncated_inputs, "memory_before": before, "memory_after": memory(),
            "database_bytes": conn.execute("SELECT pg_database_size(current_database())").fetchone()[0],
        })
    return urls, migrator, roles, docs, model, owner, approval


# ---------------------------------------------------------------- query loop (no QREL in this process)
def load_queries(inputs, expect):
    rows = [json.loads(line) for line in (inputs / "queries.jsonl").read_text("utf-8").splitlines() if line.strip()]
    if not (len(rows) == expect["queries"] and len({r["qid"] for r in rows}) == len(rows)):
        raise AssertionError()
    if not (all(set(r) == QUERY_KEYS and r["question"].strip() for r in rows)):
        raise AssertionError("queries carry only qid/question/groups")
    return rows


def run_queries(work, urls, record, model, owner, config, queries, expect):
    rows, latencies, errors = [], [], []
    start_cpu, start_wall, before = process_time(), perf_counter(), memory()
    with (work / "rankings.jsonl").open("xb") as out, connect(urls["reader"]) as conn:
        conn.execute("SET enable_indexscan=off")
        conn.execute("SET enable_bitmapscan=off")
        reader = PgIndexSearch(conn, record["index_id"])
        if not (reader.state == "SEALED" and reader.members_digest_now() == reader.member_digest):
            raise AssertionError()
        if not (reader.content_digest_now() == reader.content_digest == record["content_digest"]):
            raise AssertionError()
        doc_map = dict(conn.execute("SELECT c.chunk_id,c.document_id FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id)"
                                    " WHERE m.index_id=%s", (record["index_id"],)))
        if not (len(doc_map) == record["chunks"]):
            raise AssertionError()
        depth = min(50, len(doc_map))
        policy = ApprovalPolicy(owner, source=RagRepository(conn), min_epoch=expect["epoch"])
        policy.assert_active()
        for warm in WARMUPS:  # untimed
            if not (len(reader.search_dense(model.embed_query(warm), 50)) == depth):
                raise AssertionError()
        qvec = (work / "query_vectors.jsonl").open("w", encoding="utf-8")
        for q in queries:
            try:
                policy.assert_active()
                start = perf_counter()
                vec = model.embed_query(q["question"])
                encoded = perf_counter()
                ranked = reader.search_dense(vec, config.retrieval.dense_k)
                searched = perf_counter()
                if not (len(ranked) == depth and len({cid for cid, _ in ranked}) == len(ranked)):
                    raise AssertionError()
                if not (all(math.isfinite(s) and cid in doc_map for cid, s in ranked)):
                    raise AssertionError()
                if not (all(a[1] >= b[1] for a, b in zip(ranked, ranked[1:]))):
                    raise AssertionError()
                ids = [cid for cid, _ in ranked]
                sources = {doc_map[c] for c in ids}
                if not (reader.authorize(ids, sorted(sources)) == (set(ids), sources)):
                    raise AssertionError()
                policy.assert_active()
                complete = perf_counter()
                tokens = len(model._inner._model.tokenizer([config.embedding.query_prefix + q["question"]], truncation=False)["input_ids"][0])
                chunk_rows = [{"chunk_id": cid, "document_id": doc_map[cid], "cosine": s} for cid, s in ranked]
                row = {"qid": q["qid"], "groups": q["groups"], "status": "OK", "chunk_top50": chunk_rows,
                       "chunk_top10": chunk_rows[:config.retrieval.top_k], "query_tokens_before_truncation": tokens,
                       "latency_ms": {"encode": (encoded - start) * 1000, "sql": (searched - encoded) * 1000,
                                      "encode_search_authorize": (complete - start) * 1000}}
                rows.append(row)
                out.write(canonical_json(row) + b"\n")
                out.flush()
                qvec.write(json.dumps({"qid": q["qid"], "embedding": [float(x) for x in vec]}) + "\n")
            except Exception as error:
                errors.append(f"{q['qid']}:{type(error).__name__}")
                out.write(canonical_json({"qid": q["qid"], "status": "FAILED", "failure_type": type(error).__name__}) + b"\n")
                raise
        qvec.close()
    elapsed, cpu = perf_counter() - start_wall, process_time() - start_cpu
    toks = [r["query_tokens_before_truncation"] for r in rows]
    return {"status": "COMPLETED" if len(rows) == expect["queries"] and not errors else "INCOMPLETE",
            "expected": expect["queries"], "successful": len(rows), "failed": errors, "warmups_untimed": len(WARMUPS),
            "latency_ms": {k: stats([r["latency_ms"][k] for r in rows]) for k in ("encode", "sql", "encode_search_authorize")},
            "query_input_tokens": stats(toks), "truncated_queries": sum(n > 512 for n in toks),
            "wall_seconds": elapsed, "cpu_seconds": cpu, "memory_before": before, "memory_after": memory(),
            "query_mode": "pgvector exact cosine, index/bitmap scans disabled, tie by chunk ID, sequential, warm model",
            "qrel_in_runtime": False}


# ---------------------------------------------------------------- checkpoint export (one MVCC snapshot)
def export_checkpoint(admin, ck, roles, record, owner, approval, envelope, raw_manifest, trusted):
    ck.mkdir()
    subprocess.run(["pg_dump", "-Fc", "--create", "-f", str(ck / "db.dump"), url_with(admin, dbname="sl_e000_gcp")], check=True)
    subprocess.run(["pg_dumpall", "--roles-only", "--no-role-passwords", "-f", str(ck / "roles.sql"), "-d", admin], check=True)
    (ck / "allowlist.signed.json").write_bytes(envelope)
    (ck / "manifest.json").write_bytes(raw_manifest)
    rec = {"checkpoint_kind": "pg_dump_custom_create+roles_only", "database": "sl_e000_gcp", "roles": roles,
           "index": {k: record[k] for k in ("index_id", "binding_sha256", "member_digest", "content_digest", "index_identity",
                                            "chunk_ids_sha256", "chunks")},
           "approval_digest": owner.digest, "allowlist_id": owner.payload.allowlist_id, "seal_binding_sha256": approval.binding_sha256,
           "trusted_key_ids": sorted(trusted), "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ck.iterdir())}}
    (ck / "checkpoint.json").write_text(json.dumps(rec, indent=1, sort_keys=True), "utf-8")
    return rec


def restore_check(admin, ck_dir, rec, trust_keys, live_ledger, expect, config, dbname, revoke_now, before_open=None):
    """Restore a checkpoint (bytes already downloaded by pinned generation) into a new database and open it through the
    serving path after applying the live ledger. revoke_now: live ledger entry that revokes this approval.
    before_open(dbname): optional check that runs right after pg_restore and before any role or reader uses the database;
    it raises to deny (SA-03 document integrity)."""
    ev = {}
    missing = [n for n in rec["files"] if not (ck_dir / n).exists()]
    if missing:
        return {"status": "DENIED_CHECKPOINT_INCOMPLETE", "missing": missing}
    bad = [n for n, h in rec["files"].items() if hashlib.sha256((ck_dir / n).read_bytes()).hexdigest() != h]
    if bad:
        return {"status": "DENIED_CHECKPOINT_TAMPERED", "files": bad}
    subprocess.run(["pg_restore", "--list", str(ck_dir / "db.dump")], check=True, capture_output=True)
    subprocess.run(["psql", "-q", "-v", "ON_ERROR_STOP=0", "-d", admin, "-f", str(ck_dir / "roles.sql")], check=True, capture_output=True)
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {} OWNER sl_migrator TEMPLATE template0").format(sql.Identifier(dbname)))
        c.execute(sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(dbname)))
        c.execute("REVOKE CONNECT, TEMPORARY ON DATABASE postgres, template1 FROM PUBLIC")
    subprocess.run(["pg_restore", "--exit-on-error", "-d", url_with(admin, dbname=dbname), str(ck_dir / "db.dump")], check=True,
                   capture_output=True)
    if before_open is not None:
        before_open(dbname)
    pws = {k: secrets.token_hex(24) for k in rec["roles"]}
    with psycopg.connect(admin, autocommit=True) as c:
        for k, role in rec["roles"].items():
            c.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(pws[k])))
            c.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(dbname), sql.Identifier(role)))
        mig_pw = secrets.token_hex(24)
        c.execute(sql.SQL("ALTER ROLE sl_migrator PASSWORD {}").format(sql.Literal(mig_pw)))
    urls = {k: url_with(admin, dbname=dbname, user=r, password=pws[k]) for k, r in rec["roles"].items()}
    envelope = (ck_dir / "allowlist.signed.json").read_bytes()
    owner = verify_allowlist(envelope, trust_keys, corpus_label=expect["corpus_label"], min_epoch=expect["epoch"])
    ev["signature_live_window"] = owner.digest == rec["approval_digest"]
    with connect(urls["rag"]) as c:
        ev["checkpoint_ledger_only"] = outcome(lambda: ApprovalPolicy(owner, source=RagRepository(c), min_epoch=expect["epoch"]).assert_active())
    ledger = {"entries": list(live_ledger["entries"]) + ([{"kind": "ALLOWLIST", "value": owner.payload.allowlist_id,
                                                           "reason": "synthetic live revocation after restore"}] if revoke_now else [])}
    ev["live_entries_applied"] = apply_live_ledger(url_with(admin, dbname=dbname, user="sl_migrator", password=mig_pw), ledger)
    with connect(urls["rag"]) as c:
        ev["live_policy"] = outcome(lambda: ApprovalPolicy(owner, source=RagRepository(c), min_epoch=expect["epoch"]).assert_active())
    with connect(urls["reader"]) as c:
        s = PgIndexSearch(c, rec["index"]["index_id"])
        ev["identity_matches"] = (s.state == "SEALED" and s.binding_sha256 == rec["index"]["binding_sha256"]
                                  and s.member_digest == rec["index"]["member_digest"] == s.members_digest_now()
                                  and s.content_digest == rec["index"]["content_digest"] == s.content_digest_now()
                                  and index_identity(s.binding_sha256, s.member_digest) == rec["index"]["index_identity"])
    approved = f"{rec['index']['index_id']}@{rec['index']['index_identity']}"
    ev["serving_open"] = outcome(lambda: PgRag(urls["reader"], rec["index"]["index_id"], config, publication_approved_index=approved)._open())
    ev["status"] = "RESTORED"
    return ev


# ---------------------------------------------------------------- synthetic negative suite
def negatives(inputs, keys, ctl, urls, admin, expect, record, config, ck, ck_rec, trust_keys):
    envelope, catalog, manifest, raw_manifest, _, owner = ctl
    p = owner.payload
    neg_dir = inputs / "negatives"
    env_doc = json.loads(envelope)
    sig = env_doc["signature"]["value"]
    env_doc["signature"]["value"] = sig[:5] + ("A" if sig[5] != "A" else "B") + sig[6:]  # one signature character changed
    flip = json.dumps(env_doc).encode()
    other = config.model_copy(update={"embedding": config.embedding.model_copy(update={"revision": "0" * 40})})
    run_kw = dict(manifest_key=p.binding.manifest_key, manifest_sha256=p.binding.manifest_sha256, corpus_label=p.corpus_label,
                  pipeline_config_hash=config.config_hash, index_id=p.binding.index_id)

    def seal(**over):
        def f():
            with connect(urls["approver"]) as c:
                approve_seal(c, **({"allowlist_bytes": envelope, "keys": keys, "manifest_bytes": raw_manifest,
                                    "manifest_key": p.binding.manifest_key, "config": config, "index_id": p.binding.index_id,
                                    "min_epoch": expect["epoch"]} | over))
        return f

    def as_role(kind, stmt, db=None):
        def f():
            with psycopg.connect(url_with(urls[kind], **({"dbname": db} if db else {})), autocommit=True) as c:
                c.execute(stmt)
        return f

    def revoked_target():
        data = (neg_dir / "revoked_target.signed.json").read_bytes()
        v = verify_allowlist(data, keys, corpus_label=p.corpus_label, min_epoch=expect["epoch"])
        with connect(urls["rag"]) as c:
            ApprovalPolicy(v, source=RagRepository(c), min_epoch=expect["epoch"]).assert_active()

    idx = p.binding.index_id
    res = {
        "invalid_signature": outcome(lambda: verify_allowlist(bytes(flip), keys, corpus_label=p.corpus_label, min_epoch=expect["epoch"])),
        "untrusted_key": outcome(lambda: verify_allowlist((neg_dir / "untrusted.signed.json").read_bytes(), keys,
                                                          corpus_label=p.corpus_label, min_epoch=expect["epoch"])),
        "expired_approval": outcome(lambda: verify_allowlist((neg_dir / "expired.signed.json").read_bytes(), keys,
                                                             corpus_label=p.corpus_label, min_epoch=expect["epoch"])),
        "revoked_approval_live_ledger": outcome(revoked_target),
        "wrong_manifest_run": outcome(lambda: owner.check_run(**(run_kw | {"manifest_sha256": "0" * 64}))),
        "wrong_manifest_seal": outcome(seal(manifest_bytes=raw_manifest + b" ")),
        "wrong_model_run": outcome(lambda: owner.check_run(**(run_kw | {"pipeline_config_hash": other.config_hash}))),
        "wrong_model_seal": outcome(seal(config=other)),
        "wrong_index_run": outcome(lambda: owner.check_run(**(run_kw | {"index_id": idx + "-other"}))),
        "wrong_index_seal": outcome(seal(index_id=idx + "-other")),
        "tampered_corpus_object": outcome(lambda: owner.check(document_id=manifest.documents[0].document_id,
                                                              input_ref=manifest.documents[0].raw_key, sha256="0" * 64,
                                                              edition=manifest.documents[0].metadata.edition, mime=manifest.documents[0].mime,
                                                              admission="ADMITTED", parser=p.parsers[manifest.documents[0].mime])),
        "unauthorized_reader_write_chunks": outcome(as_role("reader", "UPDATE rag.chunks SET text=text")),
        "unauthorized_reader_insert_approval": outcome(as_role("reader", "INSERT INTO rag.seal_approvals DEFAULT VALUES")),
        "unauthorized_elt_insert_approval": outcome(as_role("rag", "INSERT INTO rag.seal_approvals DEFAULT VALUES")),
        "unauthorized_elt_insert_revocation": outcome(as_role("rag", "INSERT INTO rag.approval_revocations(kind,value) VALUES('ALLOWLIST','x')")),
        "unauthorized_elt_reopen_index": outcome(as_role("rag", f"UPDATE rag.indexes SET state='BUILDING' WHERE index_id='{idx}'")),
        "unauthorized_approver_write_chunks": outcome(as_role("approver", "UPDATE rag.chunks SET text=text")),
        "unauthorized_app_read_chunks": outcome(as_role("app", "SELECT count(*) FROM rag.chunks")),
        "reader_connect_maintenance_db": outcome(as_role("reader", "SELECT 1", db="postgres")),
    }
    # Unsealed index: a second synthetic approval bound to another index id, built by ELT without the approver seal.
    unsealed_env = (neg_dir / "unsealed.signed.json").read_bytes()
    u = verify_allowlist(unsealed_env, keys, corpus_label=p.corpus_label, min_epoch=expect["epoch"])
    try:
        with connect(urls["rag"]) as c:
            repo = RagRepository(c)
            r2 = run_elt(store=LocalBlobStore(ck.parent / "derived"), raw_store=GoldEltInputStore(ck.parent / "input", catalog,
                         u.payload.binding.manifest_key), repo=repo, manifest_key=u.payload.binding.manifest_key, config=config,
                         embedder=LocalModelEmbedder(config.embedding), index_id=u.payload.binding.index_id, allowlist=u,
                         policy=ApprovalPolicy(u, source=repo, min_epoch=expect["epoch"]),
                         parsers={"application/json": GoldJsonImporter(catalog)}, log=lambda *a, **k: None)
        res["unsealed_build_without_seal"] = f"BUILT_{r2.index_state}"
    except Exception as e:  # noqa: BLE001
        res["unsealed_build_without_seal"] = f"REFUSED_{getattr(e, 'code', type(e).__name__)}"
    res["unsealed_index_open"] = outcome(lambda: PgRag(urls["reader"], u.payload.binding.index_id, config,
                                                       publication_approved_index=f"{u.payload.binding.index_id}@x")._open())
    res["unsealed_index_reader_state"] = outcome(lambda: (_ for _ in ()).throw(AssertionError("not sealed"))
                                                 if PgIndexSearch(connect(urls["reader"]), u.payload.binding.index_id).state != "SEALED" else None)
    # Checkpoint: incomplete and tampered copies of the exported checkpoint are refused before any restore.
    import shutil
    inc = ck.parent / "ck_incomplete"
    shutil.copytree(ck, inc)
    (inc / "roles.sql").unlink()
    res["checkpoint_incomplete"] = restore_check(admin, inc, ck_rec, trust_keys, {"entries": []}, expect, config, "unused1", False)["status"]
    tam = ck.parent / "ck_tampered"
    shutil.copytree(ck, tam)
    with (tam / "db.dump").open("ab") as f:
        f.write(b"\0")
    res["checkpoint_tampered"] = restore_check(admin, tam, ck_rec, trust_keys, {"entries": []}, expect, config, "unused2", False)["status"]
    ok = all(v.startswith(("DENIED", "BLOCKED", "REFUSED")) for k, v in res.items() if k != "unsealed_build_without_seal") \
        and res["unsealed_build_without_seal"] != "BUILT_SEALED"
    return res, ok


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("real", "synthetic"), required=True)
    ap.add_argument("--inputs", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--phase", choices=("run", "restore"), default="run")
    ap.add_argument("--checkpoint", type=Path)
    args = ap.parse_args()
    if args.phase == "restore":
        return restore_main(args)
    if not __debug__:
        raise AssertionError()
    admin = os.environ["E000_ADMIN_URL"]
    if not (conninfo_to_dict(admin)["host"] == "127.0.0.1"):
        raise AssertionError()
    receipt = {"status": "STARTED", "mode": args.mode, "candidate": CANDIDATE, "started_at": datetime.now(UTC).isoformat()}
    receipt["runtime_profile"] = pin_cpu()
    try:
        receipt["input_inventory"] = check_inventory(args.inputs, args.mode)
        expect = REAL if args.mode == "real" else json.loads((args.inputs / "synthetic_expect.json").read_bytes())
        if args.mode == "synthetic":
            if not (expect["payload_sha256"] != REAL["payload_sha256"] and expect["index_id"] != REAL["index_id"]):
                raise AssertionError()
        keys, trusted = load_trust(args.inputs, args.mode)
        receipt["trust_anchor_keys"] = trusted
        ledger = json.loads((args.inputs / "ledger.json").read_bytes())
        if not (ledger.get("schema") == "sl26-revocation-ledger-v1"):
            raise AssertionError()
        receipt["live_ledger_entries"] = ledger["entries"]
        ctl = controls(args.inputs, args.mode, keys, expect)
        receipt["controls"] = "VERIFIED"
        queries = load_queries(args.inputs, expect)
        migrator_pw = setup_cluster(admin)
        urls, migrator, roles, docs, model, owner, approval = build(args.inputs, args.work, ctl, keys, admin, migrator_pw, ledger, receipt, expect)
        receipt["inference"] = run_queries(args.work, urls, receipt["index"], model, owner, ctl[4], queries, expect)
        if not (receipt["inference"]["status"] == "COMPLETED"):
            raise AssertionError()
        ck = args.work / "checkpoint"
        receipt["checkpoint"] = export_checkpoint(admin, ck, roles, receipt["index"], owner, approval, ctl[0], ctl[3], trusted)
        if args.mode == "synthetic":
            receipt["negatives"], neg_ok = negatives(args.inputs, keys, ctl, urls, admin, expect, receipt["index"], ctl[4], ck,
                                                     receipt["checkpoint"], keys)
            if not neg_ok:
                raise AssertionError("negative suite")
        receipt["status"] = "E000_INFERENCE_COMPLETED"
    except Exception as error:  # failure receipt: type and location only
        tb = traceback.extract_tb(error.__traceback__)[-1]
        receipt.update(status="STOPPED_BEFORE_COMPLETION", error_type=type(error).__name__,
                       error_location=f"{Path(tb.filename).name}:{tb.lineno}", error_detail=str(error)[:200])
    finally:
        receipt["finished_at"] = datetime.now(UTC).isoformat()
        save(args.out / "e000_receipt.json", receipt)
    print(json.dumps({"e000": receipt["status"], "error": receipt.get("error_type"), "where": receipt.get("error_location")}))
    return 0 if receipt["status"] == "E000_INFERENCE_COMPLETED" else 1


def restore_main(args):
    """New execution: restore the checkpoint downloaded by pinned generation, apply the live ledger, open via serving path.
    Synthetic: the live ledger revokes the approval, so checkpoint-only must ALLOW and live must DENY."""
    from sarag.pipeline.config import PipelineConfig
    admin = os.environ["E000_ADMIN_URL"]
    rec = json.loads((args.checkpoint / "checkpoint.json").read_bytes())
    expect = REAL if args.mode == "real" else json.loads((args.inputs / "synthetic_expect.json").read_bytes())
    keys, trusted = load_trust(args.inputs, args.mode)
    ledger = json.loads((args.inputs / "ledger.json").read_bytes())
    config = PipelineConfig.model_validate_json((args.inputs / "pipeline.json").read_bytes())
    ev = {"mode": args.mode, "trust_anchor_keys": trusted, "live_ledger_entries": ledger["entries"]}
    try:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(sql.SQL("CREATE ROLE sl_migrator LOGIN CREATEROLE PASSWORD {}").format(sql.Literal(secrets.token_hex(24))))
        ev.update(restore_check(admin, args.checkpoint, rec, keys, ledger, expect, config, "sl_e000_restored", False))
        revoked = any(e["kind"] == "ALLOWLIST" and e["value"] == rec["allowlist_id"] for e in ledger["entries"])
        if revoked:
            ok = (ev["checkpoint_ledger_only"] == "ALLOWED" and ev["live_policy"] == "DENIED_DENY_REVOKED"
                  and ev["serving_open"] == "DENIED_INDEX_APPROVAL_REVOKED")
        else:
            ok = ev["live_policy"] == "ALLOWED" and ev["serving_open"] == "ALLOWED"
        ok = ok and ev["signature_live_window"] and ev["identity_matches"]
        ev["live_ledger_revokes_this_approval"] = revoked
        ev["status"] = "PASS" if ok else "FAIL"
    except Exception as error:  # noqa: BLE001
        tb = traceback.extract_tb(error.__traceback__)[-1]
        ev.update(status="FAIL", error_type=type(error).__name__, error_location=f"{Path(tb.filename).name}:{tb.lineno}",
                  error_detail=str(error)[:200])
    save(args.out / "e000_restore.json", ev)
    print(json.dumps({"e000_restore": ev["status"], "error": ev.get("error_type")}))
    return 0 if ev["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

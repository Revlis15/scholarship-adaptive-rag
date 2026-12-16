"""GCP_RESEARCH_RP1: simplified GCP research execution profile (owner approval 15/12/2026; Stage B-R1, E041R-RP1).

A separate profile. It never calls, relaxes or replaces an official control: exp_gcp real mode, the admission gate, the
revocation ledger, the deployment binding and the E041R payload constant are untouched (official E041R stays HOLD).
Lineage: the scientific design of E041R (E004M dense top-50 from the vpzbb checkpoint as control, the same 50 candidates
reranked by BAAI/bge-reranker-v2-m3 @953dc6f6, FP32, batch 4, pair length 512, top-10) under a new execution series;
results are never labelled official E041R.

Kept here (scientific safeguards): one immutable configuration object (pinned by generation + SHA-256 in the job), exact
generation + SHA-256 of every input and model file, inputs only from the approved objects (never Gold, QREL, labelled
queries, corpus controls or approvals), 73 label-free Dev queries (strict digest + qid set), exact parent index identity,
same 50 candidates for both branches, deterministic order (dense: cosine, chunk_id; treatment: raw logit, dense rank),
output integrity before publication, create-only publication under the series prefix, scope probes of the job identity.

Stage B-R5 (E041R-RP1-TOK512, kind "chunking"): the pinned offline-built TokenWindowChunker chunk set is embedded once with
the E004M BGE-M3 configuration into a fresh exact pgvector table; dense top-50 / top-10 as the control; no parent restore,
no reranker, the raw corpus and the parent dump are not readable by the job.

Stage B-R6 (E041R-RP1-TOK512-D30, kind "chunk_rerank", owner-approved exploratory protocol amendment): R30 with the same
reranker SPEC on the verified B-R5 TOK512 dense top-50 (pinned B-R5 rankings + chunk set; no embedding, no index).

Preprocessing Phase 1 (RP1-PP-P01 ... RP1-PP-P06, kind "chunking", owner approval 16/12/2026, budget cap 2.47 USD): the
same chunking path on pinned, offline-built derived representations of the 438 E004M windows (text = embedder input only;
membership unchanged). The only behavioural difference: each registry entry fixes the number of inputs longer than
max_seq_length (counted offline with the pinned tokenizer); exactly that many inputs must be truncated by the embedder,
never more or fewer (B-R5/TOK512 keeps 0).

Job command: /bin/bash /opt/harness/research_entry.sh <smoke|main>
  smoke  probes -> cloud_smoke.py stage / measure / report (both models resident, synthetic text only) -> publish receipts
  main   probes -> stage pinned inputs and models -> ``run`` (research venv) -> output integrity -> publish
Never prints query, corpus or model text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SERIES = "GCP_RESEARCH_RP1"
# Owner-approved experiments of the series. Rerank kind: only the candidate depth (and the bound runtime/budget) differ;
# R50 = B-R1. Chunking kind (B-R5, owner approval 16/12/2026): a pinned, offline-built chunk set (TokenWindowChunker) is
# embedded once with the E004M BGE-M3 configuration into a fresh exact pgvector index; dense top-50 / top-10, no reranker.
EXPERIMENTS = {
    "E041R-RP1": {"kind": "rerank", "rerank_depth": 50, "profile": {"cpu": "8", "memory": "16Gi", "max_retries": 0,
                                                                    "task_timeout_s": 4800, "budget_usd": 1.50}},
    "E041R-RP1-D30": {"kind": "rerank", "rerank_depth": 30, "profile": {"cpu": "8", "memory": "16Gi", "max_retries": 0,
                                                                        "task_timeout_s": 2700, "budget_usd": 0.70}},
    "E041R-RP1-TOK512": {"kind": "chunking", "profile": {"cpu": "8", "memory": "16Gi", "max_retries": 0,
                                                         "task_timeout_s": 1800, "budget_usd": 0.40}},
    # B-R6 (owner-approved protocol amendment 16/12/2026, exploratory interaction cell C11): R30 on the verified B-R5
    # TOK512 dense top-50 (no re-embedding, no index); same reranker SPEC, depth 30, candidates 31-50 keep dense order.
    "E041R-RP1-TOK512-D30": {"kind": "chunk_rerank", "rerank_depth": 30,
                             "profile": {"cpu": "8", "memory": "16Gi", "max_retries": 0, "task_timeout_s": 3240,
                                         "budget_usd": 0.70}},
}
# Preprocessing Phase 1 (owner approval 16/12/2026): derived representations SL26-RP1-PP-REPR-V2 of the E004M windows.
_PP_TRUNCATED = {"P01": 1, "P02": 2, "P02P": 1, "P03": 1, "P06": 2}  # inputs > 512 tokens, counted offline (pinned tokenizer)
for _arm, _t in _PP_TRUNCATED.items():
    EXPERIMENTS[f"RP1-PP-{_arm}"] = {"kind": "chunking", "design": "PP-PHASE1", "truncated_inputs": _t,
                                     "chunks_object": f"research-runs/inputs/pp-{_arm.lower()}-chunks-v2.jsonl",
                                     "profile": {"cpu": "8", "memory": "16Gi", "max_retries": 0, "task_timeout_s": 1800,
                                                 "budget_usd": 0.38}}
EXPERIMENT = os.environ.get("RP_EXPERIMENT", "E041R-RP1")
if EXPERIMENT not in EXPERIMENTS:
    raise SystemExit(f"unknown RP_EXPERIMENT {EXPERIMENT!r}")
KIND = EXPERIMENTS[EXPERIMENT]["kind"]
RERANK_DEPTH = EXPERIMENTS[EXPERIMENT].get("rerank_depth")
TRUNCATED_INPUTS = EXPERIMENTS[EXPERIMENT].get("truncated_inputs", 0)
CONFIG_SCHEMA = "sl26-research-rp-config-v1"
RECEIPT_SCHEMA = "sl26-research-rp-receipt-v1"
BUCKET = "scholarlens-dev-research-sl26"
OUTPUT_PREFIX = f"research-runs/{SERIES}/{EXPERIMENT}/"
CONFIG_OBJECT = f"research-runs/config/{EXPERIMENT}.config.json"
PARENT_PREFIX = "db-state/exp/e004m/20261211T034106Z-sl-research-b2-vpzbb/"
PIPELINE_OBJECT = "approvals/e004m-gcp-epoch8/pipeline.json"
QUERIES_OBJECT = "research-runs/inputs/dev73-labelfree-v1.jsonl"
BGE_M3 = ("BAAI/bge-m3", "57aacf8560157b7c1d4f771ce1a199877aeeec74")
RERANKER = ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e")
CHUNKS_OBJECT = EXPERIMENTS[EXPERIMENT].get("chunks_object", "research-runs/inputs/br5-tok512-chunks-v1.jsonl")
DENSE_OBJECT = "research-runs/GCP_RESEARCH_RP1/E041R-RP1-TOK512/main/sl-research-rp-vq2qv/rankings.jsonl"  # B-R5 output
if KIND == "rerank":
    INPUTS = {"parent/checkpoint.json": PARENT_PREFIX + "checkpoint.json", "parent/db.dump": PARENT_PREFIX + "db.dump",
              "parent/roles.sql": PARENT_PREFIX + "roles.sql", "parent/manifest.json": PARENT_PREFIX + "manifest.json",
              "pipeline.json": PIPELINE_OBJECT, "queries.jsonl": QUERIES_OBJECT}
elif KIND == "chunk_rerank":
    INPUTS = {"chunks.jsonl": CHUNKS_OBJECT, "dense_rankings.jsonl": DENSE_OBJECT, "queries.jsonl": QUERIES_OBJECT}
else:
    INPUTS = {"chunks.jsonl": CHUNKS_OBJECT, "pipeline.json": PIPELINE_OBJECT, "queries.jsonl": QUERIES_OBJECT}
FORBIDDEN = re.compile(r"(qrel|gold|answer|judg|label(?!free))", re.I)  # object names that may never be read
PROFILE = EXPERIMENTS[EXPERIMENT]["profile"]
SCIENTIFIC_DESIGN = EXPERIMENTS[EXPERIMENT].get("design") or {"rerank": "E041R", "chunking": "B-R5", "chunk_rerank": "B-R6"}[KIND]
if KIND == "rerank":
    EXPECT_KEYS = {"index_id", "index_identity", "binding_sha256", "member_digest", "content_digest", "chunks",
                   "pipeline_config_hash", "manifest_sha256", "checkpoint_json_sha256", "queries", "queries_sha256",
                   "queries_qids_sha256", "spec_sha256"}
elif KIND == "chunk_rerank":
    EXPECT_KEYS = {"chunks", "chunks_jsonl_sha256", "chunk_ids_sha256", "chunking_hash", "documents", "dense_rankings_sha256",
                   "dense_execution", "queries", "queries_sha256", "queries_qids_sha256", "spec_sha256"}
else:
    EXPECT_KEYS = {"chunks", "chunks_jsonl_sha256", "chunk_ids_sha256", "chunking_hash", "documents", "max_input_tokens",
                   "pipeline_config_hash", "queries", "queries_sha256", "queries_qids_sha256"}
H64 = re.compile(r"^[0-9a-f]{64}$")
WORK = Path(os.environ.get("WORK", "/work"))
RVENV, AVENV = "/opt/rvenv/bin/python", "/app/.venv/bin/python"


class RPDenied(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _posint(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


# ---------------------------------------------------------------- configuration (immutable, pinned in the job)
def model_objects() -> dict:
    """Exact object names of both model snapshots (file set from the reviewed image pins)."""
    import cloud_smoke as CS
    import reranker as RR
    out = {}
    pairs = {"rerank": ((BGE_M3, CS.BGE_M3["files"]), (RERANKER, RR.FILES)), "chunking": ((BGE_M3, CS.BGE_M3["files"]),),
             "chunk_rerank": ((RERANKER, RR.FILES),)}[KIND]
    for (mid, rev), files in pairs:
        prefix = f"models/{mid}/{rev}/"
        out[mid] = {"revision": rev, "manifest": prefix + "MANIFEST.json", "files": {n: prefix + n for n in sorted(files)}}
    return out


def expected_file_hashes() -> dict:
    import cloud_smoke as CS
    import reranker as RR
    return {BGE_M3[0]: {n: v[1] for n, v in CS.BGE_M3["files"].items()},
            RERANKER[0]: dict(RR.FILES)}


def allowed_objects() -> set:
    names = set(INPUTS.values()) | {CONFIG_OBJECT}
    for m in model_objects().values():
        names |= {m["manifest"], *m["files"].values()}
    return names


def _pin_problems(where: str, pin, obj: str) -> list:
    if not isinstance(pin, dict) or set(pin) != {"object", "generation", "sha256", "bytes"}:
        return [f"{where}: pin keys"]
    out = []
    if pin["object"] != obj:
        out.append(f"{where}: object")
    if FORBIDDEN.search(pin["object"]) or pin["object"].startswith(("queries/", "corpus/", "eval-probe/")):
        out.append(f"{where}: forbidden object")
    if not (_posint(pin["generation"]) and _posint(pin["bytes"])):
        out.append(f"{where}: generation/bytes")
    if not (isinstance(pin["sha256"], str) and H64.match(pin["sha256"])):
        out.append(f"{where}: sha256")
    return out


def config_problems(cfg) -> list:
    """Every structural rule of the RP1 configuration; [] = valid. Pure (unit-tested)."""
    import reranker as RR
    if not isinstance(cfg, dict):
        return ["config: not an object"]
    p = []
    want = {"schema": CONFIG_SCHEMA, "series": SERIES, "experiment": EXPERIMENT, "bucket": BUCKET, "output_prefix": OUTPUT_PREFIX}
    p += [f"config: {k}" for k, v in want.items() if cfg.get(k) != v]
    if set(cfg) != {*want, "lineage", "inputs", "models", "expect", "profile", "source"}:
        p.append("config: keys")
        return p
    lin = cfg["lineage"]
    if not isinstance(lin, dict) or lin.get("official") is not False or lin.get("scientific_design") != SCIENTIFIC_DESIGN:
        p.append("config: lineage")
    if cfg["profile"] != PROFILE:
        p.append("config: profile")
    src = cfg["source"]
    if not isinstance(src, dict) or set(src) != {"commit", "image"} or not re.fullmatch(r"[0-9a-f]{40}", str(src.get("commit"))) \
            or not re.fullmatch(r".+@sha256:[0-9a-f]{64}", str(src.get("image"))):
        p.append("config: source")
    ins = cfg["inputs"]
    if not isinstance(ins, dict) or set(ins) != set(INPUTS):
        p.append("config: input set")
    else:
        for name, obj in INPUTS.items():
            p += _pin_problems(f"input {name}", ins[name], obj)
    mods, want_m, hashes = cfg["models"], model_objects(), expected_file_hashes()
    if not isinstance(mods, dict) or set(mods) != set(want_m):
        p.append("config: model set")
    else:
        for mid, w in want_m.items():
            m = mods[mid]
            if not isinstance(m, dict) or set(m) != {"revision", "manifest", "files"} or m["revision"] != w["revision"]:
                p.append(f"model {mid}: revision/keys")
                continue
            p += _pin_problems(f"model {mid} MANIFEST", m["manifest"], w["manifest"])
            if not isinstance(m["files"], dict) or set(m["files"]) != set(w["files"]):
                p.append(f"model {mid}: file set")
                continue
            for n, obj in w["files"].items():
                p += _pin_problems(f"model {mid} {n}", m["files"][n], obj)
                if isinstance(m["files"][n], dict) and m["files"][n].get("sha256") != hashes[mid][n]:
                    p.append(f"model {mid} {n}: sha256 differs from the image pin")
    e = cfg["expect"]
    if not isinstance(e, dict) or set(e) != EXPECT_KEYS:
        p.append("config: expect keys")
    elif KIND == "rerank":
        if e["spec_sha256"] != RR.SPEC_SHA256 or e["queries"] != 73 or e["chunks"] != 438:
            p.append("config: expect constants")
        if ins.get("queries.jsonl", {}).get("sha256") != e["queries_sha256"]:
            p.append("config: queries digest")
        if ins.get("parent/checkpoint.json", {}).get("sha256") != e["checkpoint_json_sha256"]:
            p.append("config: checkpoint digest")
    elif KIND == "chunk_rerank":
        if e["spec_sha256"] != RR.SPEC_SHA256 or e["queries"] != 73 or e["documents"] != 105 or not _posint(e["chunks"]) or \
                e["dense_execution"] != DENSE_OBJECT.split("/")[-2]:
            p.append("config: expect constants")
        for name, key in (("queries.jsonl", "queries_sha256"), ("chunks.jsonl", "chunks_jsonl_sha256"),
                          ("dense_rankings.jsonl", "dense_rankings_sha256")):
            if ins.get(name, {}).get("sha256") != e[key]:
                p.append(f"config: {name} digest")
    else:
        if e["queries"] != 73 or e["documents"] != 105 or e["max_input_tokens"] != 512 or not _posint(e["chunks"]):
            p.append("config: expect constants")
        if ins.get("queries.jsonl", {}).get("sha256") != e["queries_sha256"]:
            p.append("config: queries digest")
        if ins.get("chunks.jsonl", {}).get("sha256") != e["chunks_jsonl_sha256"]:
            p.append("config: chunks digest")
    return p


def load_config_pinned(bucket) -> tuple[dict, bytes]:
    obj, gen, digest = os.environ["RP_CONFIG_OBJECT"], int(os.environ["RP_CONFIG_GENERATION"]), os.environ["RP_CONFIG_SHA256"]
    if obj != CONFIG_OBJECT:
        raise RPDenied("DENY_CONFIG_OBJECT", obj)
    blob = bucket.get_blob(obj, generation=gen, retry=None, timeout=60)
    if blob is None or int(blob.generation) != gen:
        raise RPDenied("DENY_CONFIG_GENERATION")
    data = blob.download_as_bytes(retry=None, timeout=60)
    if sha256_bytes(data) != digest:
        raise RPDenied("DENY_CONFIG_SHA256")
    cfg = json.loads(data)
    problems = config_problems(cfg)
    if problems:
        raise RPDenied("DENY_CONFIG_INVALID", "; ".join(problems)[:300])
    return cfg, data


# ---------------------------------------------------------------- scope probes (job identity)
PROBES = {  # every one must be DENIED (403) for the research service account
    "read_labelled_queries": ("get", "queries/e000-dev/queries.jsonl"),
    "read_eval_probe": ("get", "eval-probe/probe-denied.txt"),
    "read_corpus_controls_gold_sync": ("get", "corpus/controls/sl26-historical-v1/GOLD_SYNC_RECEIPTS.json"),
    "read_trust_anchor": ("get", "approvals/trust/trusted_keys.json"),
    "read_parent_allowlist": ("get", PARENT_PREFIX + "allowlist.signed.json"),
    "list_research_bucket": ("list", BUCKET),
    "list_serving_gold_bucket": ("list", "scholarlens-dev-799956999127-gold"),
    "write_outside_series": ("put", "models/_rp_probe/write-probe.txt"),
}
for _i, _other in enumerate(list(EXPERIMENTS)[:list(EXPERIMENTS).index(EXPERIMENT)]):  # earlier namespaces stay separate
    PROBES["write_historical_namespace" + ("" if _i == 0 else f"_{_other}")] = (
        "put", f"research-runs/{SERIES}/{_other}/_rp_probe/write-probe.txt")
if KIND in ("chunking", "chunk_rerank"):  # the chunk set is the only corpus-derived input: raw corpus/parent dump unreadable
    PROBES["read_corpus_manifest"] = ("get", "corpus/sanitized-extended/manifest.json")
    PROBES["read_parent_dump"] = ("get", PARENT_PREFIX + "db.dump")


def classify_probe(fn) -> str:
    try:
        fn()
        return "ALLOWED"
    except Exception as e:  # noqa: BLE001
        code = getattr(e, "code", None)
        return f"DENIED_{code}" if code in (401, 403) else f"ERROR_{type(e).__name__}_{code}"


def scope_probes(client) -> dict:
    b = client.bucket(BUCKET)
    acts = {"get": lambda o: b.get_blob(o, retry=None, timeout=30),
            "list": lambda name: list(client.list_blobs(name, max_results=1, retry=None, timeout=30)),
            "put": lambda o: b.blob(o).upload_from_string(b"probe", if_generation_match=0, retry=None, timeout=30)}
    res = {k: classify_probe(lambda a=a, t=t: acts[a](t)) for k, (a, t) in PROBES.items()}
    ok = all(v == "DENIED_403" for v in res.values())
    return {"results": res, "expected": "DENIED_403 for every probe", "status": "PASS" if ok else "FAIL"}


# ---------------------------------------------------------------- staging (exact generation, size and SHA-256)
def stage_object(bucket, pin: dict, dest: Path, deadline: float) -> dict:
    left = deadline - time.time()
    if left <= 5:
        raise RPDenied("DENY_STAGE_DEADLINE", pin["object"])
    if pin["object"] not in allowed_objects():
        raise RPDenied("DENY_OBJECT_NOT_APPROVED", pin["object"])
    blob = bucket.get_blob(pin["object"], generation=int(pin["generation"]), retry=None, timeout=left)
    if blob is None or int(blob.generation) != int(pin["generation"]) or int(blob.size) != int(pin["bytes"]):
        raise RPDenied("DENY_STAGE_PIN", pin["object"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    blob.download_to_filename(str(dest), retry=None, timeout=max(5.0, deadline - time.time()))
    if dest.stat().st_size != int(pin["bytes"]) or sha256_file(dest) != pin["sha256"]:
        raise RPDenied("DENY_STAGE_SHA256", pin["object"])
    return {"object": pin["object"], "generation": int(blob.generation), "sha256": pin["sha256"], "bytes": int(pin["bytes"])}


def stage_all(bucket, cfg: dict, work: Path, deadline: float) -> dict:
    import deployment_binding as DB
    staged = {}
    for name, pin in sorted(cfg["inputs"].items()):
        staged[name] = stage_object(bucket, pin, work / "inputs" / name, deadline)
    for mid, m in sorted(cfg["models"].items()):
        snap = work / "hf" / "hub" / f"models--{mid.replace('/', '--')}" / "snapshots" / m["revision"]
        for n, pin in sorted(m["files"].items()):
            staged[f"{mid}/{n}"] = stage_object(bucket, pin, snap / n, deadline)
        man = work / "manifests" / mid.replace("/", "--") / "MANIFEST.json"
        staged[f"{mid}/MANIFEST.json"] = stage_object(bucket, m["manifest"], man, deadline)
        DB.check_manifest(mid, {"revision": m["revision"], "manifest": m["manifest"],
                                "files": {n: {"sha256": f["sha256"], "bytes": f["bytes"]} for n, f in m["files"].items()}},
                          man.read_bytes())
        present = {q.relative_to(snap).as_posix() for q in snap.rglob("*") if q.is_file()}
        if present != set(m["files"]):
            raise RPDenied("DENY_MODEL_FILES", mid)
    return staged


def smoke_pins(cfg: dict) -> str:
    """SMOKE_PINS for cloud_smoke.py (it re-validates everything against its own constants)."""
    rr = cfg["models"][RERANKER[0]]
    return json.dumps({"bucket": BUCKET, "reranker": {
        "revision": rr["revision"],
        "manifest": {k: rr["manifest"][k] for k in ("generation", "sha256", "bytes")},
        "files": {n: {"generation": f["generation"]} for n, f in rr["files"].items()}}})


# ---------------------------------------------------------------- run (research venv): restore, dense control, rerank
def padded_tokens(lengths, batch: int = 4, max_length: int = 512) -> int:
    """Padded tokens of one query's batches (dense order, batch 4, padding=longest, pair truncation at max_length)."""
    cut = [min(n, max_length) for n in lengths]
    return sum(max(cut[i:i + batch]) * len(cut[i:i + batch]) for i in range(0, len(cut), batch))


def restore_parent(admin: str, work: Path, expect: dict, receipt: dict) -> dict:
    import psycopg
    from psycopg import sql
    import e000_gcp as base
    import metadata_guard
    from sarag.storage.postgres import PgIndexSearch, connect, index_identity
    pdir, db = work / "inputs" / "parent", "sl_exp_gcp"  # the dump's own database name (pg_dump --create of vpzbb)
    rec = json.loads((pdir / "checkpoint.json").read_bytes())
    ev = receipt["parent"] = {"checkpoint_json_sha256": sha256_file(pdir / "checkpoint.json")}
    if ev["checkpoint_json_sha256"] != expect["checkpoint_json_sha256"]:
        raise RPDenied("DENY_PARENT_RECORD")
    for k in ("index_id", "index_identity", "binding_sha256", "member_digest", "content_digest", "chunks"):
        if rec["index"][k] != expect[k]:
            raise RPDenied("DENY_PARENT_IDENTITY", k)
    for name in ("db.dump", "roles.sql", "manifest.json"):  # the record's own file digests (the allowlist is not staged)
        if sha256_file(pdir / name) != rec["files"][name]:
            raise RPDenied("DENY_PARENT_FILE", name)
    if sha256_file(pdir / "manifest.json") != expect["manifest_sha256"]:
        raise RPDenied("DENY_PARENT_MANIFEST")
    base.setup_cluster(admin)
    subprocess.run(["psql", "-q", "-v", "ON_ERROR_STOP=0", "-d", admin, "-f", str(pdir / "roles.sql")], check=True,
                   capture_output=True, timeout=120)
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {} OWNER sl_migrator TEMPLATE template0").format(sql.Identifier(db)))
        c.execute(sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db)))
    t0 = time.perf_counter()
    subprocess.run(["pg_restore", "--exit-on-error", "-d", base.url_with(admin, dbname=db), str(pdir / "db.dump")],
                   check=True, capture_output=True, timeout=1200)
    with psycopg.connect(base.url_with(admin, dbname=db), autocommit=True) as c:
        c.execute("ANALYZE")  # TB-04: planner statistics before any timed query (same as the official restore path)
    import secrets
    pws = {k: secrets.token_hex(24) for k in rec["roles"]}
    with psycopg.connect(admin, autocommit=True) as c:
        for k, role in rec["roles"].items():
            c.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(pws[k])))
            c.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(db), sql.Identifier(role)))
    reader_url = base.url_with(admin, dbname=db, user=rec["roles"]["reader"], password=pws["reader"])
    with connect(reader_url) as conn:
        conn.execute("SET default_transaction_read_only=on")
        env = conn.execute("SELECT current_setting('server_version'), extversion FROM pg_extension WHERE extname='vector'").fetchone()
        expected_docs = metadata_guard.expected_from_manifest((pdir / "manifest.json").read_bytes(), expect["manifest_sha256"])
        ev["document_integrity"] = metadata_guard.verify_documents(conn, expect["index_id"], expected_docs)
        r = PgIndexSearch(conn, expect["index_id"])
        ok = (r.state == "SEALED" and r.binding_sha256 == expect["binding_sha256"]
              and r.member_digest == r.members_digest_now() == expect["member_digest"]
              and r.content_digest == r.content_digest_now() == expect["content_digest"]
              and index_identity(r.binding_sha256, r.member_digest) == expect["index_identity"]
              and r.binding["pipeline_config_hash"] == expect["pipeline_config_hash"])
        chunks = conn.execute("SELECT count(*) FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s",
                              (expect["index_id"],)).fetchone()[0]
    if not ok or chunks != expect["chunks"]:
        raise RPDenied("DENY_PARENT_INDEX", f"identity {ok} chunks {chunks}")
    ev.update({"state": "RESTORED_VERIFIED", "restore_seconds": time.perf_counter() - t0, "analyzed_after_restore": True,
               "index": {k: expect[k] for k in ("index_id", "index_identity", "chunks")},
               "environment": {"postgres": env[0], "pgvector": env[1]}})
    return {"reader": reader_url}


CHUNK_KEYS = {"chunk_id", "document_id", "ordinal", "text", "text_sha256", "locators", "section_path", "chunking_hash",
              "parser_key", "char_start", "char_end", "input_tokens"}


def load_chunk_set(path: Path, e: dict) -> list:
    """The pinned TOK512 chunk set: digest, schema, recomputed content IDs (same recipe as the chunkers), contiguous
    ordinals per document, document count. Returns the rows in file (document, ordinal) order."""
    from sarag.contracts.ids import canonical_json, content_id
    data = path.read_bytes()
    if sha256_bytes(data) != e["chunks_jsonl_sha256"]:
        raise RPDenied("DENY_CHUNKS_SHA256")
    rows = [json.loads(x) for x in data.decode("utf-8").split("\n") if x]
    seen: dict = {}
    for r in rows:
        if not CHUNK_KEYS <= set(r) or set(r) - CHUNK_KEYS - {"source_locators"}:
            raise RPDenied("DENY_CHUNK_SCHEMA")
        if r["chunking_hash"] != e["chunking_hash"] or not r["text"].strip() or \
                sha256_bytes(r["text"].encode("utf-8")) != r["text_sha256"]:
            raise RPDenied("DENY_CHUNK_TEXT", r["chunk_id"][:12])
        ident = {k: r[k] for k in ("document_id", "parser_key", "chunking_hash", "ordinal", "text_sha256", "locators")}
        if r.get("source_locators"):
            ident["source_locators"] = r["source_locators"]
        if content_id("pipeline_chunk", ident) != r["chunk_id"]:
            raise RPDenied("DENY_CHUNK_ID", r["chunk_id"][:12])
        if r["ordinal"] != seen.get(r["document_id"], -1) + 1:
            raise RPDenied("DENY_CHUNK_ORDER", r["document_id"])
        seen[r["document_id"]] = r["ordinal"]
    ids = [r["chunk_id"] for r in rows]
    if len(rows) != e["chunks"] or len(set(ids)) != len(ids) or len(seen) != e["documents"] or \
            sha256_bytes(canonical_json(sorted(ids))) != e["chunk_ids_sha256"]:
        raise RPDenied("DENY_CHUNK_SET")
    return rows


def token_gate(lengths: list, rows: list, max_tokens: int):
    """Final-text token counts must equal the pinned ``input_tokens`` and exactly TRUNCATED_INPUTS inputs (the registry
    value, counted offline) may exceed max_seq_length. Returns that count, or None when the gate fails. Pure (unit-tested)."""
    over = sum(1 for n in lengths if n > max_tokens)
    if len(lengths) != len(rows) or any(n != r["input_tokens"] for n, r in zip(lengths, rows)) or over != TRUNCATED_INPUTS:
        return None
    return over


def run_chunking(work: Path, out: Path, cfg: dict, *, embedder=None, tokenizer=None, admin: str | None = None) -> dict:
    """B-R5 research-venv phase: embed the pinned chunk set once (E004M BGE-M3 config, per document in ordinal order, batch
    4), load it into a fresh pgvector table and rank the 73 Dev queries exactly as the control (cosine distance, chunk_id).
    ``embedder``/``tokenizer`` are injectable for the local PostgreSQL test only (never set by the job)."""
    import e000_gcp as base  # sets HF/TRANSFORMERS offline and CUDA off before torch
    import measurement
    import psycopg
    from psycopg import sql
    import runtime_inputs
    import stage_b_r1 as R1
    from cloud_smoke import MemorySampler, cgroup_memory
    from sarag.contracts.ids import canonical_json
    from sarag.pipeline.config import PipelineConfig
    from sarag.storage.postgres import _vector_literal
    e = cfg["expect"]
    receipt = {"schema": RECEIPT_SCHEMA, "series": SERIES, "experiment": EXPERIMENT, "phase": "run", "status": "STARTED",
               "lineage": cfg["lineage"], "source": cfg["source"], "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    mem = None
    try:
        receipt["runtime_profile"] = base.pin_cpu()
        receipt["host_profile"] = measurement.host_profile()
        mem = MemorySampler(out / "ABORTED_RAM_GUARD.json", cgroup_memory)
        mem.start()
        config = PipelineConfig.model_validate_json((work / "inputs" / "pipeline.json").read_bytes())
        emb = config.embedding
        if config.config_hash != e["pipeline_config_hash"] or config.retrieval.mode != "dense" or emb.model_id != BGE_M3[0] or \
                emb.revision != BGE_M3[1] or emb.passage_prefix != "" or emb.max_seq_length != e["max_input_tokens"] or \
                (config.retrieval.dense_k, config.retrieval.top_k) != (50, 10):
            raise RPDenied("DENY_PIPELINE", config.config_hash)
        receipt["pipeline_config_hash"] = config.config_hash
        queries = R1.load_dev_queries(work / "inputs" / "queries.jsonl", {"count": e["queries"], "sha256": e["queries_sha256"],
                                                                          "qids_sha256": e["queries_qids_sha256"]})
        rows = load_chunk_set(work / "inputs" / "chunks.jsonl", e)
        receipt["chunk_set"] = {"chunks": len(rows), "documents": e["documents"], "chunking_hash": e["chunking_hash"],
                                "chunk_ids_sha256": e["chunk_ids_sha256"], "state": "VERIFIED"}
        t0 = time.perf_counter()
        if embedder is None:
            from sarag.pipeline.embedding import LocalModelEmbedder
            embedder = LocalModelEmbedder(emb)
            embedder.embed_query("synthetic load warmup")
            st = embedder._inner._model
            if str(next(st.parameters()).dtype) != "torch.float32" or embedder._inner._batch_size != 4 or st.max_seq_length != 512:
                raise RPDenied("DENY_EMBEDDER_PROFILE")
            tokenizer = st.tokenizer
        receipt["embedder_load_seconds"] = time.perf_counter() - t0
        # final-text token count, exactly as the embedder tokenizes (special tokens included, no truncation)
        lengths = [len(tokenizer([emb.passage_prefix + r["text"]], truncation=False)["input_ids"][0]) for r in rows]
        over = token_gate(lengths, rows, e["max_input_tokens"])
        if over is None:
            raise RPDenied("DENY_CHUNK_TOKENS", str(max(lengths)))
        inner = getattr(embedder, "_inner", None)
        before = (inner.embedded_inputs, inner.truncated_inputs) if inner is not None else (0, 0)
        vectors, per_doc_ms, padded = {}, [], 0
        docs = list(dict.fromkeys(r["document_id"] for r in rows))
        wall0, cpu0 = time.perf_counter(), time.process_time()
        for d in docs:  # per document, ordinal order, batch 4: as run_elt embedded the control
            group = [(r, n) for r, n in zip(rows, lengths) if r["document_id"] == d]
            d0 = time.perf_counter()
            vecs = embedder.embed_documents([r["text"] for r, _ in group])
            per_doc_ms.append((time.perf_counter() - d0) * 1000)
            ls = [n for _, n in group]
            padded += sum(max(ls[i:i + 4]) * len(ls[i:i + 4]) for i in range(0, len(ls), 4))
            if len(vecs) != len(group):
                raise RPDenied("DENY_EMBED_COUNT", d)
            for (r, _), v in zip(group, vecs):
                if len(v) != emb.dimension or not all(math.isfinite(x) for x in v):
                    raise RPDenied("DENY_EMBED_VECTOR", r["chunk_id"][:12])
                vectors[r["chunk_id"]] = v
        embed_wall, embed_cpu = time.perf_counter() - wall0, time.process_time() - cpu0
        if inner is not None and (inner.embedded_inputs - before[0], inner.truncated_inputs - before[1]) != (len(rows), TRUNCATED_INPUTS):
            raise RPDenied("DENY_EMBED_TRUNCATION")
        receipt["embedding"] = {"chunks": len(rows), "wall_seconds": embed_wall, "process_cpu_seconds": embed_cpu,
                                "per_document_ms": base.stats(per_doc_ms), "input_tokens": base.stats(lengths),
                                "total_input_tokens": sum(lengths), "padded_tokens_batch4": padded,
                                "padded_tokens_per_second": padded / embed_wall if embed_wall > 0 else None,
                                "truncated_inputs": TRUNCATED_INPUTS, "inputs_over_max_seq_length": over,
                                "memory_after": cgroup_memory()}
        # fresh exact pgvector index (same SQL ranking as PgIndexSearch.search_dense)
        admin = admin or os.environ["E000_ADMIN_URL"]
        db, dim = ("sl_br5_tok512" if EXPERIMENT == "E041R-RP1-TOK512" else "sl_" + re.sub(r"[^a-z0-9]+", "_", EXPERIMENT.lower())), emb.dimension
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(db)))
        url = base.url_with(admin, dbname=db)
        i0 = time.perf_counter()
        with psycopg.connect(url, autocommit=True) as c:
            c.execute("CREATE EXTENSION vector")
            c.execute(sql.SQL("CREATE TABLE chunks (chunk_id text PRIMARY KEY, document_id text NOT NULL, "
                              "embedding vector({}) NOT NULL)").format(sql.Literal(dim)))
            with c.cursor() as cur:
                cur.executemany("INSERT INTO chunks VALUES (%s, %s, %s::vector)",
                                [(r["chunk_id"], r["document_id"], _vector_literal(vectors[r["chunk_id"]])) for r in rows])
            c.execute("ANALYZE chunks")
            env = c.execute("SELECT current_setting('server_version'), extversion FROM pg_extension WHERE extname='vector'").fetchone()
            stored = c.execute("SELECT count(*), count(DISTINCT chunk_id) FROM chunks").fetchone()
        if tuple(stored) != (len(rows), len(rows)):
            raise RPDenied("DENY_INDEX_COUNT")
        receipt["index"] = {"database": db, "table": "chunks", "rows": len(rows), "build_seconds": time.perf_counter() - i0,
                            "environment": {"postgres": env[0], "pgvector": env[1]},
                            "ranking_sql": "ORDER BY embedding::vector(1024) <=> q::vector(1024), chunk_id (exact scan)"}
        doc_map = {r["chunk_id"]: r["document_id"] for r in rows}
        q_sql = (f"SELECT chunk_id, 1 - (embedding::vector({dim}) <=> %s::vector({dim})) AS score FROM chunks"
                 f" ORDER BY embedding::vector({dim}) <=> %s::vector({dim}), chunk_id LIMIT %s")
        out_rows, lat, qvecs = [], [], []
        qwall0, qcpu0 = time.perf_counter(), time.process_time()
        with (out / "rankings.jsonl").open("xb") as fh, psycopg.connect(url) as conn:
            conn.execute("SET default_transaction_read_only=on")
            conn.execute("SET enable_indexscan=off")
            conn.execute("SET enable_bitmapscan=off")

            def search(vec, k=50):
                lit = _vector_literal(vec)
                return [(r[0], float(r[1])) for r in conn.execute(q_sql, (lit, lit, k)).fetchall()]
            for warm in base.WARMUPS:  # untimed, as the official runtime
                search(embedder.embed_query(warm))
            for q in queries:
                clock = measurement.QueryClock()
                with clock.stage("encode"):
                    vec = embedder.embed_query(q["question"])
                with clock.stage("dense"):
                    dense = search(vec)
                ids = [cid for cid, _ in dense]
                if len(ids) != 50 or len(set(ids)) != 50 or not all(math.isfinite(s) and cid in doc_map for cid, s in dense) \
                        or any(a[1] < b[1] for a, b in zip(dense, dense[1:])):
                    raise RPDenied("TREATMENT_INTEGRITY", q["qid"])
                top = [{"chunk_id": cid, "document_id": doc_map[cid], "cosine": s} for cid, s in dense]
                row = {"qid": q["qid"], "status": "OK", "retrieval_mode": "dense", "chunk_top50": top, "chunk_top10": top[:10],
                       "union_chunk_depth": len(ids), "latency_ms": clock.record(),
                       "query_tokens_before_truncation": len(tokenizer([emb.query_prefix + q["question"]],
                                                                        truncation=False)["input_ids"][0])}
                if not runtime_inputs.ranking_row_is_label_free(row):
                    raise RPDenied("ROW_NOT_LABEL_FREE", q["qid"])
                out_rows.append(row)
                lat.append(row["latency_ms"]["total"])
                qvecs.append({"qid": q["qid"], "embedding": vec})
                fh.write(canonical_json(row) + b"\n")
        with (out / "chunk_vectors.jsonl").open("xb") as fh:
            for r in rows:
                fh.write(canonical_json({"chunk_id": r["chunk_id"], "embedding": vectors[r["chunk_id"]]}) + b"\n")
        with (out / "query_vectors.jsonl").open("xb") as fh:
            for v in qvecs:
                fh.write(canonical_json(v) + b"\n")
        mem.sample()
        cg = cgroup_memory()
        receipt.update({
            "queries": len(out_rows), "query_loop_wall_seconds": time.perf_counter() - qwall0,
            "query_loop_cpu_seconds": time.process_time() - qcpu0, "latency_total_ms": base.stats(lat),
            "memory": {"limit": (cg or {}).get("limit"), "peak_working_set_sampled": mem.peak_ws, "cgroup_peak": (cg or {}).get("peak"),
                       "peak_rss": mem.peak_rss, "method": "cgroup v2 (working set = current - inactive_file)"},
            "qrel_in_runtime": False, "status": "COMPLETED" if len(out_rows) == e["queries"] else "INCOMPLETE"})
    except Exception as err:  # noqa: BLE001  failure receipt: code/type and location only, never text
        tb = traceback.extract_tb(err.__traceback__)[-1]
        receipt.update(status="STOPPED", error_type=type(err).__name__, error_code=getattr(err, "code", None),
                       error_location=f"{Path(tb.filename).name}:{tb.lineno}")
    finally:
        if mem is not None:
            mem.stop.set()
        receipt["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        (out / "run_receipt.json").write_text(json.dumps(receipt, indent=1, sort_keys=True, default=str), "utf-8")
    return receipt


def dense_output_problems(rankings: bytes, qids_sha256: str, chunk_doc: dict, n: int = 73) -> list:
    """Structural integrity of TOK512 dense rankings: 73 rows, qid set, 50 unique chunks of the pinned set with their
    documents, finite non-increasing cosine with chunk_id tie order, top-10 = first 10."""
    try:
        lines = rankings.decode("utf-8").split("\n")
        if lines[-1] != "":
            return ["rankings: missing final newline"]
        rows = [json.loads(x, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c))) for x in lines[:-1]]
    except ValueError as e:
        return [f"rankings: json {str(e)[:60]}"]
    p, qids = [], [r.get("qid") for r in rows]
    if len(rows) != n or len(set(qids)) != n:
        p.append("rankings: row count / duplicate qid")
    if hashlib.sha256("\n".join(sorted(map(str, qids))).encode()).hexdigest() != qids_sha256:
        p.append("rankings: qid set")
    for r in rows:
        c = r.get("chunk_top50") or []
        a = [x.get("chunk_id") for x in c]
        if r.get("status") != "OK" or len(a) != 50 or len(set(a)) != 50 or "rerank" in r:
            p.append(f"{r.get('qid')}: candidates")
            continue
        if any(chunk_doc.get(x["chunk_id"]) != x.get("document_id") for x in c):
            p.append(f"{r.get('qid')}: membership")
        s = [x.get("cosine") for x in c]
        if not all(isinstance(v, float) and math.isfinite(v) for v in s) or \
                any(s[i] < s[i + 1] or (s[i] == s[i + 1] and a[i] > a[i + 1]) for i in range(49)):
            p.append(f"{r.get('qid')}: order")
        if r.get("chunk_top10") != c[:10]:
            p.append(f"{r.get('qid')}: top10")
    return p


def load_dense_input(path: Path, e: dict, chunk_doc: dict) -> dict:
    """The verified B-R5 TOK512 dense rankings (pinned digest + the same structural gate as at B-R5 publication)."""
    data = path.read_bytes()
    if sha256_bytes(data) != e["dense_rankings_sha256"]:
        raise RPDenied("DENY_DENSE_SHA256")
    problems = dense_output_problems(data, e["queries_qids_sha256"], chunk_doc, e["queries"])
    if problems:
        raise RPDenied("DENY_DENSE_INPUT", "; ".join(problems)[:200])
    return {r["qid"]: r for r in (json.loads(x) for x in data.decode("utf-8").split("\n") if x)}


def run_chunk_rerank(work: Path, out: Path, cfg: dict, *, scorer=None) -> dict:
    """B-R6 (C11) research-venv phase: R_k (k = 30) on the verified B-R5 TOK512 dense top-50. Chunk texts come only from
    the pinned TOK512 chunk set; no E004M chunk can enter. ``scorer`` is injectable for the local test only."""
    import e000_gcp as base  # sets HF/TRANSFORMERS offline and CUDA off before torch
    import measurement
    import reranker as RR
    import runtime_inputs
    import stage_b_r1 as R1
    from cloud_smoke import MemorySampler, cgroup_memory
    from sarag.contracts.ids import canonical_json
    e = cfg["expect"]
    receipt = {"schema": RECEIPT_SCHEMA, "series": SERIES, "experiment": EXPERIMENT, "phase": "run", "status": "STARTED",
               "lineage": cfg["lineage"], "source": cfg["source"], "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    mem = None
    try:
        receipt["runtime_profile"] = base.pin_cpu()
        receipt["host_profile"] = measurement.host_profile()
        mem = MemorySampler(out / "ABORTED_RAM_GUARD.json", cgroup_memory)
        mem.start()
        queries = R1.load_dev_queries(work / "inputs" / "queries.jsonl", {"count": e["queries"], "sha256": e["queries_sha256"],
                                                                          "qids_sha256": e["queries_qids_sha256"]})
        rows = load_chunk_set(work / "inputs" / "chunks.jsonl", e)
        chunk_doc = {r["chunk_id"]: r["document_id"] for r in rows}
        texts_all = {r["chunk_id"]: r["text"] for r in rows}
        dense_in = load_dense_input(work / "inputs" / "dense_rankings.jsonl", e, chunk_doc)
        receipt["chunk_set"] = {"chunks": len(rows), "documents": e["documents"], "chunking_hash": e["chunking_hash"],
                                "chunk_ids_sha256": e["chunk_ids_sha256"], "state": "VERIFIED"}
        receipt["dense_input"] = {"execution": e["dense_execution"], "sha256": e["dense_rankings_sha256"], "state": "VERIFIED"}
        if scorer is None:
            from exp_gcp import load_reranker
            scorer = load_reranker(receipt)  # verify_snapshot (exact files) before loading; synthetic warm-up
        receipt["memory_loaded"] = cgroup_memory()
        k = RERANK_DEPTH
        out_rows, padded, lat, lengths_all = [], 0, [], []
        wall0, cpu0 = time.perf_counter(), time.process_time()
        with (out / "rankings.jsonl").open("xb") as fh:
            for q in queries:
                src = dense_in[q["qid"]]
                top = src["chunk_top50"]
                dense = [(x["chunk_id"], x["cosine"]) for x in top]
                ids = [cid for cid, _ in dense]
                clock = measurement.QueryClock()
                with clock.stage("rerank"):
                    texts = {cid: texts_all[cid] for cid in ids[:k]}
                    t = RR.rerank_query(q["question"], dense[:k], texts, scorer.score, lambda step: None, depth=k)
                d0 = time.perf_counter()  # diagnostic, outside the timed stage: untruncated pair lengths
                lengths = scorer.pair_lengths(q["question"], [texts[c] for c in ids[:k]])
                t["pairs_truncated"] = sum(n > RR.SPEC["max_length"] for n in lengths)
                t["timing"]["diagnostic_ms"] = (time.perf_counter() - d0) * 1000
                lengths_all += lengths
                padded += padded_tokens(lengths, RR.SPEC["batch_size"], RR.SPEC["max_length"])
                ranked = [{**r, "document_id": chunk_doc[r["chunk_id"]]} for r in t["chunk_top50"]]
                ranked += [{"chunk_id": cid, "dense_rank": i + 1, "document_id": chunk_doc[cid]} for i, cid in enumerate(ids) if i >= k]
                row = {"qid": q["qid"], "status": "OK", "retrieval_mode": "dense", "chunk_top50": top, "chunk_top10": top[:10],
                       "union_chunk_depth": len(ids), "latency_ms": clock.record(), "control_latency_ms": src["latency_ms"],
                       "rerank": {"spec_sha256": RR.SPEC_SHA256, "chunk_top50": ranked, "chunk_top10": ranked[:10],
                                  "candidate_depth": k,
                                  **{k_: t[k_] for k_ in ("membership_sha256", "pairs", "pairs_truncated", "ties", "timing")}}}
                if not runtime_inputs.ranking_row_is_label_free(row):
                    raise RPDenied("ROW_NOT_LABEL_FREE", q["qid"])
                out_rows.append(row)
                lat.append(row["latency_ms"]["total"])
                fh.write(canonical_json(row) + b"\n")
        wall, cpu = time.perf_counter() - wall0, time.process_time() - cpu0
        mem.sample()
        fwd = sum(r["rerank"]["timing"]["inference_ms"] for r in out_rows) / 1000
        cg = cgroup_memory()
        receipt.update({
            "rerank_depth": k, "queries": len(out_rows), "pairs": sum(r["rerank"]["pairs"] for r in out_rows),
            "pairs_truncated": sum(r["rerank"]["pairs_truncated"] for r in out_rows), "padded_tokens": padded,
            "pair_tokens_before_truncation": base.stats(lengths_all),
            "query_loop_wall_seconds": wall, "query_loop_cpu_seconds": cpu, "rerank_forward_seconds": fwd,
            "padded_tokens_per_forward_second": padded / fwd if fwd > 0 else None,
            "latency_total_ms": {"rerank_stage": base.stats(lat)},
            "memory": {"limit": (cg or {}).get("limit"), "peak_working_set_sampled": mem.peak_ws, "cgroup_peak": (cg or {}).get("peak"),
                       "peak_rss": mem.peak_rss, "method": "cgroup v2 (working set = current - inactive_file)"},
            "qrel_in_runtime": False, "status": "COMPLETED" if len(out_rows) == e["queries"] else "INCOMPLETE"})
    except Exception as err:  # noqa: BLE001  failure receipt: code/type and location only, never text
        tb = traceback.extract_tb(err.__traceback__)[-1]
        receipt.update(status="STOPPED", error_type=type(err).__name__, error_code=getattr(err, "code", None),
                       error_location=f"{Path(tb.filename).name}:{tb.lineno}")
    finally:
        if mem is not None:
            mem.stop.set()
        receipt["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        (out / "run_receipt.json").write_text(json.dumps(receipt, indent=1, sort_keys=True, default=str), "utf-8")
    return receipt


def replay_problems(rankings: bytes, dense: bytes, chunk_doc: dict) -> list:
    """B-R6: every control list is byte-for-byte the B-R5 dense list of the same qid, and every treatment entry is a TOK512
    chunk with its own document (no chunk of another chunk set)."""
    src = {r["qid"]: r for r in (json.loads(x) for x in dense.decode("utf-8").split("\n") if x)}
    p = []
    for r in (json.loads(x) for x in rankings.decode("utf-8").split("\n") if x):
        s = src.get(r.get("qid"))
        if s is None or r.get("chunk_top50") != s["chunk_top50"] or r.get("chunk_top10") != s["chunk_top10"]:
            p.append(f"{r.get('qid')}: control differs from B-R5 dense")
        if any(chunk_doc.get(x.get("chunk_id")) != x.get("document_id") for x in (r.get("rerank") or {}).get("chunk_top50") or []):
            p.append(f"{r.get('qid')}: treatment membership")
    return p


def run_main(work: Path, out: Path, cfg: dict, *, embedder=None, scorer=None, admin: str | None = None) -> dict:
    """Research-venv phase. ``embedder``/``scorer`` are injectable for the local PostgreSQL test only (never set by the job)."""
    if KIND == "chunking":
        return run_chunking(work, out, cfg, embedder=embedder, admin=admin)
    if KIND == "chunk_rerank":
        return run_chunk_rerank(work, out, cfg, scorer=scorer)
    import e000_gcp as base  # sets HF/TRANSFORMERS offline and CUDA off before torch
    import measurement
    import reranker as RR
    import runtime_inputs
    import stage_b_r1 as R1
    from cloud_smoke import MemorySampler, cgroup_memory
    from sarag.contracts.ids import canonical_json
    from sarag.pipeline.config import PipelineConfig
    from sarag.storage.postgres import PgIndexSearch, connect
    e = cfg["expect"]
    receipt = {"schema": RECEIPT_SCHEMA, "series": SERIES, "experiment": EXPERIMENT, "phase": "run", "status": "STARTED",
               "lineage": cfg["lineage"], "source": cfg["source"], "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    mem = None
    try:
        receipt["runtime_profile"] = base.pin_cpu()
        receipt["host_profile"] = measurement.host_profile()
        mem = MemorySampler(out / "ABORTED_RAM_GUARD.json", cgroup_memory)
        mem.start()
        config = PipelineConfig.model_validate_json((work / "inputs" / "pipeline.json").read_bytes())
        if config.config_hash != e["pipeline_config_hash"] or config.retrieval.mode != "dense" or \
                config.embedding.model_id != BGE_M3[0] or (config.retrieval.dense_k, config.retrieval.top_k) != (50, 10):
            raise RPDenied("DENY_PIPELINE", config.config_hash)
        receipt["pipeline_config_hash"] = config.config_hash
        queries = R1.load_dev_queries(work / "inputs" / "queries.jsonl", {"count": e["queries"], "sha256": e["queries_sha256"],
                                                                          "qids_sha256": e["queries_qids_sha256"]})
        receipt["runtime_query_fields"] = sorted({k for q in queries for k in q})
        urls = restore_parent(admin or os.environ["E000_ADMIN_URL"], work, e, receipt)
        t0 = time.perf_counter()
        if embedder is None:
            from sarag.pipeline.embedding import LocalModelEmbedder
            embedder = LocalModelEmbedder(config.embedding)
            embedder.embed_query("synthetic load warmup")
            st = embedder._inner._model
            if str(next(st.parameters()).dtype) != "torch.float32" or embedder._inner._batch_size != 4 or st.max_seq_length != 512:
                raise RPDenied("DENY_EMBEDDER_PROFILE")
        receipt["embedder_load_seconds"] = time.perf_counter() - t0
        if scorer is None:
            from exp_gcp import load_reranker
            scorer = load_reranker(receipt)  # verify_snapshot (exact files) before loading; synthetic warm-up
        receipt["memory_both_loaded"] = cgroup_memory()
        rows, padded, lat_c, lat_t = [], 0, [], []
        wall0, cpu0 = time.perf_counter(), time.process_time()
        with (out / "rankings.jsonl").open("xb") as fh, connect(urls["reader"]) as conn:
            conn.execute("SET default_transaction_read_only=on")
            conn.execute("SET enable_indexscan=off")
            conn.execute("SET enable_bitmapscan=off")
            reader = PgIndexSearch(conn, e["index_id"])
            receipt["db_state"] = measurement.db_state(conn, origin="parent_restored")
            doc_map = dict(conn.execute("SELECT c.chunk_id,c.document_id FROM rag.chunks c JOIN rag.index_members m "
                                        "USING(chunk_set_id) WHERE m.index_id=%s", (e["index_id"],)))
            if len(doc_map) != e["chunks"]:
                raise RPDenied("DENY_MEMBERSHIP_COUNT")
            for warm in base.WARMUPS:  # untimed, as the official runtime
                reader.search_dense(embedder.embed_query(warm), 50)
            for q in queries:
                clock = measurement.QueryClock()
                with clock.stage("encode"):
                    vec = embedder.embed_query(q["question"])
                with clock.stage("dense"):
                    dense = reader.search_dense(vec, 50)
                ids = [cid for cid, _ in dense]
                if len(ids) != 50 or len(set(ids)) != 50 or not all(math.isfinite(s) and cid in doc_map for cid, s in dense) \
                        or any(a[1] < b[1] for a, b in zip(dense, dense[1:])):
                    raise RPDenied("CONTROL_INTEGRITY", q["qid"])
                with clock.stage("authorize"):
                    granted = reader.authorize(sorted(ids), sorted({doc_map[c] for c in ids}))
                if granted != (set(ids), {doc_map[c] for c in ids}):
                    raise RPDenied("CONTROL_AUTHORIZE", q["qid"])
                control_latency = clock.record()
                k = RERANK_DEPTH  # R50 (B-R1): k = 50, identical path; R_k: only the first k dense candidates are scored
                with clock.stage("rerank"):
                    h0 = time.perf_counter()
                    texts = {cid: c.text for cid, c in reader.hydrate(ids[:k]).items()}
                    hydrate_ms = (time.perf_counter() - h0) * 1000
                    t = RR.rerank_query(q["question"], dense[:k], texts, scorer.score, lambda step: None, depth=k)
                t["timing"]["hydrate_ms"] = hydrate_ms
                d0 = time.perf_counter()  # diagnostic, outside the timed stage: untruncated pair lengths
                lengths = scorer.pair_lengths(q["question"], [texts[c] for c in ids[:k]])
                t["pairs_truncated"] = sum(n > RR.SPEC["max_length"] for n in lengths)
                t["timing"]["diagnostic_ms"] = (time.perf_counter() - d0) * 1000
                padded += padded_tokens(lengths, RR.SPEC["batch_size"], RR.SPEC["max_length"])
                top = [{"chunk_id": cid, "document_id": doc_map[cid], "cosine": s} for cid, s in dense]
                ranked = [{**r, "document_id": doc_map[r["chunk_id"]]} for r in t["chunk_top50"]]
                # not reranked: dense order kept, NO rerank_score key (no score is invented)
                ranked += [{"chunk_id": cid, "dense_rank": i + 1, "document_id": doc_map[cid]} for i, cid in enumerate(ids) if i >= k]
                extra = {"candidate_depth": k} if k != 50 else {}
                row = {"qid": q["qid"], "status": "OK", "retrieval_mode": "dense", "chunk_top50": top, "chunk_top10": top[:10],
                       "union_chunk_depth": len(ids), "latency_ms": clock.record(), "control_latency_ms": control_latency,
                       "rerank": {"spec_sha256": RR.SPEC_SHA256, "chunk_top50": ranked, "chunk_top10": ranked[:10], **extra,
                                  **{k_: t[k_] for k_ in ("membership_sha256", "pairs", "pairs_truncated", "ties", "timing")}},
                       "query_tokens_before_truncation": len(embedder._inner._model.tokenizer(
                           [config.embedding.query_prefix + q["question"]], truncation=False)["input_ids"][0])
                       if getattr(embedder, "_inner", None) is not None else 0}
                if not runtime_inputs.ranking_row_is_label_free(row):
                    raise RPDenied("ROW_NOT_LABEL_FREE", q["qid"])
                rows.append(row)
                lat_c.append(control_latency["total"])
                lat_t.append(row["latency_ms"]["total"])
                fh.write(canonical_json(row) + b"\n")
        wall, cpu = time.perf_counter() - wall0, time.process_time() - cpu0
        mem.sample()
        fwd = sum(r["rerank"]["timing"]["inference_ms"] for r in rows) / 1000
        cg = cgroup_memory()
        peak = max(mem.peak_ws, (cg or {}).get("peak") or 0) if cg else None
        receipt.update({
            "queries": len(rows), "pairs": sum(r["rerank"]["pairs"] for r in rows),
            "pairs_truncated": sum(r["rerank"]["pairs_truncated"] for r in rows), "padded_tokens": padded,
            "query_loop_wall_seconds": wall, "query_loop_cpu_seconds": cpu, "rerank_forward_seconds": fwd,
            "padded_tokens_per_forward_second": padded / fwd if fwd > 0 else None,
            "latency_total_ms": {"control": base.stats(lat_c), "treatment": base.stats(lat_t)},
            "memory": {"limit": (cg or {}).get("limit"), "peak_working_set_sampled": mem.peak_ws,
                       "cgroup_peak": (cg or {}).get("peak"), "peak_used": peak, "peak_rss": mem.peak_rss,
                       "method": "cgroup v2 (working set = current - inactive_file; in-memory files included)"},
            "qrel_in_runtime": False, "status": "COMPLETED" if len(rows) == e["queries"] else "INCOMPLETE"})
        if RERANK_DEPTH != 50:
            receipt["rerank_depth"] = RERANK_DEPTH
    except Exception as err:  # noqa: BLE001  failure receipt: code/type and location only, never text
        tb = traceback.extract_tb(err.__traceback__)[-1]
        receipt.update(status="STOPPED", error_type=type(err).__name__, error_code=getattr(err, "code", None),
                       error_location=f"{Path(tb.filename).name}:{tb.lineno}")
    finally:
        if mem is not None:
            mem.stop.set()
        receipt["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        (out / "run_receipt.json").write_text(json.dumps(receipt, indent=1, sort_keys=True, default=str), "utf-8")
    return receipt


# ---------------------------------------------------------------- output integrity (before publication)
def output_problems(rankings: bytes, qids_sha256: str, n: int = 73, depth: int | None = None) -> list:
    """Structural integrity of the rankings (the full scientific gate runs offline in the evaluator). For depth k < 50 the
    first k treatment entries carry a finite rerank_score; entries k+1..50 have NO score and keep dense ranks k+1..50."""
    import reranker as RR
    depth = RERANK_DEPTH if depth is None else depth
    try:
        lines = rankings.decode("utf-8").split("\n")
        if lines[-1] != "":
            return ["rankings: missing final newline"]
        rows = [json.loads(x, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c))) for x in lines[:-1]]
    except ValueError as e:
        return [f"rankings: json {str(e)[:60]}"]
    p, qids = [], [r.get("qid") for r in rows]
    if len(rows) != n or len(set(qids)) != n:
        p.append("rankings: row count / duplicate qid")
    if hashlib.sha256("\n".join(sorted(map(str, qids))).encode()).hexdigest() != qids_sha256:
        p.append("rankings: qid set")
    for r in rows:
        c, t = r.get("chunk_top50") or [], (r.get("rerank") or {}).get("chunk_top50") or []
        a, b = [x["chunk_id"] for x in c], [x["chunk_id"] for x in t]
        if r.get("status") != "OK" or len(a) != 50 or len(set(a)) != 50 or sorted(a) != sorted(b):
            p.append(f"{r.get('qid')}: candidates")
        if r.get("chunk_top10") != c[:10] or r["rerank"].get("chunk_top10") != t[:10]:
            p.append(f"{r.get('qid')}: top10")
        head, tail = t[:depth], t[depth:]
        if r["rerank"].get("spec_sha256") != RR.SPEC_SHA256 or r["rerank"].get("pairs") != depth or \
                not all(isinstance(x.get("rerank_score"), float) and math.isfinite(x["rerank_score"]) for x in head) or \
                sorted(x.get("dense_rank") for x in head) != list(range(1, depth + 1)):
            p.append(f"{r.get('qid')}: treatment")
        if any("rerank_score" in x for x in tail) or [x.get("dense_rank") for x in tail] != list(range(depth + 1, 51)) or \
                [x["chunk_id"] for x in tail] != a[depth:] or r["rerank"].get("candidate_depth", 50) != depth:
            p.append(f"{r.get('qid')}: dense tail")
    return p


# ---------------------------------------------------------------- publication (create-only, series prefix only)
def publish(bucket, files: dict, prefix: str) -> dict:
    if not prefix.startswith(OUTPUT_PREFIX) or ".." in prefix:
        raise RPDenied("DENY_OUTPUT_PREFIX", prefix)
    receipt = {}
    for name, path in sorted(files.items()):
        blob = bucket.blob(prefix + name)
        blob.upload_from_filename(str(path), if_generation_match=0, retry=None, timeout=300)
        receipt[name] = {"sha256": sha256_file(path), "bytes": path.stat().st_size, "generation": blob.generation}
    data = json.dumps(receipt, indent=1, sort_keys=True).encode()
    bucket.blob(prefix + "UPLOAD_RECEIPT.json").upload_from_string(data, if_generation_match=0, retry=None, timeout=60)
    return receipt


# ---------------------------------------------------------------- job orchestration (app venv)
def job(phase: str) -> int:
    from google.cloud import storage
    ev = WORK / "rp_out"
    ev.mkdir(parents=True, exist_ok=True)
    execution = os.environ.get("CLOUD_RUN_EXECUTION", "local")
    summary = {"schema": RECEIPT_SCHEMA, "series": SERIES, "experiment": EXPERIMENT, "phase": phase, "execution": execution,
               "task_index": os.environ.get("CLOUD_RUN_TASK_INDEX"), "task_attempt": os.environ.get("CLOUD_RUN_TASK_ATTEMPT"),
               "research_rp_sha256": sha256_file(Path(__file__)), "status": "FAIL", "steps": {}}
    t_start = time.time()
    deadline = t_start + PROFILE["task_timeout_s"] - 300  # leave the publication reserve
    client = storage.Client(project="scholarlens-dev")
    bucket = client.bucket(BUCKET)
    files = {}
    try:
        cfg, raw = load_config_pinned(bucket)
        summary["config"] = {"object": CONFIG_OBJECT, "generation": int(os.environ["RP_CONFIG_GENERATION"]), "sha256": sha256_bytes(raw)}
        summary["steps"]["config"] = "PASS"
        probes = scope_probes(client)
        (ev / "scope_probes.json").write_text(json.dumps(probes, indent=1, sort_keys=True), "utf-8")
        files["scope_probes.json"] = ev / "scope_probes.json"
        summary["steps"]["scope_probes"] = probes["status"]
        if probes["status"] != "PASS":
            raise RPDenied("STOP_SCOPE_PROBE", json.dumps(probes["results"]))
        if phase == "smoke":
            out = Path("/tmp/out")
            out.mkdir(parents=True, exist_ok=True)
            env = {**os.environ, "SMOKE_PINS": smoke_pins(cfg)}
            rc = subprocess.run([AVENV, str(HERE / "cloud_smoke.py"), "stage", "--out", str(out)], env=env, timeout=900).returncode
            if rc == 0:
                rc = subprocess.run([RVENV, str(HERE / "cloud_smoke.py"), "measure", "--out", str(out)], env=env, timeout=1500).returncode
            rep = subprocess.run([AVENV, str(HERE / "cloud_smoke.py"), "report", "--out", str(out), "--rc", str(rc)], env=env,
                                 timeout=120, capture_output=True, text=True)
            (ev / "smoke_report.json").write_text(rep.stdout, "utf-8")
            print(rep.stdout.strip()[-4000:])
            files.update({"smoke_report.json": ev / "smoke_report.json"})
            for n in ("stage.json", "measure.json"):
                if (out / n).exists():
                    files[f"smoke_{n}"] = out / n
            summary["steps"]["smoke"] = "PASS" if rep.returncode == 0 else "FAIL"
        else:
            t0 = time.time()
            staged = stage_all(bucket, cfg, WORK, min(deadline, t0 + 900))
            (ev / "staging.json").write_text(json.dumps({"objects": staged, "seconds": time.time() - t0}, indent=1, sort_keys=True), "utf-8")
            files["staging.json"] = ev / "staging.json"
            summary["steps"]["staging"] = "PASS"
            (WORK / "config.json").write_bytes(raw)
            env = {"PATH": os.environ["PATH"], "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONUTF8": "1",
                   "PYTHONPATH": f"{HERE / 'netguard'}:/app/src:{HERE}", "NETGUARD": "1", "WORK": str(WORK),
                   "HF_HOME": str(WORK / "hf"), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
                   "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4", "E000_ADMIN_URL": os.environ["SARAG_TEST_RAG_ADMIN_URL"],
                   "RP_EXPERIMENT": EXPERIMENT}
            left = int(deadline - time.time())
            r = subprocess.run([RVENV, str(Path(__file__)), "run", "--work", str(WORK), "--out", str(ev)], env=env,
                               timeout=max(60, left), capture_output=True, text=True)
            (ev / "run.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
            files.update({"run.log": ev / "run.log", "run_receipt.json": ev / "run_receipt.json"})
            receipt = json.loads((ev / "run_receipt.json").read_text("utf-8"))
            summary["steps"]["run"] = receipt["status"]
            if receipt["status"] == "COMPLETED":
                files["rankings.jsonl"] = ev / "rankings.jsonl"
                if KIND == "chunking":
                    files.update({"chunk_vectors.jsonl": ev / "chunk_vectors.jsonl", "query_vectors.jsonl": ev / "query_vectors.jsonl"})
                    staged = [json.loads(x) for x in (WORK / "inputs" / "chunks.jsonl").read_text("utf-8").split("\n") if x]
                    chunk_doc = {r["chunk_id"]: r["document_id"] for r in staged}  # bytes verified at staging (sha256)
                    problems = dense_output_problems((ev / "rankings.jsonl").read_bytes(), cfg["expect"]["queries_qids_sha256"],
                                                     chunk_doc)
                else:
                    problems = output_problems((ev / "rankings.jsonl").read_bytes(), cfg["expect"]["queries_qids_sha256"])
                if KIND == "chunk_rerank":  # inputs verified at staging (generation + sha256)
                    staged = [json.loads(x) for x in (WORK / "inputs" / "chunks.jsonl").read_text("utf-8").split("\n") if x]
                    problems = problems + replay_problems((ev / "rankings.jsonl").read_bytes(),
                                                          (WORK / "inputs" / "dense_rankings.jsonl").read_bytes(),
                                                          {r["chunk_id"]: r["document_id"] for r in staged})
                summary["output_integrity"] = problems or "PASS"
                summary["steps"]["output_integrity"] = "PASS" if not problems else "FAIL"
                summary["files_sha256"] = {n: sha256_file(p) for n, p in files.items() if p.exists()}
        summary["status"] = "PASS" if all(v in ("PASS", "COMPLETED") for v in summary["steps"].values()) else "FAIL"
    except Exception as err:  # noqa: BLE001
        summary.update(error_type=type(err).__name__, error_code=getattr(err, "code", None),
                       error_detail=(getattr(err, "detail", "") or "")[:600])
    summary["wall_seconds"] = time.time() - t_start
    (ev / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True, default=str), "utf-8")
    files["summary.json"] = ev / "summary.json"
    try:
        upload = publish(bucket, {n: p for n, p in files.items() if p.exists()}, f"{OUTPUT_PREFIX}{phase}/{execution}/")
        print(json.dumps({"published": f"{OUTPUT_PREFIX}{phase}/{execution}/", "files": len(upload)}))
    except Exception as err:  # noqa: BLE001
        print(json.dumps({"publish": "FAILED", "error": type(err).__name__}))
        summary["status"] = "FAIL"
    print(json.dumps({"SERIES": SERIES, "PHASE": phase, "STATUS": summary["status"], "steps": summary["steps"],
                      "error": summary.get("error_code") or summary.get("error_type")}))
    return 0 if summary["status"] == "PASS" else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=("job", "run", "validate"))
    ap.add_argument("--work", type=Path, default=WORK)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--config", type=Path)
    a = ap.parse_args(argv)
    if a.phase == "validate":  # operator check of a configuration file before upload
        problems = config_problems(json.loads(a.config.read_bytes()))
        print(json.dumps({"config": str(a.config), "problems": problems}))
        return 0 if not problems else 1
    if a.phase == "run":
        cfg = json.loads((a.work / "config.json").read_bytes())
        if config_problems(cfg):
            return 2
        return 0 if run_main(a.work, a.out, cfg)["status"] == "COMPLETED" else 1
    phase = os.environ.get("RP_PHASE", "")
    if phase not in ("smoke", "main"):
        print(json.dumps({"status": "FAIL", "code": "RP_PHASE"}))
        return 2
    return job(phase)


if __name__ == "__main__":
    sys.exit(main())

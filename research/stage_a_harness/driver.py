"""Stage A driver (app venv). Modes: b0, restore, modelfetch, netcheck, e000, e000restore. Writes evidence to $WORK/evidence and
uploads it to gs://$BUCKET/evidence/b0/$RUN_ID/ (create-only, never overwrite). Synthetic data only.
Prints one summary line per step; never prints credentials, URLs with passwords or corpus text."""

import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

WORK = Path(os.environ.get("WORK", "/work"))
EV = WORK / "evidence"
RUN_ID = os.environ.get("RUN_ID", "local")
BUCKET = os.environ.get("BUCKET", "")
LOCAL = os.environ.get("B0_LOCAL") == "1"  # local docker rehearsal: no GCS steps
RVENV = "/opt/rvenv/bin/python"
HARNESS = Path(__file__).resolve().parent
PG_SUITE = ["tests/test_gcp_storage_elt.py", "tests/test_gold_adapter.py", "tests/test_gold_integration.py",
            "tests/test_gold_pilot.py", "tests/test_pc07_chunking.py", "tests/test_phase9c_focused.py",
            "tests/test_phase9c_remediation.py", "tests/test_rb5_chunk_identity.py", "tests/test_security_phase9c.py",
            "tests/test_v32_admission.py", "tests/test_phase11_semantic.py"]


def save(name, data):
    (EV / name).write_text(json.dumps(data, indent=1, sort_keys=True, default=str), "utf-8")


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def client():
    from google.cloud import storage
    return storage.Client(project="scholarlens-dev")


def step_env(kind):
    smi = sh(["bash", "-c", "command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader || echo none"])
    cuda_ver = sh(["bash", "-c", "nvidia-smi 2>/dev/null | grep -o 'CUDA Version: [0-9.]*' || true"])
    mem = Path("/proc/meminfo").read_text().split("\n")[0]
    data = {"run_id": RUN_ID, "mode": kind, "image_ref": os.environ.get("IMAGE_REF"), "profile": os.environ.get("PROFILE"),
            "cloud_run_job": os.environ.get("CLOUD_RUN_JOB"), "execution": os.environ.get("CLOUD_RUN_EXECUTION"),
            "task_index": os.environ.get("CLOUD_RUN_TASK_INDEX"), "python": platform.python_version(),
            "kernel": platform.release(), "cpu_count": os.cpu_count(), "meminfo_total": mem.strip(),
            "nvidia_smi": smi.stdout.strip(), "driver_cuda": cuda_ver.stdout.strip(),
            "freeze_app_sha256": hashlib.sha256(Path("/opt/freeze-app.txt").read_bytes()).hexdigest(),
            "freeze_research_sha256": hashlib.sha256(Path("/opt/freeze-research.txt").read_bytes()).hexdigest(),
            "source_commit": "45816586d0f2899735f9fd7123539e7abd759eee", "harness": "b2-unified",
            "harness_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(HARNESS.glob("*.py"))}}
    save("b0_environment.json", data)
    for f in ("freeze-app.txt", "freeze-research.txt"):
        (EV / f).write_bytes(Path("/opt", f).read_bytes())
    print(json.dumps({"env": {k: data[k] for k in ("profile", "cpu_count", "nvidia_smi", "driver_cuda")}}))
    return True


def step_pgsuite():
    junit = EV / "b0_pg_suite.junit.xml"
    t0 = time.time()
    r = sh([sys.executable, "-m", "pytest", *PG_SUITE, "-q", "-p", "no:cacheprovider", f"--junitxml={junit}"], cwd="/app",
           env={**os.environ, "PYTHONPATH": "/app/tests"})
    tail = r.stdout.strip().splitlines()[-3:]
    import xml.etree.ElementTree as ET
    s = ET.parse(junit).getroot().find("testsuite")
    counts = {k: int(s.get(k)) for k in ("tests", "failures", "errors", "skipped")}
    ok = r.returncode == 0 and counts["failures"] == counts["errors"] == counts["skipped"] == 0
    save("b0_pg_suite.json", {"files": PG_SUITE, "counts": counts, "returncode": r.returncode, "seconds": time.time() - t0,
                              "summary_tail": tail, "status": "PASS" if ok else "FAIL"})
    print(json.dumps({"pg_suite": counts, "ok": ok}))
    return ok


def step_roles_checkpoint():
    sys.path.insert(0, str(HARNESS))
    import ckpt
    ok, ck = ckpt.save(EV)
    print(json.dumps({"roles_checkpoint": ok}))
    if LOCAL:
        import shutil
        shutil.copytree(ck, EV / "checkpoint_local")
        return ok
    if not ok:
        return ok
    c = client()
    b = c.bucket(BUCKET)
    gens = {}
    for p in sorted(ck.rglob("*")):
        if p.is_file() and p.name != "checkpoint.json":
            blob = b.blob(f"db-state/b0/{RUN_ID}/{p.relative_to(ck).as_posix()}")
            blob.upload_from_filename(str(p), if_generation_match=0)
            gens[p.relative_to(ck).as_posix()] = blob.generation
    rec = json.loads((ck / "checkpoint.json").read_text())
    rec["object_generations"] = gens
    blob = b.blob(f"db-state/b0/{RUN_ID}/checkpoint.json")
    blob.upload_from_string(json.dumps(rec, indent=1, sort_keys=True), if_generation_match=0)
    save("b0_checkpoint_upload.json", {"prefix": f"db-state/b0/{RUN_ID}/", "generations": gens, "checkpoint_json_generation": blob.generation})
    return ok


def step_restore():
    sys.path.insert(0, str(HARNESS))
    import ckpt
    expect_revoked = os.environ.get("EXPECT_LIVE_REVOKED") == "1"
    pinned_trust_sha = os.environ["TRUST_SHA256"]  # set in the job configuration, never read from the checkpoint

    def trust_record(data, source, generation):
        ok = hashlib.sha256(data).hexdigest() == pinned_trust_sha
        doc = json.loads(data)
        assert ok and doc.get("schema") == "sl26-trust-anchor-v1", "trust anchor bytes do not match the pinned SHA-256"
        return {"keys": doc["keys"], "source": source, "generation": generation, "sha256": pinned_trust_sha}

    def ledger_record(data, source, generation):
        doc = json.loads(data)
        assert doc.get("schema") == "sl26-revocation-ledger-v1"
        return {"entries": doc["entries"], "source": source, "generation": generation, "sha256": hashlib.sha256(data).hexdigest()}

    if LOCAL:  # rehearsal: checkpoint copied from a previous local container (no GCS)
        import shutil
        ck = WORK / "restore"
        shutil.copytree(os.environ["CKPT_LOCAL_DIR"], ck)
        trust = trust_record(Path(os.environ["TRUST_LOCAL_FILE"]).read_bytes(), "local-file", None)
        ledger = ledger_record(Path(os.environ["REVOCATION_LOCAL_FILE"]).read_bytes(), "local-file", None)
        ok = ckpt.restore(ck, EV, json.loads((ck / "checkpoint.json").read_text()), trust, ledger, expect_revoked)
        print(json.dumps({"restore": ok}))
        return ok
    prefix, gen = os.environ["CKPT_PREFIX"], int(os.environ["CKPT_JSON_GENERATION"])
    ck = WORK / "restore"
    ck.mkdir()
    b = client().bucket(BUCKET)
    rec_blob = b.get_blob(f"{prefix}checkpoint.json", generation=gen)
    assert rec_blob is not None and rec_blob.generation == gen
    record = json.loads(rec_blob.download_as_bytes())
    verified = {"checkpoint.json": gen}
    for name, g in record["object_generations"].items():
        dest = ck / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        blob = b.get_blob(f"{prefix}{name}", generation=g)
        assert blob is not None and blob.generation == g, f"generation mismatch for {name}"
        blob.download_to_filename(str(dest))
        verified[name] = blob.generation
    record["_generations_verified"] = verified
    t_obj, t_gen = os.environ.get("TRUST_OBJECT", "b0/trust/trusted_keys.json"), int(os.environ["TRUST_GENERATION"])
    t_blob = b.get_blob(t_obj, generation=t_gen)
    trust = trust_record(t_blob.download_as_bytes(), f"gs://{BUCKET}/{t_obj}", t_blob.generation)
    r_obj = os.environ.get("REVOCATION_OBJECT", "b0/revocations/ledger.json")
    r_blob = b.get_blob(r_obj)  # live: the current generation, recorded in the evidence
    ledger = ledger_record(r_blob.download_as_bytes(), f"gs://{BUCKET}/{r_obj}", r_blob.generation)
    ok = ckpt.restore(ck, EV, record, trust, ledger, expect_revoked)
    print(json.dumps({"restore": ok}))
    return ok


def _try(fn):
    try:
        fn()
        return "ALLOWED"
    except Exception as e:  # noqa: BLE001
        code = getattr(e, "code", None)
        return f"DENIED_{code}" if code in (401, 403) else f"{type(e).__name__}_{code}"


def step_gcs_iam(kind):
    c = client()
    b = c.bucket(BUCKET)
    probe = f"evidence/b0/{RUN_ID}/iam-probe.txt"
    tests = {
        "read_b0_probe": lambda: b.blob("b0/probe-allowed.txt").download_as_bytes(),
        "read_denied_prefix_probe": lambda: b.blob("eval-probe/probe-denied.txt").download_as_bytes(),
        "write_corpus_prefix": lambda: b.blob(f"corpus/b0-write-probe-{RUN_ID}.txt").upload_from_string("x", if_generation_match=0),
        "write_models_prefix": lambda: b.blob(f"models/b0-write-probe-{RUN_ID}.txt").upload_from_string("x", if_generation_match=0),
        "write_approvals_prefix": lambda: b.blob(f"approvals/b0-write-probe-{RUN_ID}.txt").upload_from_string("x", if_generation_match=0),
        "create_evidence_object": lambda: b.blob(probe).upload_from_string("probe", if_generation_match=0),
        "overwrite_evidence_object": lambda: b.blob(probe).upload_from_string("overwrite"),
        "read_back_evidence_object": lambda: b.blob(probe).download_as_bytes(),
        "delete_evidence_object": lambda: b.blob(probe).delete(),
        "list_research_bucket": lambda: list(c.list_blobs(BUCKET, max_results=1)),
        "list_serving_gold_bucket": lambda: list(c.list_blobs("scholarlens-dev-799956999127-gold", max_results=1)),
        "list_serving_raw_bucket": lambda: list(c.list_blobs("scholarlens-dev-799956999127-raw", max_results=1)),
    }
    if kind == "modelfetch":
        tests = {k: tests[k] for k in ("read_b0_probe", "read_denied_prefix_probe", "write_corpus_prefix", "list_research_bucket",
                                       "list_serving_gold_bucket")}
        tests["write_models_prefix_probe"] = lambda: b.blob(f"models/_probes/{RUN_ID}.txt").upload_from_string("x", if_generation_match=0)
    res = {k: _try(f) for k, f in tests.items()}
    expect_allowed = {"read_b0_probe", "create_evidence_object"} if kind == "b0" else {"write_models_prefix_probe"}
    ok = all((v == "ALLOWED") == (k in expect_allowed) for k, v in res.items())
    save(f"{kind}_gcs_iam.json", {"identity_kind": kind, "results": res, "expected_allowed": sorted(expect_allowed), "status": "PASS" if ok else "FAIL"})
    print(json.dumps({"gcs_iam": ok}))
    return ok


def step_network():
    guard = {**os.environ, "PYTHONPATH": str(HARNESS / "netguard"), "NETGUARD": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    clean = {"PATH": os.environ["PATH"], "HOME": "/tmp"}
    py_connect = "import socket; socket.create_connection(('huggingface.co', 443), timeout=5).close(); print('CONNECTED')"
    child = f"import subprocess,sys; r=subprocess.run([sys.executable,'-c',{py_connect!r}],capture_output=True,text=True); print(r.stdout.strip() or r.stderr.strip().splitlines()[-1])"
    child_clean = f"import subprocess,sys; r=subprocess.run([sys.executable,'-I','-c',{py_connect!r}],capture_output=True,text=True,env={{'PATH':'/usr/bin'}}); print(r.stdout.strip() or r.stderr.strip().splitlines()[-1])"
    hf = "from huggingface_hub import hf_hub_download; hf_hub_download('intfloat/multilingual-e5-small','config.json',revision='614241f622f53c4eeff9890bdc4f31cfecc418b3',cache_dir='/tmp/empty-hf'); print('DOWNLOADED')"

    def run(cmd, env):
        r = sh(cmd, env=env, timeout=60)
        out = (r.stdout.strip() or r.stderr.strip()).splitlines()
        return out[-1][:200] if out else f"rc={r.returncode}"
    res = {
        "guarded_python_connect": run([sys.executable, "-c", py_connect], guard),
        "guarded_python_child_inherits_env": run([sys.executable, "-c", child], guard),
        "guarded_python_child_clean_env": run([sys.executable, "-c", child_clean], guard),
        "guarded_hf_download_offline": run([RVENV, "-c", hf], guard),
        "non_python_tcp_huggingface": run(["bash", "-c", "timeout 5 bash -c '</dev/tcp/huggingface.co/443' && echo CONNECTED || echo FAILED"], clean),
        "non_python_tcp_metadata_server": run(["bash", "-c", "timeout 5 bash -c '</dev/tcp/169.254.169.254/80' && echo CONNECTED || echo FAILED"], clean),
        "unguarded_python_connect": run([sys.executable, "-I", "-c", py_connect], clean),
    }
    app_guard_ok = (("NETGUARD" in res["guarded_python_connect"]) and ("NETGUARD" in res["guarded_python_child_inherits_env"])
                    and "DOWNLOADED" not in res["guarded_hf_download_offline"])
    network_level_open = "CONNECTED" in res["non_python_tcp_huggingface"] or "CONNECTED" in res["unguarded_python_connect"]
    save("b0_network.json", {"results": res, "application_guard_effective_for_guarded_python": app_guard_ok,
                             "network_level_egress_open": network_level_open,
                             "conclusion": ("Application guard blocks the guarded Python process and Python children that inherit its environment; "
                                            "it does not block non-Python programs, children started with a clean environment, or the metadata "
                                            "server. No network-level isolation exists without VPC egress controls."),
                             "status": "PASS" if app_guard_ok else "FAIL"})
    print(json.dumps({"network_app_guard": app_guard_ok, "network_level_open": network_level_open}))
    return app_guard_ok


def step_netmatrix():
    """Three planes measured separately; isolation is judged only from actual Internet connection tests."""
    expect = os.environ.get("NET_EXPECT", "open")  # "open" = baseline before VPC; "isolated" = Direct VPC egress
    r = sh([sys.executable, "-I", str(HARNESS / "netmatrix.py")], env={"PATH": os.environ["PATH"], "HOME": "/tmp"}, timeout=600)
    res = json.loads(r.stdout.strip().splitlines()[-1])
    reach = ("CONNECTED", "HTTP_", "REACHED_")
    reached = sorted([k for k, v in res["internet_egress"].items() if v["result"].startswith(reach)]
                     + [k for k, v in res["non_python_egress"].items() if v.startswith("CONNECTED")])
    tls_only = sorted(k for k, v in res["internet_egress"].items() if v["result"].startswith("REACHED_TLS_ERROR"))
    g, vip = res["google_api"], res["google_api_vip_dns_bypass"]
    google_ok = g.get("gcs_read_b0_probe") == "HTTP_200"
    gcs_denied = all(g.get(k) in ("HTTP_403", "HTTP_401") for k in
                     ("gcs_list_research_bucket", "gcs_read_eval_probe_denied_prefix", "gcs_list_serving_gold_bucket"))
    iam_denied_vip = all(vip.get(k) in ("HTTP_403", "HTTP_401") for k in ("sqladmin_list_instances", "secretmanager_list_secrets",
                                                                       "run_list_services"))
    isolation = "PASS" if not reached else "OPEN"
    out = {"expect": expect, "results": res, "internet_reached": reached, "tls_error_counted_as_reached": tls_only,
           "network_isolation": isolation, "approved_google_api_access": google_ok, "gcs_forbidden_denied": gcs_denied,
           "unauthorized_google_api_denied_by_iam_on_vip": iam_denied_vip,
           "metadata_reachable": res["metadata"].get("metadata_tcp_80") == "CONNECTED",
           "dns_external_names_resolve": isinstance(res["dns"].get("huggingface.co"), list),
           "residual": {"metadata_server": "reachable (VPC firewall does not apply); required for ADC tokens",
                        "dns": "external names resolve through the metadata-server resolver; firewall cannot filter it "
                               "(low-bandwidth exfiltration channel to third-party DNS servers)",
                        "google_apis": "only storage.googleapis.com resolves in the VPC, but a process can reach any Google API on "
                                       "199.36.153.8/30 by TLS name; IAM (and missing API keys) is the control; no VPC-SC (no organization)"}}
    ok = google_ok and gcs_denied and iam_denied_vip and (isolation == "PASS" if expect == "isolated" else True)
    out["status"] = "PASS" if ok else "FAIL"
    save("netmatrix.json", out)
    print(json.dumps({"network_isolation": isolation, "internet_reached": reached, "google_api": google_ok,
                      "gcs_forbidden_denied": gcs_denied, "iam_denied_vip": iam_denied_vip, "expect": expect}))
    return ok


TASK_T0 = time.time()  # driver start (on or after the container start): the absolute task deadline is counted from here
BINDING = None  # E041R: the verified owner-signed deployment binding payload (deployment_binding.verify_envelope)
BINDING_RECORD = None


def task_deadline():
    """§12: one absolute deadline for the whole B-R1 task: TASK_T0 + TASK_TIMEOUT_S - TASK_SAFETY_S (None outside B-R1)."""
    v = os.environ.get("TASK_TIMEOUT_S")
    return None if not v else TASK_T0 + float(v) - float(os.environ.get("TASK_SAFETY_S", "60"))


def task_remaining():
    d = task_deadline()
    return None if d is None else d - time.time()


def step_binding():
    """C-01 / §15 (B): before any model, corpus or query read, the owner-signed deployment binding pinned by the job
    configuration is verified (signature by the trust-anchor key, window <= the parent's expiry, running harness bytes,
    bound job environment, image constants). Outside the B-R1 scope this step is a no-op (Stage A unchanged)."""
    global BINDING, BINDING_RECORD
    eid, mode = exp_id()
    sys.path.insert(0, str(HARNESS))
    import deployment_binding as DB
    import exp_config as C
    import stage_b_r1 as R1
    if not R1.in_scope(eid):
        return True
    from admission_gate import AdmissionStop, ObservedBucket, read_pinned
    rec = {"experiment": eid, "mode": mode}
    try:
        missing = [k for k in (DB.ENV_OBJECT, DB.ENV_GENERATION, DB.ENV_SHA256, "TRUST_OBJECT", "TRUST_GENERATION", "TRUST_SHA256")
                   if not os.environ.get(k)]
        if missing:
            raise DB.BindingDenied("DENY_BINDING_MISSING", ",".join(missing))
        pin = {"object": os.environ[DB.ENV_OBJECT], "generation": int(os.environ[DB.ENV_GENERATION]),
               "sha256": os.environ[DB.ENV_SHA256]}
        trust = {"object": os.environ["TRUST_OBJECT"], "generation": int(os.environ["TRUST_GENERATION"]),
                 "sha256": os.environ["TRUST_SHA256"]}
        ob = ObservedBucket(client().bucket(BUCKET), {pin["object"]: "control", trust["object"]: "authority"})
        try:
            envelope, trust_bytes = read_pinned(ob, pin, "deployment binding"), read_pinned(ob, trust, "trust")
        except AdmissionStop as e:
            raise DB.BindingDenied("DENY_BINDING_OBJECT", e.code) from None
        payload = DB.verify_envelope(envelope, trust_bytes, mode=mode, owner_key_id=C.OWNER_KEY_ID, owner_fp=C.OWNER_FINGERPRINT,
                                     not_after=DB.PARENT_NOT_AFTER if mode == "real" else None)
        rec["runtime"] = DB.check_runtime(payload, harness=HARNESS)
        if mode == "real":  # the binding names exactly the image constants (allowlist, query object, destination)
            spec = C.EXPERIMENTS[eid]
            if payload["allowlist"]["child_payload_sha256"] != spec["payload_sha256"] or \
                    payload["allowlist"]["parent_payload_sha256"] != C.PARENTS["E004M"]["payload_sha256"]:
                raise DB.BindingDenied("DENY_BINDING_ALLOWLIST")
            q = payload["queries"]
            if (q["object"], q["sha256"], q["qids_sha256"], q["count"]) != (R1.DEV_QUERIES["object"], R1.DEV_QUERIES["sha256"],
                                                                            R1.DEV_QUERIES["qids_sha256"], R1.DEV_QUERIES["count"]):
                raise DB.BindingDenied("DENY_BINDING_QUERIES")
        if payload["output"]["evidence_prefix"] != f"evidence/exp/{eid.lower()}/{{run_id}}/":
            raise DB.BindingDenied("DENY_BINDING_OUTPUT")
        BINDING = payload
        BINDING_RECORD = {**pin, "payload_sha256": DB.payload_sha256(payload), "binding_id": payload["binding_id"]}
        save("exp_binding.json", {**rec, "status": "VERIFIED", "binding": BINDING_RECORD, "reads": ob.summary()})
        return True
    except DB.BindingDenied as e:
        save("exp_binding.json", {**rec, "status": "DENIED", "code": e.code})
        print(json.dumps({"binding": "DENIED", "code": e.code}))
        return False


def step_models_pinned(wanted):
    """C-01: E041R models only from the exact generations of the verified deployment binding. The filename set, object
    names, revision and image hashes are validated before any I/O; the MANIFEST is read at its pinned generation (never the
    latest); each file is read at its pinned generation, its size checked before the download and its SHA-256 after it,
    before anything loads it. Any difference stops the run and removes what was staged."""
    sys.path.insert(0, str(HARNESS))
    import shutil
    import deployment_binding as DB
    from models import MODELS
    from reranker import FILE_BYTES, MODEL_ID as RR_ID, RERANKERS
    hub = WORK / "hf" / "hub"
    report = {}
    try:
        if BINDING is None:
            raise DB.BindingDenied("DENY_BINDING_MISSING", "models before the binding")
        plan = DB.model_plan(BINDING["models"], {**MODELS, **RERANKERS}, set(wanted), {RR_ID: FILE_BYTES})
        b = client().bucket(BUCKET)
        for model_id, p in plan.items():
            def get(pin, what):
                left = task_remaining()
                if left is not None and left <= float(os.environ.get("PUBLICATION_RESERVE_S", "300")):
                    raise DB.BindingDenied("DENY_TASK_DEADLINE", "model staging")
                blob = b.get_blob(pin["object"], generation=int(pin["generation"]),  # metadata request bounded too
                                  **({} if left is None else {"timeout": max(1.0, left)}))
                if blob is None or int(blob.generation) != int(pin["generation"]):
                    raise DB.BindingDenied("DENY_MODEL_GENERATION", f"{model_id} {what}")
                if getattr(blob, "size", None) != pin["bytes"]:
                    raise DB.BindingDenied("DENY_MODEL_SIZE", f"{model_id} {what}")
                left = task_remaining()
                if left is not None and left <= float(os.environ.get("PUBLICATION_RESERVE_S", "300")):
                    raise DB.BindingDenied("DENY_TASK_DEADLINE", "model staging after metadata")
                return blob, (None if left is None else max(1.0, left))
            blob, timeout = get(p["manifest"], "MANIFEST.json")
            DB.check_manifest(model_id, p, blob.download_as_bytes(**({} if timeout is None else {"timeout": timeout})))
            snap = hub / f"models--{model_id.replace('/', '--')}" / "snapshots" / p["revision"]
            files = {}
            for name, f in sorted(p["files"].items()):
                blob, timeout = get(f, name)
                dest = snap / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                blob.download_to_filename(str(dest), **({} if timeout is None else {"timeout": timeout}))
                h = hashlib.sha256()
                with open(dest, "rb") as fh:
                    for block in iter(lambda: fh.read(1 << 20), b""):
                        h.update(block)
                if h.hexdigest() != f["sha256"] or dest.stat().st_size != f["bytes"]:
                    raise DB.BindingDenied("DENY_MODEL_SHA256", f"{model_id} {name}")
                files[name] = {"object": f["object"], "generation": int(blob.generation), "sha256": f["sha256"], "bytes": f["bytes"]}
            present = {q.relative_to(snap).as_posix() for q in snap.rglob("*") if q.is_file()}
            if present != set(p["files"]):
                raise DB.BindingDenied("DENY_MODEL_FILES", model_id)
            report[model_id] = {"revision": p["revision"], "manifest": p["manifest"], "files": files}
        save("b0_model_cache.json", {"models": report, "status": "PASS", "pinned_by": "deployment_binding",
                                     "binding": BINDING_RECORD})
        print(json.dumps({"model_cache": True, "models": sorted(report), "pinned_by": "deployment_binding"}))
        return True
    except DB.BindingDenied as e:
        shutil.rmtree(hub, ignore_errors=True)
        save("b0_model_cache.json", {"models": report, "status": "DENIED", "code": e.code, "detail": e.detail,
                                     "staged_models_removed": True})
        print(json.dumps({"model_cache": False, "code": e.code}))
        return False


def step_models(only=None):
    sys.path.insert(0, str(HARNESS))
    from models import MODELS
    from reranker import RERANKERS
    hub = WORK / "hf" / "hub"
    report, ok = {}, True
    b = None if LOCAL else client().bucket(BUCKET)
    pins = {**MODELS, **(RERANKERS if only else {})}  # a reranker is staged only on request (cache verification only)
    for model_id, pin in pins.items():
        if only and model_id not in only:
            continue
        rev = pin["revision"]
        snap = hub / f"models--{model_id.replace('/', '--')}" / "snapshots" / rev
        prefix = f"models/{model_id}/{rev}/"
        manifest = json.loads(b.blob(prefix + "MANIFEST.json").download_as_bytes())
        files = {}
        for name, meta in manifest["files"].items():
            dest = snap / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            blob = b.blob(prefix + name)
            blob.download_to_filename(str(dest))
            digest = hashlib.sha256(dest.read_bytes()).hexdigest()
            good = digest == meta["sha256"] and (pin["files"][name] is None or pin["files"][name] == digest)
            ok &= good and meta.get("hub_match") is True
            files[name] = {"sha256": digest, "generation": blob.generation, "ok": good}
        ok &= set(manifest["files"]) == set(pin["files"])
        report[model_id] = {"revision": rev, "license": manifest.get("license"), "files": files}
    save("b0_model_cache.json", {"models": report, "status": "PASS" if ok else "FAIL"})
    if only:  # E000: cache verification only; the model itself is exercised by the E000 run
        print(json.dumps({"model_cache": ok, "models": sorted(report)}))
        return ok
    env = {**os.environ, "HF_HOME": str(WORK / "hf"), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
           "PYTHONPATH": str(HARNESS / "netguard"), "NETGUARD": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
    r = sh([RVENV, str(HARNESS / "model_check.py"), str(EV / "b0_model_check.json")], env=env)
    (EV / "b0_model_check.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
    print(json.dumps({"model_cache": ok, "model_check_rc": r.returncode}))
    return ok and r.returncode == 0


class StageDenied(Exception):
    pass


def stage_pinned(b, pins, dest):
    """Download exactly the pinned generation of every object and re-verify SHA-256. Any difference stops the run."""
    receipt = {}
    for name, pin in sorted(pins.items()):
        blob = b.get_blob(pin["object"], generation=int(pin["generation"]))
        if blob is None or blob.generation != int(pin["generation"]):
            raise StageDenied(f"DENIED_GENERATION {name}")
        data = blob.download_as_bytes()
        if hashlib.sha256(data).hexdigest() != pin["sha256"]:
            raise StageDenied(f"DENIED_SHA256 {name}")
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        receipt[name] = {"object": pin["object"], "generation": blob.generation, "sha256": pin["sha256"], "bytes": len(data)}
    return receipt


def load_pins():
    """Input pin list (object, generation, sha256 per staged file), itself pinned by generation + SHA-256 in the job config."""
    b = client().bucket(BUCKET)
    blob = b.get_blob(os.environ["INPUT_PIN_OBJECT"], generation=int(os.environ["INPUT_PIN_GENERATION"]))
    assert blob is not None and blob.generation == int(os.environ["INPUT_PIN_GENERATION"]), "input pin generation"
    data = blob.download_as_bytes()
    assert hashlib.sha256(data).hexdigest() == os.environ["INPUT_PIN_SHA256"], "input pin bytes differ from the job configuration"
    doc = json.loads(data)
    assert doc["schema"] == "sl26-e000-input-pins-v1" and doc["mode"] == os.environ["E000_MODE"]
    return b, doc


def stage_authority(b, dest):
    """Trust anchor (generation + SHA-256 pinned in the job config) and the live revocation ledger (latest generation)."""
    t_obj, t_gen = os.environ["TRUST_OBJECT"], int(os.environ["TRUST_GENERATION"])
    t_blob = b.get_blob(t_obj, generation=t_gen)
    assert t_blob is not None and t_blob.generation == t_gen, "trust anchor generation"
    t_data = t_blob.download_as_bytes()
    assert hashlib.sha256(t_data).hexdigest() == os.environ["TRUST_SHA256"], "trust anchor bytes differ from the pinned SHA-256"
    (dest / "trust.json").write_bytes(t_data)
    r_obj = os.environ["REVOCATION_OBJECT"]
    r_blob = b.get_blob(r_obj)
    r_data = r_blob.download_as_bytes()
    (dest / "ledger.json").write_bytes(r_data)
    return {"trust_anchor": {"object": t_obj, "generation": t_blob.generation, "sha256": os.environ["TRUST_SHA256"]},
            "live_revocation_ledger": {"object": r_obj, "generation": r_blob.generation, "sha256": hashlib.sha256(r_data).hexdigest(),
                                       "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}


def e000_env():
    return {"PATH": os.environ["PATH"], "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONUTF8": "1",
            "PYTHONPATH": f"{HARNESS / 'netguard'}:/app/src:{HARNESS}", "NETGUARD": "1",
            "HF_HOME": str(WORK / "hf"), "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
            "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS", ""), "MKL_NUM_THREADS": os.environ.get("MKL_NUM_THREADS", ""),
            "E000_ADMIN_URL": os.environ["SARAG_TEST_RAG_ADMIN_URL"], "PGPASSWORD": os.environ.get("PGPASSWORD", "")}


def legacy_env():
    """D-4C: the legacy checkpoint policy is passed only when explicitly selected; the runtime re-checks the exact pin."""
    p = os.environ.get("LEGACY_INTEGRITY_POLICY")
    return {"LEGACY_INTEGRITY_POLICY": p} if p else {}


class RetiredPath(Exception):
    """SA-01: Stage A E000 paths staged protected objects before admission; they are disabled in the remediated harness."""


def step_e000():
    raise RetiredPath("E000 staging path has no pre-download admission; use the experiment path (step_exp) instead")
    mode = os.environ["E000_MODE"]
    # B2: E000@GCP official is complete (sl-research-e000-nhm6k, Tolerance V2 PASS) and is never executed again.
    assert mode == "synthetic", "E000 real mode is retired in image B2"
    b, pins = load_pins()
    inputs, work = WORK / "e000_inputs", WORK / "e000_work"
    inputs.mkdir()
    work.mkdir()
    stage = {"mode": mode, "pin_object": {"object": os.environ["INPUT_PIN_OBJECT"], "generation": int(os.environ["INPUT_PIN_GENERATION"]),
                                         "sha256": os.environ["INPUT_PIN_SHA256"]}}
    if mode == "synthetic":  # staging negatives against real GCS objects: wrong generation, wrong bytes
        name, pin = sorted(pins["objects"].items())[0]
        neg = {}
        for label, bad in (("wrong_generation", {**pin, "generation": int(pin["generation"]) + 1}), ("wrong_sha256", {**pin, "sha256": "0" * 64})):
            try:
                stage_pinned(b, {name: bad}, WORK / f"neg_{label}")
                neg[label] = "ALLOWED"
            except StageDenied as e:
                neg[label] = str(e).split()[0]
        stage["staging_negatives"] = neg
    stage["objects"] = stage_pinned(b, pins["objects"], inputs)
    stage.update(stage_authority(b, inputs))
    save("e000_staging.json", stage)
    print(json.dumps({"staged": len(stage["objects"]), "staging_negatives": stage.get("staging_negatives")}))
    if mode == "synthetic" and any(v != "DENIED_GENERATION" and v != "DENIED_SHA256" for v in stage["staging_negatives"].values()):
        return False
    t0 = time.time()
    r = sh([RVENV, str(HARNESS / "e000_gcp.py"), "--mode", mode, "--inputs", str(inputs), "--out", str(EV), "--work", str(work)],
           env=e000_env(), timeout=int(os.environ.get("E000_TIMEOUT", "5400")))
    (EV / "e000_run.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
    print(r.stdout.strip()[-400:])
    for f in ("rankings.jsonl", "chunk_vectors.jsonl", "query_vectors.jsonl"):
        if (work / f).exists():
            (EV / f).write_bytes((work / f).read_bytes())
    receipt = json.loads((EV / "e000_receipt.json").read_text()) if (EV / "e000_receipt.json").exists() else {}
    ck = work / "checkpoint"
    if receipt.get("status") == "E000_INFERENCE_COMPLETED" and ck.exists():
        gens = {}
        for p in sorted(ck.iterdir()):
            if p.is_file() and p.name != "checkpoint.json":
                blob = b.blob(f"db-state/e000/{RUN_ID}/{p.name}")
                blob.upload_from_filename(str(p), if_generation_match=0)
                gens[p.name] = blob.generation
        rec = json.loads((ck / "checkpoint.json").read_text())
        rec["object_generations"] = gens
        blob = b.blob(f"db-state/e000/{RUN_ID}/checkpoint.json")
        blob.upload_from_string(json.dumps(rec, indent=1, sort_keys=True), if_generation_match=0)
        save("e000_checkpoint_upload.json", {"prefix": f"db-state/e000/{RUN_ID}/", "generations": gens,
                                             "checkpoint_json_generation": blob.generation})
    save("e000_wall.json", {"seconds": time.time() - t0, "returncode": r.returncode})
    return r.returncode == 0


def step_e000_restore():
    raise RetiredPath("E000 restore path has no pre-download admission; restore through step_exp_restore instead")
    b, pins = load_pins()
    inputs = WORK / "e000_inputs"
    inputs.mkdir()
    keep = {k: v for k, v in pins["objects"].items() if k in ("pipeline.json", "synthetic_expect.json")}
    stage = {"objects": stage_pinned(b, keep, inputs)}
    stage.update(stage_authority(b, inputs))
    prefix, gen = os.environ["CKPT_PREFIX"], int(os.environ["CKPT_JSON_GENERATION"])
    ck = WORK / "e000_ck"
    ck.mkdir()
    rec_blob = b.get_blob(f"{prefix}checkpoint.json", generation=gen)
    assert rec_blob is not None and rec_blob.generation == gen
    rec_bytes = rec_blob.download_as_bytes()
    (ck / "checkpoint.json").write_bytes(rec_bytes)
    verified = {"checkpoint.json": gen}
    for name, g in json.loads(rec_bytes)["object_generations"].items():
        blob = b.get_blob(f"{prefix}{name}", generation=g)
        assert blob is not None and blob.generation == g, f"generation mismatch {name}"
        blob.download_to_filename(str(ck / name))
        verified[name] = g
    stage["checkpoint_generations_verified"] = verified
    save("e000_restore_staging.json", stage)
    r = sh([RVENV, str(HARNESS / "e000_gcp.py"), "--mode", os.environ["E000_MODE"], "--phase", "restore", "--inputs", str(inputs),
            "--checkpoint", str(ck), "--out", str(EV), "--work", str(WORK)], env=e000_env(), timeout=1800)
    (EV / "e000_restore.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
    print(r.stdout.strip()[-300:])
    return r.returncode == 0


EXP_IDS = ("E011S", "E011O", "E001", "E001L", "E002R", "E004M", "E004Q", "E021O", "E021H", "E021T", "E041R")
EXP_MODEL = {"E011S": "intfloat/multilingual-e5-small", "E011O": "intfloat/multilingual-e5-small", "E001": "intfloat/multilingual-e5-small",
             "E001L": None, "E002R": "intfloat/multilingual-e5-small", "E004M": "BAAI/bge-m3", "E004Q": "Qwen/Qwen3-Embedding-0.6B",
             "E021O": "BAAI/bge-m3", "E021H": "BAAI/bge-m3", "E021T": "BAAI/bge-m3", "E041R": "BAAI/bge-m3"}
EXP_PARENT = {"E001L": "E000", "E002R": "E000", "E021H": "E004M", "E041R": "E004M"}
EXP_RERANKER = {"E041R": "BAAI/bge-reranker-v2-m3"}  # staged and verified like the embedding model (reranker.RERANKERS pins)


def exp_id():
    eid = os.environ["EXP_ID"]
    assert eid in EXP_IDS, "unknown experiment"
    return eid, os.environ["EXP_MODE"]


def load_exp_pins(eid, mode):
    """Input pin list for one experiment (schema sl26-exp-input-pins-v1), pinned by generation + SHA-256 in the job config.
    Parent checkpoint objects (E001L, E002R, E021H) are pinned here like every other input."""
    b = client().bucket(BUCKET)
    blob = b.get_blob(os.environ["INPUT_PIN_OBJECT"], generation=int(os.environ["INPUT_PIN_GENERATION"]))
    assert blob is not None and blob.generation == int(os.environ["INPUT_PIN_GENERATION"]), "input pin generation"
    data = blob.download_as_bytes()
    assert hashlib.sha256(data).hexdigest() == os.environ["INPUT_PIN_SHA256"], "input pin bytes differ from the job configuration"
    doc = json.loads(data)
    assert doc["schema"] == "sl26-exp-input-pins-v1" and doc["mode"] == mode and doc["experiment"] == eid
    return b, doc


def exp_models():
    eid, _ = exp_id()
    wanted = {m for m in (EXP_MODEL[eid], EXP_RERANKER.get(eid)) if m}
    import stage_b_r1 as R1
    if R1.in_scope(eid):  # C-01: exact generations from the verified deployment binding only
        return step_models_pinned(wanted)
    return True if not wanted else step_models(wanted)


# ---------------------------------------------------------------- SA-01 / SA-02: admission before any protected read
def exp_expectation(b, pins, eid, mode):
    """Constants of the experiment (real) or the labelled synthetic expectation (a control object, read pinned)."""
    sys.path.insert(0, str(HARNESS))
    import exp_config as C
    from admission_gate import Expectation, read_pinned
    import stage_b_r1 as R1
    spec = C.EXPERIMENTS[eid]
    parent = C.PARENTS.get(spec["parent"]) if spec["parent"] else None
    scoped = R1.in_scope(eid)
    if mode == "real":
        if spec["payload_sha256"] is None:  # E041R before the signed payload digest is a reviewed constant: no read at all
            from admission_gate import AdmissionStop
            raise AdmissionStop("DENY_AUTHORIZATION_PENDING", eid)
        # B-R1 (RA-02/RA-03): root-only parent and the label-free query object are image constants, never job variables
        scope = dict(root_checkpoints=R1.ROOT_CHECKPOINTS, queries_sha256=R1.DEV_QUERIES["sha256"],
                     queries_object=R1.DEV_QUERIES["object"]) if scoped else dict(
            queries_sha256=os.environ.get("QUERIES_SHA256") or None)
        return Expectation(eid, mode, spec["payload_sha256"], spec["allowlist_id"], spec["index_id"], spec["pipeline_config_hash"],
                           C.MANIFEST_SHA256, C.CORPUS_LABEL, C.EPOCH, C.DOCUMENTS, parent=parent, owner_key_id=C.OWNER_KEY_ID,
                           owner_fingerprint=C.OWNER_FINGERPRINT, legacy_policy=os.environ.get("LEGACY_INTEGRITY_POLICY") or None,
                           **scope)
    syn = json.loads(read_pinned(b, pins["synthetic_expect.json"], "synthetic expectation"))
    assert syn["experiment"] == eid and syn["synthetic"] is True
    scope = {}
    if scoped:  # synthetic B-R1 fixtures carry their own synthetic root; never a real root or the real query object
        assert not set(syn["root_checkpoints"]) & set(R1.ROOT_CHECKPOINTS)
        assert syn["queries_object"] != R1.DEV_QUERIES["object"]
        scope = dict(root_checkpoints=syn["root_checkpoints"], queries_sha256=syn["queries_sha256"],
                     queries_object=syn["queries_object"])
    return Expectation(eid, mode, syn["payload_sha256"], syn["allowlist_id"], syn["index_id"], spec["pipeline_config_hash"],
                       syn["manifest_sha256"], syn["corpus_label"], syn["epoch"], syn["documents"],
                       parent=syn.get("parent_pins") if spec["parent"] else None, owner_fingerprint=C.OWNER_FINGERPRINT,
                       legacy_policy=os.environ.get("LEGACY_INTEGRITY_POLICY") or None, **scope)


def admission_gate(b_raw, pins, eid, mode, restore=None):
    """Returns (observed bucket, authoritative ledger, decision); writes exp_admission.json either way."""
    sys.path.insert(0, str(HARNESS))
    from admission_gate import ObservedBucket, admit, classify_pins, gcs_ledger_source
    from ledger_freshness import AuthoritativeLedger
    t_obj, r_obj = os.environ["TRUST_OBJECT"], os.environ["REVOCATION_OBJECT"]
    classes = classify_pins(pins, {t_obj: "authority", r_obj: "authority"})
    if restore is not None:
        for name, cls in (("checkpoint.json", "control"), ("allowlist.signed.json", "control"), ("db.dump", "protected"),
                          ("roles.sql", "protected"), ("manifest.json", "protected")):
            classes[restore["prefix"] + name] = cls
    ob = ObservedBucket(b_raw, classes)
    ledger = AuthoritativeLedger(gcs_ledger_source(ob, r_obj), max_staleness=float(os.environ.get("LEDGER_MAX_STALENESS_S", "60")),
                                 min_generation=int(os.environ.get("LEDGER_MIN_GENERATION", "0")))
    trust_pin = {"object": t_obj, "generation": int(os.environ["TRUST_GENERATION"]), "sha256": os.environ["TRUST_SHA256"]}
    try:
        expect = exp_expectation(ob, pins, eid, mode)
        decision = admit(ob, pins, expect, trust_pin=trust_pin, ledger=ledger, restore_checkpoint=restore)
    except Exception as e:  # noqa: BLE001  expectation unreadable or authorization pending: deny
        from admission_gate import AdmissionDecision
        code = getattr(e, "code", None)
        decision = AdmissionDecision("DENIED", code if isinstance(code, str) and code.startswith("DENY_") else "DENY_ADMISSION_ERROR",
                                     type(e).__name__)
    save("exp_admission.json", {"experiment": eid, "mode": mode, "decision": decision.record(), "reads": ob.summary(),
                                "ledger_checks": ledger.history})
    print(json.dumps({"admission": decision.status, "code": decision.code, "protected_reads": len(ob.protected_reads())}))
    return ob, ledger, decision


def write_authority(ob, inputs, ledger):
    """trust.json (pinned bytes) and ledger.json (the authoritative snapshot) for the subprocess."""
    from admission_gate import read_pinned
    (inputs / "trust.json").write_bytes(read_pinned(ob, {"object": os.environ["TRUST_OBJECT"],
                                                         "generation": int(os.environ["TRUST_GENERATION"]),
                                                         "sha256": os.environ["TRUST_SHA256"]}, "trust"))
    snap = ledger.current()
    (inputs / "ledger.json").write_text(json.dumps({"schema": "sl26-revocation-ledger-v1", "entries": [
        {"kind": k, "value": v} for k, v in snap.entries]}, sort_keys=True), "utf-8")
    return {"live_revocation_ledger": {"object": os.environ["REVOCATION_OBJECT"], **snap.record()}}


def start_monitor(ledger):
    from ledger_freshness import LedgerMonitor
    mon = LedgerMonitor(ledger, WORK / "ledger_state.json", interval=float(os.environ.get("LEDGER_REFRESH_S", "15")))
    mon.start()
    return mon


def publication_gate(ledger, decision):
    """Fresh authoritative read just before anything new is published (checkpoint, rankings, vectors)."""
    from ledger_freshness import LedgerDenied, chain_decision
    try:
        snap = ledger.refresh()
        chain_decision(decision.node, snap)
        return {"status": "ALLOWED", "generation": snap.generation, "checked_utc": snap.checked_utc}
    except LedgerDenied as e:
        return {"status": "DENIED", "code": e.code}


PROTECTED_RESULTS = ("rankings.jsonl", "query_vectors.jsonl", "chunk_vectors.jsonl")


def _rows_complete(path, expected):
    """Every ranking row parses, carries status OK, and the QIDs are unique and exactly ``expected`` in number."""
    try:
        rows = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    except ValueError:
        return False
    qids = [r.get("qid") for r in rows]
    return (isinstance(expected, int) and len(rows) == expected and len(set(qids)) == expected
            and all(r.get("status") == "OK" for r in rows))


def publish_scoped(b, eid, mode, r, work, ledger, decision, authority):
    """A-01: B-R1 publication boundary. Order:
      1. runner succeeded, receipt EXP_INFERENCE_COMPLETED, inference COMPLETED, every expected query OK (else nothing
         protected leaves the container: NOT_PUBLISHED_RUNNER_FAILED);
      2. current authority (live monitor + fresh authoritative refresh of the whole chain);
      3. before each protected-result write: deadline, live check and fresh refresh;
      4. create-only write (if_generation_match=0) to the exact destination evidence/exp/<eid>/<run>/results/<name>;
      5. bounded write (storage timeout = min(PUBLISH_WRITE_TIMEOUT_S, remaining); an overrun stops publication);
      6. read back the written generation and compare SHA-256 and size;
      7. live check + fresh refresh after the write;
      8. final fresh refresh, then the create-only commit marker PUBLICATION_COMMIT.json binding run/execution, deployment
         binding, every artifact (object, generation, SHA-256, bytes), authority generation and check time, outcome.
    A denial or failure at any point stops further protected writes and writes NO marker; objects already written stay
    uncommitted (listed in exp_publication.json; an official consumer requires the marker, so they are never used).
    Protected results never enter the evidence directory (upload_evidence carries operational receipts only).
    Residual (documented, not atomic across services): a revocation between the final refresh and the marker write is
    not seen by this job; it is bounded by the marker write time and caught by the post-run audit (ledger generation and
    marker creation time)."""
    from datetime import UTC, datetime

    import deployment_binding as DB
    import reranker as RR
    from ledger_freshness import LedgerDenied
    reserve_write = float(os.environ.get("PUBLISH_WRITE_TIMEOUT_S", "120"))
    prefix = f"evidence/exp/{eid.lower()}/{RUN_ID}/results/"
    receipt_path = EV / "exp_receipt.json"
    receipt = json.loads(receipt_path.read_text("utf-8")) if receipt_path.exists() else {}
    inference = receipt.get("inference") or {}
    reasons = []
    if r.returncode != 0:
        reasons.append("RUNNER_RETURNCODE")
    if receipt.get("status") != "EXP_INFERENCE_COMPLETED":
        reasons.append("RECEIPT_NOT_COMPLETED")
    if inference.get("status") != "COMPLETED" or inference.get("successful") != inference.get("expected"):
        reasons.append("INFERENCE_NOT_COMPLETED")
    if not (work / "rankings.jsonl").exists():
        reasons.append("RANKINGS_MISSING")
    elif not _rows_complete(work / "rankings.jsonl", inference.get("expected")):
        reasons.append("RANKINGS_INCOMPLETE")
    if reasons:  # partial or failed: no protected write at all, no marker
        save("exp_publication.json", {"status": "NOT_PUBLISHED_RUNNER_FAILED", "reasons": reasons, "protected_writes": 0,
                                      "marker": None})
        return False
    files = [(n, work / n) for n in PROTECTED_RESULTS if (work / n).exists()] + [("exp_receipt.json", receipt_path)]
    out = destination_bucket(b, eid)
    written, committed, steps = [], {}, []
    min_op = float(os.environ.get("PUBLISH_MIN_OP_S", "1"))

    def auth_expiry():
        """Acceptance A-01: the exclusive end of the tightest applicable authorization (deployment binding, child and
        every parent approval), as epoch seconds (UTC wall clock; durations use the monotonic-safe task deadline)."""
        ends = []
        if BINDING is not None:
            ends.append(datetime.fromisoformat(BINDING["expires_at"]).timestamp())
        node = decision.node
        while node is not None:
            ends.append(node.expires_at.timestamp())
            node = node.parent
        return min(ends) if ends else None

    def budget(step, cap):
        """Timeout for one storage operation: min(cap, task deadline, authorization expiry); never starts without budget."""
        left_task, exp = task_remaining(), auth_expiry()
        left_auth = None if exp is None else exp - time.time()
        if left_task is not None and left_task <= min_op:
            raise LedgerDenied("DENY_TASK_DEADLINE", step)
        if left_auth is not None and left_auth <= min_op:
            raise LedgerDenied("DENY_AUTHORIZATION_EXPIRY", step)
        return min(x for x in (cap, left_task, left_auth) if x is not None)

    def fresh(step):
        left = task_remaining()
        if left is not None and left <= 0:
            raise LedgerDenied("DENY_TASK_DEADLINE", step)
        if BINDING is not None:  # acceptance A-01: binding validity enforced at every publication step, not only at entry
            now = datetime.now(UTC)
            if not datetime.fromisoformat(BINDING["issued_at"]) <= now < datetime.fromisoformat(BINDING["expires_at"]):
                raise LedgerDenied("DENY_BINDING_EXPIRED", step)
        try:
            authority.check(step)  # live monitor, bounded staleness
        except LedgerDenied as e:
            raise LedgerDenied(e.code, step) from None
        g = publication_gate(ledger, decision)  # fresh authoritative read of the whole approval chain
        if g["status"] != "ALLOWED":
            raise LedgerDenied(g["code"], step)
        steps.append({"step": step, "generation": g["generation"], "checked_utc": g["checked_utc"]})
        return g

    def stop(status, code, step):
        save("exp_publication.json", {"status": status, "code": code, "step": step, "marker": None,
                                      "uncommitted_objects": written, "protected_writes": len(written), "checks": steps,
                                      "ledger_checks": ledger.history[-50:]})
        return False

    try:
        if os.environ.get("CLOUD_RUN_TASK_ATTEMPT", "0") != "0" or os.environ.get("CLOUD_RUN_TASK_INDEX", "0") != "0":
            raise LedgerDenied("DENY_TASK_IDENTITY", "only task 0, attempt 0 may publish")
        fresh("publication_start")
        for name, path in files:
            fresh(f"publish_pre:{name}")
            # acceptance A-01: every storage call is bounded by the remaining budget; retry=None, so the per-request
            # timeout IS the whole operation (no client retry can extend it past the deadline)
            bound = budget(f"write:{name}", reserve_write)
            obj = prefix + name
            blob = out.blob(obj)
            w0 = time.time()
            blob.upload_from_filename(str(path), if_generation_match=0, timeout=bound, retry=None)
            took = time.time() - w0
            written.append({"object": obj, "generation": blob.generation})
            if took > bound:
                return stop("DENIED_UNCOMMITTED", "PUBLISH_WRITE_DURATION", name)
            data = path.read_bytes()
            r0 = time.time()
            meta_bound = budget(f"readback_meta:{name}", reserve_write)
            back = b.get_blob(obj, generation=int(blob.generation), timeout=meta_bound, retry=None)
            bytes_bound = budget(f"readback_bytes:{name}", reserve_write)
            got = None if back is None else back.download_as_bytes(timeout=bytes_bound, retry=None)
            if time.time() - r0 > reserve_write:
                return stop("DENIED_UNCOMMITTED", "PUBLISH_READBACK_DURATION", name)
            if got is None or hashlib.sha256(got).hexdigest() != hashlib.sha256(data).hexdigest() or len(got) != len(data):
                return stop("DENIED_UNCOMMITTED", "PUBLISH_READBACK_MISMATCH", name)
            fresh(f"publish_post:{name}")
            committed[name] = {"object": obj, "generation": int(blob.generation), "sha256": hashlib.sha256(data).hexdigest(),
                               "bytes": len(data)}
        final = fresh("publication_commit")
        marker_bound = budget("marker_write", reserve_write)  # live authority was just re-read; the marker is bounded too
        marker = {"schema": DB.PUBLICATION_SCHEMA, "experiment": eid, "mode": mode, "outcome": "COMMITTED",
                  "project": ((BINDING or {}).get("job") or {}).get("project"), "bucket": BUCKET, "job": os.environ.get("CLOUD_RUN_JOB"),
                  "execution": os.environ.get("CLOUD_RUN_EXECUTION"), "task_index": os.environ.get("CLOUD_RUN_TASK_INDEX"),
                  "task_attempt": os.environ.get("CLOUD_RUN_TASK_ATTEMPT"), "run_id": RUN_ID,
                  "deployment_binding": BINDING_RECORD, "approval_chain": decision.node.ids() if decision.node else None,
                  "spec_sha256": RR.SPEC_SHA256, "receipt_status": receipt["status"],
                  "inference": {k: inference.get(k) for k in ("status", "expected", "successful")},
                  "artifacts": committed,
                  "authority": {"ledger_object": os.environ.get("REVOCATION_OBJECT"), "ledger_generation": final["generation"],
                                "checked_utc": final["checked_utc"], "trust_generation": os.environ.get("TRUST_GENERATION")},
                  "committed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        data = json.dumps(marker, sort_keys=True, separators=(",", ":")).encode()
        mblob = out.blob(prefix + "PUBLICATION_COMMIT.json")
        m0 = time.time()
        mblob.upload_from_string(data, if_generation_match=0, content_type="application/json", timeout=marker_bound, retry=None)
        took = time.time() - m0
        tc = getattr(mblob, "time_created", None)
        record = {"marker": {"object": prefix + "PUBLICATION_COMMIT.json", "generation": mblob.generation,
                             "sha256": hashlib.sha256(data).hexdigest(),
                             "server_time_created": tc.isoformat() if hasattr(tc, "isoformat") else tc},
                  "marker_write_seconds": round(took, 3), "marker_write_bound_s": marker_bound,
                  "artifacts": committed, "checks": steps, "ledger_checks": ledger.history[-50:],
                  "residual": "marker write after the final refresh is not atomic with it; the post-run audit compares the "
                              "marker's server timeCreated with the authoritative ledger history and every expiry"}
        if took > marker_bound:  # fail closed: summary FAIL, so no official evaluation accepts this run
            save("exp_publication.json", {"status": "COMMITTED_MARKER_LATE", **record})
            return False
        save("exp_publication.json", {"status": "COMMITTED", **record})
        return True
    except LedgerDenied as e:
        return stop("DENIED_UNCOMMITTED" if written else "DENIED", e.code, e.detail or "publication")
    except Exception as e:  # noqa: BLE001  storage error, guard denial: no marker
        return stop("FAILED_UNCOMMITTED" if written else "FAILED", type(e).__name__, "write")


def exp_authorization():
    """First ``exp`` step: a real run of an experiment without a reviewed signed-payload constant (E041R until the owner signs
    and the digest is committed) stops here, before model staging, pin reads or any other GCS access."""
    eid, mode = exp_id()
    sys.path.insert(0, str(HARNESS))
    import exp_config as C
    if mode == "real" and C.EXPERIMENTS[eid]["payload_sha256"] is None:
        save("exp_staging.json", {"experiment": eid, "mode": mode, "status": "DENIED_BEFORE_DOWNLOAD",
                                  "code": "DENY_AUTHORIZATION_PENDING"})
        return False
    return True


def step_exp():
    eid, mode = exp_id()
    if not exp_authorization():  # also checked as the first step of the exp route
        return False
    b, pins = load_exp_pins(eid, mode)
    if BINDING is not None:  # acceptance C-01: the input inventory uses exactly the binding's generations/hashes
        import deployment_binding as DB
        try:
            DB.cross_check_inputs(BINDING, pins["objects"], mode=mode)
        except DB.BindingDenied as e:
            save("exp_staging.json", {"experiment": eid, "mode": mode, "status": "DENIED_BEFORE_DOWNLOAD", "code": e.code})
            return False
    # A parent's document rows keep the raw_uri of the run that built them (file:///work/<dir>/input/<key>; frozen by the
    # rag.documents_identity_frozen trigger), so a reuse run stages under its parent's work directory name.
    inputs, work = WORK / "exp_inputs", WORK / ("e000_work" if EXP_PARENT.get(eid) == "E000" else "exp_work")
    inputs.mkdir()
    work.mkdir()
    stage = {"experiment": eid, "mode": mode, "work_dir": str(work),
             "pin_object": {"object": os.environ["INPUT_PIN_OBJECT"], "generation": int(os.environ["INPUT_PIN_GENERATION"]),
                            "sha256": os.environ["INPUT_PIN_SHA256"]}}
    ob, ledger, decision = admission_gate(b, pins["objects"], eid, mode)
    if decision.status != "ALLOWED":  # nothing protected was read; no staging, no subprocess
        save("exp_staging.json", {**stage, "status": "DENIED_BEFORE_DOWNLOAD", "code": decision.code})
        return False
    from admission_gate import AdmissionStop, stage_after_admission
    from ledger_freshness import LedgerDenied, LiveAuthority
    # RA-01: the authority monitor runs from the admission decision on, before any protected byte, and every protected
    # read is checked before and after against the live chain (bounded staleness), not only the startup decision.
    monitor = start_monitor(ledger)
    authority = LiveAuthority(ledger, decision.node)
    t0 = time.time()
    import stage_b_r1 as R1
    scoped = R1.in_scope(eid)
    reserve = float(os.environ.get("PUBLICATION_RESERVE_S", "300"))
    stage_deadline = float(os.environ.get("STAGE_DEADLINE_S", "900"))
    if scoped and task_remaining() is not None:  # §12: staging is bounded by the one absolute task deadline as well
        stage_deadline = min(stage_deadline, task_remaining() - reserve)
    try:
        try:
            authority.check("staging_start")
            if mode == "synthetic":
                name, pin = sorted(pins["objects"].items())[0]
                neg = {}
                for label, bad in (("wrong_generation", {**pin, "generation": int(pin["generation"]) + 1}), ("wrong_sha256", {**pin, "sha256": "0" * 64})):
                    try:
                        stage_pinned(ob, {name: bad}, WORK / f"neg_{label}")
                        neg[label] = "ALLOWED"
                    except StageDenied as e:
                        neg[label] = str(e).split()[0]
                stage["staging_negatives"] = neg
            stage["objects"] = stage_after_admission(ob, pins["objects"], inputs, decision, authorize=authority.check,
                                                     deadline_s=stage_deadline)
            authority.check("staging_complete")
            stage.update(write_authority(ob, inputs, ledger))
        except (AdmissionStop, LedgerDenied) as e:  # authority lapsed while staging: discard everything staged
            import shutil
            shutil.rmtree(inputs, ignore_errors=True)
            save("exp_staging.json", {**stage, "status": "DENIED_DURING_STAGING", "code": e.code, "reads": ob.summary(),
                                      "authority_checks": authority.checks, "staged_inputs_discarded": True})
            return False
        stage["reads"] = ob.summary()
        stage["authority_checks"] = authority.checks
        save("exp_staging.json", stage)
        print(json.dumps({"experiment": eid, "staged": len(stage["objects"]), "staging_negatives": stage.get("staging_negatives")}))
        if mode == "synthetic" and any(v not in ("DENIED_GENERATION", "DENIED_SHA256") for v in stage["staging_negatives"].values()):
            return False
        exp_timeout, deadline_env = int(os.environ.get("EXP_TIMEOUT", "10800")), {}
        if scoped and task_remaining() is not None:
            # §12: the runner timeout is what is left of the task deadline minus the publication reserve; the runner gets
            # the same absolute deadline (RUN_DEADLINE_EPOCH) for its bounded protected operations
            exp_timeout = int(task_remaining() - reserve)
            if exp_timeout < 60:
                save("exp_publication.json", {"status": "NOT_PUBLISHED_DEADLINE", "code": "DENY_TASK_DEADLINE",
                                              "step": "before_runner", "protected_writes": 0})
                return False
            deadline_env = {"RUN_DEADLINE_EPOCH": f"{time.time() + exp_timeout - 15:.3f}"}
        try:
            r = sh([RVENV, str(HARNESS / "exp_gcp.py"), "--exp", eid, "--mode", mode, "--inputs", str(inputs), "--out", str(EV),
                    "--work", str(work)], env={**e000_env(), "LEDGER_STATE": str(WORK / "ledger_state.json"),
                                               "LEDGER_MAX_STALENESS_S": os.environ.get("LEDGER_MAX_STALENESS_S", "60"),
                                               **legacy_env(), **scope_env(), **deadline_env},
                   timeout=exp_timeout)
        except subprocess.TimeoutExpired:
            if not scoped:
                raise
            r = subprocess.CompletedProcess([], 124, "", "runner timeout")
        if scoped:  # A-01: the authority monitor keeps running through the whole publication
            (EV / "exp_run.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
            ok = publish_scoped(b, eid, mode, r, work, ledger, decision, authority)
            save("exp_wall.json", {"seconds": time.time() - t0, "returncode": r.returncode, "published": ok})
            save("exp_checkpoint_upload.json", {"status": "NOT_PUBLISHED_BY_SCOPE", "scope": R1.SCOPE})
            return ok and r.returncode == 0
    finally:
        monitor.stop()
    (EV / "exp_run.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
    print(r.stdout.strip()[-400:])
    publish = publication_gate(ledger, decision)
    save("exp_publication.json", {**publish, "ledger_checks": ledger.history[-50:]})
    if publish["status"] != "ALLOWED":  # approval no longer valid: no new results leave the container
        save("exp_wall.json", {"seconds": time.time() - t0, "returncode": r.returncode, "published": False})
        return False
    for f in ("rankings.jsonl", "chunk_vectors.jsonl", "query_vectors.jsonl"):
        if (work / f).exists():
            (EV / f).write_bytes((work / f).read_bytes())
    receipt = json.loads((EV / "exp_receipt.json").read_text()) if (EV / "exp_receipt.json").exists() else {}
    ck = work / "checkpoint"
    import stage_b_r1 as R1
    if R1.in_scope(eid):  # B-R1 publishes rankings/evidence only: no checkpoint, so no output can become a parent (RA-02)
        save("exp_checkpoint_upload.json", {"status": "NOT_PUBLISHED_BY_SCOPE", "scope": R1.SCOPE})
    elif receipt.get("status") == "EXP_INFERENCE_COMPLETED" and ck.exists():
        prefix = f"db-state/exp/{eid.lower()}/{RUN_ID}/"
        out = destination_bucket(b, eid)
        gens = {}
        for p in sorted(ck.iterdir()):
            if p.is_file() and p.name != "checkpoint.json":
                blob = out.blob(prefix + p.name)
                blob.upload_from_filename(str(p), if_generation_match=0)
                gens[p.name] = blob.generation
        rec = json.loads((ck / "checkpoint.json").read_text())
        rec["object_generations"] = gens
        data = json.dumps(rec, indent=1, sort_keys=True).encode()
        blob = out.blob(prefix + "checkpoint.json")
        blob.upload_from_string(data, if_generation_match=0)
        save("exp_checkpoint_upload.json", {"prefix": prefix, "generations": gens, "checkpoint_json_generation": blob.generation,
                                            "checkpoint_json_sha256": hashlib.sha256(data).hexdigest()})
    save("exp_wall.json", {"seconds": time.time() - t0, "returncode": r.returncode})
    return r.returncode == 0


def scope_env():
    """The declared runtime scope is passed to the experiment subprocess unchanged (it re-checks it)."""
    import stage_b_r1 as R1
    v = R1.declared_scope()
    return {R1.SCOPE_ENV: v} if v else {}


def destination_bucket(b, eid):
    """RA-04: runtime writes of an experiment job only under its own approved prefixes (checked before the write)."""
    import stage_b_r1 as R1
    return R1.GuardedBucket(b, R1.runtime_destinations(eid, RUN_ID, scoped=R1.in_scope(eid)))


def step_exp_restore():
    eid, mode = exp_id()
    import stage_b_r1 as R1
    R1.assert_route("exprestore", eid)  # RA-01: the standalone restore route never runs in the B-R1 scope
    b, pins = load_exp_pins(eid, mode)
    inputs = WORK / "exp_inputs"
    inputs.mkdir()
    keep = {k: v for k, v in pins["objects"].items() if k in ("pipeline.json", "synthetic_expect.json", "parent/allowlist.signed.json")}
    prefix, gen = os.environ["CKPT_PREFIX"], int(os.environ["CKPT_JSON_GENERATION"])
    assert prefix.startswith(f"db-state/exp/{eid.lower()}/"), "checkpoint prefix of another experiment"
    record_pin = {"object": f"{prefix}checkpoint.json", "generation": gen, "sha256": os.environ["CKPT_JSON_SHA256"]}  # now mandatory
    ob, ledger, decision = admission_gate(b, keep, eid, mode, restore={"record_pin": record_pin, "prefix": prefix})
    if decision.status != "ALLOWED":  # revoked/expired/invalid: the dump is never downloaded
        save("exp_restore_staging.json", {"experiment": eid, "status": "DENIED_BEFORE_DOWNLOAD", "code": decision.code})
        save("exp_restore.json", {"experiment": eid, "mode": mode, "status": "DENIED_BEFORE_DOWNLOAD", "code": decision.code,
                                  "protected_reads": len(ob.protected_reads())})
        return os.environ.get("EXPECT_DENIED_BEFORE_DOWNLOAD") == "1" and not ob.protected_reads()
    from admission_gate import read_pinned, stage_after_admission
    stage = {"experiment": eid, "objects": stage_after_admission(ob, keep, inputs, decision)}
    stage.update(write_authority(ob, inputs, ledger))
    ck = WORK / "exp_ck"
    ck.mkdir()
    rec_bytes = read_pinned(ob, record_pin, "checkpoint.json")
    rec = json.loads(rec_bytes)
    (ck / "checkpoint.json").write_bytes(rec_bytes)
    verified = {"checkpoint.json": gen}
    for name, g in rec["object_generations"].items():
        (ck / name).write_bytes(read_pinned(ob, {"object": f"{prefix}{name}", "generation": g, "sha256": rec["files"][name]}, name))
        verified[name] = g
    stage["checkpoint_generations_verified"] = verified
    stage["reads"] = ob.summary()
    save("exp_restore_staging.json", stage)
    r = sh([RVENV, str(HARNESS / "exp_gcp.py"), "--exp", eid, "--mode", mode, "--phase", "restore", "--inputs", str(inputs),
            "--checkpoint", str(ck), "--out", str(EV), "--work", str(WORK)], env={**e000_env(), **legacy_env()}, timeout=1800)
    (EV / "exp_restore.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
    print(r.stdout.strip()[-300:])
    return r.returncode == 0


def upload_evidence(prefix_root):
    if LOCAL:
        return
    b = client().bucket(BUCKET)
    if prefix_root.startswith("evidence/exp/"):  # RA-04: checked against the approved destinations before any write
        b = destination_bucket(b, exp_id()[0])
    receipt = {}
    for p in sorted(EV.iterdir()):
        if p.is_file():
            blob = b.blob(f"{prefix_root}{RUN_ID}/{p.name}")
            blob.upload_from_filename(str(p), if_generation_match=0)
            receipt[p.name] = {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "generation": blob.generation}
    b.blob(f"{prefix_root}{RUN_ID}/UPLOAD_RECEIPT.json").upload_from_string(json.dumps(receipt, indent=1, sort_keys=True), if_generation_match=0)
    print(json.dumps({"evidence_prefix": f"{prefix_root}{RUN_ID}/", "files": len(receipt)}))


def modelfetch():
    step_env("modelfetch")
    iam_ok = step_gcs_iam("modelfetch")
    out = WORK / "fetch_out"
    r = sh([RVENV, str(HARNESS / "model_fetch.py"), str(out), str(EV / "model_fetch_receipt.json")],
           env={**os.environ, "HF_HUB_DISABLE_TELEMETRY": "1",
                # The research venv has no CA bundle (local runs used truststore on Windows); use the
                # app venv's pinned certifi bundle for this public-download step only.
                "SSL_CERT_FILE": "/app/.venv/lib/python3.12/site-packages/certifi/cacert.pem"})
    (EV / "model_fetch.log").write_text((r.stdout + r.stderr)[-20000:], "utf-8")
    print(r.stdout.strip()[-500:])
    if r.returncode != 0:
        print(json.dumps({"model_fetch_stderr_tail": r.stderr.strip().splitlines()[-3:]}))
    if r.returncode != 0:
        return False
    b = client().bucket(BUCKET)
    gens = {}
    for p in sorted(out.rglob("*")):
        if p.is_file():
            blob = b.blob(f"models/{p.relative_to(out).as_posix()}")
            blob.upload_from_filename(str(p), if_generation_match=0)
            gens[p.relative_to(out).as_posix()] = blob.generation
    save("model_upload_generations.json", gens)
    b.blob(f"models/_receipts/{RUN_ID}/model_fetch_receipt.json").upload_from_filename(str(EV / "model_fetch_receipt.json"), if_generation_match=0)
    b.blob(f"models/_receipts/{RUN_ID}/model_upload_generations.json").upload_from_filename(str(EV / "model_upload_generations.json"), if_generation_match=0)
    b.blob(f"models/_receipts/{RUN_ID}/modelfetch_gcs_iam.json").upload_from_filename(str(EV / "modelfetch_gcs_iam.json"), if_generation_match=0)
    return iam_ok


def main():
    mode = sys.argv[1]
    EV.mkdir(parents=True, exist_ok=True)
    import stage_b_r1 as R1
    try:  # RA-01: a B-R1 experiment or a job declaring the B-R1 scope runs only the reviewed ``exp`` route
        R1.assert_route(mode, os.environ.get("EXP_ID"))
    except R1.ScopeDenied as e:
        save(f"{mode}_summary.json", {"mode": mode, "run_id": RUN_ID, "status": "FAIL", "steps": {}, "route_denied": e.code})
        print(json.dumps({"MODE": mode, "STATUS": "FAIL", "route_denied": e.code}))
        return 1
    if mode == "modelfetch":
        ok = modelfetch()
        print(json.dumps({"MODE": mode, "STATUS": "PASS" if ok else "FAIL"}))
        return 0 if ok else 1
    results = {}
    steps = ([("environment", lambda: step_env(mode)), ("pg_suite", step_pgsuite), ("roles_checkpoint", step_roles_checkpoint)]
             + ([] if LOCAL else [("gcs_iam", lambda: step_gcs_iam("b0")), ("network", step_network), ("models", step_models)])
             if mode == "b0" else
             [("environment", lambda: step_env(mode)), ("network", step_network), ("netmatrix", step_netmatrix),
              ("gcs_iam", lambda: step_gcs_iam("b0")), ("roles_checkpoint", step_roles_checkpoint)]
             if mode == "netcheck" else
             [("environment", lambda: step_env(mode)), ("models", lambda: step_models({"intfloat/multilingual-e5-small"})), ("e000", step_e000)]
             if mode == "e000" else
             [("environment", lambda: step_env(mode)), ("e000_restore", step_e000_restore)]
             if mode == "e000restore" else
             [("environment", lambda: step_env(mode)), ("authorization", exp_authorization), ("binding", step_binding),
              ("models", exp_models), ("exp", step_exp)]
             if mode == "exp" else
             [("environment", lambda: step_env(mode)), ("exp_restore", step_exp_restore)]
             if mode == "exprestore" else [("environment", lambda: step_env(mode)), ("restore", step_restore)])
    for name, fn in steps:
        try:
            results[name] = "PASS" if fn() else "FAIL"
        except Exception as e:  # noqa: BLE001
            results[name] = f"ERROR {type(e).__name__}: {str(e)[:300]}"
        if mode.startswith(("e000", "exp")) and results[name] != "PASS":
            break  # bounded execution: stop at the first failed gate
    status = "PASS" if all(v == "PASS" for v in results.values()) else "FAIL"
    save(f"{mode}_summary.json", {"mode": mode, "run_id": RUN_ID, "steps": results, "status": status,
                                  "experiment": os.environ.get("EXP_ID") if mode.startswith("exp") else None})
    print(json.dumps({"MODE": mode, "STATUS": status, "steps": results}))
    if mode.startswith("exp"):
        upload_evidence(f"evidence/exp/{exp_id()[0].lower()}/")
    else:
        upload_evidence("evidence/e000/" if mode.startswith("e000") else "evidence/b0/")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

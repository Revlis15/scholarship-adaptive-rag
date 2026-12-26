"""Official Batch B2 launcher / collector (operator side, local). One task, maxRetries 0, async; never retries.

  job                         create job sl-research-b2 (r2 digest, real trust + authoritative ledger) if absent; verify config
  launch  <EXP>               duplicate check, budget check, live envelope + pins check, execute; writes the handoff receipt
  restore <EXP> test|live     exprestore of the experiment's official checkpoint against the test ledger (b0/...) or the
                              authoritative ledger; duplicate check per (EXP, ledger)
  status  <execution>         one short status query
  collect <execution>         download evidence/<...>/<run>/ into evidence/b2_official/runs/<short>/

usage: python b2_official_run.py <cmd> ...   (E000 venv; PYTHONPATH=<source 45816586>/src for launch)"""

import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "image" / "harness"))
from exp_config import EXPERIMENTS  # noqa: E402

GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
P, R, BUCKET = "scholarlens-dev", "asia-southeast1", "scholarlens-dev-research-sl26"
JOB = "sl-research-b2"
DIGEST = "sha256:89d6ee7da04c59c5b0e16501b35348bc4803a0e94dc3cac536d0104e6e6ba842"
IMAGE = f"asia-southeast1-docker.pkg.dev/scholarlens-dev/research/research-cpu-v1@{DIGEST}"
TRUST = ("approvals/trust/trusted_keys.json", "1796884845038037", "0345e4e8f1595bcc9e4b5528596216e76b5fdad3cde0244430be3aa5b4394c3c")
LEDGER = "approvals/revocations/ledger.json"
TASK_TIMEOUT, EXP_TIMEOUT = 1800, 1500
USD_PER_S = 8 * 0.0000180 + 32 * 0.0000020  # Tier-1 CPU + memory list price, upper bound per task-second
OUT = HERE / "evidence" / "b2_official"
ORDER = ("E011S", "E011O", "E001", "E001L", "E002R", "E004M", "E004Q", "E021H", "E021O", "E021T")
B4 = ("E021H", "E021O", "E021T")  # B4 (owner-approved r2 image scope extension, 11/12): evidence under evidence/b4_official
# B3 per-execution bounds (forecast = local embed time x measured GCP/local ratio 0.69, worst case ratio 1.0 + queries + setup):
# E004M forecast ~800 s, worst ~1100 s; E004Q forecast ~3200 s, worst ~4600 s. (task timeout, EXP_TIMEOUT) in seconds.
# B4 (forecast from E004M@GCP vpzbb: 302 s wall, 270 s embed for 438 chunks / 114.9k tokens):
#   E021H reuse (no document embedding): ~150 s, default bounds; E021O 469 chunks ~300 s, E021T 673 chunks ~330 s; worst case
#   x2 for a slower host -> bounds as E004M.
TIMEOUTS = {"E004M": (2700, 2400), "E004Q": (7200, 6600), "E021O": (2700, 2400), "E021T": (2700, 2400)}


def out_dir(eid):
    return HERE / "evidence" / ("b4_official" if eid.split("_")[0] in B4 else "b2_official")


def g(*a):
    return subprocess.run([GCLOUD, *a, f"--project={P}"], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def save(rel, doc):
    p = out_dir(Path(rel).name) / rel  # rel = handoff/<EXP>_...json
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True), "utf-8")


def job_config():
    j = json.loads(g("run", "jobs", "describe", JOB, f"--region={R}", "--format=json"))
    t = j["spec"]["template"]["spec"]["template"]["spec"]
    c = t["containers"][0]
    env = {e["name"]: e.get("value") for e in c.get("env", [])}
    return {"image": c["image"], "maxRetries": t.get("maxRetries", 0), "timeoutSeconds": int(t["timeoutSeconds"]), "env": env,
            "limits": c["resources"]["limits"], "args": c.get("args"), "sa": t["serviceAccountName"],
            "network": j["spec"]["template"]["metadata"]["annotations"].get("run.googleapis.com/network-interfaces")}


def verify_job():
    c = job_config()
    e = c["env"]
    ok = (c["image"] == IMAGE and c["maxRetries"] == 0 and c["timeoutSeconds"] == TASK_TIMEOUT and e.get("EXP_MODE") == "real"
          and (e.get("TRUST_OBJECT"), e.get("TRUST_GENERATION"), e.get("TRUST_SHA256")) == TRUST and e.get("REVOCATION_OBJECT") == LEDGER
          and e.get("IMAGE_REF") == IMAGE and c["limits"] == {"cpu": "8", "memory": "32Gi"} and "sl-research-vpc" in (c["network"] or ""))
    assert ok, c
    return c


def job():
    try:
        return print(json.dumps({"job": "exists", "verified": bool(verify_job())}))
    except subprocess.CalledProcessError:
        pass
    env = {"BUCKET": BUCKET, "PROFILE": "GCP-CPU-V1/bench-v1", "IMAGE_REF": IMAGE, "TRUST_OBJECT": TRUST[0], "TRUST_GENERATION": TRUST[1],
           "TRUST_SHA256": TRUST[2], "REVOCATION_OBJECT": LEDGER, "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4", "EXP_MODE": "real",
           "EXP_TIMEOUT": str(EXP_TIMEOUT)}  # no E000_* variables: E000 is never executed by this job
    g("run", "jobs", "create", JOB, f"--region={R}", f"--image={IMAGE}", "--args=exp", "--tasks=1", "--max-retries=0",
      f"--task-timeout={TASK_TIMEOUT}s", "--cpu=8", "--memory=32Gi", "--execution-environment=gen2",
      "--service-account=sl-research-job@scholarlens-dev.iam.gserviceaccount.com", "--network=sl-research-vpc",
      "--subnet=sl-research-sg", "--network-tags=sl-research", "--vpc-egress=all-traffic",
      "--labels=batch=b2,stage=a,workload=research,data=real", "--set-env-vars=" + ",".join(f"{k}={v}" for k, v in env.items()))
    print(json.dumps({"job": "created", "verified": bool(verify_job())}))


def executions():
    out = json.loads(g("run", "jobs", "executions", "list", f"--job={JOB}", f"--region={R}", "--format=json"))
    rows = []
    for x in out:
        c = x["spec"]["template"]["spec"]["containers"][0]
        env = {e["name"]: e.get("value") for e in c.get("env", [])}
        conds = {k["type"]: k.get("status") for k in x.get("status", {}).get("conditions", [])}
        rows.append({"name": x["metadata"]["name"], "args": c.get("args"), "exp": env.get("EXP_ID"), "ledger": env.get("REVOCATION_OBJECT"),
                     "completed": conds.get("Completed"), "created": x["metadata"].get("creationTimestamp")})
    return rows


def budget(task_timeout=TASK_TIMEOUT):
    ledger = json.loads((HERE / "10_RESOURCE_AND_COST_LEDGER.json").read_text("utf-8"))
    worst = task_timeout * USD_PER_S
    assert ledger["running_executions"] in (0, [], None) or not ledger["running_executions"], "ledger shows running executions"
    assert ledger["cumulative_estimated_usd"] + worst <= 30.0, "Stage A ceiling would be exceeded"
    return {"cumulative_usd": ledger["cumulative_estimated_usd"], "remaining_usd": ledger["remaining_envelope_usd"],
            "worst_case_this_task_usd": round(worst, 4), "ledger_generated_utc": ledger["generated_utc"]}


def execute(args, env, task_timeout=TASK_TIMEOUT):
    out = g("run", "jobs", "execute", JOB, f"--region={R}", "--async", f"--args={args}", f"--task-timeout={task_timeout}s",
            "--update-env-vars=" + ",".join(f"{k}={v}" for k, v in env.items()), "--format=json")
    return json.loads(out)["metadata"]["name"]


def launch(eid):
    assert eid in ORDER
    cfg = verify_job()
    dup = [r for r in executions() if r["exp"] == eid and r["args"] == ["exp"]]
    assert not dup, f"existing official execution for {eid}: {dup}"
    inp = json.loads((out_dir(eid) / "inputs" / f"inputs_{eid}.json").read_text("utf-8"))
    from b2_official_inputs import check  # live re-check right before launch (signature, window, parent bytes)
    live = check(eid)[0]
    assert live["payload_sha256"] == inp["payload_sha256"] == EXPERIMENTS[eid]["payload_sha256"]
    pin = inp["input_pins"]
    task_timeout, exp_timeout = TIMEOUTS.get(eid, (TASK_TIMEOUT, EXP_TIMEOUT))
    bud = budget(task_timeout)
    env = {"EXP_ID": eid, "INPUT_PIN_OBJECT": pin["object"], "INPUT_PIN_GENERATION": str(pin["generation"]), "INPUT_PIN_SHA256": pin["sha256"]}
    if eid in TIMEOUTS:
        env["EXP_TIMEOUT"] = str(exp_timeout)
    t0 = now()
    name = execute("exp", env, task_timeout)
    rec = {"schema": "sl26-b2-official-handoff-v1", "experiment": eid, "execution": name, "accepted_utc": now(), "requested_utc": t0,
           "job": JOB, "image": IMAGE, "maxRetries": cfg["maxRetries"], "task_timeout_s": task_timeout, "exp_timeout_s": exp_timeout,
           "env": env, "trust": TRUST, "ledger_object": LEDGER, "envelope_live_check": {k: live[k] for k in ("issued_at", "expires_at", "checked_at",
           "valid_hours_left", "envelope_sha256", "payload_sha256", "pipeline_config_hash", "index_id")}, "parent": live.get("parent"),
           "budget": bud, "retry_policy": "none (maxRetries 0, no operator retry)"}
    save(f"handoff/{eid}_{name.rsplit('-', 1)[1]}.json", rec)
    print(json.dumps({"experiment": eid, "execution": name, "accepted": rec["accepted_utc"]}))


def restore(eid, which):
    verify_job()
    up = json.loads((out_dir(eid) / "runs" / eid / "exp_checkpoint_upload.json").read_text("utf-8"))
    inp = json.loads((out_dir(eid) / "inputs" / f"inputs_{eid}.json").read_text("utf-8"))
    if which == "test":
        obj = f"b0/b2official-revocation-test/{eid.lower()}/ledger.json"
        doc = {"authority": f"TEST ONLY - non-authoritative ledger for the post-restore live-revocation check of official {eid}; "
                            "the authoritative ledger approvals/revocations/ledger.json is not modified",
               "entries": [{"kind": "ALLOWLIST", "reason": f"revocation enforcement test on restored official {eid} checkpoint (test ledger only)",
                            "value": EXPERIMENTS[eid]["allowlist_id"]}], "schema": "sl26-revocation-ledger-v1"}
        body = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "ledger.json"
            f.write_bytes(body)
            try:
                g("storage", "cp", "--no-clobber", str(f), f"gs://{BUCKET}/{obj}")
            except subprocess.CalledProcessError:
                pass
        assert hashlib.sha256(subprocess.run([GCLOUD, "storage", "cat", f"gs://{BUCKET}/{obj}", f"--project={P}"], check=True,
                                             capture_output=True).stdout).hexdigest() == hashlib.sha256(body).hexdigest()
    else:
        obj = LEDGER
    dup = [r for r in executions() if r["exp"] == eid and r["args"] == ["exprestore"] and r["ledger"] == obj]
    assert not dup, f"existing restore for {eid} {which}: {dup}"
    pin = inp["input_pins"]
    env = {"EXP_ID": eid, "INPUT_PIN_OBJECT": pin["object"], "INPUT_PIN_GENERATION": str(pin["generation"]), "INPUT_PIN_SHA256": pin["sha256"],
           "CKPT_PREFIX": up["prefix"], "CKPT_JSON_GENERATION": str(up["checkpoint_json_generation"]),
           "CKPT_JSON_SHA256": up["checkpoint_json_sha256"], "REVOCATION_OBJECT": obj}
    bud = budget()
    name = execute("exprestore", env)
    save(f"handoff/{eid}_restore_{which}_{name.rsplit('-', 1)[1]}.json", {"experiment": eid, "execution": name, "accepted_utc": now(),
         "ledger": which, "env": env, "budget": bud})
    print(json.dumps({"experiment": eid, "restore": which, "execution": name}))


def status(name):
    x = json.loads(g("run", "jobs", "executions", "describe", name, f"--region={R}", "--format=json"))
    st = x.get("status", {})
    c = {k["type"]: (k.get("status"), k.get("reason"), (k.get("message") or "")[:160]) for k in st.get("conditions", [])}
    print(json.dumps({"execution": name, "completed": c.get("Completed"), "succeeded": st.get("succeededCount"),
                      "failed": st.get("failedCount"), "running": st.get("runningCount"), "start": st.get("startTime"),
                      "end": st.get("completionTime")}))


def collect(name, dest):
    listing = subprocess.run([GCLOUD, "storage", "ls", f"gs://{BUCKET}/evidence/exp/**", f"--project={P}"], check=True, capture_output=True,
                             text=True, encoding="utf-8").stdout.split()
    prefixes = sorted({u.rsplit("/", 1)[0] + "/" for u in listing if f"-{name}/" in u})
    assert len(prefixes) == 1, prefixes
    d = out_dir(dest) / "runs" / dest
    d.mkdir(parents=True, exist_ok=True)
    subprocess.run([GCLOUD, "storage", "cp", prefixes[0] + "*", str(d), f"--project={P}"], check=True, capture_output=True)
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir()) if p.is_file()}
    (d / "_collected.json").write_text(json.dumps({"execution": name, "prefix": prefixes[0], "files": files}, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({"collected": name, "prefix": prefixes[0], "files": len(files)}))


if __name__ == "__main__":
    cmd, *a = sys.argv[1:]
    {"job": lambda: job(), "launch": lambda: launch(a[0]), "restore": lambda: restore(a[0], a[1]), "status": lambda: status(a[0]),
     "collect": lambda: collect(a[0], a[1])}[cmd]()

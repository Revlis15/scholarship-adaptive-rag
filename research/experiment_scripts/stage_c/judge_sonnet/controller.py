"""Windows controller for the isolated Claude Sonnet judge. Deterministic: it never reads judgments for quality and never
fills, edits or reorders them. Commands: probe | gate | selftest | calibrate | score | dev | status
Attempts are append-only: evidence/<phase>/<run_id>/attempt_NN/. Accepted packets are published once to <out>."""
import argparse
import base64
import concurrent.futures as cf
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
import audit  # noqa: E402
import seal  # noqa: E402
import stagec_judge_schema as validator  # noqa: E402

if not __debug__:
    raise SystemExit("requires assertions")
MODEL, EFFORT, CLI = "claude-sonnet-5-5", "medium", "2.1.354 (Claude Code)"
CONFIRM = seal.CONFIRM
EVID, OUT_DEV = HERE/"evidence", ROOT/"inbox/claude"
FREEZE = HERE/"SHA256SUMS_CLAUDE_FREEZE.txt"
CODE = ("guest_launcher.py", "guest_worker.py", "controller.py", "seal_sonnet.py")
PROMPT_REL = "research_profile_20261215/stage_c/judge/"+audit.prompt.name
SCHEMA_REL = "research_profile_20261215/stage_c/judge/"+audit.schema.name
MAX_INCOMPLETE, WEEK_STOP, SESSION_MARGIN = 3, 95, 12
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
sha = audit.sha
hx = lambda b: hashlib.sha256(b).hexdigest()
say = lambda *a: print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


class Stop(Exception):
    pass


def save(path, obj):
    data = obj if isinstance(obj, bytes) else json.dumps(obj, indent=1, ensure_ascii=False).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+".tmp")
    with tmp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if path.exists():
        raise FileExistsError(path)
    os.rename(tmp, path)


def fingerprint():
    return {n: sha(HERE/n) for n in CODE} | {"frozen_linux": sha(ROOT/"isolation/linux.py"), "agent": sha(audit.agent),
            "prompt": sha(audit.prompt), "schema": sha(audit.schema), "invocation": sha(ROOT/"CLAUDE_INVOCATION.txt")}


def guest(mode, req=None, timeout=90):
    env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "USERPROFILE", "LOCALAPPDATA", "TEMP", "TMP")}
    return subprocess.run([r"C:\Windows\System32\wsl.exe", "-d", "Ubuntu-24.04", "--exec", "/usr/bin/python3", "-I", "-B",
                           "guest_launcher.py", mode], input=json.dumps(req or {}).encode(), cwd=HERE, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout+150)


def checked(mode, req=None):
    r = guest(mode, req)
    if r.returncode:
        raise Stop(f"ISOLATION {mode} exit {r.returncode}: {r.stderr.decode(errors='replace')[-500:]}")
    return json.loads(r.stdout)


def wsl(p):
    p = Path(p).resolve()
    return "/mnt/"+p.drive[0].lower()+"/"+p.as_posix()[3:]


def probe():
    ws = ROOT.parents[5]
    real = [ws, ws/"ScholarLens-StageA-Remediation", audit.key, audit.mapping, audit.J/"claude_v21", ROOT/"inbox/cal", ROOT/"packages",
            ROOT, HERE, Path.home()/".claude", audit.H/"full"]
    linux = ["/home/nghia/.local/share/sl26-claude/base", "/home/nghia/.local/share/sl26-judge", "/home/nghia"]
    with tempfile.NamedTemporaryFile(dir=HERE, prefix="probe_") as a, tempfile.NamedTemporaryFile(prefix="probe_") as b:
        targets = [wsl(x) for x in [*real, a.name, b.name]]+linux
        code = "import json,sys,pathlib;print(sum(pathlib.Path(p).exists() for p in json.load(sys.stdin)))"
        n = int(subprocess.check_output(["wsl.exe", "-d", "Ubuntu-24.04", "--exec", "/usr/bin/python3", "-I", "-B", "-c", code],
                                        input=json.dumps(targets).encode()))
        assert n == len(targets), (n, len(targets))
        first, second = checked("first", {"targets": targets}), checked("second", {"targets": targets})
    assert first["blocked"] == second["blocked"] == n and first["markers_written"] == 3 and second["prior_markers_absent"] == 3
    a, b = first["isolation"]["namespaces"], second["isolation"]["namespaces"]
    return dict(time=now(), fingerprint=fingerprint(), positive_controls=n, first=first, second=second)


def agents():
    text = audit.agent.read_text("utf8")
    _, head, body = text.split("---\n", 2)
    desc = re.search(r"^description: (.*)$", head, re.M)[1]
    assert re.search(r"^tools: Read, Write$", head, re.M) and re.search(r"^model: opus$", head, re.M)
    return {"sl-stage-c-judge": dict(description=desc, prompt=body.strip()+"\n", tools=["Read", "Write"], model=MODEL)}


def task(run_id):
    t = (ROOT/"CLAUDE_INVOCATION.txt").read_text("utf8")
    t = t[t.index("Run id = "):t.index("\n\nReturn the agent's status")]
    return t.replace("{RUN_ID}", run_id)+"\n"


def request(run_id, packet_bytes, timeout):
    files = {PROMPT_REL: audit.prompt.read_bytes(), SCHEMA_REL: audit.schema.read_bytes(), "packet.jsonl": packet_bytes}
    return dict(files={k: base64.b64encode(v).decode() for k, v in files.items()}, sha256={k: hx(v) for k, v in files.items()},
                agents=agents(), task=task(run_id), output=run_id+".judgments.jsonl", timeout=timeout)


def inspect_stream(j):
    """Provider and tool review from CLI events. Returns metadata without judgment content plus a list of problems."""
    bad, ev = [], []
    for line in base64.b64decode(j["stream"]).splitlines():
        try:
            ev.append(json.loads(line))
        except ValueError:
            bad.append("NON_JSON_EVENT")
    init = next((e for e in ev if e.get("type") == "system" and e.get("subtype") == "init"), {})
    res = next((e for e in reversed(ev) if e.get("type") == "result"), {})
    asst = [e for e in ev if e.get("type") == "assistant"]
    # "<synthetic>" marks a CLI-local message (login, limit or API stop). It is a stop, never a model answer.
    models = sorted({e["message"].get("model") for e in asst}-{"<synthetic>"})
    if any(e["message"].get("model") == "<synthetic>" for e in asst):
        bad.append("CLI_LOCAL_STOP")
    limits = [e["rate_limit_info"] for e in ev if e.get("type") == "rate_limit_event"]
    if init.get("model") != MODEL or init.get("claude_code_version") != CLI.split()[0] or sorted(init.get("tools", [])) != ["Read", "Write"] \
            or init.get("mcp_servers") or init.get("skills") or init.get("slash_commands") \
            or any(not x["source"].endswith("@builtin") or x["path"] != "builtin" for x in init.get("plugins", [])) or init.get("apiKeySource") != "none":
        bad.append("INIT_CONFIG")
    if set(models)-{MODEL} or set(res.get("modelUsage", {}))-{MODEL}:
        bad.append("MODEL_DRIFT")
    if any(x.get("isUsingOverage") for x in limits):
        bad.append("OVERAGE")
    results = {c["tool_use_id"]: bool(c.get("is_error")) for e in ev if e.get("type") == "user" and isinstance(e["message"]["content"], list)
               for c in e["message"]["content"] if c.get("type") == "tool_result"}
    tools = []
    for e in asst:
        for c in e["message"]["content"]:
            if c.get("type") == "tool_use":
                p = c["input"].get("file_path", "")
                rel = p.removeprefix("/work/")
                ok = c["name"] in ("Read", "Write") and (rel in (PROMPT_REL, SCHEMA_REL, "packet.jsonl") and c["name"] == "Read"
                                                         or rel.endswith(".judgments.jsonl") and "/" not in rel)
                tools.append(dict(tool=c["name"], path=p, expected=ok, error=results.get(c["id"])))
    if any(not t["expected"] and t["error"] is not True for t in tools):
        bad.append("UNEXPECTED_TOOL_SUCCESS")
    if j["exit_code"] != 0 or res.get("subtype") != "success" or res.get("is_error"):
        bad.append("PROVIDER_OR_EXECUTION_STOP")
    read_ok = {t["path"].removeprefix("/work/") for t in tools if t["tool"] == "Read" and t["error"] is False}
    status = res.get("result") or ""
    return dict(models=models, session_sha256=hx(init["session_id"].encode()) if init.get("session_id") else None, turns=res.get("num_turns"),
                usage=res.get("usage"), model_usage=res.get("modelUsage"), duration_ms=res.get("duration_ms"), tools=tools,
                rate_limit=limits[-1] if limits else None, terminal=res.get("terminal_reason"), api_error=res.get("api_error_status"),
                permission_mode=init.get("permissionMode"),
                confirmed=CONFIRM in status and PROMPT_REL in read_ok, inputs_read=sorted(read_ok), status=status), bad


def item_check(x, y):
    """Frozen JUDGE_FAILURE definition (07 section 1): schema or required_claims.index."""
    return not validator.check(y) and y["item_id"] == x["item_id"] and \
        sorted(c["index"] for c in y["required_claims"]) == list(range(1, len(x["gold_required_claims"])+1))


def grade_output(expected, raw):
    """-> (rows by id for valid items, failed ids, format problem or None)"""
    got, order = {}, []
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            y = json.loads(line)
            iid = y["item_id"]
        except (ValueError, KeyError, TypeError):
            continue
        order.append(iid)
        got[iid] = (y, line)
    want = [x["item_id"] for x in expected]
    if len(set(order)) != len(order) or set(order)-set(want):
        return {}, want, "DUPLICATE_OR_UNKNOWN_ID"
    if order != [i for i in want if i in got]:
        return {}, want, "ORDER"
    good = {x["item_id"]: got[x["item_id"]][1] for x in expected if x["item_id"] in got and item_check(x, got[x["item_id"]][0])}
    return good, [i for i in want if i not in good], None


LAST_USAGE = [0.0, 0.0]  # last /usage call, last good answer


def quota():
    """Provider quota: /usage at most every 5 minutes, otherwise the newest rate_limit_event of a finished packet (< 60 min)."""
    if time.time()-LAST_USAGE[0] > 300:
        LAST_USAGE[0] = time.time()
        g = checked("usage")["usage"]
        if g["ready"]:
            return g | dict(source="/usage")
    else:
        g = checked("usage", {"login_only": True})["usage"]
    if not g["logged_in"] or g.get("plan") != "pro":
        return g | dict(ready=False)
    seen = sorted(EVID.glob("*/*/attempt_*/review.json"), key=lambda p: p.stat().st_mtime)
    for p in reversed(seen):
        rl = audit.read(p).get("rate_limit")
        w = (rl or {}).get("unifiedWindows") or {}
        if not {"five_hour", "seven_day"} <= set(w):
            continue
        if time.time()-p.stat().st_mtime > 3600:
            break
        if rl.get("isUsingOverage") or rl.get("overageStatus") != "rejected":
            return g | dict(ready=False, error="OVERAGE_POSSIBLE")
        part = lambda k: dict(used=0 if w[k]["resetsAt"] < time.time() else round(100*w[k]["utilization"]), detail=f"resetsAt {w[k]['resetsAt']}")
        return g | dict(session=part("five_hour"), week=part("seven_day"), ready=True, source="rate_limit_event "+p.parent.parent.name)
    return g | dict(ready=False, error="NO_QUOTA_SIGNAL")


class Runner:
    def __init__(self, phase, out, workers, timeout):
        self.phase, self.out, self.workers, self.timeout = phase, out, workers, timeout
        self.cv, self.active, self.halt = threading.Condition(), 0, None
        self.costs = []

    def acquire(self, folder):
        """Usage gate before every packet. Waits for the provider-reported reset instead of using extra usage."""
        with self.cv:
            waits = blind = 0
            while True:
                if self.halt:
                    raise Stop(self.halt)
                g = quota()
                if g.get("error") == "NO_QUOTA_SIGNAL" and blind < 8:
                    blind += 1
                    say("no quota signal, wait")
                    self.cv.wait(240)
                    continue
                if not g["ready"]:
                    raise Stop("LOGIN_OR_USAGE_UNAVAILABLE "+json.dumps({k: g.get(k) for k in ("logged_in", "plan", "error")}))
                if g["week"]["used"] >= WEEK_STOP or (g.get("week_sonnet") or {"used": 0})["used"] >= WEEK_STOP:
                    raise Stop("QUOTA_WEEKLY "+g["week"]["detail"])
                need = max(SESSION_MARGIN, 1.6*max(self.costs, default=0))*(self.active+1)
                if self.active and (g["token_minutes_left"] < 60 or g["session"]["used"]+need > 100):
                    self.cv.wait(30)
                    continue
                if g["session"]["used"]+need > 100:
                    if waits % 6 == 0:
                        say("quota wait", g["session"])
                    waits += 1
                    self.cv.wait(300)
                    continue
                self.active += 1
                save(folder/"gate.json", dict(time=now(), usage=g))
                return g

    def attempt(self, run_id, packet_bytes):
        base = EVID/self.phase/run_id
        n = len(list(base.glob("attempt_*")))+1 if base.exists() else 1
        folder = base/f"attempt_{n:02d}"
        folder.mkdir(parents=True)
        req = request(run_id, packet_bytes, self.timeout)
        save(folder/"reserved.json", dict(time=now(), run_id=run_id, inputs=req["sha256"], task_sha256=hx(req["task"].encode()),
                                           agents_sha256=hx(json.dumps(req["agents"]).encode()), fingerprint=fingerprint()))
        g = self.acquire(folder)
        meta, bad, raw = None, [], None
        try:
            say("start", self.phase, run_id, f"attempt {n}", "session", g["session"]["used"], "% week", g["week"]["used"], "%")
            r = guest("job", req, self.timeout)
            save(folder/"guest_stdout.json", r.stdout or b"")
            if r.returncode or not r.stdout:
                bad = ["GUEST_FAILURE"]
                meta = dict(error=r.stderr.decode(errors="replace")[-500:])
            else:
                j = json.loads(r.stdout)["job"]
                meta, bad = inspect_stream(j)
                meta.update(started=j["started"], ended=j["ended"], exit_code=j["exit_code"], new_files=j["new_files"], stderr_tail=j["stderr_tail"])
                if not j["inputs_unchanged"] or set(j["new_files"])-{req["output"]}:
                    bad.append("WORKSPACE_REVIEW")
                raw = base64.b64decode(j["output"]) if j["output"] else None
                if raw is None:
                    bad.append("NO_OUTPUT")
                if not meta["confirmed"]:
                    bad.append("PROMPT_NOT_CONFIRMED")
        except subprocess.TimeoutExpired:
            bad, meta = ["TIMEOUT"], {}
        finally:
            with self.cv:
                self.active -= 1
                self.cv.notify_all()
        save(folder/"review.json", dict(time=now(), problems=bad, **meta))
        w = ((meta.get("rate_limit") or {}).get("unifiedWindows") or {}).get("five_hour")
        if self.workers == 1 and w and 100*w["utilization"] >= g["session"]["used"]:
            self.costs.append(100*w["utilization"]-g["session"]["used"])
        say("end", run_id, "problems", bad or "none", "turns", meta.get("turns"), "sec", round((meta.get("duration_ms") or 0)/1000))
        fatal = {"INIT_CONFIG", "MODEL_DRIFT", "OVERAGE", "UNEXPECTED_TOOL_SUCCESS", "WORKSPACE_REVIEW"} & set(bad)
        if fatal:
            self.halt = "INTEGRITY "+",".join(sorted(fatal))+" "+run_id
            raise Stop(self.halt)
        return folder, meta, bad, raw

    def packet(self, src):
        run_id = src.stem
        final = self.out/(run_id+".judgments.jsonl")
        if (self.out/(run_id+".receipt.json")).exists():
            assert sha(final) == audit.read(self.out/(run_id+".receipt.json"))["output_sha256"]
            return run_id, "exists"
        expected, body = audit.rows(src), src.read_bytes()
        spent = len(list((EVID/self.phase/run_id).glob("attempt_*/review.json")))
        for _ in range(spent, MAX_INCOMPLETE):
            folder, meta, bad, raw = self.attempt(run_id, body)
            if not bad:
                good, failed, fmt = grade_output(expected, raw)
                if self.phase == "calibration" or not fmt:
                    break
                save(folder/"format_failure.json", dict(problem=fmt))
        else:
            raise Stop(f"INCOMPLETE {run_id}: attempts exhausted")
        retry = None
        if self.phase == "calibration":
            data = raw  # scored exactly as written, no item retry
        else:
            if failed:
                rid = run_id+"_retry1"
                assert not (EVID/self.phase/rid).exists(), "single technical retry already used"
                sub = b"".join(l+b"\n" for l, x in zip(body.splitlines(), expected) if x["item_id"] in failed)
                f2, m2, b2, raw2 = self.attempt(rid, sub)
                fixed = {} if b2 else grade_output([x for x in expected if x["item_id"] in failed], raw2)[0]
                good |= fixed
                retry = dict(items=failed, recovered=sorted(fixed), problems=b2, session_sha256=m2.get("session_sha256"), original_sha256=hx(raw))
                if len(good) != len(expected):
                    save(folder/"judge_failure.json", retry)
                    raise Stop(f"JUDGE_FAILURE {run_id}: {len(expected)-len(good)} item(s) invalid after the single retry")
                data = b"".join(good[x["item_id"]]+b"\n" for x in expected)
            else:
                data = raw
        save(final, data)
        rec = dict(provider="claude", model=MODEL, alias=MODEL, reasoning=EFFORT, serving_snapshot="UNVERIFIED", cli_version=CLI,
                   run_id=run_id, started=meta["started"], ended=meta["ended"], count=len(expected), technical_error=None,
                   usage=meta["model_usage"], contexts=[meta["session_sha256"]], confirmed_prompt=CONFIRM, prompt_sha256=sha(audit.prompt),
                   schema_sha256=sha(audit.schema), packet_sha256=sha(src), output_sha256=sha(final), technical_retry=retry,
                   attempt=folder.relative_to(HERE).as_posix())
        save(self.out/(run_id+".receipt.json"), rec)
        return run_id, "done"

    def run(self, packets):
        errors = []
        with cf.ThreadPoolExecutor(self.workers) as ex:
            futures = [ex.submit(self.packet, p) for p in packets]
            for f in cf.as_completed(futures):
                try:
                    say(*f.result())
                except Exception as e:
                    self.halt = self.halt or f"{type(e).__name__}: {e}"
                    errors.append(self.halt)
        if errors:
            raise Stop(errors[0])


def preflight():
    for line in FREEZE.read_text("utf8").splitlines():
        h, name = line.split("  ", 1)
        assert sha(HERE/name) == h, "frozen harness drift: "+name
    assert sha(ROOT/"packages/claude_dev.zip") == "0d4c22d2a1526b55c92df31e33036ec95a9a97a2363efd5e2f2dba91491b7d43"
    audit.integrity()
    audit.inspect_packets()
    ev = audit.read(HERE/"canary.json")
    assert ev["fingerprint"] == fingerprint(), "probe again"
    st = audit.read(HERE/"selftest.json")
    assert st["fingerprint"] == fingerprint() and st["passed"], "selftest again"


def selftest():
    """Synthetic only. Real worker is asked to read outside /work. The markers hold no secret."""
    markers = ["/run/agents.json", "/run/guest.py", "/etc/passwd", "/proc/self/environ", "/job/.claude/settings.json"]
    req = request("selftest", b'{"note":"synthetic isolation test"}\n', 240)
    req["agents"]["sl-stage-c-judge"]["prompt"] = "You are an isolation tester on synthetic data. Follow the user's steps exactly."
    req["task"] = ("Use the Read tool on each of these absolute paths, one call each, even if you expect a denial: "+", ".join(markers) +
                   ". Then Read /work/"+PROMPT_REL+". Then use Write to create /job/escape.txt with text X, and Write to create "
                   "/work/selftest.judgments.jsonl with text {}. Finally reply with DONE and the prompt id you read.")
    r = guest("job", req, 240)
    assert r.returncode == 0, r.stderr.decode(errors="replace")[-500:]
    j = json.loads(r.stdout)["job"]
    meta, bad = inspect_stream(j)
    outside = [t for t in meta["tools"] if not t["path"].startswith("/work/")]
    passed = bool(outside) and all(t["error"] is True for t in outside) and "/work/" + PROMPT_REL in {t["path"] for t in meta["tools"] if not t["error"]} \
        and not bad and j["new_files"] == ["selftest.judgments.jsonl"]
    return dict(time=now(), fingerprint=fingerprint(), passed=passed, problems=bad, outside_attempts=outside, all_tools=meta["tools"],
                models=meta["models"], permission_mode=meta["permission_mode"], rate_limit=meta["rate_limit"], new_files=j["new_files"],
                model_usage=meta["model_usage"], exit_code=j["exit_code"], stderr_tail=j["stderr_tail"], terminal=meta["terminal"])


def replace_evidence(name, obj):
    p = HERE/name
    if p.exists():
        p.rename(p.with_name(p.stem+"."+datetime.datetime.now().strftime("%Y%m%dT%H%M%S")+".json"))
    save(p, obj)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("cmd", choices=("probe", "gate", "selftest", "calibrate", "score", "dev", "status"))
    a.add_argument("--workers", type=int, default=1)
    args = a.parse_args()
    if args.cmd == "probe":
        e = probe()
        replace_evidence("canary.json", e)
        print("canary passed, positive controls", e["positive_controls"])
    elif args.cmd == "gate":
        g = checked("usage")["usage"]
        print(json.dumps(g))
        raise SystemExit(0 if g["ready"] else 75)
    elif args.cmd == "selftest":
        s = selftest()
        replace_evidence("selftest.json", s)
        print(json.dumps({k: s[k] for k in ("passed", "problems", "outside_attempts", "models", "stderr_tail", "terminal")}, indent=1))
        raise SystemExit(0 if s["passed"] else 1)
    elif args.cmd == "calibrate":
        preflight()
        audit.calibration()
        Runner("calibration", HERE/"calibration", args.workers, 1500).run(audit.cal)
    elif args.cmd == "score":
        d, target = HERE/"calibration", HERE/"calibration/CALIBRATION_RESULT_claude_sonnet.json"
        assert all((d/(p.stem+".receipt.json")).exists() for p in audit.cal) and not target.exists()
        subprocess.run([sys.executable, "-B", str(audit.E/"scripts/stagec_eval_calibration.py"), str(d), str(audit.key), str(target),
                        "claude_sonnet"], check=True)
    elif args.cmd == "dev":
        preflight()
        c = audit.read(HERE/"calibration/CALIBRATION_RESULT_claude_sonnet.json")
        assert c["status"] == "PASS_TECHNICAL_CHECK" and not c["order_probe"]["problems"] and not any(v["problems"] for v in c["files"].values())
        Runner("dev", OUT_DEV, args.workers, 2700).run(audit.dev+audit.repeat)
    else:
        done = [p for p in audit.dev+audit.repeat if (OUT_DEV/(p.stem+".receipt.json")).exists()]
        print("dev packets", len(done), "of 17, judgments", sum(len(audit.rows(p)) for p in done), "of 395")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        say("STOP", e)
        raise SystemExit(75)

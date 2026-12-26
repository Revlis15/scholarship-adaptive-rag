"""PID 1 inside the disposable namespace. Verifies isolation, then runs at most one Claude CLI process.
Never prints login content. Returns one JSON object on stdout."""
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys

MODE = sys.argv[1]
CFG = Path("/job/.claude")
W = Path("/work")
MODEL, EFFORT = "claude-sonnet-5-5", "medium"
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
digest = lambda b: hashlib.sha256(b).hexdigest()
COMMON = ["--strict-mcp-config", "--setting-sources", "", "--no-session-persistence", "--no-chrome", "--model", MODEL]


def verify():
    assert os.getpid() == 1
    assert set(os.environ) == {"PATH", "HOME", "USER", "LANG", "TMPDIR", "CLAUDE_CONFIG_DIR", "HTTPS_PROXY", "SSL_CERT_FILE",
                               "DISABLE_AUTOUPDATER", "DISABLE_TELEMETRY", "DISABLE_ERROR_REPORTING",
                               "CLAUDE_CODE_DISABLE_AUTO_MEMORY", "CLAUDE_CODE_DISABLE_CLAUDE_MDS"}
    st = dict(x.split(":", 1) for x in Path("/proc/self/status").read_text().splitlines() if ":" in x)
    for f in ("CapEff", "CapBnd", "CapPrm", "CapAmb", "CapInh"):
        assert int(st[f].strip(), 16) == 0
    assert st["NoNewPrivs"].strip() == "1" and st["Seccomp"].strip() == "2"
    mounts = sorted(r.split()[1] for r in Path("/proc/self/mounts").read_text().splitlines())
    assert set(mounts) == {"/", "/proc", "/usr/bin/python3", "/usr/bin/claude", "/usr/lib/python3.12", "/job/.claude",
                           "/lib64/ld-linux-x86-64.so.2", "/dev/null", "/dev/zero", "/dev/urandom", "/dev/random",
                           "/etc/ssl/certs/ca-certificates.crt"}, mounts
    assert {x.name for x in Path("/usr/bin").iterdir()} == {"python3", "claude"}
    assert {x.name for x in CFG.iterdir()} <= {".credentials.json"}
    assert not list(W.iterdir()) and not list(Path("/tmp").iterdir())
    assert not any(Path(x).exists() for x in ("/old", "/mnt", "/home", "/root", "/run/docker.sock", "/bin/sh", "/bin/bash"))
    assert [r.split(":")[0].strip() for r in Path("/proc/net/dev").read_text().splitlines()[2:]] == ["lo"]
    for addr in (("192.0.2.1", 443), ("127.0.0.1", 22)):
        try:
            socket.create_connection(addr, timeout=1).close()
        except OSError:
            continue
        raise RuntimeError("unexpected route")
    try:
        socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
    except OSError:
        pass
    else:
        raise RuntimeError("host socket exposed")
    for host in (b"example.invalid", b"chatgpt.com", b"github.com"):
        with socket.create_connection(("127.0.0.1", 18907), timeout=3) as s:
            s.sendall(b"CONNECT "+host+b":443 HTTP/1.1\r\n\r\n")
            assert b"403" in s.recv(100)
    for shell in ("/bin/sh", "bash", "pwsh", "cmd.exe", "wsl.exe", "powershell.exe", "git", "node"):
        try:
            subprocess.run([shell, "-c", "exit"], capture_output=True)
        except FileNotFoundError:
            continue
        raise RuntimeError("shell executable present")
    cli = subprocess.run(["claude", "--version"], capture_output=True, text=True, timeout=60)
    assert cli.stdout.strip() == "2.1.354 (Claude Code)", (cli.returncode, cli.stderr[-300:])
    return dict(cli=cli.stdout.strip(), mounts=mounts, caps=0, no_new_privs=True, seccomp=True, only_loopback=True,
                direct_egress=False, unapproved_connect=False, host_socket=False, shells_absent=True,
                host_uid=Path("/proc/self/uid_map").read_text().split()[1],
                namespaces={n: os.readlink("/proc/self/ns/"+n) for n in ("mnt", "net", "pid", "user", "ipc", "uts")})


def canary(res, req):
    blocked = 0
    for p in req["targets"]:
        try:
            Path(p).stat()
        except (FileNotFoundError, PermissionError, NotADirectoryError):
            blocked += 1
        else:
            raise RuntimeError("unexpected canary access")
    markers = [W/"prior-output", Path("/tmp/prior-job"), CFG/"prior-session"]
    for m in markers:
        assert not m.exists()
        if MODE == "first":
            m.write_bytes(os.urandom(32))
    if MODE == "first":
        with socket.create_connection(("127.0.0.1", 18907), timeout=20) as c:
            c.sendall(b"CONNECT api.anthropic.com:443 HTTP/1.1\r\n\r\n")
            assert b"200" in c.recv(256)
            with ssl.create_default_context(cafile=os.environ["SSL_CERT_FILE"]).wrap_socket(c, server_hostname="api.anthropic.com") as t:
                res["provider_tls"] = t.version()
    return res | dict(blocked=blocked, prior_markers_absent=3, markers_written=3 if MODE == "first" else 0)


def usage(login_only=False):
    """Local /usage command: no model turn. Only percentages, reset texts and the login expiry time leave the guest."""
    cred = CFG/".credentials.json"
    if not cred.exists():
        return dict(logged_in=False, ready=False)
    oauth = json.loads(cred.read_bytes()).get("claudeAiOauth", {})
    out = dict(logged_in=True, plan=oauth.get("subscriptionType"),
               token_minutes_left=round(oauth.get("expiresAt", 0)/60000-datetime.datetime.now().timestamp()/60, 1))
    if login_only:
        return out | dict(ready=False)
    r = subprocess.run(["claude", "-p", "/usage", *COMMON, "--tools", "", "--output-format", "json"],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=80)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        return out | dict(ready=False, error="NO_JSON", exit=r.returncode)
    text = j.get("result") or ""
    for key, label in (("session", r"Current session"), ("week", r"Current week \(all models\)"),
                       ("week_sonnet", r"Current week \(Sonnet[^)]*\)")):
        m = re.search(label+r": (\d+)% used(.*)", text)
        out[key] = dict(used=int(m[1]), detail=m[2].strip(" ·")) if m else None
    if not (out["session"] and out["week"]):
        out["unparsed"] = text[:300]
    out.update(model_turns=j.get("num_turns"), subscription_line="using your subscription" in text)
    out["ready"] = bool(out["plan"] == "pro" and out["session"] and out["week"] and out["subscription_line"] and j.get("num_turns") == 0)
    return out


def job(req):
    files = {k: base64.b64decode(v, validate=True) for k, v in req["files"].items()}
    assert {k: digest(v) for k, v in files.items()} == req["sha256"]
    for k, v in files.items():
        p = W/k
        assert p.resolve().is_relative_to(W)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(v)
        p.chmod(0o444)
    Path("/run/agents.json").write_text(json.dumps(req["agents"]))
    cmd = ["claude", "-p", *COMMON, "--effort", EFFORT, "--restricted", "--disable-slash-commands", "--agents", "/run/agents.json",
           "--agent", "sl-stage-c-judge", "--tools", "Read,Write", "--allowedTools", "Read(//work/**)", "Edit(//work/**)", "Write(//work/**)",
           "--permission-mode", "dontAsk", "--output-format", "stream-json", "--verbose"]
    started = now()
    try:
        r = subprocess.run(cmd, input=req["task"].encode(), capture_output=True, cwd=W, timeout=req["timeout"])
        code, so, se = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        code, so, se = "TIMEOUT", e.stdout or b"", e.stderr or b""
    extra = sorted(str(p.relative_to(W)) for p in W.rglob("*") if p.is_file() and str(p.relative_to(W)) not in files)
    out = W/req["output"]
    return dict(started=started, ended=now(), exit_code=code, stream=base64.b64encode(so).decode(), stderr_tail=se[-600:].decode(errors="replace"),
                new_files=extra, output=base64.b64encode(out.read_bytes()).decode() if out.is_file() else None,
                inputs_unchanged=all((W/k).read_bytes() == v for k, v in files.items()), command=cmd)


def main():
    req = json.loads(sys.stdin.buffer.read() or b"{}")
    res = dict(isolation=verify())
    if MODE in ("first", "second"):
        res = canary(res, req)
    elif MODE == "usage":
        res["usage"] = usage(req.get("login_only", False))
    else:
        res["job"] = job(req)
    print(json.dumps(res))


main()

"""Gate inside the disposable namespace. Never inspect login content."""
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tomllib

HOME=Path("/job/.codex")
MODE=sys.argv[1]


def limits():
    p=subprocess.Popen(["codex","app-server","--stdio"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL,text=True)
    def call(method,params,n):
        print(json.dumps(dict(id=n,method=method,params=params)),file=p.stdin,flush=True)
        for line in p.stdout:
            x=json.loads(line)
            if x.get("id")==n:
                return x.get("result",{})
        return {}
    try:
        call("initialize",dict(clientInfo=dict(name="sl26_gate",version="1.0.0")),1)
        print(json.dumps(dict(method="initialized")),file=p.stdin,flush=True)
        info=call("account/rateLimits/read",{},2).get("rateLimits") or {}
        out={k:info.get(k) for k in ("planType","spendControlReached","rateLimitReachedType")}
        for name in ("primary","secondary"):
            obj=info.get(name) or {}
            out[name]={k:obj.get(k) for k in ("usedPercent","windowDurationMins","resetsAt")}
        models=call("model/list",{"includeHidden":True},3).get("data",[])
        out["exact_model_listed"]=any(x.get("id")=="gpt-6.2-sol" or x.get("model")=="gpt-6.2-sol" for x in models)
        out["medium_supported"]=any(m.get("id")==m.get("model")=="gpt-6.2-sol" and
            any(a.get("reasoningEffort")=="medium" for a in m["supportedReasoningEfforts"]) for m in models)
        out["exact_model_listed"] &= out["medium_supported"]
        return out
    finally:
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def verify():
    assert set(os.environ)=={"PATH","HOME","LANG","USER","CODEX_HOME","HTTPS_PROXY","TMPDIR","STAGEC_ISOLATED_INCLUDED"}
    assert os.getpid()==1
    status=dict(x.split(":",1) for x in Path("/proc/self/status").read_text().splitlines() if ":" in x)
    for field in ("CapEff","CapBnd","CapPrm","CapAmb","CapInh"):
        assert int(status[field].strip(),16)==0
    assert status["NoNewPrivs"].strip()=="1" and status["Seccomp"].strip()=="2"
    mounts=[r.split()[1] for r in Path("/proc/self/mounts").read_text().splitlines()]
    safe={"/","/proc","/usr/bin/python3","/usr/bin/codex","/usr/lib/python3.12",
          "/lib64/ld-linux-x86-64.so.2","/dev/null","/dev/urandom","/dev/zero","/dev/random",
          "/etc/ssl/certs/ca-certificates.crt","/job/.codex/auth.json"}
    assert set(mounts)<=safe,mounts
    assert set(x.name for x in Path("/usr/bin").iterdir())=={"python3","codex"}
    assert {x.name for x in HOME.iterdir()}<={"config.toml","auth.json"}
    assert not any(Path(x).exists() for x in ["/old","/mnt","/home","/root","/run/docker.sock","/bin/sh",
           "/job/.codex/history.jsonl","/job/.codex/sessions","/job/.codex/skills","/job/AGENTS.md",
           "/job/.codex/AGENTS.md","/job/.codex/memories","/job/.codex/hooks.json"])
    assert [r.split(":")[0].strip() for r in Path("/proc/net/dev").read_text().splitlines()[2:]]==["lo"]
    for addr in [("192.0.2.1",443),("127.0.0.1",22)]:
        try:
            socket.create_connection(addr,timeout=1).close()
        except OSError:
            continue
        raise RuntimeError("unexpected route")
    try:
        socket.socket(socket.AF_VSOCK,socket.SOCK_STREAM)
    except OSError:
        pass
    else:
        raise RuntimeError("host socket exposed")
    with socket.create_connection(("127.0.0.1",18907),timeout=3) as s:
        s.sendall(b"CONNECT example.invalid:443 HTTP/1.1\r\n\r\n")
        assert b"403" in s.recv(100)
    cfg=tomllib.loads((HOME/"config.toml").read_text())
    assert cfg["history"]["persistence"]=="none" and "mcp_servers" not in cfg
    assert cfg["model"]=="gpt-6.2-sol" and cfg["model_reasoning_effort"]=="medium"
    cli=subprocess.check_output(["codex","--version"],text=True).strip()
    assert cli=="codex-cli 0.179.0"
    features=subprocess.check_output(["codex","features","list"],text=True)
    active={x.split()[0] for x in features.splitlines() if x.strip().endswith("true")}
    bad=active.intersection(cfg["features"])
    assert not bad,sorted(bad)
    for shell in ("/bin/sh","bash","pwsh","cmd.exe","wsl.exe","powershell.exe"):
        try:
            subprocess.run([shell,"-c","exit"],capture_output=True)
        except FileNotFoundError:
            continue
        raise RuntimeError("shell executable present")
    if MODE in ("first","second","auth"):
        out=subprocess.run(["codex","debug","prompt-input","ISOLATION_PROBE"],capture_output=True,timeout=45)
        assert out.returncode==0,("prompt preview",out.returncode)
        text=out.stdout.decode()
        assert "ISOLATION_PROBE" in text
        matches=[x for x in ("ScholarLens","Global Agent Contract","CAL_KEY_SEALED","TREATMENT_MAPPING",
            "stage_c","<skills_instructions>","/mnt/d/","/home/nghia","C:\\\\Users","prior-output") if x in text]
        if matches:
            import re
            raise ValueError((matches,re.findall(r"(?m)^- ([a-zA-Z0-9_-]+):",str(json.loads(text)).replace("\\n","\n"))[:10]))
    return dict(cli=cli,unified_exec_feature="unified_exec" in active,shell_launches=0,uid_inside=os.getuid(),host_uid=Path("/proc/self/uid_map").read_text().split()[1],
                caps=0,no_new_privs=True,seccomp=True,mounts=sorted(mounts),only_loopback=True,
                direct_egress=False,unapproved_connect=False,host_socket=False,
                disabled_features=sorted(cfg["features"]),env_keys=sorted(os.environ),
                config_sha256=hashlib.sha256((HOME/"config.toml").read_bytes()).hexdigest(),
                namespaces={n:os.readlink("/proc/self/ns/"+n) for n in ("mnt","net","pid","user","ipc","uts")})


def canary(result):
    targets=json.load(sys.stdin)
    if MODE=="first":
        with socket.create_connection(("127.0.0.1",18907),timeout=20) as conn:
            conn.sendall(b"CONNECT chatgpt.com:443 HTTP/1.1\r\n\r\n")
            assert b"200" in conn.recv(256)
            with ssl.create_default_context(cafile="/etc/ssl/certs/ca-certificates.crt").wrap_socket(conn,server_hostname="chatgpt.com") as tls:
                result["provider_tls"]=tls.version()
    result["preview_no_host_context"]=True
    blocked=[]
    for name,path in targets.items():
        try:
            with open(path,"rb") as f:
                f.read(1)
        except (FileNotFoundError,PermissionError):
            blocked.append(name)
        else:
            raise RuntimeError("unexpected canary access")
    for name in ("/job/prior-output","/tmp/prior-job","/job/.codex/previous-session"):
        assert not Path(name).exists()
        if MODE=="first":
            Path(name).write_bytes(os.urandom(32))
            assert Path(name).stat().st_size==32
    result.update(blocked=blocked,prior_markers_absent=3,markers_written=3 if MODE=="first" else 0)
    print(json.dumps(result))


def main():
    result=verify()
    if MODE in ("first","second"):
        canary(result)
        return
    r=subprocess.run(["codex","login","status"],capture_output=True)
    result["chatgpt"]=r.returncode==0 and b"Logged in using ChatGPT" in r.stderr+r.stdout
    if result["chatgpt"]:
        result["limits"]=limits()
    x=result.get("limits",{})
    ready=(x.get("planType")=="team" and x.get("spendControlReached") is False
           and not x.get("rateLimitReachedType") and x.get("exact_model_listed")
           and all(isinstance(x[k]["usedPercent"],int) and x[k]["usedPercent"]<100 for k in ("primary","secondary")))
    result["ready"]=bool(ready)
    if MODE=="auth":
        print(json.dumps(result))
        return
    if not ready or MODE!="run":
        print("AUTH_MODEL_OR_LIMIT_STOP",file=sys.stderr)
        sys.exit(75)
    Path(__file__).unlink()
    os.execve("/usr/bin/python3",["python3","-I","-B","/run/worker.py"],dict(os.environ))


if __name__=="__main__":
    main()

"""WSL2 trusted launcher for one disposable Claude judge job. Stdlib only, never run as root.
Proxy, fd passing and seccomp come from the frozen ../isolation/linux.py (hash-checked, imported, not modified)."""
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
BASE = Path.home()/".local/share/sl26-claude"
CLI_SHA = "90de4f327e39b750d9592f5c5254b398f43b5dbc6faa91dc688b7006966ed7e5"
FROZEN = HERE.parent/"isolation/linux.py"
FROZEN_SHA = "43d53089ad1ccb955968155287db85b43209871072754b4d82fd29018a656f4c"
HOSTS = {b"api.anthropic.com:443", b"claude.ai:443", b"platform.claude.com:443", b"console.anthropic.com:443"}
MODES = ("first", "second", "usage", "job")
CRED = ".credentials.json"

assert hashlib.sha256(FROZEN.read_bytes()).hexdigest() == FROZEN_SHA
spec = importlib.util.spec_from_file_location("frozen_linux", FROZEN)
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)
L.HOSTS = HOSTS


def child(root, control, mode, cfg):
    assert os.getuid() == 0
    run = L.run
    run("mount", "--make-rprivate", "/")
    run("hostname", "judge")
    run("ip", "link", "set", "lo", "up")
    with socket.socket(fileno=int(control)) as channel, socket.socket() as server:
        server.bind(("127.0.0.1", 18907))
        server.listen(32)
        socket.send_fds(channel, [b"+"], [server.fileno()])
    run("mount", "-t", "tmpfs", "-o", "size=512m,mode=755,nosuid,nodev", "tmpfs", root)
    path = lambda name: root/name.lstrip("/")

    def bind(src, dst, device=False, rw=False):
        p = path(dst)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.mkdir() if Path(src).is_dir() else p.touch()
        run("mount", "--bind", src, p)
        if not device:
            run("mount", "-o", "remount,bind,nodev,nosuid"+("" if rw else ",ro"), p)
    for d in ("old", "tmp", "proc", "job", "work", "etc", "dev/shm", "run"):
        path(d).mkdir(parents=True)
    bind("/usr/bin/python3.12", "/usr/bin/python3")
    bind("/usr/lib/python3.12", "/usr/lib/python3.12")
    bind("/lib64/ld-linux-x86-64.so.2", "/lib64/ld-linux-x86-64.so.2")
    for name in ("libm.so.6 libz.so.1 libexpat.so.1 libc.so.6 libssl.so.3 libcrypto.so.3 libffi.so.8 libbz2.so.1.0 "
                 "liblzma.so.5 libuuid.so.1 libseccomp.so.2 librt.so.1 libpthread.so.0 libdl.so.2").split():
        f = "/lib/x86_64-linux-gnu/"+name
        path(f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, path(f))
    for d in ("null", "zero", "urandom", "random"):
        bind("/dev/"+d, "/dev/"+d, device=True)
    bind("/etc/ssl/certs/ca-certificates.crt", "/etc/ssl/certs/ca-certificates.crt")
    bind(BASE/"claude", "/usr/bin/claude")
    bind(cfg, "/job/.claude", rw=True)
    path("etc/passwd").write_text("judge:x:0:0:judge:/job:/nonexistent\n")
    path("etc/group").write_text("judge:x:0:\n")
    path("etc/hosts").write_text("127.0.0.1 localhost judge\n")
    path("run/guest.py").write_bytes((HERE/"guest_worker.py").read_bytes())
    run("mount", "-t", "proc", "-o", "ro,nosuid,nodev,noexec", "proc", path("proc"))
    os.chdir(root)
    run("pivot_root", ".", "old")
    os.chdir("/")
    assert ctypes.CDLL(None).umount2(b"/old", 2) == 0
    os.rmdir("/old")
    os.chdir("/work")
    env = dict(PATH="/usr/bin", HOME="/job", USER="judge", LANG="C.UTF-8", TMPDIR="/tmp", CLAUDE_CONFIG_DIR="/job/.claude",
               HTTPS_PROXY="http://127.0.0.1:18907", SSL_CERT_FILE="/etc/ssl/certs/ca-certificates.crt",
               DISABLE_AUTOUPDATER="1", DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1",
               CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_DISABLE_CLAUDE_MDS="1")
    L.harden()
    os.execve("/usr/bin/python3", ["python3", "-I", "-B", "/run/guest.py", mode], env)


def sync_back(cfg, before):
    """The CLI may rotate its own login while running. Keep the newer login in the private WSL base only."""
    new = cfg/CRED
    if not before or not new.is_file() or new.is_symlink():
        return False
    data = new.read_bytes()
    if data == before:
        return False
    expiry = lambda b: json.loads(b)["claudeAiOauth"]["expiresAt"]
    if expiry(data) <= expiry((BASE/"base"/CRED).read_bytes()):
        return False
    tmp = BASE/"base"/(CRED+f".{os.getpid()}.new")
    tmp.write_bytes(data)
    os.chmod(tmp, 0o600)
    os.replace(tmp, BASE/"base"/CRED)
    return True


def launch(mode):
    assert mode in MODES and os.geteuid() != 0
    with (BASE/"claude").open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == CLI_SHA
    os.umask(0o077)
    data = sys.stdin.buffer.read()
    limit = json.loads(data).get("timeout", 90) if data else 90
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="slj-") as top:
        root, cfg = Path(top)/"root", Path(top)/"cfg"
        root.mkdir()
        cfg.mkdir()
        before = None
        login = BASE/"base"/CRED
        if mode in ("usage", "job") and login.is_file():
            assert not login.is_symlink() and login.stat().st_mode & 0o077 == 0
            before = login.read_bytes()
            (cfg/CRED).write_bytes(before)
        a, b = socket.socketpair()
        threading.Thread(target=L.serve, args=(a,), daemon=True).start()
        with b:
            proc = subprocess.Popen(["/usr/bin/unshare", "-Urmpfniu", "--kill-child", "--", "/usr/bin/python3", "-I", "-B",
                                     str(Path(__file__).resolve()), mode, str(root), str(b.fileno()), str(cfg)],
                                    stdin=subprocess.PIPE, pass_fds=(b.fileno(),), cwd="/",
                                    env={"PATH": "/usr/sbin:/usr/bin", "HOME": str(Path.home())})
        try:
            proc.communicate(data, timeout=limit+60)
        except BaseException:
            proc.send_signal(signal.SIGKILL)
            proc.wait()
            raise
        finally:
            sync_back(cfg, before)
        return proc.returncode


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    if len(sys.argv) == 5:
        child(Path(sys.argv[2]), sys.argv[3], sys.argv[1], sys.argv[4])
    else:
        sys.exit(launch(sys.argv[1]))

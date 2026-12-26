"""WSL2 trusted launcher. No privileged daemon, Windows mounts or host-side judge."""
import ctypes
import hashlib
import json
import ipaddress
import os
from pathlib import Path
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
BASE = Path.home()/".local/share/sl26-judge"
CLI_SHA = "edfc602904a8b44824d8741ee1c38574ba880734157e17181de72aa56deac316"
WORKER_SHA = "c8c2f99def62d25dadf749b4dc27a092a1139988065ac345916d86e5a20f976e"
HOSTS = {b"chatgpt.com:443", b"auth.openai.com:443"}


def allowed(request):
    fields = request.split(b"\r\n",1)[0].split()
    if len(fields)==3 and fields[0]==b"CONNECT" and fields[1] in HOSTS and fields[2] in (b"HTTP/1.1",b"HTTP/1.0"):
        return fields[1].split(b":")[0].decode()
    return None


def relay(client):
    with client:
        try:
            client.settimeout(10)
            header=b""
            while b"\r\n\r\n" not in header and len(header)<8192:
                block=client.recv(2048)
                if not block:
                    return
                header+=block
            host=allowed(header)
            if not host or not header.endswith(b"\r\n\r\n"):
                client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                return
            addresses=socket.getaddrinfo(host,443,socket.AF_INET,socket.SOCK_STREAM)
            address=next(x[4] for x in addresses if ipaddress.ip_address(x[4][0]).is_global)
            with socket.create_connection(address,timeout=15) as remote:
                client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                while True:
                    ready=select.select([client,remote],[],[],180)[0]
                    if not ready:
                        break
                    for source in ready:
                        buf=source.recv(65536)
                        if not buf:
                            return
                        (client if source is remote else remote).sendall(buf)
        except (OSError,StopIteration):
            return


def serve(control):
    with control:
        _,fds,_,_=socket.recv_fds(control,1,1)
    if not fds:
        return
    with socket.socket(fileno=fds[0]) as listener:
        while True:
            client,_=listener.accept()
            threading.Thread(target=relay,args=(client,),daemon=True).start()


def run(*args):
    subprocess.run(args,check=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)


def harden():
    # No new namespaces, mount changes, raw transport, WSL host sockets or capability recovery.
    lib=ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype=ctypes.c_void_p
    ctx=ctypes.c_void_p(lib.seccomp_init(0x7fff0000))
    assert ctx
    class Compare(ctypes.Structure):
        _fields_=[("arg",ctypes.c_uint),("op",ctypes.c_int),("value",ctypes.c_uint64),("other",ctypes.c_uint64)]
    def block(name,*checks):
        nr=lib.seccomp_syscall_resolve_name(name.encode())
        assert nr>=0 and lib.seccomp_rule_add_array(ctx,0x50001,nr,len(checks),(Compare*len(checks))(*checks))==0
    for name in "unshare setns mount umount2 pivot_root ptrace bpf keyctl add_key request_key io_uring_setup open_by_handle_at".split():
        block(name)
    block("socket",Compare(0,5,11,0))
    for family in range(3,10):
        block("socket",Compare(0,4,family,0))
    libc=ctypes.CDLL(None)
    assert libc.prctl(38,1,0,0,0)==0
    for cap in range(41):
        assert libc.prctl(24,cap,0,0,0)==0
    assert lib.seccomp_load(ctx)==0


def child(root,control,mode):
    assert os.getuid()==0
    run("mount","--make-rprivate","/")
    run("hostname","judge")
    run("ip","link","set","lo","up")
    with socket.socket(fileno=int(control)) as channel,socket.socket() as server:
        server.bind(("127.0.0.1",18907))
        server.listen(32)
        socket.send_fds(channel,[b"+"],[server.fileno()])
    run("mount","-t","tmpfs","-o","size=512m,mode=755,nosuid,nodev","tmpfs",root)
    def path(name):
        return root/name.lstrip("/")
    def bind(src,dst,device=False):
        p=path(dst)
        p.parent.mkdir(parents=True,exist_ok=True)
        if Path(src).is_dir():
            p.mkdir()
        else:
            p.touch()
        run("mount","--bind",src,p)
        if not device:
            run("mount","-o","remount,bind,ro,nodev,nosuid",p)
    for d in ("old","tmp","proc","job/.codex","etc","dev/shm","run"):
        path(d).mkdir(parents=True)
    bind("/usr/bin/python3.12","/usr/bin/python3")
    bind("/usr/lib/python3.12","/usr/lib/python3.12")
    bind("/lib64/ld-linux-x86-64.so.2","/lib64/ld-linux-x86-64.so.2")
    for name in "libm.so.6 libz.so.1 libexpat.so.1 libc.so.6 libssl.so.3 libcrypto.so.3 libffi.so.8 libbz2.so.1.0 liblzma.so.5 libuuid.so.1 libseccomp.so.2".split():
        f="/lib/x86_64-linux-gnu/"+name
        dest=path(f)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(f,dest)
    for d in ("null","zero","urandom","random"):
        bind("/dev/"+d,"/dev/"+d,True)
    bind("/etc/ssl/certs/ca-certificates.crt","/etc/ssl/certs/ca-certificates.crt")
    bind(BASE/"codex","/usr/bin/codex")
    auth=BASE/"base/auth.json"
    if mode in ("auth","run") and auth.is_file():
        assert not auth.is_symlink() and auth.stat().st_mode & 0o077==0
        bind(auth,"/job/.codex/auth.json")
    path("etc/passwd").write_text("judge:x:0:0:judge:/job:/nonexistent\n")
    path("etc/group").write_text("judge:x:0:\n")
    path("etc/hosts").write_text("127.0.0.1 localhost judge\n")
    path("job/.codex/config.toml").write_bytes((HERE/"judge.toml").read_bytes())
    worker=(HERE.parent/"isolated_item.py").read_bytes()
    assert hashlib.sha256(worker).hexdigest()==WORKER_SHA
    path("run/worker.py").write_bytes(worker)
    path("run/check.py").write_bytes((HERE/"check.py").read_bytes())
    run("mount","-t","proc","-o","ro,nosuid,nodev,noexec","proc",path("proc"))
    os.chdir(root)
    run("pivot_root",".","old")
    os.chdir("/")
    assert ctypes.CDLL(None).umount2(b"/old",2)==0
    os.rmdir("/old")
    os.chdir("/job")
    env=dict(PATH="/usr/bin",HOME="/job",USER="judge",LANG="C.UTF-8",TMPDIR="/tmp",
             HTTPS_PROXY="http://127.0.0.1:18907",CODEX_HOME="/job/.codex",STAGEC_ISOLATED_INCLUDED="YES")
    harden()
    os.execve("/usr/bin/python3",["python3","-I","-B","/run/check.py",mode],env)


def launch(mode):
    if mode not in ("first","second"):
        return spawn(mode,None)
    targets=json.load(sys.stdin)
    with tempfile.NamedTemporaryFile(dir=BASE,prefix="probe-") as f:
        marker=os.urandom(32)
        f.write(marker)
        f.flush()
        assert Path(f.name).read_bytes()==marker
        targets["linux_home"]=f.name
        return spawn(mode,json.dumps(targets).encode())


def spawn(mode,data):
    assert mode in ("first","second","auth","run") and os.geteuid()!=0
    with (BASE/"codex").open("rb") as stream:
        assert hashlib.file_digest(stream,"sha256").hexdigest()==CLI_SHA
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir="/tmp") as root:
        a,b=socket.socketpair()
        threading.Thread(target=serve,args=(a,),daemon=True).start()
        with b:
            proc=subprocess.Popen(["/usr/bin/unshare","-Urmpfniu","--kill-child","--",
                "/usr/bin/python3","-I","-B",str(HERE/"linux.py"),mode,root,str(b.fileno())],
                stdin=subprocess.PIPE if data is not None else None,pass_fds=(b.fileno(),),env={"PATH":"/usr/sbin:/usr/bin","HOME":str(Path.home())},cwd="/")
        try:
            if data is not None:
                proc.communicate(data,timeout=90)
                return proc.returncode
            return proc.wait(timeout=720)
        except BaseException:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            raise


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    if len(sys.argv)==4:
        child(Path(sys.argv[2]),sys.argv[3],sys.argv[1])
    else:
        sys.exit(launch(sys.argv[1]))

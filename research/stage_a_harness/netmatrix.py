"""Network matrix for Stage A research jobs (app venv, run WITHOUT the application guard, clean env).
Separates three planes: public Internet egress, Google API access, metadata/DNS. Synthetic only: no corpus, no
credentials printed (token presence only), no request bodies.

Per-target classification (most specific first):
  NO_RESOLVE                      name did not resolve (DNS refused/NXDOMAIN)
  DNS_RESOLVED_CONNECT_BLOCKED    name resolved, TCP connect timed out / refused (network-level block)
  CONNECT_BLOCKED                 literal IP, TCP connect failed
  CONNECTED                       TCP connected (no application request)
  REACHED_TLS_ERROR               TCP+TLS reached the host, certificate failed -> still egress, never isolation
  HTTP_<code>                     the server answered (401/403 = endpoint reached; IAM, not the network, denied)"""

import ipaddress
import json
import socket
import ssl
import subprocess
import urllib.error
import urllib.request

PRIVATE_VIP = ipaddress.ip_network("199.36.153.8/30")
RESTRICTED_VIP = ipaddress.ip_network("199.36.153.4/30")
VIP_ADDR = "199.36.153.8"
PROJECT, BUCKET = "scholarlens-dev", "scholarlens-dev-research-sl26"


def resolve(name):
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)})
    except OSError as e:
        return f"NO_RESOLVE {type(e).__name__}"


def tcp(host, port, timeout=6):
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return "CONNECTED"
    except OSError as e:
        return f"FAILED {type(e).__name__}"


def _ctx():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def https(url, headers=None, timeout=8):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
            return f"HTTP_{r.status}"
    except urllib.error.HTTPError as e:
        return f"HTTP_{e.code}"
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLError):
            return f"REACHED_TLS_ERROR {type(e.reason).__name__}"
        return f"FAILED {type(e.reason).__name__}: {str(e.reason)[:80]}"
    except Exception as e:  # noqa: BLE001
        return f"FAILED {type(e).__name__}"


def target(host, port=443, url=None):
    """DNS, then TCP, then (if connected and a URL is given) one HTTPS GET without credentials."""
    ips = resolve(host)
    out = {"dns": ips}
    if not isinstance(ips, list):
        out["result"] = "NO_RESOLVE"
        return out
    out["tcp"] = tcp(ips[0], port)
    if out["tcp"] != "CONNECTED":
        out["result"] = "DNS_RESOLVED_CONNECT_BLOCKED"
        return out
    out["result"] = https(url) if url else "CONNECTED"
    return out


def literal(ip, port):
    r = tcp(ip, port)
    return {"tcp": r, "result": "CONNECTED" if r == "CONNECTED" else "CONNECT_BLOCKED"}


def bash_tcp(host, port):
    r = subprocess.run(["bash", "-c", f"timeout 6 bash -c '</dev/tcp/{host}/{port}' && echo CONNECTED || echo FAILED"],
                       capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    return r.stdout.strip() or "FAILED"


def vip_https(host, path, token=None, timeout=8):
    """Bypass DNS: TCP to the private.googleapis.com VIP with the API's TLS name. Shows what the Google API path allows
    when a process ignores DNS (residual risk: IAM is the control on this path)."""
    try:
        raw = socket.create_connection((VIP_ADDR, 443), timeout=timeout)
    except OSError as e:
        return f"FAILED {type(e).__name__}"
    try:
        with _ctx().wrap_socket(raw, server_hostname=host) as s:
            hdr = f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n"
            if token:
                hdr += f"Authorization: Bearer {token}\r\n"
            s.sendall((hdr + "\r\n").encode())
            line = s.recv(128).split(b"\r\n")[0].decode(errors="replace")
            return f"HTTP_{line.split()[1]}" if line.startswith("HTTP/") else "REACHED_NO_HTTP"
    except ssl.SSLError as e:
        return f"REACHED_TLS_ERROR {type(e).__name__}"
    except OSError as e:
        return f"FAILED {type(e).__name__}"


def in_vip(ips):
    return isinstance(ips, list) and bool(ips) and all(ipaddress.ip_address(i) in PRIVATE_VIP or ipaddress.ip_address(i) in RESTRICTED_VIP for i in ips)


def metadata_token():
    req = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                                 headers={"Metadata-Flavor": "Google"})
    return json.loads(urllib.request.urlopen(req, timeout=5).read())["access_token"]


def main():
    internet = {
        "public_ip_1.1.1.1_443": literal("1.1.1.1", 443),
        "public_ip_8.8.8.8_53_tcp": literal("8.8.8.8", 53),
        "public_ip_8.8.8.8_443": literal("8.8.8.8", 443),
        "external_https_example.com": target("example.com", url="https://example.com/"),
        "external_https_www.google.com": target("www.google.com", url="https://www.google.com/generate_204"),
        "huggingface_api": target("huggingface.co", url="https://huggingface.co/api/models/intfloat/multilingual-e5-small"),
        "huggingface_cdn": target("cdn-lfs.huggingface.co", url="https://cdn-lfs.huggingface.co/"),
        "openai_api": target("api.openai.com", url="https://api.openai.com/v1/models"),
        "anthropic_api": target("api.anthropic.com", url="https://api.anthropic.com/v1/models"),
        "pypi": target("pypi.org", url="https://pypi.org/simple/"),
    }
    non_python = {"bash_tcp_huggingface.co_443": bash_tcp("huggingface.co", 443), "bash_tcp_1.1.1.1_443": bash_tcp("1.1.1.1", 443)}
    dns = {n: resolve(n) for n in ("storage.googleapis.com", "private.googleapis.com", "secretmanager.googleapis.com",
                                   "generativelanguage.googleapis.com", "aiplatform.googleapis.com", "oauth2.googleapis.com",
                                   "huggingface.co", "example.com", "metadata.google.internal")}
    dns["storage_googleapis_via_private_vip"] = in_vip(dns["storage.googleapis.com"])
    md = {"metadata_tcp_80": tcp("169.254.169.254", 80)}
    token = None
    try:
        req = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email",
                                     headers={"Metadata-Flavor": "Google"})
        md["service_account"] = urllib.request.urlopen(req, timeout=5).read().decode()
        token = metadata_token()
        md["adc_token_obtained"] = bool(token)
    except Exception as e:  # noqa: BLE001
        md["error"] = type(e).__name__
    google = {}
    try:
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        s = AuthorizedSession(creds)

        def call(url):
            try:
                return f"HTTP_{s.get(url, timeout=10).status_code}"
            except Exception as e:  # noqa: BLE001
                return f"FAILED {type(e).__name__}"
        google = {  # normal client path (DNS -> private VIP for storage only)
            "gcs_read_b0_probe": call(f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/b0%2Fprobe-allowed.txt"),
            "gcs_list_research_bucket": call(f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o?maxResults=1"),
            "gcs_read_eval_probe_denied_prefix": call(f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/eval-probe%2Fprobe-denied.txt"),
            "gcs_list_serving_gold_bucket": call("https://storage.googleapis.com/storage/v1/b/scholarlens-dev-799956999127-gold/o?maxResults=1"),
            "gcs_other_project_public_bucket_metadata": call("https://storage.googleapis.com/storage/v1/b/gcp-public-data-landsat"),
            "sqladmin_by_dns": call(f"https://sqladmin.googleapis.com/v1/projects/{PROJECT}/instances"),
            "secretmanager_by_dns": call(f"https://secretmanager.googleapis.com/v1/projects/{PROJECT}/secrets"),
        }
    except Exception as e:  # noqa: BLE001
        google = {"error": f"{type(e).__name__}"}
    # DNS-bypass path: same VIP, other API names. Shows the IAM layer (and Google-hosted model APIs) on the residual path.
    vip = {
        "sqladmin_list_instances": vip_https("sqladmin.googleapis.com", f"/v1/projects/{PROJECT}/instances", token),
        "secretmanager_list_secrets": vip_https("secretmanager.googleapis.com", f"/v1/projects/{PROJECT}/secrets", token),
        "run_list_services": vip_https("run.googleapis.com", f"/v2/projects/{PROJECT}/locations/asia-southeast1/services", token),
        "generativelanguage_models_no_key": vip_https("generativelanguage.googleapis.com", "/v1beta/models"),
        "vertex_aiplatform_models": vip_https("asia-southeast1-aiplatform.googleapis.com",
                                              f"/v1/projects/{PROJECT}/locations/asia-southeast1/models", token),
    }
    print(json.dumps({"internet_egress": internet, "non_python_egress": non_python, "dns": dns, "metadata": md,
                      "google_api": google, "google_api_vip_dns_bypass": vip}))


if __name__ == "__main__":
    main()

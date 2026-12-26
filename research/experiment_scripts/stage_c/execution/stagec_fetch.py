"""SL26-RP1-STAGEC-FETCH-V1 (C-MF): stream the pinned Stage C checkpoints from Hugging Face into GCS.

Runs in the existing model-fetch job identity (write-only under models/). Stdlib only; no disk staging: each file is
read from the pinned revision URL in 64 MiB pieces, hashed (SHA-256, plus the git blob id for small non-LFS files) and
sent to a GCS resumable upload created with ifGenerationMatch=0 (never overwrites). The file is accepted only if the
streamed bytes match the pin list (size + SHA-256 or git blob id) that was produced beforehand from the public tree API.
MANIFEST.json (same shape as the earlier model manifests) is written per model only when every file matched.
Env: PINS_B64 (pin list JSON, base64), BUCKET, RUN_ID. Exit 0 only when every model is complete."""
import base64
import concurrent.futures as cf
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "SL26-RP1-STAGEC-FETCH-V1"
CHUNK = 64 * 1024 * 1024
BUCKET = os.environ["BUCKET"]
RUN_ID = os.environ.get("RUN_ID", "local")
PINS = json.loads(base64.b64decode(os.environ["PINS_B64"]))
UA = {"User-Agent": "research-model-fetch"}


def token():
    req = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                                 headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def start_upload(obj, size):
    q = urllib.parse.urlencode({"uploadType": "resumable", "name": obj, "ifGenerationMatch": "0"})
    req = urllib.request.Request(f"https://storage.googleapis.com/upload/storage/v1/b/{BUCKET}/o?{q}", data=b"{}", method="POST",
                                 headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json",
                                          "X-Upload-Content-Length": str(size)})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.headers["Location"]


def put_chunk(session, data, start, total):
    end = start + len(data) - 1
    rng = f"bytes {start}-{end}/{total}" if len(data) else f"bytes */{total}"
    for attempt in range(4):
        req = urllib.request.Request(session, data=data, method="PUT", headers={"Content-Range": rng})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 308:
                return None
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise


def fetch_file(cfg, mid, rev, name, pin):
    obj = f"models/{mid}/{rev}/{name}"
    url = f"https://huggingface.co/{mid}/resolve/{rev}/{urllib.parse.quote(name)}"
    t0 = time.time()
    sha = hashlib.sha256()
    blob = hashlib.sha1(f"blob {pin['bytes']}\0".encode()) if pin["verified_by"] == "GIT_BLOB_OID" else None
    session = start_upload(obj, pin["bytes"])
    sent, result = 0, None
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        buf = b""
        while True:
            piece = r.read(8 * 1024 * 1024)
            if piece:
                sha.update(piece)
                if blob:
                    blob.update(piece)
                buf += piece
            if len(buf) >= CHUNK or (not piece and buf):
                last = not piece
                n = len(buf) if last else (len(buf) // (256 * 1024)) * (256 * 1024)
                part, buf = buf[:n], buf[n:]
                result = put_chunk(session, part, sent, pin["bytes"] if last else "*")
                sent += len(part)
            if not piece:
                break
    if not result or "generation" not in result:  # size is a multiple of the piece size (or 0): finalize explicitly
        result = put_chunk(session, b"", sent, pin["bytes"])
    digest = sha.hexdigest()
    ok = sent == pin["bytes"] and (digest == pin["sha256"] if pin["sha256"] else blob.hexdigest() == pin["git_blob_oid"])
    gen = int(result["generation"]) if result and "generation" in result else None
    return name, {"bytes": sent, "sha256": digest, "hub_match": ok, "verified_by": pin["verified_by"],
                  "generation": gen, "seconds": round(time.time() - t0, 1)}


def put_json(obj, payload):
    data = json.dumps(payload, indent=1, sort_keys=True).encode()
    session = start_upload(obj, len(data))
    res = put_chunk(session, data, 0, len(data))
    return int(res["generation"])


def main():
    report, all_ok = {"version": VERSION, "run_id": RUN_ID, "models": {}}, True
    t0 = time.time()
    for cfg, m in sorted(PINS["models"].items()):
        mid, rev = m["model_id"], m["revision"]
        files = {}
        with cf.ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(fetch_file, cfg, mid, rev, n, p) for n, p in sorted(m["files"].items())]
            for f in cf.as_completed(futs):
                try:
                    name, res = f.result()
                    files[name] = res
                except Exception as e:  # noqa: BLE001 - recorded; the model is then incomplete
                    files[f"ERROR_{len(files)}"] = {"error": repr(e)[:300], "hub_match": False}
        ok = set(files) == set(m["files"]) and all(v["hub_match"] for v in files.values())
        entry = {"model_id": mid, "revision": rev, "license": m.get("license"), "complete": ok, "files": files}
        if ok:
            manifest = {"model_id": mid, "revision": rev, "license": m.get("license"), "source": "huggingface.co (public)",
                        "fetch": VERSION, "run_id": RUN_ID,
                        "files": {n: {k: v[k] for k in ("bytes", "sha256", "hub_match", "verified_by", "generation")}
                                  for n, v in files.items()}}
            entry["manifest_generation"] = put_json(f"models/{mid}/{rev}/MANIFEST.json", manifest)
        report["models"][cfg] = entry
        all_ok &= ok
        print(json.dumps({"config": cfg, "model": mid, "complete": ok, "files": len(files),
                          "gb": round(sum(v.get("bytes", 0) for v in files.values()) / 1e9, 2),
                          "elapsed_s": round(time.time() - t0)}), flush=True)
    report["status"] = "PASS" if all_ok else "FAIL"
    report["wall_seconds"] = round(time.time() - t0, 1)
    put_json(f"models/_receipts/stagec-{RUN_ID}/stagec_fetch_receipt.json", report)
    print(json.dumps({"MODE": "stagec-fetch", "STATUS": report["status"], "wall_s": report["wall_seconds"]}), flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

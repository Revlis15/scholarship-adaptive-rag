"""Model-fetch step (research venv, public Hugging Face only). Downloads exactly the pinned files of
the three G-6a models at their exact revisions, verifies each file against the Hub tree of that
revision (LFS SHA-256, or git blob id for small files) and against the locally verified hashes, and
writes them under <out>/<model_id>/<revision>/ with a MANIFEST.json. No corpus, Gold or credential
is available to this step. Usage: model_fetch.py <out_dir> <receipt.json>"""

import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from huggingface_hub import HfApi, hf_hub_download  # noqa: E402

from models import MODELS  # noqa: E402
from reranker import RERANKERS  # noqa: E402


def selected():
    """Default: the three Stage A models (unchanged). MODEL_FETCH_ONLY=<id>[,<id>]: exactly those pinned models (E041R:
    BAAI/bge-reranker-v2-m3 after the owner authorizes its acquisition)."""
    only = [m for m in os.environ.get("MODEL_FETCH_ONLY", "").split(",") if m]
    pins = {**MODELS, **RERANKERS}
    if not only:
        return dict(MODELS)
    unknown = set(only) - set(pins)
    if unknown:
        raise AssertionError(f"unpinned model requested: {sorted(unknown)}")
    return {m: pins[m] for m in only}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git_blob(path):
    data = Path(path).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def main(out, receipt):
    out, api, report = Path(out), HfApi(), {"models": {}, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    cache = Path(os.environ["WORK"]) / "hfdl"
    ok = True
    for model_id, pin in selected().items():
        rev = pin["revision"]
        info = api.model_info(model_id, revision=rev)
        if not (info.sha == rev):
            raise AssertionError(f"revision mismatch {model_id}")
        license_ = (info.card_data or {}).get("license") if info.card_data else None
        tree = {f.path: f for f in api.list_repo_tree(model_id, recursive=True, revision=rev) if hasattr(f, "blob_id")}
        target = out / model_id / rev
        files = {}
        for name, expected in pin["files"].items():
            meta = tree[name]
            src = hf_hub_download(model_id, name, revision=rev, cache_dir=cache)
            digest, size = sha256(src), os.path.getsize(src)
            if meta.lfs is not None:
                hub_ok, by = digest == meta.lfs.sha256 and size == meta.lfs.size, "LFS_SHA256"
            else:
                hub_ok, by = git_blob(src) == meta.blob_id and size == meta.size, "GIT_BLOB_OID"
            local_ok = expected is None or expected == digest
            ok &= hub_ok and local_ok
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            files[name] = {"sha256": digest, "bytes": size, "hub_match": hub_ok, "verified_by": by,
                           "local_receipt_match": None if expected is None else local_ok}
        manifest = {"model_id": model_id, "revision": rev, "license": license_, "files": dict(sorted(files.items())),
                    "total_bytes": sum(f["bytes"] for f in files.values())}
        (target / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), "utf-8")
        report["models"][model_id] = {**manifest, "manifest_sha256": sha256(target / "MANIFEST.json")}
    report["status"] = "PASS" if ok else "FAIL"
    Path(receipt).write_text(json.dumps(report, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({"model_fetch": report["status"], "models": {k: v["total_bytes"] for k, v in report["models"].items()}}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))

"""Fetch only the pinned public Qwen embedding artifacts to an isolated local cache."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha1
import json
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "wave1_completion"
MODEL = "Qwen/Qwen3-Embedding-0.6B"
REV = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
FILES = tuple(json.loads((PREVIOUS/"wave2_unsigned/model_preflight.json").read_bytes())["qwen3"]["missing_verified_files"])
CACHE = HERE.parent / "wave2_public_model_cache"


def verify(path, ref):
    if path.stat().st_size != ref["size"]:
        return False
    if "lfs" in ref:
        with path.open("rb") as f:
            return file_digest(f, "sha256").hexdigest() == ref["lfs"]["oid"]
    data = path.read_bytes()
    return sha1(f"blob {len(data)}\0".encode()+data).hexdigest() == ref["oid"]


def fetch(url, target, size, bounds=None):
    if target.is_file() and target.stat().st_size == size and bounds is not None:
        return
    headers = {"Accept-Encoding": "identity"}
    if bounds:
        headers["Range"] = f"bytes={bounds[0]}-{bounds[1]}"
    with urlopen(Request(url, headers=headers), timeout=65) as res:
        assert urlparse(res.url).scheme == "https"
        if bounds and (res.status != 206 or not res.headers.get("Content-Range", "").startswith(
            f"bytes {bounds[0]}-{bounds[1]}/"
        )):
            raise ValueError("publisher did not honor requested byte range")
        n = 0
        with target.open("wb") as out:
            for data in iter(lambda:res.read(1024*1024),b""):
                n += len(data)
                if n > size:
                    raise ValueError("publisher body exceeds exact artifact size")
                out.write(data)
        if n != size:
            raise ValueError("publisher response truncated")


def get_artifact(name, dest, tree):
    ref = tree[name]
    target = dest/name
    target.parent.mkdir(exist_ok=True, parents=True)
    if target.is_file():
        assert verify(target, ref)
        return
    url = f"https://huggingface.co/{MODEL}/resolve/{REV}/{quote(name)}"
    temp = target.with_name(target.name+".partial")
    if name == "model.safetensors":
        parts = []
        for low in range(0, ref["size"], 32*1024**2):
            high = min(ref["size"], low+32*1024**2)-1
            part = CACHE/f"qwen3.range.{low}"
            parts.append((part, low, high))
        def segment(spec):
            part, low, high = spec
            fetch(url+f"?download=true&segment={low}", part, high-low+1, (low, high))
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(segment,parts))
        with temp.open("wb") as out:
            for part, _, _ in parts:
                with part.open("rb") as inp:
                    for block in iter(lambda:inp.read(1024*1024), b""):
                        out.write(block)
        assert verify(temp, ref)
        temp.rename(target)
        for part, _, _ in parts:
            part.unlink()
    else:
        fetch(url,temp,ref["size"])
        assert verify(temp,ref)
        temp.rename(target)
    print(f"Verified {name} ({ref['size']} bytes)",flush=True)


if __name__ == "__main__":
    tree = {item["path"]:item for item in json.loads((PREVIOUS/"qwen3-public-tree.json").read_bytes())}
    assert sum(tree[n]["size"] for n in FILES)==1_207_470_117
    dest=CACHE/"models--Qwen--Qwen3-Embedding-0.6B"/"snapshots"/REV
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda name:get_artifact(name,dest,tree),FILES))
    assert all(verify(dest/name,tree[name]) for name in FILES)
    with (HERE/"qwen_download_verified.json").open("x",encoding="utf-8") as out:
        json.dump({"model":MODEL,"revision":REV,"bytes":1_207_470_117,"files":list(FILES),
                   "cache": str(CACHE), "status":"EXACT_ARTIFACTS_VERIFIED"},out,indent=2)

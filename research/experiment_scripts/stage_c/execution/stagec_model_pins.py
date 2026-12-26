"""SL26-RP1-STAGEC-MODEL-PINS-V1: list the files of each pinned Stage C checkpoint from the public Hugging Face tree API
(metadata only, no weights). Root files only for gpt-oss-20b (original/ and metal/ excluded, as in 01_GENERATOR_FEASIBILITY).
Usage: stagec_model_pins.py <out.json>"""
import json, sys, urllib.request
MODELS = {
    "G010A": ("Qwen/Qwen3-4B", "1cfa9a7208912126459214e8b04321603b3df60c"),
    "G010B": ("Qwen/Qwen3-8B", "b968826d9c46dd6066d109eabc6255188de91218"),
    "G010C": ("Qwen/Qwen3-8B-FP8", "220b46e3b2180893580a4454f21f22d3ebb187d3"),
    "G010D": ("Qwen/Qwen3-14B-FP8", "9a283b4a5efbc09ce247e0ae5b02b744739e525a"),
    "G010E": ("openai/gpt-oss-20b", "6cee5e81ee83917806bbde320786a8fb61efebee"),
}
SKIP_DIRS = ("original/", "metal/")
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=60) as r:
        return json.loads(r.read())
out = {"version": "SL26-RP1-STAGEC-MODEL-PINS-V1", "models": {}}
for cfg, (mid, rev) in MODELS.items():
    tree = get(f"https://huggingface.co/api/models/{mid}/tree/{rev}?recursive=true")
    info = get(f"https://huggingface.co/api/models/{mid}/revision/{rev}")
    files = {}
    for t in tree:
        if t["type"] != "file" or t["path"].startswith(SKIP_DIRS) or t["path"] == ".gitattributes":
            continue
        lfs = t.get("lfs")
        files[t["path"]] = {"bytes": lfs["size"] if lfs else t["size"],
                            "sha256": lfs["oid"] if lfs else None, "git_blob_oid": None if lfs else t["oid"],
                            "verified_by": "LFS_SHA256" if lfs else "GIT_BLOB_OID"}
    assert info["sha"] == rev, (mid, info["sha"])
    out["models"][cfg] = {"model_id": mid, "revision": rev, "license": (info.get("cardData") or {}).get("license"),
                          "gated": info.get("gated"), "files": files,
                          "total_bytes": sum(f["bytes"] for f in files.values())}
    print(cfg, mid, len(files), round(out["models"][cfg]["total_bytes"] / 1e9, 2), "GB", "license", out["models"][cfg]["license"], "gated", info.get("gated"))
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), indent=1, sort_keys=True)
print("TOTAL", round(sum(m["total_bytes"] for m in out["models"].values()) / 1e9, 2), "GB")

"""V3 extensions. Reuse the pilot's sealed Store and token/precision probes."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stagec_gen_cpu as g

DEV = "936479caa252b0fa22d13857794e7633a0a4e1cc20c50bf968e74f25a29f7988"
RATE = 8*.042747710 + 64*.004858310 + 150*.11/730
RESERVE = .30
PREFIX = "research-runs/GCP_RESEARCH_RP1/STAGEC-FULL-CPU-V3-20261221/"
IMAGE = "asia-southeast1-docker.pkg.dev/scholarlens-dev/dockerhub-proxy/vllm/vllm-openai-cpu@sha256:b14c3a46a4b08852b32528643e070d57f3731cccb0fa33ef86d4f3b3f8ac36c4"


def guard(seconds, spent=0, cleanup_ok=True):
    if not cleanup_ok or min(seconds, spent) < 0:
        raise RuntimeError("cleanup or ledger")
    bound = spent + max(60, seconds)*RATE/3600 + RESERVE
    if not (bound <= 5.50 and bound + 1.159 <= 9.29):
        raise RuntimeError("budget")
    return bound


def check_inputs(data, digest=DEV, n=73):
    if g.sha_bytes(data) != digest:
        raise ValueError("input sha")
    rows = [json.loads(b) for b in data.splitlines()]
    if len(rows) != n or len({x["item_key"] for x in rows}) != n:
        raise ValueError("manifest count or duplicates")
    return rows


def extra(item, cfg, raw):
    return dict(input_sha256=g.sha_bytes(g.canon(item).encode()), context_sha256=item["context_sha256"],
                model_revision=cfg["revision"], tokenizer_revision=cfg["revision"], arm=cfg["config_id"],
                output_sha256=g.sha_bytes(raw.encode()), technical_error=None, checkpoint="sealed",
                retry_history=json.loads(os.getenv("PRIOR_FAILURES", "[]")))


def restore(store, directory, items, cfg, phase):
    # Source is an immutable, owner-downloaded GCS mirror in the verified restart bundle.
    found = set()
    for path in sorted(directory.glob("*.json")):
        try:
            row = json.loads(path.read_bytes())
            key = row["item_key"]
            if row != store.seal(row) or key not in items or path.stem != key:
                raise ValueError("seal")
            if row["run_fingerprint"] != store.fp or row["prompt_sha256"] != store.prompt_sha[key]:
                raise RuntimeError("configuration or prompt drift")
            if row["pass"] != phase or row["experiment"] != cfg["experiment"]:
                raise RuntimeError("foreign checkpoint")
            expected = extra(items[key], cfg, row["raw_text"])
            expected.pop("retry_history")
            if any(row.get(k) != v for k,v in expected.items()):
                raise ValueError("record hash")
        except (KeyError, TypeError, ValueError, AttributeError):
            store._bad(path, "invalid durable record")
            continue
        if key in found:
            raise RuntimeError("duplicate")
        found.add(key)
        if (store.dir / path.name).exists():
            if store.load_valid().get(key) != row:
                raise RuntimeError("conflict")
        else:
            store.write(row)
    return found


original = g.run_pass
original_upload = g.upload


def strict_upload(*args):
    result = original_upload(*args)
    if not isinstance(result, int):
        raise RuntimeError("create conflict")
    return result


def run_pass(llm, sp, cfg, store, items, prompts, hashes, tok, bucket, prefix, phase, uploads):
    by_id = {i["item_key"]:i for i in items}
    restart = Path("/work/bundle/restore") / cfg["config_id"] / phase / "items"
    restore(store, restart, by_id, cfg, phase)
    write = store.write

    def enriched(row):
        if time.time() >= float(os.environ["DEADLINE_EPOCH"]):
            raise TimeoutError("deadline")
        row.update(extra(by_id[row["item_key"]], cfg, row["raw_text"]))
        try:
            json.loads(row["answer_text"])
            row["json_parseable"] = True
        except ValueError:
            row["json_parseable"] = False
        return write(row)

    store.write = enriched
    rows, stats = original(llm, sp, cfg, store, items, prompts, hashes, tok, bucket, prefix, phase, uploads)
    if any(not isinstance(v, int) for v in uploads.values()):
        stats["status"] = "FAIL"
    stats["enqueued"] = stats["generated_this_attempt"]
    stats["cache_condition"] = "cold engine" if phase == "main" else "repeat after main, prefix reuse possible"
    return rows, stats


if __name__ == "__main__":
    g.VERSION = "V3-" + g.sha_file(Path(__file__)) + "-" + g.sha_file(Path(g.__file__))
    g.run_pass = run_pass
    g.upload = strict_upload
    cfg, _ = g.load_config()
    if os.environ["IMAGE_REF"] != IMAGE or cfg["inputs"]["items.jsonl"]["sha256"] != DEV:
        raise SystemExit("pin")
    if sys.argv[1] == "stage":
        sys.exit(g.main_stage())
    check_inputs((Path(os.environ["STAGEC_WORK"])/"inputs/items.jsonl").read_bytes())
    # Guest timeout covers both passes. Preserve one engine for the warm repeats.
    rc = g.main_run(["main", "repeat"])
    receipt = json.loads((Path(os.environ["RUN_DIR"])/f"run_receipt.{g.ATTEMPT}.json").read_bytes())
    ok = (rc == 0 and receipt["steps"]["eq2_token_counts"]["status"] == "PASS"
          and receipt["steps"].get("pass_repeat", {}).get("items") == 10
          and all(isinstance(x,int) for x in receipt["uploads"].values()))
    sys.exit(0 if ok else 1)

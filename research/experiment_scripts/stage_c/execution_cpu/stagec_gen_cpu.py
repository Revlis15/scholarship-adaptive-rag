"""SL26-RP1-STAGEC-GEN-CPU-V2: Stage C generation harness for the vLLM CPU backend (amendment V2-CPU).

Derived from the frozen SL26-RP1-STAGEC-GEN-V1 (execution/scripts/stagec_gen.py, unchanged). Research semantics are
identical: same pinned files and SHA-256 checks, same rendered chat (Qwen3 enable_thinking=False; gpt-oss
reasoning_effort=low), same SamplingParams (temperature 0, top_p 1, seed 20261209, max_tokens 512 / 2048), the same
greedy re-generation check, and only the final channel of gpt-oss is the answer. Environment-only differences:
  * weights are staged on the VM disk (STAGEC_WORK), not in an in-memory /tmp;
  * no gpu_memory_utilization; KV space and OpenMP binding come from VLLM_CPU_* environment variables;
  * per-item atomic checkpoints (write tmp, fsync, rename) with a run fingerprint; a restarted run validates them,
    quarantines anything invalid, and enqueues only missing items with unchanged SamplingParams;
  * every item record is uploaded as soon as it exists (ifGenerationMatch=0);
  * precision evidence (stored weight dtypes, in-memory parameter dtypes, linear/MoE method classes, activation and
    KV-cache dtype) is recorded, never inferred;
  * optional EQ-5 scoring pass: teacher-forced prompt_logprobs over prompt+output tokens (max_tokens=1), separate
    from generation so the generation parameters stay untouched.
Commands: stage | run [--passes main,repeat,eq5 | smoke]. Generation never sees Gold, claims, QREL or labels."""
import hashlib
import json
import os
import platform
import re
import shutil
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "SL26-RP1-STAGEC-GEN-CPU-V2.1"  # V2.1: probe moved to stagec_probe (pickling); "probe" pass
HARMONY_FINAL = re.compile(r"<\|channel\|>final<\|message\|>(.*?)(?:<\|return\|>|<\|end\|>|<\|call\|>|$)", re.S)
HARMONY_ANALYSIS = re.compile(r"<\|channel\|>analysis<\|message\|>(.*?)(?:<\|end\|>|<\|start\|>|$)", re.S)
ATTEMPT = f"{int(time.time())}-{os.getpid()}"


def log(**kw):
    print(json.dumps(kw, ensure_ascii=False, default=str), flush=True)


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for piece in iter(lambda: fh.read(16 * 1024 * 1024), b""):
            h.update(piece)
    return h.hexdigest()


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_config():
    raw = Path(os.environ["CONFIG_PATH"]).read_bytes()
    want = os.environ.get("CONFIG_SHA256")
    if not want or sha_bytes(raw) != want:
        raise SystemExit(f"config SHA-256 mismatch: {sha_bytes(raw)} != {want}")
    return json.loads(raw), sha_bytes(raw)


# ---------------------------------------------------------------- GCS (metadata token; Private Google Access)
def token():
    req = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                                 headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def download(bucket, obj, generation, dest, expect_sha):
    """Exact-generation media download streamed to disk; SHA-256 re-verified."""
    q = urllib.parse.urlencode({"alt": "media", "generation": str(generation)})
    url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{urllib.parse.quote(obj, safe='')}?{q}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    for attempt in range(3):
        try:
            h = hashlib.sha256()
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {token()}"}),
                                        timeout=300) as r, open(tmp, "wb") as fh:
                for piece in iter(lambda: r.read(16 * 1024 * 1024), b""):
                    h.update(piece)
                    fh.write(piece)
            os.replace(tmp, dest)
            return h.hexdigest() == expect_sha, h.hexdigest()
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(5)


def upload(bucket, obj, data: bytes, ctype="application/json"):
    """Create-only upload. Returns the generation, or 'EXISTS' when the object was already created (412)."""
    q = urllib.parse.urlencode({"uploadType": "media", "name": obj, "ifGenerationMatch": "0"})
    for attempt in range(3):
        try:
            req = urllib.request.Request(f"https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o?{q}", data=data,
                                         method="POST", headers={"Authorization": f"Bearer {token()}", "Content-Type": ctype})
            with urllib.request.urlopen(req, timeout=300) as r:
                return int(json.loads(r.read())["generation"])
        except urllib.error.HTTPError as e:
            if e.code == 412:
                return "EXISTS"
            if attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(3)


# ---------------------------------------------------------------- staging
def stage(cfg, work):
    """Download every pinned file to work/model and the inputs to work/inputs. A file already on disk is re-hashed and
    kept only if it matches; otherwise it is downloaded again. Any final mismatch fails the run before loading."""
    rec, ok, t = {}, True, time.time()
    for group, root in (("model_files", work / "model"), ("inputs", work / "inputs")):
        for name, p in sorted(cfg[group].items()):
            dest = root / name
            reused = dest.exists() and sha_file(dest) == p["sha256"]
            if reused:
                good, digest = True, p["sha256"]
            else:
                good, digest = download(cfg["bucket"], p["object"], p["generation"], dest, p["sha256"])
            rec[f"{group}/{name}"] = {"generation": p["generation"], "sha256": digest, "ok": good, "reused_local": reused}
            ok &= good
    return {"status": "PASS" if ok else "FAIL", "seconds": round(time.time() - t, 1), "files": rec,
            "model_bytes": sum((work / "model" / n).stat().st_size for n in cfg["model_files"])}


def safetensors_dtypes(model_dir):
    """Stored weight precision, read from the safetensors headers (no tensor data is loaded)."""
    counts, params = {}, {}
    for f in sorted(model_dir.glob("*.safetensors")):
        with open(f, "rb") as fh:
            n = struct.unpack("<Q", fh.read(8))[0]
            hdr = json.loads(fh.read(n))
        for k, v in hdr.items():
            if k == "__metadata__":
                continue
            counts[v["dtype"]] = counts.get(v["dtype"], 0) + 1
            numel = 1
            for d in v["shape"]:
                numel *= d
            params[v["dtype"]] = params.get(v["dtype"], 0) + numel
    return {"tensors_by_dtype": counts, "elements_by_dtype": params}


# ---------------------------------------------------------------- checkpoint store
class Store:
    """One JSON file per item per pass: RUN_DIR/<pass>/items/<item_key>.json, written atomically."""

    def __init__(self, run_dir, pass_name, fingerprint, expected_keys, prompt_sha):
        self.dir = Path(run_dir) / pass_name / "items"
        self.quarantine = Path(run_dir) / pass_name / "quarantine"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.fp, self.expected, self.prompt_sha = fingerprint, list(expected_keys), prompt_sha
        self.events = []

    @staticmethod
    def seal(row):
        body = {k: v for k, v in row.items() if k != "record_sha256"}
        return dict(body, record_sha256=sha_bytes(canon(body).encode("utf-8")))

    def _bad(self, path, reason):
        self.quarantine.mkdir(parents=True, exist_ok=True)
        target = self.quarantine / f"{path.name}.{ATTEMPT}"
        shutil.move(str(path), str(target))
        self.events.append({"quarantined": path.name, "reason": reason})

    def load_valid(self):
        """Validate existing records; return {item_key: row}. Partial (*.tmp), foreign, stale or corrupt files are
        quarantined, never deleted; a duplicate item_key is a hard error."""
        done = {}
        for p in sorted(self.dir.iterdir()):
            if p.suffix != ".json":
                self._bad(p, "partial_or_foreign_file")
                continue
            try:
                row = json.loads(p.read_text("utf-8"))
            except Exception:  # noqa: BLE001
                self._bad(p, "unparseable")
                continue
            key = row.get("item_key")
            if self.seal(row).get("record_sha256") != row.get("record_sha256"):
                self._bad(p, "record_sha256_mismatch")
            elif row.get("run_fingerprint") != self.fp:
                self._bad(p, "run_fingerprint_mismatch")
            elif key not in self.prompt_sha or p.name != f"{key}.json":
                self._bad(p, "unexpected_item_key")
            elif row.get("prompt_sha256") != self.prompt_sha[key]:
                self._bad(p, "prompt_sha256_mismatch")
            elif key in done:
                raise SystemExit(f"duplicate record for {key}")
            else:
                done[key] = row
        return done

    def write(self, row):
        row = self.seal(row)
        final = self.dir / f"{row['item_key']}.json"
        if final.exists():
            raise SystemExit(f"duplicate write for {row['item_key']}")
        tmp = self.dir / f".{row['item_key']}.{ATTEMPT}.tmp"
        data = (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, final)
        if os.name == "posix":  # make the rename itself durable
            dfd = os.open(self.dir, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        return row, data

    def assemble(self):
        rows = self.load_valid()
        missing = [k for k in self.expected if k not in rows]
        extra = sorted(set(rows) - set(self.expected))
        return [rows[k] for k in self.expected if k in rows], missing, extra


# ---------------------------------------------------------------- environment / precision evidence
class MemSampler(threading.Thread):
    """Host memory in use (MemTotal - MemAvailable), sampled every second; includes the engine-core process."""

    def __init__(self):
        super().__init__(daemon=True)
        self.peak_kib, self.stop = 0, False

    @staticmethod
    def used_kib():
        m = {}
        if not Path("/proc/meminfo").exists():
            return 0
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            m[k] = int(v.split()[0])
        return m["MemTotal"] - m["MemAvailable"]

    def run(self):
        while not self.stop:
            try:
                self.peak_kib = max(self.peak_kib, self.used_kib())
            except Exception:  # noqa: BLE001 - best effort
                pass
            time.sleep(1)


def env_record():
    rec = {"python": sys.version.split()[0], "platform": platform.platform(), "image_ref": os.environ.get("IMAGE_REF"),
           "attempt": ATTEMPT, "cpu_env": {k: v for k, v in os.environ.items() if k.startswith(("VLLM_CPU_", "OMP_", "KMP_"))}}
    try:
        info = Path("/proc/cpuinfo").read_text()
        rec["cpu_model"] = re.search(r"model name\s*:\s*(.*)", info).group(1)
        flags = set(re.search(r"flags\s*:\s*(.*)", info).group(1).split())
        rec["cpu_flags_relevant"] = sorted(f for f in flags if f.startswith(("avx512", "amx", "avx2", "fma")))
        rec["logical_cpus"] = info.count("processor\t:")
        rec["mem_total_kib"] = int(re.search(r"MemTotal:\s*(\d+)", Path("/proc/meminfo").read_text()).group(1))
    except Exception as e:  # noqa: BLE001
        rec["cpu_info_error"] = repr(e)
    import torch
    import vllm
    rec.update({"vllm": vllm.__version__, "torch": torch.__version__, "torch_cpu_capability":
                torch.backends.cpu.get_cpu_capability() if hasattr(torch.backends, "cpu") else None,
                "torch_threads": torch.get_num_threads(), "cuda_available": torch.cuda.is_available()})
    return rec


def precision_record(llm, cfg, model_dir):
    rec = {"weight_storage": safetensors_dtypes(model_dir)}
    try:
        cj = json.loads((model_dir / "config.json").read_text("utf-8"))
        rec["config_quantization"] = cj.get("quantization_config")
        rec["config_torch_dtype"] = cj.get("torch_dtype") or cj.get("dtype")
    except Exception as e:  # noqa: BLE001
        rec["config_error"] = repr(e)
    eng = llm.llm_engine
    mc = getattr(eng, "model_config", None) or eng.vllm_config.model_config
    cc = getattr(eng, "cache_config", None) or eng.vllm_config.cache_config
    rec.update({"activation_dtype": str(mc.dtype), "requested_dtype": cfg["engine"].get("dtype"),
                "quantization_method": getattr(mc, "quantization", None),
                "kv_cache_dtype_setting": str(getattr(cc, "cache_dtype", None)),
                "kv_cache_dtype_effective": str(mc.dtype) if str(getattr(cc, "cache_dtype", "auto")) == "auto"
                else str(getattr(cc, "cache_dtype", None)),
                "compute_accumulation": "not observable from vLLM; recorded as UNMEASURED"})
    try:
        from stagec_probe import probe_model  # importable in the worker via PYTHONPATH
        rec["loaded_model"] = llm.apply_model(probe_model)[0]
    except Exception as e:  # noqa: BLE001 - evidence is best effort, absence is recorded
        rec["loaded_model_error"] = repr(e)[-800:]
    return rec


# ---------------------------------------------------------------- generation
def split_harmony(raw):
    finals = HARMONY_FINAL.findall(raw)
    analysis = HARMONY_ANALYSIS.findall(raw)
    return (finals[-1].strip() if finals else None), "\n".join(a.strip() for a in analysis)


def fingerprint(cfg, cfg_sha, staging):
    """Everything that must be identical for an earlier record to be reused."""
    return sha_bytes(canon({"config_sha256": cfg_sha, "harness": VERSION,
                            "files": {k: v["sha256"] for k, v in staging["files"].items()},
                            "decoding": cfg["decoding"], "engine": cfg["engine"], "template_kwargs": cfg["template_kwargs"],
                            "image_ref": os.environ.get("IMAGE_REF")}).encode("utf-8"))


def run_pass(llm, sp_factory, cfg, store, items, prompts, prompt_sha, tok, bucket, out_prefix, pass_name, uploads):
    done = store.load_valid()
    resumed_from = len(done)
    todo = [i for i, it in enumerate(items) if it["item_key"] not in done]
    log(step=f"pass_{pass_name}", already_done=resumed_from, to_generate=len(todo), quarantined=store.events)
    t0 = time.time()
    produced = 0
    if todo:
        sp = sp_factory()
        req_ids = llm.enqueue([prompts[i] for i in todo], sp, use_tqdm=False)
        by_req = {}
        for n, r in enumerate(req_ids):  # enqueue returns internal ids "<external>-<8 random>"; outputs carry <external>
            by_req[str(r)] = todo[n]
            by_req[str(r).rsplit("-", 1)[0]] = todo[n]
        eng = llm.llm_engine
        while eng.has_unfinished_requests():
            for o in eng.step():
                if not getattr(o, "finished", False):
                    continue
                i = by_req[str(o.request_id)]
                it, c = items[i], o.outputs[0]
                raw = c.text
                m = getattr(o, "metrics", None)
                row = {"item_key": it["item_key"], "experiment": cfg["experiment"], "pass": pass_name,
                       "prompt_sha256": prompt_sha[it["item_key"]], "user_message_sha256": it["user_message_sha256"],
                       "prompt_tokens": len(o.prompt_token_ids), "prompt_token_ids": list(o.prompt_token_ids),
                       "output_tokens": len(c.token_ids),
                       "output_token_ids": list(c.token_ids), "finish_reason": c.finish_reason, "raw_text": raw,
                       "run_fingerprint": store.fp, "attempt": ATTEMPT, "resumed_run": resumed_from > 0,
                       "wall_finished_s": round(time.time() - t0, 3)}
                if m is not None:
                    row["timing"] = {k: getattr(m, k, None) for k in ("queued_ts", "scheduled_ts", "first_token_ts",
                                                                       "last_token_ts", "first_token_latency",
                                                                       "num_generation_tokens", "num_preemptions")}
                if cfg["family"] == "gpt-oss":
                    final, analysis = split_harmony(raw)
                    row.update({"answer_text": final if final is not None else "", "final_channel_found": final is not None,
                                "reasoning_text": analysis,
                                "reasoning_tokens": len(tok.encode(analysis, add_special_tokens=False)) if analysis else 0})
                else:
                    row["answer_text"] = raw
                row, data = store.write(row)
                produced += 1
                try:
                    uploads[f"{pass_name}/items/{row['item_key']}.json"] = upload(
                        bucket, f"{out_prefix}{pass_name}/items/{row['item_key']}.json", data)
                except Exception as e:  # noqa: BLE001 - the local checkpoint is the source of truth
                    uploads[f"{pass_name}/items/{row['item_key']}.json"] = f"FAILED {e!r}"[:200]
                log(step="item_done", pass_=pass_name, item=row["item_key"], out_tokens=row["output_tokens"],
                    t=row["wall_finished_s"])
    rows, missing, extra = store.assemble()
    seconds = round(time.time() - t0, 2)
    return rows, {"status": "PASS" if not missing and not extra else "FAIL", "resumed_with_existing": resumed_from,
                  "generated_this_attempt": produced, "missing": missing, "extra": extra, "seconds_this_attempt": seconds,
                  "quarantine_events": store.events, "items": len(rows),
                  "prompt_tokens": sum(r["prompt_tokens"] for r in rows), "output_tokens": sum(r["output_tokens"] for r in rows),
                  "finish_reasons": {k: sum(r["finish_reason"] == k for r in rows) for k in {r["finish_reason"] for r in rows}},
                  "output_tokens_per_second_this_attempt": round(sum(r["output_tokens"] for r in rows
                                                                     if r["attempt"] == ATTEMPT) / max(seconds, 1e-6), 2)}


def eq5_scores(llm, rows, n, sp_cls, tokens_prompt):
    """Teacher-forced log-probabilities of the generated tokens (EQ-5). max_tokens=1 so nothing new is generated."""
    out = []
    for r in rows[:n]:
        ids = r["prompt_token_ids"] + r["output_token_ids"]
        sp = sp_cls(temperature=0.0, top_p=1.0, max_tokens=1, prompt_logprobs=1, seed=20261209)
        o = llm.generate([tokens_prompt(prompt_token_ids=ids)], sp, use_tqdm=False)[0]  # TypedDict: keyword only
        plp = o.prompt_logprobs
        start = len(r["prompt_token_ids"])
        pos = []
        for j in range(start, len(ids)):
            d = dict(plp[j].items()) if plp[j] else {}
            act = d.get(ids[j])
            top = min(d.items(), key=lambda kv: kv[1].rank) if d else (None, None)
            pos.append([ids[j], None if act is None else float(act.logprob), top[0],
                        None if top[1] is None else float(top[1].logprob)])
        out.append({"item_key": r["item_key"], "prompt_len": start, "positions": pos})
    return out


def main_run(passes):
    t_start = time.time()
    cfg, cfg_sha = load_config()
    bucket, work, run_dir = cfg["bucket"], Path(os.environ["STAGEC_WORK"]), Path(os.environ["RUN_DIR"])
    out_prefix = cfg["output_prefix"]
    deadline = float(os.environ.get("DEADLINE_EPOCH", "0") or 0)
    report = {"version": VERSION, "experiment": cfg["experiment"], "config_id": cfg["config_id"], "mode": cfg["mode"],
              "config_sha256": cfg_sha, "passes_requested": passes, "attempt": ATTEMPT, "steps": {}}
    uploads = {}

    def finish(status):
        report["status"] = status
        report["wall_seconds"] = round(time.time() - t_start, 1)
        data = json.dumps(report, indent=1, ensure_ascii=False, sort_keys=True, default=str).encode()
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / f"run_receipt.{ATTEMPT}.json").write_bytes(data)
        try:
            uploads[f"run_receipt.{ATTEMPT}.json"] = upload(bucket, f"{out_prefix}receipts/run_receipt.{ATTEMPT}.json", data)
        except Exception as e:  # noqa: BLE001
            log(upload_error=repr(e))
        log(EXPERIMENT=cfg["experiment"], STATUS=status, wall_s=report["wall_seconds"], attempt=ATTEMPT)
        return 0 if status == "COMPLETED" else 1

    try:
        report["environment"] = env_record()
    except Exception as e:  # noqa: BLE001
        report["steps"]["environment"] = {"status": "FAIL", "error": repr(e)[:500]}
        return finish("STOPPED_ENVIRONMENT")

    staging = stage(cfg, work)  # files are normally already staged; this re-hashes them (EQ-1)
    report["steps"]["staging"] = staging
    if staging["status"] != "PASS":
        return finish("STOPPED_STAGING_DIGEST")
    model_dir = work / "model"
    tk = cfg.get("tokenizer_sha256", {})
    tk_bad = {n: s for n, s in tk.items() if not (model_dir / n).exists() or sha_file(model_dir / n) != s}
    report["steps"]["tokenizer_pins"] = {"status": "PASS" if not tk_bad else "FAIL", "checked": sorted(tk), "mismatch": tk_bad}
    if tk_bad:
        return finish("STOPPED_TOKENIZER_PIN")

    items = [json.loads(x) for x in (work / "inputs" / "items.jsonl").read_text("utf-8").splitlines() if x.strip()]
    bad = [it["item_key"] for it in items
           if sha_bytes(it["user"].encode("utf-8")) != it["user_message_sha256"]
           or sha_bytes(it["system"].encode("utf-8")) != cfg["system_sha256"]]
    report["steps"]["inputs"] = {"status": "PASS" if not bad and len(items) == cfg["expected_items"] else "FAIL",
                                 "items": len(items), "sha_mismatch": bad}
    if report["steps"]["inputs"]["status"] != "PASS":
        return finish("STOPPED_INPUT_CHECK")

    from vllm import LLM, SamplingParams
    try:
        from vllm.inputs import TokensPrompt
    except Exception:  # noqa: BLE001
        TokensPrompt = lambda prompt_token_ids: {"prompt_token_ids": prompt_token_ids}  # noqa: E731
    mem = MemSampler()
    mem.start()
    base_kib = MemSampler.used_kib()
    t = time.time()
    try:
        llm = LLM(model=str(model_dir), tokenizer=str(model_dir), **cfg["engine"])
    except Exception as e:  # noqa: BLE001 - incompatibility is a result, not a retry trigger
        mem.stop = True
        report["steps"]["model_load"] = {"status": "FAIL", "seconds": round(time.time() - t, 1), "error": repr(e)[-3000:],
                                         "host_mem_peak_gib": round(mem.peak_kib / 2**20, 2)}
        return finish("STOPPED_MODEL_LOAD")
    report["steps"]["model_load"] = {"status": "PASS", "seconds": round(time.time() - t, 1),
                                     "host_mem_before_gib": round(base_kib / 2**20, 2),
                                     "host_mem_after_load_gib": round(MemSampler.used_kib() / 2**20, 2)}
    report["precision"] = precision_record(llm, cfg, model_dir)
    log(step="model_load", seconds=report["steps"]["model_load"]["seconds"],
        activation=report["precision"].get("activation_dtype"),
        loaded=report["precision"].get("loaded_model", {}).get("param_tensors_by_dtype"))

    tok = llm.get_tokenizer()
    prompts, prompt_sha, tok_check = [], {}, []
    for it in items:
        msgs = [{"role": "system", "content": it["system"]}, {"role": "user", "content": it["user"]}]
        p = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, **cfg["template_kwargs"])
        prompts.append(p)
        prompt_sha[it["item_key"]] = sha_bytes(p.encode("utf-8"))
    fp = fingerprint(cfg, cfg_sha, staging)
    report["run_fingerprint"] = fp
    d = cfg["decoding"]

    def sp_factory():
        return SamplingParams(temperature=d["temperature"], top_p=d["top_p"], max_tokens=d["max_tokens"], seed=d["seed"],
                              skip_special_tokens=d["skip_special_tokens"])

    results = {}
    for pass_name in passes:
        if pass_name in ("eq5", "probe"):  # "probe": load + precision evidence only, no generation
            continue
        if deadline and pass_name != "main" and "main" in results:
            need = results["main"][1]["seconds_this_attempt"] * 1.2 + 60
            if time.time() + need > deadline:
                report["steps"][f"pass_{pass_name}"] = {"status": "SKIPPED_DEADLINE", "needed_s": need}
                continue
        sel = list(range(len(items)))
        if pass_name == "smoke":
            sel = [0]
        elif pass_name == "repeat":
            sel = list(range(min(cfg["repeat_first_n"], len(items))))
        s_items = [items[i] for i in sel]
        store = Store(run_dir, pass_name, fp, [it["item_key"] for it in s_items], {k["item_key"]: prompt_sha[k["item_key"]]
                                                                                    for k in s_items})
        rows, st = run_pass(llm, sp_factory, cfg, store, s_items, [prompts[i] for i in sel], prompt_sha, tok, bucket,
                            out_prefix, pass_name, uploads)
        results[pass_name] = (rows, st)
        report["steps"][f"pass_{pass_name}"] = st
        log(step=f"pass_{pass_name}_done", **{k: st[k] for k in ("status", "items", "seconds_this_attempt", "output_tokens")})
        if st["status"] != "PASS":
            mem.stop = True
            report["host_mem_peak_gib"] = round(mem.peak_kib / 2**20, 2)
            return finish(f"STOPPED_PASS_{pass_name.upper()}")

    # EQ-2: the engine's prompt token ids must equal the pinned tokenizer applied to the rendered prompt.
    first = results.get("main") or results.get("smoke")
    if not first and "eq5" in passes:
        # EQ-5 on records of an earlier attempt (e.g. a harness-version change): each record must keep its own
        # record_sha256 and the prompt_sha256 of the prompt rendered now; the run fingerprint is not required here.
        src, rejected = [], []
        for p in sorted((run_dir / "main" / "items").glob("*.json")):
            row = json.loads(p.read_text("utf-8"))
            if (Store.seal(row)["record_sha256"] == row.get("record_sha256")
                    and row.get("prompt_sha256") == prompt_sha.get(row.get("item_key"))):
                src.append(row)
            else:
                rejected.append(p.name)
        order = {it["item_key"]: n for n, it in enumerate(items)}
        src.sort(key=lambda r: order[r["item_key"]])
        report["steps"]["eq5_source"] = {"records": len(src), "rejected": rejected,
                                         "harness_of_records": sorted({r.get("run_fingerprint", "")[:12] for r in src})}
        first = (src, None) if src else None
    if first:
        mism = []
        for r in first[0]:
            i = next(n for n, it in enumerate(items) if it["item_key"] == r["item_key"])
            ids = tok.encode(prompts[i], add_special_tokens=False)
            if list(ids) != r["prompt_token_ids"]:
                mism.append(r["item_key"])
        report["steps"]["eq2_token_counts"] = {"status": "PASS" if not mism else "FAIL", "mismatch": mism,
                                               "per_item": {r["item_key"]: r["prompt_tokens"] for r in first[0]}}

    if "main" in results and "repeat" in results:
        main_rows = {r["item_key"]: r for r in results["main"][0]}
        same = {r["item_key"]: r["raw_text"] == main_rows[r["item_key"]]["raw_text"] for r in results["repeat"][0]}
        resumed_keys = sorted(k for k, r in main_rows.items() if r["resumed_run"])
        report["steps"]["greedy_repeat"] = {"n": len(same), "identical": sum(same.values()),
                                            "rate": sum(same.values()) / max(1, len(same)),
                                            "differing_items": sorted(k for k, v in same.items() if not v),
                                            "main_items_from_resumed_attempt": resumed_keys,
                                            "identical_among_resumed": sum(same.get(k, False) for k in resumed_keys),
                                            "note": "<100% is a batch-nondeterminism limitation, never a rerun reason"}

    if "eq5" in passes and first:
        n = int(cfg.get("eq5_items", 9))
        if deadline and time.time() + 300 > deadline:
            report["steps"]["eq5_vllm"] = {"status": "SKIPPED_DEADLINE"}
        else:
            t = time.time()
            try:
                sc = eq5_scores(llm, first[0], n, SamplingParams, TokensPrompt)
                data = "".join(json.dumps(x) + "\n" for x in sc).encode()
                (run_dir / "eq5_vllm.jsonl").write_bytes(data)
                uploads["eq5_vllm.jsonl"] = upload(bucket, f"{out_prefix}eq5/eq5_vllm.{ATTEMPT}.jsonl", data)
                report["steps"]["eq5_vllm"] = {"status": "PASS", "items": len(sc), "seconds": round(time.time() - t, 1),
                                               "sha256": sha_bytes(data)}
            except Exception as e:  # noqa: BLE001
                report["steps"]["eq5_vllm"] = {"status": "FAIL", "error": repr(e)[-1500:]}

    mem.stop = True
    report["host_mem_peak_gib"] = round(mem.peak_kib / 2**20, 2)
    files = {}
    for pass_name, (rows, _) in results.items():
        files[f"{pass_name}/generations.jsonl"] = "".join(
            json.dumps({k: v for k, v in r.items() if k != "prompt_token_ids"}, ensure_ascii=False, sort_keys=True) + "\n"
            for r in rows).encode("utf-8")
    files["rendered_prompts.jsonl"] = "".join(json.dumps({"item_key": it["item_key"], "prompt": p}, ensure_ascii=False) + "\n"
                                              for it, p in zip(items, prompts)).encode("utf-8")
    for name, data in files.items():
        (run_dir / "final").mkdir(parents=True, exist_ok=True)
        (run_dir / "final" / name.replace("/", "__")).write_bytes(data)
        try:
            uploads[name] = upload(bucket, f"{out_prefix}final/{ATTEMPT}/{name}", data)
        except Exception as e:  # noqa: BLE001
            uploads[name] = f"FAILED {e!r}"[:200]
    report["outputs"] = {n: {"sha256": sha_bytes(b), "bytes": len(b)} for n, b in files.items()}
    report["uploads"] = uploads
    return finish("COMPLETED")


def main_stage():
    cfg, _ = load_config()
    st = stage(cfg, Path(os.environ["STAGEC_WORK"]))
    log(step="stage", **{k: st[k] for k in ("status", "seconds", "model_bytes")})
    run_dir = Path(os.environ["RUN_DIR"])
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / f"staging.{ATTEMPT}.json").write_text(json.dumps(st, indent=1, sort_keys=True), "utf-8")
    return 0 if st["status"] == "PASS" else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "stage":
        sys.exit(main_stage())
    passes = sys.argv[3].split(",") if len(sys.argv) > 3 and sys.argv[2] == "--passes" else ["main", "repeat", "eq5"]
    sys.exit(main_run(passes))

"""SA-06 / TB-04-06: research measurement contract SL26-MEASURE-V1 (Stage B). Historical Stage A timers are not changed.

Per query (milliseconds, ``time.perf_counter``; all sequential, one query at a time, warm model, untimed warm-ups):
  policy_pre    freshness gate + approval policy before the query
  preprocess    query prefix/normalisation (string work before the tokenizer)
  encode        model.embed_query (tokenize + forward + pool + normalise)
  dense         pgvector exact scan (SQL round trip)
  lexical       BM25 (PgIndexSearch.search_lexical: in-memory scoring after a cached build)
  fusion        RRF over the legs
  rerank        reranker forward over top-N (Stage B; None when absent)
  authorize     reader.authorize over the union of hits (SQL)
  policy_post   approval policy after the query, before the row is written
  total         first to last of the above (end-to-end retrieval inside the runtime; excludes the row write)
``search_legs`` = dense + lexical + fusion is reported for continuity; it is NOT the Stage A "sql" timer, which covered
dense + lexical + fusion but not authorization.

Each run also records the host profile (CPU model and ISA flags, torch build/backends/threads), the database state (fresh or
restored, ANALYZE status per table) and the warm-up count. Latency is a descriptive endpoint unless the comparison is
paired on the same host in one execution with a randomised treatment order and repeated passes (doc 06 §4).
"""

from __future__ import annotations

import os
import platform
from contextlib import contextmanager
from time import perf_counter

CONTRACT = "SL26-MEASURE-V1"
STAGES = ("policy_pre", "preprocess", "encode", "dense", "lexical", "fusion", "rerank", "authorize", "policy_post")
ISA_FLAGS = ("sse4_2", "avx", "avx2", "fma", "avx512f", "avx512bw", "avx512vl", "avx512_vnni", "avx512_bf16", "avx_vnni",
             "amx_tile", "amx_bf16", "amx_int8")


class QueryClock:
    """Records named stage spans for one query; a stage that does not run stays None."""

    def __init__(self) -> None:
        self.ms: dict[str, float | None] = dict.fromkeys(STAGES)
        self._t0: float | None = None
        self._t1: float | None = None

    @contextmanager
    def stage(self, name: str):
        if name not in self.ms:
            raise KeyError(name)
        start = perf_counter()
        if self._t0 is None:
            self._t0 = start
        try:
            yield
        finally:
            end = perf_counter()
            self.ms[name] = (self.ms[name] or 0.0) + (end - start) * 1000
            self._t1 = end

    def record(self) -> dict:
        out = dict(self.ms)
        legs = [out[k] for k in ("dense", "lexical", "fusion") if out[k] is not None]
        out["search_legs"] = sum(legs) if legs else None
        out["total"] = None if self._t0 is None else (self._t1 - self._t0) * 1000
        out["contract"] = CONTRACT
        return out


def cpu_profile(cpuinfo: str | None = None) -> dict:
    """CPU model and ISA flags from /proc/cpuinfo (Linux). On other systems only platform data."""
    text = cpuinfo
    if text is None:
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                text = f.read()
        except OSError:
            text = ""
    model, flags, logical = None, set(), 0
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key = key.strip()
        if key == "processor":
            logical += 1
        elif key == "model name" and model is None:
            model = value.strip()
        elif key == "flags" and not flags:
            flags = set(value.split())
    return {"cpu_model": model or platform.processor() or None, "logical_cpus": logical or os.cpu_count(),
            "isa_flags": {f: (f in flags) for f in ISA_FLAGS} if flags else None, "machine": platform.machine()}


def torch_profile() -> dict:
    try:
        import torch
    except ImportError:
        return {"torch": None}
    out = {"torch": torch.__version__, "threads": torch.get_num_threads(), "interop_threads": torch.get_num_interop_threads(),
           "mkldnn_available": bool(torch.backends.mkldnn.is_available()),
           "mkl_available": bool(getattr(torch.backends, "mkl", None) and torch.backends.mkl.is_available()),
           "cpu_capability": None, "omp_num_threads": os.environ.get("OMP_NUM_THREADS"),
           "mkl_num_threads": os.environ.get("MKL_NUM_THREADS")}
    try:
        out["cpu_capability"] = torch.backends.cpu.get_cpu_capability()
    except AttributeError:
        pass
    try:
        out["parallel_info"] = torch.__config__.parallel_info().splitlines()[:12]
    except Exception:  # noqa: BLE001
        out["parallel_info"] = None
    return out


TABLES = ("chunks", "chunk_embeddings", "index_members", "documents", "chunk_sets")


def db_state(conn, *, origin: str) -> dict:
    """origin: 'fresh' (built in this execution) or 'restored' (pg_restore of a checkpoint). ANALYZE status per table."""
    rows = conn.execute(
        "SELECT relname, n_live_tup, last_analyze, last_autoanalyze FROM pg_stat_user_tables"
        " WHERE schemaname = 'rag' AND relname = ANY(%s)", (list(TABLES),)).fetchall()
    tables = {r[0]: {"live_rows": r[1], "analyzed": bool(r[2] or r[3])} for r in rows}
    return {"origin": origin, "tables": tables, "all_analyzed": bool(tables) and all(t["analyzed"] for t in tables.values())}


def host_profile() -> dict:
    return {"contract": CONTRACT, **cpu_profile(), **torch_profile(), "python": platform.python_version(),
            "kernel": platform.release()}

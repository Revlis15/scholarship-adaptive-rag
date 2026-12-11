#!/usr/bin/env python3
"""TB-04 (SA-06): focused local comparison of planner state on a temporary clone of the local E000 database volume.

Runs as root in research-cpu-v1:stagea-b2-r2 (PostgreSQL 17.12, pgvector 0.8.7), network none, with the CLONE volume at
/tb04 (the original volume is never mounted). PostgreSQL starts on the clone with a temporary trust-on-socket hba file
passed on the command line (no file in the clone is edited) and autovacuum off. Three states of the same data:
  A  clone_as_is            the database as persisted in the clone (statistics as left by the original run)
  B  restored_no_analyze    pg_dump/pg_restore of A into a new database, no ANALYZE
  C  restored_analyzed      a second restore, then ANALYZE
Probe vectors are 10 stored chunk embeddings (sorted chunk IDs), never Dev queries. The dense query is the harness SQL
(PgIndexSearch.search_dense) with index and bitmap scans disabled as in Stage A. Interleaved timing: 5 rounds, seeded
random order of (state, probe). EXPLAIN (ANALYZE, BUFFERS) for 3 probes per state. No causal claim is made here.
"""
from __future__ import annotations

import json
import random
import statistics
import subprocess
import time
from pathlib import Path

import psycopg

OUT = Path("/out")
SOCK = "/tmp"
HBA = "/tmp/tb04_hba.conf"


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def start():
    Path(HBA).write_text("local all all trust\n")
    subprocess.run(["chown", "postgres", HBA], check=True)
    sh(["gosu", "postgres", "pg_ctl", "-D", "/tb04", "-w", "-l", "/tmp/pg.log", "-o",
        f"-c hba_file={HBA} -c listen_addresses='' -c unix_socket_directories={SOCK} -c autovacuum=off", "start"])


def conn(db):
    return psycopg.connect(f"host={SOCK} user=postgres dbname={db}", autocommit=True)


def main():
    start()
    with conn("postgres") as c:
        dbs = [r[0] for r in c.execute("SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'")]
    src = None
    for db in dbs:
        with conn(db) as c:
            if c.execute("SELECT to_regclass('rag.chunk_embeddings')").fetchone()[0]:
                src = db
    assert src, "no rag database in the clone"
    with conn(src) as c:
        all_indexes = [r[0] for r in c.execute("SELECT DISTINCT index_id FROM rag.index_members ORDER BY 1")]
        e000 = [i for i in all_indexes if "e000" in i.lower()]
        assert e000, all_indexes
        index_id = e000[0]
        model_key = c.execute("SELECT DISTINCT e.model_key FROM rag.chunk_embeddings e JOIN rag.chunks ch USING (chunk_id) "
                              "JOIN rag.index_members m ON m.chunk_set_id = ch.chunk_set_id WHERE m.index_id = %s", (index_id,)).fetchall()
        all_model_keys = [r[0] for r in model_key]
        import sys
        sys.path.insert(0, "/app/src")
        from sarag.storage.postgres import PgIndexSearch
        s = PgIndexSearch(c, index_id)  # the model and dimension bound to the index, as the harness uses them
        model_key = s._model  # noqa: SLF001
        assert model_key in all_model_keys, all_model_keys
        dim = c.execute("SELECT vector_dims(embedding::vector) FROM rag.chunk_embeddings LIMIT 1").fetchone()[0]
        probes = c.execute("SELECT e.chunk_id, e.embedding::vector::text FROM rag.chunk_embeddings e JOIN rag.chunks ch USING (chunk_id) "
                           "JOIN rag.index_members m ON m.chunk_set_id = ch.chunk_set_id WHERE m.index_id = %s AND e.model_key = %s "
                           "ORDER BY e.chunk_id LIMIT 10", (index_id, model_key)).fetchall()
        pre_stats = {r[0]: {"last_analyze": str(r[1]), "last_autoanalyze": str(r[2]), "n_live": r[3]} for r in c.execute(
            "SELECT relname, last_analyze, last_autoanalyze, n_live_tup FROM pg_stat_user_tables WHERE schemaname='rag' ORDER BY 1")}
    dump = "/tmp/tb04.dump"
    sh(["gosu", "postgres", "pg_dump", "-h", SOCK, "-Fc", "-f", dump, src])
    for db in ("tb04_restored_no_analyze", "tb04_restored_analyzed"):
        with conn("postgres") as c:
            c.execute(f'CREATE DATABASE "{db}" TEMPLATE template0')
        subprocess.run(["gosu", "postgres", "pg_restore", "-h", SOCK, "-d", db, dump], capture_output=True)
    with conn("tb04_restored_analyzed") as c:
        c.execute("ANALYZE")
    states = {"A_clone_as_is": src, "B_restored_no_analyze": "tb04_restored_no_analyze", "C_restored_analyzed": "tb04_restored_analyzed"}
    q = (f"SELECT c.chunk_id, 1 - (e.embedding::vector({dim}) <=> %s::vector({dim})) AS score"
         f" FROM rag.chunk_embeddings e JOIN rag.chunks c USING (chunk_id)"
         f" JOIN rag.index_members m ON m.chunk_set_id = c.chunk_set_id AND m.index_id = %s"
         f" JOIN rag.documents d ON d.document_id = c.document_id AND d.admission = 'ADMITTED'"
         f" WHERE e.model_key = %s ORDER BY e.embedding::vector({dim}) <=> %s::vector({dim}), c.chunk_id LIMIT 50")
    cons = {s: conn(db) for s, db in states.items()}
    for c in cons.values():
        c.execute("SET enable_indexscan = off")
        c.execute("SET enable_bitmapscan = off")
        c.execute("SET max_parallel_workers_per_gather = 0")
    res = {"schema": "sl26-tb04-v1", "source_database": "E000 local official (clone)", "indexes_in_clone": all_indexes, "model_keys_in_index": all_model_keys, "index_id": index_id, "model_key": model_key,
           "dim": dim, "probes": [p[0] for p in probes], "probe_kind": "stored chunk embeddings (no Dev query)",
           "source_stats_before": pre_stats, "states": {}}
    # statistics state and plans
    for s, c in cons.items():
        st = {r[0]: {"reltuples": r[1], "relpages": r[2]} for r in c.execute(
            "SELECT relname, reltuples, relpages FROM pg_class WHERE relnamespace='rag'::regnamespace AND relkind='r' ORDER BY 1")}
        nstats = c.execute("SELECT count(*) FROM pg_stats WHERE schemaname='rag'").fetchone()[0]
        plans = []
        for pid, vec in probes[:3]:
            plan = c.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + q, (vec, index_id, model_key, vec)).fetchone()[0][0]
            plans.append({"probe": pid, "signature": signature(plan["Plan"]), "execution_ms": plan["Execution Time"],
                          "planning_ms": plan["Planning Time"], "plan": plan["Plan"]})
        res["states"][s] = {"pg_class": st, "pg_stats_rows": nstats, "plans": plans}
    # interleaved latency + result equivalence
    rng = random.Random(20261211)
    lat = {s: [] for s in states}
    tops = {s: {} for s in states}
    for rnd in range(5):
        order = [(s, i) for s in states for i in range(len(probes))]
        rng.shuffle(order)
        for s, i in order:
            pid, vec = probes[i]
            t0 = time.perf_counter()
            rows = cons[s].execute(q, (vec, index_id, model_key, vec)).fetchall()
            lat[s].append((time.perf_counter() - t0) * 1000)
            if rnd == 0:
                tops[s][pid] = [(r[0], round(float(r[1]), 7)) for r in rows]
    for s in states:
        v = sorted(lat[s])
        res["states"][s]["latency_ms"] = {"n": len(v), "median": statistics.median(v), "p95": v[int(0.95 * (len(v) - 1))],
                                          "min": v[0], "max": v[-1]}
    base = tops["A_clone_as_is"]
    res["result_equivalence"] = {s: {"identical_ids_and_scores": all(tops[s][p] == base[p] for p in base),
                                     "identical_ids": all([x[0] for x in tops[s][p]] == [x[0] for x in base[p]] for p in base)}
                                 for s in states}
    sigs = {s: sorted({p["signature"] for p in res["states"][s]["plans"]}) for s in states}
    res["plan_signatures"] = sigs
    res["plans_differ"] = len({tuple(v) for v in sigs.values()}) > 1
    for c in cons.values():
        c.close()
    sh(["gosu", "postgres", "pg_ctl", "-D", "/tb04", "-m", "fast", "stop"])
    (OUT / "tb04_results.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=str))
    print(json.dumps({"plans_differ": res["plans_differ"], "signatures": sigs, "equivalence": res["result_equivalence"],
                      "median_ms": {s: round(res["states"][s]["latency_ms"]["median"], 3) for s in states}}))


def signature(node) -> str:
    kids = node.get("Plans") or []
    label = node["Node Type"] + (f"[{node['Join Type']}]" if node.get("Join Type") else "")
    return label + ("(" + ",".join(signature(k) for k in kids) + ")" if kids else "")


if __name__ == "__main__":
    main()

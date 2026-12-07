"""OPS-01 / B2: restore rehearsal of the EXACT GCP SQL export (not a rehearsal dump).

    python -I ops01_b2_export_restore.py <export.sql> <object_meta.json> <pre_dbcheck.json> <out.json>

1. Recomputes size, MD5 (base64, as GCS reports it) and SHA-256 of the downloaded file and
   refuses to go on unless object, generation, size and MD5 equal the expected export.
2. Starts a throwaway local PostgreSQL 17 + pgvector container (no published port, random
   superuser password that never leaves the process), creates the roles the dump references
   (NOLOGIN, Cloud SQL topology: cloudsqlsuperuser owns the database) and imports the file with
   psql -v ON_ERROR_STOP=1 into a new database.
3. Compares, per table, the rows restored with the COPY rows in the file; the schema objects
   restored with the statements in the file; and the migration ledgers, index, members, runs and
   open reservations with the read-only GCP check taken after the export and before migration
   0002 (ops01_gcp_f6_pre_dbcheck.json).
4. Removes the container and its volume. No data row, DSN or password is printed or stored.
"""

import base64
import hashlib
import json
import re
import secrets
import subprocess
import sys
import time

EXPECTED = {
    "bucket": "scholarlens-dev-799956999127-artifacts",
    "name": "backups/sql/scholarlens_synth-pre-ops01-20261207.sql",
    "generation": "1796655616724172",
    "size": 115775,
    "md5_hash": "r/t8GNzypIvrPbm6cAiM5A==",
}
IMAGE = "pgvector/pgvector:pg17"
CONTAINER = "sl-b2-export-restore"
DB = "scholarlens_synth_restore"
# Roles: every name the file references (OWNER TO, GRANT ... TO, REVOKE ... FROM, FOR ROLE).
ROLE_PATTERNS = (
    r"OWNER TO (\"?[\w-]+\"?)",
    r"\bTO (\"?[\w-]+\"?);",
    r"\bFROM (\"?[\w-]+\"?);",
    r"FOR ROLE (\"?[\w-]+\"?) ",
)


def sh(*args, check=True, **kw):
    p = subprocess.run(list(args), capture_output=True, text=True, encoding="utf-8", **kw)
    if check and p.returncode:
        raise SystemExit(f"command failed ({p.returncode}): {args[:4]}")
    return p


def psql(sql, db=DB):
    p = sh(
        "docker",
        "exec",
        CONTAINER,
        "psql",
        "-X",
        "-At",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "postgres",
        "-d",
        db,
        "-c",
        sql,
    )
    return [line.split("|") for line in p.stdout.splitlines() if line]


def file_structure(path):
    counts, table, roles = {}, None, set()
    stmts = {"tables": 0, "indexes": 0, "triggers": 0, "constraints": 0}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if table is not None:
                if line == "\\.\n":
                    table = None
                else:
                    counts[table] += 1
                continue
            for pat in ROLE_PATTERNS:
                roles.update(r.strip('"') for r in re.findall(pat, line))
            m = re.match(r"COPY ([\w.\"]+) \(", line)
            if m:
                table = m.group(1).replace('"', "")
                counts[table] = 0
            elif line.startswith("CREATE TABLE "):
                stmts["tables"] += 1
            elif re.match(r"CREATE (UNIQUE )?INDEX ", line):
                stmts["indexes"] += 1
            elif re.match(r"CREATE (CONSTRAINT )?TRIGGER ", line):
                stmts["triggers"] += 1
            elif re.match(r"\s+(ADD )?CONSTRAINT ", line):  # ALTER ... ADD and inline in CREATE
                stmts["constraints"] += 1
    return counts, stmts, sorted(roles - {"postgres", "PUBLIC", "stdin"})


def main(dump, meta_path, pre_path, out_path):
    raw = open(dump, "rb").read()
    meta = json.load(open(meta_path, encoding="utf-8-sig"))
    local = {
        "size": len(raw),
        "md5_b64": base64.b64encode(hashlib.md5(raw).digest()).decode(),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    identity_ok = (
        all(str(meta[k]) == str(v) for k, v in EXPECTED.items())
        and local["size"] == EXPECTED["size"]
        and local["md5_b64"] == EXPECTED["md5_hash"]
    )
    out = {
        "expected": EXPECTED,
        "gcs_object": meta,
        "local_file": local,
        "identity_ok": identity_ok,
    }
    if not identity_ok:
        json.dump(out, open(out_path, "w", encoding="utf-8"), indent=1)
        raise SystemExit("the downloaded file is not the expected export: stop")

    file_rows, file_stmts, roles = file_structure(dump)
    out["roles_created_nologin"] = roles
    sh("docker", "rm", "-f", "-v", CONTAINER, check=False)
    sh(
        "docker",
        "run",
        "-d",
        "--name",
        CONTAINER,
        "--memory=512m",
        "-e",
        f"POSTGRES_PASSWORD={secrets.token_urlsafe(24)}",
        IMAGE,
    )
    try:
        for _ in range(60):
            if (
                sh(
                    "docker",
                    "exec",
                    CONTAINER,
                    "pg_isready",
                    "-U",
                    "postgres",
                    "-d",
                    "postgres",
                    check=False,
                ).returncode
                == 0
            ):
                break
            time.sleep(1)
        time.sleep(2)  # the entrypoint restarts the server once after initdb
        for _ in range(30):
            if (
                sh(
                    "docker",
                    "exec",
                    CONTAINER,
                    "pg_isready",
                    "-U",
                    "postgres",
                    "-d",
                    "postgres",
                    check=False,
                ).returncode
                == 0
            ):
                break
            time.sleep(1)
        out["server_version"] = psql("SHOW server_version", "postgres")[0][0]
        for r in roles:
            psql(f"CREATE ROLE {r} NOLOGIN", "postgres")
        psql(
            f'CREATE DATABASE "{DB}" OWNER cloudsqlsuperuser ENCODING UTF8 TEMPLATE template0',
            "postgres",
        )
        sh("docker", "cp", dump, f"{CONTAINER}:/tmp/export.sql")
        t0 = time.time()
        imp = sh(
            "docker",
            "exec",
            CONTAINER,
            "psql",
            "-X",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            DB,
            "-f",
            "/tmp/export.sql",
            check=False,
        )
        err_lines = [ln for ln in imp.stderr.splitlines() if ln.strip()]
        out["import"] = {
            "command": "psql -X -q -v ON_ERROR_STOP=1 -U postgres -d <new db> -f <export.sql>",
            "exit_code": imp.returncode,
            "stderr_lines": len(err_lines),
            "error_lines": sum(1 for ln in err_lines if "ERROR" in ln),
            # message kinds only (text before the first colon after the level), never row data
            "stderr_kinds": sorted(
                {re.sub(r":.*", "", ln.split(":  ", 1)[-1])[:60] for ln in err_lines}
            ),
            "seconds": round(time.time() - t0, 1),
        }

        restored = {}
        for t in file_rows:
            schema, name = t.split(".")
            restored[t] = int(psql(f'SELECT count(*) FROM "{schema}"."{name}"')[0][0])
        listed = {
            f"{s}.{n}"
            for s, n in psql(
                "SELECT schemaname, tablename FROM pg_tables WHERE schemaname IN ('public','rag')"
            )
        }
        out["row_counts"] = [
            {
                "table": t,
                "copy_rows_in_export": file_rows[t],
                "rows_restored": restored[t],
                "match": file_rows[t] == restored[t],
            }
            for t in sorted(file_rows)
        ]
        out["tables_without_copy_block"] = sorted(listed - set(file_rows))
        db_objs = {
            "tables": int(
                psql("SELECT count(*) FROM pg_tables WHERE schemaname IN ('public','rag')")[0][0]
            ),
            "indexes": int(
                psql(
                    "SELECT count(*) FROM pg_indexes i WHERE schemaname IN ('public','rag') AND NOT EXISTS"
                    " (SELECT 1 FROM pg_constraint c WHERE c.conname = i.indexname"
                    " AND c.contype IN ('p','u','x'))"
                )[0][0]
            ),
            "triggers": int(psql("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal")[0][0]),
            "constraints": int(
                psql(
                    "SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace"
                    " WHERE n.nspname IN ('public','rag') AND contype IN ('p','u','f','c','x')"
                    " AND conislocal AND NOT (contype = 'c' AND conname LIKE '%not_null%')"
                )[0][0]
            ),
        }
        out["schema_objects"] = {"statements_in_export": file_stmts, "restored": db_objs}
        out["extensions"] = sorted(r[0] for r in psql("SELECT extname FROM pg_extension"))

        state = {
            "web_schema_migrations": psql(
                "SELECT name, sha256 FROM public.web_schema_migrations ORDER BY 1"
            ),
            "rag_schema_migrations": psql(
                "SELECT name, sha256 FROM public.rag_schema_migrations ORDER BY 1"
            ),
            "indexes": psql("SELECT index_id, corpus_label FROM rag.indexes ORDER BY created_at"),
            "members": dict(psql("SELECT index_id, count(*) FROM rag.index_members GROUP BY 1")),
            "runs": psql(
                "SELECT index_id, status, count(*) FROM rag.ingestion_runs GROUP BY 1, 2 ORDER BY 1, 2"
            ),
            "reservations_open": int(
                psql("SELECT count(*) FROM public.chat_reservations WHERE status='RESERVED'")[0][0]
            ),
        }
        text = open(pre_path, encoding="utf-8").read()
        pre_all, _ = json.JSONDecoder().raw_decode(text[text.index("[\n") :])
        pre = next(
            e["jsonPayload"] for e in pre_all if e["jsonPayload"].get("db") == "scholarlens_synth"
        )
        expected_state = {
            "web_schema_migrations": pre["web_schema_migrations"],
            "rag_schema_migrations": pre["rag_schema_migrations"],
            "indexes": [[i["index_id"], i["corpus_label"]] for i in pre["indexes"]],
            "members": {k: str(v) for k, v in pre["members"].items()},
            "runs": [[a, b, str(c)] for a, b, c in pre["runs"]],
            "reservations_open": pre["reservations_open"],
        }
        out["state_vs_gcp_pre_migration_check"] = [
            {
                "item": k,
                "restored": state[k],
                "gcp_pre_check": expected_state[k],
                "match": state[k] == expected_state[k],
            }
            for k in state
        ]
        out["verdict"] = {
            "import_clean": imp.returncode == 0 and out["import"]["error_lines"] == 0,
            "all_row_counts_match": all(r["match"] for r in out["row_counts"]),
            "no_table_without_copy_block": not out["tables_without_copy_block"],
            "schema_objects_match": file_stmts == db_objs,
            "state_matches_pre_migration_check": all(
                r["match"] for r in out["state_vs_gcp_pre_migration_check"]
            ),
        }
    finally:
        sh("docker", "rm", "-f", "-v", CONTAINER, check=False)
        out["container_removed"] = (
            sh("docker", "ps", "-a", "-q", "--filter", f"name={CONTAINER}").stdout.strip() == ""
        )
    json.dump(out, open(out_path, "w", encoding="utf-8", newline="\n"), indent=1)
    print(json.dumps(out["verdict"]))


if __name__ == "__main__":
    main(*sys.argv[1:5])

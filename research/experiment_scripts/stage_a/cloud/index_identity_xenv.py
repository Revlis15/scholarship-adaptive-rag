"""Cross-environment index identity (Tolerance B1 V2, owner-approved 2026-12-09 before the official E000@GCP run).

Reads one sealed index from either a docker volume holding a PostgreSQL data directory (--volume, opened in a throwaway
container; never modified) or an E000 checkpoint directory (--checkpoint: roles.sql + db.dump restored into a throwaway
container). Reports:

  * the ORIGINAL rag.content_digest / rag.member_digest, both as stored at seal time and recomputed now (self-verification
    per index; database functions and migrations are untouched);
  * comparison_digest (content_digest_xenv_v1): exactly the rows of rag.content_digest (migration 0003) with the single
    embedding-dependent term md5(e.embedding::text) replaced by an embedding-presence marker 'E<dims>'. Chunk ids,
    document ids, ordinals, chunk text, locators, source locators, document sha/title/url are kept unchanged;
  * supplementary exact digests: document metadata (mime, admission, metadata jsonb), chunk sets (parser, chunking
    hash, strategy, counts, edition), chunk text_sha256 + section_path;
  * optional vector export (--vectors-out) in the evaluator's chunk_vectors.jsonl format.

Excluded as environment-dependent (storage locations and wall-clock/run identities, not content): documents.raw_uri,
chunk_sets.curated_uri, created_at/updated_at/sealed_at, index_members.added_run, indexes.binding (allowlist id differs
by design between LOCAL_CPU and GCP_RESEARCH).

--tamper (checkpoint mode only, scratch database) edits the restored copy with triggers bypassed, for regression tests.
"""

import argparse
import json
import subprocess
import time
import uuid
from pathlib import Path

IMAGE = "pgvector/pgvector:pg17"

COMPARISON_SQL = """
SELECT encode(sha256(convert_to(coalesce(string_agg(row_text, E'\\n' ORDER BY row_text COLLATE "C"), ''), 'UTF8')), 'hex')
FROM (
  SELECT concat_ws('|', 'c', c.chunk_id, c.document_id, c.ordinal::text,
                   encode(sha256(convert_to(c.text, 'UTF8')), 'hex'),
                   md5(c.locators::text), coalesce(md5(c.source_locators::text), '-'),
                   CASE WHEN e.chunk_id IS NULL THEN '-' ELSE 'E' || vector_dims(e.embedding)::text END) AS row_text
    FROM rag.index_members m
    JOIN rag.indexes i ON i.index_id = m.index_id
    JOIN rag.chunks c ON c.chunk_set_id = m.chunk_set_id
    LEFT JOIN rag.chunk_embeddings e ON e.chunk_id = c.chunk_id AND e.model_key = i.model_key
   WHERE m.index_id = :'idx'
  UNION ALL
  SELECT DISTINCT concat_ws('|', 'd', d.document_id, d.source_sha256, coalesce(d.title, '-'), coalesce(d.source_url, '-'))
    FROM rag.index_members m
    JOIN rag.chunk_sets s ON s.chunk_set_id = m.chunk_set_id
    JOIN rag.documents d ON d.document_id = s.document_id
   WHERE m.index_id = :'idx'
) rows;
"""

AGG = "encode(sha256(convert_to(coalesce(string_agg(r, E'\\n' ORDER BY r COLLATE \"C\"), ''), 'UTF8')), 'hex')"
SUPPLEMENTARY_SQL = f"""
SELECT {AGG} FROM (SELECT DISTINCT concat_ws('|', d.document_id, d.mime, d.admission, md5(d.metadata::text)) r
  FROM rag.index_members m JOIN rag.chunk_sets s USING (chunk_set_id) JOIN rag.documents d ON d.document_id = s.document_id
 WHERE m.index_id = :'idx') x;
SELECT {AGG} FROM (SELECT concat_ws('|', s.chunk_set_id, s.document_id, s.source_sha256, s.parser_key, s.chunking_hash,
                                   s.strategy, s.chunk_count::text, coalesce(s.edition, '-')) r
  FROM rag.index_members m JOIN rag.chunk_sets s USING (chunk_set_id) WHERE m.index_id = :'idx') x;
SELECT {AGG} FROM (SELECT concat_ws('|', c.chunk_id, c.text_sha256, md5(c.section_path::text)) r
  FROM rag.index_members m JOIN rag.chunks c USING (chunk_set_id) WHERE m.index_id = :'idx') x;
"""

BASE_SQL = """
SELECT i.state, i.model_key, i.corpus_label, i.chunking_hash, i.member_digest, rag.member_digest(i.index_id),
       i.content_digest, rag.content_digest(i.index_id) FROM rag.indexes i WHERE i.index_id = :'idx';
SELECT count(DISTINCT s.document_id), count(c.chunk_id) FROM rag.index_members m
  JOIN rag.chunk_sets s USING (chunk_set_id) JOIN rag.chunks c ON c.chunk_set_id = m.chunk_set_id WHERE m.index_id = :'idx';
SELECT encode(sha256(convert_to('[' || string_agg('"' || c.chunk_id || '"', ',' ORDER BY c.chunk_id COLLATE "C") || ']', 'UTF8')), 'hex')
  FROM rag.index_members m JOIN rag.chunks c USING (chunk_set_id) WHERE m.index_id = :'idx';
"""

VECTORS_SQL = """
SELECT e.chunk_id || E'\\t' || vector_norm(e.embedding)::text || E'\\t' || e.embedding::text
  FROM rag.chunk_embeddings e JOIN rag.chunks c USING (chunk_id) JOIN rag.index_members m USING (chunk_set_id)
  JOIN rag.indexes i ON i.index_id = m.index_id
 WHERE m.index_id = :'idx' AND e.model_key = i.model_key ORDER BY e.chunk_id;
"""

# Scratch-only tamper edits (triggers bypassed with session_replication_role=replica). "embedding_small" moves one
# vector by ~1e-7 relative (within the vector tolerance); "embedding_large" by ~1e-2 (beyond it).
TAMPER = {
    "text": "UPDATE rag.chunks SET text = text || ' ' WHERE chunk_id = (SELECT min(c.chunk_id) FROM rag.chunks c JOIN rag.index_members m USING (chunk_set_id) WHERE m.index_id = :'idx');",
    "locator": "UPDATE rag.chunks SET locators = jsonb_build_array('tampered') WHERE chunk_id = (SELECT min(c.chunk_id) FROM rag.chunks c JOIN rag.index_members m USING (chunk_set_id) WHERE m.index_id = :'idx');",
    "metadata": "UPDATE rag.documents SET metadata = metadata || '{\"tampered\": true}'::jsonb WHERE document_id = (SELECT min(s.document_id) FROM rag.chunk_sets s JOIN rag.index_members m USING (chunk_set_id) WHERE m.index_id = :'idx');",
    "member": "DELETE FROM rag.index_members WHERE index_id = :'idx' AND chunk_set_id = (SELECT min(chunk_set_id) FROM rag.index_members WHERE index_id = :'idx');",
    "embedding_small": "UPDATE rag.chunk_embeddings e SET embedding = (SELECT array_agg(x * (1 + 1e-7 * (ord % 3 - 1)) ORDER BY ord)::vector FROM unnest(e.embedding::real[]) WITH ORDINALITY AS t(x, ord)) WHERE e.chunk_id = (SELECT min(c.chunk_id) FROM rag.chunks c JOIN rag.index_members m USING (chunk_set_id) WHERE m.index_id = :'idx');",
    "embedding_large": "UPDATE rag.chunk_embeddings e SET embedding = (SELECT array_agg(x + 1e-2 * (ord % 2) ORDER BY ord)::vector FROM unnest(e.embedding::real[]) WITH ORDINALITY AS t(x, ord)) WHERE e.chunk_id = (SELECT min(c.chunk_id) FROM rag.chunks c JOIN rag.index_members m USING (chunk_set_id) WHERE m.index_id = :'idx');",
}


def docker(*args, check=True, inp=None):
    return subprocess.run(["docker", *args], check=check, capture_output=True, text=True, input=inp, encoding="utf-8")


def psql(name, db, sql, idx):
    out = docker("exec", "-i", name, "psql", "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", "-v", f"idx={idx}",
                 "-AtqX", "-f", "-", inp=sql)
    return out.stdout.splitlines()


def start(volume=None):
    name = f"sl-xenv-{uuid.uuid4().hex[:8]}"
    hba = 'printf "local all all trust\\n" > /tmp/hba && chown postgres /tmp/hba && '
    run = 'exec su postgres -c "postgres -D /tmp/pg -c hba_file=/tmp/hba -c listen_addresses="'
    if volume:  # the volume is mounted read-only and copied inside the container; the copy is discarded with it
        mount = ["-v", f"{volume}:/src:ro"]
        boot = hba + 'cp -a /src/. /tmp/pg && rm -f /tmp/pg/postmaster.pid && chown -R postgres /tmp/pg && chmod 700 /tmp/pg && ' + run
    else:  # empty cluster for a checkpoint restore
        mount = []
        boot = hba + 'mkdir -p /tmp/pg && chown postgres /tmp/pg && su postgres -c "initdb -D /tmp/pg -A trust >/dev/null" && ' + run
    docker("run", "-d", "--rm", "--name", name, "--network", "none", *mount, IMAGE, "sh", "-c", boot)
    for _ in range(60):
        if docker("exec", name, "pg_isready", "-U", "postgres", check=False).returncode == 0:
            return name
        time.sleep(1)
    raise RuntimeError("postgres did not start")


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--volume")
    src.add_argument("--checkpoint", type=Path)
    ap.add_argument("--db")
    ap.add_argument("--index", required=True)
    ap.add_argument("--tamper", choices=sorted(TAMPER))
    ap.add_argument("--reseal", action="store_true",
                    help="after --tamper, store the recomputed digests as if the index had been sealed with that content "
                         "(simulates a legitimately built index, e.g. another environment's vectors)")
    ap.add_argument("--vectors-out", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.tamper and not a.checkpoint:
        ap.error("--tamper is only allowed on a restored checkpoint copy")
    name = start(a.volume)
    try:
        db = a.db
        if a.checkpoint:
            meta = json.loads((a.checkpoint / "checkpoint.json").read_bytes())
            db = db or meta["database"]
            docker("cp", str(a.checkpoint / "roles.sql"), f"{name}:/tmp/roles.sql")
            docker("cp", str(a.checkpoint / "db.dump"), f"{name}:/tmp/db.dump")
            docker("exec", name, "psql", "-U", "postgres", "-q", "-f", "/tmp/roles.sql", check=False)
            docker("exec", name, "pg_restore", "-U", "postgres", "--create", "-d", "postgres", "/tmp/db.dump")
            if a.tamper:
                psql(name, db, "SET session_replication_role = replica;\n" + TAMPER[a.tamper], a.index)
                if a.reseal:
                    psql(name, db, "SET session_replication_role = replica;\nUPDATE rag.indexes SET content_digest = "
                         "rag.content_digest(index_id), member_digest = rag.member_digest(index_id) WHERE index_id = :'idx';", a.index)
        base = psql(name, db, BASE_SQL, a.index)
        state, model_key, label, chunking, md_stored, md_now, cd_stored, cd_now = base[0].split("|")
        docs, chunks = map(int, base[1].split("|"))
        supp = psql(name, db, SUPPLEMENTARY_SQL, a.index)
        result = {
            "source": {"volume": a.volume} if a.volume else {"checkpoint": str(a.checkpoint)},
            "database": db, "index_id": a.index, "tamper": a.tamper, "resealed": a.reseal, "state": state, "model_key": model_key,
            "corpus_label": label, "chunking_hash": chunking, "documents": docs, "chunks": chunks,
            "chunk_ids_sha256": base[2],
            "member_digest": md_stored, "member_digest_recomputed": md_now, "member_digest_self_verified": md_stored == md_now,
            "content_digest": cd_stored, "content_digest_recomputed": cd_now, "content_digest_self_verified": cd_stored == cd_now,
            "comparison_digest": psql(name, db, COMPARISON_SQL, a.index)[0], "comparison_digest_version": "content_digest_xenv_v1",
            "supplementary": {"document_metadata": supp[0], "chunk_sets": supp[1], "chunk_text_sha_section_path": supp[2]},
        }
        if a.vectors_out:
            with a.vectors_out.open("w", encoding="utf-8") as f:
                for line in psql(name, db, VECTORS_SQL, a.index):
                    cid, norm, emb = line.split("\t")
                    f.write(json.dumps({"chunk_id": cid, "norm": float(norm), "embedding": json.loads(emb)}) + "\n")
        a.out.write_text(json.dumps(result, indent=1, sort_keys=True), "utf-8")
        print(json.dumps({k: result[k] for k in ("documents", "chunks", "member_digest_self_verified",
                                                  "content_digest_self_verified", "comparison_digest", "tamper")}))
    finally:
        docker("rm", "-f", name, check=False)


if __name__ == "__main__":
    main()

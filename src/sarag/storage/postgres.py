"""psycopg 3 storage for the RAG pipeline (optional extra ``gcp``).

* ``migrate`` applies ``migrations/*.sql`` in order, once, under an advisory lock, each file
  in its own transaction, recording name + SHA-256 in ``rag_schema_migrations``. A changed
  file that was already applied stops the runner (never edit an applied migration).
* ``RagRepository`` is the job's and the retriever's only door to the tables.
* Connection strings come from the caller (an environment variable / Secret Manager);
  they are never logged.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

from sarag.contracts.gold_locators import check_gold_citation
from sarag.pipeline.chunkers import PipelineChunk
from sarag.pipeline.config import EmbeddingConfig
from sarag.pipeline.experiments import ExperimentRecord
from sarag.pipeline.retrieval import InMemoryLexicalIndex, Ranked

MIGRATIONS_DIR = Path(__file__).with_name("migrations")
_LOCK_KEY = 0x5A61_6731  # advisory lock id for the RAG migration runner


class MigrationError(Exception):
    pass


class RoleBootstrapError(Exception):
    pass


class IndexConflict(Exception):
    """The index exists under another identity or state (C1). ``code`` is stable and safe."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DocumentConflict(Exception):
    """A document row would change bytes under an index that already holds it (C1/C3)."""


def member_digest(chunk_set_ids: Iterable[str]) -> str:
    """Same as SQL ``rag.member_digest``: SHA-256 of the sorted IDs joined by ','."""
    return hashlib.sha256(",".join(sorted(set(chunk_set_ids))).encode("utf-8")).hexdigest()


def binding_record(binding: dict[str, Any], chunking_hash: str, model_key: str) -> dict[str, Any]:
    """What ``rag.indexes.binding`` holds: the approval's binding plus the pipeline build."""
    return {**binding, "chunking_hash": chunking_hash, "model_key": model_key}


def binding_digest(binding: dict[str, Any], chunking_hash: str, model_key: str) -> str:
    """``rag.indexes.binding_sha256``: computed the same way by the ELT job (``ensure_index``) and
    by the approval authority (``sarag.jobs.approve``), so an approval names exactly one binding."""
    record = binding_record(binding, chunking_hash, model_key)
    return hashlib.sha256(
        json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def index_identity(binding_sha256: str, members: str) -> str:
    """What an owner publication approval names: ``<index_id>@<identity>`` (C1)."""
    return hashlib.sha256(f"{binding_sha256}:{members}".encode("ascii")).hexdigest()


def _psycopg() -> Any:
    import psycopg

    return psycopg


def connect(url: str) -> Any:
    return _psycopg().connect(url, autocommit=True, connect_timeout=10)


def migrate(url: str, directory: Path = MIGRATIONS_DIR, *, dry_run: bool = False) -> list[str]:
    """Apply pending migrations; returns the names applied (or pending, with ``dry_run``)."""
    files = sorted(p for p in directory.glob("*.sql"))
    with connect(url) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_KEY,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS public.rag_schema_migrations ("
                " name text PRIMARY KEY, sha256 text NOT NULL,"
                " applied_at timestamptz NOT NULL DEFAULT now())"
            )
            applied = dict(
                conn.execute("SELECT name, sha256 FROM public.rag_schema_migrations").fetchall()
            )
            pending: list[str] = []
            for path in files:
                body = path.read_bytes()
                digest = hashlib.sha256(body).hexdigest()
                if path.name in applied:
                    if applied[path.name] != digest:
                        raise MigrationError(f"{path.name} changed after it was applied")
                    continue
                pending.append(path.name)
                if dry_run:
                    continue
                with conn.transaction():
                    conn.execute(body.decode("utf-8"))
                    conn.execute(
                        "INSERT INTO public.rag_schema_migrations (name, sha256) VALUES (%s, %s)",
                        (path.name, digest),
                    )
            return pending
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))


def bootstrap_runtime_roles(
    url: str,
    *,
    app_password: str,
    rag_password: str,
    app_role: str = "sl_app",
    rag_role: str = "sl_rag",
    reader_role: str | None = None,
    reader_password: str = "",
    replay_role: str | None = None,
    replay_password: str = "",
    approver_role: str | None = None,
    approver_password: str = "",
    restrict_connect: bool = False,
) -> None:
    """Provision the dev runtime roles after the web and RAG migrations, as sl_migrator.

    ``app_role`` gets DML on ``public`` (web data), ``rag_role`` owns the RAG writes, and the
    optional ``reader_role`` may only read ``rag`` (the API). The optional ``replay_role`` may only
    record and expire consumed assertions in ``replay.assertions`` (the API, C2), so the RAG
    connection stays read-only. The optional ``approver_role`` is the seal approval authority
    (F1-A, ``sarag-job approve-seal``): it may only read the revocations and append to
    ``rag.seal_approvals``; no runtime role may write that table, and the ELT role and the
    approver never share membership. ``restrict_connect`` removes the
    default PUBLIC right to connect, so only these roles and sl_migrator reach the database
    (used for an isolated database such as ``scholarlens_synth``)."""
    if (
        not app_password
        or not rag_password
        or (reader_role and not reader_password)
        or (replay_role and not replay_password)
        or (approver_role and not approver_password)
    ):
        raise RoleBootstrapError(
            "APP_PW and RAG_PW (and READER_PW / REPLAY_PW / APPROVER_PW with those roles)"
            " are required"
        )
    roles = [(app_role, app_password), (rag_role, rag_password)]
    if reader_role:
        roles.append((reader_role, reader_password))
    if replay_role:
        roles.append((replay_role, replay_password))
    if approver_role:
        roles.append((approver_role, approver_password))
    names = [r for r, _ in roles]
    if len(set(names)) != len(names) or "sl_migrator" in names:
        raise RoleBootstrapError("runtime role names must be distinct and not sl_migrator")

    psycopg = _psycopg()
    sql = psycopg.sql
    ident = sql.Identifier
    try:
        with connect(url) as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
            migrator, database = conn.execute("SELECT current_user, current_database()").fetchone()
            if migrator != "sl_migrator":
                raise RoleBootstrapError("the database connection must use sl_migrator")
            existing = dict(
                conn.execute(
                    """SELECT r.rolname, EXISTS (
                       SELECT FROM pg_roles p
                       WHERE (p.rolsuper OR p.rolcreatedb OR p.rolcreaterole OR p.rolreplication
                              OR p.rolbypassrls OR p.rolname = 'cloudsqlsuperuser')
                         AND pg_has_role(r.oid, p.oid, 'MEMBER')
                   ) FROM pg_roles r WHERE r.rolname = ANY(%s)""",
                    (names,),
                ).fetchall()
            )
            if any(existing.values()):
                raise RoleBootstrapError(
                    "an existing runtime role has privileged attributes or membership"
                )

            if restrict_connect:
                conn.execute(
                    sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(
                        ident(database)
                    )
                )
                conn.execute(
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO sl_migrator").format(ident(database))
                )
            for role, password in roles:
                # Store a SCRAM verifier, so the raw password never appears in a DDL statement.
                verifier = conn.pgconn.encrypt_password(
                    password.encode(), role.encode(), b"scram-sha-256"
                ).decode("ascii")
                # Cloud SQL refuses ALTER ROLE ... NOSUPERUSER, even for a NOSUPERUSER role.
                command = (
                    "ALTER ROLE {} LOGIN PASSWORD {}"
                    if role in existing
                    else "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
                )
                conn.execute(sql.SQL(command).format(ident(role), sql.Literal(verifier)))
                conn.execute(
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                        ident(database), ident(role)
                    )
                )

            statements: list[tuple[str, tuple[str, ...]]] = [
                ("REVOKE CREATE ON SCHEMA public FROM PUBLIC", ()),
                ("GRANT USAGE ON SCHEMA public TO {}", (app_role,)),
                (
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}",
                    (app_role,),
                ),
                (
                    "REVOKE ALL ON public.web_schema_migrations, public.rag_schema_migrations"
                    " FROM {}",
                    (app_role,),
                ),
                (
                    "GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {}",
                    (app_role,),
                ),
                ("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {}", (app_role,)),
                (
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public"
                    " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}",
                    (app_role,),
                ),
                (
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public"
                    " GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {}",
                    (app_role,),
                ),
                ("GRANT USAGE ON SCHEMA rag TO {}", (rag_role,)),
                # F1: no DDL right for the ELT role (it could otherwise own new objects in rag).
                ("REVOKE CREATE ON SCHEMA rag FROM {}", (rag_role,)),
                (
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA rag TO {}",
                    (rag_role,),
                ),
                # F1-A: the index lifecycle only through rag.create_index, rag.seal_index and
                # rag.quarantine_index (SECURITY DEFINER, migration 0004), never directly.
                (
                    "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON rag.indexes, rag.index_members"
                    " FROM {}",
                    (rag_role,),
                ),
                # F1-A round 3: only the approval authority records seal approvals (0005).
                (
                    "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON rag.seal_approvals FROM {}",
                    (rag_role,),
                ),
                ("REVOKE ALL ON SEQUENCE rag.seal_approvals_approval_id_seq FROM {}", (rag_role,)),
                ("GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA rag TO {}", (rag_role,)),
                (
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA rag"
                    " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}",
                    (rag_role,),
                ),
                ("GRANT {} TO sl_migrator", (rag_role,)),
                # F1: the migrator owns every rag table (an owner could disable triggers); the
                # per-model HNSW index comes from rag.ensure_model_hnsw (SECURITY DEFINER).
                ("ALTER TABLE rag.chunk_embeddings OWNER TO sl_migrator", ()),
            ]
            if reader_role:
                statements += [
                    ("GRANT USAGE ON SCHEMA rag TO {}", (reader_role,)),
                    ("GRANT SELECT ON ALL TABLES IN SCHEMA rag TO {}", (reader_role,)),
                    (
                        "ALTER DEFAULT PRIVILEGES IN SCHEMA rag GRANT SELECT ON TABLES TO {}",
                        (reader_role,),
                    ),
                    (
                        "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA rag"
                        " GRANT SELECT ON TABLES TO {}",
                        (rag_role, reader_role),
                    ),
                ]
            if replay_role:
                statements += [
                    ("GRANT USAGE ON SCHEMA replay TO {}", (replay_role,)),
                    ("GRANT SELECT, INSERT, DELETE ON replay.assertions TO {}", (replay_role,)),
                    # The USD ledger of the paid provider: no DELETE, spending cannot be erased.
                    ("GRANT SELECT, INSERT, UPDATE ON replay.llm_spend TO {}", (replay_role,)),
                ]
            if approver_role:
                # The seal approval authority: read the revocations, append approvals. Nothing
                # else (no lifecycle function, no other table, no DDL).
                statements += [
                    ("GRANT USAGE ON SCHEMA rag TO {}", (approver_role,)),
                    ("REVOKE CREATE ON SCHEMA rag FROM {}", (approver_role,)),
                    ("GRANT SELECT ON rag.approval_revocations TO {}", (approver_role,)),
                    ("GRANT SELECT, INSERT ON rag.seal_approvals TO {}", (approver_role,)),
                    (
                        "GRANT USAGE ON SEQUENCE rag.seal_approvals_approval_id_seq TO {}",
                        (approver_role,),
                    ),
                ]
            for template, args in statements:
                conn.execute(sql.SQL(template).format(*(ident(a) for a in args)))

            leaks = conn.execute(
                """SELECT has_schema_privilege(%(app)s, 'public', 'CREATE')
                       OR has_schema_privilege(%(rag)s, 'public', 'CREATE')
                       OR has_schema_privilege(%(app)s, 'rag', 'USAGE,CREATE')
                       OR has_table_privilege(%(rag)s, 'rag.indexes', 'INSERT,UPDATE,DELETE,TRUNCATE')
                       OR has_table_privilege(%(rag)s, 'rag.index_members',
                                              'INSERT,UPDATE,DELETE,TRUNCATE')
                       OR EXISTS (
                           SELECT FROM pg_roles r WHERE r.rolname IN (%(app)s, %(rag)s, %(reader)s)
                           AND has_table_privilege(r.oid, 'rag.seal_approvals',
                                                   'INSERT,UPDATE,DELETE,TRUNCATE'))
                       OR (%(approver)s::text IS NOT NULL AND (
                           pg_has_role(%(rag)s, %(approver)s::text, 'MEMBER')
                           OR pg_has_role(%(approver)s::text, %(rag)s, 'MEMBER')
                           OR has_schema_privilege(%(approver)s::text, 'rag', 'CREATE')
                           OR has_schema_privilege(%(approver)s::text, 'public', 'CREATE')
                           OR has_table_privilege(%(approver)s::text, 'rag.seal_approvals',
                                                  'UPDATE,DELETE,TRUNCATE')
                           OR EXISTS (
                               SELECT FROM pg_tables WHERE schemaname IN ('public', 'rag')
                               AND tablename <> 'seal_approvals'
                               AND has_table_privilege(%(approver)s::text,
                                   format('%%I.%%I', schemaname, tablename),
                                   'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'))
                           OR EXISTS (
                               SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                               WHERE n.nspname = 'rag' AND p.prosecdef
                               AND has_function_privilege(%(approver)s::text, p.oid, 'EXECUTE'))))
                       OR EXISTS (
                           SELECT FROM pg_tables WHERE schemaname = 'public'
                           AND has_table_privilege(%(rag)s, format('%%I.%%I', schemaname, tablename),
                               'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                       )
                       OR (%(reader)s::text IS NOT NULL AND (
                           has_schema_privilege(%(reader)s, 'public', 'CREATE')
                           OR has_schema_privilege(%(reader)s, 'rag', 'CREATE')
                           OR EXISTS (
                               SELECT FROM pg_tables WHERE schemaname IN ('public', 'rag')
                               AND has_table_privilege(%(reader)s,
                                   format('%%I.%%I', schemaname, tablename),
                                   'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                           )
                           OR EXISTS (
                               SELECT FROM pg_tables WHERE schemaname = 'public'
                               AND has_table_privilege(%(reader)s,
                                   format('%%I.%%I', schemaname, tablename), 'SELECT')
                           )))""",
                {
                    "app": app_role,
                    "rag": rag_role,
                    "reader": reader_role,
                    "approver": approver_role,
                },
            ).fetchone()[0]
            if leaks:
                raise RoleBootstrapError(
                    "runtime roles already have access outside their intended schemas"
                )
    except psycopg.Error as error:
        # Diagnostics can include a connection string or a fragment of the DDL.
        raise RoleBootstrapError(f"database error ({error.sqlstate or 'connection'})") from None


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(v)) for v in vector) + "]"


class RagRepository:
    def __init__(self, conn: Any) -> None:
        self._c = conn

    # ---- runs and steps -------------------------------------------------------------------
    def start_run(
        self, manifest_uri: str, manifest_sha256: str, pipeline_hash: str, index_id: str | None
    ) -> uuid.UUID:
        run_id = uuid.uuid4()
        self._c.execute(
            "INSERT INTO rag.ingestion_runs (run_id, status, manifest_uri, manifest_sha256,"
            " pipeline_config_hash, index_id) VALUES (%s, 'RUNNING', %s, %s, %s, %s)",
            (run_id, manifest_uri, manifest_sha256, pipeline_hash, index_id),
        )
        return run_id

    def finish_run(self, run_id: uuid.UUID, status: str, counts: dict[str, int]) -> None:
        self._c.execute(
            "UPDATE rag.ingestion_runs SET status = %s, finished_at = now(), counts = %s WHERE run_id = %s",
            (status, json.dumps(counts), run_id),
        )

    def step(
        self,
        run_id: uuid.UUID,
        document_id: str,
        step: str,
        status: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        self._c.execute(
            "INSERT INTO rag.document_steps (run_id, document_id, step, status, detail)"
            " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (run_id, document_id, step)"
            " DO UPDATE SET status = EXCLUDED.status, detail = EXCLUDED.detail, at = now()",
            (run_id, document_id, step, status, json.dumps(detail or {})),
        )

    def steps(self, run_id: uuid.UUID) -> list[tuple[str, str, str]]:
        rows = self._c.execute(
            "SELECT document_id, step, status FROM rag.document_steps WHERE run_id = %s ORDER BY document_id, at",
            (run_id,),
        ).fetchall()
        return [tuple(r) for r in rows]

    # ---- documents, parses, chunks --------------------------------------------------------
    def upsert_document(self, doc: dict[str, Any]) -> None:
        """Called only after the bytes were validated (C3). A document already held by an index
        with other bytes is not rewritten: a new edition needs its own approval and index."""
        held = self._c.execute(
            "SELECT 1 FROM rag.documents d JOIN rag.chunk_sets s ON s.document_id = d.document_id"
            " JOIN rag.index_members m ON m.chunk_set_id = s.chunk_set_id"
            " WHERE d.document_id = %s AND d.source_sha256 <> %s LIMIT 1",
            (doc["document_id"], doc["sha256"]),
        ).fetchone()
        if held:
            raise DocumentConflict("DOCUMENT_EDITION_CONFLICT")
        self._c.execute(
            "INSERT INTO rag.documents (document_id, source_sha256, raw_uri, mime, admission, title,"
            " source_url, metadata) VALUES (%(document_id)s, %(sha256)s, %(raw_uri)s, %(mime)s,"
            " %(admission)s, %(title)s, %(url)s, %(metadata)s) ON CONFLICT (document_id) DO UPDATE SET"
            " source_sha256 = EXCLUDED.source_sha256, raw_uri = EXCLUDED.raw_uri, mime = EXCLUDED.mime,"
            " admission = EXCLUDED.admission, title = EXCLUDED.title, source_url = EXCLUDED.source_url,"
            " metadata = EXCLUDED.metadata, updated_at = now()",
            {**doc, "metadata": json.dumps(doc.get("metadata") or {})},
        )

    def parsed(self, source_sha256: str, parser_key: str) -> tuple[str, str, str | None] | None:
        """(artifact URI, QA status, artifact SHA-256 or None for a pre-9C row)."""
        row = self._c.execute(
            "SELECT parsed_uri, qa_status, artifact_sha256 FROM rag.parsed_documents"
            " WHERE source_sha256 = %s AND parser_key = %s",
            (source_sha256, parser_key),
        ).fetchone()
        return (row[0], row[1], row[2]) if row else None

    def record_parse(
        self,
        source_sha256: str,
        parser_key: str,
        parser_id: str,
        parser_version: str,
        parsed_uri: str,
        segment_count: int,
        qa_status: str,
        findings: list[dict[str, Any]],
        artifact_sha256: str | None = None,
    ) -> None:
        self._c.execute(
            "INSERT INTO rag.parsed_documents (source_sha256, parser_key, parser_id, parser_version,"
            " parsed_uri, segment_count, qa_status, qa_findings, artifact_sha256)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source_sha256, parser_key)"
            " DO UPDATE SET artifact_sha256 = EXCLUDED.artifact_sha256"
            " WHERE rag.parsed_documents.artifact_sha256 IS NULL",
            (
                source_sha256,
                parser_key,
                parser_id,
                parser_version,
                parsed_uri,
                segment_count,
                qa_status,
                json.dumps(findings),
                artifact_sha256,
            ),
        )

    def chunk_set(
        self,
        document_id: str,
        source_sha256: str,
        parser_key: str,
        chunking_hash: str,
        edition: str | None,
    ) -> str | None:
        """The chunk set of exactly this document edition (C3): equal bytes of another source
        never reuse chunks that carry this document's ID and locators."""
        row = self._c.execute(
            "SELECT chunk_set_id FROM rag.chunk_sets WHERE document_id = %s AND source_sha256 = %s"
            " AND parser_key = %s AND chunking_hash = %s AND coalesce(edition, '') = %s",
            (document_id, source_sha256, parser_key, chunking_hash, edition or ""),
        ).fetchone()
        return row[0] if row else None

    def save_chunks(
        self,
        chunk_set_id: str,
        document_id: str,
        source_sha256: str,
        parser_key: str,
        chunking_hash: str,
        strategy: str,
        curated_uri: str,
        chunks: Sequence[PipelineChunk],
        edition: str | None = None,
    ) -> None:
        with self._c.transaction():
            self._c.execute(
                "INSERT INTO rag.chunk_sets (chunk_set_id, document_id, source_sha256, parser_key,"
                " chunking_hash, strategy, chunk_count, curated_uri, edition)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    chunk_set_id,
                    document_id,
                    source_sha256,
                    parser_key,
                    chunking_hash,
                    strategy,
                    len(chunks),
                    curated_uri,
                    edition,
                ),
            )
            with self._c.cursor() as cur:
                cur.executemany(
                    "INSERT INTO rag.chunks (chunk_id, chunk_set_id, document_id, ordinal, text, text_sha256,"
                    " locators, section_path, source_locators) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    [
                        (
                            c.chunk_id,
                            chunk_set_id,
                            c.document_id,
                            c.ordinal,
                            c.text,
                            c.text_sha256,
                            json.dumps(c.locators),
                            list(c.section_path),
                            json.dumps(c.source_locators) if c.source_locators else None,
                        )
                        for c in chunks
                    ],
                )

    def chunks_of(self, chunk_set_id: str) -> list[PipelineChunk]:
        rows = self._c.execute(
            "SELECT c.chunk_id, c.document_id, c.ordinal, c.text, c.locators, c.section_path, s.chunking_hash,"
            " s.parser_key, c.text_sha256 FROM rag.chunks c JOIN rag.chunk_sets s USING (chunk_set_id)"
            " WHERE c.chunk_set_id = %s ORDER BY c.ordinal",
            (chunk_set_id,),
        ).fetchall()
        return [_chunk(r) for r in rows]

    def chunk(self, chunk_id: str) -> PipelineChunk | None:
        row = self._c.execute(
            "SELECT c.chunk_id, c.document_id, c.ordinal, c.text, c.locators, c.section_path, s.chunking_hash,"
            " s.parser_key, c.text_sha256 FROM rag.chunks c JOIN rag.chunk_sets s USING (chunk_set_id)"
            " WHERE c.chunk_id = %s",
            (chunk_id,),
        ).fetchone()
        return _chunk(row) if row else None

    # ---- embeddings and indexes -----------------------------------------------------------
    def register_model(self, config: EmbeddingConfig) -> str:
        key = config.model_key
        self._c.execute(
            "INSERT INTO rag.embedding_models (model_key, provider, model_id, revision, dimension, config)"
            " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (model_key) DO NOTHING",
            (
                key,
                config.provider,
                config.model_id,
                config.revision,
                config.dimension,
                json.dumps(config.model_dump(mode="json")),
            ),
        )
        # One partial ANN index per model on its fixed dimension (pgvector HNSW, cosine), created
        # by a SECURITY DEFINER function: the ELT role does not own rag.chunk_embeddings (an owner
        # could disable the integrity triggers, F1).
        self._c.execute("SELECT rag.ensure_model_hnsw(%s)", (key,))
        return key

    def missing_embeddings(self, chunk_set_id: str, model_key: str) -> list[PipelineChunk]:
        have = {
            r[0]
            for r in self._c.execute(
                "SELECT e.chunk_id FROM rag.chunk_embeddings e JOIN rag.chunks c USING (chunk_id)"
                " WHERE c.chunk_set_id = %s AND e.model_key = %s",
                (chunk_set_id, model_key),
            ).fetchall()
        }
        return [c for c in self.chunks_of(chunk_set_id) if c.chunk_id not in have]

    def save_embeddings(self, model_key: str, items: Iterable[tuple[str, Sequence[float]]]) -> int:
        rows = [(cid, model_key, _vector_literal(v)) for cid, v in items]
        with self._c.transaction(), self._c.cursor() as cur:
            cur.executemany(
                "INSERT INTO rag.chunk_embeddings (chunk_id, model_key, embedding) VALUES (%s, %s, %s::vector)"
                " ON CONFLICT (chunk_id, model_key) DO NOTHING",
                rows,
            )
        return len(rows)

    def ensure_index(
        self,
        index_id: str,
        chunking_hash: str,
        model_key: str,
        corpus_label: str | None,
        binding: dict[str, Any],
    ) -> str:
        """Creates the index BUILDING under ``binding`` or accepts an index with exactly that
        binding (an idempotent retry). Another binding, a legacy index without provenance or a
        quarantined one is an ``IndexConflict`` (C1): no append across corpus or configuration.
        Returns the binding digest."""
        record = binding_record(binding, chunking_hash, model_key)
        digest = binding_digest(binding, chunking_hash, model_key)
        # F1-A: the ELT role writes the index row only through rag.create_index (migration 0004).
        state, existing = self._c.execute(
            "SELECT o_state, o_binding_sha256 FROM rag.create_index(%s, %s, %s, %s, %s, %s)",
            (index_id, chunking_hash, model_key, corpus_label, json.dumps(record), digest),
        ).fetchone()
        if state == "LEGACY":
            raise IndexConflict("INDEX_PROVENANCE_MISSING")
        if state == "QUARANTINED":
            raise IndexConflict("INDEX_QUARANTINED")
        if existing != digest:
            raise IndexConflict("INDEX_BINDING_MISMATCH")
        return digest

    def commit_index(
        self,
        index_id: str,
        binding_sha256: str,
        chunk_set_ids: Sequence[str],
        run_id: uuid.UUID,
        assert_active: Callable[[], None],
    ) -> str:
        """Adds the member set and seals the index in one transaction, after a last policy check
        taken while revocations are locked against new inserts (a revocation commits before or
        after this seal, never in between). ``SEALED`` or, for a retry that rebuilt exactly the
        sealed member set, ``REUSED``; any other member set is an ``IndexConflict``."""
        members = sorted(set(chunk_set_ids))
        with self._c.transaction():
            # F1-A: the database enforces the lock order, the revocations it holds, the member
            # digest and the content check (migration 0004); runtime roles cannot write the index
            # or its members directly. Locks first (revocations SHARE, the index, its chunk sets
            # and their documents FOR UPDATE): a content writer holds FOR SHARE on its chunk set,
            # so it either committed before (the content check sees it) or waits and is refused.
            self._c.execute("SELECT rag.lock_index_for_seal(%s, %s)", (index_id, members))
            assert_active()  # after every lock wait (F5 interaction): the signed approval, now
            try:
                state = self._c.execute(
                    "SELECT rag.seal_index(%s, %s, %s, %s)",
                    (index_id, binding_sha256, members, run_id),
                ).fetchone()[0]
            except Exception as error:
                code = getattr(error, "sqlstate", None)
                # DENY_REVOKED, DENY_APPROVAL_MISSING/_BINDING/_RUN/_SCOPE, DENY_EXPIRED (0005-0008)
                if code == "SL403":
                    raise IndexConflict(str(error).splitlines()[0][:40]) from None
                if code == "SL409":
                    raise IndexConflict(str(error).splitlines()[0][:40]) from None
                raise
        return str(state)

    def quarantine_index(self, index_id: str) -> None:
        """An index whose approval was revoked while it was built is never sealed or served."""
        self._c.execute("SELECT rag.quarantine_index(%s)", (index_id,))

    # ---- approval revocations (C6) --------------------------------------------------------
    def revocations(self) -> tuple[int, frozenset[str]]:
        rows = self._c.execute("SELECT kind, value FROM rag.approval_revocations").fetchall()
        floor = max((int(v) for k, v in rows if k == "EPOCH_FLOOR"), default=0)
        return floor, frozenset(v for k, v in rows if k == "ALLOWLIST")

    def revoke(self, kind: str, value: str, reason: str | None = None) -> None:
        self._c.execute(
            "INSERT INTO rag.approval_revocations (kind, value, reason) VALUES (%s, %s, %s)",
            (kind, value, reason),
        )

    def save_experiment(self, record: ExperimentRecord) -> None:
        self._c.execute(
            "INSERT INTO rag.experiments (experiment_id, created_at, pipeline_config, pipeline_config_hash,"
            " index_id, corpus_label, golden_ref, qrel_ref, status, metrics, artifacts, notes)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                record.experiment_id,
                record.created_at,
                json.dumps(record.pipeline.model_dump(mode="json")),
                record.pipeline.config_hash,
                record.index_id,
                record.corpus_label,
                record.golden_ref,
                record.qrel_ref,
                record.status,
                json.dumps(record.metrics),
                json.dumps(record.artifacts),
                record.notes,
            ),
        )


def _chunk(row: Any) -> PipelineChunk:
    locators = row[4] if isinstance(row[4], list) else json.loads(row[4])
    return PipelineChunk(
        chunk_id=row[0],
        document_id=row[1],
        ordinal=row[2],
        text=row[3],
        locators=locators,
        section_path=tuple(row[5] or ()),
        chunking_hash=row[6],
        parser_key=row[7],
        text_sha256=row[8],
    )


_CHUNK_COLUMNS = (
    "c.chunk_id, c.document_id, c.ordinal, c.text, c.locators, c.section_path,"
    " s.chunking_hash, s.parser_key, c.text_sha256"
)


class PgIndexSearch:
    """Search one index: dense over pgvector (ANN index per model), BM25 in memory over the
    index's chunk texts (a cache, rebuilt when the policy generation changes; fine for a
    thesis-scale corpus). Only chunks of documents that are still ADMITTED are returned, and every
    read of chunk text re-checks membership and admission in the same statement (SEC9C-07, C4)."""

    def __init__(self, conn: Any, index_id: str, *, k1: float = 1.2, b: float = 0.75) -> None:
        row = conn.execute(
            "SELECT i.model_key, m.dimension, i.chunking_hash, i.corpus_label, i.state, i.binding,"
            " i.binding_sha256, i.member_digest, i.content_digest FROM rag.indexes i"
            " JOIN rag.embedding_models m USING (model_key) WHERE i.index_id = %s",
            (index_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"unknown index {index_id}")
        self._c, self._index, self._model, self._dim = conn, index_id, row[0], int(row[1])
        self.model_key, self.chunking_hash, self.corpus_label = row[0], row[2], row[3]
        self.state: str = row[4]
        binding = row[5]
        self.binding: dict[str, Any] = (
            binding if isinstance(binding, dict) else json.loads(binding) if binding else {}
        )
        self.binding_sha256: str | None = row[6]
        self.member_digest: str | None = row[7]
        self.content_digest: str | None = row[8]
        self._k1, self._b = k1, b
        self._lexical: InMemoryLexicalIndex | None = None

    _MEMBERS = (
        " FROM rag.index_members m JOIN rag.chunks c ON c.chunk_set_id = m.chunk_set_id"
        " JOIN rag.documents d ON d.document_id = c.document_id"
        " WHERE m.index_id = %s AND d.admission = 'ADMITTED'"
    )

    # ---- identity and policy (C1, C4, C6) -------------------------------------------------
    def members_digest_now(self) -> str:
        return str(self._c.execute("SELECT rag.member_digest(%s)", (self._index,)).fetchone()[0])

    def content_digest_now(self) -> str:
        """The served content (chunks, locators, embeddings, document identity) as one digest,
        recomputed when the index is opened (F1 cold check)."""
        return str(self._c.execute("SELECT rag.content_digest(%s)", (self._index,)).fetchone()[0])

    def member_document_digests(self) -> list[str]:
        """SHA-256 of every source document the member set holds (for synthetic provenance)."""
        rows = self._c.execute(
            "SELECT DISTINCT s.source_sha256 FROM rag.index_members m"
            " JOIN rag.chunk_sets s ON s.chunk_set_id = m.chunk_set_id WHERE m.index_id = %s",
            (self._index,),
        ).fetchall()
        return [r[0] for r in rows]

    def policy(self) -> tuple[int, str, int, bool]:
        """(policy generation, index state, revoked epoch floor, this index's allowlist revoked)
        in one statement, read per request."""
        row = self._c.execute(
            "SELECT p.generation, i.state,"
            " coalesce((SELECT max(value::int) FROM rag.approval_revocations"
            "           WHERE kind = 'EPOCH_FLOOR'), 0),"
            " EXISTS (SELECT 1 FROM rag.approval_revocations"
            "         WHERE kind = 'ALLOWLIST' AND value = %s)"
            " FROM rag.policy_state p, rag.indexes i WHERE p.id AND i.index_id = %s",
            (str(self.binding.get("allowlist_id", "")), self._index),
        ).fetchone()
        return int(row[0]), str(row[1]), int(row[2]), bool(row[3])

    def denials(
        self, allowlist_id: str, approval_epoch: int, document_ids: Sequence[str]
    ) -> tuple[bool, set[str]]:
        """What this database denies now about an approval and documents of another index, in one
        statement: (the approval is revoked by ID or below the epoch floor, the given documents
        known here and not ADMITTED)."""
        rows = self._c.execute(
            "SELECT 'a', r.kind FROM rag.approval_revocations r"
            " WHERE (r.kind = 'ALLOWLIST' AND r.value = %s)"
            "    OR (r.kind = 'EPOCH_FLOOR' AND r.value::int > %s)"
            " UNION ALL SELECT 'd', d.document_id FROM rag.documents d"
            " WHERE d.document_id = ANY(%s) AND d.admission IS DISTINCT FROM 'ADMITTED'",
            (allowlist_id, approval_epoch, list(document_ids)),
        ).fetchall()
        return any(r[0] == "a" for r in rows), {r[1] for r in rows if r[0] == "d"}

    def titles(self) -> dict[str, str]:
        """Titles of the ADMITTED documents of this index only (C4)."""
        rows = self._c.execute(
            "SELECT DISTINCT d.document_id, d.title FROM rag.index_members m"
            " JOIN rag.chunk_sets s ON s.chunk_set_id = m.chunk_set_id"
            " JOIN rag.documents d ON d.document_id = s.document_id"
            " WHERE m.index_id = %s AND d.admission = 'ADMITTED'",
            (self._index,),
        ).fetchall()
        return {r[0]: r[1] or r[0] for r in rows}

    def member_texts(self) -> list[str]:
        return [r[0] for r in self._c.execute("SELECT c.text" + self._MEMBERS, (self._index,))]

    def member_document_texts(self) -> list[tuple[str, str, str]]:
        """(chunk_id, document_id, text) of every member chunk of an ADMITTED document."""
        rows = self._c.execute(
            "SELECT c.chunk_id, c.document_id, c.text" + self._MEMBERS, (self._index,)
        ).fetchall()
        return [(r[0], r[1], r[2]) for r in rows]

    def reset_cache(self) -> None:
        self._lexical = None

    # ---- retrieval ------------------------------------------------------------------------
    def search_dense(
        self, vector: Sequence[float], k: int, documents: Sequence[str] | None = None
    ) -> Ranked:
        """Nearest member chunks; with ``documents``, only chunks of those documents (product
        evidence eligibility, ``sarag.app.product_scope``). Membership and admission as always."""
        dim = self._dim
        only = " AND c.document_id = ANY(%s)" if documents is not None else ""
        params: tuple[Any, ...] = (_vector_literal(vector), self._index, self._model)
        if documents is not None:
            params += (list(documents),)
        rows = self._c.execute(
            f"SELECT c.chunk_id, 1 - (e.embedding::vector({dim}) <=> %s::vector({dim})) AS score"
            f" FROM rag.chunk_embeddings e JOIN rag.chunks c USING (chunk_id)"
            f" JOIN rag.index_members m ON m.chunk_set_id = c.chunk_set_id AND m.index_id = %s"
            f" JOIN rag.documents d ON d.document_id = c.document_id AND d.admission = 'ADMITTED'"
            f" WHERE e.model_key = %s{only}"
            f" ORDER BY e.embedding::vector({dim}) <=> %s::vector({dim}), c.chunk_id LIMIT %s",
            (*params, _vector_literal(vector), k),
        ).fetchall()
        return [(r[0], float(r[1])) for r in rows]

    def search_lexical(self, query: str, k: int) -> Ranked:
        if self._lexical is None:
            index = InMemoryLexicalIndex(self._k1, self._b)
            for cid, text in self._c.execute(
                "SELECT c.chunk_id, c.text" + self._MEMBERS, (self._index,)
            ).fetchall():
                index.add(cid, text)
            self._lexical = index
        # The in-memory BM25 index is a cache of the members when it was built (or last
        # invalidated): ``hydrate`` re-checks every hit (SEC9C-07).
        return self._lexical.search_lexical(query, k)

    def hydrate(self, chunk_ids: Sequence[str]) -> dict[str, PipelineChunk]:
        """OPT-01: the chunks among ``chunk_ids`` that are, now, members of this index with an
        ADMITTED document, in one statement. A revoked or foreign chunk is absent, so it never
        reaches the prompt, the answer or a citation, whatever an earlier cache returned."""
        if not chunk_ids:
            return {}
        rows = self._c.execute(
            "SELECT "
            + _CHUNK_COLUMNS
            + ", d.metadata, d.source_sha256, d.metadata->>'edition'"
            + " FROM rag.chunks c JOIN rag.chunk_sets s USING (chunk_set_id)"
            " JOIN rag.index_members m ON m.chunk_set_id = c.chunk_set_id AND m.index_id = %s"
            " JOIN rag.documents d ON d.document_id = c.document_id AND d.admission = 'ADMITTED'"
            " WHERE c.chunk_id = ANY(%s)",
            (self._index, list(chunk_ids)),
        ).fetchall()
        result = {}
        for row in rows:
            chunk = _chunk(row)
            identity = row[9].get("gold")
            namespace = self.binding.get("namespace")
            configuration = {
                "sanitized-strict/": "STRICT_VERIFIED",
                "sanitized-extended/": "EXTENDED_INTERNAL",
            }.get(str(namespace), "")
            if identity is not None and (
                not isinstance(identity, dict)
                or not chunk.locators
                or identity.get("sanitized_sha256") != row[10]
                or identity.get("edition") != row[11]
            ):
                raise IndexConflict("GOLD_CITATION_LINEAGE")
            for locator in chunk.locators:
                if identity is None and locator.get("kind") != "gold_sanitized":
                    continue
                try:
                    check_gold_citation(locator, chunk.document_id, configuration, identity)
                except ValueError:
                    raise IndexConflict("GOLD_CITATION_LINEAGE") from None
            result[chunk.chunk_id] = chunk
        return result

    def chunk(self, chunk_id: str) -> PipelineChunk | None:
        return self.hydrate([chunk_id]).get(chunk_id)

    def authorize(
        self, chunk_ids: Sequence[str], document_ids: Sequence[str]
    ) -> tuple[set[str], set[str]]:
        """C4/F2: one decision point for evidence and history together, in ONE statement (one
        snapshot of the policy): which ``chunk_ids`` and which ``document_ids`` may still be sent
        or shown. Both need this index still SEALED with its approval neither revoked by ID nor
        below the revoked epoch floor; a chunk must be a member with an ADMITTED document, a
        document must still have a member chunk set and be ADMITTED."""
        if not chunk_ids and not document_ids:
            return set(), set()
        rows = self._c.execute(
            "WITH allowed AS (SELECT i.index_id FROM rag.indexes i"
            "   WHERE i.index_id = %(ix)s AND i.state = 'SEALED'"
            "   AND NOT EXISTS (SELECT 1 FROM rag.approval_revocations r"
            "     WHERE (r.kind = 'ALLOWLIST' AND r.value = %(al)s)"
            "        OR (r.kind = 'EPOCH_FLOOR' AND r.value::int > %(ep)s)))"
            " SELECT 'c', c.chunk_id FROM rag.chunks c"
            " JOIN rag.index_members m ON m.chunk_set_id = c.chunk_set_id"
            "  AND m.index_id IN (SELECT index_id FROM allowed)"
            " JOIN rag.documents d ON d.document_id = c.document_id AND d.admission = 'ADMITTED'"
            " WHERE c.chunk_id = ANY(%(chunks)s)"
            " UNION ALL"
            " SELECT DISTINCT 'd', d.document_id FROM rag.documents d"
            " JOIN rag.chunk_sets s ON s.document_id = d.document_id"
            " JOIN rag.index_members m ON m.chunk_set_id = s.chunk_set_id"
            "  AND m.index_id IN (SELECT index_id FROM allowed)"
            " WHERE d.admission = 'ADMITTED' AND d.document_id = ANY(%(docs)s)",
            {
                "ix": self._index,
                "al": str(self.binding.get("allowlist_id", "")),
                "ep": int(self.binding.get("approval_epoch", 0)),
                "chunks": list(chunk_ids),
                "docs": list(document_ids),
            },
        ).fetchall()
        return {r[1] for r in rows if r[0] == "c"}, {r[1] for r in rows if r[0] == "d"}

    def still_valid(self, chunk_ids: Sequence[str]) -> set[str]:
        """The chunks of ``authorize`` (the extractive ``/ask`` response decision point)."""
        return self.authorize(chunk_ids, [])[0]

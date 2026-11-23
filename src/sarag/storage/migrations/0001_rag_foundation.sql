-- RAG foundation schema (schema "rag"), separate from the web app's tables in "public".
-- Nothing here is tied to one embedding model: vectors live in rag.chunk_embeddings keyed by
-- model_key, with an untyped pgvector column; each registered model gets its own partial HNSW
-- index on a dimension cast (created by the application when the model is registered).
-- Requires the pgvector extension (Cloud SQL for PostgreSQL supports "vector"; creating it
-- needs a cloudsqlsuperuser role, so the migration identity, not the runtime role, runs this).

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS rag;

CREATE TABLE rag.ingestion_runs (
  run_id uuid PRIMARY KEY,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status text NOT NULL CHECK (status IN ('RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED')),
  manifest_uri text NOT NULL,
  manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
  pipeline_config_hash text NOT NULL,
  index_id text,
  counts jsonb NOT NULL DEFAULT '{}'::jsonb
);

-- One row per source document. admission comes from the source manifest; only ADMITTED
-- documents may be chunked/embedded/indexed (enforced by the job and by rag.index_members).
CREATE TABLE rag.documents (
  document_id text PRIMARY KEY CHECK (length(document_id) BETWEEN 1 AND 200),
  source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
  raw_uri text NOT NULL,
  mime text NOT NULL,
  admission text NOT NULL CHECK (admission IN ('ADMITTED', 'PENDING', 'REJECTED', 'UNKNOWN')),
  title text,
  source_url text,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Status of every step of every document in every run (append per run; retried runs add rows).
CREATE TABLE rag.document_steps (
  run_id uuid NOT NULL REFERENCES rag.ingestion_runs (run_id) ON DELETE CASCADE,
  document_id text NOT NULL,
  step text NOT NULL CHECK (step IN ('fetch', 'parse', 'qa', 'chunk', 'embed', 'index')),
  status text NOT NULL CHECK (status IN ('DONE', 'REUSED', 'SKIPPED', 'EXCLUDED', 'FAILED')),
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, document_id, step)
);

-- A parse result is identified by the input bytes and the exact parser (id, version, config).
CREATE TABLE rag.parsed_documents (
  source_sha256 text NOT NULL,
  parser_key text NOT NULL,
  parser_id text NOT NULL,
  parser_version text NOT NULL,
  parsed_uri text NOT NULL,
  segment_count integer NOT NULL CHECK (segment_count >= 0),
  qa_status text NOT NULL CHECK (qa_status IN ('PASS', 'FAIL')),
  qa_findings jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (source_sha256, parser_key)
);

CREATE TABLE rag.chunk_sets (
  chunk_set_id text PRIMARY KEY,
  document_id text NOT NULL REFERENCES rag.documents (document_id),
  source_sha256 text NOT NULL,
  parser_key text NOT NULL,
  chunking_hash text NOT NULL,
  strategy text NOT NULL,
  chunk_count integer NOT NULL CHECK (chunk_count >= 0),
  curated_uri text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source_sha256, parser_key, chunking_hash)
);

CREATE TABLE rag.chunks (
  chunk_id text PRIMARY KEY,
  chunk_set_id text NOT NULL REFERENCES rag.chunk_sets (chunk_set_id) ON DELETE CASCADE,
  document_id text NOT NULL,
  ordinal integer NOT NULL CHECK (ordinal >= 0),
  text text NOT NULL,
  text_sha256 text NOT NULL,
  locators jsonb NOT NULL CHECK (jsonb_typeof(locators) = 'array' AND jsonb_array_length(locators) > 0),
  section_path text[] NOT NULL DEFAULT '{}',
  UNIQUE (chunk_set_id, ordinal)
);

CREATE TABLE rag.embedding_models (
  model_key text PRIMARY KEY,
  provider text NOT NULL,
  model_id text NOT NULL,
  revision text NOT NULL,
  dimension integer NOT NULL CHECK (dimension BETWEEN 1 AND 16000),
  config jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE rag.chunk_embeddings (
  chunk_id text NOT NULL REFERENCES rag.chunks (chunk_id) ON DELETE CASCADE,
  model_key text NOT NULL REFERENCES rag.embedding_models (model_key),
  embedding vector NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, model_key)
);

-- An index = a named set of chunk sets embedded with one model, built with one chunking config.
CREATE TABLE rag.indexes (
  index_id text PRIMARY KEY CHECK (index_id ~ '^[A-Za-z0-9._-]{1,80}$'),
  chunking_hash text NOT NULL,
  model_key text NOT NULL REFERENCES rag.embedding_models (model_key),
  corpus_label text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE rag.index_members (
  index_id text NOT NULL REFERENCES rag.indexes (index_id) ON DELETE CASCADE,
  chunk_set_id text NOT NULL REFERENCES rag.chunk_sets (chunk_set_id),
  added_run uuid REFERENCES rag.ingestion_runs (run_id) ON DELETE SET NULL,
  PRIMARY KEY (index_id, chunk_set_id)
);

CREATE TABLE rag.experiments (
  experiment_id uuid PRIMARY KEY,
  created_at timestamptz NOT NULL,
  pipeline_config jsonb NOT NULL,
  pipeline_config_hash text NOT NULL,
  index_id text REFERENCES rag.indexes (index_id),
  corpus_label text,
  golden_ref text,
  qrel_ref text,
  status text NOT NULL CHECK (status IN ('PLANNED', 'RUNNING', 'DONE', 'FAILED')),
  metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
  artifacts jsonb NOT NULL DEFAULT '[]'::jsonb,
  notes text
);

-- Only an ADMITTED document may enter an index, whatever code writes the row.
CREATE FUNCTION rag.index_member_admitted() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM rag.chunk_sets s JOIN rag.documents d ON d.document_id = s.document_id
    WHERE s.chunk_set_id = NEW.chunk_set_id AND d.admission = 'ADMITTED'
  ) THEN
    RAISE EXCEPTION 'chunk set % is not from an ADMITTED document', NEW.chunk_set_id
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER index_member_admitted BEFORE INSERT OR UPDATE ON rag.index_members
  FOR EACH ROW EXECUTE FUNCTION rag.index_member_admitted();

CREATE INDEX chunks_document ON rag.chunks (document_id);
CREATE INDEX document_steps_document ON rag.document_steps (document_id, at DESC);

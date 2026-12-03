-- Phase 9C focused closure F1: what a SEALED index serves is immutable, not only its member list.
-- Never edit after it was applied; add a new migration instead.
--
-- Served data of an index: its member chunk sets (rag.chunk_sets), their chunks (text, locators,
-- source locators, document ID, ordinal), the embeddings of those chunks for the index's model,
-- the embedding model row, and per document its identity, bytes digest, title and source URL.
-- Admission stays mutable (revocation is a policy decision, C4/C6).
--
-- * chunk_sets, chunks, chunk_embeddings and embedding_models are append-only: no UPDATE ever;
--   DELETE (and TRUNCATE) only of rows no index holds. A new chunk, or a new embedding for the
--   index's model, cannot be added to a chunk set an index already holds.
-- * documents: once an index holds a document, only admission (and updated_at) may change.
-- * Lock order with the seal: every writer trigger takes FOR SHARE on the chunk set or document
--   row it depends on; commit_index takes FOR UPDATE on the member chunk sets and their documents
--   before it adds members, so a writer either commits before the seal (and the seal's content
--   check sees its effect) or waits and then finds the index member and is refused.
-- * The seal (BUILDING -> SEALED) checks the content: every member chunk set has exactly its
--   recorded chunk count, every chunk's text matches its text_sha256, every chunk has an embedding
--   for the index's model; it records rag.content_digest(index), which the API re-checks when it
--   opens the index (cold reader); the warm path relies on these invariants.
-- * rag.chunk_embeddings is owned by the migration role again (an owner can disable triggers);
--   the ELT role creates the per-model HNSW index through rag.ensure_model_hnsw (SECURITY DEFINER).

-- Is this chunk set held by an index (any state; members exist only from the seal on)?
CREATE FUNCTION rag.chunk_set_held(p_set text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM rag.index_members WHERE chunk_set_id = p_set)
$$;

CREATE FUNCTION rag.content_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_set text;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'check_violation';
  END IF;
  IF TG_TABLE_NAME = 'embedding_models' THEN
    IF TG_OP = 'DELETE' AND EXISTS (SELECT 1 FROM rag.indexes WHERE model_key = OLD.model_key) THEN
      RAISE EXCEPTION 'embedding model % is used by an index', OLD.model_key USING ERRCODE = 'check_violation';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
  END IF;
  IF TG_TABLE_NAME = 'chunk_sets' THEN
    v_set := CASE WHEN TG_OP = 'DELETE' THEN OLD.chunk_set_id ELSE NEW.chunk_set_id END;
  ELSIF TG_TABLE_NAME = 'chunks' THEN
    v_set := CASE WHEN TG_OP = 'DELETE' THEN OLD.chunk_set_id ELSE NEW.chunk_set_id END;
  ELSE  -- chunk_embeddings
    SELECT c.chunk_set_id INTO v_set FROM rag.chunks c
     WHERE c.chunk_id = CASE WHEN TG_OP = 'DELETE' THEN OLD.chunk_id ELSE NEW.chunk_id END;
  END IF;
  IF TG_OP = 'INSERT' AND TG_TABLE_NAME = 'chunk_sets' THEN
    RETURN NEW;  -- a new set is held by nothing yet
  END IF;
  -- Serialise with commit_index (it takes FOR UPDATE on the member sets).
  PERFORM 1 FROM rag.chunk_sets WHERE chunk_set_id = v_set FOR SHARE;
  IF TG_TABLE_NAME = 'chunk_embeddings' AND TG_OP = 'INSERT' THEN
    -- Another model's embeddings may be added to a shared set (an index for that model); never
    -- for the model of an index that already holds the set.
    IF EXISTS (SELECT 1 FROM rag.index_members m JOIN rag.indexes i USING (index_id)
               WHERE m.chunk_set_id = v_set AND i.model_key = NEW.model_key) THEN
      RAISE EXCEPTION 'chunk set % is held by an index for model %', v_set, NEW.model_key
        USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF rag.chunk_set_held(v_set) THEN
    RAISE EXCEPTION 'chunk set % is held by an index; its content cannot change', v_set
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE TRIGGER chunk_sets_append_only BEFORE INSERT OR UPDATE OR DELETE ON rag.chunk_sets
  FOR EACH ROW EXECUTE FUNCTION rag.content_append_only();
CREATE TRIGGER chunks_append_only BEFORE INSERT OR UPDATE OR DELETE ON rag.chunks
  FOR EACH ROW EXECUTE FUNCTION rag.content_append_only();
CREATE TRIGGER chunk_embeddings_append_only BEFORE INSERT OR UPDATE OR DELETE ON rag.chunk_embeddings
  FOR EACH ROW EXECUTE FUNCTION rag.content_append_only();
CREATE TRIGGER embedding_models_append_only BEFORE UPDATE OR DELETE ON rag.embedding_models
  FOR EACH ROW EXECUTE FUNCTION rag.content_append_only();
CREATE TRIGGER content_no_truncate BEFORE TRUNCATE ON rag.chunk_sets
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER chunks_no_truncate BEFORE TRUNCATE ON rag.chunks
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER chunk_embeddings_no_truncate BEFORE TRUNCATE ON rag.chunk_embeddings
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER embedding_models_no_truncate BEFORE TRUNCATE ON rag.embedding_models
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER index_members_no_truncate BEFORE TRUNCATE ON rag.index_members
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER indexes_no_truncate BEFORE TRUNCATE ON rag.indexes
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();

-- Documents held by an index: identity, bytes, title and URL are frozen; admission is policy.
CREATE FUNCTION rag.document_identity_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (NEW.document_id, NEW.source_sha256, NEW.raw_uri, NEW.mime, NEW.title, NEW.source_url, NEW.metadata)
     IS NOT DISTINCT FROM
     (OLD.document_id, OLD.source_sha256, OLD.raw_uri, OLD.mime, OLD.title, OLD.source_url, OLD.metadata) THEN
    RETURN NEW;  -- an admission change (or nothing): always allowed
  END IF;
  IF EXISTS (SELECT 1 FROM rag.chunk_sets s JOIN rag.index_members m USING (chunk_set_id)
             WHERE s.document_id = OLD.document_id) THEN
    RAISE EXCEPTION 'document % is held by an index; only its admission may change', OLD.document_id
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER documents_identity_frozen BEFORE UPDATE ON rag.documents
  FOR EACH ROW EXECUTE FUNCTION rag.document_identity_frozen();
CREATE TRIGGER documents_no_truncate BEFORE TRUNCATE ON rag.documents
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();

-- Members: read the index state under FOR SHARE, so a member writer waits for a concurrent seal
-- (which holds FOR UPDATE on the index row) and then sees SEALED.
CREATE OR REPLACE FUNCTION rag.index_members_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_index text := CASE WHEN TG_OP = 'DELETE' THEN OLD.index_id ELSE NEW.index_id END;
  v_state text;
BEGIN
  SELECT state INTO v_state FROM rag.indexes WHERE index_id = v_index FOR SHARE;
  -- (A cascade from a deleted BUILDING index finds no parent row any more.)
  IF v_state IS DISTINCT FROM 'BUILDING' AND NOT (TG_OP = 'DELETE' AND v_state IS NULL) THEN
    RAISE EXCEPTION 'index % is %, its members cannot change', v_index, coalesce(v_state, 'absent')
      USING ERRCODE = 'check_violation';
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.index_id <> NEW.index_id THEN
    RAISE EXCEPTION 'a member cannot move to another index' USING ERRCODE = 'check_violation';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

-- The served content of an index, as one digest: chunks (ID, digest of the text itself, source
-- locators), the index model's embeddings and the documents' bytes digest, title and URL.
CREATE FUNCTION rag.content_digest(p_index text) RETURNS text LANGUAGE sql STABLE AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(row_text, E'\n' ORDER BY row_text COLLATE "C"), ''),
                                  'UTF8')), 'hex')
  FROM (
    SELECT concat_ws('|', 'c', c.chunk_id, c.document_id, c.ordinal::text,
                     encode(sha256(convert_to(c.text, 'UTF8')), 'hex'),
                     md5(c.locators::text), coalesce(md5(c.source_locators::text), '-'),
                     coalesce(md5(e.embedding::text), '-')) AS row_text
      FROM rag.index_members m
      JOIN rag.indexes i ON i.index_id = m.index_id
      JOIN rag.chunks c ON c.chunk_set_id = m.chunk_set_id
      LEFT JOIN rag.chunk_embeddings e ON e.chunk_id = c.chunk_id AND e.model_key = i.model_key
     WHERE m.index_id = p_index
    UNION ALL
    SELECT DISTINCT concat_ws('|', 'd', d.document_id, d.source_sha256, coalesce(d.title, '-'),
                              coalesce(d.source_url, '-'))
      FROM rag.index_members m
      JOIN rag.chunk_sets s ON s.chunk_set_id = m.chunk_set_id
      JOIN rag.documents d ON d.document_id = s.document_id
     WHERE m.index_id = p_index
  ) rows
$$;

ALTER TABLE rag.indexes ADD COLUMN content_digest text CHECK (content_digest ~ '^[0-9a-f]{64}$');

-- The lifecycle of 0002, plus the content check and digest at the seal.
CREATE OR REPLACE FUNCTION rag.index_lifecycle() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_problem text;
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.state <> 'BUILDING' THEN
      RAISE EXCEPTION 'index % is %, it cannot be deleted', OLD.index_id, OLD.state
        USING ERRCODE = 'check_violation';
    END IF;
    RETURN OLD;
  END IF;
  IF NEW.index_id <> OLD.index_id OR NEW.chunking_hash <> OLD.chunking_hash
     OR NEW.model_key <> OLD.model_key OR NEW.corpus_label IS DISTINCT FROM OLD.corpus_label
     OR NEW.binding IS DISTINCT FROM OLD.binding OR NEW.binding_sha256 IS DISTINCT FROM OLD.binding_sha256
     OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'the identity of index % is immutable', OLD.index_id
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.state = OLD.state THEN
    IF NEW.member_digest IS DISTINCT FROM OLD.member_digest OR NEW.sealed_at IS DISTINCT FROM OLD.sealed_at
       OR NEW.content_digest IS DISTINCT FROM OLD.content_digest THEN
      RAISE EXCEPTION 'index % cannot change outside a state transition', OLD.index_id
        USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state = 'BUILDING' AND NEW.state = 'SEALED' THEN
    IF NEW.member_digest IS NULL OR NEW.member_digest <> rag.member_digest(OLD.index_id) THEN
      RAISE EXCEPTION 'index % sealed with a member digest that does not match', OLD.index_id
        USING ERRCODE = 'check_violation';
    END IF;
    SELECT CASE
             WHEN s.chunk_count <> (SELECT count(*) FROM rag.chunks c WHERE c.chunk_set_id = s.chunk_set_id)
               THEN 'chunk count of ' || s.chunk_set_id
             WHEN EXISTS (SELECT 1 FROM rag.chunks c WHERE c.chunk_set_id = s.chunk_set_id
                            AND c.text_sha256 <> encode(sha256(convert_to(c.text, 'UTF8')), 'hex'))
               THEN 'text digest in ' || s.chunk_set_id
             WHEN EXISTS (SELECT 1 FROM rag.chunks c WHERE c.chunk_set_id = s.chunk_set_id
                            AND c.document_id <> s.document_id)
               THEN 'document of a chunk in ' || s.chunk_set_id
             WHEN EXISTS (SELECT 1 FROM rag.chunks c WHERE c.chunk_set_id = s.chunk_set_id
                            AND NOT EXISTS (SELECT 1 FROM rag.chunk_embeddings e
                                             WHERE e.chunk_id = c.chunk_id AND e.model_key = OLD.model_key))
               THEN 'missing embedding in ' || s.chunk_set_id
           END
      INTO v_problem
      FROM rag.index_members m JOIN rag.chunk_sets s ON s.chunk_set_id = m.chunk_set_id
     WHERE m.index_id = OLD.index_id
       AND (s.chunk_count <> (SELECT count(*) FROM rag.chunks c WHERE c.chunk_set_id = s.chunk_set_id)
            OR EXISTS (SELECT 1 FROM rag.chunks c WHERE c.chunk_set_id = s.chunk_set_id
                         AND (c.text_sha256 <> encode(sha256(convert_to(c.text, 'UTF8')), 'hex')
                              OR c.document_id <> s.document_id
                              OR NOT EXISTS (SELECT 1 FROM rag.chunk_embeddings e
                                              WHERE e.chunk_id = c.chunk_id AND e.model_key = OLD.model_key))))
     LIMIT 1;
    IF v_problem IS NOT NULL THEN
      RAISE EXCEPTION 'index % cannot be sealed: %', OLD.index_id, v_problem
        USING ERRCODE = 'check_violation';
    END IF;
    NEW.content_digest := rag.content_digest(OLD.index_id);
    NEW.sealed_at := now();
    RETURN NEW;
  END IF;
  IF NEW.state = 'QUARANTINED' AND OLD.state IN ('BUILDING', 'SEALED', 'LEGACY') THEN
    IF NEW.member_digest IS DISTINCT FROM OLD.member_digest
       OR NEW.content_digest IS DISTINCT FROM OLD.content_digest THEN
      RAISE EXCEPTION 'quarantine keeps the digests' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'index % cannot go from % to %', OLD.index_id, OLD.state, NEW.state
    USING ERRCODE = 'check_violation';
END $$;

-- Indexes sealed before this migration have no content digest: they are held, not served
-- (pg_rag refuses a SEALED index without one) and never approved automatically.

-- The per-model ANN index, created for the ELT role without giving it table ownership.
ALTER TABLE rag.chunk_embeddings OWNER TO CURRENT_USER;
CREATE FUNCTION rag.ensure_model_hnsw(p_model_key text) RETURNS void
-- public (last) holds the pgvector type; nobody but the migrator may create objects there.
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, rag, public AS $$
DECLARE
  v_dim integer;
BEGIN
  IF p_model_key !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'invalid model key' USING ERRCODE = 'invalid_parameter_value';
  END IF;
  SELECT dimension INTO v_dim FROM rag.embedding_models WHERE model_key = p_model_key;
  IF v_dim IS NULL THEN
    RAISE EXCEPTION 'unknown model key' USING ERRCODE = 'invalid_parameter_value';
  END IF;
  IF v_dim <= 2000 THEN  -- pgvector HNSW limit for the vector type
    EXECUTE format(
      'CREATE INDEX IF NOT EXISTS %I ON rag.chunk_embeddings USING hnsw'
      ' ((embedding::vector(%s)) vector_cosine_ops) WHERE model_key = %L',
      'chunk_embeddings_hnsw_' || left(p_model_key, 16), v_dim, p_model_key);
  END IF;
END $$;
REVOKE ALL ON FUNCTION rag.ensure_model_hnsw(text) FROM PUBLIC;

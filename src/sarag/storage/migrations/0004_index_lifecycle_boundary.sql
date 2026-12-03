-- Phase 9C remaining F1 closure (F1-A): the index lifecycle is enforced at the database boundary,
-- not only by the repository. Never edit after it was applied; add a new migration instead.
--
-- * A new index row starts BUILDING with no member digest, content digest or seal time, whoever
--   writes it (it cannot be born SEALED).
-- * The seal takes its locks itself: when an index goes BUILDING -> SEALED, rag.index_lifecycle
--   locks the member chunk sets and their documents FOR UPDATE (in chunk set, then document ID
--   order, after the index row the UPDATE already holds) before it checks and digests the
--   content, and refuses outside READ COMMITTED (a fixed snapshot would not see a writer that
--   committed while the seal waited). So every path that can seal, also the database owner's,
--   serialises with the content writers (they hold FOR SHARE on their chunk set, migration 0003)
--   and checks what is actually committed.
-- * Runtime roles do not write rag.indexes or rag.index_members directly (the grants are
--   revoked here and by bootstrap_runtime_roles). The ELT role changes the lifecycle only through
--   these SECURITY DEFINER functions, owned by the migration role:
--     rag.create_index        BUILDING row under a binding, or the existing row (idempotent);
--     rag.lock_index_for_seal revocations SHARE, then index, chunk sets, documents FOR UPDATE;
--     rag.seal_index          the same locks, the binding, the revocations in force (deny-only
--                             approval facts the database holds), then members and the seal;
--     rag.quarantine_index    BUILDING -> QUARANTINED (an approval revoked during the build).
--   The job takes lock_index_for_seal, re-checks the signed approval (window, revocations: it
--   cannot be verified in SQL) after every lock wait, then calls seal_index in the same
--   transaction. A direct call of seal_index skips only that job-side check, never the locks, the
--   revocations or the content check.
-- * Admission (revoke, restore) stays a plain UPDATE of rag.documents (policy, C4/C6).

-- A new index starts BUILDING without digests.
CREATE FUNCTION rag.index_created() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.state IS DISTINCT FROM 'BUILDING' OR NEW.member_digest IS NOT NULL
     OR NEW.content_digest IS NOT NULL OR NEW.sealed_at IS NOT NULL THEN
    RAISE EXCEPTION 'a new index starts BUILDING without digests' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER index_created BEFORE INSERT ON rag.indexes
  FOR EACH ROW EXECUTE FUNCTION rag.index_created();

-- The lifecycle of 0003; the seal now locks the member content itself before checking it.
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
    IF current_setting('transaction_isolation') <> 'read committed' THEN
      RAISE EXCEPTION 'index % is sealed only in READ COMMITTED', OLD.index_id
        USING ERRCODE = 'check_violation';
    END IF;
    -- Same order as rag.lock_index_for_seal (the index row is already locked by this UPDATE).
    PERFORM 1 FROM rag.chunk_sets
     WHERE chunk_set_id IN (SELECT chunk_set_id FROM rag.index_members WHERE index_id = OLD.index_id)
     ORDER BY chunk_set_id FOR UPDATE;
    PERFORM 1 FROM rag.documents
     WHERE document_id IN (SELECT s.document_id FROM rag.chunk_sets s
                             JOIN rag.index_members m ON m.chunk_set_id = s.chunk_set_id
                            WHERE m.index_id = OLD.index_id)
     ORDER BY document_id FOR UPDATE;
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

-- ---- the controlled entry points of the ELT role ------------------------------------------------
-- Errors the job maps to stable codes: SQLSTATE SL409 (IndexConflict, message = the code) and
-- SL403 (the approval is revoked).

CREATE FUNCTION rag.create_index(
  p_index_id text, p_chunking_hash text, p_model_key text, p_corpus_label text,
  p_binding jsonb, p_binding_sha256 text
) RETURNS TABLE (o_state text, o_binding_sha256 text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, rag, public AS $$
BEGIN
  INSERT INTO rag.indexes (index_id, chunking_hash, model_key, corpus_label, binding, binding_sha256)
  VALUES (p_index_id, p_chunking_hash, p_model_key, p_corpus_label, p_binding, p_binding_sha256)
  ON CONFLICT (index_id) DO NOTHING;
  RETURN QUERY SELECT i.state, i.binding_sha256 FROM rag.indexes i WHERE i.index_id = p_index_id;
END $$;

CREATE FUNCTION rag.lock_index_for_seal(p_index_id text, p_members text[]) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, rag, public AS $$
BEGIN
  -- A revocation commits before or after the seal, never in between (C6).
  LOCK TABLE rag.approval_revocations IN SHARE MODE;
  PERFORM 1 FROM rag.indexes WHERE index_id = p_index_id FOR UPDATE;
  PERFORM 1 FROM rag.chunk_sets WHERE chunk_set_id = ANY(p_members) ORDER BY chunk_set_id FOR UPDATE;
  PERFORM 1 FROM rag.documents
   WHERE document_id IN (SELECT document_id FROM rag.chunk_sets WHERE chunk_set_id = ANY(p_members))
   ORDER BY document_id FOR UPDATE;
END $$;

CREATE FUNCTION rag.seal_index(
  p_index_id text, p_binding_sha256 text, p_members text[], p_run uuid
) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, rag, public AS $$
DECLARE
  v_members text[];
  v_digest text;
  r record;
BEGIN
  IF p_members IS NULL OR array_position(p_members, NULL) IS NOT NULL THEN
    RAISE EXCEPTION 'invalid member set' USING ERRCODE = 'invalid_parameter_value';
  END IF;
  v_members := ARRAY(SELECT m FROM (SELECT DISTINCT unnest(p_members) AS m) u ORDER BY m COLLATE "C");
  PERFORM rag.lock_index_for_seal(p_index_id, v_members);
  SELECT i.state, i.binding, i.binding_sha256, i.member_digest INTO r
    FROM rag.indexes i WHERE i.index_id = p_index_id;
  IF NOT FOUND OR r.binding_sha256 IS DISTINCT FROM p_binding_sha256 THEN
    RAISE EXCEPTION 'INDEX_BINDING_MISMATCH' USING ERRCODE = 'SL409';
  END IF;
  IF EXISTS (SELECT 1 FROM rag.approval_revocations v
              WHERE (v.kind = 'ALLOWLIST' AND v.value = r.binding ->> 'allowlist_id')
                 OR (v.kind = 'EPOCH_FLOOR'
                     AND v.value::int > coalesce((r.binding ->> 'approval_epoch')::int, 0))) THEN
    RAISE EXCEPTION 'DENY_REVOKED' USING ERRCODE = 'SL403';
  END IF;
  v_digest := encode(sha256(convert_to(array_to_string(v_members, ','), 'UTF8')), 'hex');
  IF r.state = 'SEALED' THEN
    IF r.member_digest = v_digest THEN
      RETURN 'REUSED';
    END IF;
    RAISE EXCEPTION 'INDEX_SEALED' USING ERRCODE = 'SL409';
  END IF;
  IF r.state <> 'BUILDING' THEN
    RAISE EXCEPTION 'INDEX_%', r.state USING ERRCODE = 'SL409';
  END IF;
  INSERT INTO rag.index_members (index_id, chunk_set_id, added_run)
    SELECT p_index_id, m, p_run FROM unnest(v_members) m ON CONFLICT DO NOTHING;
  UPDATE rag.indexes SET state = 'SEALED', member_digest = v_digest WHERE index_id = p_index_id;
  RETURN 'SEALED';
END $$;

CREATE FUNCTION rag.quarantine_index(p_index_id text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, rag, public AS $$
  UPDATE rag.indexes SET state = 'QUARANTINED' WHERE index_id = p_index_id AND state = 'BUILDING'
$$;

REVOKE ALL ON FUNCTION rag.create_index(text, text, text, text, jsonb, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION rag.lock_index_for_seal(text, text[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION rag.seal_index(text, text, text[], uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION rag.quarantine_index(text) FROM PUBLIC;

-- Databases bootstrapped before this migration: no role but the owner writes the lifecycle tables
-- directly any more (bootstrap_runtime_roles revokes the same on every run).
DO $$
DECLARE
  g record;
BEGIN
  FOR g IN
    SELECT DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END AS grantee
      FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) a
     WHERE c.oid IN ('rag.indexes'::regclass, 'rag.index_members'::regclass)
       AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE')
       AND a.grantee <> c.relowner
  LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON rag.indexes, rag.index_members FROM %s',
                   g.grantee);
  END LOOP;
END $$;

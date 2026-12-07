-- Phase 9C final F1 closure (F1-D, round 4): the seal approval binds the data that is sealed, not
-- only a digest string. Never edit after it was applied; add a new migration.
--
-- Until now rag.seal_index compared the binding digest the ELT role stored on the index with the
-- digest the authority recorded. The index row (binding JSON, chunking, model, corpus label), its
-- member chunk sets (parser, chunking) and their document rows (bytes digest, MIME, title, URL,
-- location, metadata) are written by the ELT role and were not compared with what was approved.
--
-- * rag.seal_approvals keeps, for every new record, what the authority verified: `binding` (the
--   exact binding record whose digest is binding_sha256: allowlist ID, entries digest, epoch,
--   corpus label and class, namespace, manifest key and digest, pipeline build hash, parser per
--   MIME type, chunking hash, embedding model key), `build` (the chunking and embedding
--   configuration of that pipeline build) and per approved document its ID, bytes digest,
--   edition, MIME type, input object key, parser key, title, source URL and metadata as the
--   signed manifest lists them. The insert trigger refuses a record without them, with a field
--   missing, NULL or of the wrong type, or with a document listed twice. Records written before
--   this migration have none of it and no longer seal anything (re-approve).
-- * rag.seal_index, after its locks and the revocation check, seals only under an approval whose
--   recorded values equal the stored data:
--     index      binding JSON (structural jsonb equality), chunking hash, embedding model key and
--                corpus label columns; the registered embedding model (provider, model ID,
--                revision, dimension, configuration);              otherwise DENY_APPROVAL_BINDING
--     window     open at clock_timestamp();                        otherwise DENY_EXPIRED
--     members    at most one chunk set per document; each one's document approved with the same
--                bytes digest and edition, the approved parser for its MIME type, the approved
--                chunking hash and strategy; its document row with the same bytes digest, MIME
--                type, title, URL, metadata, the approved input object key (inside the approved
--                namespace) as location, and ADMITTED.            otherwise DENY_APPROVAL_SCOPE
--   A record with none of the new values is DENY_APPROVAL_MISSING. All of it runs in the seal's
--   transaction, under its locks (index, member chunk sets and their documents FOR UPDATE; the
--   embedding model and the approvals are append-only), so what was compared is what is sealed.
-- * The location check compares the object key (the signed field); the store (bucket or
--   directory) the key lives in is deployment configuration, not part of the signed contract.

ALTER TABLE rag.seal_approvals
  ADD COLUMN binding jsonb CHECK (binding IS NULL OR jsonb_typeof(binding) = 'object'),
  ADD COLUMN build jsonb CHECK (build IS NULL OR jsonb_typeof(build) = 'object');

CREATE OR REPLACE FUNCTION rag.seal_approval_recorded() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  k text;
BEGIN
  NEW.recorded_by := current_user;  -- never what the writer claims
  NEW.recorded_at := now();
  IF NEW.binding IS NULL OR NEW.build IS NULL THEN
    RAISE EXCEPTION 'an approval records the verified binding and build' USING ERRCODE = 'check_violation';
  END IF;
  FOREACH k IN ARRAY ARRAY['allowlist_id', 'entries_sha256', 'corpus_label', 'corpus_class', 'namespace',
                           'manifest_key', 'manifest_sha256', 'pipeline_config_hash', 'chunking_hash',
                           'model_key'] LOOP
    IF jsonb_typeof(NEW.binding -> k) IS DISTINCT FROM 'string' THEN
      RAISE EXCEPTION 'invalid approved binding' USING ERRCODE = 'check_violation';
    END IF;
  END LOOP;
  IF jsonb_typeof(NEW.binding -> 'approval_epoch') IS DISTINCT FROM 'number'
     OR jsonb_typeof(NEW.binding -> 'parsers') IS DISTINCT FROM 'object'
     OR NEW.binding ->> 'allowlist_id' <> NEW.allowlist_id
     OR (NEW.binding ->> 'approval_epoch') <> NEW.approval_epoch::text
     OR jsonb_typeof(NEW.build -> 'chunking') IS DISTINCT FROM 'object'
     OR jsonb_typeof(NEW.build #> '{chunking,strategy}') IS DISTINCT FROM 'string'
     OR jsonb_typeof(NEW.build -> 'embedding') IS DISTINCT FROM 'object'
     OR jsonb_typeof(NEW.build #> '{embedding,provider}') IS DISTINCT FROM 'string'
     OR jsonb_typeof(NEW.build #> '{embedding,model_id}') IS DISTINCT FROM 'string'
     OR jsonb_typeof(NEW.build #> '{embedding,revision}') IS DISTINCT FROM 'string'
     OR jsonb_typeof(NEW.build #> '{embedding,dimension}') IS DISTINCT FROM 'number' THEN
    RAISE EXCEPTION 'invalid approved binding' USING ERRCODE = 'check_violation';
  END IF;
  IF EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.documents) e
              WHERE jsonb_typeof(e) <> 'object'
                 OR jsonb_typeof(e -> 'document_id') IS DISTINCT FROM 'string'
                 OR NOT coalesce((e ->> 'sha256') ~ '^[0-9a-f]{64}$', false)
                 OR jsonb_typeof(e -> 'edition') NOT IN ('string', 'null')
                 OR jsonb_typeof(e -> 'mime') IS DISTINCT FROM 'string'
                 OR jsonb_typeof(e -> 'input_ref') IS DISTINCT FROM 'string'
                 OR jsonb_typeof(e -> 'parser_key') IS DISTINCT FROM 'string'
                 OR jsonb_typeof(e -> 'title') NOT IN ('string', 'null')
                 OR jsonb_typeof(e -> 'source_url') NOT IN ('string', 'null')
                 OR jsonb_typeof(e -> 'metadata') IS DISTINCT FROM 'object'
                 OR (e -> 'edition') IS NULL OR (e -> 'title') IS NULL OR (e -> 'source_url') IS NULL)
     OR (SELECT count(*) <> count(DISTINCT e ->> 'document_id')
           FROM jsonb_array_elements(NEW.documents) e) THEN
    RAISE EXCEPTION 'invalid approved documents' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

-- The index row and its embedding model are what the approval names.
CREATE FUNCTION rag.approval_binds_index(a rag.seal_approvals, p_index_id text) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, rag, public AS $$
  SELECT EXISTS (
    SELECT 1 FROM rag.indexes i JOIN rag.embedding_models em ON em.model_key = i.model_key
     WHERE i.index_id = p_index_id
       AND i.binding = a.binding
       AND i.chunking_hash = a.binding ->> 'chunking_hash'
       AND i.model_key = a.binding ->> 'model_key'
       AND i.corpus_label = a.binding ->> 'corpus_label'
       AND em.provider = a.build #>> '{embedding,provider}'
       AND em.model_id = a.build #>> '{embedding,model_id}'
       AND em.revision = a.build #>> '{embedding,revision}'
       AND em.dimension::text = a.build #>> '{embedding,dimension}'
       AND (em.config - 'batch_size') = a.build -> 'embedding')
$$;

-- Every member chunk set and its document row are what the approval lists for that document.
CREATE FUNCTION rag.approval_covers_members(a rag.seal_approvals, p_members text[]) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, rag, public AS $$
DECLARE
  v_by_id jsonb;
BEGIN
  -- The approved documents keyed by ID once (the record lists each document once), then one keyed
  -- lookup per member: nothing multiplies members by documents, so a large corpus does not hold
  -- the seal's locks for long. A member without an approved entry, or any NULL, is a mismatch.
  SELECT jsonb_object_agg(e ->> 'document_id', e) INTO v_by_id
    FROM jsonb_array_elements(a.documents) e;
  IF (SELECT count(DISTINCT s.document_id) <> count(*)
        FROM rag.chunk_sets s WHERE s.chunk_set_id = ANY(p_members)) THEN
    RETURN false;  -- one chunk set per document
  END IF;
  RETURN NOT EXISTS (
       SELECT 1 FROM rag.chunk_sets s
         JOIN rag.documents d ON d.document_id = s.document_id
         -- OFFSET 0: one lookup per member, not one per comparison below
         CROSS JOIN LATERAL (SELECT v_by_id -> s.document_id AS e OFFSET 0) x
        WHERE s.chunk_set_id = ANY(p_members)
          AND NOT coalesce(
                e ->> 'sha256' = s.source_sha256
            AND e ->> 'sha256' = d.source_sha256
            AND (e -> 'edition') = coalesce(to_jsonb(s.edition), 'null'::jsonb)
            AND (e -> 'edition') = coalesce(d.metadata -> 'edition', 'null'::jsonb)
            AND e ->> 'parser_key' = s.parser_key
            AND e ->> 'parser_key' = a.binding -> 'parsers' ->> (e ->> 'mime')
            AND s.chunking_hash = a.binding ->> 'chunking_hash'
            AND s.strategy = a.build #>> '{chunking,strategy}'
            AND e ->> 'mime' = d.mime
            AND (e -> 'title') = coalesce(to_jsonb(d.title), 'null'::jsonb)
            AND (e -> 'source_url') = coalesce(to_jsonb(d.source_url), 'null'::jsonb)
            AND (e -> 'metadata') = d.metadata
            AND starts_with(e ->> 'input_ref', a.binding ->> 'namespace')
            AND right(d.raw_uri, length(e ->> 'input_ref') + 1) = '/' || (e ->> 'input_ref')
            AND d.admission = 'ADMITTED', false));
END $$;

REVOKE ALL ON FUNCTION rag.approval_binds_index(rag.seal_approvals, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION rag.approval_covers_members(rag.seal_approvals, text[]) FROM PUBLIC;

-- The seal of 0005, with the recorded approval compared with the data it seals.
CREATE OR REPLACE FUNCTION rag.seal_index(
  p_index_id text, p_binding_sha256 text, p_members text[], p_run uuid
) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, rag, public, pg_temp AS $$
DECLARE
  v_members text[];
  v_digest text;
  v_now timestamptz;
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
      RETURN 'REUSED';  -- nothing changes: the seal it repeats was approved when it happened
    END IF;
    RAISE EXCEPTION 'INDEX_SEALED' USING ERRCODE = 'SL409';
  END IF;
  IF r.state <> 'BUILDING' THEN
    RAISE EXCEPTION 'INDEX_%', r.state USING ERRCODE = 'SL409';
  END IF;
  -- The approval authority's record, compared with the stored data at the time of this decision
  -- (after every lock wait).
  -- Each step narrows the same candidate set (no session state: nothing the caller could prepare).
  v_now := clock_timestamp();
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int
     AND a.binding IS NOT NULL AND a.build IS NOT NULL;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_MISSING' USING ERRCODE = 'SL403';
  END IF;
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int
     AND a.binding IS NOT NULL AND a.build IS NOT NULL
     AND rag.approval_binds_index(a, p_index_id);
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_BINDING' USING ERRCODE = 'SL403';
  END IF;
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int
     AND a.binding IS NOT NULL AND a.build IS NOT NULL
     AND rag.approval_binds_index(a, p_index_id)
     AND v_now >= a.not_before AND v_now < a.not_after;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_EXPIRED' USING ERRCODE = 'SL403';
  END IF;
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int
     AND a.binding IS NOT NULL AND a.build IS NOT NULL
     AND rag.approval_binds_index(a, p_index_id)
     AND v_now >= a.not_before AND v_now < a.not_after
     AND rag.approval_covers_members(a, v_members);
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_SCOPE' USING ERRCODE = 'SL403';
  END IF;
  INSERT INTO rag.index_members (index_id, chunk_set_id, added_run)
    SELECT p_index_id, m, p_run FROM unnest(v_members) m ON CONFLICT DO NOTHING;
  UPDATE rag.indexes SET state = 'SEALED', member_digest = v_digest WHERE index_id = p_index_id;
  RETURN 'SEALED';
END $$;
REVOKE ALL ON FUNCTION rag.seal_index(text, text, text[], uuid) FROM PUBLIC;

-- Phase 9C F1-D closure (round 5): the seal compares the whole object key of every member's
-- location with the approved key, not the tail of raw_uri. Never edit after it was applied; add a
-- new migration.
--
-- 0006 accepted a document row whose raw_uri merely ended with '/' || <approved key>: a key with
-- another prefix in the same store (gs://b/archive/raw/x.html for raw/x.html), or an empty or
-- percent-encoded segment before the key, sealed.
--
-- Object key contract (the same for the authority, the ELT job and the database):
-- * An object key is the signed input_ref of a document (the signed manifest_key for the
--   manifest): segments [A-Za-z0-9][A-Za-z0-9._-]* joined by '/', at most 400 characters. Keys are
--   compared byte for byte, never decoded or normalised; the grammar has no character a store
--   encodes, so one key names one object.
-- * A stored location is <store root> '/' <key>, as the blob stores write it: gs://<bucket>/<key>
--   (a bucket name has no '/', so everything after it is the object key) or the file: URI of a
--   local store directory followed by the key.
-- * The store root (bucket or directory) is deployment configuration, outside the signed
--   contract. The seal takes it from the run it is given: that run's manifest URI less
--   '/' || <signed manifest key>, for a run that read the signed manifest bytes. The root must be
--   exactly gs://<bucket> or a file:/// URI; otherwise, or without such a run, there is no root.
-- * rag.seal_index requires, for every member's document, raw_uri = <root> '/' <approved key>
--   exactly, with the approved key well-formed and inside the approved namespace; otherwise
--   DENY_APPROVAL_SCOPE. Everything else of 0006 is unchanged; the comparison runs in the seal's
--   transaction after its locks (the member documents are held FOR UPDATE).

-- A well-formed object key (the grammar of admission.OBJECT_KEY and the manifest's raw_key).
CREATE FUNCTION rag.is_object_key(p_key text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
  SELECT length(p_key) <= 400
     AND p_key COLLATE "C" ~ '^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$'
$$;

-- The store root of a manifest location and its object key; NULL when the location does not end
-- with exactly '/' || key or what remains is not a store root.
CREATE FUNCTION rag.store_root(p_manifest_uri text, p_manifest_key text) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, rag AS $$
  SELECT x.root
    FROM (SELECT left(p_manifest_uri, length(p_manifest_uri) - length(p_manifest_key) - 1) AS root) x
   WHERE rag.is_object_key(p_manifest_key)
     AND length(p_manifest_uri) > length(p_manifest_key) + 1
     AND right(p_manifest_uri, length(p_manifest_key) + 1) = '/' || p_manifest_key
     AND (x.root COLLATE "C" ~ '^gs://[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]$'
          OR x.root COLLATE "C" ~ '^file:///[^?#]*[^/?#]$')
$$;

-- 0006's member comparison, with the exact location: raw_uri = p_root || '/' || approved key.
CREATE FUNCTION rag.approval_covers_members(
  a rag.seal_approvals, p_members text[], p_root text
) RETURNS boolean
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, rag, public AS $$
DECLARE
  v_by_id jsonb;
BEGIN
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
            AND rag.is_object_key(e ->> 'input_ref')
            AND starts_with(e ->> 'input_ref', a.binding ->> 'namespace')
            AND d.raw_uri = p_root || '/' || (e ->> 'input_ref')
            AND d.admission = 'ADMITTED', false));
END $$;

REVOKE ALL ON FUNCTION rag.is_object_key(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION rag.store_root(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION rag.approval_covers_members(rag.seal_approvals, text[], text) FROM PUBLIC;

-- The seal of 0006, with the store root taken from the given run.
CREATE OR REPLACE FUNCTION rag.seal_index(
  p_index_id text, p_binding_sha256 text, p_members text[], p_run uuid
) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, rag, public, pg_temp AS $$
DECLARE
  v_members text[];
  v_digest text;
  v_now timestamptz;
  v_root text;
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
  -- The store the run read the signed manifest from (NULL: no member location can match).
  SELECT rag.store_root(g.manifest_uri, r.binding ->> 'manifest_key') INTO v_root
    FROM rag.ingestion_runs g
   WHERE g.run_id = p_run AND g.manifest_sha256 = r.binding ->> 'manifest_sha256';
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
     AND rag.approval_covers_members(a, v_members, v_root);
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_SCOPE' USING ERRCODE = 'SL403';
  END IF;
  INSERT INTO rag.index_members (index_id, chunk_set_id, added_run)
    SELECT p_index_id, m, p_run FROM unnest(v_members) m ON CONFLICT DO NOTHING;
  UPDATE rag.indexes SET state = 'SEALED', member_digest = v_digest WHERE index_id = p_index_id;
  RETURN 'SEALED';
END $$;
REVOKE ALL ON FUNCTION rag.seal_index(text, text, text[], uuid) FROM PUBLIC;

-- The suffix comparison of 0006 is no longer used by anything.
DROP FUNCTION rag.approval_covers_members(rag.seal_approvals, text[]);

-- Phase 9C F1-D closure (round 6): every seal names the ingestion run that built the index under
-- the approval, also a seal of an empty member set, and the run keeps its identity. Never edit
-- after it was applied; add a new migration.
--
-- 0007 looked the run up by run ID and manifest digest only, to find the store root: a run of
-- another index or pipeline configuration, a finished run, or a run the ELT role rewrote before or
-- after the seal was accepted, and an empty member set sealed without any run.
--
-- Ingestion run contract at the seal. The approval record (written by the approval authority,
-- append-only) is the reference; the run row is written by the ELT role, so its values are
-- compared, never trusted:
--   run_id                 p_run, an existing row, held FOR SHARE before any check (with the
--                          revocations, index, chunk sets and documents of 0004)
--   index_id               = the index of the approval (= p_index_id)
--   manifest_sha256        = binding.manifest_sha256 of the approval
--   manifest_uri           = <store root> '/' binding.manifest_key of the approval, the root exactly
--                            gs://<bucket> or a file:/// directory (rag.store_root, 0007)
--   pipeline_config_hash   = binding.pipeline_config_hash of the approval
--   status, finished_at    RUNNING and NULL: the job seals before it finishes its run
-- rag.seal_index checks it in the BUILDING branch, after the locks, the approval's binding and its
-- window, before the members, whatever the member set: otherwise DENY_APPROVAL_RUN (SL403). The
-- members are then located under that run's store root (0007). A repeated seal of the same member
-- set (REUSED) changes nothing and needs no run, as before.
--
-- Run lifecycle, for every writer: a run starts RUNNING without finished_at; run_id, started_at,
-- manifest_uri, manifest_sha256, pipeline_config_hash and index_id never change; it finishes once
-- (RUNNING -> SUCCEEDED, PARTIAL or FAILED, with finished_at); a finished run does not change. A run
-- a member of a sealed index names cannot be deleted (the foreign key's SET NULL is refused by
-- rag.index_members_frozen, 0003); an empty index has no member row and so names no run.

CREATE FUNCTION rag.ingestion_run_lifecycle() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status IS DISTINCT FROM 'RUNNING' OR NEW.finished_at IS NOT NULL THEN
      RAISE EXCEPTION 'a run starts RUNNING' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.run_id <> OLD.run_id OR NEW.started_at <> OLD.started_at
     OR NEW.manifest_uri <> OLD.manifest_uri OR NEW.manifest_sha256 <> OLD.manifest_sha256
     OR NEW.pipeline_config_hash <> OLD.pipeline_config_hash
     OR NEW.index_id IS DISTINCT FROM OLD.index_id THEN
    RAISE EXCEPTION 'the identity of run % is immutable', OLD.run_id USING ERRCODE = 'check_violation';
  END IF;
  IF OLD.status <> 'RUNNING' THEN
    IF NEW.status <> OLD.status OR NEW.finished_at IS DISTINCT FROM OLD.finished_at
       OR NEW.counts <> OLD.counts THEN
      RAISE EXCEPTION 'run % is finished', OLD.run_id USING ERRCODE = 'check_violation';
    END IF;
  ELSIF (NEW.status = 'RUNNING') <> (NEW.finished_at IS NULL) THEN
    RAISE EXCEPTION 'a run has finished_at exactly when it is finished' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ingestion_runs_lifecycle BEFORE INSERT OR UPDATE ON rag.ingestion_runs
  FOR EACH ROW EXECUTE FUNCTION rag.ingestion_run_lifecycle();

-- The store root of p_run when that run is the approved build of the approval's index and still in
-- progress; NULL otherwise (no row, another index, manifest, configuration or store, finished).
CREATE FUNCTION rag.approved_run_root(a rag.seal_approvals, p_run uuid) RETURNS text
LANGUAGE sql STABLE SET search_path = pg_catalog, rag, public AS $$
  SELECT rag.store_root(g.manifest_uri, a.binding ->> 'manifest_key')
    FROM rag.ingestion_runs g
   WHERE g.run_id = p_run
     AND g.index_id = a.index_id
     AND g.manifest_sha256 = a.binding ->> 'manifest_sha256'
     AND g.pipeline_config_hash = a.binding ->> 'pipeline_config_hash'
     AND g.status = 'RUNNING' AND g.finished_at IS NULL
$$;
REVOKE ALL ON FUNCTION rag.approved_run_root(rag.seal_approvals, uuid) FROM PUBLIC;

-- The seal of 0007, with the run held and bound to the approval for every member set.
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
  -- The run after the content (a writer of the run waits for the seal, or committed before it).
  PERFORM 1 FROM rag.ingestion_runs WHERE run_id = p_run FOR SHARE;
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
     AND rag.approved_run_root(a, p_run) IS NOT NULL;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_RUN' USING ERRCODE = 'SL403';
  END IF;
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int
     AND a.binding IS NOT NULL AND a.build IS NOT NULL
     AND rag.approval_binds_index(a, p_index_id)
     AND v_now >= a.not_before AND v_now < a.not_after
     AND rag.approved_run_root(a, p_run) IS NOT NULL
     AND rag.approval_covers_members(a, v_members, rag.approved_run_root(a, p_run));
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_SCOPE' USING ERRCODE = 'SL403';
  END IF;
  INSERT INTO rag.index_members (index_id, chunk_set_id, added_run)
    SELECT p_index_id, m, p_run FROM unnest(v_members) m ON CONFLICT DO NOTHING;
  UPDATE rag.indexes SET state = 'SEALED', member_digest = v_digest WHERE index_id = p_index_id;
  RETURN 'SEALED';
END $$;
REVOKE ALL ON FUNCTION rag.seal_index(text, text, text[], uuid) FROM PUBLIC;

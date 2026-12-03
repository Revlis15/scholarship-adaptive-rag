-- Phase 9C approval boundary (F1-A, round 3): the seal requires an approval that only an
-- independent approval authority can record. Never edit after it was applied; add a new migration.
--
-- * rag.seal_approvals: one row per verified owner approval for one index. The approval authority
--   (`sarag-job approve-seal`, its own database role, bootstrap_runtime_roles approver_role)
--   verifies the signed allowlist (Ed25519 signature with a trusted key, manifest bytes digest,
--   pipeline configuration, index binding, epoch, validity window, revocations) and records:
--   the index, its binding digest, the allowlist ID, epoch and signed digest, the key, the
--   validity window and the approved documents (ID, bytes digest, edition). Append-only: no
--   UPDATE, DELETE or TRUNCATE (an approval is never moved to another index or extended); the
--   recording role and time are set by the database.
-- * Runtime roles (the ELT role in particular) cannot write it: the grants are revoked here (also
--   default privileges that would have applied to this new table) and by bootstrap_runtime_roles,
--   whose leak check refuses them, and the ELT role is never a member of the approver role.
-- * rag.seal_index now also requires, at the seal, after its locks: an approval row for exactly
--   this index, binding digest, allowlist ID and epoch, whose window is open at clock_timestamp()
--   (the time of the decision, not of the transaction start), and which covers every member chunk
--   set's document (ID, bytes digest, edition). Revocations stay checked first. Otherwise SL403
--   with DENY_APPROVAL_MISSING, DENY_EXPIRED or DENY_APPROVAL_SCOPE. Locks, binding, member digest
--   and content checks (0004) are unchanged; a failed seal leaves nothing (one transaction).

CREATE TABLE rag.seal_approvals (
  approval_id bigserial PRIMARY KEY,
  index_id text NOT NULL CHECK (index_id ~ '^[A-Za-z0-9._-]{1,80}$'),
  binding_sha256 text NOT NULL CHECK (binding_sha256 ~ '^[0-9a-f]{64}$'),
  allowlist_id text NOT NULL CHECK (length(allowlist_id) BETWEEN 1 AND 100),
  approval_epoch integer NOT NULL CHECK (approval_epoch >= 1),
  allowlist_sha256 text NOT NULL CHECK (allowlist_sha256 ~ '^[0-9a-f]{64}$'),
  key_id text NOT NULL CHECK (length(key_id) BETWEEN 1 AND 100),
  not_before timestamptz NOT NULL,
  not_after timestamptz NOT NULL,
  documents jsonb NOT NULL CHECK (jsonb_typeof(documents) = 'array'),
  recorded_by name NOT NULL DEFAULT current_user,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  CHECK (not_after > not_before),
  UNIQUE (index_id, allowlist_sha256)
);

CREATE FUNCTION rag.seal_approval_recorded() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.recorded_by := current_user;  -- never what the writer claims
  NEW.recorded_at := now();
  IF EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.documents) e
              WHERE jsonb_typeof(e) <> 'object'
                 OR NOT (e ? 'document_id' AND e ? 'sha256' AND e ? 'edition')
                 OR jsonb_typeof(e -> 'document_id') <> 'string'
                 OR NOT ((e ->> 'sha256') ~ '^[0-9a-f]{64}$')) THEN
    RAISE EXCEPTION 'invalid approved documents' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER seal_approvals_recorded BEFORE INSERT ON rag.seal_approvals
  FOR EACH ROW EXECUTE FUNCTION rag.seal_approval_recorded();
CREATE TRIGGER seal_approvals_append_only BEFORE UPDATE OR DELETE ON rag.seal_approvals
  FOR EACH ROW EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER seal_approvals_no_truncate BEFORE TRUNCATE ON rag.seal_approvals
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();

-- The seal of 0004, plus the recorded approval at the decision point.
CREATE OR REPLACE FUNCTION rag.seal_index(
  p_index_id text, p_binding_sha256 text, p_members text[], p_run uuid
) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, rag, public AS $$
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
  -- The approval authority's record, at the time of this decision (after every lock wait).
  v_now := clock_timestamp();
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_MISSING' USING ERRCODE = 'SL403';
  END IF;
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int
     AND v_now >= a.not_before AND v_now < a.not_after;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_EXPIRED' USING ERRCODE = 'SL403';
  END IF;
  PERFORM 1 FROM rag.seal_approvals a
   WHERE a.index_id = p_index_id AND a.binding_sha256 = r.binding_sha256
     AND a.allowlist_id = r.binding ->> 'allowlist_id'
     AND a.approval_epoch = (r.binding ->> 'approval_epoch')::int
     AND v_now >= a.not_before AND v_now < a.not_after
     AND NOT EXISTS (
       SELECT 1 FROM rag.chunk_sets s
        WHERE s.chunk_set_id = ANY(v_members)
          AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(a.documents) e
                           WHERE e ->> 'document_id' = s.document_id
                             AND e ->> 'sha256' = s.source_sha256
                             AND (e -> 'edition') IS NOT DISTINCT FROM coalesce(to_jsonb(s.edition), 'null'::jsonb)));
  IF NOT FOUND THEN
    RAISE EXCEPTION 'DENY_APPROVAL_SCOPE' USING ERRCODE = 'SL403';
  END IF;
  INSERT INTO rag.index_members (index_id, chunk_set_id, added_run)
    SELECT p_index_id, m, p_run FROM unnest(v_members) m ON CONFLICT DO NOTHING;
  UPDATE rag.indexes SET state = 'SEALED', member_digest = v_digest WHERE index_id = p_index_id;
  RETURN 'SEALED';
END $$;
REVOKE ALL ON FUNCTION rag.seal_index(text, text, text[], uuid) FROM PUBLIC;

-- No role but the owner writes the approvals directly; the approver role gets INSERT and SELECT
-- from bootstrap_runtime_roles. Default privileges of schema rag may already have granted runtime
-- roles write access to this new table: revoke it.
DO $$
DECLARE
  g record;
BEGIN
  FOR g IN
    SELECT DISTINCT CASE WHEN a.grantee = 0 THEN 'PUBLIC' ELSE a.grantee::regrole::text END AS grantee
      FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) a
     WHERE c.oid IN ('rag.seal_approvals'::regclass, 'rag.seal_approvals_approval_id_seq'::regclass)
       AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'USAGE')
       AND a.grantee <> c.relowner
  LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON rag.seal_approvals FROM %s', g.grantee);
    EXECUTE format('REVOKE ALL ON SEQUENCE rag.seal_approvals_approval_id_seq FROM %s', g.grantee);
  END LOOP;
END $$;

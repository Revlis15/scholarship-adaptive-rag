-- Phase 9C remediation (C1-C4, C6). Never edit after it was applied; add a new migration instead.
--
-- * Index identity (C1): an index carries the binding it was built under (corpus, configuration,
--   manifest digest, pipeline build, approval) and its digest. It is BUILDING while the ELT job
--   runs, SEALED once with the digest of its exact member set, and QUARANTINED when its approval
--   was revoked during the build. Indexes created before this migration are LEGACY: they have no
--   provenance, are never served and can never be appended to or approved automatically.
-- * Live approval revocation (C6): rag.approval_revocations is append-only. A row can only deny
--   more (raise the epoch floor or revoke one allowlist), so the job and the API read it as the
--   policy in force, checked before every document read, before the index commit and per request.
-- * Policy generation (C4): any change of a document's admission, an index state or a revocation
--   bumps rag.policy_state.generation; the API rebuilds its caches when it changes.
-- * Parse artifact digest and provenance-bound chunk sets (C3).
-- * Shared, durable dispatch consumption (C2): replay.assertions, written by the API through its
--   own minimal role (see bootstrap_runtime_roles, replay_role).

ALTER TABLE rag.indexes
  ADD COLUMN binding jsonb,
  ADD COLUMN binding_sha256 text CHECK (binding_sha256 ~ '^[0-9a-f]{64}$'),
  ADD COLUMN state text NOT NULL DEFAULT 'LEGACY'
    CHECK (state IN ('LEGACY', 'BUILDING', 'SEALED', 'QUARANTINED')),
  ADD COLUMN member_digest text CHECK (member_digest ~ '^[0-9a-f]{64}$'),
  ADD COLUMN sealed_at timestamptz;
-- Existing rows stay LEGACY; new rows start BUILDING and must carry a binding.
ALTER TABLE rag.indexes ALTER COLUMN state SET DEFAULT 'BUILDING';
ALTER TABLE rag.indexes ADD CONSTRAINT indexes_binding_present
  CHECK (state = 'LEGACY' OR (binding IS NOT NULL AND binding_sha256 IS NOT NULL));

-- The digest of an index's member set: SHA-256 of the sorted chunk set IDs joined by ','.
CREATE FUNCTION rag.member_digest(p_index text) RETURNS text LANGUAGE sql STABLE AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(chunk_set_id, ',' ORDER BY chunk_set_id COLLATE "C"), ''),
                                  'UTF8')), 'hex')
  FROM rag.index_members WHERE index_id = p_index
$$;

-- Members change only while their index is BUILDING (sealed, legacy and quarantined are frozen).
CREATE FUNCTION rag.index_members_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  v_index text := CASE WHEN TG_OP = 'DELETE' THEN OLD.index_id ELSE NEW.index_id END;
  v_state text;
BEGIN
  SELECT state INTO v_state FROM rag.indexes WHERE index_id = v_index;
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
CREATE TRIGGER index_members_frozen BEFORE INSERT OR UPDATE OR DELETE ON rag.index_members
  FOR EACH ROW EXECUTE FUNCTION rag.index_members_frozen();

-- Index rows: the binding never changes; BUILDING -> SEALED (with the exact member digest) or
-- QUARANTINED; SEALED -> QUARANTINED; LEGACY -> QUARANTINED. Nothing else.
CREATE FUNCTION rag.index_lifecycle() RETURNS trigger LANGUAGE plpgsql AS $$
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
    IF NEW.member_digest IS DISTINCT FROM OLD.member_digest
       OR NEW.sealed_at IS DISTINCT FROM OLD.sealed_at THEN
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
    NEW.sealed_at := now();
    RETURN NEW;
  END IF;
  IF NEW.state = 'QUARANTINED' AND OLD.state IN ('BUILDING', 'SEALED', 'LEGACY') THEN
    IF NEW.member_digest IS DISTINCT FROM OLD.member_digest THEN
      RAISE EXCEPTION 'quarantine keeps the member digest' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'index % cannot go from % to %', OLD.index_id, OLD.state, NEW.state
    USING ERRCODE = 'check_violation';
END $$;
CREATE TRIGGER index_lifecycle BEFORE UPDATE OR DELETE ON rag.indexes
  FOR EACH ROW EXECUTE FUNCTION rag.index_lifecycle();

-- Policy generation: one row, bumped by every change the API must not serve from a stale cache.
CREATE TABLE rag.policy_state (
  id boolean PRIMARY KEY DEFAULT true CHECK (id),
  generation bigint NOT NULL DEFAULT 1
);
INSERT INTO rag.policy_state (id, generation) VALUES (true, 1);
CREATE FUNCTION rag.bump_policy_generation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE rag.policy_state SET generation = generation + 1 WHERE id;
  RETURN NULL;
END $$;
CREATE TRIGGER documents_policy_generation
  AFTER UPDATE OF admission ON rag.documents
  FOR EACH ROW WHEN (OLD.admission IS DISTINCT FROM NEW.admission)
  EXECUTE FUNCTION rag.bump_policy_generation();
CREATE TRIGGER documents_deleted_policy_generation AFTER DELETE ON rag.documents
  FOR EACH STATEMENT EXECUTE FUNCTION rag.bump_policy_generation();
CREATE TRIGGER indexes_policy_generation
  AFTER UPDATE OF state ON rag.indexes
  FOR EACH ROW WHEN (OLD.state IS DISTINCT FROM NEW.state)
  EXECUTE FUNCTION rag.bump_policy_generation();

-- Append-only revocations of ELT approvals (C6). Deny-only: an epoch floor or one allowlist ID.
CREATE TABLE rag.approval_revocations (
  revocation_id bigserial PRIMARY KEY,
  kind text NOT NULL CHECK (kind IN ('EPOCH_FLOOR', 'ALLOWLIST')),
  value text NOT NULL CHECK (
    (kind = 'EPOCH_FLOOR' AND value ~ '^[1-9][0-9]{0,8}$')
    OR (kind = 'ALLOWLIST' AND length(value) BETWEEN 1 AND 100)
  ),
  reason text CHECK (reason IS NULL OR length(reason) <= 200),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION rag.append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'check_violation';
END $$;
CREATE TRIGGER approval_revocations_append_only
  BEFORE UPDATE OR DELETE ON rag.approval_revocations
  FOR EACH ROW EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER approval_revocations_no_truncate BEFORE TRUNCATE ON rag.approval_revocations
  FOR EACH STATEMENT EXECUTE FUNCTION rag.append_only();
CREATE TRIGGER approval_revocations_policy_generation
  AFTER INSERT ON rag.approval_revocations
  FOR EACH STATEMENT EXECUTE FUNCTION rag.bump_policy_generation();

-- C3: the digest of each parse artifact, checked before the artifact is reused.
ALTER TABLE rag.parsed_documents
  ADD COLUMN artifact_sha256 text CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$');

-- C3: a chunk set belongs to one document edition; equal bytes of another source get their own.
ALTER TABLE rag.chunk_sets ADD COLUMN edition text CHECK (edition IS NULL OR length(edition) <= 200);
ALTER TABLE rag.chunk_sets DROP CONSTRAINT chunk_sets_source_sha256_parser_key_chunking_hash_key;
CREATE UNIQUE INDEX chunk_sets_provenance ON rag.chunk_sets
  (document_id, source_sha256, parser_key, chunking_hash, coalesce(edition, ''));
-- Exact source locators (block/cell, page/bbox, unit) of an imported sanitized document.
ALTER TABLE rag.chunks ADD COLUMN source_locators jsonb
  CHECK (source_locators IS NULL OR jsonb_typeof(source_locators) = 'array');

-- C2: one consumption per assertion (jti) and per dispatched reservation (rid), for every API
-- instance and across restarts. Rows expire with their assertion and may then be removed.
CREATE SCHEMA IF NOT EXISTS replay;
CREATE TABLE replay.assertions (
  jti text PRIMARY KEY CHECK (length(jti) BETWEEN 16 AND 128),
  rid uuid UNIQUE,
  principal text NOT NULL CHECK (length(principal) BETWEEN 1 AND 320),
  body_sha256 text CHECK (body_sha256 ~ '^[0-9a-f]{64}$'),
  generation text CHECK (generation IS NULL OR length(generation) <= 32),
  expires_at timestamptz NOT NULL,
  consumed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX replay_assertions_expiry ON replay.assertions (expires_at);

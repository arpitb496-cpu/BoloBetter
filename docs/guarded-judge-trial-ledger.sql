-- PROPOSAL ONLY. Not a migration; do not execute without a separate review,
-- an isolated PostgreSQL/Supabase verification, and explicit owner approval.
-- This ledger is independent of the older Phase 7 quota and is never initialized
-- by an API request. No budget is created by installing this schema.
--
-- Supabase references (reviewed 2026-12-28):
-- https://supabase.com/docs/guides/api/securing-your-api
-- https://supabase.com/changelog/45329-breaking-change-tables-not-exposed-to-data-and-graphql-api-automatically
-- Keep bb_judge_trial_private out of the exposed Data API schemas. Apply as a
-- database administrator (postgres), never as service_role. Verify actual
-- privileges and PostgREST role context in an isolated test project first.

BEGIN;

CREATE SCHEMA bb_judge_trial_private;
REVOKE ALL ON SCHEMA bb_judge_trial_private FROM PUBLIC, anon, authenticated, service_role;

CREATE TABLE bb_judge_trial_private.campaign_grants (
  campaign_id UUID PRIMARY KEY,
  code_digest TEXT NOT NULL UNIQUE
    CHECK (code_digest OPERATOR(pg_catalog.~) '^[0-9a-f]{64}$'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.clock_timestamp(),
  expires_at TIMESTAMPTZ NOT NULL,
  UNIQUE (campaign_id, code_digest),
  CHECK (
    expires_at > created_at
    AND expires_at <= created_at + INTERVAL '24 hours'
  )
);

CREATE TABLE bb_judge_trial_private.reservations (
  campaign_id UUID NOT NULL,
  operation TEXT NOT NULL CHECK (operation IN ('stt', 'translation')),
  code_digest TEXT NOT NULL
    CHECK (code_digest OPERATOR(pg_catalog.~) '^[0-9a-f]{64}$'),
  ip_digest TEXT NOT NULL
    CHECK (ip_digest OPERATOR(pg_catalog.~) '^[0-9a-f]{64}$'),
  fingerprint_digest TEXT NOT NULL
    CHECK (fingerprint_digest OPERATOR(pg_catalog.~) '^[0-9a-f]{64}$'),
  reserved_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.clock_timestamp(),
  requires_operation TEXT GENERATED ALWAYS AS (
    CASE WHEN operation = 'translation' THEN 'stt'::TEXT ELSE NULL::TEXT END
  ) STORED,
  -- Hard maximum: globally one row per operation per approved campaign.
  PRIMARY KEY (campaign_id, operation),
  UNIQUE (campaign_id, operation, code_digest, ip_digest, fingerprint_digest),
  FOREIGN KEY (campaign_id, code_digest)
    REFERENCES bb_judge_trial_private.campaign_grants (campaign_id, code_digest),
  -- A translation can only follow an STT reservation for the same grant,
  -- code, IP and request fingerprint. For STT, requires_operation is NULL.
  FOREIGN KEY (campaign_id, requires_operation, code_digest, ip_digest, fingerprint_digest)
    REFERENCES bb_judge_trial_private.reservations
      (campaign_id, operation, code_digest, ip_digest, fingerprint_digest)
);

ALTER TABLE bb_judge_trial_private.campaign_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE bb_judge_trial_private.reservations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE bb_judge_trial_private.campaign_grants FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON TABLE bb_judge_trial_private.reservations FROM PUBLIC, anon, authenticated, service_role;

-- No RLS table policies: all data access is intentionally confined to the
-- database administrator and narrow private definer routines. The service
-- credential has no direct table privileges. No user or raw data is stored.
CREATE FUNCTION bb_judge_trial_private.deny_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
BEGIN
  RAISE EXCEPTION 'Judge campaign ledger is append-only';
END;
$$;
REVOKE ALL ON FUNCTION bb_judge_trial_private.deny_mutation()
  FROM PUBLIC, anon, authenticated, service_role;

CREATE TRIGGER campaign_grants_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON bb_judge_trial_private.campaign_grants
FOR EACH STATEMENT EXECUTE FUNCTION bb_judge_trial_private.deny_mutation();
CREATE TRIGGER reservations_append_only
BEFORE UPDATE OR DELETE OR TRUNCATE ON bb_judge_trial_private.reservations
FOR EACH STATEMENT EXECUTE FUNCTION bb_judge_trial_private.deny_mutation();

-- Definer privilege is deliberate: service_role receives only RPC execution,
-- never table access. Helpers reside in an unexposed private schema. For the
-- server-only PostgREST context, require SET ROLE service_role (not auth.uid(),
-- which describes signed-in humans and is not the server identity).
CREATE FUNCTION bb_judge_trial_private.reserve(
  p_campaign_id UUID,
  p_operation TEXT,
  p_code_digest TEXT,
  p_ip_digest TEXT,
  p_fingerprint_digest TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  grant_row bb_judge_trial_private.campaign_grants%ROWTYPE;
  now_at TIMESTAMPTZ;
BEGIN
  IF pg_catalog.current_setting('role', true) IS DISTINCT FROM 'service_role'
     OR p_campaign_id IS NULL
     OR p_operation IS NULL OR p_operation NOT IN ('stt', 'translation')
     OR p_code_digest IS NULL OR p_code_digest OPERATOR(pg_catalog.!~) '^[0-9a-f]{64}$'
     OR p_ip_digest IS NULL OR p_ip_digest OPERATOR(pg_catalog.!~) '^[0-9a-f]{64}$'
     OR p_fingerprint_digest IS NULL OR p_fingerprint_digest OPERATOR(pg_catalog.!~) '^[0-9a-f]{64}$'
  THEN
    RETURN FALSE;
  END IF;

  -- Serialize every reservation against the same campaign, including across
  -- cold starts and separate Vercel processes. The PK is the hard second guard.
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended('bb-judge-trial:' || p_campaign_id::TEXT, 0)
  );

  SELECT * INTO grant_row
  FROM bb_judge_trial_private.campaign_grants
  WHERE campaign_id = p_campaign_id;
  IF NOT FOUND THEN
    RETURN FALSE;
  END IF;

  -- Evaluate actual wall time after waiting on the lock.
  now_at := pg_catalog.clock_timestamp();
  IF grant_row.code_digest IS DISTINCT FROM p_code_digest
     OR now_at < grant_row.created_at OR now_at >= grant_row.expires_at
  THEN
    RETURN FALSE;
  END IF;

  IF EXISTS (
    SELECT 1 FROM bb_judge_trial_private.reservations
    WHERE campaign_id = p_campaign_id AND operation = p_operation
  ) THEN
    RETURN FALSE;
  END IF;

  IF p_operation = 'translation' AND NOT EXISTS (
    SELECT 1 FROM bb_judge_trial_private.reservations
    WHERE campaign_id = p_campaign_id AND operation = 'stt'
      AND code_digest = p_code_digest
      AND ip_digest = p_ip_digest
      AND fingerprint_digest = p_fingerprint_digest
  ) THEN
    RETURN FALSE;
  END IF;

  -- Re-check expiration before insertion, then consume irrevocably. If an
  -- upstream request fails or times out, the reservation remains consumed.
  IF pg_catalog.clock_timestamp() >= grant_row.expires_at THEN
    RETURN FALSE;
  END IF;

  INSERT INTO bb_judge_trial_private.reservations
    (campaign_id, operation, code_digest, ip_digest, fingerprint_digest)
  VALUES (p_campaign_id, p_operation, p_code_digest, p_ip_digest, p_fingerprint_digest)
  ON CONFLICT (campaign_id, operation) DO NOTHING;

  RETURN FOUND;
END;
$$;

CREATE FUNCTION bb_judge_trial_private.status(p_campaign_id UUID)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  grant_row bb_judge_trial_private.campaign_grants%ROWTYPE;
  now_at TIMESTAMPTZ := pg_catalog.clock_timestamp();
BEGIN
  IF pg_catalog.current_setting('role', true) IS DISTINCT FROM 'service_role'
     OR p_campaign_id IS NULL
  THEN
    RETURN 'unavailable';
  END IF;
  SELECT * INTO grant_row
  FROM bb_judge_trial_private.campaign_grants
  WHERE campaign_id = p_campaign_id;

  IF NOT FOUND OR now_at < grant_row.created_at OR now_at >= grant_row.expires_at THEN
    RETURN 'unavailable';
  END IF;

  -- Once STT is reserved, no new submission is available. The one translation
  -- may still occur within the same in-flight request and unexpired grant.
  IF EXISTS (
    SELECT 1 FROM bb_judge_trial_private.reservations
    WHERE campaign_id = p_campaign_id AND operation = 'stt'
  ) THEN
    RETURN 'exhausted';
  END IF;
  RETURN 'available';
END;
$$;

REVOKE ALL ON FUNCTION bb_judge_trial_private.reserve(UUID, TEXT, TEXT, TEXT, TEXT)
  FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION bb_judge_trial_private.status(UUID)
  FROM PUBLIC, anon, authenticated, service_role;

-- Public-schema functions are narrowly scoped SECURITY INVOKER wrappers only.
-- Supabase/PostgREST must explicitly expose them for service_role. They never
-- reveal a campaign's secrets, identifiers, counters or reservation contents.
CREATE FUNCTION public.bb_judge_trial_reserve(
  p_campaign_id UUID,
  p_operation TEXT,
  p_code_digest TEXT,
  p_ip_digest TEXT,
  p_fingerprint_digest TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
BEGIN
  IF CURRENT_USER IS DISTINCT FROM 'service_role' THEN
    RETURN FALSE;
  END IF;
  RETURN bb_judge_trial_private.reserve(
    p_campaign_id, p_operation, p_code_digest, p_ip_digest, p_fingerprint_digest
  );
END;
$$;

CREATE FUNCTION public.bb_judge_trial_status(p_campaign_id UUID)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
BEGIN
  IF CURRENT_USER IS DISTINCT FROM 'service_role' THEN
    RETURN 'unavailable';
  END IF;
  RETURN bb_judge_trial_private.status(p_campaign_id);
END;
$$;

REVOKE ALL ON FUNCTION public.bb_judge_trial_reserve(UUID, TEXT, TEXT, TEXT, TEXT)
  FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.bb_judge_trial_status(UUID)
  FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON SCHEMA bb_judge_trial_private TO service_role;
GRANT EXECUTE ON FUNCTION bb_judge_trial_private.reserve(UUID, TEXT, TEXT, TEXT, TEXT)
  TO service_role;
GRANT EXECUTE ON FUNCTION bb_judge_trial_private.status(UUID) TO service_role;
GRANT EXECUTE ON FUNCTION public.bb_judge_trial_reserve(UUID, TEXT, TEXT, TEXT, TEXT)
  TO service_role;
GRANT EXECUTE ON FUNCTION public.bb_judge_trial_status(UUID) TO service_role;

COMMIT;

-- Separate approval/administrator procedure (not executed by this proposal):
--   Insert a fresh campaign UUID, its server-generated high entropy invite
--   HMAC-SHA-256 digest (digest(secret_hex, "judge-code", code ASCII bytes))
--   and a separately approved expiry <=24 hours in
--   bb_judge_trial_private.campaign_grants. Never reuse an old UUID or digest.
--   No client-controlled campaign/grant creation, renewal or reset.
--
-- Before activation, verify in an isolated database with its actual roles:
--   1. No grant -> unavailable and both reserves false.
--   2. anon/authenticated cannot execute either public or private function
--      or select any ledger table. service_role cannot access tables directly.
--   3. Approved service_role grant -> available; wrong code, expired grant,
--      translation before STT and invalid digest each fail.
--   4. Two concurrent STT reservations -> exactly one true; further requests
--      and status exhausted. Translation with changed code/IP/fingerprint
--      fails, one matching translation succeeds; concurrent replay fails.
--   5. Verify both rows retained after upstream failures; UPDATE, DELETE and
--      TRUNCATE fail. Check advisors and actual PostgREST role context.
-- The application MUST fail closed until all checks are performed.

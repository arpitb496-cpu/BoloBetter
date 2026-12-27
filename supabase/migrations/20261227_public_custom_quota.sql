-- Phase 7 Public Custom Audio Quota Schema & Restricted Server-Only RPCs
-- Target: Dedicated Supabase Free project rdavumhknphotgfdhchv (bolobetter-quota)
-- Stores ONLY irreversible HMAC-SHA256 digests and integer counters.
-- Never stores audio bytes, intended scripts, transcripts, or raw IP addresses.

CREATE SCHEMA IF NOT EXISTS bolo_quota;

REVOKE ALL ON SCHEMA bolo_quota FROM PUBLIC;
REVOKE ALL ON SCHEMA bolo_quota FROM anon;
REVOKE ALL ON SCHEMA bolo_quota FROM authenticated;
GRANT USAGE ON SCHEMA bolo_quota TO service_role;

CREATE TABLE IF NOT EXISTS bolo_quota.quota_counters (
    counter_key TEXT PRIMARY KEY,
    count INTEGER NOT NULL DEFAULT 0 CHECK (count >= 0),
    expires_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Owner-mode hard database ceiling: global:reqs can never exceed 1 even if caller passes higher cap.
    CONSTRAINT chk_owner_global_max_one CHECK (counter_key <> 'global:reqs' OR count <= 1)
);

CREATE TABLE IF NOT EXISTS bolo_quota.dedup_keys (
    dedup_key TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dedup_keys_expires_at
    ON bolo_quota.dedup_keys (expires_at);

ALTER TABLE bolo_quota.quota_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE bolo_quota.dedup_keys ENABLE ROW LEVEL SECURITY;

-- Zero RLS policies + explicit revoke: anon and authenticated cannot read or write.
REVOKE ALL ON TABLE bolo_quota.quota_counters FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE bolo_quota.dedup_keys FROM PUBLIC, anon, authenticated;

-- 1. Read-only check whether the global request cap has been reached.
CREATE OR REPLACE FUNCTION public.bb_p7_is_global_exhausted(p_global_max INTEGER)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = bolo_quota, pg_catalog
AS $$
DECLARE
    v_used INTEGER := 0;
    v_effective_max INTEGER := LEAST(1, GREATEST(1, COALESCE(p_global_max, 1)));
BEGIN
    SELECT COALESCE(count, 0)
    INTO v_used
    FROM bolo_quota.quota_counters
    WHERE counter_key = 'global:reqs';

    RETURN COALESCE(v_used, 0) >= v_effective_max;
END;
$$;

-- 2. Throttle repeated invalid access code attempts by hashed IP.
CREATE OR REPLACE FUNCTION public.bb_p7_record_auth_failure(
    p_ip_digest TEXT,
    p_max_failures INTEGER,
    p_window_seconds INTEGER
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = bolo_quota, pg_catalog
AS $$
DECLARE
    v_now TIMESTAMPTZ := NOW();
    v_key TEXT;
    v_existing_count INTEGER := 0;
    v_existing_exp TIMESTAMPTZ := NULL;
    v_next_count INTEGER := 0;
BEGIN
    IF p_ip_digest IS NULL OR p_ip_digest !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Invalid HMAC ip digest format';
    END IF;

    v_key := 'authfail:' || p_ip_digest;
    PERFORM pg_advisory_xact_lock(hashtext('bb_p7_auth:' || p_ip_digest));

    SELECT count, expires_at
    INTO v_existing_count, v_existing_exp
    FROM bolo_quota.quota_counters
    WHERE counter_key = v_key
    FOR UPDATE;

    IF NOT FOUND OR (v_existing_exp IS NOT NULL AND v_existing_exp <= v_now) THEN
        v_next_count := 1;
        INSERT INTO bolo_quota.quota_counters (counter_key, count, expires_at, updated_at)
        VALUES (v_key, v_next_count, v_now + make_interval(secs => GREATEST(1, p_window_seconds)), v_now)
        ON CONFLICT (counter_key) DO UPDATE
            SET count = EXCLUDED.count,
                expires_at = EXCLUDED.expires_at,
                updated_at = EXCLUDED.updated_at;
    ELSE
        v_next_count := v_existing_count + 1;
        UPDATE bolo_quota.quota_counters
        SET count = v_next_count,
            updated_at = v_now
        WHERE counter_key = v_key;
    END IF;

    IF v_next_count > p_max_failures THEN
        RETURN 0;
    END IF;
    RETURN 1;
END;
$$;

-- 3. Atomically enforce dedup, global cap (max 1), code cap (max 1), and IP window (max 1) in one transaction.
CREATE OR REPLACE FUNCTION public.bb_p7_reserve_custom_request(
    p_code_digest TEXT,
    p_ip_digest TEXT,
    p_fingerprint_digest TEXT,
    p_global_max INTEGER,
    p_code_max INTEGER,
    p_ip_max INTEGER,
    p_ip_window_seconds INTEGER,
    p_dedup_ttl_seconds INTEGER
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = bolo_quota, pg_catalog
AS $$
DECLARE
    v_now TIMESTAMPTZ := NOW();
    v_global_key TEXT := 'global:reqs';
    v_code_key TEXT;
    v_ip_key TEXT;
    v_dedup_key TEXT;
    v_effective_global_max INTEGER := LEAST(1, COALESCE(p_global_max, 0));
    v_effective_code_max INTEGER := LEAST(1, COALESCE(p_code_max, 0));
    v_effective_ip_max INTEGER := LEAST(1, COALESCE(p_ip_max, 0));
    v_global_cur INTEGER := 0;
    v_code_cur INTEGER := 0;
    v_ip_cur INTEGER := 0;
    v_ip_exp TIMESTAMPTZ := NULL;
    v_ip_expired BOOLEAN := TRUE;
    v_next_global INTEGER := 0;
    v_next_code INTEGER := 0;
    v_next_ip INTEGER := 0;
BEGIN
    IF p_code_digest IS NULL OR p_code_digest !~ '^[0-9a-f]{64}$'
       OR p_ip_digest IS NULL OR p_ip_digest !~ '^[0-9a-f]{64}$'
       OR p_fingerprint_digest IS NULL OR p_fingerprint_digest !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Invalid HMAC digest parameter format';
    END IF;

    IF v_effective_global_max < 1 OR v_effective_code_max < 1 OR v_effective_ip_max < 1 THEN
        RAISE EXCEPTION 'Owner-mode quota caps must be >= 1';
    END IF;

    v_code_key := 'code:' || p_code_digest;
    v_ip_key := 'ip:' || p_ip_digest;
    v_dedup_key := 'dedup:' || p_fingerprint_digest;

    PERFORM pg_advisory_xact_lock(hashtext('bb_p7_reserve'));

    -- Prune expired deduplication keys and reject active duplicates.
    DELETE FROM bolo_quota.dedup_keys WHERE expires_at <= v_now;
    IF EXISTS (SELECT 1 FROM bolo_quota.dedup_keys WHERE dedup_key = v_dedup_key) THEN
        RETURN jsonb_build_object('status', 'DUP');
    END IF;

    SELECT COALESCE(count, 0) INTO v_global_cur
    FROM bolo_quota.quota_counters
    WHERE counter_key = v_global_key
    FOR UPDATE;
    v_global_cur := COALESCE(v_global_cur, 0);
    IF v_global_cur >= v_effective_global_max THEN
        RETURN jsonb_build_object('status', 'GLOBAL_CAP', 'global_used', v_global_cur);
    END IF;

    SELECT COALESCE(count, 0) INTO v_code_cur
    FROM bolo_quota.quota_counters
    WHERE counter_key = v_code_key
    FOR UPDATE;
    v_code_cur := COALESCE(v_code_cur, 0);
    IF v_code_cur >= v_effective_code_max THEN
        RETURN jsonb_build_object('status', 'CODE_CAP', 'code_used', v_code_cur);
    END IF;

    SELECT count, expires_at INTO v_ip_cur, v_ip_exp
    FROM bolo_quota.quota_counters
    WHERE counter_key = v_ip_key
    FOR UPDATE;
    IF NOT FOUND OR (v_ip_exp IS NOT NULL AND v_ip_exp <= v_now) THEN
        v_ip_cur := 0;
        v_ip_expired := TRUE;
    ELSE
        v_ip_expired := FALSE;
    END IF;
    IF v_ip_cur >= v_effective_ip_max THEN
        RETURN jsonb_build_object('status', 'IP_CAP', 'ip_used', v_ip_cur);
    END IF;

    v_next_global := v_global_cur + 1;
    INSERT INTO bolo_quota.quota_counters (counter_key, count, expires_at, updated_at)
    VALUES (v_global_key, v_next_global, NULL, v_now)
    ON CONFLICT (counter_key) DO UPDATE
        SET count = EXCLUDED.count,
            updated_at = EXCLUDED.updated_at;

    v_next_code := v_code_cur + 1;
    INSERT INTO bolo_quota.quota_counters (counter_key, count, expires_at, updated_at)
    VALUES (v_code_key, v_next_code, NULL, v_now)
    ON CONFLICT (counter_key) DO UPDATE
        SET count = EXCLUDED.count,
            updated_at = EXCLUDED.updated_at;

    v_next_ip := v_ip_cur + 1;
    IF v_ip_expired THEN
        INSERT INTO bolo_quota.quota_counters (counter_key, count, expires_at, updated_at)
        VALUES (v_ip_key, v_next_ip, v_now + make_interval(secs => GREATEST(1, p_ip_window_seconds)), v_now)
        ON CONFLICT (counter_key) DO UPDATE
            SET count = EXCLUDED.count,
                expires_at = EXCLUDED.expires_at,
                updated_at = EXCLUDED.updated_at;
    ELSE
        UPDATE bolo_quota.quota_counters
        SET count = v_next_ip,
            updated_at = v_now
        WHERE counter_key = v_ip_key;
    END IF;

    INSERT INTO bolo_quota.dedup_keys (dedup_key, expires_at)
    VALUES (v_dedup_key, v_now + make_interval(secs => GREATEST(1, p_dedup_ttl_seconds)))
    ON CONFLICT (dedup_key) DO UPDATE
        SET expires_at = EXCLUDED.expires_at;

    RETURN jsonb_build_object(
        'status', 'OK',
        'fingerprint_key', v_dedup_key,
        'global_used', v_next_global,
        'code_used', v_next_code,
        'ip_used', v_next_ip
    );
END;
$$;

-- 4. Atomically reserve one conditional 105B slot (disabled when p_global_max_105b <= 0).
CREATE OR REPLACE FUNCTION public.bb_p7_reserve_105b_review(p_global_max_105b INTEGER)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = bolo_quota, pg_catalog
AS $$
DECLARE
    v_now TIMESTAMPTZ := NOW();
    v_key TEXT := 'global:105b';
    v_cur INTEGER := 0;
BEGIN
    IF p_global_max_105b IS NULL OR p_global_max_105b <= 0 THEN
        RETURN 0;
    END IF;

    PERFORM pg_advisory_xact_lock(hashtext('bb_p7_105b'));

    SELECT COALESCE(count, 0) INTO v_cur
    FROM bolo_quota.quota_counters
    WHERE counter_key = v_key
    FOR UPDATE;
    v_cur := COALESCE(v_cur, 0);

    IF v_cur >= p_global_max_105b THEN
        RETURN 0;
    END IF;

    INSERT INTO bolo_quota.quota_counters (counter_key, count, expires_at, updated_at)
    VALUES (v_key, v_cur + 1, NULL, v_now)
    ON CONFLICT (counter_key) DO UPDATE
        SET count = EXCLUDED.count,
            updated_at = EXCLUDED.updated_at;

    RETURN 1;
END;
$$;

-- 5. Release temporary dedup key after upstream failure WITHOUT refunding consumed quota counters.
CREATE OR REPLACE FUNCTION public.bb_p7_release_dedup_key(p_fingerprint_key TEXT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = bolo_quota, pg_catalog
AS $$
BEGIN
    IF p_fingerprint_key IS NULL OR p_fingerprint_key !~ '^dedup:[0-9a-f]{64}$' THEN
        RETURN;
    END IF;
    DELETE FROM bolo_quota.dedup_keys WHERE dedup_key = p_fingerprint_key;
END;
$$;

-- Strict server-only RPC permissions: revoke from PUBLIC/anon/authenticated, grant ONLY to service_role.
REVOKE ALL ON FUNCTION public.bb_p7_is_global_exhausted(INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.bb_p7_record_auth_failure(TEXT, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.bb_p7_reserve_custom_request(TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.bb_p7_reserve_105b_review(INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.bb_p7_release_dedup_key(TEXT) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.bb_p7_is_global_exhausted(INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.bb_p7_record_auth_failure(TEXT, INTEGER, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.bb_p7_reserve_custom_request(TEXT, TEXT, TEXT, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.bb_p7_reserve_105b_review(INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.bb_p7_release_dedup_key(TEXT) TO service_role;

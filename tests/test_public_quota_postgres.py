"""Hardened tests for owner-only Supabase Postgres quota adapter, strict config, no-redirect RPC, and SQL migration."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from api.public_custom_test import dispatch_public_custom_get, dispatch_public_custom_post
from bolobetter.public_custom import PublicCustomConfig
from bolobetter.public_quota import (
    PostgresQuotaGuard,
    QuotaUnavailableError,
    SupabasePostgresRpcClient,
)
from tests.test_audio import make_wav_bytes
from tests.test_public_custom_phase7 import HIGH_CODE_A, HIGH_CODE_B, _build_multipart

REPO_ROOT = Path(__file__).resolve().parent.parent
MIGRATION_SQL = REPO_ROOT / "supabase" / "migrations" / "20261227_public_custom_quota.sql"
HIGH_QUOTA_SECRET = "bb_qsec_8f3e2d1c9b7a6f5e4d3c2b1a0f9e8d7c"


class ThreadSafeMockPostgresRpcStore:
    """In-process mock mirroring the atomic SQL RPCs + owner-mode 1-request cap in 20261227_public_custom_quota.sql."""

    def __init__(self, *, now_fn=None) -> None:
        self._lock = threading.Lock()
        self._now = now_fn or time.monotonic
        self.counters: dict[str, tuple[int, float | None]] = {}
        self.dedups: dict[str, float] = {}
        self.rpc_calls: list[tuple[str, dict]] = []

    def call_rpc(self, fn_name: str, params: dict, *, timeout: float | None = None):
        with self._lock:
            self.rpc_calls.append((fn_name, dict(params)))
            now = self._now()

            if fn_name == "bb_p7_is_global_exhausted":
                cur, _ = self.counters.get("global:reqs", (0, None))
                eff_max = min(1, max(1, int(params["p_global_max"])))
                return cur >= eff_max

            if fn_name == "bb_p7_record_auth_failure":
                key = f"authfail:{params['p_ip_digest']}"
                cur, exp = self.counters.get(key, (0, None))
                if exp is not None and exp <= now:
                    cur = 0
                    exp = None
                nxt = cur + 1
                if exp is None:
                    exp = now + max(1, int(params["p_window_seconds"]))
                self.counters[key] = (nxt, exp)
                return 0 if nxt > int(params["p_max_failures"]) else 1

            if fn_name == "bb_p7_reserve_custom_request":
                for k in [dk for dk, dexp in self.dedups.items() if dexp <= now]:
                    del self.dedups[k]
                dedup_key = f"dedup:{params['p_fingerprint_digest']}"
                if dedup_key in self.dedups:
                    return {"status": "DUP"}

                eff_g = min(1, int(params["p_global_max"]))
                eff_c = min(1, int(params["p_code_max"]))
                eff_i = min(1, int(params["p_ip_max"]))

                g_cur, _ = self.counters.get("global:reqs", (0, None))
                if g_cur >= eff_g:
                    return {"status": "GLOBAL_CAP", "global_used": g_cur}

                code_key = f"code:{params['p_code_digest']}"
                c_cur, _ = self.counters.get(code_key, (0, None))
                if c_cur >= eff_c:
                    return {"status": "CODE_CAP", "code_used": c_cur}

                ip_key = f"ip:{params['p_ip_digest']}"
                ip_cur, ip_exp = self.counters.get(ip_key, (0, None))
                ip_expired = ip_exp is None or ip_exp <= now
                if ip_expired:
                    ip_cur = 0
                if ip_cur >= eff_i:
                    return {"status": "IP_CAP", "ip_used": ip_cur}

                ng = g_cur + 1
                nc = c_cur + 1
                nip = ip_cur + 1
                self.counters["global:reqs"] = (ng, None)
                self.counters[code_key] = (nc, None)
                new_ip_exp = (now + max(1, int(params["p_ip_window_seconds"]))) if ip_expired else ip_exp
                self.counters[ip_key] = (nip, new_ip_exp)
                self.dedups[dedup_key] = now + max(1, int(params["p_dedup_ttl_seconds"]))
                return {
                    "status": "OK",
                    "fingerprint_key": dedup_key,
                    "global_used": ng,
                    "code_used": nc,
                    "ip_used": nip,
                }

            if fn_name == "bb_p7_reserve_105b_review":
                gmax = int(params["p_global_max_105b"])
                if gmax <= 0:
                    return 0
                cur, _ = self.counters.get("global:105b", (0, None))
                if cur >= gmax:
                    return 0
                self.counters["global:105b"] = (cur + 1, None)
                return 1

            if fn_name == "bb_p7_release_dedup_key":
                self.dedups.pop(params["p_fingerprint_key"], None)
                return None

            raise AssertionError(f"Unknown RPC: {fn_name}")


def _postgres_env(**overrides: str) -> dict[str, str]:
    env = {
        "BOLOBETTER_PUBLIC_CUSTOM_ENABLED": "true",
        "BOLOBETTER_PUBLIC_QUOTA_BACKEND": "postgres",
        "SARVAM_API_KEY": "sk_test_fake_pg_sarvam_key_1234",
        "SUPABASE_URL": "https://rdavumhknphotgfdhchv.supabase.co",
        "SUPABASE_SERVICE_ROLE_KEY": "eyJ_fake_service_role_key_secret_abc123",
        "BOLOBETTER_PUBLIC_QUOTA_SECRET": HIGH_QUOTA_SECRET,
        "BOLOBETTER_PUBLIC_ACCESS_CODES": f"{HIGH_CODE_A}:1,{HIGH_CODE_B}:1",
        "BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS": "1",
        "BOLOBETTER_PUBLIC_PER_CODE_MAX_REQUESTS": "1",
        "BOLOBETTER_PUBLIC_PER_IP_MAX_REQUESTS": "1",
        "BOLOBETTER_PUBLIC_GLOBAL_MAX_105B_CALLS": "0",
        "BOLOBETTER_PUBLIC_ENABLE_105B_REVIEW": "false",
        "BOLOBETTER_PUBLIC_ALLOW_LOCAL_QUOTA": "false",
    }
    env.update(overrides)
    return env


def _make_stt_client():
    calls = []

    def _transcribe(**kwargs):
        calls.append(kwargs)
        return SpeechToTextResponse.model_validate(
            {
                "request_id": "req_pg_stt_1",
                "transcript": "मेघालय में नदियाँ तेज़ बहती हैं।",
                "language_code": "hi-IN",
                "language_probability": 0.99,
                "words": [
                    {"text": "मेघालय", "start": 0.12, "end": 0.68},
                    {"text": "में", "start": 0.70, "end": 0.92},
                    {"text": "नदियाँ", "start": 1.05, "end": 1.55},
                    {"text": "तेज़", "start": 1.60, "end": 2.02},
                    {"text": "बहती", "start": 2.10, "end": 2.55},
                    {"text": "हैं।", "start": 2.60, "end": 2.95},
                ],
            }
        )

    return SimpleNamespace(speech_to_text=SimpleNamespace(transcribe=_transcribe), calls=calls)


@pytest.mark.parametrize(
    "overrides",
    [
        {"BOLOBETTER_PUBLIC_QUOTA_BACKEND": ""},
        {"BOLOBETTER_PUBLIC_QUOTA_BACKEND": "memory"},
        {"BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS": ""},
        {"BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS": "abc"},
        {"BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS": "2"},
        {"BOLOBETTER_PUBLIC_PER_CODE_MAX_REQUESTS": ""},
        {"BOLOBETTER_PUBLIC_PER_CODE_MAX_REQUESTS": "2"},
        {"BOLOBETTER_PUBLIC_PER_IP_MAX_REQUESTS": ""},
        {"BOLOBETTER_PUBLIC_PER_IP_MAX_REQUESTS": "2"},
        {"BOLOBETTER_PUBLIC_ACCESS_CODES": f"{HIGH_CODE_A}:2"},
        {"BOLOBETTER_PUBLIC_ACCESS_CODES": f"{HIGH_CODE_A}:bad"},
        {"BOLOBETTER_PUBLIC_ENABLE_105B_REVIEW": ""},
        {"BOLOBETTER_PUBLIC_ENABLE_105B_REVIEW": "true"},
        {"BOLOBETTER_PUBLIC_GLOBAL_MAX_105B_CALLS": ""},
        {"BOLOBETTER_PUBLIC_GLOBAL_MAX_105B_CALLS": "1"},
        {"BOLOBETTER_PUBLIC_QUOTA_SECRET": "too_short_secret"},
        {"BOLOBETTER_PUBLIC_QUOTA_SECRET": ""},
        {"BOLOBETTER_PUBLIC_ALLOW_LOCAL_QUOTA": "true"},
        {"SUPABASE_URL": "https://otherproject.supabase.co"},
        {"SUPABASE_URL": "http://rdavumhknphotgfdhchv.supabase.co"},
        {"SUPABASE_URL": "https://rdavumhknphotgfdhchv.supabase.co:8443"},
        {"SUPABASE_URL": "https://rdavumhknphotgfdhchv.supabase.co/rest/v1"},
        {"SUPABASE_SERVICE_ROLE_KEY": ""},
    ],
)
def test_postgres_owner_mode_fails_closed_on_missing_or_malformed_config_without_stt(overrides):
    env = _postgres_env(**overrides)
    cfg = PublicCustomConfig.from_env(env)
    assert cfg.is_ready() is False

    fake_stt = _make_stt_client()
    store = ThreadSafeMockPostgresRpcStore()
    ct, body = _build_multipart(
        {
            "intended_script": "मेघालय में नदियाँ तेज़ बहती हैं।",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("test.wav", "audio/wav", make_wav_bytes(1.5)),
        }
    )
    st, _, err = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        client_ip="198.51.100.1",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake_stt,
    )
    assert st == 503
    assert fake_stt.calls == []
    assert store.rpc_calls == []


def test_postgres_no_redirect_denied_rpc_and_response_validation():
    # 1. Exact host check + no-redirect handler
    with pytest.raises(QuotaUnavailableError):
        SupabasePostgresRpcClient("https://evil.supabase.co", "svc_key")

    class _RedirectHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", "https://example.com/steal")
            self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        client = SupabasePostgresRpcClient("https://rdavumhknphotgfdhchv.supabase.co", "svc_key")
        client._base_url = f"http://127.0.0.1:{srv.server_port}"
        with pytest.raises(QuotaUnavailableError, match="redirect"):
            client.call_rpc("bb_p7_is_global_exhausted", {"p_global_max": 1})
    finally:
        srv.shutdown()
        srv.server_close()

    # 2. Denied RPC (403) fails closed with zero STT calls
    rpc_403 = SupabasePostgresRpcClient(
        "https://rdavumhknphotgfdhchv.supabase.co",
        "anon_or_bad_key",
        transport=lambda url, hdrs, body, to: (403, b'{"message":"permission denied for function"}'),
    )
    fake_stt = _make_stt_client()
    ct, body = _build_multipart(
        {
            "intended_script": "मेघालय में नदियाँ तेज़ बहती हैं।",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("test.wav", "audio/wav", make_wav_bytes(1.5)),
        }
    )
    st, _, err = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        client_ip="198.51.100.2",
        environ=_postgres_env(),
        quota_store=rpc_403,
        sarvam_client_factory=lambda: fake_stt,
    )
    assert st == 503
    assert err["code"] == "quota_unavailable"
    assert fake_stt.calls == []

    # 3. Digest validation and response counter bounds in PostgresQuotaGuard
    guard = PostgresQuotaGuard(ThreadSafeMockPostgresRpcStore())
    with pytest.raises(QuotaUnavailableError, match="digest"):
        guard.reserve_custom_request(
            code_digest="not-hex-64",
            ip_digest="a" * 64,
            fingerprint_digest="b" * 64,
            global_max=1,
            code_max=1,
            ip_max=1,
            ip_window_seconds=60,
            dedup_ttl_seconds=60,
        )

    bad_counter_rpc = SimpleNamespace(
        call_rpc=lambda fn, params, timeout=None: {
            "status": "OK",
            "fingerprint_key": f"dedup:{'c' * 64}",
            "global_used": 2,
            "code_used": 1,
            "ip_used": 1,
        }
    )
    with pytest.raises(QuotaUnavailableError, match="out-of-bounds"):
        PostgresQuotaGuard(bad_counter_rpc).reserve_custom_request(
            code_digest="a" * 64,
            ip_digest="b" * 64,
            fingerprint_digest="c" * 64,
            global_max=1,
            code_max=1,
            ip_max=1,
            ip_window_seconds=60,
            dedup_ttl_seconds=60,
        )


def test_postgres_concurrency_one_request_cap_and_hmac_privacy():
    store = ThreadSafeMockPostgresRpcStore()
    fake_client = _make_stt_client()
    env = _postgres_env()

    def _submit(i: int):
        ct, body = _build_multipart(
            {
                "intended_script": f"मेघालय वाक्य संख्या {i}",
                "consent": "true",
                "access_code": HIGH_CODE_A if i % 2 == 0 else HIGH_CODE_B,
                "audio_file": (f"clip_{i}.wav", "audio/wav", make_wav_bytes(1.5)),
            }
        )
        return dispatch_public_custom_post(
            headers={"content-type": ct},
            body=body,
            client_ip=f"198.51.100.{i + 1}",
            environ=env,
            quota_store=store,
            sarvam_client_factory=lambda: fake_client,
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_submit, range(8)))

    ok_results = [r for r in results if r[0] == 200]
    cap_results = [r for r in results if r[0] == 429 and r[2]["code"] == "global_cap_reached"]
    assert len(ok_results) == 1
    assert len(cap_results) == 7
    assert len(fake_client.calls) == 1

    all_keys = " ".join(list(store.counters.keys()) + list(store.dedups.keys()))
    assert HIGH_CODE_A not in all_keys
    assert HIGH_CODE_B not in all_keys
    assert "198.51.100" not in all_keys
    assert "मेघालय" not in all_keys

    st, _, policy = dispatch_public_custom_get(environ=env, quota_store=store, has_injected_client=True)
    assert st == 200
    assert policy["quota_exhausted"] is True
    assert policy["enable_105b_review"] is False


def test_postgres_no_refund_on_upstream_error_and_secret_redaction():
    store = ThreadSafeMockPostgresRpcStore()

    class _FailingStt:
        def __init__(self) -> None:
            self.speech_to_text = SimpleNamespace(transcribe=self._boom)

        @staticmethod
        def _boom(**kwargs):
            raise ApiError(
                status_code=503,
                body={"error": {"message": "Upstream error with eyJ_fake_service_role_key_secret_abc123"}},
            )

    env = _postgres_env()
    ct, body = _build_multipart(
        {
            "intended_script": "मेघालय में नदियाँ तेज़ बहती हैं।",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("test.wav", "audio/wav", make_wav_bytes(1.5)),
        }
    )

    st1, _, err1 = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        client_ip="203.0.113.5",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: _FailingStt(),
    )
    assert st1 == 503
    assert "eyJ_fake_service_role_key_secret_abc123" not in err1["detail"]
    assert store.counters["global:reqs"][0] == 1

    # Second call after upstream failure hits global_cap_reached (slot was NOT refunded)
    fake_stt = _make_stt_client()
    st2, _, err2 = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        client_ip="203.0.113.5",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake_stt,
    )
    assert st2 == 429
    assert err2["code"] == "global_cap_reached"
    assert fake_stt.calls == []


def test_supabase_sql_migration_security_and_owner_cap_invariants():
    sql = MIGRATION_SQL.read_text(encoding="utf-8")
    lower = sql.lower()
    assert "enable row level security" in lower
    assert "chk_owner_global_max_one" in lower
    assert "counter_key <> 'global:reqs' or count <= 1" in lower
    assert "least(1," in lower
    assert "^[0-9a-f]{64}$" in lower
    assert "revoke all on schema bolo_quota from public" in lower
    assert "revoke all on table bolo_quota.quota_counters from public, anon, authenticated" in lower
    assert "revoke all on table bolo_quota.dedup_keys from public, anon, authenticated" in lower
    assert "security definer" in lower
    assert "set search_path = bolo_quota, pg_catalog" in lower
    assert "pg_advisory_xact_lock" in lower
    assert "grant execute on function public.bb_p7_reserve_custom_request" in lower
    assert "to service_role" in lower
    release_fn = sql.split("CREATE OR REPLACE FUNCTION public.bb_p7_release_dedup_key", 1)[1]
    assert "quota_counters" not in release_fn.split("$$;", 1)[0]

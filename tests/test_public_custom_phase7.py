"""Phase 7 tests: strict PCM WAV verification, high-entropy access codes, request deadlines, atomic quota, redaction, and Vercel cold start."""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import HTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Sequence
from uuid import uuid4

import pytest
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from api.public_custom_test import (
    _parse_bounded_multipart,
    dispatch_public_custom_get,
    dispatch_public_custom_post,
    handler,
)
from bolobetter.audio import PUBLIC_MAX_AUDIO_BYTES
from bolobetter.public_custom import PublicCustomConfig, run_public_custom_check
from bolobetter.public_quota import QuotaUnavailableError, RedisRestQuotaClient
from tests.test_audio import make_wav_bytes
from tests.test_review_and_phase2 import FakePhase2Client, _load_meghalaya_fixture

HIGH_CODE_A = "bb_p7_9f4e2c1a8b7d6e5f3a2c1b0d9e8f"
HIGH_CODE_B = "bb_p7_4b8d1e7f2a9c5d3b6e0a4f1c8d2e"


class ThreadSafeMockRedisEvalStore:
    """Thread-safe test simulator executing the exact Redis Lua checks atomically under a lock."""

    def __init__(
        self,
        *,
        fail_next: bool = False,
        fail_all: bool = False,
        fail_on_105b: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self._kv: Dict[str, tuple[Any, Optional[float]]] = {}
        self.fail_next = fail_next
        self.fail_all = fail_all
        self.fail_on_105b = fail_on_105b
        self.commands: List[List[Any]] = []

    def _get_live(self, key: str, now: float) -> Optional[Any]:
        entry = self._kv.get(key)
        if entry is None:
            return None
        val, exp = entry
        if exp is not None and now >= exp:
            self._kv.pop(key, None)
            return None
        return val

    def eval_command(self, command: Sequence[Any], *, timeout: Optional[float] = None) -> Any:
        cmd = list(command)
        with self._lock:
            self.commands.append(cmd)
            if self.fail_all:
                raise QuotaUnavailableError("Simulated Redis outage.")
            if self.fail_next:
                self.fail_next = False
                raise QuotaUnavailableError("Simulated transient Redis failure.")

            now = time.monotonic()
            op = str(cmd[0]).upper()
            if op == "GET":
                return self._get_live(str(cmd[1]), now)
            if op == "DEL":
                self._kv.pop(str(cmd[1]), None)
                return 1
            if op != "EVAL":
                raise QuotaUnavailableError(f"Unsupported command in test store: {op}")

            script = str(cmd[1])
            numkeys = int(cmd[2])
            keys = [str(k) for k in cmd[3 : 3 + numkeys]]
            args = cmd[3 + numkeys :]

            if len(keys) == 4 and "GLOBAL_CAP" in script:
                k_global, k_code, k_ip, k_dedup = keys
                g_max, c_max, ip_max, ip_win, dedup_ttl = (int(a) for a in args[:5])
                if self._get_live(k_dedup, now) is not None:
                    return ["DUP"]
                g = int(self._get_live(k_global, now) or 0)
                if g >= g_max:
                    return ["GLOBAL_CAP", g]
                c = int(self._get_live(k_code, now) or 0)
                if c >= c_max:
                    return ["CODE_CAP", c]
                ip = int(self._get_live(k_ip, now) or 0)
                if ip >= ip_max:
                    return ["IP_CAP", ip]

                ng = g + 1
                nc = c + 1
                nip = ip + 1
                self._kv[k_global] = (ng, None)
                self._kv[k_code] = (nc, None)
                existing_exp = self._kv.get(k_ip, (0, None))[1]
                ip_exp = existing_exp if (existing_exp is not None and ip > 0) else now + ip_win
                self._kv[k_ip] = (nip, ip_exp)
                self._kv[k_dedup] = ("1", now + dedup_ttl)
                return ["OK", ng, nc, nip]

            if len(keys) == 1 and "tonumber(ARGV[1])" in script and "INCR" in script:
                k = keys[0]
                if len(args) == 1:
                    if self.fail_on_105b:
                        raise QuotaUnavailableError("Simulated Redis failure on 105B slot check.")
                    limit = int(args[0])
                    cur = int(self._get_live(k, now) or 0)
                    if cur >= limit:
                        return 0
                    self._kv[k] = (cur + 1, None)
                    return 1
                max_fails, win = int(args[0]), int(args[1])
                cur = int(self._get_live(k, now) or 0) + 1
                existing_exp = self._kv.get(k, (0, None))[1]
                exp = existing_exp if (existing_exp is not None and cur > 1) else now + win
                self._kv[k] = (cur, exp)
                return 0 if cur > max_fails else 1

            raise QuotaUnavailableError("Unrecognized Lua script in test store.")


def _build_multipart(fields: Dict[str, Any], boundary: Optional[str] = None) -> tuple[str, bytes]:
    b = boundary or f"----BoloPhase7-{uuid4().hex}"
    chunks: List[bytes] = []
    for name, value in fields.items():
        if isinstance(value, tuple):
            filename, ctype, raw_bytes = value
            chunks.append(f"--{b}\r\n".encode("ascii"))
            chunks.append(
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
            )
            chunks.append(raw_bytes)
            chunks.append(b"\r\n")
        else:
            chunks.append(f"--{b}\r\n".encode("ascii"))
            chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
            chunks.append(str(value).encode("utf-8"))
            chunks.append(b"\r\n")
    chunks.append(f"--{b}--\r\n".encode("ascii"))
    return f"multipart/form-data; boundary={b}", b"".join(chunks)


def _base_enabled_env(**overrides: str) -> Dict[str, str]:
    env = {
        "BOLOBETTER_PUBLIC_CUSTOM_ENABLED": "true",
        "SARVAM_API_KEY": "sk_test_fake_secret_value_12345",
        "BOLOBETTER_PUBLIC_ACCESS_CODES": f"{HIGH_CODE_A}:2,{HIGH_CODE_B}:5",
        "UPSTASH_REDIS_REST_URL": "https://fake-redis.upstash.io",
        "UPSTASH_REDIS_REST_TOKEN": "fake_upstash_token_98765",
        "BOLOBETTER_PUBLIC_QUOTA_SECRET": "fake_hmac_secret_xyz",
        "BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS": "5",
        "BOLOBETTER_PUBLIC_PER_CODE_MAX_REQUESTS": "2",
        "BOLOBETTER_PUBLIC_PER_IP_MAX_REQUESTS": "10",
        "BOLOBETTER_PUBLIC_MAX_105B_MISMATCHES": "5",
        "BOLOBETTER_PUBLIC_GLOBAL_MAX_105B_CALLS": "5",
    }
    env.update(overrides)
    return env


def _make_simple_client(
    *,
    transcript: str,
    words: List[dict],
    review_json: Optional[str] = None,
    stt_delay: float = 0.0,
    on_transcribe: Optional[Any] = None,
):
    stt_resp = SpeechToTextResponse.model_validate(
        {
            "request_id": "req_p7_stt_secret_9911",
            "transcript": transcript,
            "language_code": "hi-IN",
            "language_probability": 0.99,
            "words": [
                {"text": w["word"], "start": w["start"], "end": w["end"]}
                for w in words
            ],
        }
    )

    class _DelayedClient(FakePhase2Client):
        def __init__(self) -> None:
            super().__init__(stt_resp, review_json or '{"reviews": []}')
            orig_transcribe = self.speech_to_text.transcribe

            def timed_transcribe(**kwargs):
                if stt_delay > 0:
                    time.sleep(stt_delay)
                if on_transcribe is not None:
                    on_transcribe()
                return orig_transcribe(**kwargs)

            self.speech_to_text.transcribe = timed_transcribe

    return _DelayedClient()


def test_public_custom_disabled_by_default_and_fails_closed():
    status, headers, payload = dispatch_public_custom_get(environ={})
    assert status == 200
    assert headers["Cache-Control"] == "no-store"
    assert payload["enabled"] is False
    assert payload["configured"] is False
    assert payload["max_audio_seconds"] == 30.0
    assert payload["max_audio_bytes"] == PUBLIC_MAX_AUDIO_BYTES
    assert payload["supported_audio_formats"] == [".wav"]
    assert "cannot promise zero third-party retention" in payload["retention_disclosure"]

    ct, body = _build_multipart(
        {
            "intended_script": "नमस्ते दुनिया",
            "consent": "true",
            "access_code": "ANY",
            "audio_file": ("ok.wav", "audio/wav", make_wav_bytes(1.5)),
        }
    )
    post_status, _, post_body = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ={},
    )
    assert post_status == 503
    assert post_body["code"] == "feature_disabled"


@pytest.mark.parametrize(
    "weak_codes",
    [
        "CODE1",
        "creator-alpha",
        "short_tok",
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "onlylowercasealphabetcharslong",
        f"{HIGH_CODE_A},CODE1",
    ],
)
def test_weak_access_codes_like_code1_fail_closed(weak_codes: str):
    env = _base_enabled_env(BOLOBETTER_PUBLIC_ACCESS_CODES=weak_codes)
    _, _, pol = dispatch_public_custom_get(environ=env, quota_store=ThreadSafeMockRedisEvalStore(), has_injected_client=True)
    assert pol["enabled"] is True
    assert pol["configured"] is False
    assert "entropy" in pol["status_reason"].lower()

    fake = _make_simple_client(transcript="नमस्ते", words=[{"word": "नमस्ते", "start": 0.1, "end": 0.4}])
    ct, body = _build_multipart(
        {
            "intended_script": "नमस्ते",
            "consent": "true",
            "access_code": weak_codes.split(",")[-1],
            "audio_file": ("ok.wav", "audio/wav", make_wav_bytes(1.0)),
        }
    )
    st, _, err = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ=env,
        quota_store=ThreadSafeMockRedisEvalStore(),
        sarvam_client_factory=lambda: fake,
    )
    assert st == 503
    assert err["code"] == "weak_access_code_config"
    assert len(fake.speech_to_text.calls) == 0


def test_fail_closed_when_quota_storage_missing_or_unavailable():
    env_missing_redis = _base_enabled_env(UPSTASH_REDIS_REST_URL="", UPSTASH_REDIS_REST_TOKEN="")
    _, _, pol = dispatch_public_custom_get(environ=env_missing_redis)
    assert pol["enabled"] is True
    assert pol["configured"] is False

    ct, body = _build_multipart(
        {
            "intended_script": "नमस्ते दुनिया",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("ok.wav", "audio/wav", make_wav_bytes(1.5)),
        }
    )
    status, _, err = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ=env_missing_redis,
    )
    assert status == 503
    assert err["code"] == "server_unconfigured"

    broken_store = ThreadSafeMockRedisEvalStore(fail_all=True)
    fake = _make_simple_client(transcript="नमस्ते दुनिया", words=[{"word": "नमस्ते", "start": 0.1, "end": 0.5}])
    status2, _, err2 = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ=_base_enabled_env(),
        quota_store=broken_store,
        sarvam_client_factory=lambda: fake,
    )
    assert status2 == 503
    assert err2["code"] == "quota_unavailable"
    assert len(fake.speech_to_text.calls) == 0


def test_upstash_rest_client_validates_https_payload_and_fails_closed():
    with pytest.raises(QuotaUnavailableError, match="HTTPS"):
        RedisRestQuotaClient("http://remote-insecure.example.com", "tok")

    captured: list[tuple[str, dict[str, str], bytes, float]] = []

    def ok_transport(url, headers, payload, timeout):
        captured.append((url, headers, payload, timeout))
        return 200, b'{"result": ["OK", 1, 1, 1]}'

    client = RedisRestQuotaClient(
        "https://free-upstash.example.io",
        "secret_tok_abc",
        transport=ok_transport,
    )
    assert client.eval_command(["EVAL", "return 1", 0], timeout=1.5) == ["OK", 1, 1, 1]
    assert captured[0][0] == "https://free-upstash.example.io"
    assert captured[0][1]["Authorization"] == "Bearer secret_tok_abc"
    assert captured[0][3] == 1.5
    assert json.loads(captured[0][2].decode()) == ["EVAL", "return 1", 0]

    for bad_status, bad_body in [
        (500, b"server error"),
        (200, b"not json"),
        (200, b'{"error": "WRONGTYPE"}'),
        (200, b'{"unexpected": 1}'),
    ]:
        bad_client = RedisRestQuotaClient(
            "https://free-upstash.example.io",
            "tok",
            transport=lambda u, h, p, t, s=bad_status, b=bad_body: (s, b),
        )
        with pytest.raises(QuotaUnavailableError):
            bad_client.eval_command(["GET", "x"])


def _build_forged_wav_variants() -> List[tuple[str, tuple[str, str, bytes], str]]:
    base = bytearray(make_wav_bytes(1.0, sample_rate=16000))

    # 1. Fake 1 MHz sample rate trying to sneak longer audio past duration cap
    rate_forged = bytearray(make_wav_bytes(1.0, sample_rate=16000))
    struct.pack_into("<II", rate_forged, 24, 1_000_000, 2_000_000)

    # 2. Non-PCM WAV (wFormatTag = 3 IEEE float)
    float_wav = bytearray(base)
    struct.pack_into("<H", float_wav, 20, 3)

    # 3. Header byte_rate forgery
    bad_byterate = bytearray(base)
    struct.pack_into("<I", bad_byterate, 28, 12345)

    # 4. Dual 'data' chunk smuggling inside RIFF
    pcm = b"\x00\x00" * 100
    dual_fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 16000, 32000, 2, 16)
    dual_c1 = struct.pack("<4sI", b"data", len(pcm)) + pcm
    dual_c2 = struct.pack("<4sI", b"data", len(pcm)) + pcm
    dual_body = b"WAVE" + dual_fmt + dual_c1 + dual_c2
    dual_wav = struct.pack("<4sI", b"RIFF", len(dual_body)) + dual_body

    # 5. Trailing polyglot bytes appended outside RIFF boundary
    polyglot_wav = bytes(base) + b"<script>alert(1)</script>"

    return [
        ("forged_1mhz_rate", ("rate.wav", "audio/wav", bytes(rate_forged)), "sample rate"),
        ("non_pcm_float_wav", ("float.wav", "audio/wav", bytes(float_wav)), "format tag 1"),
        ("tampered_byte_rate", ("byterate.wav", "audio/wav", bytes(bad_byterate)), "header forgery"),
        ("dual_data_chunk_smuggling", ("dual.wav", "audio/wav", dual_wav), "one 'data' chunk"),
        ("trailing_polyglot_bytes", ("poly.wav", "audio/wav", polyglot_wav), "trailing data"),
        ("mp3_disguised_in_preview", ("track.mp3", "audio/mpeg", b"ID3" + b"\x00" * 64), "PCM WAV (.wav)"),
        ("html_mime_with_wav_name", ("bad.wav", "text/html", bytes(base)), "MIME type"),
    ]


@pytest.mark.parametrize(
    "case_name,fields,expected_status,expected_substr",
    [
        (
            "consent_missing",
            {"intended_script": "नमस्ते दुनिया", "consent": "false", "access_code": HIGH_CODE_A, "audio_file": ("a.wav", "audio/wav", make_wav_bytes(1.0))},
            400,
            "consent",
        ),
        (
            "empty_script",
            {"intended_script": "   ", "consent": "true", "access_code": HIGH_CODE_A, "audio_file": ("a.wav", "audio/wav", make_wav_bytes(1.0))},
            400,
            "empty",
        ),
        (
            "script_over_2000_chars",
            {"intended_script": "क" * 2001, "consent": "true", "access_code": HIGH_CODE_A, "audio_file": ("a.wav", "audio/wav", make_wav_bytes(1.0))},
            400,
            "2,000 character",
        ),
        (
            "unsupported_language",
            {"intended_script": "नमस्ते", "consent": "true", "language_code": "ta-IN", "access_code": HIGH_CODE_A, "audio_file": ("a.wav", "audio/wav", make_wav_bytes(1.0))},
            400,
            "Unsupported language",
        ),
        (
            "audio_over_30s",
            {"intended_script": "नमस्ते दुनिया", "consent": "true", "access_code": HIGH_CODE_A, "audio_file": ("long.wav", "audio/wav", make_wav_bytes(30.5))},
            400,
            "exceeds the 30s",
        ),
        (
            "html_disguised_as_wav",
            {"intended_script": "नमस्ते दुनिया", "consent": "true", "access_code": HIGH_CODE_A, "audio_file": ("evil.wav", "audio/wav", b"<html><script>alert(1)</script></html>")},
            400,
            "PCM WAV",
        ),
        (
            "flac_magic_named_wav",
            {"intended_script": "नमस्ते दुनिया", "consent": "true", "access_code": HIGH_CODE_A, "audio_file": ("mismatch.wav", "audio/wav", b"fLaC" + b"\x00" * 64)},
            400,
            "PCM WAV",
        ),
        (
            "forged_wav_truncated_pcm",
            {"intended_script": "नमस्ते दुनिया", "consent": "true", "access_code": HIGH_CODE_A, "audio_file": ("forged.wav", "audio/wav", make_wav_bytes(25.0)[:200])},
            400,
            "truncated WAV",
        ),
    ]
    + [
        (
            name,
            {"intended_script": "नमस्ते दुनिया", "consent": "true", "access_code": HIGH_CODE_A, "audio_file": file_tuple},
            400,
            substr,
        )
        for name, file_tuple, substr in _build_forged_wav_variants()
    ],
)
def test_validation_rejects_bad_and_forged_inputs_before_quota_or_sarvam(case_name, fields, expected_status, expected_substr):
    store = ThreadSafeMockRedisEvalStore()
    fake = _make_simple_client(transcript="नमस्ते दुनिया", words=[{"word": "नमस्ते", "start": 0.1, "end": 0.5}])
    ct, body = _build_multipart(fields)
    status, _, payload = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ=_base_enabled_env(),
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert status == expected_status, (case_name, status, payload)
    assert expected_substr.lower() in payload["detail"].lower(), (case_name, payload)
    assert len(store.commands) == 0, f"Validation failure '{case_name}' should not touch quota storage"
    assert len(fake.speech_to_text.calls) == 0


def test_oversized_audio_over_3mb_and_cross_site_rejected():
    store = ThreadSafeMockRedisEvalStore()
    fake = _make_simple_client(transcript="नमस्ते", words=[{"word": "नमस्ते", "start": 0.1, "end": 0.5}])

    too_big = b"RIFF" + b"\x00\x00\x00\x00WAVEfmt " + b"\x00" * PUBLIC_MAX_AUDIO_BYTES
    ct, body = _build_multipart(
        {
            "intended_script": "नमस्ते",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("big.wav", "audio/wav", too_big),
        }
    )
    status, _, err = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ=_base_enabled_env(),
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert status == 413
    assert "3 MB" in err["detail"]
    assert len(store.commands) == 0
    assert len(fake.speech_to_text.calls) == 0

    ct2, body2 = _build_multipart(
        {
            "intended_script": "नमस्ते",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("ok.wav", "audio/wav", make_wav_bytes(1.0)),
        }
    )
    csrf_status, _, _ = dispatch_public_custom_post(
        headers={"content-type": ct2, "sec-fetch-site": "cross-site"},
        body=body2,
        environ=_base_enabled_env(),
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert csrf_status == 403
    assert len(fake.speech_to_text.calls) == 0


def test_access_code_auth_throttle_and_zero_secret_leaks():
    store = ThreadSafeMockRedisEvalStore()
    fake = _make_simple_client(transcript="नमस्ते", words=[{"word": "नमस्ते", "start": 0.1, "end": 0.5}])
    ct, body = _build_multipart(
        {
            "intended_script": "नमस्ते",
            "consent": "true",
            "access_code": "wrong_code_value_never_configured",
            "audio_file": ("ok.wav", "audio/wav", make_wav_bytes(1.0)),
        }
    )
    env = _base_enabled_env(BOLOBETTER_PUBLIC_AUTH_FAIL_MAX="3")
    for _ in range(3):
        st, _, err = dispatch_public_custom_post(
            headers={"content-type": ct},
            body=body,
            client_ip="198.51.100.4",
            environ=env,
            quota_store=store,
            sarvam_client_factory=lambda: fake,
        )
        assert st == 401
        assert HIGH_CODE_A not in err["detail"]
        assert "sk_test_" not in err["detail"]

    st4, hdrs4, _ = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        client_ip="198.51.100.4",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert st4 == 429
    assert "Retry-After" in hdrs4
    assert len(fake.speech_to_text.calls) == 0


def test_valid_custom_upload_redacts_request_ids_and_blocks_duplicates():
    fixture = _load_meghalaya_fixture()
    fake = FakePhase2Client(
        SpeechToTextResponse.model_validate(fixture["saaras_response"]),
        json.dumps(fixture["sarvam_105b_response"], ensure_ascii=False),
    )
    store = ThreadSafeMockRedisEvalStore()
    ct, body = _build_multipart(
        {
            "intended_script": fixture["intended_script"],
            "consent": "true",
            "language_code": "hi-IN",
            "mode": "transcribe",
            "access_code": HIGH_CODE_A,
            "audio_file": ("creator_clip.wav", "audio/wav", make_wav_bytes(25.9)),
        }
    )
    env = _base_enabled_env()
    status, headers, payload = dispatch_public_custom_post(
        headers={"content-type": ct, "x-vercel-forwarded-for": "203.0.113.10"},
        body=body,
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert status == 200
    assert headers["Cache-Control"] == "no-store"
    assert payload["ephemeral"] is True
    # Request IDs must never appear in public custom result JSON
    assert "request_id" not in payload["analysis"]
    assert "request_id" not in payload["review"]
    serialized = json.dumps(payload, ensure_ascii=False)
    assert "request_id" not in serialized
    if fixture["saaras_response"].get("request_id"):
        assert str(fixture["saaras_response"]["request_id"]) not in serialized
    assert payload["analysis"]["alignment"]["potential_issues"][0]["start"] == 5.314
    assert payload["review"]["reviews"][0]["category"] == "orthographic_variant"
    assert "cannot promise zero third-party retention" in payload["retention_disclosure"]
    assert len(fake.speech_to_text.calls) == 1
    assert len(fake.chat.calls) == 1
    assert fake.speech_to_text.calls[0]["request_options"]["max_retries"] == 0
    assert 1 <= fake.speech_to_text.calls[0]["request_options"]["timeout_in_seconds"] <= 35

    dup_status, _, dup_err = dispatch_public_custom_post(
        headers={"content-type": ct, "x-vercel-forwarded-for": "203.0.113.10"},
        body=body,
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert dup_status == 409
    assert dup_err["code"] == "duplicate_submission"
    assert len(fake.speech_to_text.calls) == 1
    assert len(fake.chat.calls) == 1


def test_request_deadline_and_105b_quota_failure_skip_gracefully():
    # 1. Slow STT consumes most of 50s budget -> only 9s remains (< 12s min_105b_remaining_seconds) -> 105B skipped gracefully!
    fake_now = [100.0]
    store1 = ThreadSafeMockRedisEvalStore()
    fake1 = _make_simple_client(
        transcript="बोलो",
        words=[{"word": "बोलो", "start": 0.2, "end": 0.6}],
        on_transcribe=lambda: fake_now.__setitem__(0, fake_now[0] + 41.0),
    )
    cfg1 = PublicCustomConfig.from_env(_base_enabled_env(BOLOBETTER_PUBLIC_REQUEST_DEADLINE_SECONDS="50"))
    res1 = run_public_custom_check(
        config=cfg1,
        intended_script="सुनो",
        audio_bytes=make_wav_bytes(1.5),
        filename="slow_stt.wav",
        content_type="audio/wav",
        language_code="hi-IN",
        mode="transcribe",
        consent="true",
        access_code=HIGH_CODE_A,
        client_ip="203.0.113.20",
        quota_store=store1,
        sarvam_client_factory=lambda: fake1,
        clock=lambda: fake_now[0],
    )
    assert res1["analysis"]["observed_words"][0]["start"] == 0.2
    assert res1["review"]["reviews"] == []
    assert "time budget" in res1["review"]["skipped_reason"].lower()
    assert len(fake1.speech_to_text.calls) == 1
    assert len(fake1.chat.calls) == 0
    assert "request_id" not in json.dumps(res1)

    # 2. Quota store fails right when checking 105B AFTER successful STT -> returns 200 with verified STT + SRT and skips 105B!
    store2 = ThreadSafeMockRedisEvalStore(fail_on_105b=True)
    fake2 = _make_simple_client(
        transcript="बोलो",
        words=[{"word": "बोलो", "start": 0.3, "end": 0.8}],
    )
    res2 = run_public_custom_check(
        config=cfg1,
        intended_script="सुनो",
        audio_bytes=make_wav_bytes(1.5),
        filename="redis_fail_105b.wav",
        content_type="audio/wav",
        language_code="hi-IN",
        mode="transcribe",
        consent="true",
        access_code=HIGH_CODE_A,
        client_ip="203.0.113.21",
        quota_store=store2,
        sarvam_client_factory=lambda: fake2,
    )
    assert res2["analysis"]["observed_words"][0]["start"] == 0.3
    assert "00:00:00,300 --> 00:00:00,800" in res2["analysis"]["srt_text"]
    assert res2["review"]["reviews"] == []
    assert "quota storage failed after transcription" in res2["review"]["skipped_reason"].lower()
    assert len(fake2.speech_to_text.calls) == 1
    assert len(fake2.chat.calls) == 0


def test_quota_exhaustion_simultaneous_requests_and_105b_caps():
    store = ThreadSafeMockRedisEvalStore()
    fake = _make_simple_client(
        transcript="बोलो",
        words=[{"word": "बोलो", "start": 0.1, "end": 0.4}],
        stt_delay=0.05,
    )
    env = _base_enabled_env(
        BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS="2",
        BOLOBETTER_PUBLIC_PER_CODE_MAX_REQUESTS="5",
        BOLOBETTER_PUBLIC_ACCESS_CODES=f"{HIGH_CODE_A}:5,{HIGH_CODE_B}:5",
    )

    def send_distinct(idx: int):
        ct, body = _build_multipart(
            {
                "intended_script": f"नमस्ते दुनिया {idx}",
                "consent": "true",
                "access_code": HIGH_CODE_A if idx % 2 == 0 else HIGH_CODE_B,
                "audio_file": (f"clip_{idx}.wav", "audio/wav", make_wav_bytes(1.0 + idx * 0.1)),
            }
        )
        return dispatch_public_custom_post(
            headers={"content-type": ct},
            body=body,
            client_ip=f"198.51.100.{idx}",
            environ=env,
            quota_store=store,
            sarvam_client_factory=lambda: fake,
        )[0]

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(send_distinct, range(8)))

    assert statuses.count(200) == 2
    assert statuses.count(429) == 6
    assert len(fake.speech_to_text.calls) == 2
    _, _, pol = dispatch_public_custom_get(environ=env, quota_store=store, has_injected_client=True)
    assert pol["quota_exhausted"] is True

    store2 = ThreadSafeMockRedisEvalStore()
    fake0 = _make_simple_client(transcript="नमस्ते", words=[{"word": "नमस्ते", "start": 0.1, "end": 0.5}])
    ct0, body0 = _build_multipart(
        {
            "intended_script": "नमस्ते",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("exact.wav", "audio/wav", make_wav_bytes(1.0)),
        }
    )
    st0, _, p0 = dispatch_public_custom_post(
        headers={"content-type": ct0},
        body=body0,
        environ=_base_enabled_env(),
        quota_store=store2,
        sarvam_client_factory=lambda: fake0,
    )
    assert st0 == 200
    assert len(fake0.speech_to_text.calls) == 1
    assert len(fake0.chat.calls) == 0
    assert "skipped" in p0["review"]["skipped_reason"].lower()

    many_words = [{"word": f"शब्द{i}", "start": i * 0.2, "end": i * 0.2 + 0.15} for i in range(6)]
    fake_many = _make_simple_client(transcript=" ".join(w["word"] for w in many_words), words=many_words)
    ctm, bodym = _build_multipart(
        {
            "intended_script": "एक दो तीन चार पांच छह",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("many.wav", "audio/wav", make_wav_bytes(2.0)),
        }
    )
    stm, _, pm = dispatch_public_custom_post(
        headers={"content-type": ctm},
        body=bodym,
        environ=_base_enabled_env(BOLOBETTER_PUBLIC_MAX_105B_MISMATCHES="5"),
        quota_store=store2,
        sarvam_client_factory=lambda: fake_many,
    )
    assert stm == 200
    assert len(fake_many.speech_to_text.calls) == 1
    assert len(fake_many.chat.calls) == 0
    assert "cap is 5" in pm["review"]["skipped_reason"]


def test_upstream_failure_sanitizes_secrets_and_degrades_105b_cleanly():
    class _FailingSttClient:
        def __init__(self) -> None:
            self.speech_to_text = SimpleNamespace(transcribe=self._boom)

        @staticmethod
        def _boom(**kwargs):
            raise ApiError(
                status_code=503,
                body={"error": {"message": f"Failed with key sk_test_fake_secret_value_12345 and {HIGH_CODE_A}"}},
            )

    store = ThreadSafeMockRedisEvalStore()
    ct, body = _build_multipart(
        {
            "intended_script": "नमस्ते दुनिया",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("ok.wav", "audio/wav", make_wav_bytes(1.0)),
        }
    )
    st, _, err = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ=_base_enabled_env(),
        quota_store=store,
        sarvam_client_factory=lambda: _FailingSttClient(),
    )
    assert st == 503
    assert "sk_test_fake_secret_value_12345" not in err["detail"]
    assert HIGH_CODE_A not in err["detail"]
    assert "[redacted]" in err["detail"]

    bad_105b_client = _make_simple_client(
        transcript="बोलो",
        words=[{"word": "बोलो", "start": 0.25, "end": 0.75}],
        review_json="NOT JSON AT ALL",
    )
    st2, _, p2 = dispatch_public_custom_post(
        headers={"content-type": ct},
        body=body,
        environ=_base_enabled_env(),
        quota_store=store,
        sarvam_client_factory=lambda: bad_105b_client,
    )
    assert st2 == 200
    assert p2["analysis"]["observed_words"][0]["start"] == 0.25
    assert "request_id" not in json.dumps(p2)
    assert p2["review"]["reviews"] == []
    assert "did not complete cleanly" in p2["review"]["skipped_reason"].lower()


def test_parse_bounded_multipart_rejects_excess_fields():
    many = {f"f{i}": "x" for i in range(15)}
    ct, body = _build_multipart(many)
    with pytest.raises(Exception, match="Too many"):
        _parse_bounded_multipart(ct, body)


def test_per_code_cap_per_ip_cap_and_simultaneous_identical_race():
    store = ThreadSafeMockRedisEvalStore()
    fake = _make_simple_client(
        transcript="बोलो",
        words=[{"word": "बोलो", "start": 0.1, "end": 0.4}],
        stt_delay=0.05,
    )
    env = _base_enabled_env(
        BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS="20",
        BOLOBETTER_PUBLIC_ACCESS_CODES=f"{HIGH_CODE_A}:2,{HIGH_CODE_B}:5",
        BOLOBETTER_PUBLIC_PER_IP_MAX_REQUESTS="3",
    )

    ct_dup, body_dup = _build_multipart(
        {
            "intended_script": "नमस्ते दोस्त",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("dup.wav", "audio/wav", make_wav_bytes(1.1)),
        }
    )
    with ThreadPoolExecutor(max_workers=6) as pool:
        dup_statuses = list(
            pool.map(
                lambda _: dispatch_public_custom_post(
                    headers={"content-type": ct_dup},
                    body=body_dup,
                    client_ip="192.0.2.10",
                    environ=env,
                    quota_store=store,
                    sarvam_client_factory=lambda: fake,
                )[0],
                range(6),
            )
        )
    assert dup_statuses.count(200) == 1
    assert dup_statuses.count(409) == 5
    assert len(fake.speech_to_text.calls) == 1

    ct2, body2 = _build_multipart(
        {
            "intended_script": "दूसरा वाक्य",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("two.wav", "audio/wav", make_wav_bytes(1.2)),
        }
    )
    st2, _, _ = dispatch_public_custom_post(
        headers={"content-type": ct2},
        body=body2,
        client_ip="192.0.2.10",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert st2 == 200

    ct3, body3 = _build_multipart(
        {
            "intended_script": "तीसरा वाक्य",
            "consent": "true",
            "access_code": HIGH_CODE_A,
            "audio_file": ("three.wav", "audio/wav", make_wav_bytes(1.3)),
        }
    )
    st3, _, err3 = dispatch_public_custom_post(
        headers={"content-type": ct3},
        body=body3,
        client_ip="192.0.2.10",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert st3 == 429
    assert err3["code"] == "code_cap_reached"

    ct4, body4 = _build_multipart(
        {
            "intended_script": "चौथा वाक्य",
            "consent": "true",
            "access_code": HIGH_CODE_B,
            "audio_file": ("four.wav", "audio/wav", make_wav_bytes(1.4)),
        }
    )
    st4, _, _ = dispatch_public_custom_post(
        headers={"content-type": ct4},
        body=body4,
        client_ip="192.0.2.10",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert st4 == 200

    ct5, body5 = _build_multipart(
        {
            "intended_script": "पांचवां वाक्य",
            "consent": "true",
            "access_code": HIGH_CODE_B,
            "audio_file": ("five.wav", "audio/wav", make_wav_bytes(1.5)),
        }
    )
    st5, hdr5, err5 = dispatch_public_custom_post(
        headers={"content-type": ct5},
        body=body5,
        client_ip="192.0.2.10",
        environ=env,
        quota_store=store,
        sarvam_client_factory=lambda: fake,
    )
    assert st5 == 429
    assert err5["code"] == "ip_rate_limited"
    assert "Retry-After" in hdr5


def test_real_basehttphandler_wire_disabled():
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        with urllib.request.urlopen(base) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["enabled"] is False
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert resp.headers.get("Cache-Control") == "no-store"

        req = urllib.request.Request(
            base,
            data=b"--abc--\r\n",
            headers={"Content-Type": "multipart/form-data; boundary=abc"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req)
        assert exc_info.value.code == 503
        assert json.loads(exc_info.value.read().decode())["code"] == "feature_disabled"
    finally:
        server.shutdown()
        server.server_close()


def test_production_compatible_vercel_cold_start_in_clean_bundle(tmp_path: Path):
    """Simulate Vercel cold start copying ONLY non-.vercelignore files into a clean /var/task bundle."""
    repo_root = Path(__file__).resolve().parent.parent
    ignore_lines = [
        ln.strip()
        for ln in (repo_root / ".vercelignore").read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    ignored_rel = {ln.rstrip("/") for ln in ignore_lines}

    staging = tmp_path / "var_task"
    staging.mkdir()
    shutil.copytree(repo_root / "api", staging / "api")
    shutil.copy2(repo_root / "requirements.txt", staging / "requirements.txt")
    shutil.copy2(repo_root / "vercel.json", staging / "vercel.json")

    bolobetter_dst = staging / "bolobetter"
    bolobetter_dst.mkdir()
    for src in (repo_root / "bolobetter").iterdir():
        rel = f"bolobetter/{src.name}"
        if rel in ignored_rel:
            continue
        if src.is_file() and src.suffix == ".py":
            shutil.copy2(src, bolobetter_dst / src.name)

    script = (
        "import json\n"
        "from api.public_custom_test import dispatch_public_custom_get, dispatch_public_custom_post\n"
        "st, hdr, pol = dispatch_public_custom_get()\n"
        "assert st == 200 and pol['enabled'] is False and pol['configured'] is False\n"
        "st2, _, err2 = dispatch_public_custom_post(\n"
        "    headers={'content-type': 'multipart/form-data; boundary=x'},\n"
        "    body=b'--x--\\r\\n',\n"
        "    environ={'BOLOBETTER_PUBLIC_CUSTOM_ENABLED': 'true'},\n"
        ")\n"
        "assert st2 == 503 and err2['code'] == 'server_unconfigured'\n"
        "print('VERCEL_COLD_START_OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=staging,
        env={"PATH": os.environ.get("PATH", "")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Cold start failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "VERCEL_COLD_START_OK" in proc.stdout

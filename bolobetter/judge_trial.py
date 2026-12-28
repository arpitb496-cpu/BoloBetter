"""Independent, preview-only, one-attempt judge STT + caption translation.

Nothing is provisioned or enabled by importing this module. The durable grant
must be explicitly created by an administrator; this code never creates one.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import math
import os
import re
import struct
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

from sarvamai import SarvamAI
from .public_quota import DEDICATED_SUPABASE_HOST, SupabasePostgresRpcClient
from .srt import format_srt_timestamp

MAX_BODY = 450_000
MAX_WAV = 320_044
MAX_CHARS = 250
MAX_AUDIO_SECONDS = 10
SOURCE = "hi-IN"
TARGET = "ta-IN"
MAX_PROVIDER_SECONDS = 15
MAX_REQUEST_SECONDS = 35
_FIELDS = {"audio_base64", "intended_script", "source_language_code",
           "target_language_code", "access_code", "consent", "rights_confirmed"}
_HOST_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,100}\.vercel\.app\Z")
_CODE_RE = re.compile(r"[A-Za-z0-9_-]{32,128}\Z")
_SECRET_RE = re.compile(r"[0-9a-f]{64}\Z")
_SHA_RE = re.compile(r"[0-9a-f]{40}\Z")
_BRANCH = "feat/guarded-judge-stt-translation"


class TrialError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(message)

    def payload(self):
        return {"status": "rejected", "code": self.code, "message": self.message}


def _rejected(status, code, message):
    raise TrialError(status, code, message)


def _strong_code(value):
    return isinstance(value, str) and bool(_CODE_RE.fullmatch(value)) and len(set(value)) >= 16


def _true(value):
    return value == "true"


@dataclass(frozen=True)
class TrialConfig:
    enabled: bool
    host: str = ""
    campaign_id: str = ""
    code: str = field(default="", repr=False)
    hmac_key: str = field(default="", repr=False)
    sarvam_key: str = field(default="", repr=False)
    supabase_url: str = ""
    supabase_key: str = field(default="", repr=False)
    ready: bool = False

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None):
        env = os.environ if environ is None else environ
        enabled = _true(env.get("BOLOBETTER_JUDGE_TRIAL_ENABLED"))
        # Explicit release approval, exact branch URL and approved immutable SHA
        # required. Branch URL stays stable across preview redeploys; the SHA
        # check binds the enablement to one reviewed build.
        if not enabled:
            return cls(enabled=False)
        host = env.get("BOLOBETTER_JUDGE_TRIAL_PREVIEW_HOST", "")
        approved_sha = env.get("BOLOBETTER_JUDGE_TRIAL_APPROVED_SHA", "")
        campaign = env.get("BOLOBETTER_JUDGE_TRIAL_CAMPAIGN_ID", "")
        code = env.get("BOLOBETTER_JUDGE_TRIAL_INVITE_CODE", "")
        secret = env.get("BOLOBETTER_JUDGE_TRIAL_HMAC_SECRET", "")
        sarvam = env.get("BOLOBETTER_JUDGE_TRIAL_SARVAM_KEY", "")
        sb_url = env.get("BOLOBETTER_JUDGE_TRIAL_SUPABASE_URL", "")
        sb_key = env.get("BOLOBETTER_JUDGE_TRIAL_SUPABASE_SERVICE_ROLE_KEY", "")
        try:
            campaign_ok = str(uuid.UUID(campaign)) == campaign and uuid.UUID(campaign).version == 4
        except (ValueError, AttributeError):
            campaign_ok = False
        ready = (
            _true(env.get("BOLOBETTER_JUDGE_TRIAL_RELEASE_APPROVED"))
            and env.get("VERCEL") == "1"
            and env.get("VERCEL_ENV") == "preview"
            and env.get("VERCEL_GIT_COMMIT_REF") == _BRANCH
            and bool(_SHA_RE.fullmatch(approved_sha))
            and env.get("VERCEL_GIT_COMMIT_SHA") == approved_sha
            and env.get("VERCEL_BRANCH_URL") == host
            and env.get("VERCEL_PROJECT_PRODUCTION_URL") != host
            and bool(_HOST_RE.fullmatch(host))
            and campaign_ok and _strong_code(code)
            and bool(_SECRET_RE.fullmatch(secret)) and len(set(secret)) >= 12
            and 20 <= len(sarvam) <= 4096 and all(33 <= ord(c) <= 126 for c in sarvam)
            and sb_url == "https://" + DEDICATED_SUPABASE_HOST
            and 20 <= len(sb_key) <= 4096 and all(33 <= ord(c) <= 126 for c in sb_key)
        )
        return cls(enabled, host, campaign, code, secret, sarvam, sb_url, sb_key, bool(ready))


def _header(headers, name):
    vals = [v for k, v in headers.items() if k.lower() == name]
    return vals[0] if len(vals) == 1 and isinstance(vals[0], str) else ""


def _host_ok(config, headers):
    return _header(headers, "host") == config.host and _header(headers, "x-forwarded-proto") == "https"


def _ip(config, headers):
    try:
        # Vercel-owned forwarded client IP; no untrusted header/fallback.
        val = _header(headers, "x-vercel-forwarded-for")
        if not val or "," in val or "%" in val:
            raise ValueError()
        ip = ipaddress.ip_address(val)
        return str(ip)
    except ValueError:
        _rejected(403, "client_unverified", "A verified preview client is required.")


def digest(secret_hex: str, domain: str, value: bytes) -> str:
    return hmac.new(bytes.fromhex(secret_hex), domain.encode("ascii") + b":" + value, hashlib.sha256).hexdigest()


class TrialLedger:
    """Only calls the new append-only campaign's two RPCs; never old quota."""
    def __init__(self, config: TrialConfig, rpc=None):
        self.config = config
        self.rpc = rpc or SupabasePostgresRpcClient(config.supabase_url, config.supabase_key, timeout=2.0)

    def status(self) -> str:
        try:
            result = self.rpc.call_rpc("bb_judge_trial_status",
                {"p_campaign_id": self.config.campaign_id}, timeout=2.0)
            if result in ("available", "exhausted", "unavailable"):
                return result
        except Exception:
            pass
        return "unavailable"

    def reserve(self, operation, code_digest, ip_digest, fingerprint, timeout):
        if operation not in ("stt", "translation") or timeout <= 0:
            return False
        try:
            result = self.rpc.call_rpc("bb_judge_trial_reserve", {
                "p_campaign_id": self.config.campaign_id,
                "p_operation": operation, "p_code_digest": code_digest,
                "p_ip_digest": ip_digest, "p_fingerprint_digest": fingerprint,
            }, timeout=min(2.0, timeout))
            return result is True
        except Exception:
            # Outcome may be ambiguous: no replay, fallback or second RPC.
            return False


def status_payload(config, headers, *, ledger_factory=TrialLedger):
    overall = "disabled"
    if config.enabled:
        overall = "unavailable"
        if config.ready and _host_ok(config, headers):
            try:
                overall = ledger_factory(config).status()
                if overall not in ("available", "exhausted", "unavailable"):
                    overall = "unavailable"
            except Exception:
                pass
    msg = {
        "disabled": "This private automatic trial is disabled by default. Use the recorded demo or manual editor.",
        "unavailable": "This trial is not currently configured or granted. Use the recorded demo or manual editor.",
        "available": "One invited trial is available. A valid invitation and explicit consent are required.",
        "exhausted": "The one permitted trial was already reserved. Use the recorded demo or manual editor.",
    }[overall]
    return {"enabled": config.enabled, "status": overall, "message": msg,
            "max_audio_seconds": MAX_AUDIO_SECONDS, "max_script_chars": MAX_CHARS}


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("Duplicate field")
        out[key] = value
    return out


def _bad_constant(_):
    raise ValueError("Invalid JSON constant")


def _parse_body(body):
    if not isinstance(body, bytes) or len(body) > MAX_BODY:
        _rejected(413, "body_limit", "Trial request exceeds the permitted size.")
    try:
        value = json.loads(body.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_bad_constant)
    except (ValueError, UnicodeError, RecursionError):
        _rejected(400, "invalid_body", "A valid trial request is required.")
    if not isinstance(value, dict) or set(value) != _FIELDS:
        _rejected(400, "invalid_fields", "Only the documented trial fields are accepted.")
    if value["consent"] is not True or value["rights_confirmed"] is not True:
        _rejected(400, "consent_required", "Confirm processing consent and your right to use the clip.")
    if value["source_language_code"] != SOURCE or value["target_language_code"] != TARGET:
        _rejected(400, "unsupported_pair", "This trial supports Hindi speech and Tamil captions only.")
    script = value["intended_script"]
    if not isinstance(script, str) or len(script) > MAX_CHARS or not script.strip() or not any(c.isalnum() for c in script):
        _rejected(400, "invalid_script", "Enter a nonempty intended script of at most 250 characters.")
    code = value["access_code"]
    if not _strong_code(code):
        _rejected(401, "invite_required", "A valid invite is required.")
    audio = value["audio_base64"]
    if not isinstance(audio, str) or len(audio) > 4*((MAX_WAV+2)//3):
        _rejected(413, "audio_limit", "Use a 1–10 second canonical PCM WAV recording.")
    try:
        wav = base64.b64decode(audio, validate=True)
        if base64.b64encode(wav).decode("ascii") != audio:
            raise ValueError()
    except (binascii.Error, UnicodeError, ValueError):
        _rejected(400, "invalid_audio", "Upload canonical PCM16 mono WAV at 16 kHz.")
    duration = _wav_duration(wav)
    return script.strip(), code, wav, duration


def _wav_duration(wav):
    # Canonical 44-byte RIFF header, exactly one 16-byte fmt and one data chunk.
    # No metadata, filename, alternate chunks, trailing bytes or resampling.
    try:
        if len(wav) < 44 or len(wav) > MAX_WAV:
            raise ValueError()
        riff, size, wave, fmt, fmt_size, tag, channels, sample_rate, byte_rate, align, bits, data, data_size = struct.unpack_from(
            "<4sI4s4sIHHIIHH4sI", wav)
        if (riff, wave, fmt, fmt_size, tag, channels, sample_rate, byte_rate, align, bits, data) != (
                b"RIFF", b"WAVE", b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data"):
            raise ValueError()
        if size != len(wav)-8 or data_size != len(wav)-44 or data_size % 2:
            raise ValueError()
        if not 32000 <= data_size <= 320000:
            raise ValueError()
        return data_size / 32000
    except (ValueError, struct.error):
        _rejected(400, "invalid_audio", "Upload exactly 1–10 seconds of 16 kHz mono PCM16 WAV, with no metadata chunks.")


def _flat_text(value, max_chars):
    if not isinstance(value, str) or not value or len(value) > max_chars:
        raise ValueError()
    text = " ".join(value.split())
    if not text or not any(c.isalnum() for c in text) or "-->" in text:
        raise ValueError()
    return text


def _source_cue(response, duration):
    text = _flat_text(getattr(response, "transcript", None), MAX_CHARS)
    words = getattr(response, "words", None)
    if not isinstance(words, (list, tuple)) or not 1 <= len(words) <= 250:
        raise ValueError()
    start = end = None
    previous_start = -1.0
    previous_end = -1.0
    timing_texts = []
    for word in words:
        timing_texts.append(_flat_text(getattr(word, "text", None), MAX_CHARS))
        a, b = getattr(word, "start", None), getattr(word, "end", None)
        if type(a) not in (int, float) or type(b) not in (int, float):
            raise ValueError()
        if not (math.isfinite(a) and math.isfinite(b) and 0 <= a < b <= duration and a >= previous_start and b >= previous_end):
            raise ValueError()
        if start is None:
            start = a
        end = b
        previous_start, previous_end = a, b
    if start is None or end is None or "".join(text.split()) != "".join("".join(timing_texts).split()):
        raise ValueError()
    t0, t1 = format_srt_timestamp(start), format_srt_timestamp(end)
    if t0 >= t1:
        raise ValueError()
    return text, f"{t0} --> {t1}"


def _srt(timing, text):
    return f"1\n{timing}\n{text}\n"


def run_trial(config: TrialConfig, headers: Mapping[str, str], body: bytes, *,
              ledger_factory=TrialLedger, client_factory=None, clock=time.monotonic,
              deadline=None):
    deadline = clock() + MAX_REQUEST_SECONDS if deadline is None else deadline
    if not config.enabled:
        _rejected(503, "disabled", "The private automatic trial is disabled.")
    if not config.ready:
        _rejected(503, "unavailable", "The private automatic trial is unavailable.")
    if not _host_ok(config, headers) or _header(headers, "origin") != "https://" + config.host or _header(headers, "sec-fetch-site") not in ("", "same-origin"):
        _rejected(403, "origin", "Use the approved protected preview.")
    if _header(headers, "content-type").split(";", 1)[0].strip().lower() != "application/json":
        _rejected(400, "content_type", "Send the approved JSON trial format.")
    ip = _ip(config, headers)
    script, code, wav, duration = _parse_body(body)
    if not hmac.compare_digest(code, config.code):
        _rejected(401, "invite_required", "A valid invite is required.")
    code_hash = digest(config.hmac_key, "judge-code", code.encode("ascii"))
    ip_hash = digest(config.hmac_key, "judge-ip", ip.encode("ascii"))
    fingerprint = digest(config.hmac_key, "judge-request", hashlib.sha256(wav).digest() +
                         hashlib.sha256(script.encode("utf-8")).digest() + b"hi-IN:ta-IN")
    try:
        ledger = ledger_factory(config)
    except Exception:
        _rejected(503, "grant_unavailable", "Trial grant could not be verified; no request was sent.")

    def reserve(op):
        if deadline-clock() < 2.5:
            return False
        try:
            return ledger.reserve(op, code_hash, ip_hash, fingerprint, min(2.0, deadline-clock()-0.5)) is True
        except Exception:
            return False

    def call_timeout():
        # The provider timeout is never larger than 15s. Vercel's configured
        # 35s hard function cap is the outer wall-clock backstop.
        remaining = deadline-clock()-0.5
        if remaining < 1:
            raise TimeoutError()
        return min(MAX_PROVIDER_SECONDS, int(remaining))

    if not reserve("stt"):
        _rejected(429, "grant_denied", "The trial is unavailable, already used, or its grant could not be verified. Do not retry.")
    try:
        timeout = call_timeout()
        client = client_factory() if client_factory else SarvamAI(api_subscription_key=config.sarvam_key, timeout=MAX_PROVIDER_SECONDS)
        response = client.speech_to_text.transcribe(
            file=("judge_clip.wav", wav, "audio/wav"), model="saaras:v4", mode="transcribe",
            language_code=SOURCE, timestamp_granularity="word",
            request_options={"max_retries": 0, "timeout_in_seconds": timeout},
        )
        if clock() >= deadline:
            raise TimeoutError()
        observed, timing = _source_cue(response, duration)
    except Exception:
        _rejected(502, "stt_unverified", "Transcription did not yield a verified timed cue. The slot remains used. Do not retry.")

    partial = {"status": "stt_only", "observed_text": observed,
               "source_srt": _srt(timing, observed), "stt_calls": 1,
               "translation_calls": 0,
               "notice": "The timed transcript cue is available. Translation was not verified; the trial cannot be retried."}
    # Do not translate an unexpected detected language or an ambiguous response.
    if getattr(response, "language_code", None) != SOURCE:
        return partial
    if not reserve("translation"):
        return partial
    try:
        timeout = call_timeout()
        partial["translation_calls"] = 1
        translation = client.text.translate(
            input=observed, source_language_code=SOURCE, target_language_code=TARGET,
            model="mayura:v1", mode="formal", numerals_format="international",
            request_options={"max_retries": 0, "timeout_in_seconds": timeout},
        )
        if clock() >= deadline:
            raise TimeoutError()
        if getattr(translation, "source_language_code", None) not in (None, SOURCE):
            raise ValueError()
        translated = _flat_text(getattr(translation, "translated_text", None), 1000)
    except Exception:
        return partial
    return {"status": "completed", "observed_text": observed, "translated_text": translated,
            "source_srt": _srt(timing, observed), "target_srt": _srt(timing, translated),
            "stt_calls": 1, "translation_calls": 1,
            "notice": "Machine-generated draft; listen and review meaning. Both cues preserve the same provider-reported recording timestamps. Transcript differences do not prove pronunciation errors."}

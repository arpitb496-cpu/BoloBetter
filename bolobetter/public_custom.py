"""Isolated Phase 7 pipeline for gated, capped, temporary public custom audio testing."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from .audio import (
    MAX_AUDIO_SECONDS,
    PUBLIC_MAX_AUDIO_BYTES,
    PUBLIC_PREVIEW_AUDIO_EXTENSIONS,
    AudioSizeLimitError,
    AudioValidationError,
    ValidatedAudio,
    validate_strict_pcm_wav_bytes,
)
from .errors import format_safe_sarvam_error, redact_sensitive_text
from .normalization import tokenize_script
from .public_quota import (
    DEDICATED_SUPABASE_HOST,
    DuplicateSubmissionError,
    PostgresQuotaGuard,
    PostgresRpcProtocol,
    PublicQuotaGuard,
    QuotaExceededError,
    QuotaGuardProtocol,
    QuotaStoreProtocol,
    QuotaUnavailableError,
    RedisRestQuotaClient,
    SupabasePostgresRpcClient,
    hmac_identifier,
    make_submission_fingerprint,
)
from .review import (
    SARVAM_105B_MODEL,
    MismatchReviewResult,
    ModelReviewValidationError,
    review_mismatches,
)
from .stt import SAARAS_V4_MODEL, SUPPORTED_WORD_TIMESTAMP_MODES, analyze_narration

PUBLIC_MAX_SCRIPT_CHARS = 2000
PUBLIC_MAX_SCRIPT_WORDS = 350
PUBLIC_MAX_MULTIPART_BYTES = PUBLIC_MAX_AUDIO_BYTES + 256 * 1024
PUBLIC_MAX_105B_MISMATCHES_LIMIT = 10
PUBLIC_SUPPORTED_LANGUAGES: Tuple[str, ...] = ("hi-IN", "en-IN", "unknown")

# Enforce total budget safely inside Vercel Hobby's 60s function maxDuration.
DEFAULT_REQUEST_DEADLINE_SECONDS = 50.0
DEFAULT_MIN_STT_BUDGET_SECONDS = 8.0
DEFAULT_MIN_105B_REMAINING_SECONDS = 12.0
MIN_HIGH_ENTROPY_CODE_LENGTH = 24

_WEAK_CODE_PATTERNS = (
    "code1",
    "code2",
    "creator-alpha",
    "example",
    "sample",
    "placeholder",
    "changeme",
    "password",
    "secret",
    "demo",
    "123456",
)
_REQ_ID_BRACKET_RE = re.compile(r"\s*\[request_id=[^\]]+\]", re.IGNORECASE)

def build_retention_disclosure(enable_105b_review: bool, *, quota_backend: str = "") -> str:
    """Return exact first- vs third-party retention disclosure matching configured models."""
    if quota_backend == "postgres":
        quota_note = "(only pseudonymous HMAC quota counters persist in Supabase Postgres). "
    elif quota_backend == "redis":
        quota_note = "(only pseudonymous HMAC quota counters persist in Redis). "
    else:
        quota_note = "(only pseudonymous HMAC quota counters persist in the configured durable quota database). "
    if enable_105b_review:
        third_party = (
            "Your audio clip is sent once to Sarvam AI (saaras:v4 STT), and on small mismatch "
            "counts your script and transcript may also be sent to Sarvam 105B for spelling notes."
        )
    else:
        third_party = (
            "Only your PCM WAV audio clip (and filename) is sent to Sarvam AI for transcription "
            "(saaras:v4); your intended script stays in BoloBetter server memory for alignment and "
            "is not sent to the STT provider."
        )
    return (
        "BoloBetter handles your uploaded PCM WAV audio and script strictly in temporary server memory "
        "for this single check and never saves them to BoloBetter storage, databases, or server logs "
        + quota_note
        + third_party
        + " Sarvam AI may retain uploads under the server workspace's data-retention policy — "
        "BoloBetter cannot promise zero third-party retention. Test with non-sensitive clips only."
    )


PUBLIC_RETENTION_DISCLOSURE = build_retention_disclosure(True)
PUBLIC_PRONUNCIATION_DISCLAIMER = (
    "Word mismatches reflect script vs. automatic transcript differences (or spelling variation) "
    "only and do not prove spoken pronunciation errors. Verify directly by listening."
)


class PublicCustomError(Exception):
    """HTTP-mapped error for isolated public custom testing."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        code: str = "request_error",
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.status_code = status_code
        self.detail = detail
        self.code = code
        self.headers = headers or {}
        super().__init__(detail)


def _parse_bool(raw: Optional[str], default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(raw: Optional[str], default: int, *, minimum: int = 0, maximum: int = 100000) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except ValueError:
        return default
    return max(minimum, min(maximum, parsed))


def _parse_float(raw: Optional[str], default: float, *, minimum: float = 1.0, maximum: float = 55.0) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        parsed = float(raw.strip())
    except ValueError:
        return default
    return max(minimum, min(maximum, parsed))


def is_high_entropy_access_code(code: str) -> bool:
    """Reject short, predictable, or example codes (e.g. CODE1) before enabling preview access."""
    candidate = code.strip()
    if len(candidate) < MIN_HIGH_ENTROPY_CODE_LENGTH:
        return False
    if any(ch.isspace() for ch in candidate):
        return False
    lowered = candidate.lower()
    if any(pattern in lowered for pattern in _WEAK_CODE_PATTERNS):
        return False
    if len(set(candidate)) < 10:
        return False
    classes = sum(
        [
            any(ch.islower() for ch in candidate),
            any(ch.isupper() for ch in candidate),
            any(ch.isdigit() for ch in candidate),
            any(not ch.isalnum() for ch in candidate),
        ]
    )
    return classes >= 2


def _parse_access_codes(raw: str, default_limit: int) -> Tuple[Dict[str, int], bool]:
    """Parse server-side `CODE` or `CODE:LIMIT` entries and flag any weak code."""
    codes: Dict[str, int] = {}
    has_weak_code = False
    for entry in (raw or "").split(","):
        item = entry.strip()
        if not item:
            continue
        if ":" in item:
            code_part, limit_part = item.rsplit(":", 1)
            code_clean = code_part.strip()
            limit = _parse_int(limit_part, default_limit, minimum=1, maximum=10000)
        else:
            code_clean = item
            limit = default_limit
        if not code_clean:
            continue
        if not is_high_entropy_access_code(code_clean):
            has_weak_code = True
            continue
        codes[code_clean] = limit
    return codes, has_weak_code


@dataclass(frozen=True)
class PublicCustomConfig:
    """Server-side configuration parsed exclusively from environment variables."""

    enabled: bool
    sarvam_api_key: str
    upstash_rest_url: str
    upstash_rest_token: str
    quota_secret: str
    access_codes: Dict[str, int]
    quota_backend: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    weak_access_codes_rejected: bool = False
    owner_config_error: str = ""
    global_max_requests: int = 20
    per_code_max_requests: int = 3
    per_ip_max_requests: int = 6
    ip_window_seconds: int = 3600
    dedup_ttl_seconds: int = 120
    auth_fail_max: int = 15
    enable_105b_review: bool = True
    max_105b_mismatches: int = 5
    global_max_105b_calls: int = 20
    request_deadline_seconds: float = DEFAULT_REQUEST_DEADLINE_SECONDS
    min_105b_remaining_seconds: float = DEFAULT_MIN_105B_REMAINING_SECONDS
    allow_insecure_local_quota: bool = False

    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "PublicCustomConfig":
        env = environ if environ is not None else os.environ
        quota_backend = env.get("BOLOBETTER_PUBLIC_QUOTA_BACKEND", "").strip().lower()
        upstash_url = env.get("UPSTASH_REDIS_REST_URL", "").strip()
        upstash_token = env.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
        supabase_url = env.get("SUPABASE_URL", "").strip()
        supabase_key = env.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        explicit_secret = env.get("BOLOBETTER_PUBLIC_QUOTA_SECRET", "").strip()
        allow_local = _parse_bool(env.get("BOLOBETTER_PUBLIC_ALLOW_LOCAL_QUOTA"), default=False)

        owner_config_error = ""
        is_pg = quota_backend in ("postgres", "supabase")

        # Require explicit backend selection when Postgres vars are present (no silent fallback).
        if quota_backend and quota_backend not in ("postgres", "supabase", "redis", "upstash"):
            owner_config_error = f"Unsupported BOLOBETTER_PUBLIC_QUOTA_BACKEND '{quota_backend}'."
        elif not quota_backend and (supabase_url or supabase_key) and not (upstash_url and upstash_token):
            owner_config_error = "BOLOBETTER_PUBLIC_QUOTA_BACKEND must be explicitly set to 'postgres'."

        def _strict_exact_int(key: str, expected: int) -> Optional[int]:
            raw = env.get(key)
            if raw is None or not raw.strip():
                return None
            try:
                val = int(raw.strip())
            except ValueError:
                return None
            return val if val == expected else None

        if is_pg:
            parsed_sb = urllib.parse.urlparse(supabase_url.rstrip("/"))
            if (
                parsed_sb.scheme != "https"
                or parsed_sb.hostname != DEDICATED_SUPABASE_HOST
                or parsed_sb.port is not None
                or parsed_sb.path not in ("", "/")
                or parsed_sb.query
                or parsed_sb.fragment
                or parsed_sb.username is not None
                or parsed_sb.password is not None
            ):
                owner_config_error = f"SUPABASE_URL must be exact origin https://{DEDICATED_SUPABASE_HOST}."
            elif not supabase_key:
                owner_config_error = "SUPABASE_SERVICE_ROLE_KEY is required for Postgres quota."
            elif not is_high_entropy_access_code(explicit_secret):
                owner_config_error = "BOLOBETTER_PUBLIC_QUOTA_SECRET must be high-entropy (>=24 chars)."
            elif allow_local:
                owner_config_error = "BOLOBETTER_PUBLIC_ALLOW_LOCAL_QUOTA must be false for Postgres owner mode."
            else:
                g_val = _strict_exact_int("BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS", 1)
                c_val = _strict_exact_int("BOLOBETTER_PUBLIC_PER_CODE_MAX_REQUESTS", 1)
                i_val = _strict_exact_int("BOLOBETTER_PUBLIC_PER_IP_MAX_REQUESTS", 1)
                m105_val = _strict_exact_int("BOLOBETTER_PUBLIC_GLOBAL_MAX_105B_CALLS", 0)
                raw_105b = (env.get("BOLOBETTER_PUBLIC_ENABLE_105B_REVIEW") or "").strip().lower()
                if g_val is None or c_val is None or i_val is None:
                    owner_config_error = "Postgres owner mode requires explicit global, per-code, and per-IP caps equal to 1."
                elif raw_105b not in ("false", "0", "no", "off") or m105_val is None:
                    owner_config_error = "Postgres owner mode requires BOLOBETTER_PUBLIC_ENABLE_105B_REVIEW=false and BOLOBETTER_PUBLIC_GLOBAL_MAX_105B_CALLS=0."
                else:
                    # Also reject any access code entry specifying a limit != 1 or malformed limit
                    for entry in (env.get("BOLOBETTER_PUBLIC_ACCESS_CODES", "") or "").split(","):
                        item = entry.strip()
                        if item and ":" in item:
                            _, lim_part = item.rsplit(":", 1)
                            try:
                                if int(lim_part.strip()) != 1:
                                    owner_config_error = "Postgres owner mode requires every access code limit to equal 1."
                                    break
                            except ValueError:
                                owner_config_error = "Malformed access code limit."
                                break

            per_code_default = 1
            global_max = 1
            per_ip_max = 1
            enable_105b = False
            global_105b_calls = 0
            secret = explicit_secret
        else:
            per_code_default = _parse_int(
                env.get("BOLOBETTER_PUBLIC_PER_CODE_MAX_REQUESTS"),
                3,
                minimum=1,
                maximum=1000,
            )
            global_max = _parse_int(
                env.get("BOLOBETTER_PUBLIC_GLOBAL_MAX_REQUESTS"), 20, minimum=1, maximum=10000
            )
            per_ip_max = _parse_int(
                env.get("BOLOBETTER_PUBLIC_PER_IP_MAX_REQUESTS"), 6, minimum=1, maximum=1000
            )
            enable_105b = _parse_bool(env.get("BOLOBETTER_PUBLIC_ENABLE_105B_REVIEW"), default=True)
            global_105b_calls = _parse_int(
                env.get("BOLOBETTER_PUBLIC_GLOBAL_MAX_105B_CALLS"), 20, minimum=0, maximum=10000
            )
            secret = explicit_secret or upstash_token

        codes, has_weak = _parse_access_codes(env.get("BOLOBETTER_PUBLIC_ACCESS_CODES", ""), per_code_default)
        return cls(
            enabled=_parse_bool(env.get("BOLOBETTER_PUBLIC_CUSTOM_ENABLED"), default=False),
            sarvam_api_key=env.get("SARVAM_API_KEY", "").strip(),
            upstash_rest_url=upstash_url,
            upstash_rest_token=upstash_token,
            quota_secret=secret,
            access_codes=codes,
            quota_backend=quota_backend,
            supabase_url=supabase_url,
            supabase_service_role_key=supabase_key,
            weak_access_codes_rejected=has_weak,
            owner_config_error=owner_config_error,
            global_max_requests=global_max,
            per_code_max_requests=per_code_default,
            per_ip_max_requests=per_ip_max,
            ip_window_seconds=_parse_int(
                env.get("BOLOBETTER_PUBLIC_IP_WINDOW_SECONDS"), 3600, minimum=60, maximum=86400
            ),
            dedup_ttl_seconds=_parse_int(
                env.get("BOLOBETTER_PUBLIC_DEDUP_SECONDS"), 120, minimum=10, maximum=3600
            ),
            auth_fail_max=_parse_int(
                env.get("BOLOBETTER_PUBLIC_AUTH_FAIL_MAX"), 15, minimum=3, maximum=500
            ),
            enable_105b_review=enable_105b,
            max_105b_mismatches=_parse_int(
                env.get("BOLOBETTER_PUBLIC_MAX_105B_MISMATCHES"),
                5,
                minimum=0,
                maximum=PUBLIC_MAX_105B_MISMATCHES_LIMIT,
            ),
            global_max_105b_calls=global_105b_calls,
            request_deadline_seconds=_parse_float(
                env.get("BOLOBETTER_PUBLIC_REQUEST_DEADLINE_SECONDS"),
                DEFAULT_REQUEST_DEADLINE_SECONDS,
                minimum=1.0,
                maximum=55.0,
            ),
            min_105b_remaining_seconds=_parse_float(
                env.get("BOLOBETTER_PUBLIC_MIN_105B_REMAINING_SECONDS"),
                DEFAULT_MIN_105B_REMAINING_SECONDS,
                minimum=1.0,
                maximum=45.0,
            ),
            allow_insecure_local_quota=allow_local,
        )

    def resolved_quota_backend(self) -> str:
        if self.quota_backend:
            if self.quota_backend in ("postgres", "supabase"):
                return "postgres"
            if self.quota_backend in ("redis", "upstash"):
                return "redis"
            return "invalid"
        if self.upstash_rest_url and self.upstash_rest_token:
            return "redis"
        return ""

    def has_quota_credentials(self) -> bool:
        if self.owner_config_error:
            return False
        backend = self.resolved_quota_backend()
        if backend == "postgres":
            return bool(self.supabase_url and self.supabase_service_role_key and self.quota_secret)
        if backend == "redis":
            return bool(self.upstash_rest_url and self.upstash_rest_token and self.quota_secret)
        return False

    def is_ready(self, *, has_injected_store: bool = False, has_injected_client: bool = False) -> bool:
        if self.owner_config_error:
            return False
        has_key = has_injected_client or (
            bool(self.sarvam_api_key) and self.sarvam_api_key != "your_sarvam_api_key_here"
        )
        has_quota = has_injected_store or self.has_quota_credentials()
        has_valid_codes = bool(self.access_codes) and not self.weak_access_codes_rejected
        return bool(self.enabled and has_key and has_valid_codes and has_quota)

    def secret_redactions(self, *, extra: Tuple[str, ...] = ()) -> Tuple[str, ...]:
        values = [
            self.sarvam_api_key,
            self.upstash_rest_token,
            self.supabase_service_role_key,
            self.quota_secret,
        ]
        values.extend(self.access_codes.keys())
        values.extend(x for x in extra if x)
        return tuple(v for v in values if v and len(v) >= 4)


def _match_access_code(provided: str, configured_codes: Mapping[str, int]) -> Optional[Tuple[str, int]]:
    """Constant-time scan across configured high-entropy access codes."""
    matched_code: Optional[str] = None
    matched_limit: Optional[int] = None
    candidate = provided.strip()
    if not candidate:
        return None
    for known_code, limit in configured_codes.items():
        if hmac.compare_digest(candidate.encode("utf-8"), known_code.encode("utf-8")):
            matched_code = known_code
            matched_limit = limit
    if matched_code is not None and matched_limit is not None:
        return matched_code, matched_limit
    return None


def validate_public_inputs(
    *,
    intended_script: str,
    consent: str,
    language_code: str,
    mode: str,
    audio_bytes: bytes,
    filename: str,
    content_type: Optional[str],
) -> ValidatedAudio:
    """Enforce consent, script bounds, language/mode, byte limit, and strict PCM WAV integrity."""
    if not _parse_bool(consent, default=False):
        raise PublicCustomError(
            400,
            "Explicit processing consent is required before sending audio for transcription.",
            code="consent_required",
        )

    cleaned_script = (intended_script or "").strip()
    if not cleaned_script:
        raise PublicCustomError(400, "Intended script cannot be empty.", code="empty_script")
    if len(cleaned_script) > PUBLIC_MAX_SCRIPT_CHARS:
        raise PublicCustomError(
            400,
            f"Intended script exceeds the {PUBLIC_MAX_SCRIPT_CHARS:,} character limit.",
            code="script_too_long",
        )

    ref_tokens = tokenize_script(cleaned_script)
    if not ref_tokens or not any(ch.isalnum() for tok in ref_tokens for ch in tok.normalized):
        raise PublicCustomError(
            400,
            "Intended script must contain at least one spoken word.",
            code="invalid_script",
        )
    if len(ref_tokens) > PUBLIC_MAX_SCRIPT_WORDS:
        raise PublicCustomError(
            400,
            f"Intended script exceeds the {PUBLIC_MAX_SCRIPT_WORDS} word limit for 30s clips.",
            code="too_many_words",
        )

    if language_code not in PUBLIC_SUPPORTED_LANGUAGES:
        raise PublicCustomError(
            400,
            f"Unsupported language '{language_code}'. Choose one of: {', '.join(PUBLIC_SUPPORTED_LANGUAGES)}.",
            code="unsupported_language",
        )
    if mode not in SUPPORTED_WORD_TIMESTAMP_MODES:
        raise PublicCustomError(
            400,
            f"Unsupported mode '{mode}'. Choose one of: {', '.join(SUPPORTED_WORD_TIMESTAMP_MODES)}.",
            code="unsupported_mode",
        )

    try:
        return validate_strict_pcm_wav_bytes(
            audio_bytes,
            filename,
            content_type,
            max_seconds=MAX_AUDIO_SECONDS,
            max_bytes=PUBLIC_MAX_AUDIO_BYTES,
        )
    except AudioSizeLimitError as exc:
        raise PublicCustomError(413, str(exc), code="payload_too_large") from exc
    except AudioValidationError as exc:
        raise PublicCustomError(400, str(exc), code="invalid_audio") from exc


def _resolve_quota_guard(
    config: PublicCustomConfig,
    *,
    quota_store: Optional[Any] = None,
) -> QuotaGuardProtocol:
    if quota_store is not None:
        if hasattr(quota_store, "call_rpc"):
            return PostgresQuotaGuard(quota_store)
        return PublicQuotaGuard(quota_store)
    backend = config.resolved_quota_backend()
    if backend == "postgres":
        return PostgresQuotaGuard(
            SupabasePostgresRpcClient(
                config.supabase_url,
                config.supabase_service_role_key,
                allow_insecure_local=config.allow_insecure_local_quota,
            )
        )
    if backend == "redis":
        return PublicQuotaGuard(
            RedisRestQuotaClient(
                config.upstash_rest_url,
                config.upstash_rest_token,
                allow_insecure_local=config.allow_insecure_local_quota,
            )
        )
    raise QuotaUnavailableError(
        "Durable quota backend is not configured or unrecognized (fail-closed)."
    )


def get_public_custom_policy(
    config: PublicCustomConfig,
    *,
    quota_store: Optional[QuotaStoreProtocol] = None,
    has_injected_client: bool = False,
) -> Dict[str, Any]:
    """Return non-secret runtime capability & policy status (never fails open)."""
    ready = config.is_ready(
        has_injected_store=quota_store is not None,
        has_injected_client=has_injected_client,
    )
    quota_exhausted = False
    status_reason = ""

    if not config.enabled:
        status_reason = (
            "Public custom audio testing is disabled by default on this deployment. "
            "Use Try recorded demo or run BoloBetter locally with your own credentials."
        )
    elif config.weak_access_codes_rejected:
        ready = False
        status_reason = (
            "Public custom audio testing is unavailable: access codes must meet minimum "
            "high-entropy security requirements (>= 24 characters)."
        )
    elif not ready:
        status_reason = (
            "Public custom audio testing is unavailable: required server access codes, "
            "API key, or durable quota storage is not configured."
        )
    else:
        try:
            guard = _resolve_quota_guard(config, quota_store=quota_store)
            quota_exhausted = guard.is_global_exhausted(global_max=config.global_max_requests)
            if quota_exhausted:
                status_reason = (
                    "Global public custom testing budget is exhausted for this deployment. "
                    "Try the recorded demo instead."
                )
        except QuotaUnavailableError:
            ready = False
            status_reason = (
                "Public custom audio testing is temporarily unavailable because quota storage "
                "could not be verified (fail-closed)."
            )

    return {
        "enabled": config.enabled,
        "configured": ready,
        "quota_exhausted": quota_exhausted,
        "status_reason": status_reason,
        "access_code_required": True,
        "max_audio_seconds": MAX_AUDIO_SECONDS,
        "max_audio_bytes": PUBLIC_MAX_AUDIO_BYTES,
        "max_script_chars": PUBLIC_MAX_SCRIPT_CHARS,
        "max_script_words": PUBLIC_MAX_SCRIPT_WORDS,
        "enable_105b_review": config.enable_105b_review,
        "max_105b_mismatches": config.max_105b_mismatches,
        "request_deadline_seconds": config.request_deadline_seconds,
        "supported_languages": list(PUBLIC_SUPPORTED_LANGUAGES),
        "supported_modes": list(SUPPORTED_WORD_TIMESTAMP_MODES),
        "supported_audio_formats": sorted(PUBLIC_PREVIEW_AUDIO_EXTENSIONS),
        "retention_disclosure": build_retention_disclosure(
            config.enable_105b_review,
            quota_backend=config.resolved_quota_backend(),
        ),
        "pronunciation_disclaimer": PUBLIC_PRONUNCIATION_DISCLAIMER,
    }


def _safe_error_detail(config: PublicCustomConfig, raw: str, *, provided_code: str = "") -> str:
    scrubbed = redact_sensitive_text(raw, extra_secrets=config.secret_redactions(extra=(provided_code,)))
    return _REQ_ID_BRACKET_RE.sub("", scrubbed).strip()


def run_public_custom_check(
    *,
    config: PublicCustomConfig,
    intended_script: str,
    audio_bytes: bytes,
    filename: str,
    content_type: Optional[str],
    language_code: str,
    mode: str,
    consent: str,
    access_code: str,
    client_ip: str,
    quota_store: Optional[QuotaStoreProtocol] = None,
    sarvam_client_factory: Optional[Callable[[], SarvamAI]] = None,
    clock: Optional[Callable[[], float]] = None,
) -> Dict[str, Any]:
    """Validate everything, enforce deadline & durable quota, run Saaras v4 + optional capped 105B."""
    now_fn = clock if clock is not None else time.monotonic
    deadline = now_fn() + config.request_deadline_seconds

    def _remaining() -> float:
        return deadline - now_fn()

    if not config.enabled:
        raise PublicCustomError(
            503,
            "Public custom audio testing is disabled by default on this deployment.",
            code="feature_disabled",
        )

    if config.weak_access_codes_rejected:
        raise PublicCustomError(
            503,
            "Public custom audio testing is disabled due to insufficient access-code entropy.",
            code="weak_access_code_config",
        )

    if config.owner_config_error:
        raise PublicCustomError(
            503,
            config.owner_config_error,
            code="server_unconfigured",
        )

    if not config.is_ready(
        has_injected_store=quota_store is not None,
        has_injected_client=sarvam_client_factory is not None,
    ):
        raise PublicCustomError(
            503,
            "Public custom audio testing is unavailable: required server configuration is missing.",
            code="server_unconfigured",
        )

    # 1. Validate inputs strictly before touching quota storage or upstream APIs.
    validated_audio = validate_public_inputs(
        intended_script=intended_script,
        consent=consent,
        language_code=language_code,
        mode=mode,
        audio_bytes=audio_bytes,
        filename=filename,
        content_type=content_type,
    )

    # 2. Verify access code & verify durable quota availability (fail closed on Redis unavailability).
    try:
        guard = _resolve_quota_guard(config, quota_store=quota_store)
    except QuotaUnavailableError as exc:
        raise PublicCustomError(
            503,
            "Public custom audio testing is unavailable because quota storage cannot be verified.",
            code="quota_unavailable",
        ) from exc

    ip_digest = hmac_identifier(config.quota_secret, "ip", client_ip or "unknown-ip")
    matched = _match_access_code(access_code, config.access_codes)
    if matched is None:
        try:
            guard.record_auth_failure(
                ip_digest=ip_digest,
                max_failures=config.auth_fail_max,
                window_seconds=config.ip_window_seconds,
                timeout=min(3.0, max(0.5, _remaining())),
            )
        except QuotaExceededError as exc:
            headers = {"Retry-After": str(exc.retry_after_seconds)} if exc.retry_after_seconds else {}
            raise PublicCustomError(429, str(exc), code=exc.code, headers=headers) from exc
        except QuotaUnavailableError as exc:
            raise PublicCustomError(
                503,
                "Public custom audio testing is unavailable because quota storage cannot be verified.",
                code="quota_unavailable",
            ) from exc
        raise PublicCustomError(
            401,
            "Valid creator access code is required for public custom audio testing.",
            code="invalid_access_code",
        )

    matched_code, code_limit = matched
    code_digest = hmac_identifier(config.quota_secret, "code", matched_code)
    audio_sha = hashlib.sha256(validated_audio.data).hexdigest()
    script_sha = hashlib.sha256(intended_script.strip().encode("utf-8")).hexdigest()
    fingerprint = make_submission_fingerprint(
        secret=config.quota_secret,
        code_digest=code_digest,
        audio_sha256=audio_sha,
        script_sha256=script_sha,
        language_code=language_code,
        mode=mode,
    )

    rem_before_reserve = _remaining()
    if rem_before_reserve < DEFAULT_MIN_STT_BUDGET_SECONDS:
        raise PublicCustomError(
            504,
            "Request deadline exceeded before scheduling upstream transcription.",
            code="request_deadline_exceeded",
        )

    try:
        reservation = guard.reserve_custom_request(
            code_digest=code_digest,
            ip_digest=ip_digest,
            fingerprint_digest=fingerprint,
            global_max=config.global_max_requests,
            code_max=code_limit,
            ip_max=config.per_ip_max_requests,
            ip_window_seconds=config.ip_window_seconds,
            dedup_ttl_seconds=config.dedup_ttl_seconds,
            timeout=min(3.0, max(0.5, rem_before_reserve - DEFAULT_MIN_STT_BUDGET_SECONDS + 1.0)),
        )
    except DuplicateSubmissionError as exc:
        raise PublicCustomError(409, str(exc), code="duplicate_submission") from exc
    except QuotaExceededError as exc:
        headers = {"Retry-After": str(exc.retry_after_seconds)} if exc.retry_after_seconds else {}
        raise PublicCustomError(429, str(exc), code=exc.code, headers=headers) from exc
    except QuotaUnavailableError as exc:
        raise PublicCustomError(
            503,
            "Public custom audio testing is unavailable because quota storage cannot be verified.",
            code="quota_unavailable",
        ) from exc

    # 3. Single bounded Saaras v4 transcription request strictly within remaining Vercel deadline.
    rem_for_stt = _remaining()
    if rem_for_stt < DEFAULT_MIN_STT_BUDGET_SECONDS:
        guard.release_dedup_key(reservation.fingerprint_key, timeout=1.5)
        raise PublicCustomError(
            504,
            "Insufficient time budget remaining within function limit before transcription.",
            code="request_deadline_exceeded",
        )

    stt_timeout = min(35.0, max(5.0, rem_for_stt - 3.0))
    client = (
        sarvam_client_factory()
        if sarvam_client_factory is not None
        else SarvamAI(api_subscription_key=config.sarvam_api_key, timeout=stt_timeout)
    )
    try:
        analysis = analyze_narration(
            intended_script=intended_script.strip(),
            audio=validated_audio,
            mode=mode,
            language_code=language_code,
            client=client,
            timeout_seconds=stt_timeout,
        )
    except ApiError as exc:
        guard.release_dedup_key(reservation.fingerprint_key, timeout=min(1.5, max(0.5, _remaining())))
        status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
        msg = _safe_error_detail(
            config,
            format_safe_sarvam_error(exc, extra_secrets=config.secret_redactions(extra=(access_code,))),
            provided_code=access_code,
        )
        raise PublicCustomError(status, msg, code="upstream_api_error") from exc
    except Exception as exc:
        guard.release_dedup_key(reservation.fingerprint_key, timeout=min(1.5, max(0.5, _remaining())))
        safe_name = _safe_error_detail(config, type(exc).__name__, provided_code=access_code)
        raise PublicCustomError(
            502,
            f"Upstream transcription failed cleanly ({safe_name}).",
            code="upstream_error",
        ) from exc

    # 4. Conditional & capped Sarvam 105B contextual notes (graceful skip on low remaining budget or Redis failure).
    issue_count = len(analysis.alignment.potential_issues)
    rem_after_stt = _remaining()
    review_result: Optional[MismatchReviewResult] = None

    if issue_count == 0:
        review_result = MismatchReviewResult(
            model=SARVAM_105B_MODEL,
            request_id=None,
            reviews=[],
            skipped_reason="No mismatches detected; Sarvam 105B skipped to save credits.",
        )
    elif not config.enable_105b_review:
        review_result = MismatchReviewResult(
            model=SARVAM_105B_MODEL,
            request_id=None,
            reviews=[],
            skipped_reason="Optional Sarvam 105B contextual notes are disabled on this route.",
        )
    elif issue_count > config.max_105b_mismatches:
        review_result = MismatchReviewResult(
            model=SARVAM_105B_MODEL,
            request_id=None,
            reviews=[],
            skipped_reason=(
                f"Found {issue_count} mismatches (105B cap is {config.max_105b_mismatches}); "
                "compare audio and transcript directly."
            ),
        )
    elif rem_after_stt < config.min_105b_remaining_seconds:
        review_result = MismatchReviewResult(
            model=SARVAM_105B_MODEL,
            request_id=None,
            reviews=[],
            skipped_reason=(
                "Remaining request time budget is below threshold for optional Sarvam 105B review; "
                "audio playback, alignment, and SRT export remain ready."
            ),
        )
    else:
        slot_state = guard.reserve_105b_review(
            global_max_105b=config.global_max_105b_calls,
            timeout=min(2.5, max(0.5, rem_after_stt - 2.0)),
        )
        if slot_state == "cap_reached":
            review_result = MismatchReviewResult(
                model=SARVAM_105B_MODEL,
                request_id=None,
                reviews=[],
                skipped_reason=(
                    "Global Sarvam 105B review cap reached; audio playback, alignment, and SRT export remain ready."
                ),
            )
        elif slot_state == "unavailable":
            review_result = MismatchReviewResult(
                model=SARVAM_105B_MODEL,
                request_id=None,
                reviews=[],
                skipped_reason=(
                    "Optional Sarvam 105B review skipped because quota storage failed after transcription; "
                    "audio playback, alignment, and SRT export remain ready."
                ),
            )
        else:
            rem_for_review = _remaining()
            if rem_for_review < config.min_105b_remaining_seconds:
                review_result = MismatchReviewResult(
                    model=SARVAM_105B_MODEL,
                    request_id=None,
                    reviews=[],
                    skipped_reason=(
                        "Remaining request time budget is below threshold for optional Sarvam 105B review; "
                        "audio playback, alignment, and SRT export remain ready."
                    ),
                )
            else:
                review_timeout = int(max(5, min(20, rem_for_review - 2.0)))
                try:
                    review_result = review_mismatches(
                        intended_script=analysis.intended_script,
                        observed_transcript=analysis.observed_transcript,
                        alignment=analysis.alignment,
                        client=client,
                        timeout_seconds=review_timeout,
                    )
                except (ModelReviewValidationError, ApiError, Exception):
                    review_result = MismatchReviewResult(
                        model=SARVAM_105B_MODEL,
                        request_id=None,
                        reviews=[],
                        skipped_reason=(
                            "Optional Sarvam 105B review did not complete cleanly; "
                            "verify differences directly by listening."
                        ),
                    )

    # 5. Scrub upstream request IDs from public custom result JSON before returning.
    analysis_dict = dict(analysis.to_dict())
    analysis_dict.pop("request_id", None)
    review_dict = dict(review_result.to_dict())
    review_dict.pop("request_id", None)

    return {
        "mode": "public_custom_ephemeral",
        "ephemeral": True,
        "retention_disclosure": build_retention_disclosure(
            bool(config.enable_105b_review and config.global_max_105b_calls > 0),
            quota_backend=config.resolved_quota_backend(),
        ),
        "pronunciation_disclaimer": PUBLIC_PRONUNCIATION_DISCLAIMER,
        "analysis": analysis_dict,
        "review": review_dict,
    }

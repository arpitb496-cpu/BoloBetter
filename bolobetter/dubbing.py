"""Local-only Content Studio Dubbing integration via official Sarvam Dubbing API.

Default OFF (`BOLOBETTER_DUBBING_ENABLED=false`). Uses `voice_cloning=false` with
15 documented preset voice IDs, `num_speakers=1`, and `editor_flow=false`.
Enforces a single authorized job across sessions (never creating/starting a second
job after failure, timeout, or ambiguous errors) and never exposes API keys,
signed URLs, or job IDs publicly.
"""

from __future__ import annotations

import math
import os
import re
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlparse

from sarvamai import SarvamAI

from .errors import redact_sensitive_text

DUBBING_MIN_DURATION_SECONDS = 1.0
DUBBING_MAX_DURATION_SECONDS = 10.0
DUBBING_RATE_INR_PER_MIN = 40.0
DUBBING_MAX_DOWNLOAD_BYTES = 15 * 1024 * 1024
DUBBING_UPLOAD_TIMEOUT_SECONDS = 60.0
DEFAULT_REQUEST_TIMEOUT_SECONDS = 30.0
DEFAULT_POLL_INTERVAL_SECONDS = 15.0
DEFAULT_OVERALL_DEADLINE_SECONDS = 360.0
DEFAULT_MAX_LIVE_POLLS = 20
DEFAULT_MAX_EXPORT_POLLS = 12

# 39 documented source languages (38 + auto) per Sarvam Dubbing API / SDK
DUBBING_SOURCE_LANGUAGES: Dict[str, str] = {
    "auto": "Auto-detect source",
    "hi-IN": "Hindi (hi-IN)",
    "en-IN": "English — India (en-IN)",
    "bn-IN": "Bengali (bn-IN)",
    "gu-IN": "Gujarati (gu-IN)",
    "kn-IN": "Kannada (kn-IN)",
    "ml-IN": "Malayalam (ml-IN)",
    "mr-IN": "Marathi (mr-IN)",
    "or-IN": "Odia (or-IN)",
    "pa-IN": "Punjabi (pa-IN)",
    "ta-IN": "Tamil (ta-IN)",
    "te-IN": "Telugu (te-IN)",
    "as-IN": "Assamese (as-IN)",
    "kok-IN": "Konkani (kok-IN)",
    "ne-IN": "Nepali (ne-IN)",
    "ur-IN": "Urdu (ur-IN)",
    "brx-IN": "Bodo (brx-IN)",
    "doi-IN": "Dogri (doi-IN)",
    "ks-IN": "Kashmiri (ks-IN)",
    "mai-IN": "Maithili (mai-IN)",
    "mni-IN": "Manipuri (mni-IN)",
    "sa-IN": "Sanskrit (sa-IN)",
    "sat-IN": "Santali (sat-IN)",
    "sd-IN": "Sindhi (sd-IN)",
    "ar-SA": "Arabic (ar-SA)",
    "zh-CN": "Chinese (zh-CN)",
    "nl-NL": "Dutch (nl-NL)",
    "fr-FR": "French (fr-FR)",
    "de-DE": "German (de-DE)",
    "id-ID": "Indonesian (id-ID)",
    "it-IT": "Italian (it-IT)",
    "ja-JP": "Japanese (ja-JP)",
    "ko-KR": "Korean (ko-KR)",
    "pl-PL": "Polish (pl-PL)",
    "pt-BR": "Portuguese (pt-BR)",
    "ru-RU": "Russian (ru-RU)",
    "es-ES": "Spanish (es-ES)",
    "tr-TR": "Turkish (tr-TR)",
    "vi-VN": "Vietnamese (vi-VN)",
}

# 12 documented target languages per Sarvam Dubbing API / SDK
DUBBING_TARGET_LANGUAGES: Dict[str, str] = {
    "en-IN": "English — India (en-IN)",
    "hi-IN": "Hindi (hi-IN)",
    "ta-IN": "Tamil (ta-IN)",
    "te-IN": "Telugu (te-IN)",
    "kn-IN": "Kannada (kn-IN)",
    "ml-IN": "Malayalam (ml-IN)",
    "bn-IN": "Bengali (bn-IN)",
    "mr-IN": "Marathi (mr-IN)",
    "gu-IN": "Gujarati (gu-IN)",
    "pa-IN": "Punjabi (pa-IN)",
    "or-IN": "Odia (or-IN)",
    "as-IN": "Assamese (as-IN)",
}

# All 15 documented preset voices for voice_cloning=false, num_speakers=1
DUBBING_PRESET_VOICES: Tuple[Tuple[str, str], ...] = (
    ("ritu", "Ritu — Expressive & Lively (Female)"),
    ("priya", "Priya — Cheerful & Engaging (Female)"),
    ("pooja", "Pooja — Cheerful & Engaging (Female)"),
    ("simran", "Simran — Rich & Mature (Female)"),
    ("kavya", "Kavya — Polished & Articulate (Female)"),
    ("ishita", "Ishita — Polished & Articulate (Female)"),
    ("shreya", "Shreya — Energetic & Warm (Female)"),
    ("shubh", "Shubh — Confident & Bold (Male)"),
    ("rahul", "Rahul — Warm & Clear (Male)"),
    ("rohan", "Rohan — Calm & Conversational (Male)"),
    ("amit", "Amit — Steady & Informative (Male)"),
    ("dev", "Dev — Crisp & Direct (Male)"),
    ("ratan", "Ratan — Deep & Authoritative (Male)"),
    ("manan", "Manan — Clear & Balanced (Male)"),
    ("sumit", "Sumit — Smooth & Natural (Male)"),
)
DUBBING_PRESET_VOICE_IDS = frozenset(v[0] for v in DUBBING_PRESET_VOICES)

DUBBING_PACE_PRESETS: Tuple[str, ...] = ("slow", "moderate", "normal", "fast")


class DubbingValidationError(ValueError):
    """Raised when dubbing configuration, permissions, consent, or media bounds fail."""


class DubbingTimeoutError(TimeoutError):
    """Raised when bounded dubbing status/export polling exceeds polls or overall deadline."""


class DubbingUpstreamError(RuntimeError):
    """Raised when Sarvam Dubbing job creation, upload, start, or export fails."""


@dataclass(frozen=True)
class DubbingJobHandle:
    """Private server-side handle for an active/completed/timed-out dubbing job."""

    job_id: str
    source_language_code: str
    target_language_code: str
    voice_id: str
    pace_preset: str
    source_duration_seconds: float
    billed_seconds: int
    estimated_credits_inr: float
    started_monotonic: float


@dataclass(frozen=True)
class DubbingResult:
    """Completed local dubbing output with original and dubbed timing kept strictly separate."""

    source_language_code: str
    target_language_code: str
    voice_id: str
    pace_preset: str
    source_duration_seconds: float
    billed_seconds: int
    estimated_credits_inr: float
    latency_ms: float
    live_poll_count: int
    export_poll_count: int
    dub_audio_bytes: bytes
    dub_audio_content_type: str
    dub_srt_text: str
    human_review_required: bool = True
    voice_cloning: bool = False
    num_speakers: int = 1
    editor_flow: bool = False

    def to_public_dict(self) -> Dict[str, Any]:
        """Serialize dubbing metadata for the local UI without exposing job IDs or signed URLs."""
        return {
            "completed": True,
            "status": "completed",
            "source_language_code": self.source_language_code,
            "target_language_code": self.target_language_code,
            "voice_id": self.voice_id,
            "pace_preset": self.pace_preset,
            "source_duration_seconds": round(self.source_duration_seconds, 3),
            "billed_seconds": self.billed_seconds,
            "estimated_credits_inr": self.estimated_credits_inr,
            "latency_ms": round(self.latency_ms, 2),
            "live_poll_count": self.live_poll_count,
            "export_poll_count": self.export_poll_count,
            "dub_audio_size_bytes": len(self.dub_audio_bytes),
            "dub_audio_content_type": self.dub_audio_content_type,
            "dub_srt_text": self.dub_srt_text,
            "human_review_required": self.human_review_required,
            "review_notice": (
                "Human Review Required: Dubbed translation, voice delivery, and new dub SRT "
                "timestamps are generated outputs and require creator review before publishing."
            ),
            "voice_cloning": self.voice_cloning,
            "num_speakers": self.num_speakers,
            "editor_flow": self.editor_flow,
        }


def is_dubbing_enabled(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Default OFF unless BOLOBETTER_DUBBING_ENABLED=true locally."""
    env = os.environ if environ is None else environ
    return str(env.get("BOLOBETTER_DUBBING_ENABLED", "false")).strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _validate_finite_duration(duration_seconds: float) -> float:
    if not isinstance(duration_seconds, (int, float)) or isinstance(duration_seconds, bool):
        raise DubbingValidationError("Audio duration must be a finite number in seconds.")
    val = float(duration_seconds)
    if not math.isfinite(val):
        raise DubbingValidationError("Audio duration must be finite (NaN/Inf rejected).")
    if val < DUBBING_MIN_DURATION_SECONDS or val > DUBBING_MAX_DURATION_SECONDS:
        raise DubbingValidationError(
            f"Initial dubbing test requires audio between {DUBBING_MIN_DURATION_SECONDS:.0f}s "
            f"and {DUBBING_MAX_DURATION_SECONDS:.0f}s (received {val:.2f}s)."
        )
    return val


def estimate_dubbing_credits(
    duration_seconds: float,
    num_target_languages: int = 1,
) -> Dict[str, Any]:
    """Estimate Content Studio Dubbing credits at ₹40/min (editor_flow=false, per whole second)."""
    val = _validate_finite_duration(duration_seconds)
    if num_target_languages != 1:
        raise DubbingValidationError("Initial Content Studio dubbing test is capped to 1 target language.")
    billed_seconds = max(1, int(math.ceil(val)))
    estimated = round((billed_seconds / 60.0) * DUBBING_RATE_INR_PER_MIN * num_target_languages, 2)
    return {
        "duration_seconds": round(val, 3),
        "billed_seconds": billed_seconds,
        "num_target_languages": num_target_languages,
        "rate_per_minute_inr": DUBBING_RATE_INR_PER_MIN,
        "estimated_credits_inr": estimated,
        "editor_flow": False,
        "voice_cloning": False,
        "num_speakers": 1,
        "note": (
            f"Estimated ₹{estimated:.2f} ({billed_seconds}s billed at ₹{DUBBING_RATE_INR_PER_MIN:.0f}/min, "
            "editor_flow=false, voice_cloning=false, 1 speaker). Actual deduction depends on your Sarvam plan/free allowance."
        ),
    }


def sanitize_dubbing_error(
    message: str,
    *,
    job_id: Optional[str] = None,
    urls: Sequence[str] = (),
) -> str:
    """Redact API keys, signed URLs, and job IDs from any dubbing error message."""
    cleaned = redact_sensitive_text(message or "Dubbing request failed.")
    if job_id:
        cleaned = cleaned.replace(job_id, "[dub-job]")
    for u in urls:
        if u:
            cleaned = cleaned.replace(u, "[signed-url]")
    cleaned = re.sub(r"https?://\S+", "[signed-url]", cleaned)
    return cleaned


def _validate_https_url(url: Optional[str], label: str) -> str:
    if not url or not isinstance(url, str):
        raise DubbingUpstreamError(f"Sarvam Dubbing response did not include a valid {label}.")
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise DubbingUpstreamError(f"Refused non-HTTPS {label} from upstream.")
    return url.strip()


def _default_download_bytes(url: str, timeout_seconds: float = 30.0) -> Tuple[bytes, str]:
    validated = _validate_https_url(url, "download_url")
    req = urllib.request.Request(validated, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:  # noqa: S310
        content_type = str(resp.headers.get("Content-Type") or "application/octet-stream")
        chunks = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > DUBBING_MAX_DOWNLOAD_BYTES:
                raise DubbingUpstreamError("Downloaded dub export exceeded 15 MiB limit.")
            chunks.append(chunk)
        return b"".join(chunks), content_type


def validate_dubbing_request(
    *,
    duration_seconds: float,
    source_language_code: str,
    target_language_code: str,
    voice_id: str,
    pace_preset: str,
    audio_permission_confirmed: bool,
    consent_confirmed: bool,
) -> Tuple[str, str, str, str, float]:
    """Validate all local bounds, permissions, and consent before any Sarvam Dubbing API call."""
    if not audio_permission_confirmed:
        raise DubbingValidationError(
            "Audio ownership/permission confirmation is required before dubbing."
        )
    if not consent_confirmed:
        raise DubbingValidationError(
            "Explicit credit/upload consent is required before starting a dubbing job."
        )
    val = _validate_finite_duration(duration_seconds)

    src = (source_language_code or "").strip()
    tgt = (target_language_code or "").strip()
    voice = (voice_id or "").strip().lower()
    pace = (pace_preset or "normal").strip().lower()

    if src not in DUBBING_SOURCE_LANGUAGES:
        raise DubbingValidationError(f"Unsupported dubbing source language: {src!r}")
    if tgt not in DUBBING_TARGET_LANGUAGES:
        raise DubbingValidationError(f"Unsupported dubbing target language: {tgt!r}")
    if src != "auto" and src == tgt:
        raise DubbingValidationError("Source and target languages must differ.")
    if voice not in DUBBING_PRESET_VOICE_IDS:
        raise DubbingValidationError(
            f"Unsupported preset voice_id {voice!r}. Choose one of the 15 documented preset voices."
        )
    if pace not in DUBBING_PACE_PRESETS:
        raise DubbingValidationError(f"Unsupported pace_preset {pace!r}.")
    return src, tgt, voice, pace, val


def get_dubbing_catalog() -> Dict[str, Any]:
    """Return non-secret supported languages, 15 preset voices, limits, and rate metadata."""
    return {
        "enabled": is_dubbing_enabled(),
        "min_duration_seconds": DUBBING_MIN_DURATION_SECONDS,
        "max_duration_seconds": DUBBING_MAX_DURATION_SECONDS,
        "rate_per_minute_inr": DUBBING_RATE_INR_PER_MIN,
        "voice_cloning": False,
        "num_speakers": 1,
        "editor_flow": False,
        "source_languages": [{"code": k, "label": v} for k, v in DUBBING_SOURCE_LANGUAGES.items()],
        "target_languages": [{"code": k, "label": v} for k, v in DUBBING_TARGET_LANGUAGES.items()],
        "preset_voices": [{"id": vid, "label": label} for vid, label in DUBBING_PRESET_VOICES],
        "pace_presets": list(DUBBING_PACE_PRESETS),
    }


def create_and_start_dubbing_job(
    *,
    audio_bytes: bytes,
    content_type: str,
    duration_seconds: float,
    source_language_code: str,
    target_language_code: str,
    voice_id: str,
    pace_preset: str = "normal",
    audio_permission_confirmed: bool = False,
    consent_confirmed: bool = False,
    client: SarvamAI,
    on_job_created: Optional[Callable[[DubbingJobHandle], None]] = None,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> DubbingJobHandle:
    """Execute create -> signed upload (explicit timeout) -> start with max_retries=0."""
    import io

    src, tgt, voice, pace, val = validate_dubbing_request(
        duration_seconds=duration_seconds,
        source_language_code=source_language_code,
        target_language_code=target_language_code,
        voice_id=voice_id,
        pace_preset=pace_preset,
        audio_permission_confirmed=audio_permission_confirmed,
        consent_confirmed=consent_confirmed,
    )
    est = estimate_dubbing_credits(val, num_target_languages=1)
    req_opts = {"max_retries": 0, "timeout_in_seconds": DEFAULT_REQUEST_TIMEOUT_SECONDS}

    t0 = monotonic_fn()
    job_id: Optional[str] = None
    seen_urls: list[str] = []

    try:
        created = client.dubbing.create(
            source_language_code=src,
            target_language_codes=[tgt],
            export_options=["audio", "srt"],
            voice_cloning=False,
            voice_id=voice,
            pace_preset=pace,
            num_speakers=1,
            editor_flow=False,
            job_name="bolobetter-local-dub",
            request_options=req_opts,
        )
        data = getattr(created, "data", None)
        job_id = str(getattr(data, "job_id", "") or "").strip()
        if not job_id:
            raise DubbingUpstreamError("Sarvam Dubbing create did not return a job_id.")

        handle = DubbingJobHandle(
            job_id=job_id,
            source_language_code=src,
            target_language_code=tgt,
            voice_id=voice,
            pace_preset=pace,
            source_duration_seconds=val,
            billed_seconds=int(est["billed_seconds"]),
            estimated_credits_inr=float(est["estimated_credits_inr"]),
            started_monotonic=t0,
        )
        if on_job_created is not None:
            on_job_created(handle)

        upload_url = _validate_https_url(getattr(data, "upload_url", None), "upload_url")
        seen_urls.append(upload_url)

        upload_resp = client.dubbing.upload(
            upload_url,
            io.BytesIO(audio_bytes),
            content_type=content_type,
            timeout=DUBBING_UPLOAD_TIMEOUT_SECONDS,
        )
        status_code = getattr(upload_resp, "status_code", 200)
        if isinstance(status_code, int) and status_code >= 400:
            raise DubbingUpstreamError(f"Signed upload failed with HTTP {status_code}.")

        client.dubbing.start(job_id=job_id, request_options=req_opts)
        return handle
    except (DubbingValidationError, DubbingTimeoutError):
        raise
    except DubbingUpstreamError as exc:
        raise DubbingUpstreamError(sanitize_dubbing_error(str(exc), job_id=job_id, urls=seen_urls)) from exc
    except Exception as exc:
        raise DubbingUpstreamError(
            sanitize_dubbing_error(f"{type(exc).__name__}: {exc}", job_id=job_id, urls=seen_urls)
        ) from exc


def poll_dubbing_job_to_completion(
    *,
    handle: DubbingJobHandle,
    client: SarvamAI,
    max_live_polls: int = DEFAULT_MAX_LIVE_POLLS,
    max_export_polls: int = DEFAULT_MAX_EXPORT_POLLS,
    poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
    overall_deadline_seconds: float = DEFAULT_OVERALL_DEADLINE_SECONDS,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
    downloader_fn: Optional[Callable[[str], Tuple[bytes, str]]] = None,
) -> DubbingResult:
    """Poll live-status, then separately poll export-status until both audio and SRT complete."""
    req_opts = {"max_retries": 0, "timeout_in_seconds": DEFAULT_REQUEST_TIMEOUT_SECONDS}
    download = downloader_fn or _default_download_bytes
    seen_urls: list[str] = []
    tgt = handle.target_language_code
    deadline = handle.started_monotonic + overall_deadline_seconds

    def _check_deadline(phase: str) -> None:
        if monotonic_fn() > deadline:
            raise DubbingTimeoutError(
                f"Dubbing job exceeded overall deadline ({overall_deadline_seconds:.0f}s) during {phase}."
            )

    try:
        # Phase A: poll live-status until job reaches completed
        live_polls = 0
        live_completed = False
        while live_polls < max_live_polls:
            _check_deadline("live-status polling")
            live_polls += 1
            live = client.dubbing.get_live_status(job_id=handle.job_id, request_options=req_opts)
            live_data = getattr(live, "data", None)
            live_status = str(getattr(live_data, "status", "") or "").strip().lower()
            if live_status == "completed":
                live_completed = True
                break
            if live_status in {"failed", "partial_failure", "deleted"}:
                err_msg = getattr(live_data, "error_message", None) or f"Dubbing job ended with status {live_status}."
                raise DubbingUpstreamError(str(err_msg))
            if live_polls < max_live_polls and poll_interval_seconds > 0:
                _check_deadline("live-status backoff")
                sleep_fn(poll_interval_seconds)

        if not live_completed:
            raise DubbingTimeoutError(
                f"Dubbing job did not complete within {max_live_polls} live-status checks."
            )

        # Phase B: separately poll export-status until BOTH audio and SRT exports are completed
        export_polls = 0
        audio_item = None
        srt_item = None
        while export_polls < max_export_polls:
            _check_deadline("export-status polling")
            export_polls += 1
            export_resp = client.dubbing.get_export_status(job_id=handle.job_id, request_options=req_opts)
            export_data = getattr(export_resp, "data", None)
            exports = list(getattr(export_data, "exports", None) or [])

            target_exports = [
                item for item in exports if str(getattr(item, "target_language", "")) == tgt
            ]
            for item in target_exports:
                if str(getattr(item, "status", "")).lower() == "failed":
                    etype = str(getattr(item, "export_type", "export"))
                    raise DubbingUpstreamError(f"Dubbing {etype} export failed.")

            audio_item = next(
                (
                    item
                    for item in target_exports
                    if str(getattr(item, "export_type", "")).lower() in {"audio", "mp3"}
                    and str(getattr(item, "status", "")).lower() == "completed"
                ),
                None,
            )
            srt_item = next(
                (
                    item
                    for item in target_exports
                    if str(getattr(item, "export_type", "")).lower() == "srt"
                    and str(getattr(item, "status", "")).lower() == "completed"
                ),
                None,
            )
            if audio_item is not None and srt_item is not None:
                break
            if export_polls < max_export_polls and poll_interval_seconds > 0:
                _check_deadline("export-status backoff")
                sleep_fn(poll_interval_seconds)

        if audio_item is None or srt_item is None:
            raise DubbingTimeoutError(
                f"Dubbing exports (audio + SRT) were not ready within {max_export_polls} export-status checks."
            )

        audio_dl = _validate_https_url(getattr(audio_item, "download_url", None), "audio download_url")
        srt_dl = _validate_https_url(getattr(srt_item, "download_url", None), "srt download_url")
        seen_urls.extend([audio_dl, srt_dl])

        dub_audio_bytes, dub_audio_ct = download(audio_dl)
        dub_srt_bytes, _ = download(srt_dl)
        dub_srt_text = dub_srt_bytes.decode("utf-8", errors="replace").strip()
        if not dub_audio_bytes or not dub_srt_text:
            raise DubbingUpstreamError("Downloaded dub audio or SRT export was empty.")

        latency_ms = (monotonic_fn() - handle.started_monotonic) * 1000.0
        return DubbingResult(
            source_language_code=handle.source_language_code,
            target_language_code=handle.target_language_code,
            voice_id=handle.voice_id,
            pace_preset=handle.pace_preset,
            source_duration_seconds=handle.source_duration_seconds,
            billed_seconds=handle.billed_seconds,
            estimated_credits_inr=handle.estimated_credits_inr,
            latency_ms=latency_ms,
            live_poll_count=live_polls,
            export_poll_count=export_polls,
            dub_audio_bytes=dub_audio_bytes,
            dub_audio_content_type=dub_audio_ct if dub_audio_ct.startswith("audio/") else "audio/wav",
            dub_srt_text=dub_srt_text,
        )
    except (DubbingValidationError, DubbingTimeoutError):
        raise
    except DubbingUpstreamError as exc:
        raise DubbingUpstreamError(sanitize_dubbing_error(str(exc), job_id=handle.job_id, urls=seen_urls)) from exc
    except Exception as exc:
        raise DubbingUpstreamError(
            sanitize_dubbing_error(f"{type(exc).__name__}: {exc}", job_id=handle.job_id, urls=seen_urls)
        ) from exc


def run_dubbing_job(
    *,
    audio_bytes: bytes,
    content_type: str,
    duration_seconds: float,
    source_language_code: str,
    target_language_code: str,
    voice_id: str,
    pace_preset: str = "normal",
    audio_permission_confirmed: bool = False,
    consent_confirmed: bool = False,
    client: SarvamAI,
    max_polls: int = DEFAULT_MAX_LIVE_POLLS,
    max_export_polls: int = DEFAULT_MAX_EXPORT_POLLS,
    poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
    overall_deadline_seconds: float = DEFAULT_OVERALL_DEADLINE_SECONDS,
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
    downloader_fn: Optional[Callable[[str], Tuple[bytes, str]]] = None,
) -> DubbingResult:
    """Synchronous convenience wrapper: create -> signed upload -> start -> bounded live + export polling."""
    handle = create_and_start_dubbing_job(
        audio_bytes=audio_bytes,
        content_type=content_type,
        duration_seconds=duration_seconds,
        source_language_code=source_language_code,
        target_language_code=target_language_code,
        voice_id=voice_id,
        pace_preset=pace_preset,
        audio_permission_confirmed=audio_permission_confirmed,
        consent_confirmed=consent_confirmed,
        client=client,
        monotonic_fn=monotonic_fn,
    )
    return poll_dubbing_job_to_completion(
        handle=handle,
        client=client,
        max_live_polls=max_polls,
        max_export_polls=max_export_polls,
        poll_interval_seconds=poll_interval_seconds,
        overall_deadline_seconds=overall_deadline_seconds,
        sleep_fn=sleep_fn,
        monotonic_fn=monotonic_fn,
        downloader_fn=downloader_fn,
    )


class GlobalDubbingCoordinator:
    """Enforces at most ONE authorized dubbing job across all sessions, with status-only recovery."""

    def __init__(
        self,
        *,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        max_live_polls: int = DEFAULT_MAX_LIVE_POLLS,
        max_export_polls: int = DEFAULT_MAX_EXPORT_POLLS,
        overall_deadline_seconds: float = DEFAULT_OVERALL_DEADLINE_SECONDS,
    ) -> None:
        self._lock = threading.Lock()
        self._reserved = False
        self._status: str = "idle"
        self._handle: Optional[DubbingJobHandle] = None
        self._result: Optional[DubbingResult] = None
        self._error: Optional[str] = None
        self._poll_interval_seconds = poll_interval_seconds
        self._max_live_polls = max_live_polls
        self._max_export_polls = max_export_polls
        self._overall_deadline_seconds = overall_deadline_seconds

    def try_reserve(self) -> bool:
        """Atomically claim the single global dubbing slot; never allows a second job."""
        with self._lock:
            if self._reserved:
                return False
            self._reserved = True
            self._status = "starting"
            self._error = None
            return True

    def release_on_local_validation_error(self) -> None:
        """Only release reservation if validation failed BEFORE any upstream create() call."""
        with self._lock:
            if self._handle is None and self._status == "starting":
                self._reserved = False
                self._status = "idle"
                self._error = None

    def set_handle(self, handle: DubbingJobHandle) -> None:
        with self._lock:
            self._handle = handle
            self._status = "in_progress"

    def mark_completed(self, result: DubbingResult) -> None:
        with self._lock:
            self._result = result
            self._status = "completed"
            self._error = None

    def mark_failed(self, status: str, error: str) -> None:
        with self._lock:
            # Keep self._reserved = True and self._handle intact so no second job can ever start!
            self._status = status
            self._error = sanitize_dubbing_error(
                error,
                job_id=self._handle.job_id if self._handle else None,
            )

    def get_handle(self) -> Optional[DubbingJobHandle]:
        with self._lock:
            return self._handle

    def get_completed_result(self) -> Optional[DubbingResult]:
        with self._lock:
            return self._result

    def start_background_poll(self, client: SarvamAI) -> None:
        handle = self.get_handle()
        if handle is None:
            return

        def _worker() -> None:
            try:
                res = poll_dubbing_job_to_completion(
                    handle=handle,
                    client=client,
                    max_live_polls=self._max_live_polls,
                    max_export_polls=self._max_export_polls,
                    poll_interval_seconds=self._poll_interval_seconds,
                    overall_deadline_seconds=self._overall_deadline_seconds,
                )
                self.mark_completed(res)
            except DubbingTimeoutError as exc:
                self.mark_failed("timed_out", str(exc))
            except Exception as exc:
                self.mark_failed("failed", str(exc))

        t = threading.Thread(target=_worker, daemon=True)
        t.start()

    def recover_status_only(self, client: SarvamAI) -> Dict[str, Any]:
        """Status-only recovery using preserved private job_id (never calls create/upload/start)."""
        with self._lock:
            if self._result is not None:
                return self._result.to_public_dict()
            handle = self._handle
            cur_status = self._status
        if handle is None:
            raise DubbingValidationError("No dubbing job exists to recover.")
        if cur_status not in {"in_progress", "timed_out", "failed"}:
            return self.to_public_status_dict()

        # Perform a single bounded status-only recovery check (1 live poll + up to 2 export polls)
        recovery_handle = DubbingJobHandle(
            job_id=handle.job_id,
            source_language_code=handle.source_language_code,
            target_language_code=handle.target_language_code,
            voice_id=handle.voice_id,
            pace_preset=handle.pace_preset,
            source_duration_seconds=handle.source_duration_seconds,
            billed_seconds=handle.billed_seconds,
            estimated_credits_inr=handle.estimated_credits_inr,
            started_monotonic=time.monotonic(),
        )
        try:
            res = poll_dubbing_job_to_completion(
                handle=recovery_handle,
                client=client,
                max_live_polls=1,
                max_export_polls=2,
                poll_interval_seconds=0.0,
                overall_deadline_seconds=60.0,
            )
            self.mark_completed(res)
        except DubbingTimeoutError as exc:
            self.mark_failed("timed_out", str(exc))
        except Exception as exc:
            self.mark_failed("failed", str(exc))
        return self.to_public_status_dict()

    def to_public_status_dict(self) -> Dict[str, Any]:
        with self._lock:
            if self._result is not None:
                return self._result.to_public_dict()
            if not self._reserved:
                return {"started": False, "completed": False, "status": "idle"}
            return {
                "started": True,
                "completed": False,
                "status": self._status,
                "recoverable": self._handle is not None,
                "source_language_code": self._handle.source_language_code if self._handle else None,
                "target_language_code": self._handle.target_language_code if self._handle else None,
                "voice_id": self._handle.voice_id if self._handle else None,
                "estimated_credits_inr": self._handle.estimated_credits_inr if self._handle else None,
                "error": self._error,
            }

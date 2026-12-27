"""FastAPI web application for BoloBetter AI Phases 1, 2, 3, and 4 (Multilingual Caption Studio)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import pydantic
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from .audio import AudioValidationError, MAX_AUDIO_BYTES, MAX_AUDIO_SECONDS, validate_audio_bytes
from .meaning_check import assess_alignment_meaning
from .prism_decisions import evaluate_alignment_with_prism, is_prism_enabled
from .token_factory import (
    TokenFactoryValidationError,
    is_token_factory_enabled,
    request_second_opinion,
    resolve_token_factory_model,
)
from .caption_studio import (
    LANGUAGE_REGISTRY,
    MAYURA_MAX_CHARS,
    MAYURA_MODEL,
    SARVAM_TRANSLATE_MAX_CHARS,
    SARVAM_TRANSLATE_MODEL,
    TRANSLATE_MODES,
    TRANSLATE_NUMERALS_FORMATS,
    TRANSLATE_OUTPUT_SCRIPTS,
    TRANSLATE_UNITS,
    CaptionBatchLineMismatchError,
    CaptionTranslationValidationError,
    apply_translated_cue_edits,
    translate_approved_cues,
    validate_translation_options,
)
from .demo import load_meghalaya_recorded_demo
from .dictate import (
    DICTATE_LANGUAGE_CODES,
    DICTATE_MODES,
    DICTATE_RATE_INR_PER_MIN,
    DICTATE_STYLE_PRESETS,
    DictateError,
    DictateValidationError,
    draft_script_from_voice,
)
from .doc_ai import (
    DOC_AI_PARSE_MODEL,
    MAX_LOCAL_PDF_PAGES,
    MAX_PDF_BYTES,
    DocAiImportError,
    PdfValidationError,
    parse_pdf_script,
    validate_pdf_bytes,
)
from .dubbing import (
    DubbingTimeoutError,
    DubbingUpstreamError,
    DubbingValidationError,
    GlobalDubbingCoordinator,
    create_and_start_dubbing_job,
    estimate_dubbing_credits,
    get_dubbing_catalog,
    is_dubbing_enabled,
    sanitize_dubbing_error,
    validate_dubbing_request,
)
from .errors import format_safe_sarvam_error, redact_sensitive_text
from .managed_agent import (
    ManagedAgentUpstreamError,
    ManagedAgentValidationError,
    build_public_safe_review_summary,
    is_managed_agent_enabled,
    managed_agent_status,
    run_managed_release_assistant,
)
from .review import (
    ModelReviewValidationError,
    SARVAM_105B_MODEL,
    review_mismatches,
)
from .sarvam_client import (
    PUBLIC_TTS_DISPLAY_LABEL,
    create_sarvam_client,
    get_sarvam_api_key,
    get_sarvam_tts_default_speaker,
    get_sarvam_tts_model,
    is_sarvam_tts_configured,
)
from .session import SESSION_COOKIE_NAME, DecisionStatus, SessionData, SessionStore
from .srt import export_corrected_srt
from .stt import (
    SAARAS_V4_MODEL,
    SUPPORTED_LANGUAGE_CODES,
    SUPPORTED_WORD_TIMESTAMP_MODES,
    analyze_narration,
)
from .voice_agent import (
    VoiceAgentCoordinator,
    VoiceAgentQuotaError,
    VoiceAgentUnavailableError,
    VoiceAgentValidationError,
    is_voice_agent_enabled,
)
from .voice_lab import (
    BlindChallengeState,
    BlindDuplicateVoteError,
    BlindVoteRequest,
    SUPPORTED_TTS_CODECS,
    SUPPORTED_TTS_LANGUAGES,
    SUPPORTED_TTS_SAMPLE_RATES,
    TTS_MAX_CHARS_PER_REQUEST,
    HumanTrackRating,
    TtsValidationError,
    VoiceLabRatings,
    build_blind_aggregate_report,
    build_voice_lab_payload,
    compute_blind_pair_signature,
    record_blind_vote,
    serialize_blind_challenge,
    start_blind_challenge,
    synthesize_tts,
    timestamp_now_iso,
    validate_tts_params,
    verify_tts_audio_transcript,
)
from .voice_lab_suite import CURATED_TTS_SPEAKERS, VOICE_LAB_TEST_SUITE

STATIC_DIR = Path(__file__).resolve().parent / "static"


class DecisionUpdateRequest(pydantic.BaseModel):
    """Creator accept/reject decision update for one mismatch."""

    issue_index: int
    decision: DecisionStatus


class VoiceLabTtsRequest(pydantic.BaseModel):
    """Validated TTS synthesis request for Phase 3 Voice Quality Lab."""

    model_config = pydantic.ConfigDict(extra="forbid")

    script_text: str
    language_code: str = "hi-IN"
    speaker: Optional[str] = None
    pace: float = 1.0
    pitch: float = 0.0
    loudness: float = 1.0
    speech_sample_rate: int = 22050
    output_audio_codec: str = "wav"
    dict_id: Optional[str] = None


class VoiceLabVerifyRequest(pydantic.BaseModel):
    """Optional parameters when transcribing TTS audio back through Saaras v4."""

    model_config = pydantic.ConfigDict(extra="forbid")

    intended_script: Optional[str] = None
    mode: str = "transcribe"


class VoiceLabRatingsRequest(pydantic.BaseModel):
    """Human listening ratings and mismatch diagnosis payload (never fabricated)."""

    model_config = pydantic.ConfigDict(extra="forbid")

    track_a_narration: HumanTrackRating = pydantic.Field(default_factory=HumanTrackRating)
    track_b_tts: HumanTrackRating = pydantic.Field(default_factory=HumanTrackRating)
    preferred_output: Optional[str] = None
    mismatch_diagnosis: Optional[str] = None
    pronunciation_notes: str = ""


class CaptionTranslateRequest(pydantic.BaseModel):
    """Validated Phase 4 caption translation request."""

    model_config = pydantic.ConfigDict(extra="forbid")

    target_language_code: str
    source_language_code: str = "hi-IN"
    model: str = "auto"
    mode: str = "formal"
    output_script: Optional[str] = None
    numerals_format: str = "international"
    speaker_gender: Optional[str] = None
    translation_unit: str = "cue"
    allow_unapproved: bool = False
    allow_per_cue_fallback: bool = False


class CaptionCueEditItem(pydantic.BaseModel):
    """Single manually edited translated caption cue."""

    model_config = pydantic.ConfigDict(extra="forbid")

    index: int
    translated_text: str


class CaptionCueEditsRequest(pydantic.BaseModel):
    """Manual edits to translated captions preserving original timestamps."""

    model_config = pydantic.ConfigDict(extra="forbid")

    edits: List[CaptionCueEditItem]


def _set_session_cookie(response: Response, session_id: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        httponly=True,
        samesite="lax",
        path="/",
    )


def _require_session_analysis(request: Request, store: SessionStore) -> SessionData:
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    record = store.get(session_id)
    if record is None or record.analysis is None:
        raise HTTPException(status_code=404, detail="No analysis found for this session.")
    return record


def _require_voice_lab_session(request: Request, store: SessionStore) -> SessionData:
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    record = store.get(session_id)
    if record is None or (
        record.analysis is None
        and record.voice_lab_tts is None
        and record.voice_lab_ratings.rated_at_iso is None
    ):
        raise HTTPException(status_code=404, detail="No Voice Quality Lab state found for this session.")
    return record


def _build_ranged_audio_response(request: Request, data: bytes, media_type: str) -> Response:
    """Serve session-owned audio bytes with full HTTP Range (206) support for browser seeking."""
    total = len(data)
    range_header = request.headers.get("range")
    base_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "no-store",
    }

    if not range_header:
        return Response(
            content=data,
            media_type=media_type,
            headers={**base_headers, "Content-Length": str(total)},
        )

    if not range_header.startswith("bytes="):
        raise HTTPException(
            status_code=416,
            detail="Invalid Range unit.",
            headers={"Content-Range": f"bytes */{total}"},
        )

    byte_spec = range_header[6:].split(",", 1)[0].strip()
    if "-" not in byte_spec:
        raise HTTPException(
            status_code=416,
            detail="Malformed Range header.",
            headers={"Content-Range": f"bytes */{total}"},
        )

    start_str, end_str = byte_spec.split("-", 1)
    try:
        if start_str == "":
            suffix_len = int(end_str)
            if suffix_len <= 0:
                raise ValueError
            start = max(0, total - suffix_len)
            end = total - 1
        else:
            start = int(start_str)
            end = int(end_str) if end_str else total - 1
    except ValueError as exc:
        raise HTTPException(
            status_code=416,
            detail="Malformed byte range.",
            headers={"Content-Range": f"bytes */{total}"},
        ) from exc

    if start < 0 or end < start or start >= total:
        raise HTTPException(
            status_code=416,
            detail="Requested range not satisfiable.",
            headers={"Content-Range": f"bytes */{total}"},
        )

    end = min(end, total - 1)
    chunk = data[start : end + 1]
    return Response(
        content=chunk,
        status_code=206,
        media_type=media_type,
        headers={
            **base_headers,
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Content-Length": str(len(chunk)),
        },
    )


def _build_voice_lab_state_for_session(record: SessionData) -> Dict[str, object]:
    return build_voice_lab_payload(
        narration_analysis=record.analysis,
        has_narration_audio=record.audio_bytes is not None,
        tts_result=record.voice_lab_tts,
        tts_analysis=record.voice_lab_tts_analysis,
        tts_verify_latency_ms=record.voice_lab_verify_latency_ms,
        ratings=record.voice_lab_ratings,
    )


def _build_approval_summary(record: SessionData) -> Dict[str, object]:
    assert record.analysis is not None
    total_issues = len(record.analysis.alignment.potential_issues)
    if total_issues == 0:
        return {
            "total_issues": 0,
            "accepted_count": 0,
            "rejected_count": 0,
            "pending_count": 0,
            "ready_for_translation": True,
            "status_note": "No mismatches detected; observed SRT is ready for multilingual translation.",
        }
    accepted = sum(1 for i in range(total_issues) if record.decisions.get(i) in ("accepted", "script"))
    rejected = sum(1 for i in range(total_issues) if record.decisions.get(i) == "rejected")
    pending = total_issues - accepted - rejected
    if pending > 0:
        return {
            "total_issues": total_issues,
            "accepted_count": accepted,
            "rejected_count": rejected,
            "pending_count": pending,
            "ready_for_translation": False,
            "status_note": f"{pending} pending. Review each difference before translating.",
        }
    return {
        "total_issues": total_issues,
        "accepted_count": accepted,
        "rejected_count": rejected,
        "pending_count": 0,
        "ready_for_translation": True,
        "status_note": f"Subtitles reviewed ({accepted} edited, {rejected} kept).",
    }


def _build_caption_studio_payload(record: SessionData) -> Dict[str, object]:
    return {
        "approval": _build_approval_summary(record),
        "translation": record.caption_studio.to_dict() if record.caption_studio is not None else None,
    }


def _caption_result(record: SessionData) -> Dict[str, object]:
    """Use the same reviewed text for preview, session restore and translation."""
    assert record.analysis is not None
    result = export_corrected_srt(
        record.analysis.observed_words,
        potential_issues=record.analysis.alignment.potential_issues,
        reviews=record.reviews or [],
        decisions=record.decisions,
    )
    return {
        "srt_text": result.srt_text,
        "applied_count": result.applied_count,
        "skipped_untimed_issues": result.skipped_untimed_issues,
    }


def _build_session_state_payload(record: SessionData) -> Dict[str, object]:
    assert record.analysis is not None
    review_payload = None
    if record.reviews is not None:
        review_payload = {
            "model": record.review_model or SARVAM_105B_MODEL,
            "request_id": record.review_request_id,
            "reviews": [r.to_dict() for r in record.reviews],
            "skipped_reason": record.review_skipped_reason,
        }

    analysis_payload = record.analysis.to_dict()
    resolved_meaning = (
        record.meaning_assessment
        if record.meaning_assessment is not None
        else analysis_payload.get("meaning_assessment") or assess_alignment_meaning(record.analysis.alignment)
    )
    analysis_payload["meaning_assessment"] = resolved_meaning

    return {
        "is_recorded_demo": record.is_recorded_demo,
        "demo_label": record.demo_label,
        "analysis": analysis_payload,
        "meaning_assessment": resolved_meaning,
        "second_opinions": {str(k): v for k, v in record.second_opinions.items()},
        "token_factory_enabled": is_token_factory_enabled(),
        "review": review_payload,
        "decisions": {str(k): v for k, v in record.decisions.items()},
        "corrected_srt": _caption_result(record),
        "voice_lab": _build_voice_lab_state_for_session(record),
        "blind_challenge": serialize_blind_challenge(record.blind_challenge),
        "caption_studio": _build_caption_studio_payload(record),
        "managed_agent_enabled": is_managed_agent_enabled(),
        "voice_agent_enabled": is_voice_agent_enabled(),
        "dubbing_enabled": is_dubbing_enabled(),
        "dubbing": record.dubbing_result.to_public_dict() if record.dubbing_result is not None else None,
    }


def create_app(
    *,
    client_factory: Optional[Callable[[], SarvamAI]] = None,
    session_store: Optional[SessionStore] = None,
    tts_model_provider: Optional[Callable[[], str]] = None,
    voice_agent_coordinator: Optional[VoiceAgentCoordinator] = None,
    dubbing_coordinator: Optional[GlobalDubbingCoordinator] = None,
) -> FastAPI:
    """Create the Phase 1-4 FastAPI app with strict session isolation."""
    app = FastAPI(title="BoloBetter AI", version="0.4.0")
    factory = client_factory if client_factory is not None else create_sarvam_client
    store = session_store if session_store is not None else SessionStore()
    dub_coord = dubbing_coordinator if dubbing_coordinator is not None else GlobalDubbingCoordinator()
    tts_model_fn = tts_model_provider if tts_model_provider is not None else get_sarvam_tts_model
    va_coord = voice_agent_coordinator if voice_agent_coordinator is not None else VoiceAgentCoordinator()

    @app.middleware("http")
    async def local_browser_guard(request: Request, call_next):
        # Protect the loopback app from cross-origin form submissions. This is
        # not authentication and the app must never be opened to the network.
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if (origin and origin != str(request.base_url).rstrip("/")) or (
                request.headers.get("sec-fetch-site") == "cross-site"
            ):
                return JSONResponse({"detail": "Use the local app to submit requests."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    async def health() -> JSONResponse:
        api_key_configured = False
        if client_factory is not None:
            api_key_configured = True
        else:
            try:
                get_sarvam_api_key()
                api_key_configured = True
            except RuntimeError:
                api_key_configured = False

        if tts_model_provider is not None:
            try:
                tts_configured = bool(tts_model_provider().strip())
            except RuntimeError:
                tts_configured = False
        else:
            tts_configured = is_sarvam_tts_configured()

        return JSONResponse(
            {
                "status": "ok",
                "model": SAARAS_V4_MODEL,
                "review_model": SARVAM_105B_MODEL,
                "max_audio_seconds": MAX_AUDIO_SECONDS,
                "supported_modes": list(SUPPORTED_WORD_TIMESTAMP_MODES),
                "supported_languages": list(SUPPORTED_LANGUAGE_CODES),
                "api_key_configured": api_key_configured,
                "doc_ai_model": DOC_AI_PARSE_MODEL,
                "max_pdf_bytes": MAX_PDF_BYTES,
                "max_pdf_pages": MAX_LOCAL_PDF_PAGES,
                "dictate_supported_languages": list(DICTATE_LANGUAGE_CODES),
                "dictate_supported_modes": list(DICTATE_MODES),
                "dictate_style_presets": list(DICTATE_STYLE_PRESETS),
                "dictate_rate_inr_per_min": DICTATE_RATE_INR_PER_MIN,
                "tts_model_configured": tts_configured,
                "tts_model_label": PUBLIC_TTS_DISPLAY_LABEL,
                "tts_max_chars_per_request": TTS_MAX_CHARS_PER_REQUEST,
                "tts_default_speaker": get_sarvam_tts_default_speaker(),
            }
        )

    @app.post("/api/analyze")
    async def analyze(
        request: Request,
        intended_script: str = Form(...),
        audio_file: UploadFile = File(...),
        mode: str = Form("transcribe"),
        language_code: str = Form("hi-IN"),
    ) -> JSONResponse:
        if not intended_script.strip():
            raise HTTPException(status_code=400, detail="Intended script cannot be empty.")

        if len(intended_script) > 3000:
            raise HTTPException(status_code=400, detail="Script exceeds the 3,000 character limit.")

        # Bound the in-memory copy. Multipart parsing still happens upstream.
        raw_bytes = await audio_file.read(MAX_AUDIO_BYTES + 1)
        try:
            validated_audio = validate_audio_bytes(
                raw_bytes,
                audio_file.filename or "audio.wav",
                audio_file.content_type,
            )
        except AudioValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            client = factory()
            analysis = analyze_narration(
                intended_script=intended_script,
                audio=validated_audio,
                mode=mode,
                language_code=language_code,
                client=client,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=redact_sensitive_text(str(exc))) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to complete transcription: {type(exc).__name__}",
            ) from exc

        record = store.save_analysis(
            request.cookies.get(SESSION_COOKIE_NAME),
            analysis=analysis,
            audio_bytes=validated_audio.data,
            audio_content_type=validated_audio.content_type,
        )
        response = JSONResponse(analysis.to_dict(), headers={"Cache-Control": "no-store"})
        _set_session_cookie(response, record.session_id)
        return response

    @app.post("/api/script/import-pdf")
    async def import_pdf_script(
        pdf_file: UploadFile = File(...),
        language_code: str = Form("hi-IN"),
    ) -> JSONResponse:
        raw_bytes = await pdf_file.read(MAX_PDF_BYTES + 1)
        try:
            validated_pdf = validate_pdf_bytes(
                raw_bytes,
                pdf_file.filename or "script.pdf",
                pdf_file.content_type,
            )
            client = factory()
            parsed = parse_pdf_script(
                pdf=validated_pdf,
                language_code=language_code,
                client=client,
            )
        except PdfValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except DocAiImportError as exc:
            raise HTTPException(status_code=502, detail=redact_sensitive_text(str(exc))) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=redact_sensitive_text(str(exc))) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to import PDF script: {type(exc).__name__}",
            ) from exc

        return JSONResponse(parsed.to_dict(), headers={"Cache-Control": "no-store"})

    @app.post("/api/script/dictate")
    async def dictate_script_draft(
        audio_file: UploadFile = File(...),
        language_code: str = Form("hi-IN"),
        mode: str = Form("codemix"),
        preset: str = Form("clean"),
        vocabulary: str = Form(""),
        style_rules: str = Form(""),
    ) -> JSONResponse:
        raw_bytes = await audio_file.read(MAX_AUDIO_BYTES + 1)
        try:
            validated_audio = validate_audio_bytes(
                raw_bytes,
                audio_file.filename or "draft.wav",
                audio_file.content_type,
            )
            client = factory()
            drafted = draft_script_from_voice(
                audio=validated_audio,
                language_code=language_code,
                mode=mode,
                preset=preset,
                vocabulary=vocabulary,
                style_rules=style_rules or None,
                client=client,
            )
        except (AudioValidationError, DictateValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except DictateError as exc:
            raise HTTPException(status_code=502, detail=redact_sensitive_text(str(exc))) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=redact_sensitive_text(str(exc))) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to draft script with Dictate: {type(exc).__name__}",
            ) from exc

        return JSONResponse(drafted.to_dict(), headers={"Cache-Control": "no-store"})

    @app.get("/api/session/state")
    async def session_state(request: Request) -> JSONResponse:
        record = _require_session_analysis(request, store)
        return JSONResponse(
            _build_session_state_payload(record),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/session/audio")
    async def session_audio(request: Request) -> Response:
        record = _require_session_analysis(request, store)
        if record.audio_bytes is None or record.audio_content_type is None:
            raise HTTPException(status_code=404, detail="No audio available in this session.")
        return _build_ranged_audio_response(request, record.audio_bytes, record.audio_content_type)

    @app.post("/api/review")
    async def review(request: Request) -> JSONResponse:
        record = _require_session_analysis(request, store)
        assert record.analysis is not None
        if record.is_recorded_demo:
            raise HTTPException(status_code=409, detail="This sample already has a recorded review.")

        try:
            client = factory()
            result = review_mismatches(
                intended_script=record.analysis.intended_script,
                observed_transcript=record.analysis.observed_transcript,
                alignment=record.analysis.alignment,
                client=client,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=redact_sensitive_text(str(exc))) from exc
        except ModelReviewValidationError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to complete Sarvam 105B review: {type(exc).__name__}",
            ) from exc

        updated = store.save_reviews(
            record.session_id,
            reviews=result.reviews,
            model=result.model,
            request_id=result.request_id,
            skipped_reason=result.skipped_reason,
        )
        return JSONResponse(
            {
                "review": result.to_dict(),
                "decisions": {str(k): v for k, v in updated.decisions.items()},
                "corrected_srt": _caption_result(updated),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/meaning-review")
    async def meaning_review(request: Request) -> JSONResponse:
        record = _require_session_analysis(request, store)
        assert record.analysis is not None
        if not is_prism_enabled():
            raise HTTPException(
                status_code=503,
                detail="Sarvam Prism Decisions API is disabled by default (set BOLOBETTER_PRISM_ENABLED=true locally to enable).",
            )
        try:
            client = factory()
            assessed = evaluate_alignment_with_prism(
                intended_script=record.analysis.intended_script,
                observed_transcript=record.analysis.observed_transcript,
                alignment=record.analysis.alignment,
                client=client,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=redact_sensitive_text(str(exc))) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to complete Sarvam Prism decisions review: {type(exc).__name__}",
            ) from exc

        updated = store.save_meaning_assessment(record.session_id, assessed)
        return JSONResponse(
            {
                "meaning_assessment": updated.meaning_assessment,
                "prism_enabled": True,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/second-opinion")
    async def token_factory_second_opinion(
        request: Request,
        payload: dict = Body(...),
    ) -> JSONResponse:
        record = _require_session_analysis(request, store)
        assert record.analysis is not None
        if not is_token_factory_enabled():
            raise HTTPException(
                status_code=503,
                detail="Token Factory Second Opinion is disabled by default (set BOLOBETTER_TOKEN_FACTORY_ENABLED=true locally).",
            )
        issue_index = payload.get("issue_index", 0)
        issues = record.analysis.alignment.potential_issues
        if not isinstance(issue_index, int) or isinstance(issue_index, bool) or not (0 <= issue_index < len(issues)):
            raise HTTPException(status_code=400, detail="Valid issue_index is required.")

        if issue_index in record.second_opinions:
            return JSONResponse(
                {
                    "second_opinion": record.second_opinions[issue_index],
                    "token_factory_enabled": True,
                    "model": resolve_token_factory_model(),
                    "cached": True,
                },
                headers={"Cache-Control": "no-store"},
            )

        try:
            client = factory()
            opinion = request_second_opinion(
                intended_script=record.analysis.intended_script,
                observed_transcript=record.analysis.observed_transcript,
                issue=issues[issue_index],
                issue_index=issue_index,
                client=client,
            )
        except TokenFactoryValidationError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=redact_sensitive_text(str(exc))) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to complete Token Factory second opinion: {type(exc).__name__}",
            ) from exc

        opinion_dict = opinion.to_dict()
        record.second_opinions[issue_index] = opinion_dict
        return JSONResponse(
            {
                "second_opinion": opinion_dict,
                "token_factory_enabled": True,
                "model": resolve_token_factory_model(),
                "cached": False,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/decisions")
    async def update_decision(
        request: Request,
        body: DecisionUpdateRequest,
    ) -> JSONResponse:
        record = _require_session_analysis(request, store)
        assert record.analysis is not None
        if body.decision == "accepted" and not any(
            item.issue_index == body.issue_index and item.can_apply_to_timed_caption
            for item in (record.reviews or [])
        ):
            raise HTTPException(
                status_code=400,
                detail="No timed suggestion is available for this word.",
            )

        try:
            updated = store.set_decision(
                record.session_id,
                issue_index=body.issue_index,
                decision=body.decision,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return JSONResponse(
            {
                "decisions": {str(k): v for k, v in updated.decisions.items()},
                "corrected_srt": _caption_result(updated),
                "caption_studio": _build_caption_studio_payload(updated),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/demo/meghalaya")
    async def load_meghalaya_demo(request: Request) -> JSONResponse:
        bundle = load_meghalaya_recorded_demo()
        record = store.save_recorded_demo(
            request.cookies.get(SESSION_COOKIE_NAME),
            demo_label=bundle.demo_label,
            analysis=bundle.analysis,
            audio_bytes=bundle.audio_bytes,
            audio_content_type=bundle.audio_content_type,
            reviews=bundle.reviews,
            model=bundle.review_model,
            request_id=bundle.review_request_id,
        )
        response = JSONResponse(
            _build_session_state_payload(record),
            headers={"Cache-Control": "no-store"},
        )
        _set_session_cookie(response, record.session_id)
        return response

    @app.get("/api/voice-lab/suite")
    async def voice_lab_suite() -> JSONResponse:
        return JSONResponse(
            {
                "tts_model_label": PUBLIC_TTS_DISPLAY_LABEL,
                "default_speaker": get_sarvam_tts_default_speaker(),
                "speakers": CURATED_TTS_SPEAKERS,
                "cases": [c.to_dict() for c in VOICE_LAB_TEST_SUITE],
                "limits": {
                    "max_chars_per_request": TTS_MAX_CHARS_PER_REQUEST,
                    "languages": list(SUPPORTED_TTS_LANGUAGES),
                    "codecs": list(SUPPORTED_TTS_CODECS),
                    "sample_rates": list(SUPPORTED_TTS_SAMPLE_RATES),
                    "pace": [0.5, 2.0],
                    "pitch": [-0.5, 0.5],
                    "loudness": [0.1, 2.5],
                },
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/voice-lab/state")
    async def voice_lab_state(request: Request) -> JSONResponse:
        record = _require_voice_lab_session(request, store)
        return JSONResponse(
            _build_voice_lab_state_for_session(record),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/voice-lab/audio")
    async def voice_lab_audio(request: Request) -> Response:
        record = _require_voice_lab_session(request, store)
        if record.voice_lab_tts is None:
            raise HTTPException(status_code=404, detail="No TTS audio generated in this session.")
        return _build_ranged_audio_response(
            request,
            record.voice_lab_tts.audio_bytes,
            record.voice_lab_tts.audio_content_type,
        )

    @app.post("/api/voice-lab/tts")
    async def voice_lab_tts(
        request: Request,
        body: VoiceLabTtsRequest,
    ) -> JSONResponse:
        try:
            params = validate_tts_params(
                text=body.script_text,
                language_code=body.language_code,
                speaker=body.speaker,
                pace=body.pace,
                pitch=body.pitch,
                loudness=body.loudness,
                speech_sample_rate=body.speech_sample_rate,
                output_audio_codec=body.output_audio_codec,
                dict_id=body.dict_id,
            )
        except TtsValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        resolved_model = ""
        try:
            resolved_model = tts_model_fn()
            client = factory()
            tts_result = synthesize_tts(
                params=params,
                client=client,
                tts_model=resolved_model,
            )
        except TtsValidationError as exc:
            raise HTTPException(
                status_code=502,
                detail=redact_sensitive_text(str(exc), extra_secrets=(resolved_model,)),
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=500,
                detail=redact_sensitive_text(str(exc), extra_secrets=(resolved_model,)),
            ) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(
                status_code=status,
                detail=format_safe_sarvam_error(exc, extra_secrets=(resolved_model,)),
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=redact_sensitive_text(
                    f"Failed to synthesize speech: {type(exc).__name__}",
                    extra_secrets=(resolved_model,),
                ),
            ) from exc

        record = store.save_voice_lab_tts(
            request.cookies.get(SESSION_COOKIE_NAME),
            tts_result=tts_result,
        )
        response = JSONResponse(
            _build_voice_lab_state_for_session(record),
            headers={"Cache-Control": "no-store"},
        )
        _set_session_cookie(response, record.session_id)
        return response

    @app.post("/api/voice-lab/verify-tts")
    async def voice_lab_verify_tts(
        request: Request,
        body: Optional[VoiceLabVerifyRequest] = Body(default=None),
    ) -> JSONResponse:
        record = _require_voice_lab_session(request, store)
        if record.voice_lab_tts is None:
            raise HTTPException(
                status_code=400,
                detail="Generate TTS audio in Voice Quality Lab before running word-level transcript verification.",
            )

        verify_opts = body or VoiceLabVerifyRequest()
        try:
            client = factory()
            tts_analysis, verify_latency_ms = verify_tts_audio_transcript(
                tts_result=record.voice_lab_tts,
                intended_script=verify_opts.intended_script,
                mode=verify_opts.mode,
                client=client,
            )
        except AudioValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=redact_sensitive_text(str(exc))) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to verify TTS transcript: {type(exc).__name__}",
            ) from exc

        updated = store.save_voice_lab_tts_analysis(
            record.session_id,
            tts_analysis=tts_analysis,
            verify_latency_ms=verify_latency_ms,
        )
        return JSONResponse(
            _build_voice_lab_state_for_session(updated),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/voice-lab/ratings")
    async def voice_lab_ratings(
        request: Request,
        body: VoiceLabRatingsRequest,
    ) -> JSONResponse:
        try:
            validated = VoiceLabRatings(
                track_a_narration=body.track_a_narration,
                track_b_tts=body.track_b_tts,
                preferred_output=body.preferred_output,  # type: ignore[arg-type]
                mismatch_diagnosis=body.mismatch_diagnosis,  # type: ignore[arg-type]
                pronunciation_notes=body.pronunciation_notes,
                rated_at_iso=timestamp_now_iso(),
            )
        except pydantic.ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        record = store.save_voice_lab_ratings(
            request.cookies.get(SESSION_COOKIE_NAME),
            ratings=validated,
        )
        response = JSONResponse(
            _build_voice_lab_state_for_session(record),
            headers={"Cache-Control": "no-store"},
        )
        _set_session_cookie(response, record.session_id)
        return response

    @app.post("/api/voice-lab/blind/start")
    async def voice_lab_blind_start(request: Request) -> JSONResponse:
        record = store.get(request.cookies.get(SESSION_COOKIE_NAME))
        if record is None or record.audio_bytes is None or record.voice_lab_tts is None:
            raise HTTPException(
                status_code=400,
                detail="Both Track A narration and Track B audio must be loaded before starting a blind challenge.",
            )
        pair_sig = compute_blind_pair_signature(record.audio_bytes, record.voice_lab_tts.audio_bytes)
        prev_votes = (
            list(record.blind_challenge.votes)
            if (record.blind_challenge is not None and record.blind_challenge.pair_signature == pair_sig)
            else []
        )
        record.blind_challenge = start_blind_challenge(
            previous_votes=prev_votes,
            pair_signature=pair_sig,
        )
        return JSONResponse(
            serialize_blind_challenge(record.blind_challenge),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/voice-lab/blind/audio")
    async def voice_lab_blind_audio(request: Request, side: int = 1) -> Response:
        record = store.get(request.cookies.get(SESSION_COOKIE_NAME))
        if record is None or record.blind_challenge is None:
            raise HTTPException(status_code=404, detail="No active blind listening challenge in this session.")
        if side not in (1, 2):
            raise HTTPException(status_code=400, detail="Blind side must be 1 or 2.")
        chosen = record.blind_challenge.clip_1_source if side == 1 else record.blind_challenge.clip_2_source
        if chosen == "track_a":
            if record.audio_bytes is None or record.audio_content_type is None:
                raise HTTPException(status_code=404, detail="Track A audio unavailable.")
            return _build_ranged_audio_response(request, record.audio_bytes, record.audio_content_type)
        if record.voice_lab_tts is None:
            raise HTTPException(status_code=404, detail="Track B audio unavailable.")
        return _build_ranged_audio_response(
            request,
            record.voice_lab_tts.audio_bytes,
            record.voice_lab_tts.audio_content_type,
        )

    @app.post("/api/voice-lab/blind/vote")
    async def voice_lab_blind_vote(
        request: Request,
        body: BlindVoteRequest,
    ) -> JSONResponse:
        record = store.get(request.cookies.get(SESSION_COOKIE_NAME))
        if record is None or record.blind_challenge is None:
            raise HTTPException(status_code=404, detail="Start a blind listening challenge before voting.")
        if record.audio_bytes is None or record.voice_lab_tts is None:
            raise HTTPException(status_code=409, detail="Audio clips unavailable; start a new blind round.")
        pair_sig = compute_blind_pair_signature(record.audio_bytes, record.voice_lab_tts.audio_bytes)
        if record.blind_challenge.pair_signature and record.blind_challenge.pair_signature != pair_sig:
            raise HTTPException(status_code=409, detail="Audio clips changed; start a new blind round before voting.")
        try:
            record_blind_vote(record.blind_challenge, body)
        except BlindDuplicateVoteError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return JSONResponse(
            serialize_blind_challenge(record.blind_challenge),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/voice-lab/blind/report")
    async def voice_lab_blind_report(request: Request) -> JSONResponse:
        record = store.get(request.cookies.get(SESSION_COOKIE_NAME))
        votes = record.blind_challenge.votes if (record is not None and record.blind_challenge is not None) else []
        return JSONResponse(
            build_blind_aggregate_report(votes),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/managed-agent/status")
    async def managed_status() -> JSONResponse:
        return JSONResponse(managed_agent_status(), headers={"Cache-Control": "no-store"})

    @app.post("/api/managed-agent/checklist")
    async def managed_agent_checklist(
        request: Request,
        payload: dict = Body(...),
    ) -> JSONResponse:
        if not is_managed_agent_enabled():
            raise HTTPException(
                status_code=503,
                detail=(
                    "Creator Release Assistant (Managed Agents) is disabled by default "
                    "(set BOLOBETTER_MANAGED_AGENT_ENABLED=true locally)."
                ),
            )
        record = _require_session_analysis(request, store)
        assert record.analysis is not None
        consent = payload.get("consent_confirmed") is True
        if not consent:
            raise HTTPException(status_code=400, detail="Explicit consent is required.")
        summary = build_public_safe_review_summary(
            analysis=record.analysis,
            decisions=record.decisions,
            meaning_assessment=record.meaning_assessment,
        )
        try:
            checklist = run_managed_release_assistant(
                summary=summary,
                consent_confirmed=consent,
            )
        except ManagedAgentValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except ManagedAgentUpstreamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return JSONResponse(
            {"checklist": checklist.to_dict()},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/voice-agent/status")
    async def voice_agent_status() -> JSONResponse:
        return JSONResponse(va_coord.get_status(), headers={"Cache-Control": "no-store"})

    @app.post("/api/voice-agent/start")
    async def voice_agent_start(payload: dict = Body(...)) -> JSONResponse:
        try:
            info = va_coord.start_session(
                consent_confirmed=payload.get("consent_confirmed") is True,
                mic_acknowledged=payload.get("mic_acknowledged") is True,
            )
        except VoiceAgentUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except VoiceAgentValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except VoiceAgentQuotaError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        return JSONResponse({"session": info.to_public_dict()}, headers={"Cache-Control": "no-store"})

    @app.websocket("/api/voice-agent/ws")
    async def voice_agent_ws(websocket: WebSocket) -> None:
        host = websocket.headers.get("host", "")
        origin = websocket.headers.get("origin", "")
        if websocket.url.hostname not in {"127.0.0.1", "localhost", "::1"} or origin != "http://" + host:
            await websocket.close(code=1008)
            return
        await va_coord.serve_websocket(websocket)

    @app.post("/api/voice-agent/stop")
    async def voice_agent_stop(payload: dict = Body(default={})) -> JSONResponse:
        try:
            session = va_coord.stop_session(session_token=payload.get("session_token"))
        except VoiceAgentValidationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return JSONResponse({"session": session}, headers={"Cache-Control": "no-store"})
    @app.get("/api/dubbing/catalog")
    async def dubbing_catalog() -> JSONResponse:
        return JSONResponse(get_dubbing_catalog(), headers={"Cache-Control": "no-store"})

    @app.post("/api/dubbing/estimate")
    async def dubbing_estimate(payload: dict = Body(...)) -> JSONResponse:
        try:
            duration_raw = float(payload.get("duration_seconds", 0))
            num_targets = int(payload.get("num_target_languages", 1))
            est = estimate_dubbing_credits(duration_raw, num_target_languages=num_targets)
        except (TypeError, ValueError, DubbingValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse(est, headers={"Cache-Control": "no-store"})

    @app.post("/api/dubbing/run")
    async def dubbing_run(
        request: Request,
        audio_file: Optional[UploadFile] = File(None),
        source_language_code: str = Form("hi-IN"),
        target_language_code: str = Form("en-IN"),
        voice_id: str = Form("ishita"),
        pace_preset: str = Form("normal"),
        audio_permission_confirmed: bool = Form(False),
        consent_confirmed: bool = Form(False),
    ) -> JSONResponse:
        if not is_dubbing_enabled():
            raise HTTPException(
                status_code=503,
                detail="Content Studio Dubbing is disabled by default (set BOLOBETTER_DUBBING_ENABLED=true locally).",
            )
        if not dub_coord.try_reserve():
            raise HTTPException(
                status_code=409,
                detail=(
                    "One authorized dubbing job limit reached across sessions; never create/start a second job. "
                    "Use status-only recovery for the existing job."
                ),
            )

        sid = request.cookies.get(SESSION_COOKIE_NAME)
        record = store.get_or_create(sid)
        try:
            if audio_file is not None:
                raw_bytes = await audio_file.read()
                try:
                    validated = validate_audio_bytes(
                        raw_bytes,
                        filename=audio_file.filename,
                        content_type=audio_file.content_type,
                    )
                except AudioValidationError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                use_bytes = raw_bytes
                use_ct = validated.content_type
                use_duration = validated.duration_seconds
            elif record.audio_bytes is not None and record.analysis is not None:
                use_bytes = record.audio_bytes
                use_ct = record.audio_content_type or "audio/wav"
                use_duration = record.analysis.duration_seconds
            else:
                raise HTTPException(status_code=400, detail="Upload an audio clip (1–10 s) before starting dubbing.")

            # Validate bounds/permissions BEFORE calling upstream create()
            validate_dubbing_request(
                duration_seconds=use_duration,
                source_language_code=source_language_code,
                target_language_code=target_language_code,
                voice_id=voice_id,
                pace_preset=pace_preset,
                audio_permission_confirmed=audio_permission_confirmed,
                consent_confirmed=consent_confirmed,
            )
        except HTTPException:
            dub_coord.release_on_local_validation_error()
            raise
        except DubbingValidationError as exc:
            dub_coord.release_on_local_validation_error()
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            client = factory()
            create_and_start_dubbing_job(
                audio_bytes=use_bytes,
                content_type=use_ct,
                duration_seconds=use_duration,
                source_language_code=source_language_code,
                target_language_code=target_language_code,
                voice_id=voice_id,
                pace_preset=pace_preset,
                audio_permission_confirmed=audio_permission_confirmed,
                consent_confirmed=consent_confirmed,
                client=client,
                on_job_created=dub_coord.set_handle,
            )
            dub_coord.start_background_poll(client)
        except ApiError as exc:
            msg = format_safe_sarvam_error(exc)
            dub_coord.mark_failed("failed", msg)
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=msg) from exc
        except DubbingUpstreamError as exc:
            dub_coord.mark_failed("failed", str(exc))
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except Exception as exc:
            msg = sanitize_dubbing_error(f"Dubbing failed: {type(exc).__name__}")
            dub_coord.mark_failed("failed", msg)
            raise HTTPException(status_code=502, detail=msg) from exc

        response = JSONResponse(
            {"dubbing": dub_coord.to_public_status_dict()},
            status_code=202,
            headers={"Cache-Control": "no-store"},
        )
        if not sid or sid != record.session_id:
            response.set_cookie(
                SESSION_COOKIE_NAME,
                record.session_id,
                httponly=True,
                samesite="lax",
            )
        return response

    @app.get("/api/dubbing/status")
    async def dubbing_status() -> JSONResponse:
        return JSONResponse(
            {"dubbing": dub_coord.to_public_status_dict()},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/dubbing/recover")
    async def dubbing_recover() -> JSONResponse:
        if not is_dubbing_enabled():
            raise HTTPException(
                status_code=503,
                detail="Content Studio Dubbing is disabled by default (set BOLOBETTER_DUBBING_ENABLED=true locally).",
            )
        try:
            client = factory()
            status_payload = dub_coord.recover_status_only(client)
        except DubbingValidationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return JSONResponse(
            {"dubbing": status_payload},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/dubbing/audio")
    async def dubbing_audio(request: Request) -> Response:
        res = dub_coord.get_completed_result()
        if res is None:
            raise HTTPException(status_code=404, detail="No dubbed audio available yet.")
        return _build_ranged_audio_response(
            request,
            res.dub_audio_bytes,
            res.dub_audio_content_type,
        )

    @app.get("/api/dubbing/srt")
    async def dubbing_srt() -> Response:
        res = dub_coord.get_completed_result()
        if res is None:
            raise HTTPException(status_code=404, detail="No dubbed SRT available yet.")
        tgt = res.target_language_code.lower()
        return Response(
            content=res.dub_srt_text.encode("utf-8"),
            media_type="application/x-subrip; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="bolobetter-dub-{tgt}.srt"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/caption-studio/languages")
    async def caption_studio_languages() -> JSONResponse:
        return JSONResponse(
            {
                "languages": [lang.to_dict() for lang in LANGUAGE_REGISTRY],
                "models": {
                    MAYURA_MODEL: {
                        "max_chars": MAYURA_MAX_CHARS,
                        "modes": list(TRANSLATE_MODES),
                        "output_scripts": list(TRANSLATE_OUTPUT_SCRIPTS),
                        "supports_auto_source": True,
                        "language_count": 11,
                    },
                    SARVAM_TRANSLATE_MODEL: {
                        "max_chars": SARVAM_TRANSLATE_MAX_CHARS,
                        "modes": ["formal"],
                        "output_scripts": [],
                        "supports_auto_source": False,
                        "language_count": 23,
                    },
                },
                "numerals_formats": list(TRANSLATE_NUMERALS_FORMATS),
                "translation_units": list(TRANSLATE_UNITS),
                "odia_note": "Use 'od-IN' for REST STT, Text Translation, and TTS ('or-IN' applies only to Realtime STT/Dictate/Dubbing/Document Translation).",
                "verification_legend": {
                    "live_verified": "Executed against live Sarvam API on this project",
                    "fixture_verified": "Validated with structured offline test fixtures matching Sarvam API docs (not yet live-tested)",
                    "documented_untested": "Documented in official Sarvam API reference; not yet tested live or by fixture",
                    "unsupported": "Not supported by that Sarvam API tier",
                },
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/caption-studio/state")
    async def caption_studio_state(request: Request) -> JSONResponse:
        record = _require_session_analysis(request, store)
        return JSONResponse(
            _build_caption_studio_payload(record),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/caption-studio/translate")
    async def caption_studio_translate(
        request: Request,
        body: CaptionTranslateRequest,
    ) -> JSONResponse:
        record = _require_session_analysis(request, store)
        assert record.analysis is not None

        approval = _build_approval_summary(record)
        if not approval["ready_for_translation"] and not body.allow_unapproved:
            raise HTTPException(status_code=400, detail=str(approval["status_note"]))

        approved_srt = str(_caption_result(record)["srt_text"])

        try:
            options = validate_translation_options(
                source_language_code=body.source_language_code,
                target_language_code=body.target_language_code,
                model=body.model,
                mode=body.mode,
                output_script=body.output_script,
                numerals_format=body.numerals_format,
                speaker_gender=body.speaker_gender,
                translation_unit=body.translation_unit,
            )
            client = factory()
            result = translate_approved_cues(
                srt_text=approved_srt,
                options=options,
                client=client,
                allow_per_cue_fallback=body.allow_per_cue_fallback,
            )
        except CaptionBatchLineMismatchError as exc:
            raise HTTPException(
                status_code=422,
                detail=redact_sensitive_text(
                    f"{exc} Raw output: {exc.raw_translated_text}",
                ),
            ) from exc
        except CaptionTranslationValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=redact_sensitive_text(str(exc))) from exc
        except ApiError as exc:
            status = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
            raise HTTPException(status_code=status, detail=format_safe_sarvam_error(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=redact_sensitive_text(
                    f"Failed to translate captions: {type(exc).__name__}",
                ),
            ) from exc

        updated = store.save_caption_studio(record.session_id, result=result)
        return JSONResponse(
            _build_caption_studio_payload(updated),
            headers={"Cache-Control": "no-store"},
        )

    @app.put("/api/caption-studio/cues")
    async def caption_studio_update_cues(
        request: Request,
        body: CaptionCueEditsRequest,
    ) -> JSONResponse:
        record = _require_session_analysis(request, store)
        if record.caption_studio is None:
            raise HTTPException(
                status_code=404,
                detail="Translate corrected captions in Multilingual Caption Studio before editing cues.",
            )

        edits: List[Tuple[int, str]] = [(item.index, item.translated_text) for item in body.edits]
        try:
            updated_result = apply_translated_cue_edits(record.caption_studio, edits)
        except CaptionTranslationValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        updated = store.save_caption_studio(record.session_id, result=updated_result)
        return JSONResponse(
            _build_caption_studio_payload(updated),
            headers={"Cache-Control": "no-store"},
        )

    @app.delete("/api/session")
    async def clear_session(request: Request) -> JSONResponse:
        store.delete(request.cookies.get(SESSION_COOKIE_NAME))
        response = JSONResponse({"status": "cleared"}, headers={"Cache-Control": "no-store"})
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return response

    return app


app = create_app()

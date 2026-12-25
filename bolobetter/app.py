"""FastAPI web application for BoloBetter AI Phases 1, 2, and 3 (Voice Quality Lab)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Dict, Optional

import pydantic
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from .audio import AudioValidationError, MAX_AUDIO_SECONDS, validate_audio_bytes
from .demo import load_meghalaya_recorded_demo
from .errors import format_safe_sarvam_error, redact_sensitive_text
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
from .voice_lab import (
    SUPPORTED_TTS_CODECS,
    SUPPORTED_TTS_LANGUAGES,
    SUPPORTED_TTS_SAMPLE_RATES,
    TTS_MAX_CHARS_PER_REQUEST,
    HumanTrackRating,
    TtsValidationError,
    VoiceLabRatings,
    build_voice_lab_payload,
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


def _build_session_state_payload(record: SessionData) -> Dict[str, object]:
    assert record.analysis is not None
    review_payload = None
    corrected_srt_payload: Dict[str, object] = {
        "srt_text": record.analysis.srt_text,
        "applied_count": 0,
        "skipped_untimed_issues": [],
    }

    if record.reviews is not None:
        review_payload = {
            "model": record.review_model or SARVAM_105B_MODEL,
            "request_id": record.review_request_id,
            "reviews": [r.to_dict() for r in record.reviews],
            "skipped_reason": record.review_skipped_reason,
        }
        srt_result = export_corrected_srt(
            record.analysis.observed_words,
            potential_issues=record.analysis.alignment.potential_issues,
            reviews=record.reviews,
            decisions=record.decisions,
        )
        corrected_srt_payload = {
            "srt_text": srt_result.srt_text,
            "applied_count": srt_result.applied_count,
            "skipped_untimed_issues": srt_result.skipped_untimed_issues,
        }

    return {
        "is_recorded_demo": record.is_recorded_demo,
        "demo_label": record.demo_label,
        "analysis": record.analysis.to_dict(),
        "review": review_payload,
        "decisions": {str(k): v for k, v in record.decisions.items()},
        "corrected_srt": corrected_srt_payload,
        "voice_lab": _build_voice_lab_state_for_session(record),
    }


def create_app(
    *,
    client_factory: Optional[Callable[[], SarvamAI]] = None,
    session_store: Optional[SessionStore] = None,
    tts_model_provider: Optional[Callable[[], str]] = None,
) -> FastAPI:
    """Create the Phase 1 + Phase 2 + Phase 3 FastAPI app with strict session isolation."""
    app = FastAPI(title="BoloBetter AI", version="0.3.0")
    factory = client_factory if client_factory is not None else create_sarvam_client
    store = session_store if session_store is not None else SessionStore()
    tts_model_fn = tts_model_provider if tts_model_provider is not None else get_sarvam_tts_model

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
                api_key_configured = bool(os.getenv("SARVAM_API_KEY", "").strip())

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

        raw_bytes = await audio_file.read()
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
            raise HTTPException(status_code=500, detail=str(exc)) from exc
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

        try:
            client = factory()
            result = review_mismatches(
                intended_script=record.analysis.intended_script,
                observed_transcript=record.analysis.observed_transcript,
                alignment=record.analysis.alignment,
                client=client,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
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
                "corrected_srt": {
                    "srt_text": record.analysis.srt_text,
                    "applied_count": 0,
                    "skipped_untimed_issues": [],
                },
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
        if record.reviews is None:
            raise HTTPException(
                status_code=400,
                detail="Run Sarvam 105B mismatch review before accepting or rejecting suggestions.",
            )

        try:
            updated = store.set_decision(
                record.session_id,
                issue_index=body.issue_index,
                decision=body.decision,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        srt_result = export_corrected_srt(
            record.analysis.observed_words,
            potential_issues=record.analysis.alignment.potential_issues,
            reviews=updated.reviews or [],
            decisions=updated.decisions,
        )
        return JSONResponse(
            {
                "decisions": {str(k): v for k, v in updated.decisions.items()},
                "corrected_srt": {
                    "srt_text": srt_result.srt_text,
                    "applied_count": srt_result.applied_count,
                    "skipped_untimed_issues": srt_result.skipped_untimed_issues,
                },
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
            raise HTTPException(status_code=500, detail=str(exc)) from exc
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

    @app.delete("/api/session")
    async def clear_session(request: Request) -> JSONResponse:
        store.delete(request.cookies.get(SESSION_COOKIE_NAME))
        response = JSONResponse({"status": "cleared"}, headers={"Cache-Control": "no-store"})
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return response

    return app


app = create_app()

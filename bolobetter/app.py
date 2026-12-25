"""FastAPI web application for BoloBetter AI Phase 1 & Phase 2."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Dict, Optional

import pydantic
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from .audio import AudioValidationError, MAX_AUDIO_SECONDS, validate_audio_bytes
from .demo import load_meghalaya_recorded_demo
from .errors import format_safe_sarvam_error
from .review import (
    ModelReviewValidationError,
    SARVAM_105B_MODEL,
    review_mismatches,
)
from .sarvam_client import create_sarvam_client, get_sarvam_api_key
from .session import SESSION_COOKIE_NAME, DecisionStatus, SessionData, SessionStore
from .srt import export_corrected_srt
from .stt import (
    SAARAS_V4_MODEL,
    SUPPORTED_LANGUAGE_CODES,
    SUPPORTED_WORD_TIMESTAMP_MODES,
    analyze_narration,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class DecisionUpdateRequest(pydantic.BaseModel):
    """Creator accept/reject decision update for one mismatch."""

    issue_index: int
    decision: DecisionStatus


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
    }


def create_app(
    *,
    client_factory: Optional[Callable[[], SarvamAI]] = None,
    session_store: Optional[SessionStore] = None,
) -> FastAPI:
    """Create the Phase 1 + Phase 2 FastAPI app with session-isolated cache."""
    app = FastAPI(title="BoloBetter AI", version="0.2.0")
    factory = client_factory if client_factory is not None else create_sarvam_client
    store = session_store if session_store is not None else SessionStore()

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

        return JSONResponse(
            {
                "status": "ok",
                "model": SAARAS_V4_MODEL,
                "review_model": SARVAM_105B_MODEL,
                "max_audio_seconds": MAX_AUDIO_SECONDS,
                "supported_modes": list(SUPPORTED_WORD_TIMESTAMP_MODES),
                "supported_languages": list(SUPPORTED_LANGUAGE_CODES),
                "api_key_configured": api_key_configured,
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

        data = record.audio_bytes
        total = len(data)
        range_header = request.headers.get("range")
        base_headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store",
        }

        if not range_header:
            return Response(
                content=data,
                media_type=record.audio_content_type,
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
            media_type=record.audio_content_type,
            headers={
                **base_headers,
                "Content-Range": f"bytes {start}-{end}/{total}",
                "Content-Length": str(len(chunk)),
            },
        )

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

    @app.delete("/api/session")
    async def clear_session(request: Request) -> JSONResponse:
        store.delete(request.cookies.get(SESSION_COOKIE_NAME))
        response = JSONResponse({"status": "cleared"}, headers={"Cache-Control": "no-store"})
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        return response

    return app


app = create_app()

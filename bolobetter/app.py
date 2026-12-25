"""FastAPI web application for BoloBetter AI Phase 1."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from .audio import AudioValidationError, MAX_AUDIO_SECONDS, validate_audio_bytes
from .sarvam_client import create_sarvam_client, get_sarvam_api_key
from .stt import (
    SAARAS_V4_MODEL,
    SUPPORTED_LANGUAGE_CODES,
    SUPPORTED_WORD_TIMESTAMP_MODES,
    analyze_narration,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _extract_safe_api_error_message(exc: ApiError) -> str:
    """Return a user-safe error summary without exposing headers or API keys."""
    body = exc.body
    detail = ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            detail = str(err.get("message") or err.get("code") or "")
        elif err:
            detail = str(err)
        elif body.get("message"):
            detail = str(body.get("message"))
        elif body.get("detail"):
            detail = str(body.get("detail"))
    elif isinstance(body, str):
        detail = body

    detail = detail.strip() or "Request rejected by Sarvam AI."
    if exc.status_code is not None:
        return f"Sarvam AI error ({exc.status_code}): {detail}"
    return f"Sarvam AI error: {detail}"


def create_app(
    *,
    client_factory: Optional[Callable[[], SarvamAI]] = None,
) -> FastAPI:
    """Create the Phase 1 FastAPI app with optional injected Sarvam client factory for tests."""
    app = FastAPI(title="BoloBetter AI", version="0.1.0")
    factory = client_factory if client_factory is not None else create_sarvam_client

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
                "max_audio_seconds": MAX_AUDIO_SECONDS,
                "supported_modes": list(SUPPORTED_WORD_TIMESTAMP_MODES),
                "supported_languages": list(SUPPORTED_LANGUAGE_CODES),
                "api_key_configured": api_key_configured,
            }
        )

    @app.post("/api/analyze")
    async def analyze(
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
            raise HTTPException(status_code=status, detail=_extract_safe_api_error_message(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to complete transcription: {type(exc).__name__}",
            ) from exc

        return JSONResponse(analysis.to_dict())

    return app


app = create_app()

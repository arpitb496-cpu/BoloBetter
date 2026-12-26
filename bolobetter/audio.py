"""Audio file validation and duration inspection (enforcing <= 30 seconds for Phase 1)."""

from __future__ import annotations

import io
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

import mutagen

MAX_AUDIO_SECONDS = 30.0
MAX_AUDIO_BYTES = 25 * 1024 * 1024

SUPPORTED_AUDIO_EXTENSIONS: Dict[str, str] = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
    ".aiff": "audio/aiff",
    ".amr": "audio/amr",
    ".wma": "audio/x-ms-wma",
    ".webm": "audio/webm",
}


class AudioValidationError(ValueError):
    """Raised when an uploaded audio file fails format, size, or duration checks."""


@dataclass(frozen=True)
class ValidatedAudio:
    """Validated audio payload ready for Sarvam Saaras v4 REST transcription."""

    filename: str
    content_type: str
    data: bytes
    duration_seconds: float


def _read_wav_duration(data: bytes) -> Optional[float]:
    try:
        with wave.open(io.BytesIO(data), "rb") as wav_file:
            frame_rate = wav_file.getframerate()
            if frame_rate <= 0:
                return None
            return wav_file.getnframes() / float(frame_rate)
    except Exception:
        return None


def _read_mutagen_duration(path: Path) -> Optional[float]:
    try:
        parsed = mutagen.File(str(path))
    except Exception:
        return None
    if parsed is None or parsed.info is None:
        return None
    length = getattr(parsed.info, "length", None)
    if length is None or length <= 0:
        return None
    return float(length)


def _read_afinfo_duration(path: Path) -> Optional[float]:
    afinfo_bin = shutil.which("afinfo")
    if not afinfo_bin:
        return None
    try:
        proc = subprocess.run(
            [afinfo_bin, str(path)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    match = re.search(r"estimated duration:\s*([0-9]+(?:\.[0-9]+)?)\s*sec", proc.stdout)
    if not match:
        return None
    return float(match.group(1))


def inspect_audio_duration(data: bytes, filename: str) -> float:
    """Inspect real audio duration in seconds from WAV/Mutagen/afinfo metadata."""
    ext = Path(filename).suffix.lower()
    if ext == ".wav":
        wav_duration = _read_wav_duration(data)
        if wav_duration is not None and wav_duration > 0:
            return wav_duration

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)

    try:
        duration = _read_mutagen_duration(tmp_path)
        if duration is None:
            duration = _read_afinfo_duration(tmp_path)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    if duration is None or duration <= 0:
        raise AudioValidationError(
            "Could not determine audio duration from file metadata. "
            "Please upload a standard WAV, MP3, M4A, AAC, FLAC, OGG, or OPUS clip (<= 30s)."
        )
    return duration


def validate_audio_bytes(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
    *,
    max_seconds: float = MAX_AUDIO_SECONDS,
) -> ValidatedAudio:
    """Validate audio presence, format, size, and <= 30 second duration limit."""
    safe_name = Path(filename or "audio.wav").name
    ext = Path(safe_name).suffix.lower()

    if ext not in SUPPORTED_AUDIO_EXTENSIONS:
        supported_list = ", ".join(sorted(SUPPORTED_AUDIO_EXTENSIONS))
        raise AudioValidationError(
            f"Unsupported audio format '{ext or 'unknown'}'. Supported formats: {supported_list}."
        )
    if not data:
        raise AudioValidationError("Uploaded audio file is empty.")
    if len(data) > MAX_AUDIO_BYTES:
        raise AudioValidationError("Audio file exceeds the 25 MiB upload limit.")

    duration = inspect_audio_duration(data, safe_name)
    if not math.isfinite(duration) or duration <= 0:
        raise AudioValidationError("Audio duration must be finite and positive.")
    if duration > max_seconds:
        raise AudioValidationError(
            f"Audio duration is {duration:.2f}s, which exceeds the {max_seconds:.0f}s limit."
        )

    resolved_type = content_type or SUPPORTED_AUDIO_EXTENSIONS[ext]
    return ValidatedAudio(
        filename=safe_name,
        content_type=resolved_type,
        data=data,
        duration_seconds=round(duration, 3),
    )

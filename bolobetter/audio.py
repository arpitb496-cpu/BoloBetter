"""Audio file validation and duration inspection (enforcing <= 30 seconds for Phase 1 & Phase 7)."""

from __future__ import annotations

import io
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Mapping, Optional

import mutagen
from mutagen.aac import AAC
from mutagen.flac import FLAC
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.ogg import OggFileType
from mutagen.oggflac import OggFLAC
from mutagen.oggopus import OggOpus
from mutagen.oggspeex import OggSpeex
from mutagen.oggvorbis import OggVorbis

MAX_AUDIO_SECONDS = 30.0
MAX_AUDIO_BYTES = 25 * 1024 * 1024
PUBLIC_MAX_AUDIO_BYTES = 3 * 1024 * 1024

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

PUBLIC_SUPPORTED_AUDIO_EXTENSIONS: Dict[str, str] = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
}

PUBLIC_PREVIEW_AUDIO_EXTENSIONS: Dict[str, str] = {
    ".wav": "audio/wav",
}

_ALLOWED_PREVIEW_WAV_MIME_TYPES = {
    "",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/vnd.wave",
    "application/octet-stream",
}

_EXT_TO_CONTAINER: Dict[str, str] = {
    ".wav": "wav",
    ".mp3": "mp3",
    ".m4a": "mp4",
    ".mp4": "mp4",
    ".aac": "aac",
    ".flac": "flac",
    ".ogg": "ogg",
    ".opus": "ogg",
}


class AudioValidationError(ValueError):
    """Raised when an uploaded audio file fails format, size, or duration checks."""


class AudioSizeLimitError(AudioValidationError):
    """Raised when an uploaded audio file exceeds the allowed byte limit."""


@dataclass(frozen=True)
class ValidatedAudio:
    """Validated audio payload ready for Sarvam Saaras v4 REST transcription."""

    filename: str
    content_type: str
    data: bytes
    duration_seconds: float


def _match_mpeg_or_adts_sync(data: bytes, offset: int) -> Optional[str]:
    """Identify MPEG layer audio ('mp3') vs ADTS AAC ('aac') from frame sync bytes."""
    scan_end = min(len(data) - 1, offset + 128)
    for pos in range(offset, scan_end):
        b0 = data[pos]
        b1 = data[pos + 1]
        if b0 == 0xFF and (b1 & 0xE0) == 0xE0:
            layer_bits = (b1 >> 1) & 0x03
            if (b1 & 0xF6) == 0xF0 and layer_bits == 0:
                return "aac"
            if layer_bits != 0:
                return "mp3"
    return None


def detect_actual_audio_container(data: bytes) -> Optional[str]:
    """Sniff actual container signature from header magic bytes (not extension)."""
    if len(data) < 12:
        return None
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:4] == b"fLaC":
        return "flac"
    if data[:4] == b"OggS":
        return "ogg"
    if data[4:8] == b"ftyp":
        return "mp4"
    if data[:3] == b"ID3" and len(data) >= 10:
        b6, b7, b8, b9 = data[6], data[7], data[8], data[9]
        if max(b6, b7, b8, b9) < 0x80:
            tag_size = (b6 << 21) | (b7 << 14) | (b8 << 7) | b9
            flags = data[5]
            payload_offset = 10 + tag_size + (10 if (flags & 0x10) else 0)
            detected = _match_mpeg_or_adts_sync(data, payload_offset)
            if detected:
                return detected
            return "mp3"
    return _match_mpeg_or_adts_sync(data, 0)


def verify_strict_pcm_wav_duration(data: bytes) -> float:
    """Validate uncompressed PCM WAV RIFF structure cleanly to block forged duration & polyglot uploads."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise AudioValidationError(
            "Uploaded file bytes do not match an uncompressed PCM WAV audio header."
        )

    riff_size = struct.unpack_from("<I", data, 4)[0]
    riff_end = 8 + riff_size
    if riff_end > len(data) or riff_end < 44:
        raise AudioValidationError("Malformed or truncated WAV RIFF container size.")
    if len(data) - riff_end > 4:
        raise AudioValidationError("Unexpected trailing data outside WAV RIFF container.")

    pos = 12
    fmt_chunks: list[bytes] = []
    data_chunks: list[int] = []
    while pos < riff_end:
        if pos + 8 > riff_end:
            raise AudioValidationError("Truncated WAV subchunk header.")
        chunk_id, chunk_size = struct.unpack_from("<4sI", data, pos)
        chunk_start = pos + 8
        chunk_end = chunk_start + chunk_size
        if chunk_end > riff_end:
            raise AudioValidationError("Malformed WAV subchunk extends past container boundary.")
        if chunk_id == b"fmt ":
            fmt_chunks.append(data[chunk_start:chunk_end])
        elif chunk_id == b"data":
            data_chunks.append(chunk_size)
        step = chunk_size + (chunk_size & 1)
        pos = chunk_start + step

    if len(fmt_chunks) != 1 or len(data_chunks) != 1:
        raise AudioValidationError("WAV must contain exactly one 'fmt ' chunk and one 'data' chunk.")

    fmt_raw = fmt_chunks[0]
    if len(fmt_raw) < 16:
        raise AudioValidationError("Invalid WAV 'fmt ' chunk.")
    audio_format, channels, sample_rate, byte_rate, block_align, bits_per_sample = struct.unpack_from(
        "<HHIIHH", fmt_raw, 0
    )
    if audio_format != 1:
        raise AudioValidationError(
            "Only uncompressed PCM WAV (format tag 1) is accepted in public preview."
        )
    if channels not in (1, 2):
        raise AudioValidationError("WAV audio must be mono or stereo (1 or 2 channels).")
    if not (8000 <= sample_rate <= 96000):
        raise AudioValidationError(
            f"Unsupported PCM WAV sample rate {sample_rate} Hz (allowed: 8000–96000 Hz)."
        )
    if bits_per_sample not in (8, 16, 24, 32):
        raise AudioValidationError("Unsupported PCM WAV bit depth (allowed: 8, 16, 24, or 32-bit).")
    expected_block_align = channels * (bits_per_sample // 8)
    expected_byte_rate = sample_rate * expected_block_align
    if block_align != expected_block_align or byte_rate != expected_byte_rate or expected_byte_rate <= 0:
        raise AudioValidationError("Inconsistent PCM WAV header parameters (possible header forgery).")

    data_size = data_chunks[0]
    if data_size <= 0 or (data_size % block_align) != 0:
        raise AudioValidationError("Invalid or non-frame-aligned PCM WAV 'data' payload.")

    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            if wf.getcomptype() != "NONE" or wf.getnframes() * wf.getnchannels() * wf.getsampwidth() != data_size:
                raise AudioValidationError("WAV frame count disagrees with PCM data payload.")
    except AudioValidationError:
        raise
    except Exception as exc:
        raise AudioValidationError("Malformed PCM WAV audio stream.") from exc

    return data_size / float(byte_rate)


def validate_strict_pcm_wav_bytes(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
    *,
    max_seconds: Optional[float] = None,
    max_bytes: Optional[int] = None,
) -> ValidatedAudio:
    """Strictly validate public preview uploads as uncompressed <=30s / <=3 MB PCM WAV."""
    resolved_max_seconds = MAX_AUDIO_SECONDS if max_seconds is None else max_seconds
    resolved_max_bytes = PUBLIC_MAX_AUDIO_BYTES if max_bytes is None else max_bytes
    safe_name = Path(filename or "audio.wav").name
    ext = Path(safe_name).suffix.lower()

    if ext not in PUBLIC_PREVIEW_AUDIO_EXTENSIONS:
        raise AudioValidationError(
            "Public preview accepts verified PCM WAV (.wav) audio only (max 30s, 3 MB)."
        )
    cleaned_mime = (content_type or "").lower().split(";")[0].strip()
    if cleaned_mime not in _ALLOWED_PREVIEW_WAV_MIME_TYPES:
        raise AudioValidationError(
            f"Unsupported audio MIME type '{cleaned_mime}'. Upload a PCM WAV (.wav) file."
        )
    if not data:
        raise AudioValidationError("Uploaded audio file is empty.")
    if len(data) > resolved_max_bytes:
        raise AudioSizeLimitError("Audio file exceeds the 3 MB upload limit.")

    duration = verify_strict_pcm_wav_duration(data)
    if not math.isfinite(duration) or duration <= 0.0:
        raise AudioValidationError("Audio duration must be finite and positive.")
    if duration > resolved_max_seconds:
        raise AudioValidationError(
            f"Audio duration is {duration:.2f}s, which exceeds the {resolved_max_seconds:.0f}s limit."
        )

    return ValidatedAudio(
        filename=safe_name,
        content_type="audio/wav",
        data=data,
        duration_seconds=round(duration, 3),
    )


def _read_wav_duration(data: bytes, *, strict_chunks: bool = False) -> Optional[float]:
    try:
        with wave.open(io.BytesIO(data), "rb") as wav_file:
            frame_rate = wav_file.getframerate()
            n_frames = wav_file.getnframes()
            n_channels = wav_file.getnchannels()
            samp_width = wav_file.getsampwidth()
            comp_type = wav_file.getcomptype()
            if frame_rate <= 0 or n_frames <= 0 or n_channels <= 0 or samp_width <= 0:
                return None
            if strict_chunks and comp_type == "NONE":
                if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
                    return None
                pos = 12
                data_chunk_len: Optional[int] = None
                actual_data_bytes = 0
                while pos + 8 <= len(data):
                    chunk_id, chunk_size = struct.unpack_from("<4sI", data, pos)
                    chunk_start = pos + 8
                    avail = max(0, len(data) - chunk_start)
                    if chunk_id == b"data":
                        data_chunk_len = chunk_size
                        actual_data_bytes = min(chunk_size, avail)
                        break
                    step = chunk_size + (chunk_size & 1)
                    if step == 0:
                        pos += 8
                    else:
                        pos = chunk_start + step
                expected_pcm_bytes = n_frames * n_channels * samp_width
                if data_chunk_len is None or actual_data_bytes < int(expected_pcm_bytes * 0.85):
                    return None
            return n_frames / float(frame_rate)
    except Exception:
        return None


def _read_mutagen_stream_duration(data: bytes, container: str) -> Optional[float]:
    """Parse compressed container metadata in-memory without writing uploaded audio to disk."""
    loaders = {
        "mp3": (MP3,),
        "mp4": (MP4,),
        "flac": (FLAC,),
        "aac": (AAC,),
        "ogg": (OggOpus, OggVorbis, OggFLAC, OggSpeex, OggFileType),
    }.get(container, ())

    for cls in loaders:
        try:
            parsed = cls(io.BytesIO(data))
            length = getattr(getattr(parsed, "info", None), "length", None)
            if length is not None and math.isfinite(length) and length > 0:
                return float(length)
        except Exception:
            continue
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


def inspect_audio_duration(data: bytes, filename: str, *, strict_container: Optional[str] = None) -> float:
    """Inspect real audio duration in seconds cleanly from WAV/Mutagen metadata."""
    ext = Path(filename).suffix.lower()
    if strict_container == "wav" or (strict_container is None and ext == ".wav"):
        wav_duration = _read_wav_duration(data, strict_chunks=(strict_container == "wav"))
        if wav_duration is not None and wav_duration > 0:
            return wav_duration
        if strict_container == "wav":
            raise AudioValidationError(
                "Malformed or truncated WAV audio file. Upload a standard PCM WAV clip (<= 30s)."
            )

    if strict_container is not None:
        duration = _read_mutagen_stream_duration(data, strict_container)
        if duration is None or duration <= 0:
            raise AudioValidationError(
                "Malformed audio file or unreadable duration metadata. "
                "Please upload a valid WAV, MP3, M4A, AAC, FLAC, OGG, or OPUS clip (<= 30s)."
            )
        return duration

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
    max_seconds: Optional[float] = None,
    max_bytes: Optional[int] = None,
    verify_container: bool = False,
    allowed_extensions: Optional[Mapping[str, str]] = None,
) -> ValidatedAudio:
    """Validate audio presence, format, size, and <= 30 second duration limit."""
    resolved_max_seconds = MAX_AUDIO_SECONDS if max_seconds is None else max_seconds
    resolved_max_bytes = MAX_AUDIO_BYTES if max_bytes is None else max_bytes
    safe_name = Path(filename or "audio.wav").name
    ext = Path(safe_name).suffix.lower()
    allowed = allowed_extensions if allowed_extensions is not None else SUPPORTED_AUDIO_EXTENSIONS

    if ext not in allowed:
        supported_list = ", ".join(sorted(allowed))
        raise AudioValidationError(
            f"Unsupported audio format '{ext or 'unknown'}'. Supported formats: {supported_list}."
        )
    if not data:
        raise AudioValidationError("Uploaded audio file is empty.")
    if len(data) > resolved_max_bytes:
        limit_mb = resolved_max_bytes / (1024 * 1024)
        raise AudioSizeLimitError(
            f"Audio file exceeds the {limit_mb:.0f} MB upload limit."
            if resolved_max_bytes == PUBLIC_MAX_AUDIO_BYTES
            else "Audio file exceeds the 25 MiB upload limit."
        )

    strict_container: Optional[str] = None
    if verify_container:
        detected = detect_actual_audio_container(data)
        expected = _EXT_TO_CONTAINER.get(ext)
        if detected is None or expected is None:
            raise AudioValidationError(
                "Uploaded file bytes do not match a valid supported audio container."
            )
        if detected != expected:
            raise AudioValidationError(
                f"File content ({detected}) does not match the '{ext}' filename extension."
            )
        strict_container = detected

    duration = inspect_audio_duration(data, safe_name, strict_container=strict_container)
    if not math.isfinite(duration) or duration <= 0:
        raise AudioValidationError("Audio duration must be finite and positive.")
    if duration > resolved_max_seconds:
        raise AudioValidationError(
            f"Audio duration is {duration:.2f}s, which exceeds the {resolved_max_seconds:.0f}s limit."
        )

    resolved_type = allowed[ext] if verify_container else (content_type or allowed[ext])
    return ValidatedAudio(
        filename=safe_name,
        content_type=resolved_type,
        data=data,
        duration_seconds=round(duration, 3),
    )

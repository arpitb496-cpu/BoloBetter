"""Tests for audio validation and <= 30s duration enforcement."""

import io
import wave

import pytest

from bolobetter.audio import AudioValidationError, validate_audio_bytes


def make_wav_bytes(duration_seconds: float, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_seconds * sample_rate)
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()


def test_valid_wav_under_and_at_30_seconds():
    short = validate_audio_bytes(make_wav_bytes(2.5), "clip.wav")
    assert short.duration_seconds == 2.5
    assert short.content_type == "audio/wav"

    exact = validate_audio_bytes(make_wav_bytes(30.0), "exact.wav")
    assert exact.duration_seconds == 30.0


def test_rejects_audio_over_30_seconds():
    with pytest.raises(AudioValidationError, match="exceeds the 30s"):
        validate_audio_bytes(make_wav_bytes(30.5), "too_long.wav")


def test_rejects_empty_and_unsupported_audio():
    with pytest.raises(AudioValidationError, match="empty"):
        validate_audio_bytes(b"", "empty.wav")

    with pytest.raises(AudioValidationError, match="Unsupported audio format"):
        validate_audio_bytes(b"not audio", "notes.txt")

    with pytest.raises(AudioValidationError, match="Could not determine audio duration"):
        validate_audio_bytes(b"corrupt wav bytes", "broken.wav")

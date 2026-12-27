"""Phase 3 Voice Quality Lab: TTS synthesis via env-configured model, A/B metrics, and human ratings."""

from __future__ import annotations

import base64
import hashlib
import io
import re
import secrets
import time
import wave
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Sequence, Tuple

import pydantic
from sarvamai import SarvamAI

from .alignment import AlignedToken
from .audio import SUPPORTED_AUDIO_EXTENSIONS, inspect_audio_duration, validate_audio_bytes
from .normalization import normalize_word
from .sarvam_client import (
    DEFAULT_TTS_TIMEOUT_SECONDS,
    PUBLIC_TTS_DISPLAY_LABEL,
    create_sarvam_client,
    get_sarvam_tts_default_speaker,
    get_sarvam_tts_model,
)
from .stt import TranscriptionAnalysis, analyze_narration

TTS_MAX_CHARS_PER_REQUEST = 500
TTS_REQUEST_TIMEOUT_SECONDS = int(DEFAULT_TTS_TIMEOUT_SECONDS)

SUPPORTED_TTS_LANGUAGES: Tuple[str, ...] = (
    "hi-IN",
    "en-IN",
    "bn-IN",
    "gu-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "od-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
)
SUPPORTED_TTS_CODECS: Tuple[str, ...] = (
    "wav",
    "mp3",
    "aac",
    "flac",
    "opus",
    "linear16",
    "mulaw",
    "alaw",
)
SUPPORTED_TTS_SAMPLE_RATES: Tuple[int, ...] = (8000, 16000, 22050, 24000, 32000, 44100, 48000)
OPUS_VALID_SAMPLE_RATES: Tuple[int, ...] = (8000, 16000, 24000, 48000)

ALLOWED_EMOTION_TAGS: Tuple[str, ...] = (
    "happy",
    "sad",
    "angry",
    "fear",
    "confused",
    "lust",
    "whisper",
    "shout",
)
ALLOWED_SOUND_TAGS: Tuple[str, ...] = ("LAUGH", "CRY", "SIGH", "COUGH")

# Regional South/Odia voices restricted from the latest expressive TTS tier (avoid upfront 400s).
UNSUPPORTED_LATEST_TTS_SPEAKERS: frozenset[str] = frozenset(
    {
        "darshan_kn_customer",
        "hamsa_kn_narration",
        "manjunath_kn_ivr",
        "prajwal_kn_narration",
        "sahana_kn_customer",
        "spoorthi_kn_customer",
        "yashas_kn_sales",
        "anagha_ml_companion",
        "midhun_ml_companion",
        "nimisha_ml_companion",
        "sreejith_ml_customer",
        "ashis_or_customer",
        "barsha_or_stories",
        "debasish_or_narration",
        "ipsita_or_customer",
        "jyotirmayee_or_edtech",
        "manas_or_customer",
        "niranjan_or_companion",
        "prasanta_or_documentary",
        "rashmita_or_companion",
        "snigdha_or_customer",
        "soumya_or_stories",
        "subhashree_or_customer",
        "arun_ta_customer",
        "ilango_ta_customer",
        "meenakshi_ta_narration",
        "nila_ta_customer",
        "senthil_ta_documentary",
        "thenmozhi_ta_customer",
        "bindu_te_customer",
        "charan_te_companion",
        "chiranjeevi_te_stories",
        "harika_te_stories_dramatic",
        "lavanya_te_narration",
        "mounika_te_narration",
        "raviteja_te_narration",
        "sravani_te_companion",
        "srinath_te_customer",
        "venkat_te_narration",
    }
)

_TAG_STRIP_RE = re.compile(
    r"</?(?:happy|sad|angry|fear|confused|lust|whisper|shout)\b[^>]*>|\[(?:LAUGH|CRY|SIGH|COUGH)\]",
    flags=re.IGNORECASE,
)
_DICT_ID_RE = re.compile(r"^p_[0-9a-fA-F]{8}$")

WORD_MISMATCH_VS_PRONUNCIATION_NOTE = (
    "Word mismatches reflect script vs ASR text differences (formatting, spelling, numbers, or ASR noise) "
    "and do not prove pronunciation errors. Use synchronized A/B playback and the human Pronunciation rating below to verify speech quality."
)

PreferenceChoice = Literal["narration", "tts", "tie"]
DiagnosisChoice = Literal[
    "word_mismatch_only",
    "pronunciation_issue_heard",
    "both_observed",
    "no_issues",
]


class TtsValidationError(ValueError):
    """Raised when TTS parameters, tags, character limits, or response audio are invalid."""


@dataclass(frozen=True)
class ValidatedTtsParams:
    """Validated TTS request settings adhering to the documented contract."""

    text: str
    language_code: str
    speaker: str
    pace: float = 1.0
    pitch: float = 0.0
    loudness: float = 1.0
    speech_sample_rate: int = 22050
    output_audio_codec: str = "wav"
    dict_id: Optional[str] = None


@dataclass(frozen=True)
class TtsSynthesisResult:
    """Session-isolated TTS output with honest timing, latency, and warning metadata."""

    script_text: str
    language_code: str
    speaker: str
    pace: float
    pitch: float
    loudness: float
    speech_sample_rate: int
    output_audio_codec: str
    audio_bytes: bytes
    audio_content_type: str
    duration_seconds: float
    char_count: int
    chunk_count: int
    latency_ms: Optional[float]
    latency_measured: bool
    request_ids: List[str]
    warnings: List[str]
    model_label: str = PUBLIC_TTS_DISPLAY_LABEL

    def to_metadata_dict(self) -> Dict[str, object]:
        return {
            "model_label": self.model_label,
            "script_text": self.script_text,
            "language_code": self.language_code,
            "speaker": self.speaker,
            "pace": self.pace,
            "pitch": self.pitch,
            "loudness": self.loudness,
            "speech_sample_rate": self.speech_sample_rate,
            "output_audio_codec": self.output_audio_codec,
            "duration_seconds": self.duration_seconds,
            "char_count": self.char_count,
            "chunk_count": self.chunk_count,
            "latency_ms": self.latency_ms,
            "latency_measured": self.latency_measured,
            "request_ids": list(self.request_ids),
            "warnings": list(self.warnings),
        }


class HumanTrackRating(pydantic.BaseModel):
    """Unfabricated human listening scores (1-5 or None when unrated)."""

    model_config = pydantic.ConfigDict(extra="forbid")

    naturalness: Optional[int] = pydantic.Field(default=None, ge=1, le=5)
    clarity: Optional[int] = pydantic.Field(default=None, ge=1, le=5)
    pronunciation: Optional[int] = pydantic.Field(default=None, ge=1, le=5)


class VoiceLabRatings(pydantic.BaseModel):
    """Per-session human quality ratings comparing existing narration (A) vs latest TTS (B)."""

    model_config = pydantic.ConfigDict(extra="forbid")

    track_a_narration: HumanTrackRating = pydantic.Field(default_factory=HumanTrackRating)
    track_b_tts: HumanTrackRating = pydantic.Field(default_factory=HumanTrackRating)
    preferred_output: Optional[PreferenceChoice] = None
    mismatch_diagnosis: Optional[DiagnosisChoice] = None
    pronunciation_notes: str = ""
    rated_at_iso: Optional[str] = None

    @pydantic.field_validator("pronunciation_notes")
    @classmethod
    def _trim_notes(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) > 1000:
            raise ValueError("Pronunciation notes must be 1000 characters or fewer.")
        return cleaned


def strip_documented_tts_tags(text: str) -> str:
    """Remove documented emotion/sound tags to verify spoken words exist."""
    return _TAG_STRIP_RE.sub(" ", text).strip()


def split_tts_text_chunks(text: str, *, max_chars: int = TTS_MAX_CHARS_PER_REQUEST) -> List[str]:
    """Split text cleanly along sentence boundaries so each request respects the 500-char limit."""
    cleaned = text.strip()
    if not cleaned:
        raise TtsValidationError("Script text cannot be empty.")
    if not strip_documented_tts_tags(cleaned):
        raise TtsValidationError(
            "Script text cannot contain only emotion/sound tags; add spoken words."
        )
    if len(cleaned) <= max_chars:
        return [cleaned]

    # Split after sentence-ending punctuation or line breaks while keeping punctuation attached.
    raw_sentences = [
        part.strip()
        for part in re.split(r"(?<=[।.!?])\s+|\n+", cleaned)
        if part.strip()
    ]
    chunks: List[str] = []
    current = ""

    def _flush() -> None:
        nonlocal current
        if current:
            chunks.append(current)
            current = ""

    for sentence in raw_sentences:
        if len(sentence) <= max_chars:
            candidate = f"{current} {sentence}".strip() if current else sentence
            if len(candidate) <= max_chars:
                current = candidate
            else:
                _flush()
                current = sentence
            continue

        _flush()
        words = sentence.split()
        word_buf = ""
        for word in words:
            if len(word) > max_chars:
                raise TtsValidationError(
                    f"Single word exceeds the {max_chars}-character per-request limit."
                )
            candidate = f"{word_buf} {word}".strip() if word_buf else word
            if len(candidate) <= max_chars:
                word_buf = candidate
            else:
                chunks.append(word_buf)
                word_buf = word
        if word_buf:
            current = word_buf

    _flush()
    return chunks


def validate_tts_params(
    *,
    text: str,
    language_code: str = "hi-IN",
    speaker: Optional[str] = None,
    pace: float = 1.0,
    pitch: float = 0.0,
    loudness: float = 1.0,
    speech_sample_rate: int = 22050,
    output_audio_codec: str = "wav",
    dict_id: Optional[str] = None,
) -> ValidatedTtsParams:
    """Validate TTS inputs strictly against documented ranges and limits."""
    cleaned_text = text.strip()
    if not cleaned_text:
        raise TtsValidationError("Script text cannot be empty.")
    if not strip_documented_tts_tags(cleaned_text):
        raise TtsValidationError(
            "Script text cannot contain only emotion/sound tags; include spoken words."
        )
    if language_code not in SUPPORTED_TTS_LANGUAGES:
        raise TtsValidationError(
            f"Unsupported language_code '{language_code}'. Supported: {', '.join(SUPPORTED_TTS_LANGUAGES)}."
        )

    resolved_speaker = (speaker or get_sarvam_tts_default_speaker()).strip()
    if not resolved_speaker:
        raise TtsValidationError("Speaker ID cannot be empty.")
    if resolved_speaker != resolved_speaker.lower():
        raise TtsValidationError(
            "Speaker IDs are case-sensitive and must be lowercase (e.g., roopa_hi_narration)."
        )
    if resolved_speaker in UNSUPPORTED_LATEST_TTS_SPEAKERS:
        raise TtsValidationError(
            f"Speaker '{resolved_speaker}' is not available for {PUBLIC_TTS_DISPLAY_LABEL}; choose a supported Hindi or Hinglish speaker."
        )

    if not 0.5 <= float(pace) <= 2.0:
        raise TtsValidationError("pace must be between 0.5 and 2.0.")
    if not -0.5 <= float(pitch) <= 0.5:
        raise TtsValidationError("pitch must be between -0.5 and 0.5.")
    if not 0.1 <= float(loudness) <= 2.5:
        raise TtsValidationError("loudness must be between 0.1 and 2.5.")

    sample_rate = int(speech_sample_rate)
    if sample_rate not in SUPPORTED_TTS_SAMPLE_RATES:
        raise TtsValidationError(
            f"speech_sample_rate must be one of {SUPPORTED_TTS_SAMPLE_RATES}."
        )

    codec = output_audio_codec.strip().lower()
    if codec not in SUPPORTED_TTS_CODECS:
        raise TtsValidationError(
            f"Unsupported output_audio_codec '{codec}'. Supported: {', '.join(SUPPORTED_TTS_CODECS)}."
        )
    if codec == "opus" and sample_rate not in OPUS_VALID_SAMPLE_RATES:
        raise TtsValidationError(
            "output_audio_codec 'opus' requires speech_sample_rate in (8000, 16000, 24000, 48000)."
        )

    clean_dict_id: Optional[str] = None
    if dict_id is not None and dict_id.strip():
        clean_dict_id = dict_id.strip()
        if not _DICT_ID_RE.match(clean_dict_id):
            raise TtsValidationError("dict_id must match format p_xxxxxxxx (8 hex characters).")

    chunks = split_tts_text_chunks(cleaned_text, max_chars=TTS_MAX_CHARS_PER_REQUEST)
    if len(chunks) > 1 and codec != "wav":
        raise TtsValidationError(
            f"Scripts over {TTS_MAX_CHARS_PER_REQUEST} characters require 'wav' output codec so clips can be stitched losslessly."
        )

    return ValidatedTtsParams(
        text=cleaned_text,
        language_code=language_code,
        speaker=resolved_speaker,
        pace=round(float(pace), 3),
        pitch=round(float(pitch), 3),
        loudness=round(float(loudness), 3),
        speech_sample_rate=sample_rate,
        output_audio_codec=codec,
        dict_id=clean_dict_id,
    )


def _concat_wav_segments(segments: Sequence[bytes]) -> bytes:
    """Concatenate one or more WAV audio payloads losslessly using stdlib wave."""
    if len(segments) == 1:
        return segments[0]

    frames: List[bytes] = []
    expected_params: Optional[Tuple[int, int, int, str, str]] = None
    for idx, raw in enumerate(segments):
        try:
            with wave.open(io.BytesIO(raw), "rb") as w_in:
                params = (
                    w_in.getnchannels(),
                    w_in.getsampwidth(),
                    w_in.getframerate(),
                    w_in.getcomptype(),
                    w_in.getcompname(),
                )
                if expected_params is None:
                    expected_params = params
                elif params[:3] != expected_params[:3]:
                    raise TtsValidationError(
                        f"Chunk {idx} WAV stream properties {params[:3]} did not match {expected_params[:3]}."
                    )
                frames.append(w_in.readframes(w_in.getnframes()))
        except wave.Error as exc:
            raise TtsValidationError("TTS response audio was not valid WAV PCM data.") from exc

    assert expected_params is not None
    out_buf = io.BytesIO()
    with wave.open(out_buf, "wb") as w_out:
        w_out.setnchannels(expected_params[0])
        w_out.setsampwidth(expected_params[1])
        w_out.setframerate(expected_params[2])
        for frame_bytes in frames:
            w_out.writeframes(frame_bytes)
    return out_buf.getvalue()


def _codec_content_type(codec: str) -> str:
    ext = f".{codec}"
    if ext in SUPPORTED_AUDIO_EXTENSIONS:
        return SUPPORTED_AUDIO_EXTENSIONS[ext]
    if codec == "linear16":
        return "audio/L16"
    return "application/octet-stream"


def synthesize_tts(
    *,
    params: ValidatedTtsParams,
    client: Optional[SarvamAI] = None,
    tts_model: Optional[str] = None,
) -> TtsSynthesisResult:
    """Synthesize speech via the `.env`-configured TTS model and measure actual wall-clock latency."""
    resolved_model = tts_model or get_sarvam_tts_model()
    sarvam_client = client if client is not None else create_sarvam_client(timeout=float(TTS_REQUEST_TIMEOUT_SECONDS))
    chunks = split_tts_text_chunks(params.text, max_chars=TTS_MAX_CHARS_PER_REQUEST)

    decoded_chunks: List[bytes] = []
    request_ids: List[str] = []
    warnings: List[str] = []

    t0 = time.perf_counter()
    for chunk_text in chunks:
        call_kwargs: Dict[str, object] = {
            "text": chunk_text,
            "language_code": params.language_code,
            "model": resolved_model,
            "speaker": params.speaker,
            "pace": params.pace,
            "pitch": params.pitch,
            "loudness": params.loudness,
            "speech_sample_rate": params.speech_sample_rate,
            "output_audio_codec": params.output_audio_codec,
            "request_options": {
                "timeout_in_seconds": TTS_REQUEST_TIMEOUT_SECONDS,
                "max_retries": 0,
            },
        }
        if params.dict_id:
            call_kwargs["dict_id"] = params.dict_id

        response = sarvam_client.text_to_speech.convert(**call_kwargs)
        req_id = getattr(response, "request_id", None)
        if req_id:
            request_ids.append(str(req_id))

        raw_warnings = getattr(response, "warnings", None)
        if isinstance(raw_warnings, list):
            for w in raw_warnings:
                cleaned_w = str(w).strip()
                if cleaned_w and resolved_model not in cleaned_w:
                    warnings.append(cleaned_w)
                elif cleaned_w:
                    warnings.append(cleaned_w.replace(resolved_model, "[tts-model]"))

        audios = getattr(response, "audios", None) or []
        if not audios:
            raise TtsValidationError("TTS response did not contain any encoded audio data.")
        try:
            decoded_chunks.append(base64.b64decode(audios[0], validate=True))
        except Exception as exc:
            raise TtsValidationError("TTS response audio was not valid base64 data.") from exc

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    combined_audio = _concat_wav_segments(decoded_chunks) if params.output_audio_codec == "wav" else decoded_chunks[0]
    filename = f"tts_output.{params.output_audio_codec}"
    try:
        duration_seconds = round(inspect_audio_duration(combined_audio, filename), 3)
    except Exception:
        # Fallback for raw headerless linear16/mulaw/alaw where container metadata is absent
        if params.output_audio_codec == "linear16" and params.speech_sample_rate > 0:
            duration_seconds = round(len(combined_audio) / float(params.speech_sample_rate * 2), 3)
        elif params.output_audio_codec in ("mulaw", "alaw") and params.speech_sample_rate > 0:
            duration_seconds = round(len(combined_audio) / float(params.speech_sample_rate), 3)
        else:
            raise

    return TtsSynthesisResult(
        script_text=params.text,
        language_code=params.language_code,
        speaker=params.speaker,
        pace=params.pace,
        pitch=params.pitch,
        loudness=params.loudness,
        speech_sample_rate=params.speech_sample_rate,
        output_audio_codec=params.output_audio_codec,
        audio_bytes=combined_audio,
        audio_content_type=_codec_content_type(params.output_audio_codec),
        duration_seconds=duration_seconds,
        char_count=len(params.text),
        chunk_count=len(chunks),
        latency_ms=latency_ms,
        latency_measured=True,
        request_ids=request_ids,
        warnings=warnings,
        model_label=PUBLIC_TTS_DISPLAY_LABEL,
    )


def verify_tts_audio_transcript(
    *,
    tts_result: TtsSynthesisResult,
    intended_script: Optional[str] = None,
    mode: str = "transcribe",
    client: Optional[SarvamAI] = None,
) -> Tuple[TranscriptionAnalysis, float]:
    """Run Saaras v4 word-timestamp STT on TTS output and measure real verification latency."""
    ext = f".{tts_result.output_audio_codec}"
    validated = validate_audio_bytes(
        tts_result.audio_bytes,
        f"voice_lab_tts{ext}",
        tts_result.audio_content_type,
    )
    script_to_check = (intended_script or tts_result.script_text).strip()
    stt_lang = tts_result.language_code if tts_result.language_code in ("hi-IN", "en-IN", "unknown") else "unknown"

    t0 = time.perf_counter()
    analysis = analyze_narration(
        intended_script=script_to_check,
        audio=validated,
        mode=mode,
        language_code=stt_lang,
        client=client,
    )
    verify_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return analysis, verify_latency_ms


def _index_intended_alignment(items: Sequence[AlignedToken]) -> Tuple[List[AlignedToken], List[AlignedToken]]:
    """Return one slot per ref_index plus any trailing extra tokens."""
    by_ref: Dict[int, AlignedToken] = {}
    extras: List[AlignedToken] = []
    for tok in items:
        if tok.ref_index is not None:
            by_ref[tok.ref_index] = tok
        else:
            extras.append(tok)
    ordered = [by_ref[idx] for idx in sorted(by_ref)]
    return ordered, extras


def build_voice_lab_payload(
    *,
    narration_analysis: Optional[TranscriptionAnalysis],
    has_narration_audio: bool,
    tts_result: Optional[TtsSynthesisResult],
    tts_analysis: Optional[TranscriptionAnalysis],
    tts_verify_latency_ms: Optional[float],
    ratings: VoiceLabRatings,
) -> Dict[str, object]:
    """Build sanitized A/B Voice Quality Lab JSON payload strictly per session."""
    narration_summary: Optional[Dict[str, object]] = None
    if narration_analysis is not None:
        narration_summary = {
            "available": has_narration_audio,
            "audio_url": "/api/session/audio" if has_narration_audio else None,
            "filename": narration_analysis.audio_filename,
            "duration_seconds": narration_analysis.audio_duration_seconds,
            "intended_script": narration_analysis.intended_script,
            "observed_transcript": narration_analysis.observed_transcript,
            "wer_percent": narration_analysis.alignment.metrics.wer_percent,
            "accuracy_percent": narration_analysis.alignment.metrics.accuracy_percent,
            "edit_distance": narration_analysis.alignment.metrics.edit_distance,
            "reference_words": narration_analysis.alignment.metrics.reference_words,
            "mismatch_count": len(narration_analysis.alignment.potential_issues),
        }

    tts_summary: Optional[Dict[str, object]] = None
    tts_analysis_dict: Optional[Dict[str, object]] = None
    if tts_result is not None:
        tts_summary = {
            **tts_result.to_metadata_dict(),
            "audio_url": "/api/voice-lab/audio",
            "verify_latency_ms": tts_verify_latency_ms,
            "verify_latency_measured": tts_verify_latency_ms is not None,
        }
    if tts_analysis is not None:
        tts_analysis_dict = tts_analysis.to_dict()

    duration_delta_seconds: Optional[float] = None
    if narration_analysis is not None and tts_result is not None:
        duration_delta_seconds = round(
            tts_result.duration_seconds - narration_analysis.audio_duration_seconds,
            3,
        )

    same_script_comparison: Optional[bool] = None
    tri_word_rows: List[Dict[str, object]] = []
    extra_track_a: List[Dict[str, object]] = []
    extra_track_b: List[Dict[str, object]] = []

    if narration_analysis is not None and tts_analysis is not None:
        norm_a = " ".join(
            normalize_word(w)
            for w in narration_analysis.intended_script.split()
            if normalize_word(w)
        )
        norm_b = " ".join(
            normalize_word(w)
            for w in tts_analysis.intended_script.split()
            if normalize_word(w)
        )
        same_script_comparison = bool(norm_a and norm_a == norm_b)

        if same_script_comparison:
            ref_a, ext_a = _index_intended_alignment(narration_analysis.alignment.items)
            ref_b, ext_b = _index_intended_alignment(tts_analysis.alignment.items)
            count = min(len(ref_a), len(ref_b))
            for idx in range(count):
                ta = ref_a[idx]
                tb = ref_b[idx]
                tri_word_rows.append(
                    {
                        "ref_index": idx,
                        "intended": ta.intended or tb.intended,
                        "narration": {
                            "status": ta.status,
                            "observed": ta.observed,
                            "start": ta.start,
                            "end": ta.end,
                            "nearest_spoken_anchor": ta.nearest_spoken_anchor,
                        },
                        "tts": {
                            "status": tb.status,
                            "observed": tb.observed,
                            "start": tb.start,
                            "end": tb.end,
                            "nearest_spoken_anchor": tb.nearest_spoken_anchor,
                        },
                        "differs_between_tracks": (
                            ta.observed_normalized != tb.observed_normalized
                            or ta.status != tb.status
                        ),
                    }
                )
            extra_track_a = [tok.to_dict() for tok in ext_a]
            extra_track_b = [tok.to_dict() for tok in ext_b]

    return {
        "tts_model_label": PUBLIC_TTS_DISPLAY_LABEL,
        "boundary_note": WORD_MISMATCH_VS_PRONUNCIATION_NOTE,
        "narration": narration_summary,
        "tts": tts_summary,
        "tts_analysis": tts_analysis_dict,
        "comparison": {
            "duration_delta_seconds": duration_delta_seconds,
            "same_script_comparison": same_script_comparison,
            "word_rows": tri_word_rows,
            "extra_narration_words": extra_track_a,
            "extra_tts_words": extra_track_b,
        },
        "ratings": ratings.model_dump(),
    }


def timestamp_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


BLIND_DIMENSIONS: Tuple[str, ...] = (
    "naturalness",
    "clarity",
    "pronunciation",
    "hinglish_fluency",
)


class BlindTrackRating(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    naturalness: int = pydantic.Field(ge=1, le=5)
    clarity: int = pydantic.Field(ge=1, le=5)
    pronunciation: int = pydantic.Field(ge=1, le=5)
    hinglish_fluency: int = pydantic.Field(ge=1, le=5)


class BlindVoteRequest(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    clip_1: BlindTrackRating
    clip_2: BlindTrackRating
    preferred: Literal["clip_1", "clip_2", "tie"]
    notes: str = pydantic.Field(default="", max_length=500)


class BlindDuplicateVoteError(ValueError):
    """Raised when a duplicate vote is submitted for an already-voted blind round."""


def compute_blind_pair_signature(track_a_bytes: bytes, track_b_bytes: bytes) -> str:
    """Compute a deterministic digest binding blind votes to the exact Track A + Track B audio pair."""
    h = hashlib.sha256()
    h.update(len(track_a_bytes).to_bytes(8, "big"))
    h.update(track_a_bytes)
    h.update(len(track_b_bytes).to_bytes(8, "big"))
    h.update(track_b_bytes)
    return h.hexdigest()


@dataclass
class BlindChallengeState:
    """Per-session randomized A/B assignment; identities remain hidden until a vote is saved."""

    clip_1_source: Literal["track_a", "track_b"]
    clip_2_source: Literal["track_a", "track_b"]
    revealed: bool = False
    pair_signature: str = ""
    votes: List[Dict[str, object]] = field(default_factory=list)


def start_blind_challenge(
    *,
    previous_votes: Optional[List[Dict[str, object]]] = None,
    pair_signature: str = "",
    rng_choice: Optional[object] = None,
) -> BlindChallengeState:
    """Randomly assign Track A and Track B to Clip 1 / Clip 2 without exposing source labels."""
    chooser = rng_choice if callable(rng_choice) else secrets.choice
    first, second = chooser([("track_a", "track_b"), ("track_b", "track_a")])
    return BlindChallengeState(
        clip_1_source=first,
        clip_2_source=second,
        revealed=False,
        pair_signature=pair_signature,
        votes=list(previous_votes or []),
    )


def record_blind_vote(state: BlindChallengeState, payload: BlindVoteRequest) -> BlindChallengeState:
    """Record a genuine listener vote, map blind ratings back to sources, and reveal identities."""
    if state.revealed:
        raise BlindDuplicateVoteError(
            "A vote has already been recorded for this blind round. Start a new round to vote again."
        )
    clip_1_scores = payload.clip_1.model_dump()
    clip_2_scores = payload.clip_2.model_dump()
    track_a_scores = clip_1_scores if state.clip_1_source == "track_a" else clip_2_scores
    track_b_scores = clip_1_scores if state.clip_1_source == "track_b" else clip_2_scores

    if payload.preferred == "tie":
        preferred_source = "tie"
    elif payload.preferred == "clip_1":
        preferred_source = state.clip_1_source
    else:
        preferred_source = state.clip_2_source

    state.votes.append(
        {
            "recorded_at": timestamp_now_iso(),
            "clip_1_source": state.clip_1_source,
            "clip_2_source": state.clip_2_source,
            "track_a": track_a_scores,
            "track_b": track_b_scores,
            "preferred_source": preferred_source,
            "notes": payload.notes.strip(),
        }
    )
    state.revealed = True
    return state


def build_blind_aggregate_report(votes: Sequence[Dict[str, object]]) -> Dict[str, object]:
    """Compute genuine aggregate means across recorded votes only; never fabricate scores."""
    count = len(votes)
    if count == 0:
        return {
            "total_votes": 0,
            "has_scores": False,
            "track_a_means": None,
            "track_b_means": None,
            "preferences": {"track_a": 0, "track_b": 0, "tie": 0},
            "note": "No blind listener votes recorded yet.",
        }

    def _means(track_key: str) -> Dict[str, float]:
        out: Dict[str, float] = {}
        for dim in BLIND_DIMENSIONS:
            vals = [float(v[track_key][dim]) for v in votes]  # type: ignore[index]
            out[dim] = round(sum(vals) / count, 2)
        return out

    prefs = {"track_a": 0, "track_b": 0, "tie": 0}
    for v in votes:
        p = str(v.get("preferred_source", "tie"))
        if p in prefs:
            prefs[p] += 1

    return {
        "total_votes": count,
        "has_scores": True,
        "track_a_means": _means("track_a"),
        "track_b_means": _means("track_b"),
        "preferences": prefs,
        "note": f"Aggregated from {count} genuine blind listener vote(s).",
    }


def serialize_blind_challenge(state: Optional[BlindChallengeState]) -> Dict[str, object]:
    """Serialize blind state, withholding source names/badges until revealed by voting."""
    if state is None:
        return {
            "started": False,
            "revealed": False,
            "clip_1_label": "Clip 1",
            "clip_2_label": "Clip 2",
            "clip_1_source": None,
            "clip_2_source": None,
            "report": build_blind_aggregate_report([]),
        }

    source_labels = {
        "track_a": "Existing Narration (Track A)",
        "track_b": f"Synthesized Audio ({PUBLIC_TTS_DISPLAY_LABEL})",
    }
    return {
        "started": True,
        "revealed": state.revealed,
        "clip_1_label": "Clip 1",
        "clip_2_label": "Clip 2",
        "clip_1_source": state.clip_1_source if state.revealed else None,
        "clip_2_source": state.clip_2_source if state.revealed else None,
        "clip_1_display": source_labels[state.clip_1_source] if state.revealed else "Hidden until vote",
        "clip_2_display": source_labels[state.clip_2_source] if state.revealed else "Hidden until vote",
        "report": build_blind_aggregate_report(state.votes),
    }

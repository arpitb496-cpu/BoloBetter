"""Sarvam AI Saaras v4 speech-to-text transcription and analysis orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

from sarvamai import SarvamAI

from .alignment import AlignmentResult, align_scripts
from .audio import ValidatedAudio
from .meaning_check import assess_alignment_meaning
from .normalization import NormalizedWord, tokenize_script, tokenize_stt_words
from .sarvam_client import create_sarvam_client
from .srt import export_observed_srt

SAARAS_V4_MODEL = "saaras:v4"
SUPPORTED_WORD_TIMESTAMP_MODES: Tuple[str, ...] = ("transcribe", "codemix", "verbatim", "translit")
SUPPORTED_LANGUAGE_CODES: Tuple[str, ...] = (
    "hi-IN",
    "en-IN",
    "unknown",
    "bn-IN",
    "gu-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "od-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
    "as-IN",
    "ur-IN",
    "ne-IN",
    "kok-IN",
    "ks-IN",
    "sd-IN",
    "sa-IN",
    "sat-IN",
    "mni-IN",
    "brx-IN",
    "mai-IN",
    "doi-IN",
)


@dataclass(frozen=True)
class TranscriptionAnalysis:
    """Complete Phase 1 result combining Saaras v4 STT, alignment, WER, and observed SRT."""

    request_id: Optional[str]
    model: str
    mode: str
    requested_language_code: str
    detected_language_code: Optional[str]
    language_probability: Optional[float]
    audio_filename: str
    audio_duration_seconds: float
    intended_script: str
    observed_transcript: str
    observed_words: Sequence[NormalizedWord]
    alignment: AlignmentResult
    srt_text: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "request_id": self.request_id,
            "model": self.model,
            "mode": self.mode,
            "requested_language_code": self.requested_language_code,
            "detected_language_code": self.detected_language_code,
            "language_probability": self.language_probability,
            "audio_filename": self.audio_filename,
            "audio_duration_seconds": self.audio_duration_seconds,
            "intended_script": self.intended_script,
            "observed_transcript": self.observed_transcript,
            "observed_words": [
                {
                    "text": w.raw,
                    "normalized": w.normalized,
                    "start": w.start,
                    "end": w.end,
                }
                for w in self.observed_words
            ],
            "alignment": self.alignment.to_dict(),
            "meaning_assessment": assess_alignment_meaning(self.alignment),
            "srt_text": self.srt_text,
        }


def analyze_narration(
    *,
    intended_script: str,
    audio: ValidatedAudio,
    mode: str = "transcribe",
    language_code: str = "hi-IN",
    client: Optional[SarvamAI] = None,
    timeout_seconds: Optional[float] = None,
) -> TranscriptionAnalysis:
    """Transcribe <=30s audio via Saaras v4 with word timestamps and align against intended script."""
    if not intended_script.strip():
        raise ValueError("Intended script cannot be empty.")
    if mode not in SUPPORTED_WORD_TIMESTAMP_MODES:
        raise ValueError(
            f"Unsupported mode '{mode}' for Saaras v4 word timestamps. "
            f"Choose one of: {', '.join(SUPPORTED_WORD_TIMESTAMP_MODES)}."
        )
    if language_code == "or-IN":
        raise ValueError(
            "Unsupported language_code 'or-IN' for Saaras v4 REST speech-to-text. "
            "Use 'od-IN' for Odia on REST speech-to-text (while 'or-IN' applies only to Realtime STT/Dictate/Dubbing)."
        )
    if language_code not in SUPPORTED_LANGUAGE_CODES:
        raise ValueError(
            f"Unsupported language_code '{language_code}'. "
            f"Choose one of: {', '.join(SUPPORTED_LANGUAGE_CODES)}."
        )

    ref_tokens = tokenize_script(intended_script)
    if not ref_tokens or not any(ch.isalnum() for word in ref_tokens for ch in word.normalized):
        raise ValueError("Intended script must contain at least one word.")

    sarvam_client = client if client is not None else create_sarvam_client()
    request_options: Dict[str, object] = {"max_retries": 0}
    if timeout_seconds is not None:
        request_options["timeout_in_seconds"] = int(max(1, round(timeout_seconds)))
    response = sarvam_client.speech_to_text.transcribe(
        file=(audio.filename, audio.data, audio.content_type),
        model=SAARAS_V4_MODEL,
        mode=mode,
        language_code=language_code,
        timestamp_granularity="word",
        request_options=request_options,
    )

    observed_transcript = (response.transcript or "").strip()
    hyp_tokens = tokenize_stt_words(response.words, fallback_transcript=observed_transcript)

    alignment = align_scripts(ref_tokens, hyp_tokens)
    srt_text = export_observed_srt(hyp_tokens)

    return TranscriptionAnalysis(
        request_id=getattr(response, "request_id", None),
        model=SAARAS_V4_MODEL,
        mode=mode,
        requested_language_code=language_code,
        detected_language_code=getattr(response, "language_code", None),
        language_probability=getattr(response, "language_probability", None),
        audio_filename=audio.filename,
        audio_duration_seconds=audio.duration_seconds,
        intended_script=intended_script,
        observed_transcript=observed_transcript,
        observed_words=hyp_tokens,
        alignment=alignment,
        srt_text=srt_text,
    )

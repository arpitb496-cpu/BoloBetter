"""Sarvam Dictate integration for optional voice-to-script drafting in BoloBetter."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from sarvamai import SarvamAI

from .audio import MAX_AUDIO_SECONDS, ValidatedAudio
from .errors import redact_sensitive_text
from .sarvam_client import create_sarvam_client

DICTATE_RATE_INR_PER_MIN = 0.50
MAX_DICTATE_VOCAB_ENTRIES = 25
MAX_DICTATE_VOCAB_WORD_CHARS = 64
MAX_DICTATE_SOUNDS_LIKE_PER_ENTRY = 5
MAX_DICTATE_VOCAB_DESC_CHARS = 200
MAX_DICTATE_STYLE_RULES_CHARS = 2000

DICTATE_LANGUAGE_CODES: Tuple[str, ...] = (
    "hi-IN",
    "en-IN",
    "auto",
    "bn-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "or-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
    "gu-IN",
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
DICTATE_MODES: Tuple[str, ...] = ("codemix", "transcribe", "verbatim", "translit")
DICTATE_STYLE_PRESETS: Tuple[str, ...] = ("clean", "light", "none")


class DictateValidationError(ValueError):
    """Raised when Dictate options, audio bounds, or custom vocabulary entries fail validation."""


class DictateError(RuntimeError):
    """Raised when Sarvam Dictate API fails unexpectedly or returns an unusable response."""


def estimate_dictate_cost_inr(duration_seconds: float) -> float:
    """Estimate Dictate clip charges at ₹0.50/min excluding GST."""
    bounded = max(0.0, float(duration_seconds))
    return round((bounded / 60.0) * DICTATE_RATE_INR_PER_MIN, 4)


def validate_dictate_options(
    *,
    language_code: str = "hi-IN",
    mode: str = "codemix",
    preset: str = "clean",
    style_rules: Optional[str] = None,
) -> Tuple[str, str, str, Optional[str]]:
    """Validate `language_code`, `mode`, `style.preset`, and optional `style.rules` locally."""
    cleaned_lang = (language_code or "").strip() or "hi-IN"
    if cleaned_lang == "unknown":
        cleaned_lang = "auto"
    if cleaned_lang == "od-IN":
        raise DictateValidationError(
            "Unsupported language_code 'od-IN' for Sarvam Dictate. Use 'or-IN' for Odia in Dictate."
        )
    if cleaned_lang not in DICTATE_LANGUAGE_CODES:
        raise DictateValidationError(
            f"Unsupported language_code '{cleaned_lang}' for Sarvam Dictate. "
            "Use hi-IN, en-IN, auto, or a documented Dictate Indian language code."
        )

    cleaned_mode = (mode or "").strip() or "codemix"
    if cleaned_mode not in DICTATE_MODES:
        raise DictateValidationError(
            f"Unsupported Dictate mode '{cleaned_mode}'. Choose one of: {', '.join(DICTATE_MODES)}."
        )

    cleaned_preset = (preset or "").strip() or "clean"
    if cleaned_preset not in DICTATE_STYLE_PRESETS:
        raise DictateValidationError(
            f"Unsupported Dictate style preset '{cleaned_preset}'. Choose clean, light, or none."
        )

    cleaned_rules: Optional[str] = None
    if style_rules is not None:
        stripped_rules = style_rules.strip()
        if stripped_rules:
            if len(stripped_rules) > MAX_DICTATE_STYLE_RULES_CHARS:
                raise DictateValidationError(
                    f"Dictate style rules exceed {MAX_DICTATE_STYLE_RULES_CHARS} characters."
                )
            cleaned_rules = stripped_rules

    return cleaned_lang, cleaned_mode, cleaned_preset, cleaned_rules


def parse_dictate_vocabulary(raw_vocab: Optional[str]) -> List[Dict[str, object]]:
    """Parse optional custom vocabulary (comma/newline terms or JSON entry list) with SDK checks."""
    text = (raw_vocab or "").strip()
    if not text:
        return []

    entries: List[Dict[str, object]] = []
    if text.startswith("["):
        try:
            loaded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DictateValidationError("Vocabulary JSON list is invalid.") from exc
        if not isinstance(loaded, list):
            raise DictateValidationError("Vocabulary JSON must be an array of term objects.")
        for item in loaded:
            if isinstance(item, str):
                word = item.strip()
                if word:
                    entries.append({"word": word})
                continue
            if not isinstance(item, dict):
                raise DictateValidationError("Each vocabulary entry must be an object or string.")
            word = str(item.get("word") or "").strip()
            if not word:
                raise DictateValidationError("Each vocabulary entry must include a non-empty 'word'.")
            entry: Dict[str, object] = {"word": word}
            if item.get("sounds_like") is not None:
                raw_sl = item["sounds_like"]
                if not isinstance(raw_sl, list):
                    raise DictateValidationError("Vocabulary 'sounds_like' must be a list of strings.")
                cleaned_sl = [str(s).strip() for s in raw_sl if str(s).strip()]
                if len(cleaned_sl) > MAX_DICTATE_SOUNDS_LIKE_PER_ENTRY:
                    raise DictateValidationError(
                        f"Vocabulary entry '{word}' exceeds {MAX_DICTATE_SOUNDS_LIKE_PER_ENTRY} sounds_like hints."
                    )
                for hint in cleaned_sl:
                    if len(hint) > MAX_DICTATE_VOCAB_WORD_CHARS:
                        raise DictateValidationError(
                            f"Vocabulary sounds_like hint '{hint}' exceeds {MAX_DICTATE_VOCAB_WORD_CHARS} chars."
                        )
                if cleaned_sl:
                    entry["sounds_like"] = cleaned_sl
            if item.get("description") is not None:
                desc = str(item["description"]).strip()
                if desc:
                    if len(desc) > MAX_DICTATE_VOCAB_DESC_CHARS:
                        raise DictateValidationError(
                            f"Vocabulary description for '{word}' exceeds {MAX_DICTATE_VOCAB_DESC_CHARS} chars."
                        )
                    entry["description"] = desc
            entries.append(entry)
    else:
        seen_words = set()
        for raw_token in re.split(r"[,;\n]+", text):
            word = " ".join(raw_token.split()).strip()
            if not word:
                continue
            if word in seen_words:
                continue
            seen_words.add(word)
            entries.append({"word": word})

    if len(entries) > MAX_DICTATE_VOCAB_ENTRIES:
        raise DictateValidationError(
            f"At most {MAX_DICTATE_VOCAB_ENTRIES} custom vocabulary entries are allowed."
        )

    # Enforce Dictate SDK constraint: unique sounds_like across distinct words.
    sounds_like_owner: Dict[str, str] = {}
    for entry in entries:
        word = str(entry["word"])
        if len(word) > MAX_DICTATE_VOCAB_WORD_CHARS:
            raise DictateValidationError(
                f"Vocabulary term '{word}' exceeds {MAX_DICTATE_VOCAB_WORD_CHARS} characters."
            )
        for hint in entry.get("sounds_like") or []:
            key = str(hint).strip().lower()
            prev_word = sounds_like_owner.get(key)
            if prev_word is not None and prev_word != word:
                raise DictateValidationError(
                    f"sounds_like hint '{hint}' cannot be shared by both '{prev_word}' and '{word}'."
                )
            sounds_like_owner[key] = word

    return entries


@dataclass(frozen=True)
class DictateDraftResult:
    """Preserved Dictate clip response keeping raw ASR separate from the cleaned draft."""

    request_id: str
    model: str
    filename: str
    language_code: str
    mode: str
    preset: str
    vocabulary_count: int
    audio_duration_seconds: float
    words_count: int
    raw_transcript: str
    cleaned_transcript: str
    draft_text: str
    is_empty: bool
    degraded: bool
    degraded_reason: Optional[str]
    corrections: List[Dict[str, str]]
    usage: Dict[str, Optional[float]]
    estimated_cost_inr: float
    latency_ms: float
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return {
            "request_id": self.request_id,
            "model": self.model,
            "filename": self.filename,
            "language_code": self.language_code,
            "mode": self.mode,
            "preset": self.preset,
            "vocabulary_count": self.vocabulary_count,
            "audio_duration_seconds": self.audio_duration_seconds,
            "words_count": self.words_count,
            "raw_transcript": self.raw_transcript,
            "cleaned_transcript": self.cleaned_transcript,
            "draft_text": self.draft_text,
            "is_empty": self.is_empty,
            "degraded": self.degraded,
            "degraded_reason": self.degraded_reason,
            "corrections": list(self.corrections),
            "usage": dict(self.usage),
            "estimated_cost_inr": self.estimated_cost_inr,
            "pricing_note": "₹0.50/min excluding GST from prepaid credits (degraded clips not billed per Sarvam Dictate docs).",
            "latency_ms": self.latency_ms,
            "warnings": list(self.warnings),
            "subtitle_timing_available": False,
            "distinction_note": (
                "Drafting only: Dictate produces editable script prose without word timestamps or "
                "pronunciation verdicts. Use Check your voiceover against the script (Saaras v4) for "
                "timestamped subtitle alignment."
            ),
        }


def draft_script_from_voice(
    *,
    audio: ValidatedAudio,
    language_code: str = "hi-IN",
    mode: str = "codemix",
    preset: str = "clean",
    vocabulary: Optional[str] = None,
    style_rules: Optional[str] = None,
    client: Optional[SarvamAI] = None,
) -> DictateDraftResult:
    """Run genuine `client.dictate.transcribe` (`max_retries=0`) to draft editable script prose."""
    if audio.duration_seconds > MAX_AUDIO_SECONDS:
        raise DictateValidationError(
            f"Audio duration is {audio.duration_seconds:.2f}s, exceeding Dictate clip limit of {MAX_AUDIO_SECONDS:.0f}s."
        )

    resolved_lang, resolved_mode, resolved_preset, resolved_rules = validate_dictate_options(
        language_code=language_code,
        mode=mode,
        preset=preset,
        style_rules=style_rules,
    )
    vocab_entries = parse_dictate_vocabulary(vocabulary)

    style_payload: Dict[str, object] = {"preset": resolved_preset}
    if resolved_rules:
        style_payload["rules"] = resolved_rules

    sarvam_client = client if client is not None else create_sarvam_client(timeout=60.0)
    call_kwargs: Dict[str, object] = {
        "file": (audio.filename, audio.data, audio.content_type),
        "language_code": resolved_lang,
        "mode": resolved_mode,
        "style": style_payload,
        "request_options": {"timeout_in_seconds": 60, "max_retries": 0},
    }
    if vocab_entries:
        call_kwargs["vocabulary"] = vocab_entries

    t0 = time.perf_counter()
    resp = sarvam_client.dictate.transcribe(**call_kwargs)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if resp is None:
        raise DictateError("Sarvam Dictate returned an empty response object.")

    def _get(obj: object, attr: str, default: object = None) -> object:
        if isinstance(obj, dict):
            return obj.get(attr, default)
        return getattr(obj, attr, default)

    raw_transcript = str(_get(resp, "transcript", "") or "").strip()
    cleaned_transcript = str(_get(resp, "text", "") or "").strip()
    raw_degraded = _get(resp, "degraded", None)
    degraded_reason = str(raw_degraded).strip() if raw_degraded is not None and str(raw_degraded).strip() else None
    degraded = degraded_reason is not None

    warnings: List[str] = []
    is_empty = (not raw_transcript) and (not cleaned_transcript)
    if is_empty:
        draft_text = ""
        warnings.append(
            "No speech was detected in this clip (Dictate returned an empty transcript). "
            "No words were invented and your main script was left unchanged."
        )
    elif degraded:
        draft_text = cleaned_transcript or raw_transcript
        warnings.append(
            f"Dictate clean finishing degraded ({degraded_reason}); showing the uncleaned raw "
            "transcript only without invented text (not billed per Sarvam Dictate docs). Review before applying."
        )
    elif not cleaned_transcript and raw_transcript:
        degraded = True
        degraded_reason = "empty_cleaned_text"
        draft_text = raw_transcript
        warnings.append(
            "Dictate returned an empty cleaned draft alongside the raw transcript; showing the "
            "uncleaned raw transcript instead without inventing text."
        )
    else:
        draft_text = cleaned_transcript

    raw_corrections = _get(resp, "corrections", None) or []
    corrections: List[Dict[str, str]] = []
    for c in raw_corrections:
        heard = str(_get(c, "heard", "") or "").strip()
        wrote = str(_get(c, "wrote", "") or "").strip()
        source = str(_get(c, "source", "") or "").strip()
        if heard or wrote:
            corrections.append({"heard": heard, "wrote": wrote, "source": source})

    usage_obj = _get(resp, "usage", None)
    usage_duration = _get(usage_obj, "audio_duration_s", None) if usage_obj is not None else None
    duration_for_cost = (
        float(usage_duration)
        if usage_duration is not None and float(usage_duration) > 0
        else audio.duration_seconds
    )
    words_val = _get(usage_obj, "words", None) if usage_obj is not None else None
    words_count = int(words_val) if words_val is not None else (len(raw_transcript.split()) if raw_transcript else 0)
    llm_in = _get(usage_obj, "llm_input_tokens", None) if usage_obj is not None else None
    llm_out = _get(usage_obj, "llm_output_tokens", None) if usage_obj is not None else None

    reported_lang = str(_get(resp, "language_code", "") or "").strip() or resolved_lang
    model_name = str(_get(resp, "model", "") or "").strip() or "dictate"
    req_id = redact_sensitive_text(str(_get(resp, "request_id", "") or "").strip())
    est_cost = 0.0 if degraded else estimate_dictate_cost_inr(duration_for_cost)

    return DictateDraftResult(
        request_id=req_id,
        model=model_name,
        filename=audio.filename,
        language_code=reported_lang,
        mode=resolved_mode,
        preset=resolved_preset,
        vocabulary_count=len(vocab_entries),
        audio_duration_seconds=round(duration_for_cost, 3),
        words_count=words_count,
        raw_transcript=raw_transcript,
        cleaned_transcript=cleaned_transcript,
        draft_text=draft_text,
        is_empty=is_empty,
        degraded=degraded,
        degraded_reason=degraded_reason,
        corrections=corrections,
        usage={
            "audio_duration_s": round(duration_for_cost, 3),
            "words": words_count,
            "llm_input_tokens": int(llm_in) if llm_in is not None else None,
            "llm_output_tokens": int(llm_out) if llm_out is not None else None,
        },
        estimated_cost_inr=est_cost,
        latency_ms=latency_ms,
        warnings=warnings,
    )

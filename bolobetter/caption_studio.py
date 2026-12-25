"""Phase 4 Multilingual Caption Studio: verified language capabilities, translation, and timestamp-preserving SRT export."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from sarvamai import SarvamAI

from .srt import ParsedSrtCue, format_srt_blocks, group_srt_cues_into_sentences, parse_srt_cues

TRANSLATE_REQUEST_TIMEOUT_SECONDS = 60

MAYURA_MODEL = "mayura:v1"
SARVAM_TRANSLATE_MODEL = "sarvam-translate:v1"

MAYURA_MAX_CHARS = 1000
SARVAM_TRANSLATE_MAX_CHARS = 2000

TRANSLATE_MODES: Tuple[str, ...] = (
    "formal",
    "modern-colloquial",
    "classic-colloquial",
    "code-mixed",
)
TRANSLATE_OUTPUT_SCRIPTS: Tuple[str, ...] = (
    "roman",
    "fully-native",
    "spoken-form-in-native",
)
TRANSLATE_NUMERALS_FORMATS: Tuple[str, ...] = ("international", "native")
TRANSLATE_SPEAKER_GENDERS: Tuple[str, ...] = ("Female", "Male")
TRANSLATE_UNITS: Tuple[str, ...] = ("cue", "sentence")

VerificationTier = Literal[
    "live_verified",
    "fixture_verified",
    "documented_untested",
    "unsupported",
]


@dataclass(frozen=True)
class LanguageCapability:
    """Verified per-language Sarvam API support and fixture/live testing state."""

    code: str
    name: str
    native_name: str
    script: str
    script_group: str
    saaras_v4_supported: bool
    mayura_supported: bool
    sarvam_translate_supported: bool
    tts_supported: bool
    compatible_tts_voices: Tuple[str, ...]
    tts_note: str
    stt_status: VerificationTier
    translate_status: VerificationTier
    tts_status: VerificationTier

    def to_dict(self) -> Dict[str, object]:
        return {
            "code": self.code,
            "name": self.name,
            "native_name": self.native_name,
            "script": self.script,
            "script_group": self.script_group,
            "saaras_v4_supported": self.saaras_v4_supported,
            "mayura_supported": self.mayura_supported,
            "sarvam_translate_supported": self.sarvam_translate_supported,
            "tts_supported": self.tts_supported,
            "compatible_tts_voices": list(self.compatible_tts_voices),
            "tts_note": self.tts_note,
            "stt_status": self.stt_status,
            "translate_status": self.translate_status,
            "tts_status": self.tts_status,
        }


# Verified against official docs:
# - /api/getting-started/supported-languages.md
# - /api-reference/text/translate-text.md
# - /api-reference/speech-to-text/transcribe.md
# - /api/api-guides-tutorials/text-to-speech/voices.md
LANGUAGE_REGISTRY: Tuple[LanguageCapability, ...] = (
    LanguageCapability(
        code="hi-IN",
        name="Hindi",
        native_name="हिन्दी",
        script="Devanagari",
        script_group="devanagari",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "roopa_hi_narration",
            "anand_hi_documentary",
            "anand_hi_news",
            "simran_hi_narration",
            "shreya_hi_news",
            "shruti_hi_edtech",
            "ratan_hi_documentary",
        ),
        tts_note="Hindi persona voices compatible across TTS tiers.",
        stt_status="live_verified",
        translate_status="fixture_verified",
        tts_status="live_verified",
    ),
    LanguageCapability(
        code="en-IN",
        name="English (India)",
        native_name="English",
        script="Latin",
        script_group="latin",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "aparna_en_companion",
            "shubh_en_narration",
            "simran_en_narration",
            "ishita_enhi_customer",
            "shubh_enhi_companion",
        ),
        tts_note="Indian English & code-mixed Hinglish personas compatible across TTS tiers.",
        stt_status="live_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="mr-IN",
        name="Marathi",
        native_name="मराठी",
        script="Devanagari",
        script_group="devanagari",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "mrunal_mr_narration",
            "neha_mr_narration",
            "ishita_mr_conversational",
            "soham_mr_narration",
        ),
        tts_note="Native Marathi persona voices compatible across TTS tiers.",
        stt_status="fixture_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="bn-IN",
        name="Bengali",
        native_name="বাংলা",
        script="Bengali",
        script_group="bengali",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "roopa_bn_conversational",
            "arnab_bn_conversation",
            "bimal_bn_suspense",
        ),
        tts_note="Native Bengali persona voices compatible across TTS tiers.",
        stt_status="fixture_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="gu-IN",
        name="Gujarati",
        native_name="ગુજરાતી",
        script="Gujarati",
        script_group="gujarati",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "bhavik_gu_conversation",
            "pooja_gu_conversational",
            "pooja_gu_customer",
        ),
        tts_note="Native Gujarati persona voices compatible across TTS tiers.",
        stt_status="fixture_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="pa-IN",
        name="Punjabi",
        native_name="ਪੰਜਾਬੀ",
        script="Gurmukhi",
        script_group="punjabi",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "harpreet_pa_narration",
            "anand_pa_conversation",
            "anand_pa_customer",
            "jaspal_pa_banking",
        ),
        tts_note="Native Punjabi persona voices compatible across TTS tiers.",
        stt_status="fixture_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="ta-IN",
        name="Tamil",
        native_name="தமிழ்",
        script="Tamil",
        script_group="south_indian",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "gokul_ta_narration",
            "vijay_ta_narration",
            "aravind_ta_ads",
            "aravind_ta_suspense",
        ),
        tts_note="Shared Tamil voices compatible across TTS tiers (6 Dec 2026 Tamil voices require Flash tier).",
        stt_status="fixture_verified",
        translate_status="live_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="te-IN",
        name="Telugu",
        native_name="తెలుగు",
        script="Telugu",
        script_group="south_indian",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "kavitha_te_narration",
            "kavitha_te_conversation",
            "pooja_te_conversation",
            "tarun_te_narration",
        ),
        tts_note="Shared Telugu voices compatible across TTS tiers (10 Dec 2026 Telugu voices require Flash tier).",
        stt_status="fixture_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="kn-IN",
        name="Kannada",
        native_name="ಕನ್ನಡ",
        script="Kannada",
        script_group="south_indian",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=(
            "suchitra_kn_narration",
            "chaitra_kn_narration",
            "chaitra_kn_conversation",
            "chetan_kn_conversation",
        ),
        tts_note="Shared Kannada voices compatible across TTS tiers (7 Dec 2026 Kannada voices require Flash tier).",
        stt_status="fixture_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="ml-IN",
        name="Malayalam",
        native_name="മലയാളം",
        script="Malayalam",
        script_group="south_indian",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=("roopa_hi_narration",),
        tts_note="Expressive TTS uses cross-lingual voices (e.g. roopa_hi_narration) with language_code='ml-IN'; native Malayalam voices are Flash-only.",
        stt_status="fixture_verified",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="od-IN",
        name="Odia",
        native_name="ଓଡ଼ିଆ",
        script="Odia",
        script_group="odia",
        saaras_v4_supported=True,
        mayura_supported=True,
        sarvam_translate_supported=True,
        tts_supported=True,
        compatible_tts_voices=("roopa_hi_narration",),
        tts_note="Must send language_code='od-IN' (not 'or-IN'). Expressive TTS uses cross-lingual voices; native Odia voices are Flash-only.",
        stt_status="documented_untested",
        translate_status="fixture_verified",
        tts_status="documented_untested",
    ),
    LanguageCapability(
        code="as-IN",
        name="Assamese",
        native_name="অসমীয়া",
        script="Bengali-Assamese",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Assamese; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="ur-IN",
        name="Urdu",
        native_name="اردو",
        script="Perso-Arabic",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Urdu; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="fixture_verified",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="ne-IN",
        name="Nepali",
        native_name="नेपाली",
        script="Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Nepali; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="kok-IN",
        name="Konkani",
        native_name="कोंकणी",
        script="Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Konkani; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="ks-IN",
        name="Kashmiri",
        native_name="کٲشُر",
        script="Perso-Arabic / Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Kashmiri; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="sd-IN",
        name="Sindhi",
        native_name="सिन्धी / سنڌي",
        script="Arabic / Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Sindhi; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="sa-IN",
        name="Sanskrit",
        native_name="संस्कृतम्",
        script="Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Sanskrit; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="sat-IN",
        name="Santali",
        native_name="ᱥᱟᱱᱛᱟᱲᱤ",
        script="Ol Chiki",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Santali; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="mni-IN",
        name="Manipuri",
        native_name="মৈতৈলোন্",
        script="Meitei Mayek",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Manipuri; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="brx-IN",
        name="Bodo",
        native_name="बड़ो",
        script="Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Bodo; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="mai-IN",
        name="Maithili",
        native_name="मैथिली",
        script="Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Maithili; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
    LanguageCapability(
        code="doi-IN",
        name="Dogri",
        native_name="डोगरी",
        script="Devanagari",
        script_group="extended_indic",
        saaras_v4_supported=True,
        mayura_supported=False,
        sarvam_translate_supported=True,
        tts_supported=False,
        compatible_tts_voices=(),
        tts_note="No Sarvam TTS support for Dogri; Sarvam-Translate formal mode only.",
        stt_status="documented_untested",
        translate_status="documented_untested",
        tts_status="unsupported",
    ),
)

LANGUAGE_BY_CODE: Dict[str, LanguageCapability] = {lang.code: lang for lang in LANGUAGE_REGISTRY}


class CaptionTranslationValidationError(ValueError):
    """Raised when translation options, source/target languages, or SRT cues fail validation."""


class CaptionBatchLineMismatchError(CaptionTranslationValidationError):
    """Raised when batch translation changes cue line count and per-cue fallback is disabled."""

    def __init__(
        self,
        message: str,
        *,
        expected_lines: int,
        returned_lines: int,
        raw_translated_text: str,
        request_id: Optional[str],
        latency_ms: float,
    ) -> None:
        super().__init__(message)
        self.expected_lines = expected_lines
        self.returned_lines = returned_lines
        self.raw_translated_text = raw_translated_text
        self.request_id = request_id
        self.latency_ms = latency_ms


@dataclass(frozen=True)
class TranslatedCaptionCue:
    """One translated caption cue preserving verbatim original SRT timestamps."""

    index: int
    start_srt: str
    end_srt: str
    original_text: str
    translated_text: str
    is_edited: bool = False
    source_cue_indices: Tuple[int, ...] = ()

    def to_dict(self) -> Dict[str, object]:
        return {
            "index": self.index,
            "start_srt": self.start_srt,
            "end_srt": self.end_srt,
            "original_text": self.original_text,
            "translated_text": self.translated_text,
            "is_edited": self.is_edited,
            "source_cue_indices": list(self.source_cue_indices) if self.source_cue_indices else [self.index],
        }


@dataclass(frozen=True)
class ValidatedTranslationOptions:
    """Validated translation request parameters verified against Sarvam's Translate contract."""

    source_language_code: str
    target_language_code: str
    model: str
    mode: str
    output_script: Optional[str]
    numerals_format: str
    speaker_gender: Optional[str]
    translation_unit: str = "cue"


@dataclass(frozen=True)
class MultilingualCaptionResult:
    """Complete Phase 4 translated SRT workspace state bound strictly to one session."""

    model: str
    source_language_code: str
    detected_source_language_code: str
    target_language_code: str
    mode: str
    output_script: Optional[str]
    numerals_format: str
    speaker_gender: Optional[str]
    cues: Tuple[TranslatedCaptionCue, ...]
    original_srt_text: str
    translated_srt_text: str
    request_ids: Tuple[str, ...]
    source_char_count: int
    api_call_count: int
    latency_ms: Optional[float]
    latency_measured: bool
    translation_unit: str = "cue"

    def to_dict(self) -> Dict[str, object]:
        target_cap = LANGUAGE_BY_CODE[self.target_language_code]
        return {
            "model": self.model,
            "translation_unit": self.translation_unit,
            "source_language_code": self.source_language_code,
            "detected_source_language_code": self.detected_source_language_code,
            "target_language_code": self.target_language_code,
            "target_language": target_cap.to_dict(),
            "mode": self.mode,
            "output_script": self.output_script,
            "numerals_format": self.numerals_format,
            "speaker_gender": self.speaker_gender,
            "cues": [c.to_dict() for c in self.cues],
            "original_srt_text": self.original_srt_text,
            "translated_srt_text": self.translated_srt_text,
            "request_ids": list(self.request_ids),
            "source_char_count": self.source_char_count,
            "api_call_count": self.api_call_count,
            "latency_ms": self.latency_ms,
            "latency_measured": self.latency_measured,
        }


def _check_odia_code(code: str, field_name: str) -> None:
    if code == "or-IN":
        raise CaptionTranslationValidationError(
            f"Unsupported {field_name} 'or-IN' for Text Translation. "
            "Use 'od-IN' for Odia on POST /translate, REST STT, and TTS ('or-IN' is only for Realtime STT/Dubbing/Doc Translation)."
        )


def validate_translation_options(
    *,
    source_language_code: str,
    target_language_code: str,
    model: str = "auto",
    mode: str = "formal",
    output_script: Optional[str] = None,
    numerals_format: str = "international",
    speaker_gender: Optional[str] = None,
    translation_unit: str = "cue",
) -> ValidatedTranslationOptions:
    """Validate translation model, language codes, mode, and transliteration parameters strictly."""
    src = source_language_code.strip()
    tgt = target_language_code.strip()

    _check_odia_code(src, "source_language_code")
    _check_odia_code(tgt, "target_language_code")

    if tgt not in LANGUAGE_BY_CODE:
        raise CaptionTranslationValidationError(
            f"Unsupported target_language_code '{tgt}'. Select a supported Sarvam language code."
        )
    if src != "auto" and src not in LANGUAGE_BY_CODE:
        raise CaptionTranslationValidationError(
            f"Unsupported source_language_code '{src}'. Use 'auto' or a supported Sarvam language code."
        )
    if src != "auto" and src == tgt:
        raise CaptionTranslationValidationError(
            f"Source language ({src}) and target language ({tgt}) are identical."
        )

    clean_mode = (mode or "formal").strip()
    if clean_mode not in TRANSLATE_MODES:
        raise CaptionTranslationValidationError(
            f"Unsupported mode '{clean_mode}'. Allowed: {', '.join(TRANSLATE_MODES)}."
        )

    clean_script = output_script.strip() if isinstance(output_script, str) and output_script.strip() else None
    if clean_script is not None and clean_script not in TRANSLATE_OUTPUT_SCRIPTS:
        raise CaptionTranslationValidationError(
            f"Unsupported output_script '{clean_script}'. Allowed: {', '.join(TRANSLATE_OUTPUT_SCRIPTS)}."
        )

    clean_numerals = (numerals_format or "international").strip()
    if clean_numerals not in TRANSLATE_NUMERALS_FORMATS:
        raise CaptionTranslationValidationError(
            f"Unsupported numerals_format '{clean_numerals}'. Allowed: {', '.join(TRANSLATE_NUMERALS_FORMATS)}."
        )

    clean_gender = speaker_gender.strip() if isinstance(speaker_gender, str) and speaker_gender.strip() else None
    if clean_gender is not None and clean_gender not in TRANSLATE_SPEAKER_GENDERS:
        raise CaptionTranslationValidationError(
            f"Unsupported speaker_gender '{clean_gender}'. Allowed: {', '.join(TRANSLATE_SPEAKER_GENDERS)}."
        )

    clean_unit = (translation_unit or "cue").strip()
    if clean_unit not in TRANSLATE_UNITS:
        raise CaptionTranslationValidationError(
            f"Unsupported translation_unit '{clean_unit}'. Allowed: {', '.join(TRANSLATE_UNITS)}."
        )

    tgt_cap = LANGUAGE_BY_CODE[tgt]
    src_cap = LANGUAGE_BY_CODE[src] if src != "auto" else None

    requested_model = (model or "auto").strip()
    if requested_model not in ("auto", MAYURA_MODEL, SARVAM_TRANSLATE_MODEL):
        raise CaptionTranslationValidationError(
            f"Unsupported translation model '{requested_model}'. Use 'auto', '{MAYURA_MODEL}', or '{SARVAM_TRANSLATE_MODEL}'."
        )

    mayura_compatible = tgt_cap.mayura_supported and (src_cap is None or src_cap.mayura_supported)

    if requested_model == MAYURA_MODEL:
        if not tgt_cap.mayura_supported:
            raise CaptionTranslationValidationError(
                f"{tgt_cap.name} ({tgt}) is not supported by {MAYURA_MODEL}. "
                f"Switch model to '{SARVAM_TRANSLATE_MODEL}' with mode='formal'."
            )
        if src_cap is not None and not src_cap.mayura_supported:
            raise CaptionTranslationValidationError(
                f"Source language {src_cap.name} ({src}) is not supported by {MAYURA_MODEL}. "
                f"Use '{SARVAM_TRANSLATE_MODEL}' in formal mode."
            )
        resolved_model = MAYURA_MODEL
    elif requested_model == SARVAM_TRANSLATE_MODEL:
        resolved_model = SARVAM_TRANSLATE_MODEL
    else:
        resolved_model = MAYURA_MODEL if mayura_compatible else SARVAM_TRANSLATE_MODEL

    if resolved_model == SARVAM_TRANSLATE_MODEL:
        if src == "auto":
            raise CaptionTranslationValidationError(
                f"{SARVAM_TRANSLATE_MODEL} does not support source_language_code='auto'. Select an explicit source language (e.g. hi-IN)."
            )
        if clean_mode != "formal":
            raise CaptionTranslationValidationError(
                f"{SARVAM_TRANSLATE_MODEL} (required for {tgt_cap.name}) only supports mode='formal'; '{clean_mode}' is available only on {MAYURA_MODEL}."
            )
        if clean_script is not None:
            raise CaptionTranslationValidationError(
                f"{SARVAM_TRANSLATE_MODEL} does not support output_script='{clean_script}'; leave output_script empty."
            )

    return ValidatedTranslationOptions(
        source_language_code=src,
        target_language_code=tgt,
        model=resolved_model,
        mode=clean_mode,
        output_script=clean_script,
        numerals_format=clean_numerals,
        speaker_gender=clean_gender,
        translation_unit=clean_unit,
    )


def render_translated_srt(cues: Sequence[TranslatedCaptionCue]) -> str:
    """Render SRT text strictly preserving original cue index and timestamps."""
    parsed = [
        ParsedSrtCue(
            index=cue.index,
            start_srt=cue.start_srt,
            end_srt=cue.end_srt,
            text=cue.translated_text,
        )
        for cue in cues
    ]
    return format_srt_blocks(parsed)


def _group_cues_within_limit(cues: Sequence[ParsedSrtCue], max_chars: int) -> List[List[ParsedSrtCue]]:
    """Group SRT cues into batches whose newline-joined text stays within the model character limit."""
    batches: List[List[ParsedSrtCue]] = []
    current: List[ParsedSrtCue] = []
    current_len = 0

    for cue in cues:
        cue_len = len(cue.text)
        if cue_len > max_chars:
            raise CaptionTranslationValidationError(
                f"Subtitle cue {cue.index} ({cue_len} chars) exceeds the {max_chars}-char translation limit."
            )
        added_len = cue_len if not current else cue_len + 1  # +1 for '\n'
        if current and (current_len + added_len) > max_chars:
            batches.append(current)
            current = [cue]
            current_len = cue_len
        else:
            current.append(cue)
            current_len += added_len

    if current:
        batches.append(current)
    return batches


def translate_approved_cues(
    *,
    srt_text: str,
    options: ValidatedTranslationOptions,
    client: SarvamAI,
    allow_per_cue_fallback: bool = False,
) -> MultilingualCaptionResult:
    """Translate human-approved SRT cues using Mayura or Sarvam Translate while preserving exact cue timestamps."""
    source_cues = parse_srt_cues(srt_text)
    if not source_cues:
        raise CaptionTranslationValidationError(
            "No valid timed SRT cues are available to translate."
        )

    max_chars = MAYURA_MAX_CHARS if options.model == MAYURA_MODEL else SARVAM_TRANSLATE_MAX_CHARS

    def _call_translate(text_input: str) -> tuple[str, Optional[str], str]:
        kwargs: Dict[str, object] = {
            "input": text_input,
            "source_language_code": options.source_language_code,
            "target_language_code": options.target_language_code,
            "model": options.model,
            "mode": options.mode,
            "numerals_format": options.numerals_format,
            "request_options": {
                "timeout_in_seconds": TRANSLATE_REQUEST_TIMEOUT_SECONDS,
                "max_retries": 0,
            },
        }
        if options.output_script is not None:
            kwargs["output_script"] = options.output_script
        if options.speaker_gender is not None:
            kwargs["speaker_gender"] = options.speaker_gender

        resp = client.text.translate(**kwargs)
        req_id = getattr(resp, "request_id", None)
        out_text = (getattr(resp, "translated_text", "") or "").strip()
        detected_src = getattr(resp, "source_language_code", None) or options.source_language_code
        if not out_text:
            raise CaptionTranslationValidationError("Sarvam Translate returned an empty translation.")
        return out_text, (str(req_id) if req_id else None), str(detected_src)

    translated_cues: List[TranslatedCaptionCue] = []
    request_ids: List[str] = []
    detected_source = options.source_language_code
    api_calls = 0

    if options.translation_unit == "sentence":
        sentence_groups = group_srt_cues_into_sentences(source_cues)
        if not sentence_groups:
            raise CaptionTranslationValidationError(
                "No valid sentence-grouped SRT cues could be formed."
            )
        for group in sentence_groups:
            if len(group.text) > max_chars:
                raise CaptionTranslationValidationError(
                    f"Sentence group {group.index} ({len(group.text)} chars) exceeds the {max_chars}-char limit for {options.model}."
                )

        t0 = time.perf_counter()
        for group in sentence_groups:
            out_text, req_id, det_src = _call_translate(group.text)
            api_calls += 1
            if req_id:
                request_ids.append(req_id)
            detected_source = det_src
            translated_cues.append(
                TranslatedCaptionCue(
                    index=group.index,
                    start_srt=group.start_srt,
                    end_srt=group.end_srt,
                    original_text=group.text,
                    translated_text=" ".join(out_text.splitlines()).strip(),
                    is_edited=False,
                    source_cue_indices=group.source_cue_indices,
                )
            )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        cues_tuple = tuple(translated_cues)
        return MultilingualCaptionResult(
            model=options.model,
            translation_unit=options.translation_unit,
            source_language_code=options.source_language_code,
            detected_source_language_code=detected_source,
            target_language_code=options.target_language_code,
            mode=options.mode,
            output_script=options.output_script,
            numerals_format=options.numerals_format,
            speaker_gender=options.speaker_gender,
            cues=cues_tuple,
            original_srt_text=format_srt_blocks(source_cues),
            translated_srt_text=render_translated_srt(cues_tuple),
            request_ids=tuple(request_ids),
            source_char_count=sum(len(g.text) for g in sentence_groups),
            api_call_count=api_calls,
            latency_ms=latency_ms,
            latency_measured=True,
        )

    batches = _group_cues_within_limit(source_cues, max_chars=max_chars)
    t0 = time.perf_counter()
    for batch in batches:
        # Normalize multi-line cues cleanly before joining across cue boundaries.
        single_line_inputs = [" ".join(c.text.splitlines()).strip() for c in batch]
        joined_input = "\n".join(single_line_inputs)
        out_text, req_id, det_src = _call_translate(joined_input)
        api_calls += 1
        if req_id:
            request_ids.append(req_id)
        detected_source = det_src

        split_lines = [ln.strip() for ln in out_text.splitlines() if ln.strip()]
        if len(split_lines) == len(batch):
            for src_cue, trans_line in zip(batch, split_lines):
                translated_cues.append(
                    TranslatedCaptionCue(
                        index=src_cue.index,
                        start_srt=src_cue.start_srt,
                        end_srt=src_cue.end_srt,
                        original_text=src_cue.text,
                        translated_text=trans_line,
                        is_edited=False,
                        source_cue_indices=(src_cue.index,),
                    )
                )
        elif not allow_per_cue_fallback:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            raise CaptionBatchLineMismatchError(
                f"Batch translation returned {len(split_lines)} non-empty line(s) for {len(batch)} cue(s) "
                f"(request_id={req_id or 'none'}). Per-cue fallback is disabled so no extra API calls were made.",
                expected_lines=len(batch),
                returned_lines=len(split_lines),
                raw_translated_text=out_text,
                request_id=req_id,
                latency_ms=elapsed_ms,
            )
        else:
            # Batch newline count shifted during translation: translate individually per cue when opted in.
            for src_cue, cue_input in zip(batch, single_line_inputs):
                cue_out, cue_req_id, cue_det_src = _call_translate(cue_input)
                api_calls += 1
                if cue_req_id:
                    request_ids.append(cue_req_id)
                detected_source = cue_det_src
                translated_cues.append(
                    TranslatedCaptionCue(
                        index=src_cue.index,
                        start_srt=src_cue.start_srt,
                        end_srt=src_cue.end_srt,
                        original_text=src_cue.text,
                        translated_text=" ".join(cue_out.splitlines()).strip(),
                        is_edited=False,
                        source_cue_indices=(src_cue.index,),
                    )
                )

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    cues_tuple = tuple(translated_cues)
    return MultilingualCaptionResult(
        model=options.model,
        translation_unit=options.translation_unit,
        source_language_code=options.source_language_code,
        detected_source_language_code=detected_source,
        target_language_code=options.target_language_code,
        mode=options.mode,
        output_script=options.output_script,
        numerals_format=options.numerals_format,
        speaker_gender=options.speaker_gender,
        cues=cues_tuple,
        original_srt_text=format_srt_blocks(source_cues),
        translated_srt_text=render_translated_srt(cues_tuple),
        request_ids=tuple(request_ids),
        source_char_count=sum(len(c.text) for c in source_cues),
        api_call_count=api_calls,
        latency_ms=latency_ms,
        latency_measured=True,
    )


def apply_translated_cue_edits(
    existing: MultilingualCaptionResult,
    edits: Sequence[Tuple[int, str]],
) -> MultilingualCaptionResult:
    """Apply user manual edits to translated cues while keeping original SRT timestamps immutable."""
    if not edits:
        raise CaptionTranslationValidationError("Provide at least one cue edit.")

    edit_map: Dict[int, str] = {}
    for cue_index, new_text in edits:
        cleaned = new_text.strip()
        if not cleaned:
            raise CaptionTranslationValidationError(
                f"Cue {cue_index} translated text cannot be empty."
            )
        edit_map[cue_index] = cleaned

    valid_indices = {c.index for c in existing.cues}
    unknown = sorted(set(edit_map) - valid_indices)
    if unknown:
        raise CaptionTranslationValidationError(
            f"Unknown SRT cue index(es): {', '.join(map(str, unknown))}."
        )

    updated_cues = tuple(
        replace(
            cue,
            translated_text=edit_map[cue.index],
            is_edited=True,
        )
        if cue.index in edit_map
        else cue
        for cue in existing.cues
    )

    return replace(
        existing,
        cues=updated_cues,
        translated_srt_text=render_translated_srt(updated_cues),
    )

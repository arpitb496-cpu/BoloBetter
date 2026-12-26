"""Sarvam 105B structured mismatch review with strict JSON schema validation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Dict, List, Literal, Optional, Sequence, Tuple

import pydantic
from sarvamai import SarvamAI

from .alignment import AlignedToken, AlignmentResult

SARVAM_105B_MODEL = "sarvam-105b"

ReviewCategory = Literal[
    "orthographic_variant",
    "possible_transcription_mistake",
    "possible_genuinely_changed_word",
]
ConfidenceLevel = Literal["low", "medium", "high"]

DEFAULT_UNCERTAINTY_NOTE = (
    "ASR अकेले उच्चारण की त्रुटि साबित नहीं कर सकता; कृपया ऑडियो सुनकर पुष्टि करें।"
)

_FORBIDDEN_CERTAINTY_PHRASES = (
    "confirmed pronunciation error",
    "proven pronunciation error",
    "definitely mispronounced",
    "पक्की उच्चारण त्रुटि",
    "निश्चित उच्चारण गलती",
)


class ModelReviewValidationError(ValueError):
    """Raised when Sarvam 105B returns malformed, invalid, or incomplete JSON."""

    def __init__(self, message: str, *, request_id: Optional[str] = None) -> None:
        self.request_id = request_id
        full_msg = f"{message} [request_id={request_id}]" if request_id else message
        super().__init__(full_msg)


class _RawMismatchReview(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    issue_index: int
    category: ReviewCategory
    hindi_explanation: str
    suggested_caption_text: Optional[str] = None
    confidence: float
    confidence_label: ConfidenceLevel
    uncertainty_note: str

    @pydantic.field_validator("hindi_explanation", "uncertainty_note")
    @classmethod
    def _non_empty_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Review text fields must be non-empty.")
        return cleaned

    @pydantic.field_validator("confidence")
    @classmethod
    def _unit_confidence(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("Confidence must be between 0.0 and 1.0.")
        return round(float(value), 3)


class _RawReviewPayload(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    reviews: List[_RawMismatchReview]


@dataclass(frozen=True)
class MismatchReviewItem:
    """Validated Phase 2 review enriched with verified alignment & timestamp metadata."""

    issue_index: int
    status: str
    intended: Optional[str]
    observed: Optional[str]
    start: Optional[float]
    end: Optional[float]
    nearest_spoken_anchor: Optional[float]
    category: ReviewCategory
    hindi_explanation: str
    suggested_caption_text: Optional[str]
    confidence: float
    confidence_label: ConfidenceLevel
    uncertainty_note: str
    can_apply_to_timed_caption: bool

    def to_dict(self) -> Dict[str, object]:
        return {
            "issue_index": self.issue_index,
            "status": self.status,
            "intended": self.intended,
            "observed": self.observed,
            "start": self.start,
            "end": self.end,
            "nearest_spoken_anchor": self.nearest_spoken_anchor,
            "category": self.category,
            "hindi_explanation": self.hindi_explanation,
            "suggested_caption_text": self.suggested_caption_text,
            "confidence": self.confidence,
            "confidence_label": self.confidence_label,
            "uncertainty_note": self.uncertainty_note,
            "can_apply_to_timed_caption": self.can_apply_to_timed_caption,
        }


@dataclass(frozen=True)
class MismatchReviewResult:
    """Structured Phase 2 review output for all potential mismatches in an analysis."""

    model: str
    request_id: Optional[str]
    reviews: List[MismatchReviewItem]
    skipped_reason: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "model": self.model,
            "request_id": self.request_id,
            "reviews": [r.to_dict() for r in self.reviews],
            "skipped_reason": self.skipped_reason,
        }


def _extract_json_text(content: Optional[str], *, request_id: Optional[str] = None) -> str:
    if not content or not content.strip():
        raise ModelReviewValidationError(
            "Sarvam 105B returned empty content.", request_id=request_id
        )
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _sanitize_uncertainty_note(note: str) -> str:
    lowered = note.lower()
    if any(phrase in lowered for phrase in _FORBIDDEN_CERTAINTY_PHRASES):
        return DEFAULT_UNCERTAINTY_NOTE
    return note


def _sanitize_hindi_explanation(explanation: str) -> str:
    lowered = explanation.lower()
    if any(phrase in lowered for phrase in _FORBIDDEN_CERTAINTY_PHRASES):
        return (
            "स्क्रिप्ट और ट्रांसक्रिप्ट में संभावित अंतर दिखा है; "
            "कृपया ऑडियो सुनकर पुष्टि करें।"
        )
    return explanation


def _build_context_window(
    items: Sequence[AlignedToken],
    issue: AlignedToken,
    radius: int = 3,
) -> Tuple[str, str]:
    try:
        pos = items.index(issue)
    except ValueError:
        return "", ""
    left = max(0, pos - radius)
    right = min(len(items), pos + radius + 1)
    intended_ctx = " ".join(tok.intended for tok in items[left:right] if tok.intended)
    observed_ctx = " ".join(tok.observed for tok in items[left:right] if tok.observed)
    return intended_ctx, observed_ctx


def build_review_messages(
    *,
    intended_script: str,
    observed_transcript: str,
    alignment: AlignmentResult,
) -> List[Dict[str, str]]:
    """Build prompt messages with plain-text INPUT, separated OUTPUT format, and one example."""
    unrelated_example = json.dumps(
        {
            "reviews": [
                {
                    "issue_index": 0,
                    "category": "orthographic_variant",
                    "hindi_explanation": "यह केवल ह्रस्व और दीर्घ इ मात्रा की वर्तनी का अंतर है; बोलने में दोनों का उच्चारण समान रहता है।",
                    "suggested_caption_text": "वीडियो",
                    "confidence": 0.92,
                    "confidence_label": "high",
                    "uncertainty_note": "यह संभावित वर्तनी भेद है; ASR अकेले उच्चारण की गलती साबित नहीं कर सकता, कृपया ऑडियो सुनकर पुष्टि करें।",
                }
            ]
        },
        ensure_ascii=False,
    )

    system_prompt = (
        "You are BoloBetter AI's Hindi/Hinglish script-review assistant. "
        "Review word-level mismatches between a creator's intended script and a Saaras v4 ASR transcript.\n\n"
        "Categories (choose exactly one per mismatch):\n"
        "1. orthographic_variant: Equivalent spoken pronunciation/meaning with spelling or diacritic differences "
        "(e.g., Hindi chandrabindu vs anusvara, nukta, matra length, or Devanagari vs Latin/Hinglish spelling). "
        "For changed orthographic variants, set suggested_caption_text to the intended script word.\n"
        "2. possible_transcription_mistake: Likely ASR misrecognition, homophone confusion, or split/merged word.\n"
        "3. possible_genuinely_changed_word: Speaker may have changed a word, added an extra word/filler, "
        "or omitted a script word. NEVER claim a confirmed pronunciation error from ASR alone.\n\n"
        "OUTPUT FORMAT RULES (STRICT):\n"
        "- Respond ONLY with a valid JSON object matching the exact envelope {\"reviews\": [...]}.\n"
        "- Use zero-based issue_index values (0, 1, ...) matching the INPUT items.\n"
        "- Do NOT echo INPUT keys (such as status, intended, observed, start_seconds, end_seconds, local_context).\n"
        "- Each element inside \"reviews\" MUST contain ALL 7 required keys and no extra keys:\n"
        "  1) issue_index (integer, zero-based)\n"
        "  2) category (\"orthographic_variant\" | \"possible_transcription_mistake\" | \"possible_genuinely_changed_word\")\n"
        "  3) hindi_explanation (non-empty concise Hindi explanation in Devanagari)\n"
        "  4) suggested_caption_text (string replacement, \"\" only to remove an extra filler word, or null; always null if alignment_status is missing)\n"
        "  5) confidence (number between 0.0 and 1.0)\n"
        "  6) confidence_label (\"low\" | \"medium\" | \"high\")\n"
        "  7) uncertainty_note (non-empty Hindi note reminding that ASR alone cannot confirm pronunciation and audio review is needed)\n\n"
        "Example of a valid OUTPUT JSON for an unrelated sample (intended: वीडियो, observed: विडियो):\n"
        f"{unrelated_example}"
    )

    mismatch_blocks: List[str] = []
    for idx, issue in enumerate(alignment.potential_issues):
        ctx_intended, ctx_observed = _build_context_window(alignment.items, issue)
        timing_text = (
            f"{issue.start:.3f} to {issue.end:.3f}"
            if issue.start is not None and issue.end is not None
            else (
                f"untimed (nearest spoken anchor ~{issue.nearest_spoken_anchor:.3f}s)"
                if issue.nearest_spoken_anchor is not None
                else "untimed"
            )
        )
        mismatch_blocks.append(
            "\n".join(
                [
                    f"Item {idx}:",
                    f"  issue_index: {idx}",
                    f"  alignment_status: {issue.status}",
                    f"  intended_word: {issue.intended if issue.intended is not None else '(none)'}",
                    f"  observed_word: {issue.observed if issue.observed is not None else '(none)'}",
                    f"  spoken_window_seconds: {timing_text}",
                    f"  local_context_intended: {ctx_intended}",
                    f"  local_context_observed: {ctx_observed}",
                ]
            )
        )

    total = len(alignment.potential_issues)
    user_prompt = (
        "--- INPUT ---\n"
        f"Intended script:\n{intended_script}\n\n"
        f"Observed Saaras v4 transcript:\n{observed_transcript}\n\n"
        f"Mismatches to review ({total} item(s), zero-based issue_index 0 to {total - 1}):\n"
        + "\n\n".join(mismatch_blocks)
        + "\n\n--- REQUIRED OUTPUT ---\n"
        f"Return ONLY the JSON object {{\"reviews\": [...]}} containing {total} review object(s) "
        f"for zero-based issue_index 0..{total - 1} with all 7 required fields."
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def validate_and_merge_reviews(
    raw_content: Optional[str],
    *,
    potential_issues: Sequence[AlignedToken],
    request_id: Optional[str] = None,
) -> List[MismatchReviewItem]:
    """Parse and Pydantic-validate Sarvam 105B JSON output and merge verified timestamps."""
    json_text = _extract_json_text(raw_content, request_id=request_id)
    try:
        parsed_obj = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise ModelReviewValidationError(
            f"Sarvam 105B output was not valid JSON: {exc.msg}",
            request_id=request_id,
        ) from exc

    try:
        validated = _RawReviewPayload.model_validate(parsed_obj)
    except pydantic.ValidationError as exc:
        error_summary = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'root'}: {err['msg']}"
            for err in exc.errors()
        )
        raise ModelReviewValidationError(
            f"Sarvam 105B JSON failed schema validation ({len(exc.errors())} error(s)): {error_summary}",
            request_id=request_id,
        ) from exc

    seen_indices = set()
    by_index: Dict[int, _RawMismatchReview] = {}
    expected_count = len(potential_issues)

    for item in validated.reviews:
        if item.issue_index < 0 or item.issue_index >= expected_count:
            raise ModelReviewValidationError(
                f"Sarvam 105B returned out-of-range issue_index {item.issue_index}.",
                request_id=request_id,
            )
        if item.issue_index in seen_indices:
            raise ModelReviewValidationError(
                f"Sarvam 105B returned duplicate issue_index {item.issue_index}.",
                request_id=request_id,
            )
        seen_indices.add(item.issue_index)
        by_index[item.issue_index] = item

    if len(seen_indices) != expected_count:
        missing = sorted(set(range(expected_count)) - seen_indices)
        raise ModelReviewValidationError(
            f"Sarvam 105B omitted review entries for issue_index: {missing}.",
            request_id=request_id,
        )

    merged: List[MismatchReviewItem] = []
    for idx, issue in enumerate(potential_issues):
        raw = by_index[idx]
        has_verified_timing = (
            issue.hyp_index is not None and issue.start is not None and issue.end is not None
        )
        suggestion = raw.suggested_caption_text
        if suggestion is not None:
            suggestion = suggestion.strip()
        if not has_verified_timing:
            suggestion = None

        can_apply = has_verified_timing and suggestion is not None
        merged.append(
            MismatchReviewItem(
                issue_index=idx,
                status=issue.status,
                intended=issue.intended,
                observed=issue.observed,
                start=issue.start,
                end=issue.end,
                nearest_spoken_anchor=issue.nearest_spoken_anchor,
                category=raw.category,
                hindi_explanation=_sanitize_hindi_explanation(raw.hindi_explanation),
                suggested_caption_text=suggestion,
                confidence=raw.confidence,
                confidence_label=raw.confidence_label,
                uncertainty_note=_sanitize_uncertainty_note(raw.uncertainty_note),
                can_apply_to_timed_caption=can_apply,
            )
        )

    return merged


def review_mismatches(
    *,
    intended_script: str,
    observed_transcript: str,
    alignment: AlignmentResult,
    client: SarvamAI,
    timeout_seconds: int = 60,
) -> MismatchReviewResult:
    """Call Sarvam 105B once to classify and explain all mismatches for an aligned narration."""
    if not alignment.potential_issues:
        return MismatchReviewResult(
            model=SARVAM_105B_MODEL,
            request_id=None,
            reviews=[],
            skipped_reason="No mismatches detected; Sarvam 105B call skipped to save credits.",
        )

    messages = build_review_messages(
        intended_script=intended_script,
        observed_transcript=observed_transcript,
        alignment=alignment,
    )

    response = client.chat.completions_v2(
        model=SARVAM_105B_MODEL,
        messages=messages,
        response_format={"type": "json_object"},
        reasoning_effort=None,
        temperature=0.2,
        max_tokens=512,
        request_options={
            "timeout_in_seconds": int(max(1, timeout_seconds)),
            "max_retries": 0,
        },
    )

    request_id = getattr(response, "id", None)
    if not response.choices:
        raise ModelReviewValidationError(
            "Sarvam 105B returned no completion choices.", request_id=request_id
        )

    first_choice = response.choices[0]
    raw_content = getattr(first_choice.message, "content", None)
    if not raw_content and getattr(first_choice, "finish_reason", None) == "length":
        raise ModelReviewValidationError(
            "Sarvam 105B hit token limit before completing structured JSON output.",
            request_id=request_id,
        )

    reviews = validate_and_merge_reviews(
        raw_content,
        potential_issues=alignment.potential_issues,
        request_id=request_id,
    )

    return MismatchReviewResult(
        model=getattr(response, "model", SARVAM_105B_MODEL),
        request_id=request_id,
        reviews=reviews,
    )

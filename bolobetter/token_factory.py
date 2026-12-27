"""Local-only Token Factory 'Second Opinion' via documented /v2/chat/completions (open-weight models).

Disabled by default (`BOLOBETTER_TOKEN_FACTORY_ENABLED=false`). Returns a short structured
explanation and advisory human-review suggestion only — never applies automatic edits, and
deterministic numeric, currency, date, and negation findings always take precedence.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Dict, Mapping, Optional

import pydantic
from sarvamai import SarvamAI

from .alignment import AlignedToken
from .meaning_check import classify_issue_meaning
from .sarvam_client import create_sarvam_client

TOKEN_FACTORY_DEFAULT_MODEL = "glm5.3-flash"
SUPPORTED_OPEN_WEIGHT_MODELS = frozenset(
    {
        "glm5.3-flash",
        "glm5.3",
        "gemma4",
        "deepseekv4.1-flash-1017",
        "kimi-k3.1-pro",
        "qwen38-27b",
    }
)
DEFAULT_TOKEN_FACTORY_TIMEOUT_SECONDS = 30
MAX_CONTEXT_CHARS = 600
MAX_OUTPUT_TOKENS = 256


class TokenFactoryValidationError(ValueError):
    """Raised when a Token Factory v2 response is malformed or fails schema validation."""

    def __init__(self, message: str, *, request_id: Optional[str] = None) -> None:
        self.request_id = request_id
        super().__init__(message)


class _TokenFactorySchema(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")

    explanation: str = pydantic.Field(min_length=1, max_length=400)
    suggested_review: str = pydantic.Field(pattern="^(keep_transcript|use_script|listen_closely)$")
    confidence: float = pydantic.Field(ge=0.0, le=1.0)
    caution_note: str = pydantic.Field(min_length=1, max_length=300)


@dataclass(frozen=True)
class TokenFactorySecondOpinion:
    """Advisory Token Factory second opinion for a single flagged mismatch."""

    model: str
    issue_index: int
    explanation: str
    suggested_review: str
    confidence: float
    caution_note: str
    final_severity: str
    deterministic_category: str
    deterministic_precedence: bool
    request_id: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return {
            "model": self.model,
            "issue_index": self.issue_index,
            "explanation": self.explanation,
            "suggested_review": self.suggested_review,
            "confidence": round(self.confidence, 4),
            "caution_note": self.caution_note,
            "final_severity": self.final_severity,
            "deterministic_category": self.deterministic_category,
            "deterministic_precedence": self.deterministic_precedence,
            "auto_applied": False,
            "can_auto_correct": False,
            "request_id": self.request_id,
        }


def is_token_factory_enabled(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Token Factory Second Opinion is disabled by default unless explicitly enabled locally."""
    env = environ if environ is not None else os.environ
    raw = env.get("BOLOBETTER_TOKEN_FACTORY_ENABLED", "false").strip().lower()
    return raw in ("1", "true", "yes", "on")


def resolve_token_factory_model(environ: Optional[Mapping[str, str]] = None) -> str:
    env = environ if environ is not None else os.environ
    model = env.get("BOLOBETTER_TOKEN_FACTORY_MODEL", TOKEN_FACTORY_DEFAULT_MODEL).strip()
    if model not in SUPPORTED_OPEN_WEIGHT_MODELS:
        raise ValueError(
            f"Unsupported Token Factory open-weight model '{model}'. Allowed: {sorted(SUPPORTED_OPEN_WEIGHT_MODELS)}"
        )
    return model


def _extract_choice_content(response: object) -> TupleLikeContent:
    choices = getattr(response, "choices", None)
    if not choices:
        raise TokenFactoryValidationError("Token Factory v2 response contained no choices.")
    msg = getattr(choices[0], "message", None)
    content = getattr(msg, "content", None)
    if not isinstance(content, str) or not content.strip():
        raise TokenFactoryValidationError("Token Factory v2 response content was empty.")
    return content.strip()


TupleLikeContent = str


def request_second_opinion(
    *,
    intended_script: str,
    observed_transcript: str,
    issue: AlignedToken,
    issue_index: int,
    client: Optional[SarvamAI] = None,
    environ: Optional[Mapping[str, str]] = None,
    timeout_seconds: int = DEFAULT_TOKEN_FACTORY_TIMEOUT_SECONDS,
) -> TokenFactorySecondOpinion:
    """Call documented /v2/chat/completions once (max_retries=0) with deterministic precedence."""
    if not is_token_factory_enabled(environ):
        raise RuntimeError(
            "Token Factory Second Opinion is disabled by default (set BOLOBETTER_TOKEN_FACTORY_ENABLED=true locally)."
        )

    model = resolve_token_factory_model(environ)
    det = classify_issue_meaning(issue, issue_index=issue_index)
    active_client = client if client is not None else create_sarvam_client()

    prompt = (
        "You are assisting a Hindi/Hinglish video creator reviewing one subtitle mismatch.\n"
        "Never claim pronunciation errors from ASR alone. Never auto-edit subtitles.\n"
        "Return strict JSON matching:\n"
        '{"explanation": "<1-2 concise sentences>", "suggested_review": "keep_transcript"|"use_script"|"listen_closely", '
        '"confidence": 0.0-1.0, "caution_note": "<short reminder>"}\n\n'
        f"INTENDED_WORD: {issue.intended or '[none]'}\n"
        f"OBSERVED_WORD: {issue.observed or '[none]'}\n"
        f"STATUS: {issue.status}\n"
        f"DETERMINISTIC_CHECK: {det.severity} ({det.category})\n"
        f"SCRIPT_EXCERPT: {intended_script[:MAX_CONTEXT_CHARS]}\n"
        f"TRANSCRIPT_EXCERPT: {observed_transcript[:MAX_CONTEXT_CHARS]}"
    )

    response = active_client.chat.completions_v2(
        model=model,
        messages=[
            {
                "role": "system",
                "content": "Respond with valid JSON only. Keep explanations concise and non-diagnostic.",
            },
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        max_tokens=MAX_OUTPUT_TOKENS,
        temperature=0.2,
        request_options={
            "max_retries": 0,
            "timeout_in_seconds": timeout_seconds,
        },
    )

    req_id = getattr(response, "id", None)
    raw_content = _extract_choice_content(response)
    if raw_content.startswith("```"):
        raw_content = raw_content.strip("`").removeprefix("json").strip()

    try:
        parsed_json = json.loads(raw_content)
        validated = _TokenFactorySchema.model_validate(parsed_json)
    except Exception as exc:
        raise TokenFactoryValidationError(
            f"Malformed Token Factory JSON response ({type(exc).__name__}).",
            request_id=req_id,
        ) from exc

    # Deterministic numeric, currency, date, and negation findings always take precedence.
    deterministic_precedence = det.severity == "critical"
    final_severity = det.severity
    caution = validated.caution_note
    if deterministic_precedence and "listen" not in caution.lower():
        caution = f"{caution} Deterministic {det.category} rule took precedence."

    return TokenFactorySecondOpinion(
        model=model,
        issue_index=issue_index,
        explanation=validated.explanation.strip(),
        suggested_review=validated.suggested_review,
        confidence=float(validated.confidence),
        caution_note=caution.strip(),
        final_severity=final_severity,
        deterministic_category=det.category,
        deterministic_precedence=deterministic_precedence,
        request_id=req_id,
    )

"""Sarvam Prism Decisions API integration for structured mismatch severity scoring (Phase 8).

Default disabled (`BOLOBETTER_PRISM_ENABLED=false`). Returns advisory choice/score
probabilities only — never auto-corrects captions, and deterministic numeric, date,
currency, and negation findings always take precedence over model output.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence

from sarvamai import SarvamAI

from .alignment import AlignedToken, AlignmentResult
from .meaning_check import assess_alignment_meaning
from .sarvam_client import create_sarvam_client

SARVAM_PRISM_MODEL = "sarvam-prism"
DEFAULT_PRISM_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_PRISM_ITEMS = 8

_CHOICE_CRITERIA: Dict[str, Optional[str]] = {
    "harmless_variant": "Same spoken meaning; only Devanagari spelling, anusvara/nukta, or numeral/script formatting differs.",
    "check_wording": "General lexical or phrasing change that a creator should listen to in context.",
    "critical_meaning_change": "Changes numbers, currency amounts, dates/months, negation polarity, or core factual meaning.",
}

_SCORE_CRITERIA: Sequence[str] = (
    "1_ignore",
    "2_low",
    "3_medium",
    "4_high",
    "5_critical",
)


def is_prism_enabled(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Prism Decisions API is strictly disabled by default unless explicitly opted in."""
    env = environ if environ is not None else os.environ
    raw = env.get("BOLOBETTER_PRISM_ENABLED", "false").strip().lower()
    return raw in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class PrismAdvisoryItem:
    """Structured choice + score probabilities returned by Sarvam Prism for one mismatch."""

    issue_index: int
    choice: str
    confidence: float
    probabilities: Dict[str, float]
    score: float
    score_confidence: float
    score_probabilities: Dict[str, float]

    def to_dict(self) -> Dict[str, object]:
        return {
            "issue_index": self.issue_index,
            "model": SARVAM_PRISM_MODEL,
            "choice": self.choice,
            "confidence": round(self.confidence, 4),
            "probabilities": {k: round(float(v), 4) for k, v in self.probabilities.items()},
            "score": round(self.score, 2),
            "score_confidence": round(self.score_confidence, 4),
            "score_probabilities": {k: round(float(v), 4) for k, v in self.score_probabilities.items()},
            "auto_correction": None,
        }


def _build_prism_state(
    *,
    intended_script: str,
    observed_transcript: str,
    issue: AlignedToken,
    issue_index: int,
) -> str:
    payload = {
        "issue_index": issue_index,
        "status": issue.status,
        "intended_word": issue.intended or "",
        "observed_word": issue.observed or "",
        "intended_context": intended_script[:600],
        "observed_context": observed_transcript[:600],
        "note": "Classify subtitle mismatch impact only. ASR differences never prove pronunciation errors.",
    }
    return json.dumps(payload, ensure_ascii=False)


def evaluate_issue_with_prism(
    *,
    intended_script: str,
    observed_transcript: str,
    issue: AlignedToken,
    issue_index: int,
    client: Optional[SarvamAI] = None,
    timeout_seconds: float = DEFAULT_PRISM_TIMEOUT_SECONDS,
) -> PrismAdvisoryItem:
    """Query Sarvam Prism Decisions API once with max_retries=0 for structured probabilities."""
    active_client = client if client is not None else create_sarvam_client()
    state = _build_prism_state(
        intended_script=intended_script,
        observed_transcript=observed_transcript,
        issue=issue,
        issue_index=issue_index,
    )
    response = active_client.decisions.create(
        model=SARVAM_PRISM_MODEL,
        state=state,
        questions={
            "meaning_impact": {
                "type": "choice",
                "instructions": "Classify whether this transcript vs script mismatch changes meaning or is only orthographic.",
                "criteria": _CHOICE_CRITERIA,
            },
            "review_urgency": {
                "type": "score",
                "instructions": "Rate how urgently a Hindi/Hinglish video creator should review this mismatch before publishing.",
                "criteria": _SCORE_CRITERIA,
            },
        },
        request_options={
            "max_retries": 0,
            "timeout_in_seconds": timeout_seconds,
        },
    )

    answers = getattr(response, "answers", {}) or {}
    impact = answers["meaning_impact"]
    urgency = answers["review_urgency"]

    return PrismAdvisoryItem(
        issue_index=issue_index,
        choice=str(getattr(impact, "choice", "check_wording")),
        confidence=float(getattr(impact, "confidence", 0.0)),
        probabilities=dict(getattr(impact, "probabilities", {}) or {}),
        score=float(getattr(urgency, "score", 3.0)),
        score_confidence=float(getattr(urgency, "confidence", 0.0)),
        score_probabilities=dict(getattr(urgency, "probabilities", {}) or {}),
    )


def evaluate_alignment_with_prism(
    *,
    intended_script: str,
    observed_transcript: str,
    alignment: AlignmentResult,
    client: Optional[SarvamAI] = None,
    environ: Optional[Mapping[str, str]] = None,
    max_items: int = DEFAULT_MAX_PRISM_ITEMS,
    timeout_seconds: float = DEFAULT_PRISM_TIMEOUT_SECONDS,
) -> Dict[str, object]:
    """Run Prism advisories (when explicitly enabled) and merge with deterministic precedence."""
    if not is_prism_enabled(environ):
        raise RuntimeError(
            "Sarvam Prism Decisions API is disabled by default (set BOLOBETTER_PRISM_ENABLED=true to enable)."
        )

    advisories: List[Dict[str, object]] = []
    for idx, issue in enumerate(alignment.potential_issues[:max_items]):
        advisory = evaluate_issue_with_prism(
            intended_script=intended_script,
            observed_transcript=observed_transcript,
            issue=issue,
            issue_index=idx,
            client=client,
            timeout_seconds=timeout_seconds,
        )
        advisories.append(advisory.to_dict())

    return assess_alignment_meaning(
        alignment,
        prism_advisories=advisories,
        prism_enabled=True,
    )

"""Recorded Meghalaya demo loader using saved public results with zero live API calls."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from .alignment import AlignedToken, AlignmentMetrics, AlignmentResult
from .normalization import NormalizedWord
from .review import MismatchReviewItem
from .stt import TranscriptionAnalysis

DEMO_ASSETS_DIR = Path(__file__).resolve().parent / "demo_assets"
MEGHALAYA_DEMO_JSON = DEMO_ASSETS_DIR / "meghalaya_recorded_demo.json"
MEGHALAYA_SAMPLE_WAV = DEMO_ASSETS_DIR / "meghalaya_sample.wav"


@dataclass(frozen=True)
class RecordedDemoBundle:
    """Typed recorded demo package loaded from disk without calling Sarvam APIs."""

    demo_label: str
    analysis: TranscriptionAnalysis
    reviews: List[MismatchReviewItem]
    review_model: str
    review_request_id: Optional[str]
    audio_bytes: bytes
    audio_content_type: str = "audio/wav"


def _to_aligned_token(raw: dict) -> AlignedToken:
    return AlignedToken(
        status=raw["status"],
        intended=raw["intended"],
        observed=raw["observed"],
        intended_normalized=raw["intended_normalized"],
        observed_normalized=raw["observed_normalized"],
        start=raw["start"],
        end=raw["end"],
        nearest_spoken_anchor=raw["nearest_spoken_anchor"],
        ref_index=raw["ref_index"],
        hyp_index=raw["hyp_index"],
    )


def load_meghalaya_recorded_demo() -> RecordedDemoBundle:
    """Load the pre-saved Meghalaya Saaras v4 and Sarvam 105B demo bundle from disk."""
    payload = json.loads(MEGHALAYA_DEMO_JSON.read_text(encoding="utf-8"))
    raw_analysis = payload["analysis"]
    raw_review = payload["review"]

    observed_words = [
        NormalizedWord(
            raw=w["text"],
            normalized=w["normalized"],
            start=w["start"],
            end=w["end"],
        )
        for w in raw_analysis["observed_words"]
    ]
    alignment_raw = raw_analysis["alignment"]
    alignment = AlignmentResult(
        metrics=AlignmentMetrics(**alignment_raw["metrics"]),
        items=[_to_aligned_token(item) for item in alignment_raw["items"]],
        potential_issues=[_to_aligned_token(item) for item in alignment_raw["potential_issues"]],
        caution_note=alignment_raw["caution_note"],
    )
    analysis = TranscriptionAnalysis(
        request_id=raw_analysis["request_id"],
        model=raw_analysis["model"],
        mode=raw_analysis["mode"],
        requested_language_code=raw_analysis["requested_language_code"],
        detected_language_code=raw_analysis["detected_language_code"],
        language_probability=raw_analysis["language_probability"],
        audio_filename=raw_analysis["audio_filename"],
        audio_duration_seconds=raw_analysis["audio_duration_seconds"],
        intended_script=raw_analysis["intended_script"],
        observed_transcript=raw_analysis["observed_transcript"],
        observed_words=observed_words,
        alignment=alignment,
        srt_text=raw_analysis["srt_text"],
    )
    reviews = [
        MismatchReviewItem(
            issue_index=item["issue_index"],
            status=item["status"],
            intended=item["intended"],
            observed=item["observed"],
            start=item["start"],
            end=item["end"],
            nearest_spoken_anchor=item["nearest_spoken_anchor"],
            category=item["category"],
            hindi_explanation=item["hindi_explanation"],
            suggested_caption_text=item["suggested_caption_text"],
            confidence=item["confidence"],
            confidence_label=item["confidence_label"],
            uncertainty_note=item["uncertainty_note"],
            can_apply_to_timed_caption=item["can_apply_to_timed_caption"],
        )
        for item in raw_review["reviews"]
    ]

    return RecordedDemoBundle(
        demo_label=payload["demo_label"],
        analysis=analysis,
        reviews=reviews,
        review_model=raw_review["model"],
        review_request_id=raw_review.get("request_id"),
        audio_bytes=MEGHALAYA_SAMPLE_WAV.read_bytes(),
    )

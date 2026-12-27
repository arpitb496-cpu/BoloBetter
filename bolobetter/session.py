"""Bounded, TTL-expiring per-session memory store isolating uploaded audio, analysis, and Voice Lab state."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional

from .caption_studio import MultilingualCaptionResult
from .dubbing import DubbingResult
from .review import MismatchReviewItem
from .stt import TranscriptionAnalysis
from .voice_lab import BlindChallengeState, TtsSynthesisResult, VoiceLabRatings

SESSION_COOKIE_NAME = "bolobetter_session"
# "script" records the creator's own wording independently of any model suggestion.
DecisionStatus = Literal["pending", "accepted", "rejected", "script"]


@dataclass
class SessionData:
    """Private per-session workspace holding one creator's analysis, audio, reviews, and Voice Lab A/B state."""

    session_id: str
    created_at: float
    updated_at: float
    analysis: Optional[TranscriptionAnalysis] = None
    audio_bytes: Optional[bytes] = None
    audio_content_type: Optional[str] = None
    reviews: Optional[List[MismatchReviewItem]] = None
    review_model: Optional[str] = None
    review_request_id: Optional[str] = None
    review_skipped_reason: Optional[str] = None
    is_recorded_demo: bool = False
    demo_label: Optional[str] = None
    decisions: Dict[int, DecisionStatus] = field(default_factory=dict)
    voice_lab_tts: Optional[TtsSynthesisResult] = None
    voice_lab_tts_analysis: Optional[TranscriptionAnalysis] = None
    voice_lab_verify_latency_ms: Optional[float] = None
    voice_lab_ratings: VoiceLabRatings = field(default_factory=VoiceLabRatings)
    caption_studio: Optional[MultilingualCaptionResult] = None
    meaning_assessment: Optional[Dict[str, object]] = None
    blind_challenge: Optional[BlindChallengeState] = None
    second_opinions: Dict[int, Dict[str, object]] = field(default_factory=dict)
    dubbing_result: Optional[DubbingResult] = None
    dubbing_in_flight: bool = False


class SessionStore:
    """Thread-safe in-memory store ensuring uploads, reviews, and TTS clips stay isolated per session cookie."""

    def __init__(self, *, max_sessions: int = 32, ttl_seconds: float = 3600.0) -> None:
        self._max_sessions = max_sessions
        self._ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._sessions: Dict[str, SessionData] = {}

    def _prune_expired_locked(self, now: float) -> None:
        expired = [
            sid
            for sid, record in self._sessions.items()
            if (now - record.updated_at) > self._ttl_seconds
        ]
        for sid in expired:
            del self._sessions[sid]

    def _evict_oldest_if_full_locked(self) -> None:
        while len(self._sessions) >= self._max_sessions:
            oldest_sid = min(self._sessions, key=lambda sid: self._sessions[sid].updated_at)
            del self._sessions[oldest_sid]

    def get(self, session_id: Optional[str]) -> Optional[SessionData]:
        """Return an active session record or None if missing/expired."""
        if not session_id:
            return None
        now = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now)
            record = self._sessions.get(session_id)
            if record is not None:
                record.updated_at = now
            return record

    def get_or_create(self, session_id: Optional[str]) -> SessionData:
        """Fetch existing active session or mint a new cryptographically random session."""
        now = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now)
            if session_id and session_id in self._sessions:
                record = self._sessions[session_id]
                record.updated_at = now
                return record

            self._evict_oldest_if_full_locked()
            new_id = secrets.token_urlsafe(32)
            record = SessionData(session_id=new_id, created_at=now, updated_at=now)
            self._sessions[new_id] = record
            return record

    def save_analysis(
        self,
        session_id: Optional[str],
        *,
        analysis: TranscriptionAnalysis,
        audio_bytes: bytes,
        audio_content_type: str,
    ) -> SessionData:
        """Store analysis and private audio bytes strictly under one session ID."""
        record = self.get_or_create(session_id)
        with self._lock:
            record.updated_at = time.monotonic()
            record.analysis = analysis
            record.audio_bytes = audio_bytes
            record.audio_content_type = audio_content_type
            record.reviews = None
            record.review_model = None
            record.review_request_id = None
            record.review_skipped_reason = None
            record.is_recorded_demo = False
            record.demo_label = None
            record.decisions = {}
            record.caption_studio = None
            record.meaning_assessment = None
            record.blind_challenge = None
            record.second_opinions = {}
            record.dubbing_result = None
            record.dubbing_in_flight = False
        return record

    def save_recorded_demo(
        self,
        session_id: Optional[str],
        *,
        demo_label: str,
        analysis: TranscriptionAnalysis,
        audio_bytes: bytes,
        audio_content_type: str,
        reviews: List[MismatchReviewItem],
        model: str,
        request_id: Optional[str],
    ) -> SessionData:
        """Load pre-saved recorded demo data strictly into one caller's session."""
        record = self.get_or_create(session_id)
        with self._lock:
            record.updated_at = time.monotonic()
            record.analysis = analysis
            record.audio_bytes = audio_bytes
            record.audio_content_type = audio_content_type
            record.reviews = reviews
            record.review_model = model
            record.review_request_id = request_id
            record.review_skipped_reason = None
            record.is_recorded_demo = True
            record.demo_label = demo_label
            record.decisions = {item.issue_index: "pending" for item in reviews}
            record.voice_lab_tts = None
            record.voice_lab_tts_analysis = None
            record.voice_lab_verify_latency_ms = None
            record.voice_lab_ratings = VoiceLabRatings()
            record.caption_studio = None
            record.meaning_assessment = None
            record.blind_challenge = None
            record.second_opinions = {}
            record.dubbing_result = None
            record.dubbing_in_flight = False
        return record

    def save_reviews(
        self,
        session_id: str,
        *,
        reviews: List[MismatchReviewItem],
        model: str,
        request_id: Optional[str],
        skipped_reason: Optional[str] = None,
    ) -> SessionData:
        """Attach optional review notes without replacing prior human choices."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                raise KeyError("Session not found")
            record.updated_at = time.monotonic()
            record.reviews = reviews
            record.review_model = model
            record.review_request_id = request_id
            record.review_skipped_reason = skipped_reason
            for item in reviews:
                record.decisions.setdefault(item.issue_index, "pending")
            return record

    def save_meaning_assessment(
        self,
        session_id: str,
        meaning_assessment: Dict[str, object],
    ) -> SessionData:
        """Store Phase 8 deterministic + optional Prism meaning assessment per session."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None or record.analysis is None:
                raise KeyError("Session analysis not found")
            record.updated_at = time.monotonic()
            record.meaning_assessment = meaning_assessment
            return record

    def set_decision(
        self,
        session_id: str,
        *,
        issue_index: int,
        decision: DecisionStatus,
    ) -> SessionData:
        """Persist accept/reject/pending state for one mismatch inside the owning session."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None or record.analysis is None:
                raise KeyError("Session analysis not found")
            max_idx = len(record.analysis.alignment.potential_issues)
            if issue_index < 0 or issue_index >= max_idx:
                raise ValueError(f"Invalid issue_index {issue_index}.")
            issue = record.analysis.alignment.potential_issues[issue_index]
            if decision == "script" and (
                record.is_recorded_demo or issue.status not in ("changed", "extra")
                or issue.hyp_index is None or issue.start is None or issue.end is None
                or issue.end <= issue.start
            ):
                raise ValueError("Script edits require a timed word in the uploaded recording.")
            record.updated_at = time.monotonic()
            record.decisions[issue_index] = decision
            record.caption_studio = None
            return record

    def save_voice_lab_tts(
        self,
        session_id: Optional[str],
        *,
        tts_result: TtsSynthesisResult,
    ) -> SessionData:
        """Save generated TTS clip strictly into caller's session and reset stale TTS transcription/ratings."""
        record = self.get_or_create(session_id)
        with self._lock:
            record.updated_at = time.monotonic()
            record.voice_lab_tts = tts_result
            record.voice_lab_tts_analysis = None
            record.voice_lab_verify_latency_ms = None
            record.blind_challenge = None
            return record

    def save_voice_lab_tts_analysis(
        self,
        session_id: str,
        *,
        tts_analysis: TranscriptionAnalysis,
        verify_latency_ms: float,
    ) -> SessionData:
        """Attach Saaras v4 word-level transcript verification onto the session's TTS audio."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None or record.voice_lab_tts is None:
                raise KeyError("Session TTS output not found")
            record.updated_at = time.monotonic()
            record.voice_lab_tts_analysis = tts_analysis
            record.voice_lab_verify_latency_ms = verify_latency_ms
            return record

    def save_voice_lab_ratings(
        self,
        session_id: Optional[str],
        *,
        ratings: VoiceLabRatings,
    ) -> SessionData:
        """Save human evaluation scores/notes strictly inside caller's session."""
        record = self.get_or_create(session_id)
        with self._lock:
            record.updated_at = time.monotonic()
            record.voice_lab_ratings = ratings
            return record

    def save_caption_studio(
        self,
        session_id: str,
        *,
        result: MultilingualCaptionResult,
    ) -> SessionData:
        """Persist translated multilingual captions/edits strictly inside the caller's session."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None or record.analysis is None:
                raise KeyError("Session analysis not found")
            record.updated_at = time.monotonic()
            record.caption_studio = result
            return record

    def delete(self, session_id: Optional[str]) -> bool:
        """Remove a session and its cached audio, analysis, and Voice Lab state from memory."""
        if not session_id:
            return False
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

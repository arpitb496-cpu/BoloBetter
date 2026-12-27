"""Tests for Phase 9: custom audio caption choices, Blind Listening Challenge, and Token Factory Second Opinion."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from bolobetter.alignment import AlignedToken
from bolobetter.app import create_app
from bolobetter.public_custom import build_retention_disclosure
from bolobetter.token_factory import (
    TOKEN_FACTORY_DEFAULT_MODEL,
    TokenFactoryValidationError,
    is_token_factory_enabled,
    request_second_opinion,
)
from bolobetter.voice_lab import (
    BlindTrackRating,
    BlindVoteRequest,
    build_blind_aggregate_report,
    record_blind_vote,
    serialize_blind_challenge,
    start_blind_challenge,
)
from tests.test_audio import make_wav_bytes

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_retention_disclosure_matches_configured_quota_backend():
    pg_text = build_retention_disclosure(False, quota_backend="postgres")
    assert "Supabase Postgres" in pg_text
    assert "Redis" not in pg_text

    redis_text = build_retention_disclosure(False, quota_backend="redis")
    assert "Redis" in redis_text

    generic_text = build_retention_disclosure(False, quota_backend="")
    assert "configured durable quota database" in generic_text
    assert "Redis" not in generic_text


def test_public_app_js_enables_manual_choices_and_isolates_tamil_cues():
    js = (REPO_ROOT / "public" / "app.js").read_text(encoding="utf-8")
    assert "manualChoices: true" in js
    assert 'decision !== "accepted" && decision !== "script"' in js
    assert "activeReviewIsCustom" in js
    assert "Meghalaya Tamil cues are isolated" in js


def test_blind_challenge_randomization_reveal_after_vote_and_no_fabricated_scores():
    # Genuine empty report has zero fabricated scores
    empty_rep = build_blind_aggregate_report([])
    assert empty_rep["total_votes"] == 0
    assert empty_rep["has_scores"] is False
    assert empty_rep["track_a_means"] is None
    assert empty_rep["track_b_means"] is None

    # Deterministic A/B randomization verification
    s_ab = start_blind_challenge(rng_choice=lambda seq: seq[0])
    s_ba = start_blind_challenge(rng_choice=lambda seq: seq[1])
    assert (s_ab.clip_1_source, s_ab.clip_2_source) == ("track_a", "track_b")
    assert (s_ba.clip_1_source, s_ba.clip_2_source) == ("track_b", "track_a")

    # Identities stay hidden before vote
    hidden_payload = serialize_blind_challenge(s_ba)
    assert hidden_payload["revealed"] is False
    assert hidden_payload["clip_1_source"] is None
    assert hidden_payload["clip_2_source"] is None
    assert hidden_payload["clip_1_display"] == "Hidden until vote"
    assert hidden_payload["clip_2_display"] == "Hidden until vote"

    # Vote maps blind ratings back to actual tracks & reveals identities
    vote = BlindVoteRequest(
        clip_1=BlindTrackRating(naturalness=5, clarity=4, pronunciation=5, hinglish_fluency=4),
        clip_2=BlindTrackRating(naturalness=3, clarity=3, pronunciation=4, hinglish_fluency=3),
        preferred="clip_1",
        notes="Clip 1 sounded clearer.",
    )
    record_blind_vote(s_ba, vote)
    revealed_payload = serialize_blind_challenge(s_ba)
    assert revealed_payload["revealed"] is True
    assert revealed_payload["clip_1_source"] == "track_b"
    assert revealed_payload["clip_2_source"] == "track_a"
    rep = revealed_payload["report"]
    assert rep["total_votes"] == 1
    assert rep["has_scores"] is True
    assert rep["track_b_means"]["naturalness"] == 5.0
    assert rep["track_a_means"]["naturalness"] == 3.0
    assert rep["preferences"]["track_b"] == 1


def test_blind_challenge_http_endpoints_in_local_app():
    app = create_app()
    client = TestClient(app)

    # Empty report before any challenge
    r0 = client.get("/api/voice-lab/blind/report")
    assert r0.status_code == 200
    assert r0.json()["has_scores"] is False

    # Load recorded Meghalaya demo (Track A)
    client.post("/api/demo/meghalaya")
    # Without Track B loaded, starting blind challenge fails cleanly with 400
    r_no_b = client.post("/api/voice-lab/blind/start")
    assert r_no_b.status_code == 400


def test_token_factory_second_opinion_disabled_default_precedence_and_validation(monkeypatch):
    assert is_token_factory_enabled({}) is False
    monkeypatch.delenv("BOLOBETTER_TOKEN_FACTORY_ENABLED", raising=False)
    assert is_token_factory_enabled() is False

    class _FakeTfClient:
        def __init__(self, content: str, fail_exc: Exception | None = None) -> None:
            self.calls = []
            self._content = content
            self._fail_exc = fail_exc
            self.chat = SimpleNamespace(completions_v2=self._v2)
            self.speech_to_text = SimpleNamespace(transcribe=self._stt)

        @staticmethod
        def _stt(**kwargs):
            return SpeechToTextResponse.model_validate(
                {
                    "request_id": "req_tf_stt",
                    "transcript": "₹50,000 देना है",
                    "language_code": "hi-IN",
                    "language_probability": 0.99,
                    "words": [
                        {"text": "₹50,000", "start": 0.2, "end": 0.8},
                        {"text": "देना", "start": 0.9, "end": 1.2},
                        {"text": "है", "start": 1.3, "end": 1.5},
                    ],
                }
            )

        def _v2(self, **kwargs):
            self.calls.append(kwargs)
            if self._fail_exc is not None:
                raise self._fail_exc
            return SimpleNamespace(
                id="tf_req_1",
                choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))],
            )

    # 1. Disabled by default -> 503 and zero calls
    fake = _FakeTfClient(
        json.dumps(
            {
                "explanation": "Number shifted from 15,000 to 50,000.",
                "suggested_review": "listen_closely",
                "confidence": 0.88,
                "caution_note": "Verify numbers by listening.",
            }
        )
    )
    api_client = TestClient(create_app(client_factory=lambda: fake))
    api_client.post(
        "/api/analyze",
        data={"intended_script": "₹15,000 देना है", "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("tf.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    res_disabled = api_client.post("/api/second-opinion", json={"issue_index": 0})
    assert res_disabled.status_code == 503
    assert fake.calls == []

    # 2. Enabled -> uses documented completions_v2, glm5.3-flash, max_retries=0, no auto-edit, deterministic precedence
    monkeypatch.setenv("BOLOBETTER_TOKEN_FACTORY_ENABLED", "true")
    res_ok = api_client.post("/api/second-opinion", json={"issue_index": 0})
    assert res_ok.status_code == 200
    body = res_ok.json()
    op = body["second_opinion"]
    assert op["model"] == TOKEN_FACTORY_DEFAULT_MODEL == "glm5.3-flash"
    assert op["auto_applied"] is False
    assert op["can_auto_correct"] is False
    assert op["deterministic_precedence"] is True
    assert op["final_severity"] == "critical"
    assert fake.calls[0]["request_options"]["max_retries"] == 0
    assert fake.calls[0]["max_tokens"] == 256

    # 3. Malformed JSON fails validation cleanly with 502
    bad_client = _FakeTfClient("not json at all")
    issue = AlignedToken(
        status="changed",
        intended="₹15,000",
        observed="₹50,000",
        intended_normalized="15000",
        observed_normalized="50000",
        start=0.2,
        end=0.8,
        nearest_spoken_anchor=0.2,
        ref_index=0,
        hyp_index=0,
    )
    with pytest.raises(TokenFactoryValidationError):
        request_second_opinion(
            intended_script="₹15,000 देना है",
            observed_transcript="₹50,000 देना है",
            issue=issue,
            issue_index=0,
            client=bad_client,
            environ={"BOLOBETTER_TOKEN_FACTORY_ENABLED": "true"},
        )

    # 4. ApiError redacts SARVAM_API_KEY
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test_tf_secret_99999")
    err_client = _FakeTfClient(
        "",
        fail_exc=ApiError(status_code=503, body={"error": {"message": "Auth failed sk_test_tf_secret_99999"}}),
    )
    api_err = TestClient(create_app(client_factory=lambda: err_client))
    api_err.post(
        "/api/analyze",
        data={"intended_script": "₹15,000 देना है"},
        files={"audio_file": ("tf.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    res_err = api_err.post("/api/second-opinion", json={"issue_index": 0})
    assert res_err.status_code == 503
    assert "sk_test_tf_secret_99999" not in res_err.text


def test_blind_challenge_hardening_one_vote_per_round_no_defaults_and_clip_reset(monkeypatch):
    from bolobetter.voice_lab import BlindDuplicateVoteError

    # 1. HTML has no preselected rating/preference defaults and submit starts disabled
    html = (REPO_ROOT / "bolobetter" / "static" / "index.html").read_text(encoding="utf-8")
    for sel_id in [
        "vl-blind-1-nat",
        "vl-blind-1-cla",
        "vl-blind-1-pro",
        "vl-blind-1-hin",
        "vl-blind-2-nat",
        "vl-blind-2-cla",
        "vl-blind-2-pro",
        "vl-blind-2-hin",
        "vl-blind-pref",
    ]:
        assert f'id="{sel_id}"><option value="" selected>' in html or f'id="{sel_id}">\n                  <option value="" selected>' in html
    assert 'id="vl-blind-submit-btn" type="button" class="btn-primary" disabled>' in html

    # 2. Pure Python duplicate vote guard
    st = start_blind_challenge(pair_signature="sig_a", rng_choice=lambda seq: seq[0])
    vote_req = BlindVoteRequest(
        clip_1=BlindTrackRating(naturalness=4, clarity=4, pronunciation=4, hinglish_fluency=4),
        clip_2=BlindTrackRating(naturalness=3, clarity=3, pronunciation=3, hinglish_fluency=3),
        preferred="clip_1",
    )
    record_blind_vote(st, vote_req)
    with pytest.raises(BlindDuplicateVoteError):
        record_blind_vote(st, vote_req)

    # 3. End-to-end API: hidden before vote, reject incomplete vote, reject duplicate vote, isolate on clip change
    import base64
    from types import SimpleNamespace

    monkeypatch.setenv("SARVAM_API_KEY", "sk_test_blind_hardening")
    monkeypatch.setenv("SARVAM_TTS_MODEL", "sarvam-mock-tts")

    class _FakeBlindClient:
        class _STT:
            @staticmethod
            def transcribe(**_kwargs):
                return SpeechToTextResponse.model_validate(
                    {
                        "request_id": "req_blind_stt",
                        "transcript": "मेघालय में नदियां बहती हैं।",
                        "language_code": "hi-IN",
                        "language_probability": 0.99,
                        "words": [
                            {"text": "मेघालय", "start": 0.1, "end": 0.5},
                            {"text": "में", "start": 0.55, "end": 0.75},
                            {"text": "नदियां", "start": 0.8, "end": 1.2},
                            {"text": "बहती", "start": 1.25, "end": 1.65},
                            {"text": "हैं।", "start": 1.7, "end": 1.95},
                        ],
                    }
                )

        class _TTS:
            def __init__(self) -> None:
                self.calls = 0

            def convert(self, **_kwargs):
                self.calls += 1
                wav_b64 = base64.b64encode(make_wav_bytes(1.5 + 0.2 * self.calls)).decode("ascii")
                return SimpleNamespace(request_id=f"tts_{self.calls}", warnings=[], audios=[wav_b64])

        def __init__(self) -> None:
            self.speech_to_text = self._STT()
            self.text_to_speech = self._TTS()

    client = TestClient(create_app(client_factory=_FakeBlindClient))
    client.post(
        "/api/analyze",
        data={"intended_script": "मेघालय में नदियाँ बहती हैं।"},
        files={"audio_file": ("a.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    tts_r1 = client.post("/api/voice-lab/tts", json={"script_text": "मेघालय में नदियाँ बहती हैं।"})
    assert tts_r1.status_code == 200

    start_res = client.post("/api/voice-lab/blind/start")
    assert start_res.status_code == 200
    start_data = start_res.json()
    assert start_data["revealed"] is False
    assert start_data["clip_1_source"] is None
    assert start_data["clip_2_source"] is None
    assert start_data["clip_1_display"] == "Hidden until vote"
    assert start_data["clip_2_display"] == "Hidden until vote"

    # Incomplete / empty vote rejected
    bad_vote = client.post("/api/voice-lab/blind/vote", json={"clip_1": {}, "clip_2": {}, "preferred": ""})
    assert bad_vote.status_code == 422

    # Valid vote succeeds and reveals
    valid_payload = {
        "clip_1": {"naturalness": 5, "clarity": 4, "pronunciation": 5, "hinglish_fluency": 4},
        "clip_2": {"naturalness": 3, "clarity": 4, "pronunciation": 3, "hinglish_fluency": 4},
        "preferred": "clip_1",
    }
    vote_res = client.post("/api/voice-lab/blind/vote", json=valid_payload)
    assert vote_res.status_code == 200
    assert vote_res.json()["revealed"] is True
    assert vote_res.json()["report"]["total_votes"] == 1

    # Duplicate vote in same round rejected with 409
    dup_res = client.post("/api/voice-lab/blind/vote", json=valid_payload)
    assert dup_res.status_code == 409

    # Re-synthesizing Track B changes clip -> resets blind challenge & isolates report
    tts_r2 = client.post("/api/voice-lab/tts", json={"script_text": "मेघालय में नदियाँ तेज़ बहती हैं।"})
    assert tts_r2.status_code == 200
    rep_after_tts = client.get("/api/voice-lab/blind/report").json()
    assert rep_after_tts["total_votes"] == 0
    assert rep_after_tts["has_scores"] is False

    # Re-starting after Track B change does NOT inherit old votes
    start_res_2 = client.post("/api/voice-lab/blind/start").json()
    assert start_res_2["report"]["total_votes"] == 0


def test_second_opinion_uses_selected_issue_index_and_caches_server_and_client(monkeypatch):
    monkeypatch.setenv("BOLOBETTER_TOKEN_FACTORY_ENABLED", "true")
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test_tf_cache")

    class _CountingTfClient:
        class _STT:
            @staticmethod
            def transcribe(**_kwargs):
                return SpeechToTextResponse.model_validate(
                    {
                        "request_id": "req_tf_multi",
                        "transcript": "मेघालय में नदियां धीरे बहती हैं।",
                        "language_code": "hi-IN",
                        "language_probability": 0.99,
                        "words": [
                            {"text": "मेघालय", "start": 0.1, "end": 0.5},
                            {"text": "में", "start": 0.55, "end": 0.7},
                            {"text": "नदियां", "start": 0.8, "end": 1.2},
                            {"text": "धीरे", "start": 1.25, "end": 1.6},
                            {"text": "बहती", "start": 1.65, "end": 2.0},
                            {"text": "हैं।", "start": 2.05, "end": 2.3},
                        ],
                    }
                )

        class _Chat:
            def __init__(self) -> None:
                self.calls = 0

            def completions_v2(self, **_kwargs):
                self.calls += 1
                from types import SimpleNamespace

                payload = json.dumps(
                    {
                        "explanation": "यह दूसरे शब्द का अंतर है।",
                        "suggested_review": "listen_closely",
                        "confidence": 0.82,
                        "caution_note": "ऑडियो सुनकर पुष्टि करें।",
                    },
                    ensure_ascii=False,
                )
                return SimpleNamespace(
                    id=f"tf_req_{self.calls}",
                    choices=[SimpleNamespace(message=SimpleNamespace(content=payload))],
                )

        def __init__(self) -> None:
            self.speech_to_text = self._STT()
            self.chat = self._Chat()

    fake_client = _CountingTfClient()
    api = TestClient(create_app(client_factory=lambda: fake_client))
    api.post(
        "/api/analyze",
        data={"intended_script": "मेघालय में नदियाँ तेज़ बहती हैं।"},
        files={"audio_file": ("multi.wav", make_wav_bytes(2.5), "audio/wav")},
    )

    # Request issue_index=1 (second mismatch: तेज़ vs धीरे)
    r1 = api.post("/api/second-opinion", json={"issue_index": 1})
    assert r1.status_code == 200
    assert r1.json()["second_opinion"]["issue_index"] == 1
    assert r1.json()["cached"] is False
    assert fake_client.chat.calls == 1

    # Duplicate request for issue_index=1 returns cached=True with zero extra model calls
    r2 = api.post("/api/second-opinion", json={"issue_index": 1})
    assert r2.status_code == 200
    assert r2.json()["cached"] is True
    assert fake_client.chat.calls == 1

    # Frontend wires active issue index + client-side cache
    static_js = (REPO_ROOT / "bolobetter" / "static" / "app.js").read_text(encoding="utf-8")
    assert "getCurrentIssueIndex()" in static_js
    assert "secondOpinionsByIssue" in static_js
    assert "bolobetter:issue-selected" in static_js

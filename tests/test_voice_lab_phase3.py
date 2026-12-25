"""Phase 3 Voice Quality Lab fixture tests (no live API calls, no private secrets)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from bolobetter.app import create_app
from bolobetter.session import SessionStore
from bolobetter.voice_lab import WORD_MISMATCH_VS_PRONUNCIATION_NOTE
from bolobetter.voice_lab_suite import VOICE_LAB_TEST_SUITE
from tests.test_audio import make_wav_bytes

SENTINEL_PRIVATE_MODEL = "sentinel-private-tts-model-id"
SENTINEL_API_KEY = "sk_sentinel_do_not_expose_987654"


class FakeTextToSpeech:
    def __init__(self, *, wav_bytes: bytes, warnings=None, error=None):
        self.wav_bytes = wav_bytes
        self.warnings = warnings
        self.error = error
        self.calls = []

    def convert(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(
            request_id=f"tts-req-{len(self.calls)}",
            audios=[base64.b64encode(self.wav_bytes).decode("ascii")],
            warnings=self.warnings,
        )


class FakeSpeechToTextForVoiceLab:
    def __init__(self, responses=None, error=None):
        self.responses = list(responses or [])
        self.error = error
        self.calls = []

    def transcribe(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("Unexpected Saaras v4 call with empty fixture queue")
        return self.responses.pop(0)


class FakePhase3Client:
    def __init__(self, *, tts_wav_bytes: bytes, tts_warnings=None, tts_error=None, stt_responses=None):
        self.text_to_speech = FakeTextToSpeech(
            wav_bytes=tts_wav_bytes,
            warnings=tts_warnings,
            error=tts_error,
        )
        self.speech_to_text = FakeSpeechToTextForVoiceLab(responses=stt_responses)


def _stt_response_from_words(words_text: list[str], request_id: str = "stt-vl-1") -> SpeechToTextResponse:
    words_payload = []
    for idx, word in enumerate(words_text):
        start = round(0.10 + idx * 0.32, 3)
        end = round(start + 0.25, 3)
        words_payload.append({"text": word, "start": start, "end": end})
    return SpeechToTextResponse.model_validate(
        {
            "request_id": request_id,
            "transcript": " ".join(words_text),
            "language_code": "hi-IN",
            "language_probability": 0.99,
            "words": words_payload,
        }
    )


def test_private_tts_model_loaded_from_env_and_never_exposed(monkeypatch, tmp_path):
    monkeypatch.setattr("bolobetter.sarvam_client.DEFAULT_ENV_PATH", tmp_path / "missing.env")
    monkeypatch.setenv("SARVAM_API_KEY", SENTINEL_API_KEY)
    monkeypatch.delenv("SARVAM_TTS_MODEL", raising=False)

    fake_client = FakePhase3Client(tts_wav_bytes=make_wav_bytes(2.0))
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    # Missing model fails cleanly without exposing secret expectations
    res_missing = client.get("/api/health")
    assert res_missing.status_code == 200
    assert res_missing.json()["tts_model_configured"] is False

    res_fail = client.post(
        "/api/voice-lab/tts",
        json={"script_text": "नमस्ते दोस्तों", "language_code": "hi-IN"},
    )
    assert res_fail.status_code == 500
    assert "SARVAM_TTS_MODEL" in res_fail.json()["detail"]

    # Configured sentinel private model is used in SDK call only and never exposed
    monkeypatch.setenv("SARVAM_TTS_MODEL", SENTINEL_PRIVATE_MODEL)
    health_ok = client.get("/api/health")
    assert health_ok.status_code == 200
    health_payload = health_ok.json()
    assert health_payload["tts_model_configured"] is True
    assert health_payload["tts_model_label"] == "Sarvam's latest TTS model"
    assert health_payload["tts_max_chars_per_request"] == 500
    assert SENTINEL_PRIVATE_MODEL not in json.dumps(health_payload)
    assert SENTINEL_API_KEY not in json.dumps(health_payload)

    res_ok = client.post(
        "/api/voice-lab/tts",
        json={"script_text": "नमस्ते दोस्तों", "language_code": "hi-IN"},
    )
    assert res_ok.status_code == 200
    serialized = json.dumps(res_ok.json())
    assert SENTINEL_PRIVATE_MODEL not in serialized
    assert SENTINEL_API_KEY not in serialized
    assert fake_client.text_to_speech.calls[0]["model"] == SENTINEL_PRIVATE_MODEL

    ui_html = client.get("/").text
    assert SENTINEL_PRIVATE_MODEL not in ui_html
    assert SENTINEL_API_KEY not in ui_html


def test_tts_request_contract_latency_warnings_and_no_unsupported_fields(monkeypatch):
    monkeypatch.setenv("SARVAM_TTS_MODEL", SENTINEL_PRIVATE_MODEL)
    tts_wav = make_wav_bytes(3.5)
    fake_client = FakePhase3Client(
        tts_wav_bytes=tts_wav,
        tts_warnings=[f"Adjusted minor tag spacing on {SENTINEL_PRIVATE_MODEL}"],
    )
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    res = client.post(
        "/api/voice-lab/tts",
        json={
            "script_text": "<happy>नमस्ते दोस्तों! आज का डेमो तैयार है।",
            "language_code": "hi-IN",
            "speaker": "roopa_hi_narration",
            "pace": 1.05,
            "pitch": -0.05,
            "loudness": 1.1,
            "speech_sample_rate": 24000,
            "output_audio_codec": "wav",
        },
    )
    assert res.status_code == 200
    body = res.json()

    # Exact documented SDK payload verification (no ineffective temperature/preprocessing/cached flags)
    assert len(fake_client.text_to_speech.calls) == 1
    call = fake_client.text_to_speech.calls[0]
    assert call["model"] == SENTINEL_PRIVATE_MODEL
    assert call["speaker"] == "roopa_hi_narration"
    assert call["language_code"] == "hi-IN"
    assert call["pace"] == 1.05
    assert call["pitch"] == -0.05
    assert call["loudness"] == 1.1
    assert call["speech_sample_rate"] == 24000
    assert call["output_audio_codec"] == "wav"
    assert call["request_options"] == {"timeout_in_seconds": 90, "max_retries": 0}
    assert "temperature" not in call
    assert "enable_preprocessing" not in call
    assert "enable_cached_responses" not in call

    tts_meta = body["tts"]
    assert tts_meta["duration_seconds"] == pytest.approx(3.5, abs=0.02)
    assert tts_meta["latency_measured"] is True
    assert isinstance(tts_meta["latency_ms"], float)
    assert tts_meta["latency_ms"] >= 0.0
    assert tts_meta["request_ids"] == ["tts-req-1"]
    assert len(tts_meta["warnings"]) == 1
    assert SENTINEL_PRIVATE_MODEL not in tts_meta["warnings"][0]

    # Audio playback & HTTP 206 Byte-Range seeking
    audio_res = client.get("/api/voice-lab/audio")
    assert audio_res.status_code == 200
    assert audio_res.content == tts_wav

    range_res = client.get("/api/voice-lab/audio", headers={"Range": "bytes=0-511"})
    assert range_res.status_code == 206
    assert range_res.content == tts_wav[:512]
    assert range_res.headers["content-range"] == f"bytes 0-511/{len(tts_wav)}"


def test_tts_validation_limits_and_sentence_chunking_over_500_chars(monkeypatch):
    monkeypatch.setenv("SARVAM_TTS_MODEL", SENTINEL_PRIVATE_MODEL)
    chunk_wav = make_wav_bytes(2.0)
    fake_client = FakePhase3Client(tts_wav_bytes=chunk_wav)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    # Rejects tags-only input (documented 400 condition)
    tags_only = client.post("/api/voice-lab/tts", json={"script_text": "<happy> [LAUGH]"})
    assert tags_only.status_code == 400

    # Rejects opus at 22050 Hz (documented 400 condition)
    bad_opus = client.post(
        "/api/voice-lab/tts",
        json={"script_text": "नमस्ते", "output_audio_codec": "opus", "speech_sample_rate": 22050},
    )
    assert bad_opus.status_code == 400

    # Rejects December 2026 Flash-only regional voices upfront
    bad_speaker = client.post(
        "/api/voice-lab/tts",
        json={"script_text": "नमस्ते", "speaker": "darshan_kn_customer"},
    )
    assert bad_speaker.status_code == 400

    # Over 500 chars splits by sentence and stitches lossless WAV duration cleanly
    long_sentences = " ".join(["यह हिंदी गुणवत्ता परीक्षण का एक लंबा वाक्य है।"] * 15)
    assert len(long_sentences) > 500
    long_res = client.post(
        "/api/voice-lab/tts",
        json={"script_text": long_sentences, "language_code": "hi-IN"},
    )
    assert long_res.status_code == 200
    tts_meta = long_res.json()["tts"]
    assert tts_meta["chunk_count"] >= 2
    assert len(fake_client.text_to_speech.calls) == tts_meta["chunk_count"]
    for c in fake_client.text_to_speech.calls:
        assert len(c["text"]) <= 500
    assert tts_meta["duration_seconds"] == pytest.approx(2.0 * tts_meta["chunk_count"], abs=0.05)


@pytest.mark.parametrize(
    "case_id,asr_words",
    [
        (
            "hindi_hinglish_mix",
            [
                "दोस्तों,",
                "आज",
                "के",
                "क्रिएटर",
                "वर्कफ़्लो",
                "में",
                "आपका",
                "वेलकम",
                "है।",
                "हमारी",
                "नई",
                "AI",
                "pipeline",
                "आपके",
                "Hindi",
                "script",
                "और",
                "voiceover",
                "को",
                "30",
                "seconds",
                "में",
                "check",
                "करती",
                "है।",
            ],
        ),
        (
            "numbers_dates_currency",
            [
                "इस",
                "साल",
                "पंद्रह",
                "अगस्त",
                "2026",
                "को",
                "सुबह",
                "9",
                "बजे",
                "लाइव",
                "सेशन",
                "होगा,",
                "जिसमें",
                "2,450",
                "क्रिएटर्स",
                "और",
                "30",
                "सेकंड",
                "के",
                "120",
                "क्लिप्स",
                "पांच",
                "सौ",
                "बजट",
                "में",
                "टेस्ट",
                "किए",
                "जाएंगे।",
            ],
        ),
        (
            "proper_names_places",
            [
                "वाराणसी,",
                "मेघालय",
                "और",
                "चेरापूंजी",
                "से",
                "जुड़े",
                "इस",
                "एपिसोड",
                "में",
                "कालिदास,",
                "रवींद्रनाथ",
                "टैगोर",
                "और",
                "BoloBetter",
                "Studio",
                "का",
                "ज़िक्र",
                "किया",
                "गया",
                "है।",
            ],
        ),
    ],
)
def test_suite_cases_cover_hinglish_numbers_proper_names_with_mismatch_boundary(
    monkeypatch, case_id, asr_words
):
    monkeypatch.setenv("SARVAM_TTS_MODEL", SENTINEL_PRIVATE_MODEL)
    case = next(c for c in VOICE_LAB_TEST_SUITE if c.case_id == case_id)
    assert len(case.script_text) <= 500

    tts_wav = make_wav_bytes(10.0)
    fake_client = FakePhase3Client(
        tts_wav_bytes=tts_wav,
        stt_responses=[_stt_response_from_words(asr_words, request_id=f"stt-{case_id}")],
    )
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    suite_res = client.get("/api/voice-lab/suite")
    assert suite_res.status_code == 200
    assert len(suite_res.json()["cases"]) == 4

    gen_res = client.post(
        "/api/voice-lab/tts",
        json={
            "script_text": case.script_text,
            "language_code": case.language_code,
            "speaker": case.recommended_speaker,
        },
    )
    assert gen_res.status_code == 200

    verify_res = client.post("/api/voice-lab/verify-tts", json={})
    assert verify_res.status_code == 200
    vl_data = verify_res.json()
    assert vl_data["boundary_note"] == WORD_MISMATCH_VS_PRONUNCIATION_NOTE
    assert vl_data["tts"]["verify_latency_measured"] is True
    assert vl_data["tts_analysis"]["alignment"]["caution_note"]
    # Initial human ratings are never fabricated
    ratings = vl_data["ratings"]
    assert ratings["track_b_tts"] == {"naturalness": None, "clarity": None, "pronunciation": None}
    assert ratings["rated_at_iso"] is None


def test_ab_meghalaya_comparison_human_ratings_and_session_isolation(monkeypatch):
    monkeypatch.setenv("SARVAM_TTS_MODEL", SENTINEL_PRIVATE_MODEL)
    meghalaya_case = next(c for c in VOICE_LAB_TEST_SUITE if c.case_id == "meghalaya_hindi")
    tts_words = meghalaya_case.script_text.split()
    tts_wav = make_wav_bytes(23.5)

    fake_client = FakePhase3Client(
        tts_wav_bytes=tts_wav,
        stt_responses=[_stt_response_from_words(tts_words, request_id="stt-meghalaya-tts")],
    )
    store = SessionStore()
    app = create_app(client_factory=lambda: fake_client, session_store=store)

    client_a = TestClient(app)
    client_b = TestClient(app)

    # Load existing recorded demo as Track A (0 live calls)
    demo_res = client_a.post("/api/demo/meghalaya")
    assert demo_res.status_code == 200
    demo_payload = demo_res.json()
    assert demo_payload["voice_lab"]["narration"]["filename"] == "meghalaya_sample.wav"
    assert demo_payload["voice_lab"]["narration"]["wer_percent"] == 1.37
    assert demo_payload["voice_lab"]["ratings"]["rated_at_iso"] is None

    # Generate Track B TTS for exact same Meghalaya script
    tts_res = client_a.post(
        "/api/voice-lab/tts",
        json={"script_text": meghalaya_case.script_text, "language_code": "hi-IN"},
    )
    assert tts_res.status_code == 200
    tts_payload = tts_res.json()
    assert tts_payload["comparison"]["duration_delta_seconds"] == pytest.approx(
        23.5 - demo_payload["analysis"]["audio_duration_seconds"], abs=0.05
    )

    # Verify Track B transcript with Saaras v4 -> 0% WER on TTS while Track A had नदियाँ->नदियां
    verify_res = client_a.post("/api/voice-lab/verify-tts", json={})
    assert verify_res.status_code == 200
    verified = verify_res.json()
    assert verified["comparison"]["same_script_comparison"] is True
    assert verified["tts_analysis"]["alignment"]["metrics"]["wer_percent"] == 0.0

    rows = verified["comparison"]["word_rows"]
    assert len(rows) == 73
    river_rows = [r for r in rows if r["intended"] == "नदियाँ"]
    assert len(river_rows) == 1
    assert river_rows[0]["narration"]["observed"] == "नदियां"
    assert river_rows[0]["tts"]["observed"] == "नदियाँ"
    assert river_rows[0]["tts"]["start"] is not None
    assert river_rows[0]["differs_between_tracks"] is True

    # Invalid rating (>5) rejected
    bad_rate = client_a.post(
        "/api/voice-lab/ratings",
        json={"track_b_tts": {"naturalness": 6}},
    )
    assert bad_rate.status_code == 422

    # Save genuine human evaluation
    rate_res = client_a.post(
        "/api/voice-lab/ratings",
        json={
            "track_a_narration": {"naturalness": 5, "clarity": 5, "pronunciation": 5},
            "track_b_tts": {"naturalness": 4, "clarity": 5, "pronunciation": 5},
            "preferred_output": "narration",
            "mismatch_diagnosis": "word_mismatch_only",
            "pronunciation_notes": "Track A pronounces नदियाँ properly; ASR wrote नदियां (orthographic).",
        },
    )
    assert rate_res.status_code == 200
    saved_ratings = rate_res.json()["ratings"]
    assert saved_ratings["track_b_tts"] == {"naturalness": 4, "clarity": 5, "pronunciation": 5}
    assert saved_ratings["mismatch_diagnosis"] == "word_mismatch_only"
    assert saved_ratings["rated_at_iso"]

    # Session isolation prevents cross-user access to Track B audio or ratings
    assert client_b.get("/api/voice-lab/state").status_code == 404
    assert client_b.get("/api/voice-lab/audio").status_code == 404
    assert client_b.post("/api/voice-lab/verify-tts", json={}).status_code == 404

    assert client_a.delete("/api/session").status_code == 200
    assert client_a.get("/api/voice-lab/state").status_code == 404
    assert client_a.get("/api/voice-lab/audio").status_code == 404


@pytest.mark.parametrize("status_code", [400, 402, 403, 404, 422, 429, 500, 503, 504])
def test_documented_tts_api_errors_do_not_leak_model_or_secrets(monkeypatch, status_code):
    monkeypatch.setenv("SARVAM_API_KEY", SENTINEL_API_KEY)
    monkeypatch.setenv("SARVAM_TTS_MODEL", SENTINEL_PRIVATE_MODEL)

    api_err = ApiError(
        status_code=status_code,
        headers={"api-subscription-key": SENTINEL_API_KEY, "Retry-After": "12"},
        body={
            "error": {
                "code": f"code_{status_code}",
                "message": f"Denied for {SENTINEL_PRIVATE_MODEL} using {SENTINEL_API_KEY}",
                "request_id": f"err-{status_code}",
            }
        },
    )
    fake_client = FakePhase3Client(tts_wav_bytes=make_wav_bytes(1.0), tts_error=api_err)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    res = client.post("/api/voice-lab/tts", json={"script_text": "नमस्ते दोस्तों"})
    assert res.status_code == status_code
    detail = res.json()["detail"]
    assert SENTINEL_PRIVATE_MODEL not in detail
    assert SENTINEL_API_KEY not in detail
    assert f"err-{status_code}" in detail
    assert "[retry_after=12]" in detail


def test_public_repo_contains_no_private_model_or_preview_link():
    from bolobetter.sarvam_client import get_sensitive_redaction_values

    repo_root = Path(__file__).resolve().parent.parent
    check_files = [
        repo_root / "README.md",
        repo_root / ".env.example",
        *sorted((repo_root / "bolobetter").rglob("*.py")),
        *sorted((repo_root / "bolobetter" / "static").rglob("*")),
        *sorted((repo_root / "tests").glob("*.py")),
    ]
    sensitive_env_values = [v.lower() for v in get_sensitive_redaction_values()]

    for path in check_files:
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8", errors="ignore").lower()
        for secret_val in sensitive_env_values:
            assert secret_val not in content, f"Configured secret value leaked in {path.name}"

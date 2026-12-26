"""Offline tests for Product #6: Sarvam Dictate voice-to-script drafting drawer."""

from __future__ import annotations

import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError
from sarvamai.types.dictate_correction import DictateCorrection
from sarvamai.types.dictate_response import DictateResponse
from sarvamai.types.dictate_usage import DictateUsage

from bolobetter.app import create_app
from bolobetter.audio import MAX_AUDIO_BYTES
from bolobetter.dictate import (
    DICTATE_RATE_INR_PER_MIN,
    MAX_DICTATE_VOCAB_ENTRIES,
    estimate_dictate_cost_inr,
    parse_dictate_vocabulary,
)
from tests.test_audio import make_wav_bytes

SENTINEL_KEY = "sk_sentinel_dictate_secret_98765"


class FakeDictateNamespace:
    def __init__(
        self,
        *,
        transcript: str = "अरे दोस्तों आज हम Bolo Better पर अपनी hindi script तैयार करेंगे",
        text: str = "दोस्तों, आज हम BoloBetter पर अपनी Hindi script तैयार करेंगे।",
        language_code: str = "hi-IN",
        degraded=None,
        corrections=None,
        model: str = "dictate-v1-2026-11-05",
        duration_s: float = 12.0,
        words: int = 12,
        llm_input_tokens=45,
        llm_output_tokens=18,
        api_error=None,
    ):
        self.transcript = transcript
        self.text = text
        self.language_code = language_code
        self.degraded = degraded
        self.corrections = (
            corrections
            if corrections is not None
            else [DictateCorrection(heard="Bolo Better", wrote="BoloBetter", source="vocabulary")]
        )
        self.model = model
        self.duration_s = duration_s
        self.words = words
        self.llm_input_tokens = llm_input_tokens
        self.llm_output_tokens = llm_output_tokens
        self.api_error = api_error
        self.calls = []

    def transcribe(self, **kwargs):
        self.calls.append(kwargs)
        if self.api_error is not None:
            raise self.api_error
        return DictateResponse(
            request_id="dictate-req-001",
            model=self.model,
            transcript=self.transcript,
            text=self.text,
            language_code=self.language_code,
            corrections=self.corrections,
            degraded=self.degraded,
            usage=DictateUsage(
                audio_duration_s=self.duration_s,
                words=self.words,
                llm_input_tokens=self.llm_input_tokens,
                llm_output_tokens=self.llm_output_tokens,
            ),
        )


class FakeDictateClient:
    def __init__(self, dictate_ns: FakeDictateNamespace):
        self.dictate = dictate_ns
        self.speech_to_text = SimpleNamespace(calls=[])
        self.chat = SimpleNamespace(calls=[])

    def __getattr__(self, name: str):
        raise AssertionError(f"Unexpected non-Dictate SDK access: {name}")


def test_sdk_dictate_signature_matches_our_parameters():
    real_client = SarvamAI(api_subscription_key="dummy-offline-check")
    assert hasattr(real_client, "dictate")
    assert hasattr(real_client.dictate, "transcribe")
    sig = inspect.signature(real_client.dictate.transcribe)
    for required_param in ("file", "language_code", "mode", "style", "vocabulary", "request_options"):
        assert required_param in sig.parameters


def test_dictate_validation_rejects_bad_audio_and_options_before_sdk_call():
    fake_ns = FakeDictateNamespace()
    client = TestClient(create_app(client_factory=lambda: FakeDictateClient(fake_ns)))

    # Over 30s audio rejected before SDK
    res_long = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("long.wav", make_wav_bytes(31.0), "audio/wav")},
    )
    assert res_long.status_code == 400
    assert "30s" in res_long.json()["detail"]

    # Wrong extension rejected before SDK
    res_txt = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("note.txt", b"hello", "text/plain")},
    )
    assert res_txt.status_code == 400

    # Empty audio rejected
    res_empty = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("empty.wav", b"", "audio/wav")},
    )
    assert res_empty.status_code == 400

    # Over 25 MiB rejected
    res_big = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("big.wav", b"RIFF" + (b"\x00" * MAX_AUDIO_BYTES), "audio/wav")},
    )
    assert res_big.status_code == 400
    assert "25 MiB" in res_big.json()["detail"]

    # od-IN guides to or-IN for Dictate; invalid mode/preset/vocab rejected
    valid_wav = make_wav_bytes(4.0)
    res_odia = client.post(
        "/api/script/dictate",
        data={"language_code": "od-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("draft.wav", valid_wav, "audio/wav")},
    )
    assert res_odia.status_code == 400
    assert "or-IN" in res_odia.json()["detail"]

    res_mode = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "bad_mode", "preset": "clean"},
        files={"audio_file": ("draft.wav", valid_wav, "audio/wav")},
    )
    assert res_mode.status_code == 400

    res_preset = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "heavy"},
        files={"audio_file": ("draft.wav", valid_wav, "audio/wav")},
    )
    assert res_preset.status_code == 400

    # Duplicate sounds_like across distinct words rejected before SDK
    with pytest.raises(ValueError):
        parse_dictate_vocabulary('[{"word": "A", "sounds_like": ["same"]}, {"word": "B", "sounds_like": ["SAME"]}]')
    too_many = ", ".join(f"Term{i}" for i in range(MAX_DICTATE_VOCAB_ENTRIES + 1))
    res_vocab = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean", "vocabulary": too_many},
        files={"audio_file": ("draft.wav", valid_wav, "audio/wav")},
    )
    assert res_vocab.status_code == 400

    assert fake_ns.calls == []


def test_dictate_endpoint_preserves_raw_and_clean_text_and_handles_vocabulary():
    fake_ns = FakeDictateNamespace(duration_s=12.0)
    fake_client = FakeDictateClient(fake_ns)
    client = TestClient(create_app(client_factory=lambda: fake_client))

    health = client.get("/api/health").json()
    assert health["dictate_rate_inr_per_min"] == DICTATE_RATE_INR_PER_MIN
    assert "hi-IN" in health["dictate_supported_languages"]
    assert "codemix" in health["dictate_supported_modes"]
    assert health["dictate_style_presets"] == ["clean", "light", "none"]

    # 1. With optional vocabulary -> sent cleanly to client.dictate.transcribe
    wav_data = make_wav_bytes(12.0)
    res = client.post(
        "/api/script/dictate",
        data={
            "language_code": "hi-IN",
            "mode": "codemix",
            "preset": "clean",
            "vocabulary": "BoloBetter, मेघालय, BoloBetter",
        },
        files={"audio_file": ("voice_note.wav", wav_data, "audio/wav")},
    )
    assert res.status_code == 200
    assert res.headers.get("cache-control") == "no-store"
    body = res.json()

    assert body["raw_transcript"] == "अरे दोस्तों आज हम Bolo Better पर अपनी hindi script तैयार करेंगे"
    assert body["cleaned_transcript"] == "दोस्तों, आज हम BoloBetter पर अपनी Hindi script तैयार करेंगे।"
    assert body["draft_text"] == body["cleaned_transcript"]
    assert body["degraded"] is False
    assert body["is_empty"] is False
    assert body["subtitle_timing_available"] is False
    assert "word timestamps" in body["distinction_note"].lower()
    assert body["corrections"] == [{"heard": "Bolo Better", "wrote": "BoloBetter", "source": "vocabulary"}]
    assert body["estimated_cost_inr"] == estimate_dictate_cost_inr(12.0) == 0.1
    assert body["vocabulary_count"] == 2

    assert len(fake_ns.calls) == 1
    assert fake_client.speech_to_text.calls == []
    call = fake_ns.calls[0]
    assert call["file"] == ("voice_note.wav", wav_data, "audio/wav")
    assert call["language_code"] == "hi-IN"
    assert call["mode"] == "codemix"
    assert call["style"] == {"preset": "clean"}
    assert call["vocabulary"] == [{"word": "BoloBetter"}, {"word": "मेघालय"}]
    assert call["request_options"] == {"timeout_in_seconds": 60, "max_retries": 0}

    # 2. Without optional vocabulary -> vocabulary omitted completely (no empty array/string)
    res_no_vocab = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean", "vocabulary": ""},
        files={"audio_file": ("plain.wav", make_wav_bytes(6.0), "audio/wav")},
    )
    assert res_no_vocab.status_code == 200
    assert "vocabulary" not in fake_ns.calls[1]


def test_dictate_surfaces_degraded_and_empty_responses_without_inventing_words():
    # Degraded finishing -> falls back to raw transcript, est_cost=0.0, clear warning
    degraded_ns = FakeDictateNamespace(
        transcript="हेलो दोस्तों आज हम टेस्ट कर रहे हैं",
        text="हेलो दोस्तों आज हम टेस्ट कर रहे हैं",
        degraded="llm_timeout",
        corrections=[],
        duration_s=15.0,
        llm_input_tokens=None,
        llm_output_tokens=None,
    )
    client_deg = TestClient(create_app(client_factory=lambda: FakeDictateClient(degraded_ns)))
    res_deg = client_deg.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("deg.wav", make_wav_bytes(15.0), "audio/wav")},
    )
    assert res_deg.status_code == 200
    body_deg = res_deg.json()
    assert body_deg["degraded"] is True
    assert body_deg["degraded_reason"] == "llm_timeout"
    assert body_deg["draft_text"] == body_deg["raw_transcript"]
    assert body_deg["estimated_cost_inr"] == 0.0
    assert any("llm_timeout" in w and "not billed" in w.lower() for w in body_deg["warnings"])

    # Silent / empty audio clip -> 200 with is_empty=True and zero invented text
    empty_ns = FakeDictateNamespace(
        transcript="",
        text="",
        degraded=None,
        corrections=[],
        duration_s=3.0,
        words=0,
        llm_input_tokens=None,
        llm_output_tokens=None,
    )
    client_empty = TestClient(create_app(client_factory=lambda: FakeDictateClient(empty_ns)))
    res_empty = client_empty.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("silence.wav", make_wav_bytes(3.0), "audio/wav")},
    )
    assert res_empty.status_code == 200
    body_empty = res_empty.json()
    assert body_empty["is_empty"] is True
    assert body_empty["raw_transcript"] == ""
    assert body_empty["cleaned_transcript"] == ""
    assert body_empty["draft_text"] == ""
    assert any("empty" in w.lower() or "no speech" in w.lower() for w in body_empty["warnings"])


def test_dictate_errors_sanitized_csrf_protected_and_public_isolated(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", SENTINEL_KEY)
    api_err = ApiError(
        status_code=429,
        headers={"api-subscription-key": SENTINEL_KEY, "Retry-After": "10"},
        body={"error": {"code": "rate_limit_exceeded_error", "message": f"Denied {SENTINEL_KEY}", "request_id": "req-dictate-429"}},
    )
    fake_ns = FakeDictateNamespace(api_error=api_err)
    client = TestClient(create_app(client_factory=lambda: FakeDictateClient(fake_ns)))

    res = client.post(
        "/api/script/dictate",
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("rate.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    assert res.status_code == 429
    assert SENTINEL_KEY not in res.json()["detail"]
    assert "req-dictate-429" in res.json()["detail"]

    res_csrf = client.post(
        "/api/script/dictate",
        headers={"Origin": "https://evil.example"},
        data={"language_code": "hi-IN", "mode": "codemix", "preset": "clean"},
        files={"audio_file": ("csrf.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    assert res_csrf.status_code == 403

    repo = Path(__file__).resolve().parent.parent
    pub_html = (repo / "public" / "index.html").read_text(encoding="utf-8")
    pub_js = (repo / "public" / "app.js").read_text(encoding="utf-8")
    for forbidden_ctrl in (
        "dictate-disclosure",
        "dictate-audio-input",
        "dictate-consent",
        "dictate-submit-btn",
        "dictate-preview-panel",
        "apply-dictate-draft-btn",
        "use-raw-dictate-btn",
        "discard-dictate-btn",
        "raw_transcript",
        "cleaned_transcript",
        "estimated_cost_inr",
    ):
        assert forbidden_ctrl not in pub_html
        assert forbidden_ctrl not in pub_js
    assert "Sarvam Dictate" in pub_html
    assert "dictate_script_drafting" in pub_js
    assert "/api/script/dictate" not in pub_js
    assert (repo / "public" / "styles.css").read_bytes() == (
        repo / "bolobetter" / "static" / "styles.css"
    ).read_bytes()

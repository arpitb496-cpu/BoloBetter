"""Integration tests for Saaras v4 orchestration and FastAPI endpoints using fixtures."""

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from bolobetter.app import create_app
from tests.test_audio import make_wav_bytes

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "saaras_v4_hindi_hinglish.json"


class FakeSpeechToText:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def transcribe(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


class FakeSarvamClient:
    def __init__(self, response=None, error=None):
        self.speech_to_text = FakeSpeechToText(response=response, error=error)


def load_saaras_fixture() -> SpeechToTextResponse:
    raw = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return SpeechToTextResponse.model_validate(raw)


def test_health_and_static_ui_never_expose_api_key():
    fake_client = FakeSarvamClient(response=load_saaras_fixture())
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["model"] == "saaras:v4"
    assert payload["max_audio_seconds"] == 30.0
    assert payload["api_key_configured"] is True
    assert "api_subscription_key" not in json.dumps(payload)

    page = client.get("/")
    assert page.status_code == 200
    assert "BoloBetter AI" in page.text
    assert "SARVAM_API_KEY" not in page.text or "missing" in page.text


def test_analyze_endpoint_with_saaras_v4_fixture():
    fixture = load_saaras_fixture()
    fake_client = FakeSarvamClient(response=fixture)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    intended = "नमस्ते दोस्तों आज हम सब BoloBetter AI का पुराना डेमो देख रहे हैं।"
    wav_bytes = make_wav_bytes(6.0)

    response = client.post(
        "/api/analyze",
        data={
            "intended_script": intended,
            "mode": "codemix",
            "language_code": "hi-IN",
        },
        files={"audio_file": ("sample.wav", wav_bytes, "audio/wav")},
    )

    assert response.status_code == 200
    body = response.json()

    assert len(fake_client.speech_to_text.calls) == 1
    call = fake_client.speech_to_text.calls[0]
    assert call["model"] == "saaras:v4"
    assert call["mode"] == "codemix"
    assert call["language_code"] == "hi-IN"
    assert call["timestamp_granularity"] == "word"
    assert call["request_options"]["max_retries"] == 0

    metrics = body["alignment"]["metrics"]
    # Intended: नमस्ते दोस्तों आज हम सब BoloBetter AI का पुराना डेमो देख रहे हैं (13 words)
    # Observed: नमस्ते दोस्तों आज हम BoloBetter का नया डेमो और फीचर देख रहे हैं (13 words)
    # Deletions: सब, AI (2); Substitution: पुराना->नया (1); Insertions: और, फीचर (2) => 5 edits / 13
    assert metrics["reference_words"] == 13
    assert metrics["edit_distance"] == 5
    assert metrics["deletions"] == 2
    assert metrics["substitutions"] == 1
    assert metrics["insertions"] == 2
    assert "00:00:00,120 -->" in body["srt_text"]
    assert "00:00:05,880" in body["srt_text"]

    # Global endpoints must not exist
    assert client.get("/api/last-analysis").status_code == 404
    assert client.get("/api/last-audio").status_code == 404

    # Same session can read its own cached state & audio
    state_res = client.get("/api/session/state")
    assert state_res.status_code == 200
    assert state_res.json()["analysis"]["request_id"] == body["request_id"]
    assert state_res.headers["cache-control"] == "no-store"

    audio_res = client.get("/api/session/audio")
    assert audio_res.status_code == 200
    assert audio_res.content == wav_bytes
    assert audio_res.headers["accept-ranges"] == "bytes"
    assert audio_res.headers["cache-control"] == "no-store"

    # Byte-range requests must work so browser <audio> seeking is reliable
    range_res = client.get("/api/session/audio", headers={"Range": "bytes=0-1023"})
    assert range_res.status_code == 206
    assert range_res.content == wav_bytes[:1024]
    assert range_res.headers["content-range"] == f"bytes 0-1023/{len(wav_bytes)}"
    assert range_res.headers["accept-ranges"] == "bytes"

    bad_range = client.get("/api/session/audio", headers={"Range": f"bytes={len(wav_bytes) + 10}-"})
    assert bad_range.status_code == 416


def test_session_isolation_prevents_cross_user_access():
    fake_client = FakeSarvamClient(response=load_saaras_fixture())
    app = create_app(client_factory=lambda: fake_client)

    client_a = TestClient(app)
    client_b = TestClient(app)

    assert client_a.get("/api/session/state").status_code == 404
    assert client_a.get("/api/session/audio").status_code == 404

    wav_bytes = make_wav_bytes(3.0)
    res_a = client_a.post(
        "/api/analyze",
        data={"intended_script": "नमस्ते दोस्तों", "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("private.wav", wav_bytes, "audio/wav")},
    )
    assert res_a.status_code == 200
    assert "bolobetter_session" in client_a.cookies

    # Client B has no session cookie and cannot access Client A's upload or analysis
    assert client_b.get("/api/session/state").status_code == 404
    assert client_b.get("/api/session/audio").status_code == 404
    assert client_b.post("/api/review").status_code == 404

    # Client A clears its session and can no longer fetch private upload
    assert client_a.delete("/api/session").status_code == 200
    assert client_a.get("/api/session/state").status_code == 404
    assert client_a.get("/api/session/audio").status_code == 404


def test_analyze_rejects_over_30s_audio_and_invalid_mode():
    fake_client = FakeSarvamClient(response=load_saaras_fixture())
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    over_limit = client.post(
        "/api/analyze",
        data={"intended_script": "नमस्ते", "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("long.wav", make_wav_bytes(31.0), "audio/wav")},
    )
    assert over_limit.status_code == 400
    assert "30s" in over_limit.json()["detail"]
    assert fake_client.speech_to_text.calls == []

    bad_mode = client.post(
        "/api/analyze",
        data={"intended_script": "नमस्ते", "mode": "translate", "language_code": "hi-IN"},
        files={"audio_file": ("ok.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    assert bad_mode.status_code == 400
    assert "Unsupported mode" in bad_mode.json()["detail"]


def test_api_error_does_not_leak_headers_or_secrets():
    err = ApiError(
        headers={"api-subscription-key": "SUPER_SECRET_KEY"},
        status_code=402,
        body={"error": {"message": "Insufficient credits"}},
    )
    fake_client = FakeSarvamClient(error=err)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    res = client.post(
        "/api/analyze",
        data={"intended_script": "नमस्ते", "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("ok.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    assert res.status_code == 402
    detail = res.json()["detail"]
    assert "Insufficient credits" in detail
    assert "SUPER_SECRET_KEY" not in detail


def test_untimed_words_and_empty_script_and_no_env_key_leak(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "SECRET_DUMMY_KEY_DO_NOT_EXPOSE")
    fixture_with_nulls = SpeechToTextResponse.model_validate(
        {
            "request_id": "fixture_null_ts",
            "transcript": "नमस्ते दोस्तों",
            "language_code": "hi-IN",
            "words": [
                {"text": "नमस्ते", "start": None, "end": None},
                {"text": "दोस्तों", "start": 0.4, "end": 0.9},
            ],
        }
    )
    fake_client = FakeSarvamClient(response=fixture_with_nulls)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    health_text = client.get("/api/health").text
    assert "SECRET_DUMMY_KEY_DO_NOT_EXPOSE" not in health_text
    assert "SECRET_DUMMY_KEY_DO_NOT_EXPOSE" not in client.get("/").text
    assert "SECRET_DUMMY_KEY_DO_NOT_EXPOSE" not in client.get("/static/app.js").text

    empty_res = client.post(
        "/api/analyze",
        data={"intended_script": "   ", "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("ok.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    assert empty_res.status_code == 400

    ok_res = client.post(
        "/api/analyze",
        data={"intended_script": "नमस्ते दोस्तों", "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("ok.wav", make_wav_bytes(2.0), "audio/wav")},
    )
    assert ok_res.status_code == 200
    payload = ok_res.json()
    assert payload["alignment"]["metrics"]["wer"] == 0.0
    assert "00:00:00,400 --> 00:00:00,900\nनमस्ते दोस्तों" in payload["srt_text"]



def test_invalid_script_or_oversize_audio_never_reaches_saaras(monkeypatch):
    fake = FakeSarvamClient(response=load_saaras_fixture())
    client = TestClient(create_app(client_factory=lambda: fake))
    audio = make_wav_bytes(0.2)
    for script in ("...", "।", "ँ", "x" * 3001):
        result = client.post("/api/analyze", data={"intended_script": script},
                             files={"audio_file": ("test.wav", audio, "audio/wav")})
        assert result.status_code == 400
    monkeypatch.setattr("bolobetter.app.MAX_AUDIO_BYTES", 100)
    monkeypatch.setattr("bolobetter.audio.MAX_AUDIO_BYTES", 100)
    result = client.post("/api/analyze", data={"intended_script": "नदी"},
                         files={"audio_file": ("test.wav", audio, "audio/wav")})
    assert result.status_code == 400
    assert "upload limit" in result.json()["detail"]
    assert fake.speech_to_text.calls == []


def test_saaras_sdk_makes_only_one_attempt_on_server_failure():
    attempts = []

    def fail(request):
        attempts.append(request.method)
        return httpx.Response(500, json={"error": {"message": "Unavailable"}})

    with httpx.Client(transport=httpx.MockTransport(fail)) as http:
        sdk = SarvamAI(api_subscription_key="dummy", httpx_client=http)
        client = TestClient(create_app(client_factory=lambda: sdk))
        result = client.post("/api/analyze", data={"intended_script": "मेघालय"},
                             files={"audio_file": ("test.wav", make_wav_bytes(1), "audio/wav")})
    assert result.status_code == 500
    assert attempts == ["POST"]
    assert client.get("/api/session/state").status_code == 404


def test_cross_site_forms_and_recorded_review_cannot_trigger_model_calls():
    def blocked():
        raise AssertionError("Should never construct a live client")

    client = TestClient(create_app(client_factory=blocked))
    response = client.post("/api/analyze", headers={"Origin": "https://unrelated.example"},
                           data={"intended_script": "मेघालय"},
                           files={"audio_file": ("test.wav", make_wav_bytes(1), "audio/wav")})
    assert response.status_code == 403
    assert client.post("/api/demo/meghalaya", headers={"Origin": "http://testserver"}).status_code == 200
    assert client.post("/api/review").status_code == 409
    assert client.get("/api/session/state").json()["is_recorded_demo"] is True

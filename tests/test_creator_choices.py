"""Offline creator choices in the Listening Room. No paid review is required."""
import json

from fastapi.testclient import TestClient
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from bolobetter.app import create_app
from tests.test_audio import make_wav_bytes
from tests.test_meaning_prism_phase8 import _FakeDecisionsClient
from tests.test_review_and_phase2 import FakePhase2Client, _load_meghalaya_fixture


def _decide(client, index, decision):
    return client.post("/api/decisions", json={"issue_index": index, "decision": decision})


def test_manual_price_and_missing_word_are_isolated_and_timestamp_safe():
    fake = _FakeDecisionsClient()
    app = create_app(client_factory=lambda: fake)
    client = TestClient(app)
    analysis = client.post(
        "/api/analyze",
        data={"intended_script": "₹15,000 जनवरी में नहीं करना"},
        files={"audio_file": ("sample.wav", make_wav_bytes(2.5), "audio/wav")},
    ).json()
    issues = analysis["alignment"]["potential_issues"]
    assert issues[0]["observed"] == "₹50,000"
    missing = next(i for i, issue in enumerate(issues) if issue["status"] == "missing")
    assert _decide(TestClient(app), 0, "script").status_code == 404
    assert _decide(client, missing, "script").status_code == 400
    assert _decide(client, 0, "accepted").status_code == 400
    assert _decide(client, len(issues), "script").status_code == 400
    direct = _decide(client, 0, "script").json()
    assert direct["corrected_srt"]["srt_text"] == analysis["srt_text"].replace("₹50,000", "₹15,000")
    assert direct["corrected_srt"]["applied_count"] == 1
    assert direct["caption_studio"]["approval"]["pending_count"] == len(issues) - 1
    assert not direct["caption_studio"]["approval"]["ready_for_translation"]
    restored = client.get("/api/session/state").json()
    assert restored["review"] is None
    assert restored["corrected_srt"] == direct["corrected_srt"]
    assert restored["decisions"] == {"0": "script"}
    for index in range(1, len(issues)):
        kept = _decide(client, index, "rejected").json()
    assert kept["caption_studio"]["approval"]["ready_for_translation"]
    assert kept["corrected_srt"] == direct["corrected_srt"]
    assert _decide(client, 0, "rejected").json()["corrected_srt"]["srt_text"] == analysis["srt_text"]
    assert _decide(client, 0, "pending").json()["caption_studio"]["approval"]["pending_count"] == 1
    assert not fake.calls


def test_later_optional_review_preserves_manual_edit():
    fixture = _load_meghalaya_fixture()
    fake = FakePhase2Client(
        SpeechToTextResponse.model_validate(fixture["saaras_response"]),
        json.dumps(fixture["sarvam_105b_response"], ensure_ascii=False),
    )
    client = TestClient(create_app(client_factory=lambda: fake))
    analysis = client.post(
        "/api/analyze",
        data={"intended_script": fixture["intended_script"]},
        files={"audio_file": ("sample.wav", make_wav_bytes(25.9), "audio/wav")},
    ).json()
    edit = _decide(client, 0, "script").json()
    assert edit["corrected_srt"]["srt_text"] == analysis["srt_text"].replace("नदियां", "नदियाँ")
    assert not fake.chat.calls
    reviewed = client.post("/api/review").json()
    assert len(fake.chat.calls) == 1
    assert reviewed["decisions"] == {"0": "script"}
    assert reviewed["corrected_srt"] == edit["corrected_srt"]
    client.post("/api/demo/meghalaya")
    assert _decide(client, 0, "script").status_code == 400
    assert client.get("/api/session/state").json()["decisions"] == {"0": "pending"}

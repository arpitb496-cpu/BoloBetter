"""Phase 2 fixture tests: Sarvam 105B review, JSON validation, accept/reject SRT, and error docs."""

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from bolobetter.alignment import align_scripts
from bolobetter.app import create_app
from bolobetter.errors import SARVAM_ERROR_GUIDE, format_safe_sarvam_error
from bolobetter.normalization import NormalizedWord, tokenize_script
from bolobetter.review import (
    DEFAULT_UNCERTAINTY_NOTE,
    ModelReviewValidationError,
    SARVAM_105B_MODEL,
    build_review_messages,
    review_mismatches,
    validate_and_merge_reviews,
)
from bolobetter.session import SessionStore
from bolobetter.srt import export_corrected_srt
from tests.test_audio import make_wav_bytes

MEGHALAYA_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "meghalaya_saaras_and_105b.json"
)


class FakeChatClient:
    def __init__(self, raw_content=None, finish_reason="stop", error=None, response_id="chat_fixture_001"):
        self.raw_content = raw_content
        self.finish_reason = finish_reason
        self.error = error
        self.response_id = response_id
        self.calls = []

    def completions_v2(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(
            id=self.response_id,
            model=kwargs.get("model", SARVAM_105B_MODEL),
            choices=[
                SimpleNamespace(
                    finish_reason=self.finish_reason,
                    message=SimpleNamespace(content=self.raw_content),
                )
            ],
        )


class FakeSTTClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def transcribe(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakePhase2Client:
    def __init__(self, stt_response, chat_content=None, chat_error=None, finish_reason="stop"):
        self.speech_to_text = FakeSTTClient(stt_response)
        self.chat = FakeChatClient(
            raw_content=chat_content,
            finish_reason=finish_reason,
            error=chat_error,
        )


def _load_meghalaya_fixture():
    return json.loads(MEGHALAYA_FIXTURE_PATH.read_text(encoding="utf-8"))


def test_meghalaya_phase2_review_accept_reject_preserves_verified_timestamps():
    fixture = _load_meghalaya_fixture()
    stt_response = SpeechToTextResponse.model_validate(fixture["saaras_response"])
    chat_json = json.dumps(fixture["sarvam_105b_response"], ensure_ascii=False)
    fake_client = FakePhase2Client(stt_response=stt_response, chat_content=chat_json)

    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    analyze_res = client.post(
        "/api/analyze",
        data={
            "intended_script": fixture["intended_script"],
            "mode": "transcribe",
            "language_code": "hi-IN",
        },
        files={"audio_file": ("meghalaya.wav", make_wav_bytes(25.9), "audio/wav")},
    )
    assert analyze_res.status_code == 200
    analyze_body = analyze_res.json()

    # Phase 1 alignment and WER must remain unchanged (नदियाँ vs नदियां still counts as 1/73)
    assert analyze_body["alignment"]["metrics"]["wer"] == 0.0137
    assert analyze_body["alignment"]["metrics"]["substitutions"] == 1
    assert analyze_body["alignment"]["potential_issues"][0]["intended"] == "नदियाँ"
    assert analyze_body["alignment"]["potential_issues"][0]["observed"] == "नदियां"

    # Run Phase 2 Sarvam 105B review
    review_res = client.post("/api/review")
    assert review_res.status_code == 200
    assert len(fake_client.chat.calls) == 1
    chat_call = fake_client.chat.calls[0]
    assert chat_call["model"] == "sarvam-105b"
    assert chat_call["response_format"] == {"type": "json_object"}
    assert chat_call["reasoning_effort"] is None
    assert chat_call["max_tokens"] == 512
    assert chat_call["request_options"] == {"timeout_in_seconds": 60, "max_retries": 0}

    review_body = review_res.json()
    reviews = review_body["review"]["reviews"]
    assert len(reviews) == 1
    item = reviews[0]
    assert item["category"] == "orthographic_variant"
    assert item["suggested_caption_text"] == "नदियाँ"
    assert item["start"] == 5.314
    assert item["end"] == 5.712
    assert item["can_apply_to_timed_caption"] is True

    # Accept suggestion -> corrected SRT updates word while keeping exact verified timestamps
    accept_res = client.post(
        "/api/decisions",
        json={"issue_index": 0, "decision": "accepted"},
    )
    assert accept_res.status_code == 200
    accept_body = accept_res.json()
    assert accept_body["decisions"] == {"0": "accepted"}
    assert accept_body["corrected_srt"]["applied_count"] == 1
    assert (
        "3\n00:00:04,713 --> 00:00:06,603\nमेघालय में नदियाँ तेज़ बहती हैं।"
        in accept_body["corrected_srt"]["srt_text"]
    )

    # Reject suggestion -> corrected SRT reverts to observed transcript with same timestamps
    reject_res = client.post(
        "/api/decisions",
        json={"issue_index": 0, "decision": "rejected"},
    )
    assert reject_res.status_code == 200
    reject_body = reject_res.json()
    assert reject_body["corrected_srt"]["applied_count"] == 0
    assert (
        "3\n00:00:04,713 --> 00:00:06,603\nमेघालय में नदियां तेज़ बहती हैं।"
        in reject_body["corrected_srt"]["srt_text"]
    )


def test_zero_mismatches_skips_105b_call():
    ref = tokenize_script("नमस्ते दोस्तों")
    hyp = [
        NormalizedWord("नमस्ते", "नमस्ते", 0.1, 0.4),
        NormalizedWord("दोस्तों", "दोस्तों", 0.5, 0.9),
    ]
    alignment = align_scripts(ref, hyp)
    fake_client = FakePhase2Client(stt_response=None, chat_content="{}")

    result = review_mismatches(
        intended_script="नमस्ते दोस्तों",
        observed_transcript="नमस्ते दोस्तों",
        alignment=alignment,
        client=fake_client,
    )
    assert result.reviews == []
    assert result.skipped_reason is not None
    assert fake_client.chat.calls == []


def test_model_json_validation_and_certainty_guard():
    ref = tokenize_script("नमस्ते दोस्तों आज हम")
    hyp = [
        NormalizedWord("नमस्ते", "नमस्ते", 0.1, 0.4),
        NormalizedWord("मित्रों", "मित्रों", 0.5, 0.9),
        NormalizedWord("आज", "आज", 1.0, 1.3),
    ]
    alignment = align_scripts(ref, hyp)
    issues = alignment.potential_issues
    assert len(issues) == 2
    assert issues[0].status == "changed"
    assert issues[1].status == "missing"

    # 1. Invalid JSON fails cleanly and preserves completion request_id
    with pytest.raises(ModelReviewValidationError, match="not valid JSON") as bad_json_exc:
        validate_and_merge_reviews("{bad json", potential_issues=issues, request_id="chat_req_err_1")
    assert bad_json_exc.value.request_id == "chat_req_err_1"
    assert "[request_id=chat_req_err_1]" in str(bad_json_exc.value)

    # 2. Invalid category fails schema validation
    bad_cat = json.dumps(
        {
            "reviews": [
                {
                    "issue_index": 0,
                    "category": "confirmed_pronunciation_error",
                    "hindi_explanation": "गलत",
                    "suggested_caption_text": "दोस्तों",
                    "confidence": 0.8,
                    "confidence_label": "high",
                    "uncertainty_note": "नोट",
                },
                {
                    "issue_index": 1,
                    "category": "possible_genuinely_changed_word",
                    "hindi_explanation": "छूटा शब्द",
                    "suggested_caption_text": None,
                    "confidence": 0.7,
                    "confidence_label": "medium",
                    "uncertainty_note": "नोट",
                },
            ]
        }
    )
    with pytest.raises(ModelReviewValidationError, match="schema validation"):
        validate_and_merge_reviews(bad_cat, potential_issues=issues)

    # 3. Missing issue_index fails completeness check
    incomplete = json.dumps(
        {
            "reviews": [
                {
                    "issue_index": 0,
                    "category": "possible_transcription_mistake",
                    "hindi_explanation": "संभावित अंतर",
                    "suggested_caption_text": "दोस्तों",
                    "confidence": 0.8,
                    "confidence_label": "high",
                    "uncertainty_note": "जाँचें",
                }
            ]
        }
    )
    with pytest.raises(ModelReviewValidationError, match="omitted review entries"):
        validate_and_merge_reviews(incomplete, potential_issues=issues)

    # 4. Forbidden certainty phrasing is sanitized and missing word cannot apply timed edit
    fenced_valid = (
        "```json\n"
        + json.dumps(
            {
                "reviews": [
                    {
                        "issue_index": 0,
                        "category": "possible_genuinely_changed_word",
                        "hindi_explanation": "This is a confirmed pronunciation error by speaker.",
                        "suggested_caption_text": "दोस्तों",
                        "confidence": 0.75,
                        "confidence_label": "medium",
                        "uncertainty_note": "Confirmed pronunciation error",
                    },
                    {
                        "issue_index": 1,
                        "category": "possible_genuinely_changed_word",
                        "hindi_explanation": "अंतिम शब्द ऑडियो में नहीं मिला।",
                        "suggested_caption_text": "आज",
                        "confidence": 0.6,
                        "confidence_label": "medium",
                        "uncertainty_note": "कृपया ऑडियो सुनें।",
                    },
                ]
            },
            ensure_ascii=False,
        )
        + "\n```"
    )
    merged = validate_and_merge_reviews(fenced_valid, potential_issues=issues)
    assert "confirmed pronunciation error" not in merged[0].hindi_explanation.lower()
    assert merged[0].uncertainty_note == DEFAULT_UNCERTAINTY_NOTE
    assert merged[0].can_apply_to_timed_caption is True
    # Untimed missing word must not fabricate caption timestamps
    assert merged[1].suggested_caption_text is None
    assert merged[1].can_apply_to_timed_caption is False


def test_extra_filler_removal_preserves_remaining_verified_timestamps():
    ref = tokenize_script("नमस्ते दोस्तों")
    hyp = [
        NormalizedWord("नमस्ते", "नमस्ते", 0.1, 0.4),
        NormalizedWord("उम्म", "उम्म", 0.45, 0.6),
        NormalizedWord("दोस्तों", "दोस्तों", 0.7, 1.1),
    ]
    alignment = align_scripts(ref, hyp)
    raw = json.dumps(
        {
            "reviews": [
                {
                    "issue_index": 0,
                    "category": "possible_genuinely_changed_word",
                    "hindi_explanation": "यह संभावित अतिरिक्त भराव शब्द हो सकता है।",
                    "suggested_caption_text": "",
                    "confidence": 0.85,
                    "confidence_label": "high",
                    "uncertainty_note": "कृपया ऑडियो से पुष्टि करें।",
                }
            ]
        },
        ensure_ascii=False,
    )
    reviews = validate_and_merge_reviews(raw, potential_issues=alignment.potential_issues)
    srt_result = export_corrected_srt(
        hyp,
        potential_issues=alignment.potential_issues,
        reviews=reviews,
        decisions={0: "accepted"},
    )
    assert srt_result.applied_count == 1
    assert "उम्म" not in srt_result.srt_text
    assert "00:00:00,100 --> 00:00:01,100\nनमस्ते दोस्तों" in srt_result.srt_text


@pytest.mark.parametrize("status_code", [400, 401, 402, 403, 422, 429, 500])
def test_documented_sarvam_api_errors_return_safe_responses(status_code):
    fixture = _load_meghalaya_fixture()
    stt_response = SpeechToTextResponse.model_validate(fixture["saaras_response"])
    err = ApiError(
        headers={"api-subscription-key": "DO_NOT_LEAK_KEY"},
        status_code=status_code,
        body={"error": {"code": SARVAM_ERROR_GUIDE[status_code]["code"], "message": "Simulated error"}},
    )
    fake_client = FakePhase2Client(stt_response=stt_response, chat_error=err)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    client.post(
        "/api/analyze",
        data={"intended_script": fixture["intended_script"], "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("meghalaya.wav", make_wav_bytes(25.9), "audio/wav")},
    )
    res = client.post("/api/review")
    assert res.status_code == status_code
    detail = res.json()["detail"]
    assert "DO_NOT_LEAK_KEY" not in detail
    assert SARVAM_ERROR_GUIDE[status_code]["code"] in detail
    assert format_safe_sarvam_error(err) == detail


def test_session_store_evicts_expired_and_over_capacity():
    store = SessionStore(max_sessions=2, ttl_seconds=60.0)
    s1 = store.get_or_create(None)
    s2 = store.get_or_create(None)
    s3 = store.get_or_create(None)
    assert store.get(s1.session_id) is None
    assert store.get(s2.session_id) is not None
    assert store.get(s3.session_id) is not None


def test_review_wire_payload_disables_reasoning_and_retries():
    fixture = _load_meghalaya_fixture()
    ref = tokenize_script(fixture["intended_script"])
    hyp = [
        NormalizedWord(w["text"], w["text"].rstrip("।,"), w["start"], w["end"])
        for w in fixture["saaras_response"]["words"]
    ]
    alignment = align_scripts(ref, hyp)
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(500, json={"error": {"code": "internal_server_error", "message": "Boom"}})

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    real_sdk_client = SarvamAI(api_subscription_key="dummy", httpx_client=http_client)

    with pytest.raises(ApiError) as exc_info:
        review_mismatches(
            intended_script=fixture["intended_script"],
            observed_transcript=fixture["saaras_response"]["transcript"],
            alignment=alignment,
            client=real_sdk_client,
        )

    # max_retries=0 ensures only 1 HTTP call is sent on 500
    assert len(calls) == 1
    assert exc_info.value.status_code == 500
    assert calls[0]["model"] == "sarvam-105b"
    assert calls[0]["reasoning_effort"] is None
    assert calls[0]["max_tokens"] == 512
    assert calls[0]["response_format"] == {"type": "json_object"}


def test_review_prompt_uses_plain_text_input_and_unrelated_output_example():
    fixture = _load_meghalaya_fixture()
    ref = tokenize_script(fixture["intended_script"])
    hyp = [
        NormalizedWord(w["text"], w["text"].rstrip("।,"), w["start"], w["end"])
        for w in fixture["saaras_response"]["words"]
    ]
    alignment = align_scripts(ref, hyp)
    messages = build_review_messages(
        intended_script=fixture["intended_script"],
        observed_transcript=fixture["saaras_response"]["transcript"],
        alignment=alignment,
    )
    sys_msg, user_msg = messages[0]["content"], messages[1]["content"]

    assert '{"reviews":' in sys_msg
    assert "वीडियो" in sys_msg
    assert "--- INPUT ---" in user_msg
    assert "--- REQUIRED OUTPUT ---" in user_msg
    assert "issue_index: 0" in user_msg
    assert "intended_word: नदियाँ" in user_msg
    assert "observed_word: नदियां" in user_msg
    # Ensure input mismatches are plain text, not JSON lines that the model could echo
    assert '"start_seconds":' not in user_msg
    assert '"local_context":' not in user_msg


def test_recorded_meghalaya_demo_loads_without_api_calls_and_supports_decisions():
    def fail_if_called():
        raise AssertionError("Recorded demo must not instantiate or call SarvamAI")

    app = create_app(client_factory=fail_if_called)
    client_a = TestClient(app)
    client_b = TestClient(app)

    demo_res = client_a.post("/api/demo/meghalaya")
    assert demo_res.status_code == 200
    body = demo_res.json()
    assert body["is_recorded_demo"] is True
    assert "Recorded Demo" in body["demo_label"]
    assert body["analysis"]["audio_filename"] == "meghalaya_sample.wav"
    assert body["analysis"]["alignment"]["metrics"]["wer_percent"] == 1.37
    assert body["review"]["reviews"][0]["category"] == "orthographic_variant"
    assert body["review"]["reviews"][0]["suggested_caption_text"] == "नदियाँ"

    # Public sample audio is playable via session audio endpoint
    audio_res = client_a.get("/api/session/audio")
    assert audio_res.status_code == 200
    assert audio_res.headers["content-type"].startswith("audio/wav")
    assert len(audio_res.content) > 1000

    # Cross-session isolation remains intact
    assert client_b.get("/api/session/state").status_code == 404
    assert client_b.get("/api/session/audio").status_code == 404

    # Accept & Reject work interactively without calling Sarvam API
    accept_res = client_a.post("/api/decisions", json={"issue_index": 0, "decision": "accepted"})
    assert accept_res.status_code == 200
    assert (
        "3\n00:00:04,713 --> 00:00:06,603\nमेघालय में नदियाँ तेज़ बहती हैं।"
        in accept_res.json()["corrected_srt"]["srt_text"]
    )
    reject_res = client_a.post("/api/decisions", json={"issue_index": 0, "decision": "rejected"})
    assert reject_res.status_code == 200
    assert (
        "3\n00:00:04,713 --> 00:00:06,603\nमेघालय में नदियां तेज़ बहती हैं।"
        in reject_res.json()["corrected_srt"]["srt_text"]
    )

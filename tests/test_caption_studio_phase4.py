"""Phase 4 Multilingual Caption Studio fixture tests (zero live API calls, zero leaked secrets)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from bolobetter.app import create_app
from bolobetter.caption_studio import MAYURA_MODEL, SARVAM_TRANSLATE_MODEL
from bolobetter.srt import parse_srt_cues
from tests.test_audio import make_wav_bytes

MEGHALAYA_FIXTURE_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "meghalaya_saaras_and_105b.json"
)
REPO_ROOT = Path(__file__).resolve().parent.parent

SENTINEL_API_KEY = "sk_sentinel_phase4_secret_key"
SENTINEL_PRIVATE_MODEL = "sentinel-phase4-private-model"


SCRIPT_TRANSLATION_FIXTURES = [
    pytest.param(
        "mr-IN",
        "devanagari",
        "mayura:v1",
        "आपण निसर्ग आणि संस्कृती एकत्र पाहतो. मेघालयातील नद्या वेगाने वाहतात.",
        id="devanagari-marathi",
    ),
    pytest.param(
        "bn-IN",
        "bengali",
        "mayura:v1",
        "আমরা প্রকৃতি ও সংস্কৃতিকে একসাথে দেখি। মেঘালয়ে নদীগুলো দ্রুত বয়ে চলে।",
        id="bengali-script",
    ),
    pytest.param(
        "gu-IN",
        "gujarati",
        "mayura:v1",
        "આપણે પ્રકૃતિ અને સંસ્કૃતિને સાથે જોઈએ છીએ. મેઘાલયમાં નદીઓ ઝડપથી વહે છે.",
        id="gujarati-script",
    ),
    pytest.param(
        "pa-IN",
        "punjabi",
        "mayura:v1",
        "ਅਸੀਂ ਕੁਦਰਤ ਅਤੇ ਸੱਭਿਆਚਾਰ ਨੂੰ ਇਕੱਠੇ ਦੇਖਦੇ ਹਾਂ। ਮੇਘਾਲਿਆ ਵਿੱਚ ਨਦੀਆਂ ਤੇਜ਼ ਵਗਦੀਆਂ ਹਨ।",
        id="punjabi-gurmukhi",
    ),
    pytest.param(
        "ta-IN",
        "south_indian",
        "mayura:v1",
        "நாம் இயற்கையையும் பண்பாட்டையும் ஒன்றாகப் பார்க்கிறோம். மேகாலயாவில் ஆறுகள் வேகமாக ஓடுகின்றன.",
        id="south-indian-tamil",
    ),
    pytest.param(
        "te-IN",
        "south_indian",
        "mayura:v1",
        "మనం ప్రకృతిని మరియు సంస్కృతిని కలిసి చూస్తాము. మేఘాలయలో నదులు వేగంగా ప్రవహిస్తాయి.",
        id="south-indian-telugu",
    ),
    pytest.param(
        "kn-IN",
        "south_indian",
        "mayura:v1",
        "ನಾವು ಪ್ರಕೃತಿ ಮತ್ತು ಸಂಸ್ಕೃತಿಯನ್ನು ಒಟ್ಟಿಗೆ ನೋಡುತ್ತೇವೆ. ಮೇಘಾಲಯದಲ್ಲಿ ನದಿಗಳು ವೇಗವಾಗಿ ಹರಿಯುತ್ತವೆ.",
        id="south-indian-kannada",
    ),
    pytest.param(
        "ml-IN",
        "south_indian",
        "mayura:v1",
        "നാം പ്രകൃതിയെയും സംസ്കാരത്തെയും ഒരുമിച്ച് കാണുന്നു. മേഘാലയയിൽ നദികൾ വേഗത്തിൽ ഒഴുകുന്നു.",
        id="south-indian-malayalam",
    ),
    pytest.param(
        "od-IN",
        "odia",
        "mayura:v1",
        "ଆମେ ପ୍ରକୃତି ଏବଂ ସଂସ୍କୃତିକୁ ଏକାଠି ଦେଖୁ। ମେଘାଳୟରେ ନଦୀଗୁଡ଼ିକ ଦ୍ରୁତଗତିରେ ବହେ।",
        id="odia-od-in",
    ),
    pytest.param(
        "ur-IN",
        "extended_indic",
        "sarvam-translate:v1",
        "ہم قدرت اور ثقافت کو ایک ساتھ دیکھتے ہیں۔ میگھالیہ میں دریا تیز بہتے ہیں۔",
        id="extended-indic-urdu-formal",
    ),
]


class FakeTranslateApi:
    def __init__(self, *, handler=None, error=None):
        self.handler = handler
        self.error = error
        self.calls = []

    def translate(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        if self.handler is not None:
            text, src = self.handler(kwargs, len(self.calls))
        else:
            lines = [ln for ln in kwargs["input"].splitlines() if ln.strip()]
            text = "\n".join(f"[{kwargs['target_language_code']}] {ln}" for ln in lines)
            src = kwargs["source_language_code"]
        return SimpleNamespace(
            request_id=f"tr-req-{len(self.calls)}",
            translated_text=text,
            source_language_code=src,
        )


class FakeSttApi:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def transcribe(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakeChatApi:
    def __init__(self, raw_content: str):
        self.raw_content = raw_content
        self.calls = []

    def completions_v2(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            id="chat_phase4_fixture",
            model=kwargs.get("model"),
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=self.raw_content),
                )
            ],
        )


class FakePhase4Client:
    def __init__(self, *, stt_response=None, chat_content="", translate_handler=None, translate_error=None):
        self.speech_to_text = FakeSttApi(stt_response)
        self.chat = FakeChatApi(chat_content)
        self.text = FakeTranslateApi(handler=translate_handler, error=translate_error)


def _load_meghalaya_fixture():
    return json.loads(MEGHALAYA_FIXTURE_PATH.read_text(encoding="utf-8"))


def _prepare_approved_session(client: TestClient) -> dict:
    demo_res = client.post("/api/demo/meghalaya")
    assert demo_res.status_code == 200
    dec_res = client.post(
        "/api/decisions",
        json={"issue_index": 0, "decision": "accepted"},
    )
    assert dec_res.status_code == 200
    payload = dec_res.json()
    assert payload["caption_studio"]["approval"]["ready_for_translation"] is True
    return payload


def test_language_catalog_separates_verification_tiers_and_odia_rules():
    app = create_app(client_factory=lambda: FakePhase4Client())
    client = TestClient(app)

    res = client.get("/api/caption-studio/languages")
    assert res.status_code == 200
    data = res.json()

    langs = {item["code"]: item for item in data["languages"]}
    assert len(langs) == 23
    assert "or-IN" not in langs
    assert "od-IN" in langs
    assert "od-IN" in data["odia_note"]

    # Honest tier separation: only live-tested API/language pairs carry 'live_verified'.
    assert langs["hi-IN"]["stt_status"] == "live_verified"
    assert langs["hi-IN"]["translate_status"] == "fixture_verified"
    assert langs["hi-IN"]["tts_status"] == "live_verified"
    assert langs["en-IN"]["stt_status"] == "live_verified"
    assert langs["en-IN"]["tts_status"] == "documented_untested"
    assert langs["ta-IN"]["stt_status"] == "fixture_verified"
    assert langs["ta-IN"]["translate_status"] == "live_verified"
    assert langs["ta-IN"]["tts_status"] == "documented_untested"

    for code in ("mr-IN", "bn-IN", "gu-IN", "pa-IN", "te-IN", "kn-IN", "ml-IN", "od-IN"):
        assert langs[code]["mayura_supported"] is True
        assert langs[code]["sarvam_translate_supported"] is True
        assert langs[code]["translate_status"] == "fixture_verified"
        assert langs[code]["tts_supported"] is True
        assert len(langs[code]["compatible_tts_voices"]) >= 1

    # Extended Indic: Sarvam-Translate only, zero TTS support
    assert langs["ur-IN"]["mayura_supported"] is False
    assert langs["ur-IN"]["sarvam_translate_supported"] is True
    assert langs["ur-IN"]["translate_status"] == "fixture_verified"
    assert langs["ur-IN"]["tts_supported"] is False
    assert langs["ur-IN"]["tts_status"] == "unsupported"

    assert langs["as-IN"]["translate_status"] == "documented_untested"
    assert langs["ne-IN"]["tts_status"] == "unsupported"
    assert data["models"][MAYURA_MODEL]["max_chars"] == 1000
    assert data["models"][SARVAM_TRANSLATE_MODEL]["max_chars"] == 2000
    assert data["models"][SARVAM_TRANSLATE_MODEL]["modes"] == ["formal"]
    assert data["models"][SARVAM_TRANSLATE_MODEL]["supports_auto_source"] is False


def test_saaras_stt_accepts_multilingual_rest_codes_and_rejects_or_in():
    fixture = _load_meghalaya_fixture()
    for code, expected_text in (
        ("mr-IN", "निसर्ग सुंदर आहे"),
        ("bn-IN", "নদী দ্রুত বয়ে চলে"),
        ("ta-IN", "ஆறுகள் வேகமாக ஓடுகின்றன"),
        ("od-IN", "ନଦୀ ଦ୍ରୁତ ବହେ"),
    ):
        words = expected_text.split()
        stt_resp = SpeechToTextResponse.model_validate(
            {
                "request_id": f"stt-{code}",
                "transcript": expected_text,
                "language_code": code,
                "language_probability": 0.96,
                "words": [
                    {"text": w, "start": round(0.1 + i * 0.4, 3), "end": round(0.4 + i * 0.4, 3)}
                    for i, w in enumerate(words)
                ],
            }
        )
        fake_client = FakePhase4Client(stt_response=stt_resp, chat_content=json.dumps(fixture["sarvam_105b_response"]))
        app = create_app(client_factory=lambda c=fake_client: c)
        client = TestClient(app)

        res = client.post(
            "/api/analyze",
            data={"intended_script": expected_text, "mode": "transcribe", "language_code": code},
            files={"audio_file": ("sample.wav", make_wav_bytes(1.6), "audio/wav")},
        )
        assert res.status_code == 200
        assert res.json()["requested_language_code"] == code
        assert fake_client.speech_to_text.calls[0]["language_code"] == code

    bad_app = create_app(client_factory=lambda: FakePhase4Client())
    bad_client = TestClient(bad_app)
    res_or = bad_client.post(
        "/api/analyze",
        data={"intended_script": "ନଦୀ", "mode": "transcribe", "language_code": "or-IN"},
        files={"audio_file": ("odia.wav", make_wav_bytes(1.2), "audio/wav")},
    )
    assert res_or.status_code == 400
    assert "od-IN" in res_or.json()["detail"]


def test_translation_requires_human_approval_unless_explicitly_overridden():
    fake_client = FakePhase4Client()
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)

    demo_res = client.post("/api/demo/meghalaya")
    assert demo_res.status_code == 200
    assert demo_res.json()["caption_studio"]["approval"]["ready_for_translation"] is False
    assert demo_res.json()["caption_studio"]["approval"]["pending_count"] == 1

    blocked = client.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "hi-IN", "target_language_code": "ta-IN"},
    )
    assert blocked.status_code == 400
    assert "pending" in blocked.json()["detail"].lower()
    assert len(fake_client.text.calls) == 0

    override = client.post(
        "/api/caption-studio/translate",
        json={
            "source_language_code": "hi-IN",
            "target_language_code": "ta-IN",
            "allow_unapproved": True,
        },
    )
    assert override.status_code == 200
    assert len(fake_client.text.calls) == 1


@pytest.mark.parametrize("target_code,script_group,expected_model,sample_line", SCRIPT_TRANSLATION_FIXTURES)
def test_script_fixtures_translate_corrected_cues_with_verbatim_timestamps(
    target_code: str,
    script_group: str,
    expected_model: str,
    sample_line: str,
):
    def _handler(kwargs, _call_no):
        lines = [ln for ln in kwargs["input"].splitlines() if ln.strip()]
        out_lines = [f"{sample_line} ({idx + 1})" for idx, _ in enumerate(lines)]
        return "\n".join(out_lines), kwargs["source_language_code"]

    fake_client = FakePhase4Client(translate_handler=_handler)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)
    approved = _prepare_approved_session(client)

    expected_orig_cues = parse_srt_cues(approved["corrected_srt"]["srt_text"])
    assert "नदियाँ" in approved["corrected_srt"]["srt_text"]

    res = client.post(
        "/api/caption-studio/translate",
        json={
            "source_language_code": "hi-IN",
            "target_language_code": target_code,
            "model": "auto",
            "mode": "formal",
            "numerals_format": "international",
        },
    )
    assert res.status_code == 200
    payload = res.json()["translation"]

    assert payload["model"] == expected_model
    assert payload["target_language"]["script_group"] == script_group
    assert payload["latency_measured"] is True
    assert payload["latency_ms"] is not None
    assert payload["request_ids"] == ["tr-req-1"]

    cues = payload["cues"]
    assert len(cues) == len(expected_orig_cues)
    for orig_cue, trans_cue in zip(expected_orig_cues, cues):
        assert trans_cue["index"] == orig_cue.index
        assert trans_cue["start_srt"] == orig_cue.start_srt
        assert trans_cue["end_srt"] == orig_cue.end_srt
        assert sample_line in trans_cue["translated_text"]

    parsed_translated = parse_srt_cues(payload["translated_srt_text"])
    assert [(c.index, c.start_srt, c.end_srt) for c in parsed_translated] == [
        (c.index, c.start_srt, c.end_srt) for c in expected_orig_cues
    ]

    sdk_call = fake_client.text.calls[0]
    assert sdk_call["request_options"] == {"timeout_in_seconds": 60, "max_retries": 0}


def test_devanagari_hindi_target_from_english_source():
    fake_client = FakePhase4Client()
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)
    _prepare_approved_session(client)

    res = client.post(
        "/api/caption-studio/translate",
        json={
            "source_language_code": "en-IN",
            "target_language_code": "hi-IN",
            "model": "mayura:v1",
            "mode": "modern-colloquial",
            "output_script": "roman",
            "speaker_gender": "Female",
        },
    )
    assert res.status_code == 200
    assert res.json()["translation"]["model"] == MAYURA_MODEL
    assert fake_client.text.calls[0]["output_script"] == "roman"
    assert fake_client.text.calls[0]["speaker_gender"] == "Female"


def test_language_specific_validation_errors():
    fake_client = FakePhase4Client()
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)
    _prepare_approved_session(client)

    # Odia 'or-IN' rejected with explicit 'od-IN' correction
    res_or = client.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "hi-IN", "target_language_code": "or-IN"},
    )
    assert res_or.status_code == 400
    assert "od-IN" in res_or.json()["detail"]

    # Extended Indic Urdu rejected under mayura:v1
    res_ur_mayura = client.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "hi-IN", "target_language_code": "ur-IN", "model": "mayura:v1"},
    )
    assert res_ur_mayura.status_code == 400
    assert SARVAM_TRANSLATE_MODEL in res_ur_mayura.json()["detail"]

    # Sarvam-Translate rejects source='auto', non-formal mode, and output_script
    res_auto = client.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "auto", "target_language_code": "ur-IN", "model": "auto"},
    )
    assert res_auto.status_code == 400
    assert "auto" in res_auto.json()["detail"].lower()

    res_colloquial = client.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "hi-IN", "target_language_code": "ur-IN", "mode": "code-mixed"},
    )
    assert res_colloquial.status_code == 400
    assert "formal" in res_colloquial.json()["detail"].lower()

    res_script = client.post(
        "/api/caption-studio/translate",
        json={
            "source_language_code": "hi-IN",
            "target_language_code": "ta-IN",
            "model": "sarvam-translate:v1",
            "output_script": "roman",
        },
    )
    assert res_script.status_code == 400
    assert "output_script" in res_script.json()["detail"]

    # Identical source & target rejected cleanly
    res_same = client.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "hi-IN", "target_language_code": "hi-IN"},
    )
    assert res_same.status_code == 400
    assert len(fake_client.text.calls) == 0


def test_newline_mismatch_fallback_and_cue_editing_preserve_timestamps():
    # First verify default strict mode makes 1 call only and rejects line-count shifts without extra fallback calls.
    def _single_line_handler(kwargs, call_no):
        return "SINGLE_COLLAPSED_LINE", "hi-IN"

    strict_client = FakePhase4Client(translate_handler=_single_line_handler)
    strict_app = create_app(client_factory=lambda: strict_client)
    strict_test_client = TestClient(strict_app)
    _prepare_approved_session(strict_test_client)

    blocked = strict_test_client.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "hi-IN", "target_language_code": "ta-IN"},
    )
    assert blocked.status_code == 422
    assert len(strict_client.text.calls) == 1
    assert "SINGLE_COLLAPSED_LINE" in blocked.json()["detail"]

    # When allow_per_cue_fallback=True is explicitly enabled, fall back per cue for 1:1 timestamp preservation.
    def _fallback_handler(kwargs, call_no):
        if call_no == 1:
            return "SINGLE_COLLAPSED_LINE", "hi-IN"
        return f"தமிழ் வரி {call_no - 1}", "hi-IN"

    fake_client = FakePhase4Client(translate_handler=_fallback_handler)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)
    approved = _prepare_approved_session(client)
    orig_cues = parse_srt_cues(approved["corrected_srt"]["srt_text"])

    tr_res = client.post(
        "/api/caption-studio/translate",
        json={
            "source_language_code": "hi-IN",
            "target_language_code": "ta-IN",
            "allow_per_cue_fallback": True,
        },
    )
    assert tr_res.status_code == 200
    tr_data = tr_res.json()["translation"]
    assert tr_data["api_call_count"] == 1 + len(orig_cues)
    assert len(tr_data["cues"]) == len(orig_cues)

    # Edit cue #1 manually and confirm timestamps remain bit-for-bit identical.
    edited_text = "எண் ஒன்றிற்கான திருத்தப்பட்ட தமிழ் வசனம்"
    edit_res = client.put(
        "/api/caption-studio/cues",
        json={"edits": [{"index": orig_cues[0].index, "translated_text": edited_text}]},
    )
    assert edit_res.status_code == 200
    updated = edit_res.json()["translation"]
    assert updated["cues"][0]["translated_text"] == edited_text
    assert updated["cues"][0]["is_edited"] is True
    assert updated["cues"][0]["start_srt"] == orig_cues[0].start_srt
    assert updated["cues"][0]["end_srt"] == orig_cues[0].end_srt
    assert edited_text in updated["translated_srt_text"]

    # Reject empty edit and invalid cue index.
    assert (
        client.put("/api/caption-studio/cues", json={"edits": [{"index": 1, "translated_text": "   "}]}).status_code
        == 400
    )
    assert (
        client.put("/api/caption-studio/cues", json={"edits": [{"index": 999, "translated_text": "ok"}]}).status_code
        == 400
    )

    # Changing a Phase 2 decision invalidates stale translated captions.
    rev_dec = client.post("/api/decisions", json={"issue_index": 0, "decision": "rejected"})
    assert rev_dec.status_code == 200
    assert rev_dec.json()["caption_studio"]["translation"] is None


def test_session_isolation_and_safe_api_error_without_secret_leaks(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", SENTINEL_API_KEY)
    monkeypatch.setenv("SARVAM_TTS_MODEL", SENTINEL_PRIVATE_MODEL)

    api_err = ApiError(
        status_code=429,
        body={"message": f"Rate limit exceeded for key {SENTINEL_API_KEY} and {SENTINEL_PRIVATE_MODEL}"},
    )
    fake_client = FakePhase4Client(translate_error=api_err)
    app = create_app(client_factory=lambda: fake_client)

    client_a = TestClient(app)
    client_b = TestClient(app)

    _prepare_approved_session(client_a)

    # Client B without cookie cannot access or mutate Client A captions.
    assert client_b.get("/api/caption-studio/state").status_code == 404
    assert (
        client_b.post(
            "/api/caption-studio/translate",
            json={"source_language_code": "hi-IN", "target_language_code": "bn-IN"},
        ).status_code
        == 404
    )

    # API error preserves status code cleanly and redacts secrets.
    err_res = client_a.post(
        "/api/caption-studio/translate",
        json={"source_language_code": "hi-IN", "target_language_code": "bn-IN"},
    )
    assert err_res.status_code == 429
    detail = err_res.json()["detail"]
    assert SENTINEL_API_KEY not in detail
    assert SENTINEL_PRIVATE_MODEL not in detail
    assert "429" in detail


def test_multi_batch_character_splitting_and_limit_guard():
    from bolobetter.caption_studio import (
        CaptionTranslationValidationError,
        translate_approved_cues,
        validate_translation_options,
    )

    srt_3_cues = (
        "1\n00:00:00,000 --> 00:00:04,000\n" + ("क" * 450) + "\n\n"
        "2\n00:00:04,100 --> 00:00:08,000\n" + ("ख" * 450) + "\n\n"
        "3\n00:00:08,100 --> 00:00:12,000\n" + ("ग" * 450) + "\n"
    )
    fake_client = FakePhase4Client()
    opts = validate_translation_options(
        source_language_code="hi-IN",
        target_language_code="bn-IN",
        model="mayura:v1",
    )
    result = translate_approved_cues(srt_text=srt_3_cues, options=opts, client=fake_client)
    # 450 + 1 + 450 = 901 <= 1000 (batch 1: 2 cues); 450 > remaining -> batch 2: cue 3
    assert result.api_call_count == 2
    assert len(result.cues) == 3
    assert result.cues[2].start_srt == "00:00:08,100"
    assert result.cues[2].end_srt == "00:00:12,000"

    oversized_single_cue = "1\n00:00:00,000 --> 00:00:04,000\n" + ("क" * 1001) + "\n"
    with pytest.raises(CaptionTranslationValidationError, match="1000-char"):
        translate_approved_cues(srt_text=oversized_single_cue, options=opts, client=fake_client)


def test_group_srt_cues_into_sentences_preserves_spans_and_unclosed_eof():
    from bolobetter.demo import load_meghalaya_recorded_demo
    from bolobetter.srt import (
        export_corrected_srt,
        group_srt_cues_into_sentences,
        srt_timestamp_to_ms,
    )

    demo = load_meghalaya_recorded_demo()
    orig_srt = export_corrected_srt(
        demo.analysis.observed_words,
        potential_issues=demo.analysis.alignment.potential_issues,
        reviews=demo.reviews,
        decisions={0: "accepted"},
    ).srt_text
    orig_cues = parse_srt_cues(orig_srt)
    assert len(orig_cues) == 11

    grouped = group_srt_cues_into_sentences(orig_cues)
    assert len(grouped) == 6
    assert [g.source_cue_indices for g in grouped] == [
        (1, 2),
        (3,),
        (4, 5),
        (6, 7),
        (8, 9, 10),
        (11,),
    ]

    orig_by_idx = {c.index: c for c in orig_cues}
    prev_end_ms = -1
    covered = []
    for pos, g in enumerate(grouped, start=1):
        assert g.index == pos
        first_orig = orig_by_idx[g.source_cue_indices[0]]
        last_orig = orig_by_idx[g.source_cue_indices[-1]]
        assert g.start_srt == first_orig.start_srt
        assert g.end_srt == last_orig.end_srt

        s_ms = srt_timestamp_to_ms(g.start_srt)
        e_ms = srt_timestamp_to_ms(g.end_srt)
        assert s_ms <= e_ms
        assert s_ms >= prev_end_ms
        prev_end_ms = e_ms
        covered.extend(g.source_cue_indices)

    assert covered == [c.index for c in orig_cues]

    # Verify trailing cues lacking terminal punctuation still emit safely.
    unclosed_cues = parse_srt_cues(
        "1\n00:00:00,000 --> 00:00:01,500\nपहला हिस्सा\n\n"
        "2\n00:00:01,600 --> 00:00:03,000\nबिना विराम समाप्त\n"
    )
    unclosed_groups = group_srt_cues_into_sentences(unclosed_cues)
    assert len(unclosed_groups) == 1
    assert unclosed_groups[0].start_srt == "00:00:00,000"
    assert unclosed_groups[0].end_srt == "00:00:03,000"
    assert unclosed_groups[0].source_cue_indices == (1, 2)


def test_sentence_aware_srt_translation_keeps_original_11_cues_and_timestamps():
    from bolobetter.caption_studio import (
        CaptionTranslationValidationError,
        translate_approved_cues,
        validate_translation_options,
    )
    from bolobetter.srt import srt_timestamp_to_ms

    tamil_sentences = [
        "கட்டப்படாமல் வளர்க்கப்பட்ட ஒரு பாலத்தை கற்பனை செய்து பாருங்கள்.",
        "மேகாலயாவில் ஆறுகள் வேகமாக ஓடுகின்றன.",
        "காசி சமூகம் ரப்பர் மரங்களின் வேர்களை ஆற்றின் குறுக்கே வளர வழிநடத்தியது.",
        "தலைமுறை தலைமுறையாக மக்கள் அந்த வேர்களை ஒன்றாகப் பின்னினார்கள்.",
        "காலப்போக்கில் பாலம் இன்னும் வலிமையானது. ஒரு கிராமத்தில் இதுபோன்ற இரண்டு பாலங்கள் ஒன்றின் மேல் ஒன்றாக உள்ளன.",
        "இந்த அற்புதத்தை மனிதனும் இயற்கையும் இணைந்து நிகழ்த்தினர்.",
    ]

    def _sentence_handler(kwargs, call_no):
        # Verify each request has complete text without cue-separator newlines
        assert "\n" not in kwargs["input"]
        return f"{tamil_sentences[call_no - 1]}\n", "hi-IN"

    fake_client = FakePhase4Client(translate_handler=_sentence_handler)
    app = create_app(client_factory=lambda: fake_client)
    client = TestClient(app)
    approved = _prepare_approved_session(client)
    orig_11_cues = parse_srt_cues(approved["corrected_srt"]["srt_text"])
    assert len(orig_11_cues) == 11

    res = client.post(
        "/api/caption-studio/translate",
        json={
            "source_language_code": "hi-IN",
            "target_language_code": "ta-IN",
            "model": "mayura:v1",
            "mode": "formal",
            "translation_unit": "sentence",
        },
    )
    assert res.status_code == 200
    payload = res.json()["translation"]

    assert payload["translation_unit"] == "sentence"
    assert payload["model"] == MAYURA_MODEL
    assert payload["api_call_count"] == 6
    assert len(fake_client.text.calls) == 6
    for sdk_call in fake_client.text.calls:
        assert sdk_call["request_options"] == {"timeout_in_seconds": 60, "max_retries": 0}

    # Original 11-cue SRT remains completely unchanged!
    preserved_orig = parse_srt_cues(payload["original_srt_text"])
    assert len(preserved_orig) == 11
    assert [(c.index, c.start_srt, c.end_srt, c.text) for c in preserved_orig] == [
        (c.index, c.start_srt, c.end_srt, c.text) for c in orig_11_cues
    ]

    cues = payload["cues"]
    assert len(cues) == 6
    assert cues[0]["start_srt"] == orig_11_cues[0].start_srt
    assert cues[-1]["end_srt"] == orig_11_cues[-1].end_srt
    assert cues[0]["source_cue_indices"] == [1, 2]
    assert cues[0]["end_srt"] == orig_11_cues[1].end_srt
    assert cues[4]["source_cue_indices"] == [8, 9, 10]
    assert cues[4]["start_srt"] == orig_11_cues[7].start_srt
    assert cues[4]["end_srt"] == orig_11_cues[9].end_srt

    parsed_trans = parse_srt_cues(payload["translated_srt_text"])
    assert len(parsed_trans) == 6
    prev_end_ms = -1
    for expected_cue, srt_cue in zip(cues, parsed_trans):
        assert srt_cue.index == expected_cue["index"]
        assert srt_cue.start_srt == expected_cue["start_srt"]
        assert srt_cue.end_srt == expected_cue["end_srt"]
        s_ms = srt_timestamp_to_ms(srt_cue.start_srt)
        e_ms = srt_timestamp_to_ms(srt_cue.end_srt)
        assert s_ms <= e_ms
        assert s_ms >= prev_end_ms
        prev_end_ms = e_ms

    # Editing a sentence-grouped cue preserves source_cue_indices, first_start/last_end, and original 11-cue SRT.
    edited_s3 = "திருத்தப்பட்ட மூன்றாவது தமிழ் வாக்கியம்."
    edit_res = client.put(
        "/api/caption-studio/cues",
        json={"edits": [{"index": 3, "translated_text": edited_s3}]},
    )
    assert edit_res.status_code == 200
    edited_payload = edit_res.json()["translation"]
    assert edited_payload["translation_unit"] == "sentence"
    assert edited_payload["cues"][2]["translated_text"] == edited_s3
    assert edited_payload["cues"][2]["source_cue_indices"] == [4, 5]
    assert edited_payload["cues"][2]["start_srt"] == orig_11_cues[3].start_srt
    assert edited_payload["cues"][2]["end_srt"] == orig_11_cues[4].end_srt
    assert len(parse_srt_cues(edited_payload["original_srt_text"])) == 11

    # Invalid translation_unit rejected cleanly before API calls
    bad_unit = client.post(
        "/api/caption-studio/translate",
        json={
            "source_language_code": "hi-IN",
            "target_language_code": "ta-IN",
            "translation_unit": "paragraph",
        },
    )
    assert bad_unit.status_code == 400
    assert len(fake_client.text.calls) == 6

    # Oversized merged sentence (>1000 chars) rejected before any API call
    oversized_sentence_srt = (
        "1\n00:00:00,000 --> 00:00:02,000\n" + ("क" * 600) + "\n\n"
        "2\n00:00:02,100 --> 00:00:04,000\n" + ("ख" * 450) + "।\n"
    )
    zero_client = FakePhase4Client()
    opts = validate_translation_options(
        source_language_code="hi-IN",
        target_language_code="ta-IN",
        model="mayura:v1",
        translation_unit="sentence",
    )
    with pytest.raises(CaptionTranslationValidationError, match="1000-char"):
        translate_approved_cues(srt_text=oversized_sentence_srt, options=opts, client=zero_client)
    assert len(zero_client.text.calls) == 0


def test_frontend_ui_exposes_phase4_controls_without_secrets():
    from bolobetter.sarvam_client import get_sensitive_redaction_values

    html = (REPO_ROOT / "bolobetter" / "static" / "index.html").read_text(encoding="utf-8")
    js = (REPO_ROOT / "bolobetter" / "static" / "app.js").read_text(encoding="utf-8")

    for marker in (
        'id="caption-studio-section"',
        'id="cs-target-lang"',
        'id="cs-unit-select"',
        'id="cs-review-caution-note"',
        'id="cs-review-status-pill"',
        "Human Review Required",
        'id="cs-cues-list"',
        'id="cs-download-srt-btn"',
        'id="cs-matrix-body"',
        "Live Verified",
        "Fixture Verified",
        "Documented (Untested)",
    ):
        assert marker in html

    for forbidden in ("sk_", "api-subscription-key", "Sarvam-Beta-Private"):
        assert forbidden not in html
        assert forbidden not in js

    for configured_secret in get_sensitive_redaction_values():
        assert configured_secret.lower() not in html.lower()
        assert configured_secret.lower() not in js.lower()

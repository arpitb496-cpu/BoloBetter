"""Offline unit, labeled test-set, and mocked Sarvam Prism Decisions API tests for Phase 8."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError
from sarvamai.types.speech_to_text_response import SpeechToTextResponse
from sarvamai.types.system_one_answer import SystemOneAnswer_Choice, SystemOneAnswer_Score
from sarvamai.types.system_one_response import SystemOneResponse
from sarvamai.types.system_one_usage import SystemOneUsage

from bolobetter.alignment import AlignedToken, align_scripts
from bolobetter.app import create_app
from bolobetter.meaning_check import (
    HONEST_LIMITATIONS,
    assess_alignment_meaning,
    classify_issue_meaning,
)
from bolobetter.normalization import tokenize_script, tokenize_stt_words
from bolobetter.prism_decisions import (
    SARVAM_PRISM_MODEL,
    evaluate_alignment_with_prism,
    is_prism_enabled,
)
from tests.test_audio import make_wav_bytes

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTSET_PATH = REPO_ROOT / "tests" / "fixtures" / "phase8_meaning_testset.json"


class _FakeDecisionsClient:
    def __init__(self, *, choice: str = "check_wording", score: float = 3.0, fail_exc: Exception | None = None) -> None:
        self.calls = []
        self._choice = choice
        self._score = score
        self._fail_exc = fail_exc
        self.decisions = SimpleNamespace(create=self._create)
        self.speech_to_text = SimpleNamespace(transcribe=self._stt)

    def _stt(self, **kwargs):
        return SpeechToTextResponse.model_validate(
            {
                "request_id": "req_p8_stt",
                "transcript": "₹50,000 फरवरी में करना",
                "language_code": "hi-IN",
                "language_probability": 0.99,
                "words": [
                    {"text": "₹50,000", "start": 0.20, "end": 0.85},
                    {"text": "फरवरी", "start": 0.90, "end": 1.35},
                    {"text": "में", "start": 1.40, "end": 1.55},
                    {"text": "करना", "start": 1.65, "end": 2.05},
                ],
            }
        )

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._fail_exc is not None:
            raise self._fail_exc
        probs = {
            "harmless_variant": 0.78 if self._choice == "harmless_variant" else 0.10,
            "check_wording": 0.75 if self._choice == "check_wording" else 0.15,
            "critical_meaning_change": 0.82 if self._choice == "critical_meaning_change" else 0.07,
        }
        return SystemOneResponse(
            model=SARVAM_PRISM_MODEL,
            answers={
                "meaning_impact": SystemOneAnswer_Choice(
                    choice=self._choice,
                    confidence=probs[self._choice],
                    probabilities=probs,
                ),
                "review_urgency": SystemOneAnswer_Score(
                    score=self._score,
                    confidence=0.81,
                    legend={"1_ignore": "Ignore", "5_critical": "Critical"},
                    probabilities={"1_ignore": 0.1, "3_medium": 0.2, "5_critical": 0.7},
                ),
            },
            usage=SystemOneUsage(input_tokens=100, output_tokens=20),
        )


def test_labeled_meaning_testset_separates_orthographic_from_critical():
    dataset = json.loads(TESTSET_PATH.read_text(encoding="utf-8"))
    cases = dataset["cases"]
    assert len(cases) >= 16

    for idx, case in enumerate(cases):
        intended = case["intended_word"]
        observed = case["observed_word"]
        status = "changed" if (intended and observed) else ("missing" if intended else "extra")
        token = AlignedToken(
            status=status,
            intended=intended,
            observed=observed,
            intended_normalized=intended,
            observed_normalized=observed,
            start=1.0 if observed else None,
            end=1.4 if observed else None,
            nearest_spoken_anchor=1.0,
            ref_index=0 if intended else None,
            hyp_index=0 if observed else None,
        )
        finding = classify_issue_meaning(token, issue_index=idx)
        assert finding.severity == case["expected_severity"], case["id"]
        assert finding.category == case["expected_category"], case["id"]


def test_alignment_meaning_assessment_preserves_asr_timestamps_and_limitations():
    ref = tokenize_script("₹15,000 जनवरी में नहीं करना")
    hyp = tokenize_stt_words(
        [
            {"text": "₹50,000", "start": 0.20, "end": 0.85},
            {"text": "फरवरी", "start": 0.90, "end": 1.35},
            {"text": "में", "start": 1.40, "end": 1.55},
            {"text": "करना", "start": 1.65, "end": 2.05},
        ]
    )
    alignment = align_scripts(ref, hyp)
    assessed = assess_alignment_meaning(alignment)

    assert assessed["summary"]["critical_count"] == 3
    assert assessed["summary"]["harmless_count"] == 0
    assert assessed["summary"]["auto_correction_applied"] is False
    assert "never prove pronunciation" in assessed["honest_limitations"].lower()
    assert HONEST_LIMITATIONS == assessed["honest_limitations"]

    # Fixture word times and nearest_spoken_anchor remain intact
    by_intended = {item["intended"]: item for item in assessed["items"]}
    assert by_intended["₹15,000"]["start"] == 0.20
    assert by_intended["₹15,000"]["end"] == 0.85
    assert by_intended["जनवरी"]["start"] == 0.90
    assert by_intended["नहीं"]["nearest_spoken_anchor"] == 1.55


def test_prism_disabled_by_default_and_deterministic_precedence_when_enabled(monkeypatch):
    assert is_prism_enabled({}) is False
    monkeypatch.delenv("BOLOBETTER_PRISM_ENABLED", raising=False)
    assert is_prism_enabled() is False

    ref = tokenize_script("₹15,000 तीन जनवरी में नहीं करना")
    hyp = tokenize_stt_words(
        [
            {"text": "₹50,000", "start": 0.2, "end": 0.8},
            {"text": "3", "start": 0.85, "end": 1.05},
            {"text": "फरवरी", "start": 1.1, "end": 1.5},
            {"text": "में", "start": 1.55, "end": 1.7},
            {"text": "करना", "start": 1.8, "end": 2.2},
        ]
    )
    alignment = align_scripts(ref, hyp)

    # Even if Prism classifies everything as harmless_variant with score=1.0,
    # deterministic currency/date/negation findings MUST retain severity="critical".
    fake = _FakeDecisionsClient(choice="harmless_variant", score=1.0)
    merged = evaluate_alignment_with_prism(
        intended_script="₹15,000 तीन जनवरी में नहीं करना",
        observed_transcript="₹50,000 3 फरवरी में करना",
        alignment=alignment,
        client=fake,
        environ={"BOLOBETTER_PRISM_ENABLED": "true"},
    )
    assert len(fake.calls) == 4
    first_call = fake.calls[0]
    assert first_call["model"] == "sarvam-prism"
    assert first_call["request_options"]["max_retries"] == 0
    assert "criteria" in first_call["questions"]["meaning_impact"]
    assert "criteria" in first_call["questions"]["review_urgency"]

    by_intended = {item["intended"]: item for item in merged["items"]}
    assert by_intended["₹15,000"]["final_severity"] == "critical"
    assert by_intended["₹15,000"]["precedence_applied"] is True
    assert by_intended["तीन"]["final_severity"] == "low"
    assert by_intended["जनवरी"]["final_severity"] == "critical"
    assert by_intended["जनवरी"]["precedence_applied"] is True
    assert by_intended["नहीं"]["final_severity"] == "critical"
    assert by_intended["नहीं"]["precedence_applied"] is True
    assert merged["summary"]["auto_correction_applied"] is False


def test_meaning_review_endpoint_disabled_default_enabled_mocked_and_isolated(monkeypatch):
    fake = _FakeDecisionsClient(choice="critical_meaning_change", score=5.0)
    client_a = TestClient(create_app(client_factory=lambda: fake))
    client_b = TestClient(create_app(client_factory=lambda: fake))

    # 1. Analyze creates session + deterministic meaning_assessment
    monkeypatch.delenv("BOLOBETTER_PRISM_ENABLED", raising=False)
    res = client_a.post(
        "/api/analyze",
        data={"intended_script": "₹15,000 जनवरी में नहीं करना", "mode": "transcribe", "language_code": "hi-IN"},
        files={"audio_file": ("test.wav", make_wav_bytes(2.5), "audio/wav")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["meaning_assessment"]["summary"]["critical_count"] == 3
    assert body["meaning_assessment"]["summary"]["prism_enabled"] is False

    # 2. Prism endpoint disabled by default -> 503 and zero Prism calls
    disabled_res = client_a.post("/api/meaning-review")
    assert disabled_res.status_code == 503
    assert fake.calls == []

    # 3. Cross-session isolation -> 404
    monkeypatch.setenv("BOLOBETTER_PRISM_ENABLED", "true")
    assert client_b.post("/api/meaning-review").status_code == 404

    # 4. Enabled mocked Prism call -> attaches advisories without auto-correction
    ok_res = client_a.post("/api/meaning-review")
    assert ok_res.status_code == 200
    ok_body = ok_res.json()
    assert ok_body["prism_enabled"] is True
    assert ok_body["meaning_assessment"]["summary"]["prism_enabled"] is True
    assert ok_body["meaning_assessment"]["summary"]["auto_correction_applied"] is False
    assert len(fake.calls) == 3

    # 5. ApiError sanitizes configured SARVAM_API_KEY cleanly
    monkeypatch.setenv("SARVAM_API_KEY", "offline-prism-redaction-marker")
    err_fake = _FakeDecisionsClient(
        fail_exc=ApiError(status_code=503, body={"error": {"message": "Failed key offline-prism-redaction-marker"}})
    )
    client_err = TestClient(create_app(client_factory=lambda: err_fake))
    client_err.post(
        "/api/analyze",
        data={"intended_script": "₹15,000 जनवरी में नहीं करना"},
        files={"audio_file": ("err.wav", make_wav_bytes(2.5), "audio/wav")},
    )
    err_res = client_err.post("/api/meaning-review")
    assert err_res.status_code == 503
    assert "offline-prism-redaction-marker" not in err_res.text

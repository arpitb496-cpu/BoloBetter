"""Mocked offline tests for Phase 10 hardened local-only Content Studio Dubbing."""

from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from bolobetter.app import create_app
from bolobetter.dubbing import (
    DUBBING_MAX_DURATION_SECONDS,
    DUBBING_MIN_DURATION_SECONDS,
    DUBBING_PRESET_VOICE_IDS,
    DUBBING_SOURCE_LANGUAGES,
    DUBBING_TARGET_LANGUAGES,
    DubbingTimeoutError,
    DubbingUpstreamError,
    DubbingValidationError,
    GlobalDubbingCoordinator,
    estimate_dubbing_credits,
    get_dubbing_catalog,
    is_dubbing_enabled,
    run_dubbing_job,
)
from tests.test_audio import make_wav_bytes

REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeDubbingSDK:
    def __init__(
        self,
        *,
        statuses=("queued", "in_progress", "completed"),
        export_ready_on_call: int = 1,
        fail_message: str = "",
        upload_status: int = 200,
        upload_url: str = "https://signed.example.invalid/upload?sig=secret_upload_sig",
        audio_dl_url: str = "https://signed.example.invalid/dub.wav?sig=secret_audio_sig",
        srt_dl_url: str = "https://signed.example.invalid/dub.srt?sig=secret_srt_sig",
        fail_create: bool = False,
    ) -> None:
        self.create_calls = []
        self.upload_calls = []
        self.start_calls = []
        self.live_calls = 0
        self.export_calls = 0
        self._statuses = list(statuses)
        self._export_ready_on_call = export_ready_on_call
        self._fail_message = fail_message
        self._upload_status = upload_status
        self._upload_url = upload_url
        self._audio_dl_url = audio_dl_url
        self._srt_dl_url = srt_dl_url
        self._fail_create = fail_create

    def create(self, **kwargs):
        self.create_calls.append(kwargs)
        if self._fail_create:
            raise RuntimeError("Upstream create ambiguous error at https://signed.example.invalid/err")
        return SimpleNamespace(
            status="success",
            message="created",
            data=SimpleNamespace(
                job_id="dub_job_secret_98765",
                upload_url=self._upload_url,
                voice_cloning=kwargs.get("voice_cloning"),
                voice_id=kwargs.get("voice_id"),
                pace_preset=kwargs.get("pace_preset"),
            ),
        )

    def upload(self, upload_url, file_obj, **kwargs):
        self.upload_calls.append((upload_url, file_obj.read(), kwargs))
        return SimpleNamespace(status_code=self._upload_status)

    def start(self, *, job_id, **kwargs):
        self.start_calls.append((job_id, kwargs))
        return SimpleNamespace(
            status="success",
            message="started",
            data=SimpleNamespace(job_id=job_id, status="queued", task_id="task_1"),
        )

    def get_live_status(self, job_id, **kwargs):
        idx = min(self.live_calls, len(self._statuses) - 1)
        self.live_calls += 1
        st = self._statuses[idx]
        return SimpleNamespace(
            status="success",
            message="ok",
            data=SimpleNamespace(
                job_id=job_id,
                status=st,
                progress=100 if st == "completed" else 40,
                error_message=self._fail_message if st == "failed" else None,
            ),
        )

    def get_export_status(self, job_id, **kwargs):
        self.export_calls += 1
        ready = self.export_calls >= self._export_ready_on_call
        exports = [
            SimpleNamespace(
                id="exp_audio_1",
                export_type="audio",
                target_language="en-IN",
                status="completed",
                download_url=self._audio_dl_url,
            ),
            SimpleNamespace(
                id="exp_srt_1",
                export_type="srt",
                target_language="en-IN",
                status="completed" if ready else "in_progress",
                download_url=self._srt_dl_url if ready else None,
            ),
        ]
        return SimpleNamespace(
            status="success",
            message="ok",
            data=SimpleNamespace(exports=exports),
        )


class _FakeClient:
    def __init__(self, dubbing_sdk: _FakeDubbingSDK) -> None:
        self.dubbing = dubbing_sdk


def test_dubbing_catalog_15_voices_39_sources_12_targets_and_public_isolated(monkeypatch):
    monkeypatch.delenv("BOLOBETTER_DUBBING_ENABLED", raising=False)
    assert is_dubbing_enabled() is False

    assert len(DUBBING_PRESET_VOICE_IDS) == 15
    assert "manan" in DUBBING_PRESET_VOICE_IDS
    assert "sumit" in DUBBING_PRESET_VOICE_IDS
    assert len(DUBBING_SOURCE_LANGUAGES) == 39
    assert len(DUBBING_TARGET_LANGUAGES) == 12
    assert "kok-IN" in DUBBING_SOURCE_LANGUAGES
    assert "kok-IN" not in DUBBING_TARGET_LANGUAGES

    cat = get_dubbing_catalog()
    assert cat["enabled"] is False
    assert cat["min_duration_seconds"] == DUBBING_MIN_DURATION_SECONDS
    assert cat["max_duration_seconds"] == DUBBING_MAX_DURATION_SECONDS
    assert len(cat["preset_voices"]) == 15
    assert len(cat["source_languages"]) == 39
    assert len(cat["target_languages"]) == 12

    public_html = (REPO_ROOT / "public" / "index.html").read_text(encoding="utf-8")
    public_js = (REPO_ROOT / "public" / "app.js").read_text(encoding="utf-8")
    assert "/api/dubbing" not in public_html
    assert "/api/dubbing" not in public_js


def test_dubbing_duration_bounds_non_finite_and_permission_guards():
    sdk = _FakeDubbingSDK()
    client = _FakeClient(sdk)
    wav = make_wav_bytes(5.0)

    # Reject < 1s, > 10s, NaN, +inf, -inf before any API call
    for bad_dur in (0.5, 10.5, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(DubbingValidationError):
            estimate_dubbing_credits(bad_dur, num_target_languages=1)
        with pytest.raises(DubbingValidationError):
            run_dubbing_job(
                audio_bytes=wav,
                content_type="audio/wav",
                duration_seconds=bad_dur,
                source_language_code="hi-IN",
                target_language_code="en-IN",
                voice_id="manan",
                audio_permission_confirmed=True,
                consent_confirmed=True,
                client=client,
            )

    # Missing permission or consent
    with pytest.raises(DubbingValidationError, match="permission"):
        run_dubbing_job(
            audio_bytes=wav,
            content_type="audio/wav",
            duration_seconds=5.0,
            source_language_code="hi-IN",
            target_language_code="en-IN",
            voice_id="sumit",
            audio_permission_confirmed=False,
            consent_confirmed=True,
            client=client,
        )
    with pytest.raises(DubbingValidationError, match="consent"):
        run_dubbing_job(
            audio_bytes=wav,
            content_type="audio/wav",
            duration_seconds=5.0,
            source_language_code="hi-IN",
            target_language_code="en-IN",
            voice_id="sumit",
            audio_permission_confirmed=True,
            consent_confirmed=False,
            client=client,
        )
    assert len(sdk.create_calls) == 0


def test_dubbing_delayed_exports_polled_separately_and_overall_deadline(monkeypatch):
    dub_wav = make_wav_bytes(4.0)
    dub_srt = "1\n00:00:00,000 --> 00:00:04,000\nDelayed export succeeded.\n"
    sdk = _FakeDubbingSDK(statuses=("completed",), export_ready_on_call=3)

    monkeypatch.setattr(
        "bolobetter.dubbing._default_download_bytes",
        lambda url: (dub_wav, "audio/wav") if "dub.wav" in url else (dub_srt.encode("utf-8"), "text/plain"),
    )

    res = run_dubbing_job(
        audio_bytes=make_wav_bytes(4.0),
        content_type="audio/wav",
        duration_seconds=4.0,
        source_language_code="hi-IN",
        target_language_code="en-IN",
        voice_id="manan",
        audio_permission_confirmed=True,
        consent_confirmed=True,
        client=_FakeClient(sdk),
        max_polls=5,
        max_export_polls=5,
        poll_interval_seconds=0.0,
    )
    assert res.live_poll_count == 1
    assert res.export_poll_count == 3
    assert "Delayed export succeeded." in res.dub_srt_text

    # Overall deadline triggers DubbingTimeoutError
    ticks = iter([0.0, 0.0, 100.0])
    sdk_slow = _FakeDubbingSDK(statuses=("in_progress",))
    with pytest.raises(DubbingTimeoutError, match="overall deadline"):
        run_dubbing_job(
            audio_bytes=make_wav_bytes(4.0),
            content_type="audio/wav",
            duration_seconds=4.0,
            source_language_code="hi-IN",
            target_language_code="en-IN",
            voice_id="sumit",
            audio_permission_confirmed=True,
            consent_confirmed=True,
            client=_FakeClient(sdk_slow),
            max_polls=5,
            poll_interval_seconds=0.0,
            overall_deadline_seconds=10.0,
            monotonic_fn=lambda: next(ticks, 100.0),
        )


def test_dubbing_background_job_export_redaction_and_cross_session_duplicate_guard(monkeypatch):
    monkeypatch.setenv("BOLOBETTER_DUBBING_ENABLED", "true")
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test_dub_secret_key")

    dub_wav = make_wav_bytes(4.5)
    dub_srt = "1\n00:00:00,000 --> 00:00:04,500\nThink of a bridge that was grown, not built.\n"
    sdk = _FakeDubbingSDK(statuses=("queued", "completed"), export_ready_on_call=2)
    client = _FakeClient(sdk)

    monkeypatch.setattr(
        "bolobetter.dubbing._default_download_bytes",
        lambda url: (dub_wav, "audio/wav") if "dub.wav" in url else (dub_srt.encode("utf-8"), "text/plain"),
    )

    coord = GlobalDubbingCoordinator(poll_interval_seconds=0.0, max_live_polls=5, max_export_polls=5)
    app = create_app(client_factory=lambda: client, dubbing_coordinator=coord)
    api1 = TestClient(app)
    api2 = TestClient(app)  # Distinct session

    demo_res = api1.post("/api/demo/meghalaya")
    orig_srt_before = demo_res.json()["corrected_srt"]

    src_wav = make_wav_bytes(8.0)
    run_res = api1.post(
        "/api/dubbing/run",
        data={
            "source_language_code": "hi-IN",
            "target_language_code": "en-IN",
            "voice_id": "ishita",
            "pace_preset": "normal",
            "audio_permission_confirmed": "true",
            "consent_confirmed": "true",
        },
        files={"audio_file": ("sample_8s.wav", src_wav, "audio/wav")},
    )
    assert run_res.status_code == 202

    # Wait briefly for background polling thread to finish
    status_payload = {}
    for _ in range(30):
        status_payload = api1.get("/api/dubbing/status").json()["dubbing"]
        if status_payload.get("completed"):
            break
        time.sleep(0.02)

    assert status_payload["completed"] is True
    assert status_payload["voice_cloning"] is False
    assert status_payload["num_speakers"] == 1
    assert status_payload["editor_flow"] is False
    assert "Human Review Required" in status_payload["review_notice"]

    # Zero leakage of job_id, signed URLs, or API key
    raw_text = run_res.text + api1.get("/api/dubbing/status").text + api1.get("/api/session/state").text
    assert "dub_job_secret_98765" not in raw_text
    assert "signed.example.invalid" not in raw_text
    assert "secret_upload_sig" not in raw_text
    assert "sk_test_dub_secret_key" not in raw_text

    # Original timestamps untouched
    assert api1.get("/api/session/state").json()["corrected_srt"] == orig_srt_before

    # Export endpoints work
    assert api1.get("/api/dubbing/audio").content == dub_wav
    srt_dl = api1.get("/api/dubbing/srt")
    assert srt_dl.status_code == 200
    assert "bolobetter-dub-en-in.srt" in srt_dl.headers.get("content-disposition", "")

    # Cross-session duplicate attempt rejected with 409; create never called again
    dup_other_session = api2.post(
        "/api/dubbing/run",
        data={
            "source_language_code": "hi-IN",
            "target_language_code": "en-IN",
            "voice_id": "ishita",
            "audio_permission_confirmed": "true",
            "consent_confirmed": "true",
        },
        files={"audio_file": ("sample_8s.wav", src_wav, "audio/wav")},
    )
    assert dup_other_session.status_code == 409
    assert len(sdk.create_calls) == 1


def test_dubbing_timeout_recovery_no_second_job_and_concurrent_prevention(monkeypatch):
    monkeypatch.setenv("BOLOBETTER_DUBBING_ENABLED", "true")
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test_dub_recover")

    dub_wav = make_wav_bytes(3.0)
    dub_srt = "1\n00:00:00,000 --> 00:00:03,000\nRecovered after timeout.\n"
    monkeypatch.setattr(
        "bolobetter.dubbing._default_download_bytes",
        lambda url: (dub_wav, "audio/wav") if "dub.wav" in url else (dub_srt.encode("utf-8"), "text/plain"),
    )

    # First, simulate a job that times out during background polling (live_calls=1 stays queued)
    sdk = _FakeDubbingSDK(statuses=("queued", "completed"))
    client = _FakeClient(sdk)
    coord = GlobalDubbingCoordinator(poll_interval_seconds=0.0, max_live_polls=1, max_export_polls=2)
    app = create_app(client_factory=lambda: client, dubbing_coordinator=coord)
    api1 = TestClient(app)
    api2 = TestClient(app)

    src_wav = make_wav_bytes(3.0)
    r1 = api1.post(
        "/api/dubbing/run",
        data={
            "source_language_code": "hi-IN",
            "target_language_code": "en-IN",
            "voice_id": "manan",
            "audio_permission_confirmed": "true",
            "consent_confirmed": "true",
        },
        files={"audio_file": ("s.wav", src_wav, "audio/wav")},
    )
    assert r1.status_code == 202

    st = {}
    for _ in range(30):
        st = api1.get("/api/dubbing/status").json()["dubbing"]
        if st.get("status") == "timed_out":
            break
        time.sleep(0.02)
    assert st["status"] == "timed_out"
    assert st["recoverable"] is True

    # Even after timeout, starting a new job from another session is BLOCKED (409)
    r_dup = api2.post(
        "/api/dubbing/run",
        data={
            "source_language_code": "hi-IN",
            "target_language_code": "en-IN",
            "voice_id": "manan",
            "audio_permission_confirmed": "true",
            "consent_confirmed": "true",
        },
        files={"audio_file": ("s.wav", src_wav, "audio/wav")},
    )
    assert r_dup.status_code == 409
    assert len(sdk.create_calls) == 1

    # Status-only recovery recovers completed exports without creating/starting a second job
    rec = api1.post("/api/dubbing/recover")
    assert rec.status_code == 200
    rec_data = rec.json()["dubbing"]
    assert rec_data["completed"] is True
    assert "Recovered after timeout." in rec_data["dub_srt_text"]
    assert len(sdk.create_calls) == 1
    assert len(sdk.start_calls) == 1

    # Concurrent start prevention across separate sessions when starting fresh
    sdk_conc = _FakeDubbingSDK()
    coord_conc = GlobalDubbingCoordinator(poll_interval_seconds=0.0, max_live_polls=3, max_export_polls=2)
    app_conc = create_app(client_factory=lambda: _FakeClient(sdk_conc), dubbing_coordinator=coord_conc)

    def _submit(_i: int) -> int:
        c = TestClient(app_conc)
        res = c.post(
            "/api/dubbing/run",
            data={
                "source_language_code": "hi-IN",
                "target_language_code": "en-IN",
                "voice_id": "sumit",
                "audio_permission_confirmed": "true",
                "consent_confirmed": "true",
            },
            files={"audio_file": ("c.wav", src_wav, "audio/wav")},
        )
        return res.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = list(pool.map(_submit, range(4)))
    assert codes.count(202) == 1
    assert codes.count(409) == 3
    assert len(sdk_conc.create_calls) == 1

    # Failure during create() still permanently blocks a second job
    sdk_err = _FakeDubbingSDK(fail_create=True)
    coord_err = GlobalDubbingCoordinator()
    app_err = create_app(client_factory=lambda: _FakeClient(sdk_err), dubbing_coordinator=coord_err)
    c_err = TestClient(app_err)
    first_err = c_err.post(
        "/api/dubbing/run",
        data={"audio_permission_confirmed": "true", "consent_confirmed": "true"},
        files={"audio_file": ("e.wav", src_wav, "audio/wav")},
    )
    assert first_err.status_code == 502
    assert "signed.example.invalid" not in first_err.text
    second_err = TestClient(app_err).post(
        "/api/dubbing/run",
        data={"audio_permission_confirmed": "true", "consent_confirmed": "true"},
        files={"audio_file": ("e.wav", src_wav, "audio/wav")},
    )
    assert second_err.status_code == 409
    assert len(sdk_err.create_calls) == 1

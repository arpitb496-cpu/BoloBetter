"""Tests verifying the isolated Vercel Hobby static public demo and deployment config."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from bolobetter.app import create_app
from bolobetter.sarvam_client import get_sensitive_redaction_values

REPO_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = REPO_ROOT / "public"


def test_vercel_hobby_static_config_and_ignore_isolation():
    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["framework"] is None
    assert vercel_cfg["buildCommand"] is None
    assert vercel_cfg["outputDirectory"] == "public"

    headers_rules = vercel_cfg.get("headers", [])
    audio_rule = next((r for r in headers_rules if r.get("source") == "/audio/(.*)"), None)
    assert audio_rule is not None
    header_map = {h["key"]: h["value"] for h in audio_rule["headers"]}
    assert header_map["Accept-Ranges"] == "bytes"

    # Only the isolated, default-OFF audio pilot and separate judge trial may exist in api/.
    api_files = sorted(p.relative_to(REPO_ROOT).as_posix() for p in (REPO_ROOT / "api").glob("**/*.py"))
    assert api_files == ["api/judge_trial.py", "api/public_custom_test.py"]
    assert vercel_cfg["functions"]["api/judge_trial.py"]["maxDuration"] == 35
    fn_cfg = vercel_cfg.get("functions", {}).get("api/public_custom_test.py", {})
    assert 1 <= fn_cfg.get("maxDuration", 0) <= 60

    vercelignore = (REPO_ROOT / ".vercelignore").read_text(encoding="utf-8")
    for pattern in (
        ".env",
        "bolobetter/app.py",
        "bolobetter/voice_lab.py",
        "bolobetter/doc_ai.py",
        "bolobetter/dictate.py",
        "bolobetter/caption_studio.py",
        "bolobetter/static/",
        "tests/",
        "verify_sarvam.py",
    ):
        assert pattern in vercelignore


def test_public_demo_assets_zero_secrets_and_zero_live_endpoints():
    expected_files = (
        PUBLIC_DIR / "index.html",
        PUBLIC_DIR / "app.js",
        PUBLIC_DIR / "caption-row.js",
        PUBLIC_DIR / "styles.css",
        PUBLIC_DIR / "audio" / "meghalaya_sample.wav",
        PUBLIC_DIR / "fixtures" / "meghalaya_recorded_demo.json",
        PUBLIC_DIR / "fixtures" / "meghalaya_tamil_sentence_demo.json",
    )
    for f in expected_files:
        assert f.is_file(), f"Missing public demo file: {f}"

    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")
    js += "\n" + (PUBLIC_DIR / "caption-row.js").read_text(encoding="utf-8")
    for script in ("creator.js", "caption-tools.js"):
        editor = (PUBLIC_DIR / script).read_text(encoding="utf-8")
        for forbidden in ("fetch(", "/api/", "XMLHttpRequest", "WebSocket", "sendBeacon", "localStorage",
                          "sessionStorage", "indexedDB", "innerHTML", "FormData", "serviceWorker"):
            assert forbidden not in editor
        assert f'src="/{script}"' in html
        js += "\n" + editor
    review = (PUBLIC_DIR / "review.js").read_text(encoding="utf-8")
    guide = (PUBLIC_DIR / "guide.js").read_text(encoding="utf-8")
    example = (PUBLIC_DIR / "fixtures/meghalaya_contrast.json").read_text(encoding="utf-8")
    combined = "\n".join((html, js, review, guide, example)).lower()
    import re

    cleaned_for_api_scan = combined.replace("https://docs.sarvam.ai/api/platform/data-retention", "")
    found_api_paths = set(re.findall(r"/api/[a-z0-9_/-]+", cleaned_for_api_scan))
    assert found_api_paths <= {"/api/public_custom_test"}
    assert "Try recorded demo" in html
    assert "Check my own audio" in html
    assert "disabled by default" in combined
    assert "retention &amp; third-party privacy disclosure" in combined
    assert "cannot promise zero third-party retention" in combined
    assert "docs.sarvam.ai/api/platform/data-retention" in combined

    assert "localstorage" in combined
    assert "/fixtures/meghalaya_recorded_demo.json" in combined
    assert "/fixtures/meghalaya_tamil_sentence_demo.json" in combined
    assert "/audio/meghalaya_sample.wav" in combined
    assert "human review required" in combined
    for workflow_marker in ("step 1 · listen", "step 2 · review", "step 3 · correct", "step 4 · export"):
        assert workflow_marker in combined
    assert 'lang="hi"' in combined
    assert 'lang="ta"' in combined
    assert "token-chip" in js

    local_html = (REPO_ROOT / "bolobetter" / "static" / "index.html").read_text(encoding="utf-8")
    for view_name in ("home", "script-review", "voice-lab", "captions", "report", "public-custom"):
        assert f'data-view="{view_name}"' in html
    for view_name in ("home", "script-review", "voice-lab", "captions", "report"):
        assert f'data-view="{view_name}"' in local_html

    # Strictly isolated from local-only Sarvam endpoints and credentials
    for forbidden_local_api in ("/api/analyze", "/api/review", "/api/voice-lab", "/api/caption-studio", "/api/script/"):
        assert forbidden_local_api not in combined
    for forbidden in (
        "sarvam_api_key",
        "sarvam_tts_model",
        "sk_",
        "sarvam-beta-private",
        "api.sarvam.ai",
        "bulbul",
    ):
        assert forbidden not in combined

    for configured_secret in get_sensitive_redaction_values():
        assert configured_secret.lower() not in combined

    hindi_demo = json.loads((PUBLIC_DIR / "fixtures" / "meghalaya_recorded_demo.json").read_text(encoding="utf-8"))
    tamil_demo = json.loads((PUBLIC_DIR / "fixtures" / "meghalaya_tamil_sentence_demo.json").read_text(encoding="utf-8"))
    for fixture in (hindi_demo, tamil_demo):
        assert "request_id" not in json.dumps(fixture)
    assert "cs-metric-reqid" not in combined
    assert hindi_demo["analysis"]["audio_filename"] == "meghalaya_sample.wav"
    assert len(hindi_demo["analysis"]["alignment"]["potential_issues"]) == 1
    assert len(tamil_demo["translation"]["cues"]) == 6
    assert tamil_demo["translation"]["translation_unit"] == "sentence"


def test_local_fastapi_app_preserved_alongside_vercel_public_demo():
    client = TestClient(create_app())
    assert client.get("/").status_code == 200
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/caption-studio/languages").status_code == 200


def test_caption_renderer_is_offline_and_in_sync():
    renderer = (PUBLIC_DIR / "caption-row.js").read_text(encoding="utf-8")
    assert renderer == (REPO_ROOT / "bolobetter/static/caption-row.js").read_text(encoding="utf-8")
    assert "fetch(" not in renderer and "innerHTML" not in renderer
    assert "tamilSourceNotes" not in renderer


def test_review_renderer_is_offline_and_in_sync():
    review = (PUBLIC_DIR / "review.js").read_text(encoding="utf-8")
    assert (REPO_ROOT / "bolobetter/static/review.js").read_text(encoding="utf-8") == review
    assert "fetch(" not in review and "innerHTML" not in review
    assert (PUBLIC_DIR / "styles.css").read_bytes() == (REPO_ROOT / "bolobetter/static/styles.css").read_bytes()
    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    # Only the access-controlled server form can upload. Two other file pickers stay local.
    studio = html.split('id="view-create"', 1)[1].split("</section>", 1)[0]
    assert html.count('type="file"') == 3
    assert studio.count('type="file"') == 2
    assert '<form' not in studio and ' name=' not in studio
    for picker in ("make-audio", "make-srt"):
        assert f'id="{picker}"' in studio
    assert 'id="pc-audio-input"' not in studio
    assert 'id="pc-audio-input"' in html
    assert 'id="pdf-input"' not in html
    assert 'id="dictate-audio-input"' not in html
    assert "hero_waveform" not in (PUBLIC_DIR / "app.js").read_text()
    assert list((PUBLIC_DIR / "audio").iterdir()) == [PUBLIC_DIR / "audio/meghalaya_sample.wav"]
    for file in (".gitignore", ".vercelignore"):
        patterns = (REPO_ROOT / file).read_text().splitlines()
        for pattern in (".env", ".agents/", ".taste-skill/", "skills-lock.json", ".day2-review/"):
            assert pattern in patterns


def test_controlled_example_matches_original_word_times_and_has_no_model_review():
    from bolobetter.controlled_example import controlled_example

    example = controlled_example()
    local = REPO_ROOT / "bolobetter/static"
    assert example == json.loads((PUBLIC_DIR / "fixtures/meghalaya_contrast.json").read_text())
    assert example == json.loads((local / "meghalaya_contrast.json").read_text())
    assert example["kind"] == "controlled_script_change"
    assert "review" not in example and "reviews" not in example
    assert example["metrics"]["matches"] == 72
    assert example["cue"] == 3
    assert (example["from"], example["to"]) == (4.713, 6.603)
    issue = example["issue"]
    assert (issue["start"], issue["end"]) == (5.746, 6.039)
    assert (issue["intended"], issue["observed"]) == ("धीरे", "तेज़")
    assert example["draft_srt"].strip() == example["recording_srt"].replace("तेज़", "धीरे").strip()
    for name in ("guide.js", "guide.css", "meghalaya.svg"):
        assert (PUBLIC_DIR / name).read_bytes() == (local / name).read_bytes()


def test_cassette_kit_single_svg_fallback_creator_and_dynamic_retention_copy():
    from bolobetter.public_custom import build_retention_disclosure

    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    css = (PUBLIC_DIR / "styles.css").read_text(encoding="utf-8")

    # Single inline Cassette SVG prevents duplicate SVG defs/IDs when moving between fallback & uploader
    assert html.count('id="pc-cassette-model"') == 1
    assert html.count('class="bb-cassette"') == 1
    assert 'id="bb-track-name"' in html
    assert 'id="pc-creator-panel"' in html
    assert 'id="pc-public-fallback"' in html
    assert 'id="pc-info-dialog"' in html
    assert '#view-public-custom [hidden]' in css
    assert 'html.still .bb-cassette .bb-spool' in css
    assert 'keeps nothing' not in html.lower()
    assert 'keeps nothing' not in (PUBLIC_DIR / "app.js").read_text(encoding="utf-8").lower()
    assert 'pseudonymous quota counters are retained' in html
    assert 'pseudonymous quota counters are retained' in (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")

    stt_only_text = build_retention_disclosure(False)
    assert "not sent to the STT provider" in stt_only_text
    assert "105B" not in stt_only_text

    with_105b_text = build_retention_disclosure(True)
    assert "Sarvam 105B" in with_105b_text
    assert "cannot promise zero third-party retention" in with_105b_text

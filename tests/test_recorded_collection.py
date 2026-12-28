"""Recorded collection invariants. The complete interaction lives in browser_review."""
import json
import re
import wave
from pathlib import Path


PUBLIC = Path(__file__).resolve().parents[1] / "public"
HTML = (PUBLIC / "index.html").read_text(encoding="utf-8")
SHELF = HTML.split('id="view-collection"', 1)[1].split('id="view-home"', 1)[0]


def test_collection_has_four_real_workflows_and_no_live_controls():
    tracks = SHELF.split('class="tracks"', 1)[1].split("</nav>", 1)[0]
    assert re.findall(r'data-track="(.*?)"', tracks) == [
        "listen", "script-review", "captions", "voice-lab"
    ]
    for view in ("script-review", "captions", "voice-lab", "report"):
        assert f'id="view-{view}"' in HTML
    assert "Recorded demos" in SHELF and "One recording" in SHELF
    assert "adapters remain off and unverified live" in SHELF and "disabled by default" in SHELF
    assert "Indus Cowork checklist" in SHELF and "Voice Agents Canvas simulation" in SHELF
    assert "no agent runs here" in SHELF
    assert not re.search(r'<(?:input|audio|iframe|form)\b|/api/|https?://', SHELF)
    assert "prefers-reduced-motion" in (PUBLIC / "collection.css").read_text()
    assert "html:not(.still)" in (PUBLIC / "collection.css").read_text()


def test_collection_uses_the_single_authorized_recording():
    audio = PUBLIC / "audio/meghalaya_sample.wav"
    assert [f for f in PUBLIC.rglob("*") if f.suffix.lower() in
            (".wav", ".mp3", ".aiff", ".ogg", ".flac", ".m4a", ".webm", ".mp4")] == [audio]
    with wave.open(str(audio)) as recorded:
        assert recorded.getnchannels() == 1
        assert f"{recorded.getnframes() / recorded.getframerate():.2f} s" in SHELF
    assert audio.read_bytes() == (PUBLIC.parent / "bolobetter/demo_assets" / audio.name).read_bytes()


def test_collection_keeps_controlled_and_original_evidence_distinct():
    def fixture(name):
        return json.loads((PUBLIC / "fixtures" / f"meghalaya_{name}.json").read_text(encoding="utf-8"))
    controlled = fixture("contrast")
    original = fixture("recorded_demo")
    assert controlled["recording_srt"].strip() == original["analysis"]["srt_text"].strip()
    assert "review" not in controlled and len(original["review"]["reviews"]) == 1
    issue, = original["analysis"]["alignment"]["potential_issues"]
    assert issue["intended"] in SHELF and issue["observed"] in SHELF
    assert issue["intended"] != controlled["issue"]["intended"]
    assert len(fixture("tamil_sentence_demo")["translation"]["cues"]) == 6

"""Fixture-derived public practice kit: exact assets, no new provider data."""
import json
import re
import wave
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"


def test_practice_kit_contains_only_exact_public_fixture_files():
    source = json.loads((PUBLIC / "fixtures/meghalaya_recorded_demo.json").read_text(encoding="utf-8"))["analysis"]
    wav = PUBLIC / "audio/meghalaya_sample.wav"
    srt = source["srt_text"].encode("utf-8")
    script = (source["intended_script"] + "\n").encode("utf-8")
    assert (PUBLIC / "practice/meghalaya_original.srt").read_bytes() == srt
    assert (PUBLIC / "practice/meghalaya_intended.txt").read_bytes() == script
    with ZipFile(PUBLIC / "practice/meghalaya-practice-kit.zip") as kit:
        assert kit.namelist() == ["meghalaya_sample.wav", "meghalaya_original.srt", "meghalaya_intended.txt"]
        assert kit.read("meghalaya_sample.wav") == wav.read_bytes()
        assert kit.read("meghalaya_original.srt") == srt
        assert kit.read("meghalaya_intended.txt") == script
    # Explicitly verify the final imported cue against the actual media.
    with wave.open(str(wav)) as audio:
        duration_ms = round(1000 * audio.getnframes() / audio.getframerate())
    lines = source["srt_text"].splitlines()
    timings = [line for line in lines if " --> " in line]
    assert duration_ms == 25896
    assert len(timings) == 11 and timings[-1].endswith("00:00:25,788")


def test_practice_kit_is_plain_same_origin_downloads_in_real_editor():
    html = (PUBLIC / "index.html").read_text(encoding="utf-8")
    section = html.split('id="view-create"', 1)[1].split('id="view-collection"', 1)[0]
    kit = section.split('class="make-kit"', 1)[1].split("</aside>", 1)[0]
    links = re.findall(r'href="([^"]+)"', kit)
    assert links == ["/practice/meghalaya-practice-kit.zip", "/audio/meghalaya_sample.wav",
                     "/practice/meghalaya_original.srt", "/practice/meghalaya_intended.txt"]
    assert all((PUBLIC / href.lstrip("/")).is_file() for href in links)
    assert "Download matching test files" in kit and kit.count(" download") >= 4
    assert "25.896 s" in kit and "25.788 s" in kit and "11-cue" in kit
    assert "same recording" in section and "25 MiB" in section and "10 minutes" in section
    assert "Plain text gets rough" in section and "does not transcribe automatically" in section
    assert not re.search(r'<(?:form|input|iframe|script)\b|https?://|/api/', kit)

"""Run with python -m tests.browser_creator. Uses local test tones, never speech services."""

import io
import json
import math
import os
import shutil
import struct
import subprocess
import wave
from pathlib import Path

from tests.browser_review import StaticFiles, download, expect, serve, sync_playwright, tools

OUTPUT = Path(".day2-review")
SCRIPT = "पहली किस्त ₹15,000 होगी।\nबाकी तीन फरवरी को।"
SRT = """1
00:00:00,240 --> 00:00:02,470
पहली किस्त ₹50,000 होगी।

2
00:00:02,600 --> 00:00:04,950
बाकी तीन जनवरी को।
"""


def tone():
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(b"".join(struct.pack("<h", round(1700 * math.sin(i * math.pi / 20)))
                                for i in range(80000)))
    return out.getvalue()


def five_minute_wav():
    """Synthetic private-to-this-browser regression; no actual narration."""
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(300 * 16000 * 2))
    return out.getvalue()


def mp3(wav):
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            from imageio_ffmpeg import get_ffmpeg_exe
        except ImportError:
            return None
        exe = get_ffmpeg_exe()
    return subprocess.run(
        [exe, "-v", "error", "-f", "wav", "-i", "pipe:0", "-f", "mp3", "pipe:1"],
        input=wav, stdout=subprocess.PIPE, timeout=15, check=True
    ).stdout


def verify_engine(page):
    """Boundaries, blank lines, Unicode and cross-cue omissions independent of UI state."""
    results = page.evaluate(r"""srt => {
        const t = CaptionTools;
        const parsed = t.parseSrt("\ufeff" + srt.replaceAll("\n", "\r\n"), 5000);
        const align = (a, b) => t.compare(a, t.draft(b,5000));
        const omitted = align("one NOT two three", "one\ntwo three");
        const invalid = [
            () => t.parseSrt(srt.replace("02,600", "02,400"),5000),
            () => t.parseSrt(srt.replace("02,470", "00,240"),5000),
            () => t.parseSrt(srt.replace("04,950", "05,001"),5000),
            () => t.parseSrt(srt.replace("04,950", "64,950"),5000),
            () => t.parseSrt(srt.replace("\n\n", "\n"),5000),
            () => t.parseSrt(srt.replace("पहली","<b>"),5000),
            () => t.parseSrt(srt.replace("पहली","\x00"),5000),
            () => t.parseSrt("ह".repeat(22000),5000),
            () => t.parseSrt(srt,600001),
            () => t.draft("one\ntwo", 150),
            () => t.draft("line\n".repeat(301),60000),
            () => t.draft("a ".repeat(1801),600000),
            () => t.draft("a".repeat(801),5000),
            () => t.clean("x".repeat(24001)),
            () => t.serialize([{text:"a\n\nb",start:0,end:5}],5000),
        ];
        return [
            invalid.every(fn=>{try{fn();return false;}catch(e){return e instanceof Error && !(e instanceof TypeError);}}),
            t.serialize(parsed,5000) === srt,
            omitted[1].script.map(w=>w.text).join(" ") === "NOT two three",
            omitted[1].changes === 1 && omitted[0].changes === 0,
            align("hi", "hi there")[0].changes === 1,
            align("hello world", "hello")[0].script[1].diff,
            align("é", "e\u0301")[0].changes === 0,
            align("yes", "Yes!")[0].changes === 1,
            align("நலம்", "நலம்")[0].changes === 0,
            t.draft("a\nb\nc", 5000).map(c=>c.end).join() === "1667,3333,5000"
        ];
    }""", SRT)
    assert all(results), results



def verify_recorded_fixture(page):
    """The actual public Meghalaya input is valid; shorter audio must be rejected without truncation."""
    public = Path("public")
    fixture = json.loads((public / "fixtures/meghalaya_recorded_demo.json").read_text(encoding="utf-8"))
    srt = fixture["analysis"]["srt_text"]
    with wave.open(str(public / "audio/meghalaya_sample.wav")) as audio:
        duration = round(1000 * audio.getnframes() / audio.getframerate())
    result = page.evaluate(r"""data => {
        const t = CaptionTools;
        const cues = t.parseSrt(data.srt, data.duration);
        const capture = f => { try { f(); return ""; } catch (e) { return e.message; } };
        return {
            count: cues.length, end: cues[cues.length-1].end, unchanged: t.serialize(cues, data.duration) === data.srt.trim()+"\n",
            tooShort: capture(() => t.parseSrt(data.srt, 25700)),
            overlap: capture(() => t.validate([{start:0,end:2000,text:"a"},{start:1950,end:2500,text:"b"}],3000)),
            order: capture(() => t.validate([{start:1200,end:1100,text:"a"}],3000)),
        };
    }""", {"srt":srt,"duration":duration})
    assert duration == 25896
    assert result["count"] == 11 and result["end"] == 25788 and result["unchanged"]
    assert "Cue 11" in result["tooShort"] and "00:00:25,788" in result["tooShort"]
    assert "recording duration 00:00:25,700" in result["tooShort"] and "no captions were truncated" in result["tooShort"]
    assert "overlap" in result["overlap"] and "00:00:01,950" in result["overlap"] and "00:00:02,000" in result["overlap"]
    assert "must be after start" in result["order"] and "00:00:01,100" in result["order"]

def run(browser, url, width, height, wav, compressed):
    reduced = width == 320
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=width < 600,
                            reduced_motion="reduce" if reduced else "no-preference",
                            service_workers="block")
    page.set_default_timeout(7500)
    errors, blocked, requests = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def guard(route):
        req = route.request
        if req.url.startswith(url + "/") and req.method == "GET" and "/api/" not in req.url:
            # Chromium sometimes refetches the site's icon after a download.
            if req.url != url + "/favicon.svg":
                requests.append(req.url)
            route.continue_()
        else:
            blocked.append(req.method)
            route.abort()

    def capture(name):
        page.evaluate("window.scrollTo(0,0)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, name)
        page.screenshot(path=OUTPUT / f"creator-{width}-{name}.png", full_page=True, animations="disabled")

    def node(name):
        return page.locator("#make-" + name)

    def clear():
        page.once("dialog", lambda dialog: dialog.accept())
        node("clear").click()
        assert node("sound").get_attribute("src") is None
        for key in ["script", "copy", "text", "srt", "audio", "in", "out"]:
            expect(node(key)).to_have_value("")
        assert "₹" not in page.locator("#view-create").text_content()

    def storage():
        return page.evaluate("JSON.stringify([localStorage,sessionStorage])")

    page.route("**/*", guard)
    try:
        page.goto(url, wait_until="networkidle")
        page.locator("#own-clip").press("Enter")
        expect(node("title")).to_be_focused()
        page.wait_for_load_state("networkidle")
        page.evaluate("document.fonts.ready")
        expect(node("tape").locator("svg")).to_be_visible()
        # Confirm keyboard entry, then capture the pointer view.
        node("intro").click()
        capture("setup")
        verify_engine(page)
        verify_recorded_fixture(page)
        before = storage()
        requests.clear()
        if width == 1440:
            # Real 5-minute file, local-only. Export its final second without shortening timing.
            last_cue = "1\n00:04:59,000 --> 00:05:00,000\nFive minute offline test.\n"
            node("audio").set_input_files({"name":"five-minute-test.wav","mimeType":"audio/wav","buffer":five_minute_wav()})
            expect(node("player")).to_be_visible()
            expect(node("duration")).to_have_text("05:00,000")
            node("copy").fill(last_cue)
            node("start").click()
            expect(node("in")).to_have_value("00:04:59,000")
            expect(node("out")).to_have_value("00:05:00,000")
            assert download(page, "#make-download") == last_cue
            assert not requests and not blocked and not errors
            clear()
        node("start").click()
        expect(node("error")).to_contain_text("playable recording")
        node("audio").evaluate("""picker=>{
            const dt = new DataTransfer();
            dt.items.add(new File([new Uint8Array(25*1024*1024+1)], "large.wav"));
            picker.files=dt.files;
            picker.dispatchEvent(new Event("change"));
        }""")
        expect(node("error")).to_contain_text("25 MiB")
        node("audio").set_input_files({"name": "bogus.wav", "mimeType": "audio/wav", "buffer": b"bad header data"})
        expect(node("error")).to_contain_text("header")
        node("audio").set_input_files({"name": "studio-test.wav", "mimeType": "audio/wav", "buffer": wav})
        expect(node("player")).to_be_visible()
        node("start").click()
        expect(node("error")).to_contain_text("script")
        node("script").fill(SCRIPT)
        for raw, reason in [(b"\xff", "UTF-8"), (b"1"*65537, "64 KiB"), (b"plain", "timed SRT")]:
            node("srt").set_input_files({"name": "invalid.srt", "mimeType": "text/plain", "buffer": raw})
            expect(node("error")).to_contain_text(reason)
        node("srt").set_input_files({"name": "first-cut.srt", "mimeType": "application/x-subrip",
                                     "buffer": ("\ufeff" + SRT.replace("\n", "\r\n")).encode()})
        expect(node("srt-info")).to_be_visible()
        node("start").click()
        expect(node("play")).to_be_focused()
        expect(node("reference").locator("mark")).to_have_text("₹15,000")
        expect(node("original").locator("mark")).to_have_text("₹50,000")
        expect(node("summary")).to_contain_text("2 of 2")
        capture("review")
        node("play").click()
        page.wait_for_function("""() => {
            const a = document.querySelector('#make-sound');
            return !a.paused && a.currentSrc.startsWith("blob:") && a.currentTime > .32;
        }""")
        expect(node("tape").locator("svg")).to_have_attribute("data-playing", "true")
        reel = node("tape").locator(".bb-spool").first
        if reduced:
            expect(reel).to_have_css("animation-name", "none")
        else:
            expect(reel).to_have_css("animation-play-state", "running")
        page.wait_for_function("""() => {
            const a = document.querySelector('#make-sound');
            return a.paused && Math.abs(a.currentTime-2.47) < .02;
        }""")
        expect(node("tape").locator("svg")).to_have_attribute("data-playing", "false")
        node("use").click()
        expect(node("text")).to_have_value(SCRIPT.splitlines()[0])
        node("restore").click()
        expect(node("text")).to_have_value(SRT.splitlines()[2])
        node("use").click()
        node("mismatch").click()
        expect(node("original").locator("mark")).to_have_text("जनवरी")
        assert abs(node("sound").evaluate("a=>a.currentTime") - 2.6) < .01
        node("text").fill("மீதம் பிப்ரவரி 3 அன்று.")
        node("in").fill("00:00:02,410")
        node("download").click()
        expect(node("error")).to_contain_text("overlap")
        node("in").fill("00:00:02,600")
        node("prev").click()
        expect(node("text")).to_have_value(SCRIPT.splitlines()[0])
        edited = download(page, "#make-download")
        assert edited == SRT.replace("₹50,000", "₹15,000").replace("बाकी तीन जनवरी को।", "மீதம் பிப்ரவரி 3 அன்று.")
        expect(node("finish")).to_be_visible()
        capture("export")
        node("continue").click()
        report = json.loads(download(page, "#make-report"))
        assert report == dict(source="browser-local", transcription=False, automatic_translation=False,
                              recording_language="hi-IN", subtitle_language="hi-IN", audio_ms=5000,
                              initial_timing="imported", cues=2, original_text_differences=2,
                              edited_cues=2, retimed_cues=0)
        node("sound").evaluate("a=>{a.currentTime=0.4}")
        node("in-now").click()
        expect(node("in")).to_have_value("00:00:00,400")
        assert "00:00:00,400 --> 00:00:02,470" in download(page, "#make-download")
        clear()
        audio = ("mp3", "audio/mpeg", compressed) if compressed else ("wav", "audio/wav", wav)
        node("audio").set_input_files({"name": "test" * 28 + "." + audio[0], "mimeType": audio[1], "buffer": audio[2]})
        expect(node("player")).to_be_visible()
        node("copy").fill("First line\nदूसरी लाइन")
        node("script").fill("First cut\nदूसरी लाइन")
        node("start").click()
        expect(node("timing")).to_contain_text("Draft timing")
        expect(node("original").locator("mark")).to_have_text("line")
        node("play").click()
        page.wait_for_function("document.querySelector('#make-sound').currentTime > .1")
        node("play").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with page.expect_download() as result:
            node("download").click()
        assert result.value.suggested_filename == "captions-draft.srt"
        assert result.value.path().read_text().count(" --> ") == 2
        node("back").click()
        node("copy").fill("")
        node("start").click()
        expect(node("pair")).to_be_hidden()
        expect(node("timing")).to_contain_text("Draft timing")
        node("back").click()
        node("script").fill("")
        node("copy").fill(SRT)
        node("start").click()
        expect(node("pair")).to_be_hidden()
        assert download(page, "#make-download") == SRT
        assert storage() == before
        assert not requests and not blocked and not errors, (len(requests), blocked, errors)
        # Only this explicit handoff may ask about availability. Serve the response in memory.
        gate_reads = []

        def policy(route):
            assert route.request.method == "GET" and route.request.post_data is None
            gate_reads.append(1)
            route.fulfill(json={"enabled": False, "configured": False})

        page.route("**/api/public_custom_test", policy)
        node("sound").evaluate("a=>a.play()")
        node("gate").click()
        assert node("sound").evaluate("a=>a.paused")
        expect(page.locator("#pc-public-fallback")).to_be_visible()
        expect(page.locator("#pc-audio-input")).to_have_value("")
        expect(page.locator("#pc-script-input")).to_have_value("")
        expect(page.locator("#pc-analyze-btn")).to_be_disabled()
        expect(page.locator("#pc-fallback-tape-slot svg")).to_be_visible()
        tools(page, "create")
        expect(node("player")).to_be_visible()
        expect(node("tape").locator("svg")).to_be_visible()
        assert gate_reads == [1]
        expect(node("text")).to_have_value(SRT.splitlines()[2])
        page.reload(wait_until="networkidle")
        expect(node("copy")).to_have_value("")
        expect(node("script")).to_have_value("")
        expect(node("text")).to_have_value("")
        expect(node("setup")).to_be_visible()
        assert node("sound").get_attribute("src") is None
        assert gate_reads == [1]
        assert not blocked and not errors, (blocked, errors)
        print(f"{width}px WAV, {audio[0].upper()}, file/text/draft, cue audio, timing, isolation passed", flush=True)
    except Exception:
        print("Errors", errors, "blocked", blocked, "editor", node("error").text_content(), flush=True)
        capture("failure")
        raise
    finally:
        page.close()


def main():
    OUTPUT.mkdir(exist_ok=True)
    wav = tone()
    compressed = mp3(wav)
    if not compressed:
        print("No local FFmpeg. MP3 playback was skipped, using WAV for the draft.")
    with sync_playwright() as pw, serve(StaticFiles(directory="public", html=True)) as url:
        browser = pw.chromium.launch(channel=os.environ.get("BOLO_BROWSER", "chrome"),
                                     args=["--disable-background-networking", "--mute-audio"])
        try:
            for width, height in [(1440, 900), (390, 844), (320, 720)]:
                run(browser, url, width, height, wav, compressed)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

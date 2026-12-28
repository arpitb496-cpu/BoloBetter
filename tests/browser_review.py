"""Offline desktop and phone checks. Run from repo root with python -m tests.browser_review."""

import json
import os
import re
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect, sync_playwright
from sarvamai.types.speech_to_text_response import SpeechToTextResponse

from bolobetter.app import create_app
from tests.test_audio import make_wav_bytes
from tests.test_review_and_phase2 import FakePhase2Client, _load_meghalaya_fixture

OUTPUT = Path(".day2-review")
SAMPLE = Path("public/audio/meghalaya_sample.wav")
FIXTURE = _load_meghalaya_fixture()
OBSERVED = json.loads(Path("public/fixtures/meghalaya_recorded_demo.json").read_text())["analysis"]["srt_text"]
TIMES = [line for line in OBSERVED.splitlines() if " --> " in line]
TAMIL = json.loads(Path("public/fixtures/meghalaya_tamil_sentence_demo.json").read_text())["translation"]


@contextmanager
def serve(app):
    # A separate loopback port avoids the user's server and any existing sessions.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            yield "http://127.0.0.1:" + str(sock.getsockname()[1])
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def download(page, selector):
    with page.expect_download() as result:
        page.locator(selector).click()
    return result.value.path().read_text(encoding="utf-8")


def capture(page, name):
    page.screenshot(path=OUTPUT / (name + ".png"), animations="disabled", full_page=False)


def tools(page, view):
    page.locator("#opener").click()
    expect(page.locator("#toolbox-drawer")).to_be_visible()
    page.locator('.nav-tab[data-view="' + view + '"]').click()
    expect(page.locator("#toolbox-drawer")).to_be_hidden()


def check_next_actions(page):
    panel = page.locator("#after-export")
    expect(panel).to_be_visible()
    expect(panel.locator("button").first).to_be_focused()
    # A bottom notification once overlapped the last row on narrow phones.
    page.wait_for_function("""() => [...document.querySelectorAll('#after-export button')].every(button => {
        const {left, top, width, height} = button.getBoundingClientRect();
        return height >= 44 && button.contains(document.elementFromPoint(left + width / 2, top + height / 2));
    })""")


def check_collection(page, label):
    page.locator("#browse-demos").press("Enter")
    expect(page.locator("#view-collection")).to_be_visible()
    expect(page.locator(".tracks button")).to_have_count(4)
    expect(page.locator("#shelf-title")).to_be_focused()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator(".sleeve-art").evaluate("el => !el.getAnimations({subtree:true}).length")
    capture(page, label + "-collection")
    for detail in page.locator(".shelf-notes summary").all():
        detail.press("Enter")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        detail.press("Enter")
    page.locator(".tracks [data-track='script-review']").click()
    for view in ("script-review", "captions", "voice-lab", "report"):
        expect(page.locator("#view-" + view)).to_be_visible()
        expect(page.locator("#track-bar")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if view != "report":
            page.locator("#track-next").click()
    page.locator("#track-bar [data-track='collection']").click()
    page.locator(".shelf-home").press("Enter")
    expect(page.locator("#start-screen")).to_be_visible()


def guided(page, label):
    expect(page.locator("#hero-title")).to_contain_text("Catch")
    expect(page.locator("#hero-title")).to_contain_text("wrong word.")
    expect(page.locator("#disc")).to_be_visible()
    expect(page.locator("#view-script-review")).to_be_hidden()
    expect(page.locator("#own-clip")).to_be_visible()
    capture(page, label + "-start")
    if page.viewport_size["width"] == 390:
        page.set_viewport_size({"width": 320, "height": 720})
        page.wait_for_timeout(80)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, "320-start")
        capture(page, label + "-start-320")
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(80)
    page.locator("#motion").click()
    expect(page.locator("html")).to_have_class("still")
    expect(page.locator("#motion")).to_contain_text("Motion off")
    if label.startswith("public-"):
        check_collection(page, label)
        tools(page, "captions")
        expect(page.locator(".cs-cue-input")).to_have_count(6)
        assert page.locator("#view-captions").evaluate("(v) => !v.getAnimations({subtree:true}).length")
        tools(page, "home")
    page.locator("#motion").click()
    expect(page.locator("#motion")).to_contain_text("Motion on")
    assert not page.locator("html").evaluate("(el) => el.classList.contains('still')")
    page.locator("#try-demo-btn").click()
    main = page.locator("#tour-next")
    expect(page.locator("body")).to_have_attribute("data-scene", "listen")
    expect(page.locator("#side")).to_have_text("A")
    expect(page.locator("#seek")).to_be_attached()
    expect(page.locator("#tour-caption")).to_contain_text("धीरे")
    page.wait_for_function("""() => {
        const bars = document.querySelectorAll('#guide-wave i').length;
        const player = document.getElementById('tour-player');
        return bars > 20 && !player.paused && player.currentTime >= 5.746 && player.currentTime < 6.039
            && document.querySelector('#tour-caption span.reading') !== null;
    }""")
    capture(page, label + "-listen")
    expect(main).to_contain_text("Review the word")
    page.wait_for_function("""() => {
        const player = document.getElementById('tour-player');
        return player.paused && Math.abs(player.currentTime - 6.603) < .08;
    }""")
    expect(page.locator("#tour-caption .chosen-word")).to_be_visible()
    expect(page.locator("#tour-replay")).to_be_visible()
    main.click()
    expect(page.locator("body")).to_have_attribute("data-scene", "review")
    expect(page.locator("#side")).to_have_text("B")
    expect(main).to_be_hidden()
    expect(main).to_be_disabled()
    expect(page.locator('[aria-current="step"]')).to_contain_text("Review")
    page.locator("#tour-replay").click()
    page.wait_for_function("""() => {
        const player = document.getElementById('tour-player');
        return !player.paused && player.currentTime >= 4.7 && player.currentTime < 6.603;
    }""")
    page.locator('input[value="recording"]').check()
    expect(page.locator("#tour-caption")).to_contain_text("तेज़")
    expect(main).to_be_visible()
    expect(main).to_be_enabled()
    capture(page, label + "-guide-review")
    main.click()
    expect(page.locator("body")).to_have_attribute("data-scene", "export")
    expect(page.locator("#sheet")).to_contain_text("REVIEWED")
    expect(page.locator("#file-info")).to_contain_text("11 captions")
    capture(page, label + "-export")
    assert download(page, "#tour-next").strip() == OBSERVED.strip()
    check_next_actions(page)
    capture(page, label + "-next")
    page.locator("#tour-back").click()
    expect(page.locator("#after-export")).to_have_count(0)
    expect(page.locator("body")).to_have_attribute("data-scene", "review")
    page.locator('input[value="script"]').check()
    main.click()
    expect(page.locator("#sheet")).to_contain_text("DRAFT")
    expect(page.locator("#tour-message")).to_contain_text("still says")
    draft = download(page, "#tour-next")
    assert draft.strip() == OBSERVED.replace("तेज़", "धीरे").strip()
    assert [line for line in draft.splitlines() if " --> " in line] == TIMES
    for _ in range(3):
        page.locator("#tour-back").click()
    expect(page.locator("#start-screen")).to_be_visible()
    expect(page.locator("body")).to_have_attribute("data-scene", "home")
    assert not page.locator("#tour-player").get_attribute("src")
    page.locator("#opener").click()
    expect(page.locator("#toolbox-drawer")).to_be_visible()
    capture(page, label + "-drawer")
    page.locator('.nav-tab[data-view="script-review"]').click()
    expect(page.locator("#toolbox-drawer")).to_be_hidden()


def review(page, label):
    expect(page.locator("#cue-text")).to_contain_text("नदियां")
    expect(page.locator("#quick-download")).to_be_disabled()
    context = page.locator(".context-play")
    assert context.bounding_box()["y"] < page.viewport_size["height"]
    expect(page.locator(".phrase-wave canvas")).to_be_visible()
    page.evaluate("document.fonts.ready")
    print(label, "issue y", round(page.locator("#issues-list").bounding_box()["y"]), flush=True)
    capture(page, label + "-review")
    if label.startswith("public-"):
        assert page.locator("#quick-download").bounding_box()["y"] + 46 <= page.viewport_size["height"]
        if page.viewport_size["width"] == 320:
            deck = page.locator(".lr-deck").bounding_box()
            title = page.locator(".lr-headline").evaluate("""el => {
                const r = document.createRange();
                r.selectNodeContents(el);
                return r.getBoundingClientRect().right;
            }""")
            assert title < deck["x"]
    for selector, start, end in [(".context-play", 4.814, 6.212), (".jump-btn", 5.314, 5.712)]:
        page.locator(selector).click()
        page.wait_for_function("""([start, end]) => {
            const a = document.getElementById('audio-player');
            return !a.paused && a.currentTime >= start - .04 && a.currentTime < end;
        }""", arg=[start, end])
        page.wait_for_function("() => document.querySelector('.issue-item.speaking') !== null")
        if selector == ".context-play" and label.startswith("public-"):
            capture(page, label + "-playing")
        page.wait_for_function("""end => {
            const a = document.getElementById('audio-player');
            return a.paused && Math.abs(a.currentTime - end) < .06;
        }""", arg=end)
    page.locator(".decision-btn.accept").click()
    expect(page.locator("#cue-text")).to_contain_text("नदियाँ")
    expect(page.locator("#quick-download")).to_be_enabled()
    capture(page, label + "-accepted")
    edited = download(page, "#quick-download")
    check_next_actions(page)
    assert edited.strip() == OBSERVED.replace("नदियां", "नदियाँ").strip()
    assert [line for line in edited.splitlines() if " --> " in line] == TIMES
    page.reload(wait_until="domcontentloaded")
    expect(page.locator("#cue-text")).to_contain_text("नदियाँ")
    page.locator(".decision-btn.reject").click()
    expect(page.locator("#cue-text")).to_contain_text("नदियां")
    assert download(page, "#quick-download").strip() == OBSERVED.strip()
    page.locator(".decision-btn.reject").click()
    expect(page.locator("#quick-download")).to_be_disabled()
    page.locator(".decision-btn.accept").click()
    expect(page.locator("#quick-download")).to_be_enabled()
    page.locator("#sr-next-captions-btn").click()


def check_tamil_layout(page):
    fields = page.locator(".cs-cue-input")
    expect(fields).to_have_count(len(TAMIL["cues"]))
    assert fields.evaluate_all("(items) => items.every(el => el.scrollHeight <= el.clientHeight + 1)")
    assert page.locator(".cs-cue-row").first.bounding_box()["y"] < page.viewport_size["height"]
    for index in (3, 2):
        jump = page.locator(f'[data-jump-cue="{index}"]')
        assert jump.bounding_box()["height"] >= 44
        jump.focus()
        jump.press("Enter")
        target = page.locator(f'#cs-translation-{index}')
        expect(target).to_be_focused()
        expect(target).to_be_in_viewport()
        expect(target).to_have_attribute("aria-describedby", f"cs-source-{index} cs-note-{index}")
        expect(target).to_have_attribute("lang", "ta")
        expect(target).to_have_value(TAMIL["cues"][index - 1]["translated_text"])


def custom_caption_isolation(page, saved_tamil):
    """Exercise a synthetic post-analysis result entirely in memory. Never open the upload gate."""
    import base64

    before = page.evaluate("JSON.stringify(localStorage)")
    test_wav = base64.b64encode(make_wav_bytes(1)).decode("ascii")
    page.evaluate("""wav => {
        const file = new File([Uint8Array.from(atob(wav), ch => ch.charCodeAt(0))],
            "offline-check.wav", {type: "audio/wav"});
        const objectUrl = URL.createObjectURL(file);
        const issue = {status: "changed", intended: "पंद्रह", observed: "पचास",
            start: 0.2, end: 0.85, ref_index: 0, hyp_index: 0, is_potential_issue: true};
        const metrics = {matches: 0, substitutions: 1, deletions: 0, insertions: 0,
            edit_distance: 1, reference_words: 1, accuracy_percent: 0, wer_percent: 100};
        const analysis = {intended_script: issue.intended, audio_filename: file.name,
            audio_duration_seconds: 1, detected_language_code: "hi-IN", mode: "transcribe",
            observed_words: [{text: issue.observed, start: issue.start, end: issue.end}],
            alignment: {metrics, items: [issue], potential_issues: [issue], caution_note: "Offline test"},
            srt_text: buildObservedSrt([{text: issue.observed, start: issue.start, end: issue.end}])};
        customState = {bundle: {analysis}, decisions: {}, file, objectUrl};
        applyScriptReviewBundle(customState.bundle, {isCustom: true, audioUrl: objectUrl});
        setActiveView("script-review");
    }""", test_wav)
    player = page.locator("#audio-player")
    player.evaluate("a => a.load()")
    page.wait_for_function("() => document.querySelector('#audio-player').duration === 1")
    expect(page.locator("#cue-text")).to_contain_text("पचास")
    page.locator(".decision-btn.accept").click()
    expect(page.locator("#cue-text")).to_contain_text("पंद्रह")
    page.locator("#sr-next-captions-btn").click()
    expect(page.locator("[data-recorded-tamil]:visible")).to_have_count(0)
    expect(page.locator(".cs-cue-input")).to_have_count(0)
    for selector in ("#cs-orig-srt", "#cs-trans-srt"):
        expect(page.locator(selector)).to_have_value("")
    for selector in ("#cs-download-srt-btn", "#cs-copy-srt-btn", "#cs-save-edits-btn"):
        expect(page.locator(selector)).to_be_disabled()
    expect(page.locator("#cs-approval-banner")).to_contain_text("isolated")
    assert download(page, "#download-srt-btn").strip().splitlines() == [
        "1", "00:00:00,200 --> 00:00:00,850", "पंद्रह"
    ]
    expect(page.locator("#after-export [data-next='captions']")).to_have_count(0)
    expect(page.locator("#after-export")).not_to_contain_text("Tamil")
    assert before == page.evaluate("JSON.stringify(localStorage)")
    page.locator("#after-export [data-next='script-review']").click()
    expect(page.locator("#cue-text")).to_contain_text("पंद्रह")
    page.locator("#sr-clear-custom-btn").click()
    page.wait_for_function("() => document.querySelector('#audio-player').duration > 25")
    expect(page.locator("#cue-text")).to_contain_text("नदियाँ")
    page.locator("#sr-next-captions-btn").click()
    expect(page.locator("#cs-translation-2")).to_have_value(saved_tamil)
    expect(page.locator("#cs-download-srt-btn")).to_be_enabled()
    assert saved_tamil in download(page, "#cs-download-srt-btn")
    assert before == page.evaluate("JSON.stringify(localStorage)")


def public_edits(page):
    check_tamil_layout(page)
    if page.viewport_size["width"] == 390:
        page.set_viewport_size({"width": 320, "height": 720})
        check_tamil_layout(page)
        page.set_viewport_size({"width": 390, "height": 844})
    cue = page.locator('.cs-cue-input[data-cue-index="2"]')
    edited = "மேகாலயாவில் ஆறுகள் வேகமாகப் பாய்கின்றன."
    cue.fill(edited)
    expect(page.locator("#cs-save-edits-btn")).to_be_in_viewport()
    expect(page.locator("#cs-copy-srt-btn")).to_be_disabled()
    expect(page.locator("#cs-download-srt-btn")).to_be_disabled()
    page.locator('[data-jump-cue="3"]').click()
    expect(page.locator("#cs-translation-3")).to_be_focused()
    page.wait_for_function("""() => {
        const input = document.querySelector('#cs-translation-3').getBoundingClientRect();
        const bar = document.querySelector('.cs-edit-bar').getBoundingClientRect();
        return input.top >= 0 && input.bottom + 6 <= Math.min(bar.top, innerHeight);
    }""")
    tools(page, "script-review")
    page.locator(".decision-btn.reject").click()
    page.locator(".decision-btn.accept").click()
    page.locator("#sr-next-captions-btn").click()
    expect(cue).to_have_value(edited)
    page.locator("#cs-save-edits-btn").click()
    page.reload(wait_until="domcontentloaded")
    expect(cue).to_have_value(edited)
    srt = download(page, "#cs-download-srt-btn")
    check_next_actions(page)
    page.locator("#after-export [data-next='voice-lab']").click()
    expect(page.locator("#view-voice-lab")).to_be_visible()
    page.locator("#track-bar [data-track='collection']").click()
    page.locator(".tracks [data-track='captions']").click()
    expect(cue).to_have_value(edited)
    assert edited in srt
    assert [line for line in srt.splitlines() if " --> " in line] == [
        c["start_srt"] + " --> " + c["end_srt"] for c in TAMIL["cues"]
    ]
    custom_caption_isolation(page, edited)
    tools(page, "report")
    report = json.loads(download(page, "#report-export-btn"))
    assert report["tamil_translation_summary"]["edited_cues"] == [2]
    assert report["recorded_comparison"]["blinded"] is False
    assert report["hindi_decisions"] == {"0": "accepted"}
    doc_ai = report["document_ai_script_import"]
    assert doc_ai["availability"] == "local_app_only"
    assert doc_ai["spoken_words_matched"] == "72/72"
    assert doc_ai["normalized_body_chars_matched"] == "380/380"
    assert doc_ai["body_paragraphs_matched"] == "4/4"
    assert doc_ai["header_footer_excluded"] is True
    assert doc_ai["latency_seconds"] == 8.42
    assert "job_id" not in doc_ai
    dictate_rep = report["dictate_script_drafting"]
    assert dictate_rep["availability"] == "local_app_only"
    assert dictate_rep["requests"] == 1
    assert dictate_rep["retries"] == 0
    assert dictate_rep["warnings_count"] == 0
    assert dictate_rep["audio_duration_seconds"] == 9.6
    assert dictate_rep["words_count"] == 20
    assert dictate_rep["latency_ms"] == 706.33
    assert dictate_rep["custom_vocabulary_corrections"] == 1
    assert dictate_rep["raw_and_cleaned_separated"] is True
    assert dictate_rep["explicit_apply_discard_required"] is True
    assert dictate_rep["subtitle_timing_available"] is False
    for private_key in ("request_id", "raw_transcript", "cleaned_transcript", "draft_text", "filename", "estimated_cost_inr"):
        assert private_key not in dictate_rep
    page.locator("#opener").click()
    expect(page.locator("#toolbox-drawer")).to_be_visible()
    page.locator("#reset-demo-btn").click()
    expect(page.locator("#toolbox-drawer")).to_be_hidden()
    tools(page, "script-review")
    expect(page.locator("#quick-download")).to_be_disabled()


def recorded_cassette(page):
    # Keep the server gate closed. Only a local, disabled policy response is simulated.
    def disabled(route):
        if route.request.method == "GET":
            route.fulfill(json={"enabled": False, "configured": False})
        else:
            route.fallback()

    page.route("**/api/public_custom_test", disabled)
    tools(page, "public-custom")
    expect(page.locator("#pc-public-fallback")).to_be_visible()
    expect(page.locator("#pc-creator-panel")).to_be_hidden()
    expect(page.locator("#pc-analyze-btn")).to_be_disabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#pc-sample-play-btn").click()
    page.wait_for_function("""() => {
        const audio = document.querySelector("#pc-sample-audio");
        return !audio.paused && audio.currentTime >= 4.70 && audio.currentTime < 6.61;
    }""")
    page.locator("#pc-open-review-btn").click()
    expect(page.locator("#view-script-review")).to_be_visible()
    assert page.locator("#pc-sample-audio").evaluate("a => a.paused")


def upload(page, fake, label):
    page.locator("#script-input").fill(FIXTURE["intended_script"])
    file = page.locator("#audio-input")
    button = page.locator("#analyze-btn")
    consent = page.locator("#upload-consent")
    file.set_input_files({"name": "long.wav", "mimeType": "audio/wav", "buffer": make_wav_bytes(31)})
    expect(page.locator("#audio-meta")).to_contain_text("Trim")
    consent.check()
    expect(button).to_be_disabled()
    file.set_input_files(SAMPLE)
    expect(page.locator("#audio-meta")).to_contain_text("25.90")
    expect(consent).not_to_be_checked()
    expect(button).to_be_disabled()
    assert not fake.speech_to_text.calls
    consent.check()
    expect(button).to_be_enabled()
    capture(page, label + "-ready")
    button.click()
    expect(page.locator("#review-btn")).to_be_visible()
    assert len(fake.speech_to_text.calls) == 1 and not fake.chat.calls
    assert fake.speech_to_text.calls[0]["file"][1] == SAMPLE.read_bytes()
    page.locator("#review-btn").click()
    expect(page.locator(".decision-btn.accept")).to_be_visible()
    assert len(fake.chat.calls) == 1


def run(browser, mode, base, size, width, height, fake=None):
    label = mode + "-" + size
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=width < 600)
    page.set_default_timeout(7000)
    errors, blocked = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))
    writes = {"/api/demo/meghalaya", "/api/decisions", "/api/session"}
    if fake:
        writes.update(("/api/analyze", "/api/review"))

    def guard(route):
        req = route.request
        path = urlparse(req.url).path
        if req.url.startswith(base + "/") and (
            (req.method == "GET" and not (mode == "public" and path.startswith("/api/")))
            or (mode != "public" and path in writes)
        ):
            route.continue_()
        else:
            blocked.append((req.method, path))
            route.abort()

    page.route("**/*", guard)
    try:
        page.goto(base + "/", wait_until="domcontentloaded")
        page.evaluate("document.fonts.ready")
        if fake:
            expect(page.locator("#own-clip")).to_be_visible()
            capture(page, label + "-start")
            page.locator("#own-clip").click()
            upload(page, fake, label)
        else:
            guided(page, label)
        review(page, label)
        if mode == "public":
            public_edits(page)
            recorded_cassette(page)
        for view in ["home", "voice-lab", "captions", "report", "script-review"]:
            tools(page, view)
            assert page.locator("main > .app-view:visible").count() == 1
            expect(page.locator("body")).to_have_attribute("data-scene", view)
            if view == "voice-lab":
                expect(page.locator("#vl-meter-plate")).to_be_visible()
                expect(page.locator("body")).to_have_css("background-color", "rgb(242, 200, 81)", timeout=3000)
                if mode == "public":
                    page.locator("#vl-audio-a").evaluate("(a) => a.play()")
                    expect(page.locator("#vl-meter-plate")).to_have_class(re.compile(r"\bis-live\b"))
                    page.locator("#vl-audio-a").evaluate("(a) => { a.pause(); a.currentTime = 0; }")
                    expect(page.locator("#vl-meter-plate")).not_to_have_class(re.compile(r"\bis-live\b"))
            elif view == "captions":
                expect(page.locator("#view-captions .print.lang").first).to_be_visible()
                expect(page.locator("body")).to_have_css("background-color", "rgb(246, 241, 227)", timeout=3000)
            elif view == "report":
                expect(page.locator("#view-report .print.ticket")).to_contain_text("72 / 73")
                expect(page.locator("body")).to_have_css("background-color", "rgb(222, 223, 202)", timeout=3000)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, view)
            if mode == "public" and view in ("voice-lab", "captions", "report"):
                capture(page, label + "-" + view)
            if width == 390:
                page.set_viewport_size({"width": 320, "height": 720})
                page.wait_for_timeout(40)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, "320", view)
                page.set_viewport_size({"width": width, "height": height})
        if mode != "public":
            tools(page, "upload")
            expect(page.locator("body")).to_have_attribute("data-scene", "upload")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, "upload")
            if width == 390:
                page.set_viewport_size({"width": 320, "height": 720})
                page.wait_for_timeout(40)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, "320", "upload")
                page.set_viewport_size({"width": width, "height": height})
            if fake:
                capture(page, label + "-upload")
            page.locator("#audio-input").set_input_files({"name": "new.wav", "mimeType": "audio/wav", "buffer": make_wav_bytes(1)})
            expect(page.locator("#audio-meta")).to_contain_text("1.00")
            page.locator("#home-resume-btn").click()
            expect(page.locator("#audio-player")).to_have_attribute("src", "/api/session/audio")
            page.locator("#opener").click()
            expect(page.locator("#toolbox-drawer")).to_be_visible()
            page.locator("#clear-session-btn").click()
            expect(page.locator("#toolbox-drawer")).to_be_hidden()
            expect(page.locator("#script-input")).to_have_value("")
            expect(page.locator("#audio-input")).to_have_value("")
            page.reload(wait_until="domcontentloaded")
            expect(page.locator("#home-resume-btn")).to_be_hidden()
        if fake:
            # Fail before a second model call, then recover via the saved example.
            tools(page, "upload")
            page.locator("#script-input").fill("voiceover")
            page.locator("#audio-input").set_input_files(
                {"name": "bad.txt", "mimeType": "text/plain", "buffer": b"invalid"}
            )
            page.locator("#upload-consent").check()
            page.locator("#analyze-btn").click()
            expect(page.locator("#error-banner")).to_contain_text("Unsupported audio format")
            expect(page.locator("#upload-consent")).not_to_be_checked()
            expect(page.locator("#analyze-btn")).to_be_disabled()
            page.once("dialog", lambda dialog: dialog.accept())
            page.locator("#load-demo-btn").click()
            expect(page.locator("#demo-banner")).to_be_visible()
            assert len(fake.speech_to_text.calls) == len(fake.chat.calls) == 1
        assert not errors and not blocked, (errors, blocked)
        print(label, "passed", flush=True)
    except Exception:
        print(label, "failed", errors, blocked)
        capture(page, label + "-failure")
        raise
    finally:
        page.close()


def main():
    OUTPUT.mkdir(exist_ok=True)
    with sync_playwright() as pw, serve(StaticFiles(directory="public", html=True)) as public:
        browser = pw.chromium.launch(channel=os.environ.get("BOLO_BROWSER", "chrome"))
        try:
            for size, width, height in [("desktop", 1440, 900), ("mobile", 390, 844), ("narrow", 320, 720)]:
                run(browser, "public", public, size, width, height)
                # Optional real local entry point. The guard blocks analyze, review,
                # translation, TTS and verification. Only the recorded demo runs.
                if os.environ.get("BOLO_CHECK_ENTRY") == "1":
                    run(browser, "local", "http://127.0.0.1:8000", size, width, height)
                fake = FakePhase2Client(
                    SpeechToTextResponse.model_validate(FIXTURE["saaras_response"]),
                    json.dumps(FIXTURE["sarvam_105b_response"], ensure_ascii=False),
                )
                with serve(create_app(client_factory=lambda: fake)) as test_app:
                    run(browser, "fixture", test_app, size, width, height, fake)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

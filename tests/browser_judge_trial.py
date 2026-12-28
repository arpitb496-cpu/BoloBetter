"""Offline browser check: route is intercepted; no provider, quota, or external calls."""
import base64
import io
import json
import os
import wave
from urllib.parse import urlparse

from tests.browser_review import StaticFiles, download, expect, serve, sync_playwright


def fixture_wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(bytes(32000))
    return output.getvalue()


WAV = fixture_wav()
SRT = "1\n00:00:00,100 --> 00:00:00,900\nनमस्ते\n"
TA_SRT = "1\n00:00:00,100 --> 00:00:00,900\nவணக்கம்\n"


def run_browser(browser, url, width, outcome):
    page = browser.new_page(viewport={"width": width, "height": 844}, accept_downloads=True)
    api_calls = []
    unexpected = []
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def intercept(route):
        req = route.request
        parsed = urlparse(req.url)
        if parsed.scheme == "blob":
            route.continue_()
            return
        if parsed.netloc != urlparse(url).netloc:
            unexpected.append(req.url)
            route.abort()
            return
        if parsed.path == "/api/judge_trial":
            api_calls.append(req.method)
            if req.method == "GET":
                state = "disabled" if outcome == "disabled" else "available"
                route.fulfill(status=200, json={"enabled":state == "available", "status":state, "max_audio_seconds":10, "max_script_chars":250, "message":"Fixture only"})
                return
            assert req.method == "POST"
            data = json.loads(req.post_data)
            assert set(data) == {"audio_base64", "intended_script", "source_language_code", "target_language_code", "access_code", "consent", "rights_confirmed"}
            assert base64.b64decode(data["audio_base64"]) == WAV
            assert data["intended_script"] == "नमस्कार"
            assert data["access_code"] == "test-code-not-a-key"
            assert data["source_language_code"] == "hi-IN" and data["target_language_code"] == "ta-IN"
            assert data["consent"] is True and data["rights_confirmed"] is True
            if outcome == "interrupted":
                route.abort()
                return
            elif outcome == "partial":
                route.fulfill(status=200, json={"status":"stt_only", "observed_text":"नमस्ते", "source_srt":SRT, "stt_calls":1, "translation_calls":1, "notice":"Translation unavailable; review the Hindi draft."})
                return
            route.fulfill(status=200, json={"status":"completed", "observed_text":"नमस्ते", "translated_text":"வணக்கம்", "source_srt":SRT, "target_srt":TA_SRT, "stt_calls":1, "translation_calls":1, "notice":"Machine-generated draft; review by listening."})
            return
        if parsed.path.startswith("/api/"):
            unexpected.append(req.url)
            route.abort()
            return
        route.continue_()

    page.route("**/*", intercept)
    try:
        page.goto(url + "/judge-trial/", wait_until="networkidle")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert api_calls == ["GET"]
        assert page.evaluate("JSON.stringify([localStorage,sessionStorage])") == "[{},{}]"
        if outcome == "disabled":
            expect(page.locator("#status-title")).to_contain_text("off")
            expect(page.locator("#submit-trial")).to_be_disabled()
            expect(page.locator("#results")).to_be_hidden()
            assert not unexpected and not errors
            return
        expect(page.locator("#submit-trial")).to_be_enabled()
        page.locator("#audio-file").set_input_files({"name":"invalid.wav", "mimeType":"audio/wav", "buffer":bytes(32044)})
        expect(page.locator("#form-message")).to_contain_text("not a supported canonical")
        assert api_calls == ["GET"]
        page.locator("#audio-file").set_input_files({"name":"test.wav", "mimeType":"audio/wav", "buffer":WAV})
        expect(page.locator("#audio-preview")).to_be_visible()
        expect(page.locator("#audio-info")).to_contain_text("1.00 s")
        page.locator("#intended-script").fill("नमस्कार")
        page.locator("#access-code").fill("test-code-not-a-key")
        page.locator("#consent").check()
        page.locator("#rights-confirmed").check()
        page.locator("#submit-trial").click()
        expect(page.locator("#access-code")).to_have_value("")
        expect(page.locator("#submit-trial")).to_be_disabled()
        if outcome == "interrupted":
            expect(page.locator("#status-title")).to_contain_text("could not be verified")
            expect(page.locator("#results")).to_be_hidden()
        else:
            expect(page.locator("#results")).to_be_visible()
            expect(page.locator("#reference-text")).to_have_text("नमस्कार")
            expect(page.locator("#observed-text")).to_have_text("नमस्ते")
            assert download(page, "#download-source") == SRT
            if outcome == "partial":
                expect(page.locator("#translation-result")).to_be_hidden()
            else:
                expect(page.locator("#translation-result")).to_be_visible()
                expect(page.locator("#translated-text")).to_have_text("வணக்கம்")
                assert download(page, "#download-target") == TA_SRT
            page.locator("#clear-result").click()
            expect(page.locator("#results")).to_be_hidden()
            expect(page.locator("#intended-script")).to_have_value("")
            expect(page.locator("#audio-file")).to_have_value("")
        page.locator("#trial-form").evaluate("form => form.dispatchEvent(new Event('submit', {cancelable:true}))")
        assert api_calls == ["GET","POST"]
        assert page.evaluate("JSON.stringify([localStorage,sessionStorage])") == "[{},{}]"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not unexpected and not errors
    finally:
        page.close()


def check_navigation(browser, url):
    page = browser.new_page(viewport={"width":390,"height":844})
    calls = []
    unexpected = []
    def intercept(route):
        request = route.request
        parsed = urlparse(request.url)
        if parsed.scheme == "blob":
            route.continue_()
        elif parsed.netloc != urlparse(url).netloc:
            unexpected.append(request.url)
            route.abort()
        elif parsed.path == "/api/judge_trial":
            calls.append(request.method)
            route.fulfill(status=200, json={"enabled":False,"status":"disabled","max_audio_seconds":10,"max_script_chars":250,"message":"Fixture only"})
        elif parsed.path.startswith("/api/"):
            # The historic endpoint is not under test and must stay off.
            route.fulfill(status=503, json={"enabled":False})
        else:
            route.continue_()
    page.route("**/*", intercept)
    try:
        page.goto(url, wait_until="networkidle")
        assert calls == []
        page.locator("#opener").click()
        expect(page.get_by_role("link", name="Invitation-only Hindi → Tamil trial ↗")).to_be_visible()
        page.get_by_role("link", name="Invitation-only Hindi → Tamil trial ↗").click()
        expect(page.locator("#status-title")).to_contain_text("off")
        assert calls == ["GET"] and not unexpected
    finally:
        page.close()


def main():
    with serve(StaticFiles(directory="public", html=True)) as url, sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=os.environ.get("BOLO_BROWSER", "chrome"), args=["--disable-background-networking", "--mute-audio"])
        try:
            check_navigation(browser, url)
            print("Judge trial home link: PASS (no GET until navigation)")
            for width, outcome in [(320, "disabled"), (1440, "completed"), (390, "partial"), (320, "interrupted")]:
                run_browser(browser, url, width, outcome)
                print(f"Judge trial {width}px / {outcome}: PASS (mock only)")
        finally:
            browser.close()


if __name__ == "__main__":
    main()

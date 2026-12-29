"""Test exact public recording/SRT and synthetic five-minute WAV in a fresh signed-out browser.

Default: loopback static files, no external requests. --production explicitly permits
only GETs to this project's public origin, and blocks all API / cross-origin requests.
Nothing is uploaded to a provider; audio is browser-local and all I/O is locally guarded.
"""
import argparse
import io
import json
import os
import wave
from zipfile import ZipFile
from contextlib import nullcontext
from pathlib import Path

from tests.browser_review import StaticFiles, download, expect, serve, sync_playwright

PUBLIC = Path("public")
PRODUCTION = "https://bolobetter-omega.vercel.app"


def silence(seconds):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(round(seconds * 16000) * 2))
    return out.getvalue()


def run(browser, url, production, width=1440, height=900):
    context = browser.new_context(viewport={"width": width, "height": height},
                                  reduced_motion="reduce" if width == 320 else "no-preference",
                                  has_touch=width < 600, service_workers="block")
    page = context.new_page()
    page.set_default_timeout(15000)
    requests, blocked, errors = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def guard(route):
        req = route.request
        if req.url.startswith(url + "/") and req.method == "GET" and "/api/" not in req.url:
            if req.url != url + "/favicon.svg":
                requests.append(req.url)
            route.continue_()
        else:
            blocked.append(req.method)
            route.abort()

    def node(name):
        return page.locator("#make-" + name)

    def choose(name, blob, duration):
        node("audio").set_input_files({"name": name, "mimeType": "audio/wav", "buffer": blob})
        expect(node("player")).to_be_visible()
        expect(node("duration")).to_have_text(duration)

    def clear():
        page.once("dialog", lambda dialog: dialog.accept())
        node("clear").click()
        assert node("sound").get_attribute("src") is None
        expect(node("copy")).to_have_value("")

    page.route("**/*", guard)
    try:
        assert not context.cookies()
        fixture = json.loads((PUBLIC / "fixtures/meghalaya_recorded_demo.json").read_text(encoding="utf-8"))
        srt = fixture["analysis"]["srt_text"]
        page.goto(url + ("/#create" if production else "/"), wait_until="networkidle")
        if not production:
            # Follow the same path as a reviewer entering from the public homepage.
            page.locator("#try-demo-btn").press("Enter")
            expect(page.locator("#tour-hint")).to_contain_text("We changed one word")
            page.wait_for_function("document.querySelector('#tour-player').currentTime >= 5.746")
            page.locator("#tour-next").click()
            page.locator('input[value="recording"]').check()
            page.locator("#tour-next").click()
            assert download(page, "#tour-next").strip() == srt.strip()
            editor = page.locator('#after-export [data-next="create"]')
            expect(editor).to_be_focused()
            expect(editor).to_be_in_viewport(ratio=1)
            if width < 600:
                editor.tap()
            else:
                page.keyboard.press("Enter")
            expect(node("title")).to_be_focused()
            expect(node("copy")).to_have_value("")
            assert node("sound").get_attribute("src") is None
        expect(page.locator("#view-create")).to_be_visible()
        page.wait_for_load_state("networkidle")
        requests.clear()
        if not production:
            kit = page.locator(".make-kit")
            expect(kit).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            assert kit.locator("a").count() == 4
            opener = node("kit-open")
            expect(opener).to_be_in_viewport(ratio=1)
            expect(node("picker")).to_be_in_viewport(ratio=1)
            assert opener.evaluate("b=>getComputedStyle(b).color") == "rgb(255, 250, 241)"
            assert opener.bounding_box()["height"] >= 44
            # Capture the real setup prior to import; no synthetic UI screenshots.
            output = Path(".day2-review")
            output.mkdir(exist_ok=True)
            page.screenshot(path=output / f"practice-kit-{width}-setup.png", full_page=False, animations="disabled")
            if width < 600:
                opener.tap()
            else:
                opener.press("Enter")
            expect(node("play")).to_be_focused()
            expect(node("origin")).to_have_text("Recorded sample")
            expect(node("intro")).to_contain_text("choose a spelling")
            expect(node("duration")).to_have_text("00:25,896")
            expect(node("list")).to_have_value("2")
            expect(node("script")).to_have_value(fixture["analysis"]["intended_script"])
            assert node("copy").input_value().strip() == srt.strip()
            expect(node("reference")).to_contain_text("नदियाँ")
            expect(node("original")).to_contain_text("नदियां")
            expect(kit).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if width == 320:
                assert not page.locator("#view-create").evaluate("el=>el.getAnimations({subtree:true}).length")
            page.screenshot(path=output / f"practice-kit-{width}-opened.png", animations="disabled")
            node("play").click()
            page.wait_for_function("""() => {
                const a = document.querySelector('#make-sound');
                return !a.paused && a.currentTime > 4.713 && a.currentTime < 6.603;
            }""")
            node("use").click()
            node("list").select_option("10")
            expect(node("out")).to_have_value("00:00:25,788")
            edited = srt.strip().replace("नदियां", "नदियाँ") + "\n"
            assert download(page, "#make-download") == edited
            evidence = node("finish").locator('[data-track="evidence"]')
            expect(node("continue")).to_be_focused()
            expect(evidence).to_be_in_viewport(ratio=1)
            assert evidence.bounding_box()["height"] >= 44
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=output / f"editor-{width}-next.png", animations="disabled")
            assert set(requests) <= {url + "/audio/meghalaya_sample.wav"}
            requests.clear()
            if width < 600:
                evidence.tap()
            else:
                page.keyboard.press("Tab")
                expect(evidence).to_be_focused()
                page.keyboard.press("Enter")
            expect(page.locator("#evidence-title")).to_be_focused()
            expect(page.locator(".ev-trial")).to_contain_text("Live access is off")
            page.evaluate("document.fonts.ready")
            # The evidence heading can load its bundled display font on first visit.
            assert set(requests) <= {url + "/fonts/familjen-grotesk/latin.woff2"}, requests
            requests.clear()
            page.locator('.ev-intro [data-track="create"]').click()
            expect(node("title")).to_be_focused()
            expect(node("list")).to_have_value("10")
            assert download(page, "#make-download") == edited
            node("continue").click()
            node("list").select_option("2")
            page.once("dialog", lambda dialog: dialog.dismiss())
            node("clear").click()
            expect(node("text")).to_have_value("मेघालय में नदियाँ तेज़ बहती हैं।")
            clear()
            expect(node("origin")).to_have_text("On this device")
            assert set(requests) <= {url + "/audio/meghalaya_sample.wav"}
            assert not errors and not blocked
            print(f"{width}px: one-tap sample, cue 3 playback, spelling edit, exact SRT and cancel clear passed", flush=True)
            node("script").fill("Keep this draft")
            opener.click()
            expect(node("kit-note")).to_contain_text("session is unchanged")
            expect(node("script")).to_have_value("Keep this draft")
            clear()
            kit.locator("summary").click()
            assert all(h >= 44 for h in kit.locator("a").evaluate_all("els=>els.map(el=>el.getBoundingClientRect().height)"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            def fetch_download(selector):
                with page.expect_download() as dl:
                    page.locator(selector).click()
                return dl.value.suggested_filename, dl.value.path().read_bytes()
            zip_name, zip_bytes = fetch_download("#make-kit-download")
            assert zip_name == "meghalaya-practice-kit.zip"
            wav_name, wav_bytes = fetch_download("#make-kit-wav")
            srt_name, srt_bytes = fetch_download("#make-kit-srt")
            script_name, script_bytes = fetch_download("#make-kit-script")
            assert (wav_name, srt_name, script_name) == ("meghalaya_sample.wav", "meghalaya_original.srt", "meghalaya_intended.txt")
            assert wav_bytes == (PUBLIC / "audio/meghalaya_sample.wav").read_bytes()
            assert srt_bytes == srt.encode("utf-8")
            assert script_bytes == (fixture["analysis"]["intended_script"] + "\n").encode("utf-8")
            with ZipFile(io.BytesIO(zip_bytes)) as archive:
                assert archive.namelist() == [wav_name, srt_name, script_name]
                assert archive.read(wav_name) == wav_bytes
                assert archive.read(srt_name) == srt_bytes
                assert archive.read(script_name) == script_bytes
            allowed_downloads = {url + "/practice/meghalaya-practice-kit.zip", url + "/audio/meghalaya_sample.wav",
                                 url + "/practice/meghalaya_original.srt", url + "/practice/meghalaya_intended.txt"}
            assert set(requests) <= allowed_downloads and not blocked and not errors, (requests, blocked, errors)
            requests.clear()
            choose(wav_name, wav_bytes, "00:25,896")
            node("srt").set_input_files({"name": srt_name, "mimeType": "application/x-subrip", "buffer": srt_bytes})
            expect(node("srt-info")).to_be_visible()
            chosen = node("sound").get_attribute("src")
            opener.click()
            expect(node("kit-note")).to_contain_text("session is unchanged")
            expect(node("sound")).to_have_attribute("src", chosen)
            expect(node("script")).to_have_value("")
            assert node("copy").input_value().strip() == srt.strip()
            node("script").fill(script_bytes.decode("utf-8").strip())
        else:
            choose("meghalaya_sample.wav", (PUBLIC / "audio/meghalaya_sample.wav").read_bytes(), "00:25,896")
            node("copy").fill(srt)
        node("start").click()
        expect(node("list").locator("option")).to_have_count(11)
        node("list").select_option("10")
        expect(node("out")).to_have_value("00:00:25,788")
        assert download(page, "#make-download") == srt.strip() + "\n"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        if not production:
            page.screenshot(path=Path(".day2-review") / f"practice-kit-{width}-review.png", full_page=False, animations="disabled")
        print(f"{width}px: Original public WAV 25.896s + original 11-cue SRT (end 25.788s): exact pass/export", flush=True)
        clear()

        choose("shorter-synthetic.wav", silence(25.7), "00:25,700")
        node("copy").fill(srt)
        node("start").click()
        expect(node("error")).to_contain_text("Cue 11")
        if not production:
            expect(node("error")).to_contain_text("End 00:00:25,788 exceeds recording duration 00:00:25,700")
            expect(node("error")).to_contain_text("no captions were truncated")
        expect(node("editor")).to_be_hidden()
        print("Shorter 25.700s input rejects cue 11; no silent truncation", flush=True)
        clear()

        five = "1\n00:04:59,000 --> 00:05:00,000\nFive-minute local test.\n"
        choose("five-minute-synthetic.wav", silence(300), "05:00,000")
        node("copy").fill(five)
        node("start").click()
        expect(node("out")).to_have_value("00:05:00,000")
        assert download(page, "#make-download") == five
        print("Five-minute synthetic mono WAV + final-second SRT: exact pass/export", flush=True)
        clear()
        assert not blocked and not requests and not errors, (blocked, len(requests), errors)
        print("No editor network requests, API calls, cross-origin actions, or page errors", flush=True)
        if not production:
            page.goto(url + "/#captions", wait_until="networkidle")
            expect(page.locator("#view-captions")).to_be_visible()
            expect(page.locator("#view-captions h2")).to_contain_text("Multilingual Caption Studio")
            tamil = page.locator("#cs-trans-srt").input_value()
            assert tamil and "-->" in tamil
            page.locator(".caption-language-card button").click()
            expect(page.locator("#view-create")).to_be_visible()
            assert node("source-lang").locator("option").count() == 24
            node("source-lang").select_option("hi-IN")
            node("target-lang").select_option("bn-IN")
            expect(node("language-note")).to_contain_text("not compared word by word")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            requests.clear()
            choose("five-second-synthetic.wav", silence(5), "00:05,000")
            node("script").fill("नमस्ते दुनिया")
            node("start").click()
            expect(node("error")).to_contain_text("Provide your translated captions")
            target_srt = "1\n00:00:01,000 --> 00:00:04,000\nনমস্কার পৃথিবী\n"
            node("srt").set_input_files({"name":"bengali.srt","mimeType":"application/x-subrip","buffer":target_srt.encode("utf-8")})
            expect(node("srt-info")).to_be_visible()
            node("start").click()
            expect(node("pair")).to_be_hidden()
            expect(node("summary")).to_contain_text("No word-error comparison")
            assert download(page,"#make-download") == target_srt
            report = json.loads(download(page,"#make-report"))
            assert report["recording_language"] == "hi-IN" and report["subtitle_language"] == "bn-IN"
            assert report["automatic_translation"] is False and report["original_text_differences"] is None
            assert not requests and not blocked and not errors, (requests,blocked,errors)
            page.screenshot(path=Path(".day2-review") / f"multilingual-{width}-review.png",full_page=False,animations="disabled")
            page.evaluate("location.hash='captions'")
            expect(page.locator("#view-captions")).to_be_visible()
            assert page.locator("#cs-trans-srt").input_value() == tamil
            assert not blocked and not errors
            if width == 1440:
                # An old sample response must never replace a new personal draft.
                held = []
                pattern = "**/audio/meghalaya_sample.wav"
                page.route(pattern, lambda route: held.append(route))
                page.goto(url + "/#create", wait_until="domcontentloaded")
                page.reload(wait_until="domcontentloaded")
                opener.click()
                expect(opener).to_be_disabled()
                node("clear").click()
                expect(opener).to_be_enabled()
                node("script").fill("Keep my new draft")
                assert held
                page.unroute(pattern)
                for route in held:
                    route.continue_()
                page.wait_for_load_state("networkidle")
                expect(node("script")).to_have_value("Keep my new draft")
                expect(node("editor")).to_be_hidden()
                assert node("sound").get_attribute("src") is None
                # A failed public recording should leave manual import usable.
                page.route(pattern, lambda route: route.fulfill(status=503, body=""))
                page.reload(wait_until="networkidle")
                opener.click()
                expect(node("kit-note")).to_contain_text("Couldn’t open the sample")
                expect(opener).to_be_enabled()
                node("script").fill("New local draft")
                choose("local.wav", silence(5), "00:05,000")
                node("start").click()
                expect(node("text")).to_have_value("New local draft")
                assert not blocked and not errors
            print(f"{width}px: Manual Hindi→Bengali user-provided SRT export exact; no word mismatches/network; recorded Tamil unchanged",flush=True)

    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--production", action="store_true")
    args = parser.parse_args()
    server = nullcontext(PRODUCTION) if args.production else serve(StaticFiles(directory="public", html=True))
    with sync_playwright() as pw, server as url:
        browser = pw.chromium.launch(channel=os.environ.get("BOLO_BROWSER", "chrome"),
                                     args=["--disable-background-networking", "--mute-audio"])
        try:
            print("Public production (fresh signed-out context)" if args.production else "Isolated local candidate", flush=True)
            for width, height in ([(1440, 900)] if args.production else [(1440, 900), (390, 844), (320, 720)]):
                run(browser, url, args.production, width, height)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

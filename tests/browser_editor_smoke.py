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


def run(browser, url, production):
    context = browser.new_context(viewport={"width": 1440, "height": 900},
                                  reduced_motion="reduce", service_workers="block")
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
        page.goto(url + "/#create", wait_until="networkidle")
        expect(page.locator("#view-create")).to_be_visible()
        page.wait_for_load_state("networkidle")
        requests.clear()
        fixture = json.loads((PUBLIC / "fixtures/meghalaya_recorded_demo.json").read_text(encoding="utf-8"))
        srt = fixture["analysis"]["srt_text"]
        choose("meghalaya_sample.wav", (PUBLIC / "audio/meghalaya_sample.wav").read_bytes(), "00:25,896")
        node("copy").fill(srt)
        node("start").click()
        expect(node("list").locator("option")).to_have_count(11)
        node("list").select_option("10")
        expect(node("out")).to_have_value("00:00:25,788")
        assert download(page, "#make-download") == srt.strip() + "\n"
        print("Original public WAV 25.896s + original 11-cue SRT (end 25.788s): exact pass/export", flush=True)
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
            run(browser, url, args.production)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

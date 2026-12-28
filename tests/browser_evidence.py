"""Loopback-only Studio Evidence and navigation check at 1440, 390, 320 px."""
import os
from pathlib import Path
from tests.browser_review import StaticFiles, expect, serve, sync_playwright, tools

OUTPUT = Path(".day2-review")


def run(browser, url, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=width < 600,
                            reduced_motion="reduce" if width == 320 else "no-preference",
                            service_workers="block")
    page.set_default_timeout(7500)
    errors, blocked = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def guard(route):
        req = route.request
        if req.url.startswith(url + "/") and req.method == "GET" and "/api/" not in req.url:
            route.continue_()
        else:
            blocked.append((req.method, req.url.startswith(url + "/")))
            route.abort()

    def snap(name):
        page.evaluate("document.activeElement?.blur(); window.scrollTo(0, 0)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, name)
        page.screenshot(path=OUTPUT / f"evidence-{width}-{name}.png", full_page=True, animations="disabled")
        if name == "all":
            page.screenshot(path=OUTPUT / f"evidence-{width}-viewport.png", animations="disabled")

    page.route("**/*", guard)
    try:
        page.goto(url, wait_until="networkidle")
        page.locator("#browse-evidence").press("Enter")
        evidence = page.locator("#view-evidence")
        expect(evidence).to_be_visible()
        expect(page.locator("#evidence-title")).to_be_focused()
        expect(evidence.locator(".ev-card:visible")).to_have_count(8)
        expect(page.locator("#ev-count")).to_have_text("Showing 8 of 8 session records.")
        page.wait_for_load_state("networkidle")
        page.evaluate("document.fonts.ready")
        snap("all")
        trial = evidence.locator(".ev-trial")
        expect(trial).to_be_visible()
        expect(trial).to_contain_text("Protected trial · Closed")
        expect(trial.locator(".ev-trial-time")).to_have_text("00:00:00,072 → 00:00:04,222")
        assert trial.locator(".ev-trial-time").evaluate("el=>el.scrollWidth <= el.clientWidth")
        trial.locator("a").focus()
        expect(trial.locator("a")).to_be_focused()
        assert trial.evaluate("""el=>el.querySelector('a').getBoundingClientRect().top >=
                               el.querySelector('.ev-trial-limit').getBoundingClientRect().bottom + 6""")
        trial.locator("a").blur()
        trial.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        page.screenshot(path=OUTPUT / f"evidence-{width}-trial.png", animations="disabled")
        boundary = evidence.locator(".ev-experimental")
        expect(boundary).to_contain_text("Local adapters unverified live")
        expect(boundary).to_contain_text("5 items")
        expect(boundary).to_contain_text("1/1 passed")
        boundary.locator("summary").press("Enter")
        expect(boundary).to_contain_text("Human correction: the trial succeeded once")
        expect(boundary).to_contain_text("No API checklist run or deployment was verified")
        expect(boundary).to_contain_text("The greeting differed")
        boundary.evaluate("el=>el.scrollIntoView({block:'center',behavior:'instant'})")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        boundary.screenshot(path=OUTPUT / f"evidence-{width}-control-boundaries.png", animations="disabled")
        boundary.locator("summary").press("Enter")
        for kind, expected in (("try", 3), ("local", 4), ("boundary", 1), ("all", 8)):
            button = evidence.locator(f'[data-evidence-filter="{kind}"]')
            button.press("Enter")
            expect(button).to_have_attribute("aria-pressed", "true")
            expect(evidence.locator(".ev-card:visible")).to_have_count(expected)
            expect(page.locator("#ev-count")).to_have_text(f"Showing {expected} of 8 session records.")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        evidence.locator('[data-evidence-filter="local"]').click()
        dub = evidence.locator(".ev-dub")
        dub.locator("summary").press("Enter")
        expect(dub.locator("img")).to_be_visible()
        page.wait_for_function("document.querySelector('.ev-dub img').complete && document.querySelector('.ev-dub img').naturalWidth > 0")
        snap("local-open")
        if width == 320:
            assert not evidence.evaluate("(el) => el.getAnimations({subtree:true}).length")
        dub.locator("summary").press("Enter")
        evidence.locator('[data-evidence-filter="try"]').click()
        evidence.locator('[data-evidence-kind="try"] [data-track="captions"]').click()
        expect(page.locator("#view-captions")).to_be_visible()
        expect(page.locator(".cs-cue-input")).to_have_count(6)
        tools(page, "evidence")
        expect(evidence).to_be_visible()
        evidence.locator('[data-evidence-filter="local"]').click()
        evidence.locator('[data-evidence-kind="local"] [data-track="create"]').first.click()
        expect(page.locator("#view-create")).to_be_visible()
        expect(page.locator("#make-title")).to_be_focused()
        tools(page, "evidence")
        expect(evidence).to_be_visible()
        page.goto(url + "/#evidence", wait_until="networkidle")
        expect(evidence).to_be_visible()
        assert not blocked and not errors, (blocked, errors)
        print(f"{width}px evidence cards, keyboard filters, verified screenshot, real routes, no remote/API requests passed", flush=True)
    finally:
        page.close()


def main():
    OUTPUT.mkdir(exist_ok=True)
    with sync_playwright() as pw, serve(StaticFiles(directory="public", html=True)) as url:
        browser = pw.chromium.launch(channel=os.environ.get("BOLO_BROWSER", "chrome"),
                                     args=["--disable-background-networking", "--mute-audio"])
        try:
            for width, height in [(1440,900), (390,844), (320,720)]:
                run(browser,url,width,height)
        finally:
            browser.close()


if __name__ == "__main__":
    main()

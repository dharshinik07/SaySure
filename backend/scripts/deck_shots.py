"""Retake the pitch-deck screenshots from the running app, then print the deck to PDF.

Usage (from backend/, with SaySure running):  python scripts/deck_shots.py [--url http://127.0.0.1:8000]
Writes docs/deck/m-*.png (phone, 390x844 @2x), docs/deck/d-loan.png (desktop) and docs/SaySure-pitch-deck.pdf.
Speech is replaced by the same silent test voice the e2e suite uses, so nothing plays out loud.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DECK = ROOT / "docs" / "deck"
sys.path.insert(0, str(ROOT / "backend"))
from tests.e2e.run_e2e import FAKE_SPEECH  # noqa: E402


def ask(page, text):
    page.fill("#ask-input", text)
    page.press("#ask-input", "Enter")


def open_sample(page, url, name):
    page.goto(url)
    page.get_by_role("button", name=name).click()
    expect(page.locator("#player")).to_be_visible(timeout=120000)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    url = ap.parse_args().url
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        phone = browser.new_context(bypass_csp=True, viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                    permissions=["microphone"])
        phone.add_init_script(FAKE_SPEECH)
        page = phone.new_page()

        page.goto(url)
        page.wait_for_timeout(2600)                      # the highlighter and the stamp have landed
        page.screenshot(path=DECK / "m-upload.png")

        open_sample(page, url, "PG rental agreement")
        page.wait_for_timeout(1600)
        page.click("#p-play")                            # pause on a sentence with its clause chip
        page.wait_for_timeout(800)
        page.screenshot(path=DECK / "m-briefing.png")

        page.evaluate("""fetch('/api/readback',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({text:'what if I leave after four months'})}).then(r=>r.json())
            .then(b=>window.Voice.handleHeard(b.text,b.readback))""")
        expect(page.locator("#confirm")).to_be_visible()
        page.screenshot(path=DECK / "m-readback.png")
        page.evaluate("window.Voice.handleHeard('haan', null)")
        expect(page.locator(".a .calc").last).to_be_visible(timeout=60000)
        page.wait_for_timeout(600)
        page.evaluate("window.scrollTo(0, document.getElementById('player').getBoundingClientRect().top + scrollY - 150)")
        page.wait_for_timeout(400)
        page.screenshot(path=DECK / "m-answer.png")

        page.select_option("#language", "hi")
        # the briefing is re-made in Hindi (an AI request): wait until the player shows it
        page.wait_for_function("document.getElementById('player').dataset.mode === 'brief' && "
                               "/[ऀ-ॿ]/.test(document.getElementById('player-text').textContent)", timeout=90000)
        page.wait_for_timeout(500)
        page.evaluate("window.scrollTo(0, 0)")
        page.click("#p-play")
        page.wait_for_timeout(800)
        page.screenshot(path=DECK / "m-hindi.png")
        page.select_option("#language", "en")
        page.wait_for_function("!/[ऀ-ॿ]/.test(document.getElementById('player-text').textContent)", timeout=90000)
        page.get_by_role("button", name="End session").click()

        page.click("#open-record")
        page.check("#record-consent")
        page.evaluate("""window.__heard = ['Rent is 12,500 a month, payable by the 5th.', 'And the deposit?',
            'Deposit is Rs. 25,000. I will return it within 30 days after you leave.', 'Okay, thank you.']""")
        page.click("#record-start")
        expect(page.locator("#record-lines li")).to_have_count(4, timeout=10000)
        page.screenshot(path=DECK / "m-record.png")
        page.click("#record-start")
        expect(page.locator("#player")).to_be_visible(timeout=120000)
        page.wait_for_timeout(1200)
        page.click("#p-play")
        page.wait_for_timeout(800)   # let the sentence finish inking in
        page.screenshot(path=DECK / "m-promised.png")

        desk = browser.new_context(bypass_csp=True, viewport={"width": 1366, "height": 860}, device_scale_factor=2)
        desk.add_init_script(FAKE_SPEECH)
        d = desk.new_page()
        open_sample(d, url, "Shop loan")
        d.wait_for_timeout(1000)
        ask(d, "Can I prepay the loan after 6 months?")
        expect(d.locator(".a .cite").last).to_be_visible(timeout=60000)
        d.wait_for_timeout(1200)
        d.screenshot(path=DECK / "d-loan.png")

        deck = browser.new_page()
        deck.goto((DECK / "deck.html").as_uri())
        deck.wait_for_timeout(1500)
        deck.pdf(path=str(ROOT / "docs" / "SaySure-pitch-deck.pdf"), width="1280px", height="720px", print_background=True)
        browser.close()
    print("Deck screenshots and PDF written to", ROOT / "docs")


if __name__ == "__main__":
    main()

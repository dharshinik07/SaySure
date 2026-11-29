"""Browser end-to-end tests through the running SaySure web app (Playwright).

Starts two servers itself:
  :8765  the real app, no API key (what you get before adding OPENAI_API_KEY)
  :8766  the real app + scripted TEST provider (exercises AI screens offline)

Usage (from backend/):  python -m tests.e2e.run_e2e  [--shots DIR]
Needs: pip install playwright && playwright install chromium
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[2]
FIX = BACKEND / "tests" / "fixtures"
results: list[tuple[str, bool, str]] = []


def check(name: str, fn) -> None:
    try:
        fn()
        results.append((name, True, ""))
        print(f"PASS  {name}")
    except Exception as e:  # noqa: BLE001
        results.append((name, False, str(e).splitlines()[0][:200]))
        print(f"FAIL  {name}: {str(e).splitlines()[0][:200]}")


def start(cmd: list[str], port: int) -> subprocess.Popen:
    env = {**os.environ, "OPENAI_API_KEY": ""}
    p = subprocess.Popen(cmd, cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
            return p
        except Exception:
            time.sleep(0.25)
    p.kill()
    raise RuntimeError(f"server on {port} did not start: {p.stderr.read().decode()[-500:]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/tmp/saysure-shots")
    args = ap.parse_args()
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)

    plain = start([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8765", "--log-level", "warning"], 8765)
    stub = start([sys.executable, "-m", "tests.e2e.stub_server", "8766"], 8766)
    errors: list[str] = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                               "--autoplay-policy=no-user-gesture-required"])
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                      permissions=["microphone"])
            page = ctx.new_page()
            # Expected HTTP statuses (e.g. 503 "needs a key") are logged by Chrome as
            # "Failed to load resource"; those are not script errors.
            page.on("console", lambda m: m.type == "error" and "fonts.g" not in m.text
                    and "Failed to load resource" not in m.text and errors.append(m.text))
            page.on("pageerror", lambda e: errors.append(str(e)))

            # ---------------- A. No API key (what a judge gets out of the box) ----------------
            base = "http://127.0.0.1:8765"
            page.goto(base)
            page.screenshot(path=shots / "01-upload.png", full_page=True)
            check("A1 upload screen loads with sample agreements",
                  lambda: expect(page.get_by_role("button", name="Shop loan")).to_be_visible())

            page.get_by_role("button", name="Shop loan").click()
            check("A2 one-tap sample opens the check-text screen",
                  lambda: expect(page.get_by_role("heading", name="Check what we read")).to_be_visible(timeout=15000))
            check("A3 type, pages and clauses detected",
                  lambda: expect(page.locator("#review-meta")).to_contain_text("2 pages, 11 numbered clauses. It looks like a loan agreement."))
            check("A4 explains basic mode", lambda: expect(page.locator("#review-status")).to_contain_text("Basic mode"))
            page.locator("details.outline summary").click()
            page.screenshot(path=shots / "02-review.png", full_page=True)

            page.get_by_role("button", name="Explain it to me").click()
            check("A5 basic-mode briefing quotes cited clauses",
                  lambda: expect(page.locator("#panel-briefing")).to_contain_text("The Borrower shall repay in 36 monthly instalments of Rs. 18,076"))
            check("A6 mode badge shown", lambda: expect(page.locator(".mode.basic")).to_be_visible())
            page.screenshot(path=shots / "03-briefing-basic.png", full_page=True)
            page.get_by_role("tab", name="Risks").click()
            check("A7 rule-based risks: personal guarantee is red with a lawyer prompt",
                  lambda: expect(page.locator(".risk[data-sev='red']").filter(has_text="Clause 5, p. 2")).to_contain_text("talking to a lawyer"))
            page.get_by_role("tab", name="What you owe").click()
            check("A8 obligations from the agreement's own words",
                  lambda: expect(page.locator("#panel-obligations")).to_contain_text("36 monthly instalments"))

            page.fill("#ask-input", "Can I pay off early?")
            page.press("#ask-input", "Enter")
            check("A9 no-key answer quotes Clause 4", lambda: expect(page.locator(".a").last).to_contain_text("Clause 4, p. 2"))
            page.fill("#ask-input", "skip to the guarantee section")
            page.press("#ask-input", "Enter")
            check("A10 navigation: skip to guarantee -> Clause 5",
                  lambda: expect(page.locator("#clause-5")).to_have_class("clause current"))
            page.fill("#ask-input", "read clothes seven slowly")
            page.press("#ask-input", "Enter")
            check("A11 misheard 'clothes seven' still goes to Clause 7",
                  lambda: expect(page.locator("#clause-7")).to_have_class("clause current"))
            page.fill("#ask-input", "go back")
            page.press("#ask-input", "Enter")
            check("A12 'go back' returns to Clause 5", lambda: expect(page.locator("#clause-5")).to_have_class("clause current"))

            # Voice in basic mode: browser speech result -> read-back -> spoken "yes" -> answer
            page.evaluate("window.Voice.handleHeard('what if I miss two EMIs in 3 months', null)")
            page.evaluate("""fetch('/api/readback',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({text:'what if I miss an e m i for 3 months'})}).then(r=>r.json())
                .then(b=>window.Voice.handleHeard(b.text,b.readback))""")
            check("A13 read-back asks to confirm '3 months'",
                  lambda: expect(page.locator("#confirm")).to_contain_text("I heard 3 months. Is that right?"))
            page.screenshot(path=shots / "04-readback-basic.png")
            page.evaluate("window.Voice.handleHeard('yes', null)")
            check("A14 spoken 'yes' sends the question; answer cites Clause 7",
                  lambda: expect(page.locator(".a").last).to_contain_text("Clause 7, p. 2"))

            # Error recovery: a failed request shows a retry that works
            page.route("**/ask", lambda route: route.fulfill(status=502, content_type="application/json",
                                                             body='{"error": "Something went wrong on my side. Please try once more."}'))
            page.fill("#ask-input", "What is the interest rate?")
            page.press("#ask-input", "Enter")
            check("A15 error shows a Try again button", lambda: expect(page.get_by_role("button", name="Try again")).to_be_visible())
            page.unroute("**/ask")
            page.get_by_role("button", name="Try again").click()
            check("A16 Try again succeeds", lambda: expect(page.locator(".a").last).to_contain_text("interest rate"))
            page.screenshot(path=shots / "05-answers-basic.png", full_page=False)

            page.get_by_role("button", name="End session").click()
            check("A17 End session deletes the document",
                  lambda: expect(page.locator("#upload-status")).to_contain_text("Your document has been deleted"))

            # ---------------- B. Scripted test provider ----------------
            base = "http://127.0.0.1:8766"
            page.goto(base)
            page.set_input_files("#file", str(FIX / "rental_agreement.pdf"))
            expect(page.get_by_role("heading", name="Check what we read")).to_be_visible(timeout=15000)
            check("B1 warning about the missing Clause 9 is shown",
                  lambda: expect(page.locator("#review-warnings")).to_contain_text("Clause 7.1 mentions Clause 9"))
            page.get_by_role("button", name="Explain it to me").click()
            check("B2 briefing sections render with citations",
                  lambda: expect(page.locator("#panel-briefing")).to_contain_text("You pay rent of Rs. 12,500 by the 5th of every month."))
            check("B3 key numbers shown on screen", lambda: expect(page.locator("#panel-briefing .numbers").first).to_contain_text("Rs. 12,500"))
            check("B4 top risks in briefing (Clause 6.3 red first)",
                  lambda: expect(page.locator("#panel-briefing .brief-section").last.locator("p").first).to_contain_text("Clause 6.3, p. 2"))
            page.screenshot(path=shots / "06-briefing-ai.png", full_page=True)

            page.locator("#panel-briefing .cite").first.click()
            check("B5 citation chip opens the exact clause text",
                  lambda: expect(page.locator("#clause-dialog")).to_contain_text("This agreement is for 11 months"))
            page.screenshot(path=shots / "07-clause-dialog.png")
            page.get_by_role("button", name="Close").click()

            page.get_by_role("tab", name="What you owe").click()
            check("B6 obligations timeline groups recurring payments",
                  lambda: expect(page.locator("#panel-obligations")).to_contain_text("Again and again"))
            page.screenshot(path=shots / "08-owe.png", full_page=True)

            page.fill("#ask-input", "What happens if I leave early?")
            page.press("#ask-input", "Enter")
            ans = page.locator(".a").last
            check("B7 answer cites Clause 6.3 and 6.2", lambda: (expect(ans).to_contain_text("Clause 6.3, p. 2"), expect(ans).to_contain_text("Clause 6.2, p. 2")))
            check("B8 verification dropped the computed Rs. 25,000 claim", lambda: expect(ans).not_to_contain_text("25,000"))
            check("B9 high-risk answer suggests a lawyer", lambda: expect(ans).to_contain_text("speaking to a lawyer"))
            page.fill("#ask-input", "Can I keep a pet?")
            page.press("#ask-input", "Enter")
            check("B10 not-found answer", lambda: expect(page.locator(".a.notfound").last).to_contain_text("This agreement does not mention that."))
            page.fill("#ask-input", "How much is the deposit?")
            page.press("#ask-input", "Enter")
            check("B10b ambiguous question asks which one, with choices",
                  lambda: expect(page.get_by_role("button", name="How much is the security deposit?")).to_be_visible())
            page.get_by_role("button", name="How much is the security deposit?").click()
            check("B10c tapping a choice answers it with a citation",
                  lambda: expect(page.locator(".a").last).to_contain_text("Clause 4.1, p. 2"))
            page.screenshot(path=shots / "09-answers-ai.png", full_page=False)

            # Voice: fake microphone -> Whisper (scripted) -> read-back -> confirm -> answer
            page.locator("#mic").click()
            check("B11 mic starts listening", lambda: expect(page.locator("#mic")).to_have_attribute("aria-pressed", "true"))
            page.wait_for_timeout(1500)
            page.screenshot(path=shots / "10-listening.png")
            page.locator("#mic").click()
            check("B12 numbers read back for confirmation",
                  lambda: expect(page.locator("#confirm")).to_contain_text("I heard 4 months and 25,000 rupees. Is that right?", timeout=10000))
            page.screenshot(path=shots / "11-readback-ai.png")
            page.get_by_role("button", name="Yes, ask it").click()
            check("B13 confirmed voice question is answered with citations",
                  lambda: expect(page.locator(".a").last).to_contain_text("Clause 6.3, p. 2", timeout=10000))
            check("B14 spoken reply plays (server speech) with a Stop control",
                  lambda: expect(page.locator("#stop-speaking")).to_be_visible(timeout=5000))
            page.get_by_role("button", name="Stop speaking").click()
            check("B15 Stop speaking interrupts", lambda: expect(page.locator("#stop-speaking")).to_be_hidden())

            check("B16 no JavaScript errors in either run", lambda: (_ for _ in ()).throw(AssertionError("; ".join(errors))) if errors else None)
            browser.close()
    finally:
        for p in (plain, stub):
            p.terminate()

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{len(results)} browser checks passed. Screenshots: {shots}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

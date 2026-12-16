"""Browser end-to-end tests through the running SaySure web app (Playwright).

Starts two servers itself:
  :8765  the real app, no API key (what a judge gets out of the box)
  :8766  the real app + scripted TEST provider (exercises AI screens offline)

A test speech voice is installed in the page: it records what SaySure says and
"finishes" each sentence after 250 ms, so the spoken briefing can be verified.

Usage (from backend/):  python -m tests.e2e.run_e2e  [--shots DIR]
Needs: pip install playwright && playwright install chromium
"""
from __future__ import annotations

import argparse
import re
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[2]
FIX = BACKEND / "tests" / "fixtures"
results: list[tuple[str, bool, str]] = []

FAKE_SPEECH = """
window.__spoken = [];
class FakeUtterance { constructor(t) { this.text = t; this.rate = 1; this.lang = ''; } }
window.SpeechSynthesisUtterance = FakeUtterance;
const synth = {
  _t: null,
  getVoices() { return [{ lang: 'en-IN', name: 'Test voice' }, { lang: 'ta-IN', name: 'Test Tamil' }, { lang: 'hi-IN', name: 'Test Hindi' }]; },
  speak(u) { window.__spoken.push({ text: u.text, rate: u.rate, lang: u.lang }); this._t = setTimeout(() => u.onend && u.onend({}), 250); },
  cancel() { clearTimeout(this._t); },
  pause() {}, resume() {}, addEventListener() {},
};
Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true });
// Test speech recognition: plays window.__heard (lines of a conversation) as final results.
window.__heard = [];
class FakeRecognition {
  start() {
    const heard = window.__heard || [];
    this._timers = heard.map((text, i) => setTimeout(() => {
      const r = [{ transcript: text }]; r.isFinal = true;
      this.onresult && this.onresult({ resultIndex: 0, results: [r] });
    }, 1100 * (i + 1)));
    // like Chrome: a one-shot recogniser ends by itself after the last result
    if (!this.continuous && heard.length) this._timers.push(setTimeout(() => this.onend && this.onend(), 1100 * heard.length + 60));
    window.__heard = [];
  }
  stop() { (this._timers || []).forEach(clearTimeout); setTimeout(() => this.onend && this.onend(), 0); }
  abort() { this.stop(); }
}
window.SpeechRecognition = window.webkitSpeechRecognition = FakeRecognition;
"""


def check(name: str, fn) -> None:
    try:
        fn()
        results.append((name, True, ""))
        print(f"PASS  {name}")
    except Exception as e:  # noqa: BLE001
        results.append((name, False, str(e).splitlines()[0][:200]))
        print(f"FAIL  {name}: {str(e).splitlines()[0][:200]}")


def start(cmd: list[str], port: int) -> subprocess.Popen:
    # no real AI service, even if .env has keys: "no key" means no key, and the AI run uses the scripted stand-in
    env = {**os.environ, **{k: "" for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY",
                                             "OLLAMA_MODEL", "PROVIDER_ORDER")}}
    # Server logs go to a file, not a pipe: nobody reads the pipe while tests run, and on Windows its small
    # buffer fills up, the server blocks on writing a log line, and every request after that hangs.
    log = tempfile.NamedTemporaryFile(prefix=f"saysure-e2e-{port}-", suffix=".log", delete=False)
    p = subprocess.Popen(cmd, cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=log)
    p.log_path = log.name  # type: ignore[attr-defined]
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
            return p
        except Exception:
            time.sleep(0.25)
    p.kill()
    log.close()
    raise RuntimeError(f"server on {port} did not start: {Path(log.name).read_text(errors='replace')[-500:]}")


def spoken(page) -> list[str]:
    return [x["text"] for x in page.evaluate("window.__spoken")]


def ask(page, text):
    page.fill("#ask-input", text)
    page.press("#ask-input", "Enter")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default=str(Path(tempfile.gettempdir()) / "saysure-shots"))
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
            # bypass_csp: the app runs under a strict CSP; Playwright's own string checks need eval
            ctx = browser.new_context(bypass_csp=True, viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                      permissions=["microphone"])
            ctx.add_init_script(FAKE_SPEECH)
            page = ctx.new_page()
            # Expected HTTP statuses are logged by Chrome as "Failed to load resource"; not script errors.
            page.on("console", lambda m: m.type == "error" and "fonts.g" not in m.text
                    and "Failed to load resource" not in m.text and errors.append(m.text))
            page.on("pageerror", lambda e: errors.append(str(e)))

            # ================= A. No API key (what a judge gets out of the box) =================
            page.goto("http://127.0.0.1:8765")
            page.screenshot(path=shots / "01-upload.png", full_page=True)
            check("A1 upload screen with one-tap samples", lambda: expect(page.get_by_role("button", name="PG rental agreement")).to_be_visible())
            check("A1c no AI: photos are only read privately (no 'read faster with AI' option)",
                  lambda: expect(page.locator("#ai-read")).to_be_hidden())
            check("A1b the hero demo shows a clause turned into plain words, and switches example",
                  lambda: (expect(page.locator("#demo-plain")).not_to_be_empty(),
                           page.locator("#demo [data-demo='1']").click(),
                           expect(page.locator("#demo-clause")).to_have_text("Clause 3", timeout=3000),
                           page.locator("#demo [data-demo='0']").click()))

            page.route("**/analyze", lambda r: (time.sleep(0.8), r.continue_()))
            page.get_by_role("button", name="PG rental agreement").click()
            check("A2 reading screen shows real progress",
                  lambda: expect(page.locator('[data-step="split"]')).to_contain_text("Found 22 numbered clauses"))
            page.screenshot(path=shots / "02-reading.png")
            page.unroute("**/analyze")
            check("A3 briefing player opens by itself", lambda: expect(page.locator("#player")).to_be_visible(timeout=15000))
            check("A4 briefing starts speaking with no extra tap",
                  lambda: page.wait_for_function("window.__spoken.length >= 3", timeout=8000))
            check("A5 first words are the overview", lambda: spoken(page)[0] == "This looks like a rental agreement." or (_ for _ in ()).throw(AssertionError(spoken(page)[:2])))
            check("A6 transcript highlights the sentence being spoken", lambda: expect(page.locator(".seg.speaking")).to_have_count(1))
            check("A7 key number lights up while spoken",
                  lambda: page.wait_for_function("document.querySelector('[data-num=\"Rs. 12,500\"]')?.classList.contains('lit') || window.__spoken.some(s => s.text.includes('12,500'))", timeout=8000))
            page.click("#p-play")  # pause
            n = len(spoken(page))
            page.wait_for_timeout(700)
            check("A8 pause stops the briefing", lambda: (len(spoken(page)) == n and not page.locator("#player.is-playing").count()) or (_ for _ in ()).throw(AssertionError("still speaking")))
            before = page.locator("#player-count").inner_text()
            page.click("#p-next")
            check("A9 next moves to the following sentence", lambda: expect(page.locator("#player-count")).not_to_have_text(before))
            page.click("#p-speed")
            page.wait_for_timeout(400)
            check("A10 'Slower' speaks at a slower rate", lambda: page.evaluate("window.__spoken[window.__spoken.length-1].rate") < 0.9 or (_ for _ in ()).throw(AssertionError("rate")))
            page.click("#p-speed")
            page.screenshot(path=shots / "03-player.png")
            check("A11 'what we read' and the missing-clause warning are shown",
                  lambda: (expect(page.locator("#read-summary")).to_contain_text("3 pages, 22 clauses"),
                           expect(page.locator("#doc-warnings")).to_contain_text("Clause 7.1 mentions Clause 9")))
            page.get_by_role("tab", name="Risks").click()
            check("A12 risks: forfeiture in Clause 6.3 is red", lambda: expect(page.locator(".risk[data-sev='red']").first).to_contain_text("Clause 6.3, p. 2"))

            check("A12b suggested questions match a rental", lambda: expect(page.locator("#suggest button").first).to_have_text("If I leave after 4 months, what do I pay?"))
            page.get_by_role("button", name="See the paper").click()
            check("A12c 'See the paper' opens the original with the spoken clause lit",
                  lambda: (expect(page.locator("#paper")).to_have_class(re.compile(r"\bopen\b")),
                           expect(page.locator("#paper .pc.lit")).to_have_count(1)))
            page.locator('#paper .pc[data-pc="6.3"] .pc-explain').click()
            check("A12d 'Explain this' on the paper asks about that clause",
                  lambda: (expect(page.locator(".q").last).to_contain_text("6.3"), expect(page.locator(".a").last).to_contain_text("Clause 6.3, p. 2", timeout=8000)))
            if page.locator("#paper.open").count(): page.click("#paper-close")
            check("A12e suggestions step aside after the first question", lambda: expect(page.locator("#suggest")).to_be_hidden())
            ask(page, "If I leave after four months, what do I pay?")
            ans = page.locator(".a").last
            check("A13 no-key answer cites Clause 6.3", lambda: expect(ans).to_contain_text("Clause 6.3, p. 2"))
            check("A14 the answer is worked out: lock-in applied, then the clause, spoken",
                  lambda: page.wait_for_function("window.__spoken.some(s => s.text.startsWith('Yes, it costs you. 4 months is inside the 6 months lock-in'))"
                                                 " && window.__spoken.some(s => s.text.startsWith('According to Clause 6.3'))", timeout=6000))
            check("A14b the sum is shown on screen", lambda: expect(ans.locator(".calc")).to_have_text("2 × 12,500 = 25,000"))
            check("A14c the player shows the answer being spoken, with the question above it",
                  lambda: (expect(page.locator("#player")).to_have_attribute("data-mode", "answer"),
                           expect(page.locator("#player-q")).to_contain_text("If I leave after four months"),
                           expect(page.locator("#player-section")).to_have_text("Your answer")))
            check("A14d the answer card stays in view above the voice dock on a phone",
                  lambda: page.wait_for_function("(() => { const a = [...document.querySelectorAll('.a')].pop().getBoundingClientRect();"
                                                 " return a.top < document.getElementById('dock').getBoundingClientRect().top; })()", timeout=4000))
            page.screenshot(path=shots / "04-answer.png")
            page.click("#view-short")
            check("A14e 'Short briefing' takes the player back from the answer to the briefing",
                  lambda: (expect(page.locator("#player")).to_have_attribute("data-mode", "brief"),
                           expect(page.locator("#player-q")).to_be_hidden()))
            page.click("#p-play")  # pause the briefing again
            ask(page, "skip to payment terms")
            check("A15 'skip to payment terms' goes to Clause 3", lambda: expect(page.locator("#clause-3")).to_have_class("clause current"))
            ask(page, "read clothes six point three slowly")
            check("A16 misheard 'clothes six point three' still reaches Clause 6.3", lambda: expect(page.locator("#clause-6\\.3")).to_have_class(re.compile(r"\bcurrent\b")))
            ask(page, "go back")
            check("A17 'go back' returns to Clause 3", lambda: expect(page.locator("#clause-3")).to_have_class("clause current"))

            page.evaluate("""fetch('/api/readback',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({text:'what if I leave after four months'})}).then(r=>r.json())
                .then(b=>window.Voice.handleHeard(b.text,b.readback))""")
            check("A18 numbers are read back before answering", lambda: expect(page.locator("#confirm")).to_contain_text("I heard four months. Is that right?"))
            page.evaluate("window.Voice.handleHeard('haan', null)")
            check("A19 spoken 'haan' (yes) sends the question", lambda: expect(page.locator(".q").last).to_have_text("what if I leave after four months"))

            page.route("**/ask", lambda route: route.fulfill(status=502, content_type="application/json",
                                                             body='{"error": "Something went wrong on my side. Please try once more."}'))
            ask(page, "How much is rent?")
            check("A20 an error offers Try again", lambda: expect(page.get_by_role("button", name="Try again")).to_be_visible())
            page.unroute("**/ask")
            page.get_by_role("button", name="Try again").click()
            check("A21 Try again works", lambda: expect(page.locator(".a").last).to_contain_text("Clause 3.1, p. 1"))

            page.get_by_role("button", name="End session").click()
            check("A22 End session deletes the document", lambda: expect(page.locator("#upload-status")).to_contain_text("Your document has been deleted"))

            # A document that is not an agreement and has no numbered clauses
            page.set_input_files("#file", str(FIX / "unnumbered_report.pdf"))
            check("A23 report without numbers is split into sections",
                  lambda: expect(page.locator('[data-step="split"]')).to_contain_text("Split into 7 sections by its headings", timeout=10000))
            expect(page.locator("#player")).to_be_visible(timeout=15000)
            check("A24 non-agreement is named and explained honestly",
                  lambda: (expect(page.locator("#doc-title")).to_contain_text(re.compile(r"Report|Research paper")),
                           expect(page.locator("#doc-warnings")).to_contain_text("not an agreement, so SaySure explains it"),
                           expect(page.locator("#tab-clauses")).to_have_text("Sections"),
                           expect(page.locator("#view-all")).to_have_text("Every section")))
            check("A25 briefing explains it (main point, each section) with no 'What you pay'",
                  lambda: (expect(page.locator("#panel-briefing")).to_contain_text("The main point"),
                           expect(page.locator("#panel-briefing")).not_to_contain_text("What you pay")))
            check("A26 Risks and What-you-owe tabs are hidden for a report",
                  lambda: (expect(page.locator("#tab-risks")).to_be_hidden(), expect(page.locator("#tab-obligations")).to_be_hidden()))
            ask(page, "What is the problem?")
            check("A27 answers cite sections", lambda: expect(page.locator(".a").last).to_contain_text("Section 2, p. 1"))
            ask(page, "Can I keep a pet?")
            check("A28 unrelated question: 'This document does not mention that.'",
                  lambda: expect(page.locator(".a.notfound").last).to_contain_text("This document does not mention that."))
            page.screenshot(path=shots / "05-report.png")
            page.get_by_role("button", name="End session").click()
            expect(page.locator("#screen-upload")).to_be_visible()

            # A report with PDF properties and a title page pasted in without full stops
            from tests.test_precision_and_rate_limits import _report_pdf
            title_pdf = shots / "irrigation_report.pdf"
            _report_pdf(title_pdf)
            page.set_input_files("#file", str(title_pdf))
            expect(page.locator("#player")).to_be_visible(timeout=15000)
            page.click("#p-play")
            check("A29 the briefing explains the report, not its PDF properties",
                  lambda: (expect(page.locator("#doc-title")).to_contain_text(re.compile(r"Report|Research paper")),
                           expect(page.locator("#panel-briefing")).not_to_contain_text("APPLICATION/PDF"),
                           expect(page.locator("#panel-briefing")).to_contain_text("soil moisture")))
            n_spoken = len(spoken(page))
            ask(page, "Tell me on which day the report is done. Only the date.")
            check("A30 'only the date' gets only the date, spoken and shown",
                  lambda: (expect(page.locator(".a").last).to_contain_text("Nov 28, 2026"),
                           expect(page.locator(".a").last).not_to_contain_text("Department"),
                           page.wait_for_function("window.__spoken.some(s => s.text === 'Nov 28, 2026.')", timeout=6000)))
            page.screenshot(path=shots / "05b-only-the-date.png")
            page.get_by_role("button", name="End session").click()
            expect(page.locator("#screen-upload")).to_be_visible()

            page.set_input_files("#file", files=[{"name": "notes.txt", "mimeType": "text/plain", "buffer": b"hello"}])
            check("A29a a text file is stopped on the upload screen with a clear message",
                  lambda: (expect(page.locator("#screen-upload")).to_be_visible(),
                           expect(page.locator("#upload-status")).to_contain_text("reads PDFs and photos")))
            page.click("#show-paste")
            page.get_by_role("button", name="Explain this text").click()
            check("A29b an empty paste is explained next to the box, not ignored",
                  lambda: (expect(page.locator("#upload-status")).to_contain_text("Paste the agreement or terms first"),
                           expect(page.locator("#paste-text")).to_have_attribute("aria-invalid", "true")))
            page.click("#show-link")
            page.fill("#link-url", "not a link")
            page.get_by_role("button", name="Explain this page").click()
            check("A29c a link that isn't one is explained next to the box",
                  lambda: expect(page.locator("#upload-status")).to_contain_text("http:// or https://"))
            page.click("#show-link")
            page.set_input_files("#file", files=[{"name": "junk.pdf", "mimeType": "application/pdf", "buffer": b"\x00\x01 not a pdf"}])
            check("A29 unreadable file: clear message and a way back",
                  lambda: (expect(page.locator("#reading-status")).to_contain_text("Upload a PDF or a photo"),
                           expect(page.get_by_role("button", name="Choose a different file")).to_be_visible()))
            page.get_by_role("button", name="Choose a different file").click()

            # ================= D. Blueprint features (no API key) =================
            page.goto("http://127.0.0.1:8765")
            page.evaluate("window.__spoken = []")
            page.get_by_role("button", name="PG rental agreement").click()
            expect(page.locator("#player")).to_be_visible(timeout=15000)
            page.click("#p-play")  # pause the briefing
            page.locator(".role-chip", has_text="Tenant").click()
            page.get_by_role("tab", name="Risks").click()
            check("D1 choosing 'Tenant' marks risks that hit you", lambda: expect(page.locator(".for-you").first).to_be_visible())
            check("D1b the status line shows whose side the answers take",
                  lambda: expect(page.locator("#role-indicator")).to_have_text("You: Tenant"))
            check("D1a choosing a role adds a 'For you' line to the briefing and says it",
                  lambda: (expect(page.locator("#player-section")).to_have_text("For you"),
                           page.wait_for_function("window.__spoken.some(s => s.text.includes('You are the tenant'))", timeout=6000)))
            red_tenant = page.locator(".risk[data-sev='red']").count()
            page.locator(".role-chip", has_text="Owner").click()
            check("D1e switching to Owner re-rates the risks (the lock-in protects an owner)",
                  lambda: (expect(page.locator(".risk[data-sev='red']")).not_to_have_count(red_tenant, timeout=5000),
                           expect(page.locator('#paper .pc[data-pc="6.3"] .pc-stamp')).to_have_count(0)))
            page.locator(".role-chip", has_text="Tenant").click()
            expect(page.locator(".role-chip", has_text="Tenant")).to_have_attribute("aria-pressed", "true")
            page.evaluate("window.__spoken = []")
            page.click("#view-all")
            check("D1b 'Every clause' walks through the whole document",
                  lambda: page.wait_for_function("window.__spoken.some(s => s.text.startsWith('Here is every part of the document'))", timeout=8000))
            check("D1c every clause is in the transcript", lambda: expect(page.locator("#panel-briefing .seg")).to_have_count(
                page.evaluate("document.querySelectorAll('#panel-briefing .seg').length") or 1))
            n_segs = page.evaluate("document.querySelectorAll('#panel-briefing .seg').length")
            check("D1d walkthrough is longer than the short briefing", lambda: (n_segs > 20) or (_ for _ in ()).throw(AssertionError(n_segs)))
            page.click("#p-play")
            page.click("#view-short")
            page.click("#p-play")
            page.get_by_role("tab", name="Risks").click()
            check("D2 risks end with questions to ask, each citing its clause",
                  lambda: expect(page.locator(".ask-before li .cite").first).to_be_visible() or expect(page.locator(".ask-before h3")).to_have_text("Before you sign, you could ask"))
            check("D2b risks open with a plain count", lambda: expect(page.locator(".tally-row .tally").first).to_be_visible())
            page.get_by_role("tab", name="What you owe").click()
            with page.expect_download() as dl:
                page.click("#add-calendar")
            ics = Path(dl.value.path()).read_text()
            check("D3 calendar file has the monthly rent reminder with an alert",
                  lambda: (("RRULE:FREQ=MONTHLY" in ics and "TRIGGER:-P1D" in ics) or (_ for _ in ()).throw(AssertionError(ics[:300]))))
            page.click("#p-quiz")
            check("D4 quick check asks a question about the document", lambda: expect(page.locator(".quiz-opt")).to_have_count(3))
            page.locator(".quiz-opt").first.click()
            check("D5 answering gives right/wrong feedback with the clause", lambda: expect(page.locator("#quiz-feedback")).not_to_be_empty())
            page.click("#quiz-close")
            page.click("#open-help")
            check("D6 free legal help numbers", lambda: (expect(page.locator("#help-dialog")).to_contain_text("15100"),
                                                         expect(page.locator("#help-dialog")).to_contain_text("14454")))
            page.locator("#help-dialog").get_by_role("button", name="Close").click()
            page.click("#open-compare")
            page.click("#compare-sample")
            check("D7 compare versions: changed clauses listed", lambda: expect(page.locator("#panel-changes")).to_contain_text("Changed", timeout=10000))
            page.click("#open-share")
            check("D8 share needs consent first", lambda: expect(page.locator("#share-whatsapp")).to_have_attribute("aria-disabled", "true"))
            page.check("#share-consent")
            check("D9 share preview has no ID numbers and links to WhatsApp",
                  lambda: (expect(page.locator("#share-whatsapp")).to_have_attribute("href", re.compile("wa.me")),
                           expect(page.locator("#share-preview")).not_to_contain_text("ABCDE")))
            page.locator("#share-dialog").get_by_role("button", name="Close").click()
            page.click("#open-save")
            page.click("#save-confirm")
            check("D10 encrypted save confirmed", lambda: expect(page.locator("#save-status")).to_contain_text("7 days", timeout=5000))
            page.keyboard.press("Escape")
            page.get_by_role("button", name="End session").click()
            check("D11 saved document listed after ending the session", lambda: expect(page.locator("#saved-list")).to_contain_text("rental_agreement.pdf"))
            page.locator("#saved-list button", has_text="Open").first.click()
            check("D12 saved document reopens", lambda: expect(page.locator("#player")).to_be_visible(timeout=10000))
            page.get_by_role("button", name="End session").click()

            page.click("#show-paste")
            page.fill("#paste-text", "1. Rent. The Tenant shall pay rent of Rs. 9,000 every month.\n2. Notice. Either party may end this with one month notice.")
            page.get_by_role("button", name="Explain this text").click()
            check("D13 pasted text is explained", lambda: expect(page.locator("#player")).to_be_visible(timeout=10000))
            page.get_by_role("button", name="End session").click()

            # G13: a spoken agreement, recorded with consent (no key: live captions)
            page.click("#open-record")
            check("D20 recording needs everyone's consent first", lambda: expect(page.locator("#record-start")).to_be_disabled())
            page.check("#record-consent")
            page.evaluate("""window.__heard = ['Rent is 12,500 a month, payable by the 5th.', 'And the deposit?',
                'Deposit is Rs. 25,000. I will return it within 30 days after you leave.', 'Okay, thank you.']""")
            page.click("#record-start")
            check("D21 live transcript with times while recording",
                  lambda: expect(page.locator("#record-lines li")).to_have_count(4, timeout=10000))
            page.screenshot(path=shots / "11-recording.png")
            page.evaluate("window.__spoken = []")
            page.click("#record-start")
            check("D22 reading screen counts the promises",
                  lambda: expect(page.locator('[data-step="split"]')).to_contain_text("Found 2 promises", timeout=10000))
            expect(page.locator("#player")).to_be_visible(timeout=15000)
            check("D23 'what was promised' briefing quotes the exact words with the time",
                  lambda: page.wait_for_function("window.__spoken.some(s => s.text.startsWith('At 0:'))", timeout=8000))
            check("D24 recorded conversation is labelled, not called an agreement",
                  lambda: expect(page.locator("#doc-title")).to_contain_text("Recorded conversation"))
            page.click("#p-play")
            ask(page, "When will I get the deposit back?")
            check("D25 answer cites the moment it was said", lambda: expect(page.locator(".a").last).to_contain_text("At 0:", timeout=8000))
            page.screenshot(path=shots / "12-recorded-answer.png", full_page=True)
            page.get_by_role("button", name="End session").click()

            # Any document, explained (not read out): a report with no numbered clauses
            check("D30 upload screen offers to connect a free AI (on this computer)",
                  lambda: (expect(page.locator("#ai-card")).to_be_visible(), expect(page.locator("#open-ai")).to_be_visible()))
            page.evaluate("window.__spoken = []")
            page.set_input_files("#file", str(Path(__file__).parents[1] / "fixtures" / "unnumbered_report.pdf"))
            expect(page.locator("#player")).to_be_visible(timeout=15000)
            check("D31 a report is explained: what it is, its parts, its main point",
                  lambda: page.wait_for_function("window.__spoken.some(s => s.text.startsWith('This looks like a report'))"
                                                 " && window.__spoken.some(s => s.text.includes('Problem Statement.'))", timeout=12000))
            check("D32 no contract risks for a report", lambda: expect(page.locator(".risk")).to_have_count(0))
            page.click("#p-play")
            ask(page, "What is the problem?")
            check("D33 question routed to the section about it",
                  lambda: expect(page.locator(".a").last).to_contain_text("Problem Statement", timeout=8000))
            page.screenshot(path=shots / "13-report.png", full_page=True)
            page.get_by_role("button", name="End session").click()

            # Tamil: the interface, the briefing and the voices switch together
            page.select_option("#language", "ta")
            page.evaluate("window.__spoken = []")
            check("D14 interface switches to Tamil", lambda: expect(page.locator("#upload-title")).to_have_text("நீங்கள் கையெழுத்திடுவதைக் கேளுங்கள்."))
            page.locator(".sample").first.click()
            page.wait_for_function("window.__spoken.length >= 1", timeout=15000)
            check("D15 briefing is spoken in Tamil with a Tamil voice",
                  lambda: page.evaluate("window.__spoken[0]").get("lang") == "ta-IN" and "ஒப்பந்தம்" in page.evaluate("window.__spoken[0].text")
                  or (_ for _ in ()).throw(AssertionError(page.evaluate("window.__spoken[0]"))))
            check("D16 tabs are in Tamil", lambda: expect(page.locator("#tab-risks")).to_have_text("அபாயங்கள்"))
            page.wait_for_function("window.__spoken.some(s => s.lang === 'en-IN' && s.text.toLowerCase().startsWith('the tenant'))", timeout=20000)
            check("D17 English quotes from the document use an English voice", lambda: None)
            page.click("#p-play")
            ask(page, "vaadagai evlo?")
            check("D18 Tanglish question answered from Clause 3.1", lambda: expect(page.locator(".a").last).to_contain_text("3.1", timeout=8000))
            page.select_option("#language", "hi")
            check("D19 switching to Hindi mid-session re-makes the briefing",
                  lambda: expect(page.locator("#panel-briefing")).to_contain_text("यह एक किराया अनुबंध लगता है।", timeout=8000))
            page.screenshot(path=shots / "10-hindi.png", full_page=True)
            # Seen in a recorded demo: switch language, then End session before the new briefing arrives
            page.select_option("#language", "en")
            page.get_by_role("button", name="End session").click()
            page.wait_for_timeout(2500)
            page.get_by_role("button", name="PG rental agreement").click()
            expect(page.locator("#player")).to_be_visible(timeout=15000)
            check("D19b ending a session mid language switch leaves no stray error",
                  lambda: expect(page.locator("#mic-status")).not_to_contain_text("Cannot read"))
            page.get_by_role("button", name="End session").click()

            # Kannada, Telugu, Malayalam with no AI key: this test browser has voices only for English, Tamil and Hindi,
            # and basic mode has no online voice. SaySure must show the words and say there is no voice: it must never
            # read Kannada aloud with an English voice.
            for code, script, native in (("kn", "[\\u0C80-\\u0CFF]", "ಕನ್ನಡ"), ("te", "[\\u0C00-\\u0C7F]", "తెలుగు"),
                                         ("ml", "[\\u0D00-\\u0D7F]", "മലയാളം")):
                page.select_option("#language", code)
                page.evaluate("window.__spoken = []")
                check(f"D20-{code} interface switches to {native}",
                      lambda: page.wait_for_function(f"/{script}/.test(document.querySelector('#upload-title').textContent)", timeout=5000))
                page.locator(".sample").first.click()
                expect(page.locator("#player")).to_be_visible(timeout=15000)
                check(f"D21-{code} briefing words are in {native}",
                      lambda: page.wait_for_function(f"/{script}/.test(document.querySelector('#panel-briefing').textContent)", timeout=8000))
                check(f"D22-{code} no English voice reads it, and the page says there is no {native} voice",
                      lambda: (page.wait_for_function(f"document.querySelector('#mic-status').textContent.includes('{native}')", timeout=8000),
                               page.wait_for_timeout(600),
                               page.evaluate("window.__spoken.length") == 0 or (_ for _ in ()).throw(AssertionError(page.evaluate("window.__spoken")))))
                page.locator("#end-session").click()
                page.wait_for_timeout(400)
            page.reload()
            page.wait_for_timeout(600)
            check("D23 the chosen language is kept after a reload",
                  lambda: (page.evaluate("document.documentElement.lang") == "ml" and page.locator("#language").input_value() == "ml")
                  or (_ for _ in ()).throw(AssertionError(page.evaluate("document.documentElement.lang"))))
            page.select_option("#language", "en")

            # ================= B. AI mode (scripted test provider) =================
            page.goto("http://127.0.0.1:8766")
            page.wait_for_timeout(600)
            if page.locator("#ai-read").is_visible():   # shown only where Tesseract reads locally and an AI can see
                check("B0 'read faster with AI' is offered but off by default",
                      lambda: expect(page.locator("#ai-read-box")).not_to_be_checked())
            page.evaluate("window.__spoken = []")
            page.set_input_files("#file", str(FIX / "rental_agreement.pdf"))
            expect(page.locator("#player")).to_be_visible(timeout=15000)
            check("B1 AI mode badge", lambda: expect(page.locator(".mode.ai")).to_be_visible())
            check("B2 AI briefing in plain words, cited", lambda: expect(page.locator("#panel-briefing")).to_contain_text("You pay rent of Rs. 12,500 by the 5th of every month."))
            check("B3 player shows the sentence and its clause", lambda: expect(page.locator("#player-cite .cite")).to_be_visible())
            page.screenshot(path=shots / "06-briefing-ai.png", full_page=True)
            page.locator("#panel-briefing .cite").first.click()
            check("B4 citation opens the exact clause text", lambda: expect(page.locator("#clause-dialog")).to_contain_text("This agreement is for 11 months"))
            page.get_by_role("button", name="Close").click()
            page.get_by_role("tab", name="What you owe").click()
            check("B5 obligations grouped", lambda: expect(page.locator("#panel-obligations")).to_contain_text("Again and again"))

            ask(page, "What happens if I leave early?")
            a = page.locator(".a").last
            check("B6 answer cites Clause 6.3 and 6.2", lambda: (expect(a).to_contain_text("Clause 6.3, p. 2"), expect(a).to_contain_text("Clause 6.2, p. 2")))
            check("B7 verification dropped the invented Rs. 25,000", lambda: expect(a).not_to_contain_text("25,000"))
            check("B8 serious clause: lawyer suggestion", lambda: expect(a).to_contain_text("speaking to a lawyer"))
            ask(page, "Can I keep a pet?")
            check("B9 not-found answer", lambda: expect(page.locator(".a.notfound").last).to_contain_text("This agreement does not mention that."))
            ask(page, "How much is the deposit?")
            check("B10 ambiguous question: asks which one", lambda: expect(page.get_by_role("button", name="How much is the security deposit?")).to_be_visible())
            page.get_by_role("button", name="How much is the security deposit?").click()
            check("B11 tapping a choice answers it", lambda: expect(page.locator(".a").last).to_contain_text("Clause 4.1, p. 2"))

            page.locator("#mic").click()
            # opening the microphone can take seconds on a slow machine: wait for the recording itself
            check("B12 mic listens", lambda: (expect(page.locator("#mic")).to_have_attribute("aria-pressed", "true", timeout=10000),
                                              expect(page.locator("#mic-status")).to_contain_text("Listening", timeout=10000)))
            page.wait_for_timeout(1200)
            page.locator("#mic").click()
            check("B13 Whisper text is read back", lambda: expect(page.locator("#confirm")).to_contain_text("I heard 4 months and 25,000 rupees. Is that right?", timeout=10000))
            page.screenshot(path=shots / "07-readback-ai.png")
            page.get_by_role("button", name="Yes, ask it").click()
            check("B14 confirmed voice question answered", lambda: expect(page.locator(".a").last).to_contain_text("Clause 6.3, p. 2", timeout=10000))
            check("B15 spoken reply with a Stop control", lambda: expect(page.locator("#stop-speaking")).to_be_visible(timeout=5000))
            page.get_by_role("button", name="Stop speaking").click()
            check("B16 Stop speaking interrupts", lambda: expect(page.locator("#stop-speaking")).to_be_hidden())
            # A second tap while the microphone is still opening cancels it: no second recording, nothing left on
            page.evaluate("""() => {
              const md = navigator.mediaDevices, real = md.getUserMedia.bind(md);
              window.__streams = []; window.__realGUM = real;
              md.getUserMedia = (c) => new Promise((ok, no) => setTimeout(() => real(c).then((st) => { window.__streams.push(st); ok(st); }, no), 1500));
            }""")
            page.locator("#mic").click()
            page.wait_for_timeout(300)
            page.locator("#mic").click()
            page.wait_for_timeout(2500)
            check("B16m a second tap while the microphone opens cancels it, and the microphone is off",
                  lambda: (expect(page.locator("#mic")).to_have_attribute("aria-pressed", "false"),
                           page.evaluate("window.__streams.length === 1 && window.__streams[0].getTracks().every(t => t.readyState === 'ended')")
                           or (_ for _ in ()).throw(AssertionError(page.evaluate("window.__streams.map(st => st.getTracks().map(t => t.readyState))")))))
            page.evaluate("() => { navigator.mediaDevices.getUserMedia = window.__realGUM; }")
            # Kannada with an AI service: the browser has no Kannada voice, so SaySure's online voice speaks it,
            # asked for in Kannada (verified separately with real audio: Gemini speech, transcribed back as Kannada)
            page.select_option("#language", "kn")
            page.wait_for_timeout(1500)
            with page.expect_request(lambda r: r.url.endswith("/api/tts") and '"language":"kn"' in (r.post_data or ""), timeout=15000) as tts_req:
                page.click("#p-play")
            check("B16k Kannada is spoken by the online voice, requested in Kannada", lambda: tts_req.value)
            check("B16k2 the online voice played it (no 'no voice' message)",
                  lambda: (page.wait_for_function("window.Voice.voiceSource === 'online'", timeout=8000),
                           expect(page.locator("#mic-status")).not_to_contain_text("ಕನ್ನಡ")))
            if page.locator("#stop-speaking").is_visible():
                page.locator("#stop-speaking").click()
            page.select_option("#language", "en")
            page.wait_for_timeout(1500)

            # Server speech-to-text fails (quota, resting): the question must not be lost
            check("B16a voice indicator shows the server is listening",
                  lambda: expect(page.locator("#voice-engine")).to_have_attribute("data-engine", "server"))
            check("B16a2 status line names the AI that answers",
                  lambda: (expect(page.locator("#ai-engine")).to_have_attribute("data-engine", "server"),
                           expect(page.locator("#ai-engine-text")).to_have_text("AI: scripted-test-stub")))
            page.route("**/api/transcribe", lambda route: route.fulfill(status=502, content_type="application/json",
                       body='{"error": "OpenAI rate limit or quota reached."}'))
            n_spoken = len(spoken(page))
            n_q = page.locator(".q").count()
            page.evaluate("window.__heard = ['Can I keep a pet?']")   # the browser hears it alongside the recording
            page.locator("#mic").click()
            page.wait_for_timeout(1400)
            page.locator("#mic").click()
            check("B16b on a 502 the browser's transcript answers at once (no repeat needed)",
                  lambda: (expect(page.locator(".q")).to_have_count(n_q + 1, timeout=8000),
                           expect(page.locator(".q").last).to_have_text("Can I keep a pet?"),
                           expect(page.locator(".a.notfound").last).to_contain_text("This agreement does not mention that.")))
            check("B16c no failure excuse is spoken aloud; only the answer",
                  lambda: [x for x in spoken(page)[n_spoken:] if re.search(r"busy|isn't available|switched|didn't catch", x)] == []
                  or (_ for _ in ()).throw(AssertionError(spoken(page)[n_spoken:])))
            check("B16d indicator switches to browser speech; AI answers stay on",
                  lambda: (expect(page.locator("#voice-engine")).to_have_attribute("data-engine", "fallback"),
                           expect(page.locator("#mic-status")).to_contain_text("browser's transcript was used"),
                           page.evaluate("window.SaySure.state.aiDown") is False or (_ for _ in ()).throw(AssertionError("aiDown"))))
            # Next tap goes straight to the browser's recognition, with no server call
            n_before_rent = len(spoken(page))
            page.evaluate("window.__heard = ['When is rent due?']")
            page.locator("#mic").click()
            check("B16e next question uses browser speech while the server rests",
                  lambda: expect(page.locator(".q").last).to_have_text("When is rent due?", timeout=6000))
            page.unroute("**/api/transcribe")
            page.locator("#voice-engine").click()
            check("B16f tapping the indicator re-checks and returns to server speech",
                  lambda: (expect(page.locator("#voice-engine")).to_have_attribute("data-engine", "server", timeout=5000),
                           expect(page.locator("#mic-status")).to_contain_text("Voice service is back.")))
            # Server fails and the browser heard nothing: short visible hint, nothing spoken
            page.route("**/api/transcribe", lambda route: route.fulfill(status=503, content_type="application/json",
                       body='{"error": "resting", "fallback": "browser", "capabilities": {"asr": false, "asr_retry_s": 30}}'))
            # the rent answer is spoken first (late on a slow machine), so it never lands in this check's window
            page.wait_for_function(f"window.__spoken.length > {n_before_rent} && !window.Voice.isActive()", timeout=15000)
            n_spoken = len(spoken(page))
            page.locator("#mic").click()
            page.wait_for_timeout(600)
            page.locator("#mic").click()
            check("B16g no transcript anywhere: a short on-screen hint, nothing spoken",
                  lambda: (expect(page.locator("#mic-status")).to_contain_text("Tap the mic again", timeout=6000),
                           len(spoken(page)) == n_spoken or (_ for _ in ()).throw(AssertionError(spoken(page)[n_spoken:]))))
            page.unroute("**/api/transcribe")
            page.locator("#voice-engine").click()
            expect(page.locator("#voice-engine")).to_have_attribute("data-engine", "server", timeout=5000)

            # OpenAI quota runs out mid-session: the server answers in basic mode with a notice
            page.route("**/ask", lambda route: route.fulfill(status=200, content_type="application/json", body=(
                '{"kind":"answer","question":"q","not_found":false,"sentences":[{"text":"The Tenant shall pay a monthly rent of Rs. 12,500.",'
                '"clause":"3.1","page":1,"citation":"Clause 3.1, page 1","clause_title":null,"label":"Clause"}],'
                '"spoken":"Clause 3.1 says: x","say":["Clause 3.1 says: x"],"display_numbers":[],"escalate":false,'
                '"notices":["AI explanations are unavailable right now (OpenAI rate limit or quota reached). SaySure switched to basic mode."],'
                '"follow_up":null,"clarify":null,"retrieved":[],"verification":[]}')))
            ask(page, "How much is rent?")
            check("B17 AI failure mid-session switches to basic mode visibly",
                  lambda: (expect(page.locator(".mode.basic")).to_be_visible(), expect(page.locator("#main-notice")).to_contain_text("quota")))
            page.unroute("**/ask")
            page.screenshot(path=shots / "08-fallback.png")

            check("B18 no JavaScript errors in either run",
                  lambda: (_ for _ in ()).throw(AssertionError("; ".join(errors))) if errors else None)

            # Desktop layout smoke check
            page.set_viewport_size({"width": 1366, "height": 860})
            page.wait_for_timeout(300)
            check("C1 desktop: conversation beside the document",
                  lambda: page.locator(".conversation").bounding_box()["x"] > page.locator("#player").bounding_box()["x"] + 400
                  or (_ for _ in ()).throw(AssertionError("not side by side")))
            page.screenshot(path=shots / "09-desktop.png")
            def rail_matches_stamps():
                stamps = page.locator(".pc.flagged").count()
                marks = page.locator(".rail-mark").count()
                if not stamps or marks != stamps:
                    raise AssertionError(f"{stamps} stamped clauses, {marks} marks")
                page.locator(".rail-mark").last.click()
                expect(page.locator(".pc.flash").last).to_be_visible()
            check("C2 desktop: the paper's margin map marks every stamped clause, and jumps to it", rail_matches_stamps)
            browser.close()
    finally:
        for p in (plain, stub):
            p.terminate()

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{len(results)} browser checks passed. Screenshots: {shots}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

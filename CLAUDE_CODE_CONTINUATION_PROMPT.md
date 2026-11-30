# Paste this into Claude Code (from the project root)

You are taking over **SaySure**, a voice-first app that explains agreements and any document in plain English,
Tamil or Hindi, and answers spoken questions with clause citations. It is our entry for the **Build for Bharat
hackathon (Scaler × Wispr Flow), Round 2**, team Code Nest. **The submission deadline is today, 30 Nov 2026,
11:59 pm IST.** The submission needs:
- a public GitHub repo that starts without any secret keys
- a YouTube demo of 3 minutes or less
- a pitch deck PDF
- optionally, a live link

The work so far was done by another Claude agent in a claude.ai conversation. Continue it; do not restart it.

## Step 1: Read, then check against reality
1. Read `CLAUDE_CODE_HANDOVER.md` completely, then `CLAUDE.md` and `README.md`.
2. **Don't trust the documents blindly; inspect the code.** Run `git log --oneline`. Skim these files:
   - `backend/app/main.py`
   - `backend/app/llm/__init__.py`
   - `backend/app/qa/answer.py`, `basic.py` and `understand.py`
   - `frontend/app.js` and `frontend/voice.js`
   - `frontend/styles.css`
3. Set up and run everything, on Windows (PowerShell):
   ```powershell
   cd backend; python -m venv .venv; .venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt; playwright install chromium
   $env:OPENBLAS_NUM_THREADS=1; pytest -q
   python -m tests.e2e.run_e2e
   uvicorn app.main:app --port 8000
   ```
   Expected: 326 passed (3 OCR tests may skip without Tesseract) and 99/99 browser checks. If anything differs,
   find out why before changing features. Tell me in one line whenever the handover and the code disagree.

## Step 2: Rules you must follow
- **Preserve existing work.** Change things incrementally. Do not rebuild, re-scaffold, switch frameworks or
  restyle from scratch. Keep:
  - the "interpreter's desk with Indian stamp paper" design: violet stamp ink `#3A2D8C`, Mukta and Courier Prime,
    the paper pane that lights up the spoken clause, rubber-stamp risk marks, the seal mic
  - basic (no-key) mode
  - the grounding and verification pipeline
  - provider failover
- **Never hardcode or commit API keys.** Keys come from environment variables or `.env` (git-ignored). Never print
  a key. Never commit `.env`, virtual environments, `node_modules` or caches.
- **No fake or hardcoded analysis or answers, and no fake URLs.** Never claim a feature works unless you have
  verified it: by a test, by running it, or by a screenshot you looked at. Say plainly what you could not verify.
- **Don't break existing tests.** After every change set, run the full suite with `OPENBLAS_NUM_THREADS=1` and the
  e2e checks. Add tests for every behaviour you add or fix.
- **Decide independently.** Don't ask me to approve design or implementation choices. Ask only when you are
  blocked on something only I can provide: an API key, GitHub or Render access, recording the video.
- **Speed with quality.** The deadline is tonight. Prioritise in the order below. Avoid generic designs and
  superficial changes. Any UI you touch must stay unique and premium, and work at 390px and 1440px.
- **Answers and explanations:**
  - Answer exactly what was asked, briefly, in plain spoken language, in the user's chosen language.
  - Respect "only the date", "just the amount", "in one sentence" and "yes or no".
  - Never dump sections, PDF metadata or cover pages.
  - Say "does not mention that" only when the document truly doesn't.
- **Voice:**
  - Never lose a spoken question.
  - Show problems on screen instead of speaking them (except a blocked microphone).
  - Fall back to browser speech quietly.
- **Not legal advice.** Keep the legal-aid help and the "consider a lawyer" prompt on serious risks.

## Step 3: Work in this order
1. **Verify with real AI** (the biggest risk: no AI service has ever been called live).
   - Ask me once for a free Gemini and/or Groq key (I'll put it in `.env`, or use the in-app "Connect a free AI").
   - Then exercise every flow in Chrome:
     - the three samples, plus a real report PDF with a title page
     - simple, specific and "only the date" questions
     - voice questions in English, Tamil and Hindi
     - a role switch
     - "Every clause"
     - "Record a conversation"
   - Fix real-world failures (model names, JSON schema support, 429 formats, Gemini audio format), each with a test.
   - Watch the `saysure` logs.
2. **Fix known gaps** (handover §7):
   - Stale README lines.
   - Update `docs/demo-script.md` to the current UI.
   - On phones, make a new answer visible after asking.
   - Optional: self-host the fonts for offline demos; mention browser-speech privacy.
3. **Ship:**
   - Help me create a **public GitHub repo** and push. First verify `.env` is untracked and no key patterns exist.
   - Optionally deploy to Render with `render.yaml` (keys only in Render's settings), then check `/api/health`
     and one full run on the live URL.
   - Update the README's submission checklist.
4. **Demo video:** give me a tight 3-minute shot list matched to the current UI, showing:
   - the paper lighting up during the auto-playing briefing
   - a voice question with read-back
   - "Can I keep a pet?" → "does not mention that"
   - "Only the date" on a report
   - Tamil
   - a role switch
   - a recorded conversation

   Mention it runs without keys. Prepare the app state (samples, a real report) so recording goes smoothly.
5. **Deck:** update numbers or screenshots if they changed (`docs/deck/deck.html` → `docs/SaySure-pitch-deck.pdf`).
6. **Only then**, if time remains: polish (answer visibility, deck screenshots), then stretch items (streaming,
   Kannada).

## Step 4: How to report
- **Before each step,** say in one line what you are about to do.
- **After each step,** give me the result, what you verified and how, and anything still unverified or broken.
- **Commit** after each working change set, with clear messages.
- **At the end,** give me:
  - the repo URL
  - the live URL (if deployed)
  - the test counts
  - what is left
  - an honest list of limitations

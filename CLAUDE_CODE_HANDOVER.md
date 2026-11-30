# SaySure: complete project handover for Claude Code

Written 30 Nov 2026, 13:45 IST, by the Claude agent that built the project in a claude.ai conversation.
**The Round 2 submission deadline is today, 30 Nov 2026, 11:59 pm IST.**

How to read this document:
- **Fact** means I checked it against the code, the tests or git history before writing.
- **Plan / idea** means it was discussed or suggested but not built.
- The earliest part of the conversation (the first build on 29 Nov) reaches me only through a condensed
  summary, my memory notes and the repository itself. Where details from that period are reconstructed, I say so.
  Everything from the OCR fixes onwards (29 Nov evening to now) I saw directly.

Trust the code over this document if they ever disagree, and tell the user when they do.

---

## 0. Where the code is, and what to do first

- **The repository** is a local git repo built in Claude's cloud workspace. It has **no git remote**: it has never
  been pushed to GitHub. There are 15 feature commits up to `298b0d4`, plus one commit that adds this handover (see §4.8): 16 in all.
- **What the user has:** they received `saysure.zip` several times. Those zips were made with `git archive`, so they
  hold the files but **no git history**. With this handover they also get `saysure-with-git-history.zip`, which
  includes the `.git` folder. **Use that one**, so commits and history carry on.
- **The user's computer:** Windows 11 (x64), device name "dharshini". They have earlier run the app and tests on
  Windows: 3 OCR tests failed there until Tesseract handling was fixed. Python, conda/anaconda, VS Code,
  Cursor and the Render and Supabase CLIs appear to be installed (home folder names only; versions not checked).
- **First commands** (Windows PowerShell, from the project root):
  ```powershell
  cd saysure\backend
  python -m venv .venv; .venv\Scripts\Activate.ps1
  pip install -r requirements-dev.txt; playwright install chromium
  $env:OPENBLAS_NUM_THREADS=1; pytest -q          # expect 326 passed (3 OCR tests skip if Tesseract is missing)
  python -m tests.e2e.run_e2e                      # expect 99/99 browser checks
  uvicorn app.main:app --port 8000                 # then open http://localhost:8000 in Chrome or Edge
  ```
  The user asked for `OPENBLAS_NUM_THREADS=1` on Windows in every test request (numpy is used for photo deskew).

---

## 1. Project overview

### 1.1 Name, idea and problem
- **Name:** SaySure. Tagline used in the app: *"Hear what you're signing."* The README title is *"SaySure: talk to your agreement"*.
- **Problem:** millions of people in India sign rental agreements, internship and job offers, loans and insurance
  papers they cannot really read: long, legal, in English. Literacy, language and confidence are the barriers.
- **Idea:** a **voice-first** app. You upload a document; SaySure **explains it out loud** in plain language
  (English, Tamil or Hindi). You ask your own questions by voice ("If I leave after four months, what do I pay?").
  Every answer cites the exact clause and page as proof. It is **not legal advice**: it points to free legal aid.
- **Target users:** tenants in PGs and rented rooms, students and interns, first-job employees, small borrowers
  and guarantors, policyholders. They are often more comfortable in Tamil or Hindi, and often on a phone.
- **Later scope (from the user's last three requests):** *any* document must be understood and explained,
  including reports, project plans, letters and policies, not only agreements.

### 1.2 Hackathon context (facts from the conversation)
- **Event:** "Build for Bharat" hackathon, **Scaler × Wispr Flow**. Theme: *Everyday access for all*.
  **Team:** Code Nest. **Team lead (submits):** Madhan Kumar T.
- **Stage:** Round 2, a working prototype.
- **Round 2 submission:**
  1. A **public GitHub repo** that **starts without any secret keys**.
  2. A **YouTube demo of 3 minutes or less**.
  3. A **pitch deck PDF**.
  4. An optional **live link**.
- **Deadline:** **30 Nov 2026, 11:59 pm IST.**
- **Judging criteria:** **not known to me.** They were not given in the parts of the conversation I can see. Ask
  the user only if they matter for a decision; otherwise optimise for a working, impressive, honest demo.
- **Blueprint document:** *"SaySure – Existing Technologies, Gaps and Build Blueprint"* (a PDF the user uploaded,
  md5 `a8f8fb49…`). It defines MVP items, V2/V3 features, gaps G1–G13 (for example G6 personalisation,
  G8 privacy, G9 cross-references, G13 verbal agreement capture), a pipeline, an Appendix A extraction schema and an
  Appendix B runtime system prompt. The README's **"Blueprint traceability"** table maps every blueprint item to
  code. **The PDF itself is not in the repo.** If Claude Code needs it, ask the user to put it in the project
  folder (for example `docs/blueprint.pdf`).

### 1.3 Vision and intended outcome
A judge, or a real user, opens the app with no setup, taps a sample or uploads a document, and **within seconds
SaySure is talking**:
- It explains what the document is and what matters, with risky clauses stamped on the original.
- The user asks anything by voice and gets a short, exact, cited answer in their language.
- It never guesses ("This agreement does not mention that.") and never dead-ends (it works with no AI key, and
  survives quota and rate limits).

The user explicitly wants it to feel **premium, unique and surprising to judges**, not a generic AI dashboard.

---

## 2. The user's requirements and instructions

### 2.1 Standing rules, still in force
These are quoted or closely paraphrased from the user.
1. **Follow the blueprint PDF.**
2. **AI:** OpenAI/Whisper originally. Later all of these were added with failover: Gemini, Groq, OpenRouter
   and Ollama. **"Wispr Flow must not be mandatory."**
3. **"API keys: Use environment variables. Never hardcode or commit API keys."**
4. **Packaging:** a ZIP or repo must **exclude** `node_modules`, virtualenvs, caches and real keys or secrets (`.env`).
5. **"No fake or hardcoded agreement analysis… Never claim a feature works unless it has been verified."** No fake URLs.
6. **"IMPLEMENT, DON'T JUST SUGGEST… Do not ask me to approve every design decision."** Work autonomously and decide.
7. **"Do not declare completion until you have implemented, tested, and reviewed the improvements."**
8. **"Do not break existing tests."** Every request ended with: run the full pytest suite (with
   `OPENBLAS_NUM_THREADS=1` on Windows) and confirm all tests pass.
9. **Speed:** *"proceed next implementation fast… doing everything and giving it at once"*.
10. **Honesty about limits:** say what is not verified (for example, that AI was never called live).

### 2.2 Features the user specifically asked for (in the order asked, from 29 Nov evening)
1. **Fix 3 OCR test failures** caused by Tesseract missing on their machine, then *"make the upgrade and corrections"*.
2. *"It should be able to answer whatever question I ask… current system only takes the data and just reads it
   aloud but it's not understanding it and analysing it… it should not miss a single thing… make sure the main
   thing of our application works completely fine."*
3. *"When we upload anything we should be able to understand it by voice… explains completely the uploaded file…
   should not just read the contents… answer any questions related to the file… check each and everything…
   upgrade everything to production ready."*
4. **Complete redesign** (pasted brief, verbatim spirit):
   - "I am NOT satisfied with the current output… seriously rethink the entire application and elevate it to an
     exceptional level."
   - Do a complete project audit, then redesign every screen (mobile and desktop, interactions, transitions).
   - The result must be "genuinely unique, premium, visually stunning… not another ordinary AI-generated
     dashboard or generic template".
   - Make every feature actually work. Ask "Would a hackathon judge be surprised and impressed?"
   - Then quality control: run the app, test workflows, buttons, responsive layouts, visual review screen by
     screen, and animations; iterate if it looks generic.
5. **Voice reliability:**
   - Fix `/api/transcribe` returning 502 when OpenAI is resting, by exposing live ASR availability.
   - Add Gemini audio transcription as a fallback.
   - Log provider errors.
   - **Never discard the spoken question:** run browser `SpeechRecognition` in parallel as a backup.
   - Don't speak long error excuses: show short status messages, and focus the text box when voice can't work.
   - Don't lock `s.ai_down` for a whole session.
   - Show an indicator of which voice engine is active, with switch and retry.
   - Add tests.
6. **Q&A reliability and roles:**
   - Simple questions must not return "does not mention" or "couldn't confirm".
   - Pad retrieval for short documents, and expand synonyms.
   - Normalise word-numbers and digits in verification, and allow paraphrase in `VERIFY_SYSTEM`.
   - Use a strict retry and then a grounded fallback, and log not-found and unverified answers.
   - Pass `role` into `answer_question()`.
   - Add roles for insurance and for terms of service / other agreements.
   - Role must re-rate AI flags too and visibly change the briefing.
   - Add tests.
7. **Precision:**
   - *"Tell me on which day the report is done. Only the date."* must answer only the date, not dump Sections 1–2.
   - Split unpunctuated metadata and title-page text into lines and fields.
   - Ignore PDF metadata.
   - Respect "only the date", "in one sentence", "yes or no" and "just the amount".
   - Explain documents in plain natural language without boilerplate.
   - Don't fall to basic mode on a transient 429; retry with 2–4 s backoff.
   - Reduce AI calls during analyze.
   - Add tests.
8. **End-to-end upgrade** (the last request before this handover). It repeated all of the above as one list:
   - Fewer AI calls, and failover across all five providers for chat, vision/OCR and ASR.
   - Exact, concise answers in the user's language.
   - Natural explanations, with the walkthrough summarising rather than echoing.
   - Roles everywhere.
   - Voice backup and a TTS browser fallback in `en-IN`, `ta-IN` and `hi-IN`.
   - Calm status indicators for the AI provider, voice mode and role.
   - Run all tests.
9. **This handover:** create `CLAUDE_CODE_HANDOVER.md` and `CLAUDE_CODE_CONTINUATION_PROMPT.md`.

### 2.3 Design expectations
- **Unique, premium, visually stunning, not generic.** No "AI dashboard" look: no SaaS card grids, no generic
  gradients, no default fonts.
- Every screen designed for **mobile and desktop**, with considered interactions and transitions. Respect reduced motion.
- An **"impressive moment"** that surprises judges. My answer in the redesign: the original document sits beside
  the player and **lights up the clause being spoken**, with rubber-stamp risk marks on it.
- The user has **not commented on the redesign** since it shipped. Their later requests were all about behaviour,
  so treat the current look as accepted but open to polish.

### 2.4 Things the user rejected or disliked
- The **pre-redesign UI** ("NOT satisfied… elevate it to an exceptional level").
- **Reading the document aloud instead of explaining it** ("just reads it loud but it's not understanding it").
- **Dumping whole sections** for a specific question; reading out **PDF metadata and cover pages**.
- **Falling back to basic mode** on a single transient rate limit.
- **Losing a spoken question** when server transcription fails; **spoken error excuses**.
- Answers of **"does not mention that" / "couldn't confirm an answer"** when the document plainly has the answer.

### 2.5 Earlier scope decisions (from my memory notes of the first session; reconstructed)
- **Original 48-hour scope:** PDF upload, English only, no accounts, no reminders, temporary document sessions.
  This was **later expanded by the user's own requests:** Tamil, Hindi, reminders, photos and more are now built.
- **Original model choices:** OpenAI for extraction, risk detection and Q&A; Whisper for speech-to-text; keys
  only from environment variables.

---

## 3. Development history (what was done, in order, and why)

From `git log` (all times IST):

| Commit | When | What |
|---|---|---|
| `6b98bbc` | 29 Nov 08:31 | First build: voice-first agreement explainer (Starlette backend, vanilla JS PWA) |
| `8b22b1c` | 29 Nov 14:52 | Two-column desktop layout, clarifying choices for ambiguous questions |
| `2ca4581` | 29 Nov 14:53 | Pitch deck PDF, README |
| `61c7019` | 29 Nov 15:26 | Auto-playing briefing player, AI fallback, section splitting for any document |
| `27f5e71` | 29 Nov 15:58 | Tamil and Hindi: UI, briefing with per-script voices, code-mixed questions |
| `60137cf` | 29 Nov 16:04 | G13: record a spoken agreement with consent; "what was promised" |
| `6d6965f` | 29 Nov 16:06 | README traceability table, deck and demo script |
| `1a43db0` | 29 Nov 19:30 | OCR: auto-find Tesseract on Windows/macOS, OpenAI vision fallback, Tamil/Hindi script detection; OCR tests skip with install steps |
| `4f97081` | 29 Nov 20:13 | No-key reasoning engine (`understand.py`), whole-document AI answers with checked arithmetic, every-clause walkthrough, free AI providers with failover |
| `7174b91` | 29 Nov 23:09 | Explain any document (genre detection, explainer), connect AI in-app, production hardening (CSP, rate limits, Docker) |
| `f418e74` | 30 Nov 10:33 | **Redesign**: the paper, the stamp-ink player, the seal mic |
| `95cfedb` | 30 Nov 11:03 | Voice questions survive ASR failures (Gemini audio, browser backup, live capabilities); AI answers recover |
| `f8e6b85` | 30 Nov 11:40 | Simple questions get grounded answers; roles shape risks, briefing and answers |
| `e428eb7` | 30 Nov 12:05 | Exact answers ("only the date"); explanations without PDF noise; rate-limit handling |
| `298b0d4` | 30 Nov 13:30 | End-to-end hardening: failover retry, fewer calls, focused answers, summarising walkthrough, status line |

### 3.1 Key decisions and why
- **Stack: one Python service and a dependency-free PWA**, instead of the blueprint's Next.js + Supabase + LiveKit.
  - It runs anywhere without accounts, which matters for a judge running the repo.
  - A Supabase migration file exists (`supabase/migrations/001_init.sql`) but is **not used**.
- **No AI SDKs:** every provider is reached through an OpenAI-compatible HTTP API using the standard library
  `urllib`. Gemini speech-to-text uses Gemini's native `generateContent` API with the audio sent inline.
- **Basic mode is a first-class product, not an error state.** With no key, `understand.py` answers common
  question types by reasoning over extracted facts (amounts, periods, due days, dates, parties) and quoting cited
  sentences. This guarantees "starts without any secret keys" and a working demo.
- **Grounding over fluency.** Before anything is spoken, an AI answer must pass several checks:
  - Every cited clause must exist.
  - Every number must come from the cited clauses, the question, or a sum recomputed in Python.
  - A model pass verifies each claim (or a close restatement is accepted without one, for the briefing only).
  - If all of that fails, the document's own cited sentences answer instead.
- **Genre detection** (`analysis/genre.py`) separates agreements from reports, plans and letters by structure.
  - This came after a loose check classified the blueprint PDF itself as a rental agreement.
  - Non-agreements get no contract risk flags, use "Section" labels, and get a different briefing.
- **The redesign concept: "an interpreter's desk with Indian stamp paper"** (see §6).
- **Rate limits:** per-minute limits are told apart from a used-up quota.
  - `Failover` waits and retries only when no other service is free.
  - A rate limit never marks the session's AI as down.

### 3.2 What failed or was rejected along the way
- A loose agreement detector, which misclassified reports. Replaced by `genre.py`.
- Tests broke when rate limiting was added. Fixed with `tests/conftest.py` environment settings.
- Playwright string evaluation was blocked by the strict CSP. The e2e suite uses `bypass_csp=True`, and CSP was
  separately verified with enforcement on: no violations.
- **Bugs found during this session's audits** (all fixed, with tests):
  - `\brisk\b` never matched "risks".
  - The report walkthrough's AI pass raised a swallowed `NameError`, so it never ran.
  - An ASR failure set `state.aiDown`, which disabled AI answers too.
  - Server speech was turned off permanently after one error.
  - An audio clip that failed to play skipped its sentence silently.
- **Number check:** a stricter check briefly rejected a claim taking "6 months" from a neighbouring clause.
  Counted periods may now come from anywhere in the document; amounts must be in the cited clauses.
- **Answer length caps:** caps that were too tight broke the summary test. Overview is now capped at 7 lines,
  money at 6, others at 3–5.

---

## 4. Current technical state

### 4.1 Stack
- **Backend:** Python 3.11+ (built and tested on 3.13), Starlette and Uvicorn, Pydantic v2.
- **Reading documents:**
  - PDFs: `pdfplumber` (text and tables), `pypdfium2` (rendering).
  - OCR: Tesseract via `pytesseract`.
  - Photos: Pillow and numpy (crop, deskew).
  - Links: BeautifulSoup and lxml.
  - Encrypted saves: `cryptography` (Fernet).
- **Frontend:** vanilla JS (no build step, no npm): `index.html`, `styles.css`, `app.js`, `voice.js`, `i18n.js`,
  `timeline.js`, `sw.js` (service worker), `manifest.webmanifest`. It is served by the backend at `/` and `/static`.
- **Speech in the browser:** Web Speech API (`SpeechRecognition`, `speechSynthesis`), `MediaRecorder`, and
  Web Audio for voice-activity detection.
- **AI providers** (all optional, tried in `PROVIDER_ORDER`, default `openai,gemini,groq,openrouter,ollama`):

  | Service | Configure with | Chat | Vision / OCR | Speech-to-text | Speech out |
  |---|---|---|---|---|---|
  | OpenAI | `OPENAI_API_KEY` | yes | yes | Whisper | yes (`tts-1`, voice `alloy`) |
  | Gemini | `GEMINI_API_KEY` | yes (OpenAI-compatible endpoint) | yes | yes, by listening to inline audio (native API; `GEMINI_AUDIO=1` by default) | no |
  | Groq | `GROQ_API_KEY` | yes | no | Whisper (`whisper-large-v3-turbo`) | no |
  | OpenRouter | `OPENROUTER_API_KEY` + `OPENROUTER_MODEL` | yes | with `OPENROUTER_VISION=1` | no | no |
  | Ollama (local) | `OLLAMA_MODEL` | yes | with `OLLAMA_VISION=1` | no | no |

  - **Default models:**
    - OpenAI: `gpt-4.1` and `gpt-4.1-mini`.
    - Gemini: `gemini-2.5-flash`, then `gemini-3.5-flash`, then `gemini-flash-latest` (fallback list).
    - Groq: `openai/gpt-oss-120b`, then `llama-3.3-70b-versatile`.
  - Each service tries its model list in order when a model name is rejected.
- **Testing:** pytest, Starlette TestClient (httpx), reportlab (generates PDFs), Playwright Chromium (e2e).
- **Deployment configuration:**
  - `Dockerfile`: non-root, health check, Tesseract with eng/tam/hin data, `ALLOW_KEY_SETUP=0`, one worker.
  - `render.yaml`: Render blueprint, free plan, optional `GEMINI_API_KEY`, `GROQ_API_KEY` and `OPENAI_API_KEY`.
  - **Nothing has been deployed.**
- **Database:** none (sessions live in memory). The Supabase SQL file is an unused plan.
- **Accounts and authentication:** none, by design.

### 4.2 Folder structure (131 tracked files before this handover)
```
saysure/
├─ README.md               full product + setup docs (some lines stale; see §7)
├─ .env.example            every setting, documented; copy to .env (git-ignored)
├─ Dockerfile, .dockerignore, render.yaml, LICENSE
├─ supabase/migrations/001_init.sql   unused plan (Postgres + pgvector)
├─ docs/
│  ├─ SaySure-pitch-deck.pdf          10 slides (source docs/deck/deck.html + screenshots)
│  ├─ deck/                           deck.html, m-*.png phone shots, d-loan.png desktop shot
│  ├─ demo-script.md                  3-minute YouTube script (written before the redesign; re-check it)
│  └─ pitch-deck.md
├─ frontend/
│  ├─ index.html   screens: #screen-upload, #screen-reading, #screen-main; 7 <dialog>s (clause, help, ai, record, compare, share, save)
│  ├─ styles.css   the "stamp paper" design system (~600 lines)
│  ├─ app.js       UI logic (~1180 lines): rendering, player, paper pane, roles, suggestions, demo, dialogs, status line
│  ├─ voice.js     mic, VAD, server ASR + parallel browser backup, read-back, TTS server/browser, voice-engine switch (~540)
│  ├─ i18n.js      UI strings in Tamil and Hindi, script runs for mixed-language speech
│  ├─ timeline.js, sw.js, manifest.webmanifest, icon.svg
│  └─ samples/     rental_agreement.pdf, rental_agreement_v2.pdf, internship_offer.pdf, business_loan.pdf
└─ backend/
   ├─ requirements.txt, requirements-dev.txt, pytest.ini
   ├─ scripts/eval_extraction.py      flag/extraction evaluation against gold labels (F1 1.00 on 3 samples)
   ├─ app/
   │  ├─ main.py          routes, analyze/ask/transcribe/tts, ai_ready/mark_ai_down, with_rate_retry, capabilities()
   │  ├─ config.py, sessions.py (in-memory, TTL), storage.py (encrypted saves), security.py (CSP, rate limits, request IDs)
   │  ├─ setup_ai.py      in-app "Connect a free AI" (local machine only; writes .env)
   │  ├─ features.py      quiz, calendar .ics, compare versions, save/open/delete
   │  ├─ verbal.py        recorded conversations (G13)
   │  ├─ i18n.py          server-side Tamil/Hindi: templates, headings, risk reasons, role names
   │  ├─ ingest/          extract.py (pdfplumber, tables, header/footer removal), ocr.py, photo.py, segment.py
   │  │                   (clauses, join_lines), sources.py (text/url), pipeline.py
   │  ├─ analysis/        genre.py (agreement or not), classify.py (type), rules.py (risk rules + topic_keys),
   │  │                   extract.py (AI extraction), assess.py (merge rule + AI flags), personalise.py (roles),
   │  │                   timeline.py (obligations), compare.py, ask_questions.py, context.py
   │  ├─ qa/              answer.py (AI answers), verify.py (claim checks, number normalisation),
   │  │                   retrieve.py (BM25 + padding), basic.py (no-AI answers, split_sentences),
   │  │                   understand.py (no-AI reasoning engine, ~1100 lines), explain.py (non-agreement explainer),
   │  │                   briefing.py, walkthrough.py, quiz.py, prompts.py, noise.py (PDF metadata/boilerplate)
   │  ├─ llm/             __init__.py (build_providers, Failover, rate retry), openai_provider.py (OpenAICompatible,
   │  │                   429 classification, Gemini audio), base.py, schema.py
   │  ├─ voice/           normalize.py (mishearing fixes, code-mix), numbers.py (read-back), commands.py
   │  ├─ privacy/         pii.py (mask Aadhaar/PAN/phone/email/IFSC/accounts), speech.py
   │  └─ models/schemas.py
   └─ tests/             24 test_*.py files + conftest.py + e2e/run_e2e.py (Playwright) + e2e/stub_server.py + stub_provider.py
                         fixtures: rental_agreement(.pdf, _v2, _scanned), internship_offer, business_loan,
                         unnumbered_report, make_samples.py (regenerates them)
```

### 4.3 API (all served by `backend/app/main.py`)
- `GET /api/health` returns status, OCR engine, providers and live `capabilities`:
  - `asr`, `tts`, `vision`, `chat`
  - `chat_engine`, `chat_retry_s`, `asr_engine`, `asr_retry_s`
- `POST /api/documents` uploads a document (`file`, `text` or `url`) and creates a session.
- `POST /api/verbal` handles a recorded conversation (`consent=all` plus `audio` or timed `utterances`).
- `POST /api/sessions/{sid}/analyze` returns the briefing, risks, obligations and capabilities.
- `POST /api/sessions/{sid}/ask` returns an answer or a navigation result. Its `mode` field is `ai` or `basic`.
- `POST /api/sessions/{sid}/role` and `/language` set the role or the language.
- `POST /api/sessions/{sid}/walkthrough` returns "Every clause / Every section".
- `GET/POST /api/settings/ai` reads or sets the in-app key.
- Other session features:
  - `quiz`, `quiz/answer`
  - `calendar.ics`
  - `compare`
  - `save`, `/api/saved/{id}/open`, `/delete`
  - `log`
  - `DELETE /api/sessions/{sid}`
- `POST /api/transcribe` returns 503 with `fallback: "browser"` when no speech-to-text service is free.
- `POST /api/tts` returns 503 with `fallback: "browser"` on failure.
- `POST /api/readback` normalises a transcript and builds the read-back.

### 4.4 Configuration
See `.env.example`, which documents every setting.
- **App settings:** `MAX_UPLOAD_MB` (20), `SESSION_TTL_MINUTES` (120), `RATE_LIMIT_PER_MIN` (240),
  `RATE_LIMIT_HEAVY_PER_MIN` (40), `ALLOW_KEY_SETUP`, `TRUST_PROXY`, `LOG_LEVEL`, `SAVED_DIR`.
- **OCR:** `OCR_ENGINE` (`auto`, `tesseract`, `openai` or `off`), `OCR_LANGUAGES`, `TESSERACT_CMD`.
- **Retry tuning lives in code, not environment variables:**
  - `app/llm/__init__.py`: `RATE_RETRY_DELAYS=(2.0, 4.0)`, `RATE_MAX_WAIT_S=6.0`, and the `REST` table
    (quota 600 s, rate 10 s or the service's own `Retry-After`, auth 24 h, model 1 h, server/network 60 s).
  - `app/main.py`: `AI_RETRY_S=45` for single-provider sessions.
- **Port:** 8000 by convention. The e2e suite starts its own servers on 8765 (no key) and 8766 (scripted AI provider).

### 4.5 How an analysis and an answer flow (as built)
- **Upload** goes through these steps in order:
  1. `pipeline.ingest`: text per page, with OCR if needed.
  2. `segment` builds the clauses. Short unpunctuated lines keep their line breaks (`join_lines`).
  3. `genre.detect` decides agreement or not.
  4. `classify`, keyword-based only.
  5. `rules` produce the risk flags.
- **Analyze, with AI:**
  - For agreements: an extraction call (`agreement_extraction`), then a briefing call (`briefing`).
  - For reports: only the briefing call.
  - The briefing's claims are checked. Close restatements are accepted without a call; otherwise one small-model
    `claim_verification` call is made.
  - On any `ProviderError` the analysis falls back to basic mode. A rate limit is waited out first.
- **Analyze, without AI:** `basic_briefing` builds the briefing from the facts plus `glance()`. For
  non-agreements, `basic_document_overview` is used, driven by `explain.py`.
- **Ask, with AI** (`answer_question`):
  1. The whole document goes in as context (up to 90k characters), with "most relevant" headers from
     `index.relevant`.
  2. Two notes are added to the prompt: the role (who the user is, and their risks rated for them) and the
     format the user asked for ("only the date").
  3. The answer is a set of claims, which go through verification.
  4. If every claim is rejected, the model gets one strict retry, then `_grounded_fallback` answers from the
     document's own sentences.
  5. A model "not found" on a clearly understood question is rescued the same way.
- **Ask, without AI:** `basic_answer`, in order:
  1. `understand.focused` (one fact: date, author, or any question with "only/just/in one sentence/yes or no").
  2. The intents (`INTENTS` in `understand.py`).
  3. Scored sentences, skipping PDF metadata unless the question is about the file.
  4. Answers are capped per intent (`MAX_LINES` in `basic.py`).
- **Voice question:**
  1. `MediaRecorder` records, while browser `SpeechRecognition` runs in parallel as a silent backup.
  2. `/api/transcribe` is called. On success the read-back follows.
  3. On 502, 503 or a network error, the backup transcript is used. If there is no backup either, a short
     status message appears and the text box gets focus.
  4. The voice indicator shows the engine.

### 4.6 Tests (verified on Linux, 30 Nov 13:30 IST)
- `pytest`: **326 passed**. Tesseract was installed here; without it 3 OCR tests **skip** with install instructions.
  Tests that need Tesseract are marked `requires_tesseract`.
- `python -m tests.e2e.run_e2e`: **99/99 browser checks**.
  - **A** (37): basic mode at phone size.
  - **B** (26): AI screens with the scripted provider.
  - **C** (1): desktop layout.
  - **D** (35): features (roles, quiz, compare, share, save, record, Tamil and Hindi…).
  - Screenshots go to `/tmp/saysure-shots` (change the path in `run_e2e.py` on Windows if needed).
- **AI behaviour is tested only against fakes:**
  - `tests/stub_provider.py` (`ScriptedProvider`).
  - Local fake HTTP servers in `test_providers.py`, `test_asr_failover.py`, `test_precision_and_rate_limits.py`
    and `test_system_flows.py`.
- **Test setup:**
  - `tests/conftest.py` raises the app's rate limits and replaces `app.llm._sleep`, so backoff never really sleeps.
  - It patches by hand, **not with `monkeypatch`**, because using `monkeypatch` there broke `test_ocr.py` teardown.

### 4.7 Repository facts
- Local git repo, branch `master`. **No remote. Never pushed.** The user must create a public GitHub repo and push.
- `.gitignore` excludes `.env`, virtual environments and caches. A scan before every zip found no `.env`,
  `node_modules` or `__pycache__` files.
- Commit messages end with these attribution lines (the user has not objected; keep them or follow the user's
  own rule if they set one):
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01YcAHvPfQpK8FgRMS61SK8C
  ```

### 4.8 Changes made while writing this handover
- `docs/` deck synced with the latest PDF and screenshots (the repo copy was outdated).
- Added `CLAUDE_CODE_HANDOVER.md`, `CLAUDE_CODE_CONTINUATION_PROMPT.md`, and a short `CLAUDE.md`
  (standing rules; Claude Code reads it automatically).
- Committed as one commit after `298b0d4`.

---

## 5. Feature status

**Status key**
- ✅ **Verified:** automated tests and/or my own screenshot review.
- 🟡 **Implemented, not verified live:** tested only against fakes, or never run on a real device or service.
- 🟠 **Partial.**
- ❌ **Not implemented.**
- 🔴 **Broken or needs investigation.**

| Feature | Status | Notes / what remains |
|---|---|---|
| Upload PDF, photo, pasted text, link; one-tap samples | ✅ | Photo crop/deskew; link fetch is SSRF-safe |
| OCR for scans (Tesseract auto-find; Tamil/Hindi script detection) | ✅ here / 🟡 on the user's Windows | Needs Tesseract installed there (`winget install UB-Mannheim.TesseractOCR`) |
| OCR through vision AI (OpenAI, Gemini; opt-in OpenRouter/Ollama) | 🟡 | Never called live |
| Clause segmentation, cross-references, headings for unnumbered documents | ✅ | Lettered sub-clauses (a), (b) stay inside their parent |
| Agreement vs report/plan/letter detection | ✅ | A project report may be labelled "Research paper"; acceptable |
| Rule-based risk flags (red/amber/green), top 5 | ✅ | |
| AI extraction (strict JSON schema) and merged flags | 🟡 | Fakes only |
| Spoken briefing that auto-plays (player, transcript, slower, replay) | ✅ | |
| "In short" glance line; "For you" role line | ✅ | |
| No-AI understanding engine (money, periods, dates, leaving early, can/must, what-if, risks, restrictions, define, overview, explain clause) | ✅ | Can't rephrase freely; "yes or no" quotes the best line instead of saying yes or no |
| Exact short answers ("Only the date", "just the amount", "in one sentence") | ✅ basic / 🟡 AI | AI path verified with fakes only |
| PDF metadata and cover-page noise ignored in answers and briefings | ✅ | Pattern-based (`qa/noise.py`); new metadata wordings may slip through |
| AI answers: whole-document context, citations, arithmetic checked, verification, strict retry, grounded fallback | 🟡 | Logic tested with fakes; real model quality unknown |
| Number verification by value (two = 2, 1.5 lakh = 1,50,000, 1 year = 12 months) | ✅ | |
| Explain any document (what it is, main point, section key points, tables, numbers, next steps) | ✅ basic / 🟡 AI | |
| "Every clause / Every section" walkthrough (key 1–2 sentences per clause; AI plain-words pass) | ✅ basic / 🟡 AI | The AI pass for reports was silently broken until 298b0d4 |
| Roles (tenant/owner, student/employee, borrower/guarantor, policyholder/nominee, person signing/business); re-rate rule and AI flags; role note in AI prompts | ✅ | No roles for reports (by design) |
| Tamil and Hindi (UI, briefing, answers, risk reasons, quiz, read-back; code-mixed speech) | ✅ automated / 🟡 quality | **Needs a native speaker's review**; Kannada not added |
| Voice in: server ASR (Whisper/Gemini) + parallel browser backup + read-back of numbers + yes/no by voice | ✅ with fakes / 🟡 on real devices | Untested on real phones; Android may not allow the backup and the recorder at once (the fallback still covers that) |
| Voice out: OpenAI TTS → browser `speechSynthesis` per script (en-IN/ta-IN/hi-IN) | ✅ browser path / 🟡 server path | `/api/tts` ignores the `language` field (OpenAI detects it); Tamil/Hindi voices depend on the device |
| Voice commands (skip to, read clause slowly, next, back, repeat, stop) | ✅ | |
| Failover across 5 services; rate-limit retry inside Failover; rate limit never sets `ai_down`; session AI recovers | ✅ with fakes | Real 429 formats from Gemini/Groq/OpenAI were reproduced from documentation, not observed |
| Status line (AI engine, voice engine with switch/retry, role) | ✅ | |
| In-app "Connect a free AI" (writes `.env`, local only) | ✅ with fakes | Key test call never run live |
| Quiz, calendar reminders (.ics), compare versions, WhatsApp share with consent, encrypted save (7 days), help card (NALSA 15100, Tele-Law 14454, consumer helpline 1915), questions to ask | ✅ | |
| Record a spoken agreement with consent; "what was promised" with timestamps | ✅ with fakes | No speaker separation; without a key relies on browser live captions |
| Production hardening (CSP, headers, rate limits, request IDs, upload limit, PII masking, session TTL) | ✅ | In-memory state, so one instance only |
| Docker image / Render blueprint | 🟡 | Never built or deployed in this environment |
| Public GitHub repo | ❌ | Must be created and pushed by the user (or Claude Code with the user's credentials) |
| YouTube demo (≤3 min) | ❌ | Script exists (`docs/demo-script.md`) but predates the redesign; update it |
| Live link | ❌ | Optional; Render blueprint ready |
| Pitch deck PDF | ✅ | `docs/SaySure-pitch-deck.pdf`; one phone shot on the "One flow" slide has an empty top half |
| Streaming answers (first audio in about 1.5 s, the blueprint target) | ❌ | Answers arrive whole; AI mode takes a few seconds |
| Browser extension, B2B plan (blueprint V3) | ❌ | Out of scope; mentioned in the deck |
| Evaluation of faithfulness, number accuracy, WER, latency, user study | ❌ | Needs live keys and real users |

---

## 6. UI/UX status

### 6.1 Screens
1. **Upload** (`#screen-upload`):
   - Header: brand seal, language select, "Get help", "End session".
   - Hero "Hear what you're signing." with a **live demo** that cycles three examples of a legal line turned into
     plain words, pausing on hover or focus.
   - A drop "seal" for files; alternate inputs (photo, paste text, link, record a conversation); three samples
     with stamps; an OCR note; the "Connect a free AI" card; fine print and disclaimer.
2. **Reading** (`#screen-reading`): a sheet with ruled lines filling in, and real progress steps (pages read,
   clauses or sections found, risks checked).
3. **Main** (`#screen-main`), laid out as a desk:
   - **The paper** (`section#paper`): the original in Courier Prime with rubber-stamp severity marks and
     "Explain this" on every clause. The **clause being spoken lights up**; cited clauses flash when answered.
   - **Doc column:** doc header (title, mode badge, file info), tools (See the paper, Compare, Share, Save),
     role picker, notice, **the player**, quiz, tabs (Transcript, Risks, What you owe, Clauses/Sections), and
     collapsible read info.
   - **Conversation** (`aside.conversation`): suggested questions by document type (hidden after the first
     question), the log of questions and answers, and the dock with the text input, the **seal mic** ("TAP · TO ·
     ASK" ring), status and the **status line**.
4. **Dialogs:** clause, help, AI connect, record, compare, share, save.

### 6.2 Layout by width
- **Below 1280px:** the paper is a fixed overlay opened by "See the paper".
- **1024px and up:** desk grid of the main column and a 23.5rem conversation column (sticky).
- **1280px and up:** three columns (paper, doc column, conversation).
- **640px and below:** mobile tweaks.
- Reduced motion is respected. Tested at 390, 820 and 1024–1440px.

### 6.3 The design system: "an interpreter's desk with Indian stamp paper" (fact, from `styles.css`)
- **Colours:**
  - desk `#E4E6DD`, sheet `#FBFAF4`, ink `#1D1B2C`
  - **violet stamp ink `#3A2D8C`** (the brand), red `#B5301B`, saffron `#9A6300`, green `#276B4D`
  - highlight marker `#F4D88A`
- **Fonts:** Mukta / Mukta Malar for the UI (covers Latin, Devanagari and Tamil); Courier Prime for document text
  and small labels. Both load from Google Fonts (allowed by the CSP); offline, they fall back to system fonts.
- **Motifs:**
  - A guilloché pattern (SVG data URI), like stamp paper.
  - The player has **perforated edges** (CSS mask), like a stamp.
  - Severity shown as tilted **rubber stamps**.
  - The mic as a **seal** with ring text.
  - Highlighted amounts.
- **Motion:** the clause light-up and flash on the paper, the hero demo cycle, the mic level pulse, and a
  "nudge" shake on the text box when voice can't be used. Nothing else animates on its own.

### 6.4 What is good
- It does not look like a generic AI dashboard. The stamp-paper concept ties the visuals to the subject
  (Indian agreements).
- The surprise moment is real and works: the clause lights up on the paper while it is spoken.
- It is calm and readable: large player text, clear citations, honest status.

### 6.5 What is weak, unfinished or worth improving
- **No feedback yet from the user on the redesign.** Ask for, or watch for, reactions; don't assume it is final.
- **Phone, after asking:** the answer can end up **below the fold** (seen in an e2e screenshot after "only the
  date"). Consider scrolling the conversation into view, or a compact answer toast near the player, on phones.
- The player still shows earlier segments' text styling at the same weight; there is no stronger visual for
  "now answering" versus "briefing".
- Doc tools on phones scroll sideways (by design); a judge may not notice "Share" or "Save".
- The deck's "One flow" slide has one phone screenshot with an empty top half. Other deck screenshots are from
  e2e runs; a fresh, curated set would look better.
- Fonts depend on Google Fonts. For an offline demo, self-host them: put the font files in `frontend/` and
  reference them from `styles.css`. The CSP already allows `font-src 'self'`.

### 6.6 The user's design expectations (keep these)
- Unique, premium, impressive, not generic; considered on mobile and desktop.
- Interactions and transitions that show what changed (as with the clause light-up).
- From my own design rules, which the user accepted by not objecting: no all-caps eyebrow labels everywhere, no
  card-grid SaaS look, no gradient washes, one memorable element (the paper light-up) with everything else quiet.

---

## 7. Bugs, issues and gaps (unresolved; none hidden)

1. **No AI service has ever been called live.** The build environment had no keys and no network. Every AI path is
   verified only against fakes:
   - Gemini audio transcription: request shape and accepted audio formats (webm/opus from Chrome) are unconfirmed.
   - Real 429 bodies and headers from each provider.
   - Model names (`gemini-3.5-flash` and `gpt-oss-120b` may not exist; fallback lists exist).
   - Gemini's `json_schema` support through its OpenAI-compatible endpoint (falls back to `json_object`).
   - TTS audio playback.

   **This is the biggest risk for the demo.**
2. **Not pushed to GitHub, not deployed, demo video not recorded.** These are submission blockers (see §8).
3. **README has stale lines.**
   - Production table "Errors" row still says "every error is spoken and shown". The behaviour now: problems are
     shown, not spoken, except a blocked microphone.
   - "Turn on AI mode" tells people to set `OPENAI_API_KEY`. Recommend Gemini or Groq, which are free.
   - The "How it works" diagram mentions only OpenAI.
   - The `/api/tts` row says "AI mode"; it is OpenAI only.
4. **`docs/demo-script.md` predates the redesign.**
   - Check its steps against the current UI: where "Record a conversation" is, and the clause counts.
   - Add the wow moments: the paper lighting up, the status line, and "Only the date".
5. **Translations** (Tamil and Hindi) are machine-quality and unreviewed. Kannada, named in the blueprint, is missing.
6. **Browser speech recognition** sends audio to Google (Chrome) or Microsoft (Edge). Not mentioned in the
   privacy copy yet.
7. **Android:** running `SpeechRecognition` and `MediaRecorder` together is untested. They may fight over the mic;
   the code falls back, but the experience is unknown.
8. **`/api/tts`** ignores the `language` sent by the client. Fine for OpenAI, which detects language, but undocumented.
9. **No-AI "yes or no"** quotes the best line instead of answering yes or no (deliberate: it won't guess).
10. **Answers are not streamed;** AI answers take a few seconds before audio starts.
11. **Sessions and rate limits are in memory:** one process only. Render's free tier sleeps, so the first visit is slow.
12. **Accuracy figures** (F1 1.00) come from three sample PDFs written for testing, not real agreements.
13. **Tech debt:**
    - `understand.py` is about 1100 lines of regex-heavy logic.
    - `app.js` is about 1180 lines in one file.
    - Two retry layers exist (`Failover` and `main.with_rate_retry`); the second skips errors marked `retried`
    and only matters for non-Failover providers (tests).
    - `features.py` (quiz) calls the provider without `with_rate_retry` (`Failover` still retries inside).
14. **Noise filtering is pattern-based** (`qa/noise.py`). Unusual metadata or certificate wording can still leak
    into briefings.
15. **The e2e suite uses `bypass_csp=True`** (needed for Playwright evaluation). CSP was checked separately with
    enforcement on; re-check after any frontend change that adds scripts or styles.
16. **The Supabase migration and `SUPABASE_*` variables in `.env.example` are unused.**
17. **Windows-specific:**
    - The e2e screenshot folder `/tmp/saysure-shots` may need changing.
    - OCR tests need Tesseract (they skip otherwise).

---

## 8. Exact next steps (ordered for today's deadline, 11:59 pm IST)

**Inspect first (about 15 minutes)**
1. Unzip `saysure-with-git-history.zip`, open the project in Claude Code, and run `git log --oneline` (expect 16
   commits). Read `README.md`, this file, `backend/app/main.py`, `backend/app/llm/__init__.py` and `frontend/app.js`.
2. Run the setup and test commands in §0 on Windows. Expect 326 passed (3 may skip) and 99/99 browser checks.
   Fix anything environment-specific (paths, encodings, OPENBLAS) without changing behaviour.

**Preserve**
3. Do not rebuild or restyle from scratch. Keep the stamp-paper design, the grounding and verification pipeline,
   basic mode, the failover, and every passing test. Make every change incremental and tested.

**Verify with real AI (highest value; about 45 minutes)**
4. Ask the user for a **free Gemini key and/or Groq key**: they paste it into `.env`, or use the in-app **Connect a
   free AI**. Never print or commit keys. Then, in Chrome:
   - Tap each sample (rental, internship, loan).
   - Upload a real report PDF with a title page.
   - Ask simple, specific, "only the date" and what-if questions.
   - Ask by voice (Groq Whisper or Gemini audio) in English, Tamil and Hindi.
   - Switch roles.
   - Try "Every clause".
   - Fix any real-world failure: model names, JSON schema support, 429 parsing, audio format. Add a test for each.
5. Watch the server logs. Not-found and unverified answers and provider failures are all logged under `saysure`.

**Fix (about 30 minutes)**
6. Correct the stale README lines (§7.3) and update `docs/demo-script.md` to the current UI (§7.4).
7. Phone UX: make sure a new answer is visible after asking (scroll it into view, or show a compact answer near
   the player).
8. Optional quick wins:
   - Self-host the fonts for offline demos.
   - Mention browser speech privacy in the privacy copy.
   - Fix the deck's "One flow" screenshot.

**Ship (must happen today)**
9. Create a **public GitHub repo** and push. Before pushing, confirm `.env` is not tracked
   (`git ls-files | findstr .env` should show only `.env.example`) and that `git grep` finds no `sk-`, `AIza` or `gsk_`.
10. **Optional live link:** Render → New → Blueprint → this repo. Add `GEMINI_API_KEY`/`GROQ_API_KEY` in Render
    settings (never in the repo). Check `/api/health`, then do one full run on the live URL.
11. **Record the YouTube demo (≤3 minutes)** following the updated script. Show:
    - the briefing auto-playing with the paper lighting up
    - a spoken question with read-back
    - "Can I keep a pet?" giving "does not mention that"
    - "Only the date" on a report
    - Tamil
    - a role switch
    - a recorded conversation

    Mention that it starts without keys.
12. Update the README submission checklist and the deck (if numbers changed), regenerate the deck PDF if needed,
    and hand the user the final repo URL, video steps and deck.

**Test before claiming completion**
13. Run the full pytest suite with `OPENBLAS_NUM_THREADS=1` and `python -m tests.e2e.run_e2e` after every change set.
14. Review the UI by screenshot at 390px and 1440px for every screen you touch.

**After the deadline (only if time remains or the user asks)**
- Streaming answers; Kannada; speaker separation for recordings; a shared session store; splitting
  `understand.py` and `app.js` into modules; a native-speaker review of the translations.

---

## 9. Prompts and instructions from the conversation (for reference)

These are the user's own words, lightly trimmed; they define the bar.
- *"Follow the blueprint… OpenAI/Whisper… Wispr Flow must not be mandatory… API keys: Use environment variables.
  Never hardcode or commit API keys."*
- *"No fake or hardcoded agreement analysis… Never claim a feature works unless it has been verified."*
- *"It should be able to answer whatever question I ask… it's not understanding it and analysing it… make sure the
  main thing of our application works completely fine without any leftouts."*
- *"When we upload anything we should be able to understand it by the voice… explains completely the uploaded
  file… should not just read the contents… answer any questions related to the file… upgrade everything to
  production ready."*
- *"I am NOT satisfied with the current output… seriously rethink the entire application and elevate it to an
  exceptional level… genuinely unique, premium, visually stunning… not another ordinary AI-generated dashboard or
  generic template… IMPLEMENT, DON'T JUST SUGGEST… Do not ask me to approve every design decision… do not declare
  completion until you have implemented, tested, and reviewed the improvements."*
- *"Never discard the user's spoken question… Do not speak long error excuses aloud… keep status messages short
  and non-intrusive."*
- *"Answer the exact question concisely — never dump entire sections or raw PDF metadata… Strictly obey user
  constraints ('Only the date', 'in one sentence', 'yes or no', 'just the amount')."*
- *"Prevent unnecessary fallback to Basic mode on transient Gemini/OpenAI rate limits."*
- *"Upgrade the complete SaySure system end-to-end so that every core flow… works reliably together without
  breaking existing tests."*
- *"I am migrating this project… I do NOT want to lose any of the work, context, ideas, instructions, decisions,
  progress, or implementation details."*

---

## 10. Addendum: Claude Code session, 30 Nov 2026 (14:00–15:45 IST, on the user's Windows machine)

Everything below was run and checked on Windows 11, Python 3.14, Chromium via Playwright.

**Environment notes**
- The C: drive was full (0 MB). With the user's OK, `conda clean --all` freed ~2 GB. The virtualenv lives on
  `D:\saysure-work\venv` (not in the repo). Use it, or make a fresh one per the README.
- No AI key was ever present on this machine, so **AI mode is still verified only against fakes.**

**Fixed**
- e2e on Windows: the harness piped each server's stderr and never read it; Windows' small pipe buffer filled,
  the server blocked on a log write and `/api/health` hung (D21/D22 failed). Logs now go to a temp file.
  Screenshot dir defaults to the OS temp dir.
- Problems are no longer spoken (quiz, calendar and ask errors); only a blocked mic is said aloud.
- `/` and `/static/*` send `Cache-Control: no-cache` (a stale stylesheet was served after an edit).
- Genre: a cover that says "A Project Report" / "Research Paper" / "Minutes of the meeting" wins.
- `.gitattributes` marks PDFs and images binary (autocrlf was about to touch a PDF).

**Built**
- The player shows answers too (`data-mode="answer"`: deeper ink, question typed above, sentence ink-in,
  "Short briefing" returns to the briefing). A finished answer rests on its headline sentence.
- The paper: stamps float beside the text, narrower gutter, pulsing seal on the spoken clause, a margin map of
  stamped clauses (`#paper-rail`, tap to jump).
- Hero: highlighter draws across the legal phrase, then a rubber stamp presses onto the sheet.
- Phones: compact dock, answer scrolls into view above it, samples before the example on the upload screen.
- Fourth sample `frontend/samples/project_report.pdf` (fictional names; generator in `make_samples.py`).
- Browser-speech privacy note on the upload screen (Tamil/Hindi translated).
- `backend/scripts/deck_shots.py` retakes every deck screenshot and reprints the deck PDF.
- `docs/demo-script.md` rewritten to the current UI; README stale lines fixed.

**Still open (needs the user)**: live AI check with a Gemini/Groq key; create the public GitHub repo and push;
record the video; optional Render deploy. See README "Submission checklist".

### 10.1 Live AI verification (30 Nov 2026, 15:40–16:30 IST)
Keys supplied by the user: Gemini (works), OpenAI (out of quota), Groq (key rejected). Failover skipped the
broken two correctly. Real-world failures found and fixed, each with a test:
1. `gemini-2.5-flash` and `-lite` are closed to new keys ("model not available"): new default lists.
2. Gemini 503 "model is overloaded" on 3.8-flash / flash-latest, and 3.5-flash hanging until timeout: an overloaded,
   hanging or (Gemini-only, per-model) rate-limited model is set aside (`OpenAICompatible._busy`) and the next model
   answers; the whole service is no longer rested for it. Timeout default 90 s -> 45 s.
3. Gemini cites "Clause 6.2" instead of "6.2": every claim was dropped as "cited clause is not in the document"
   (8 of 12 briefing lines). `verify.clause_ref` maps model references; the prompts now ask for the bare id.
4. When all services fail, the reported error is the one that will clear (overloaded), not "Groq rejected the key".
5. Judgement questions ("is the rent increase fair? yes or no") were "not found": the prompt now says what the
   document says on the point (clause 3.3) and leaves the judgement to the user.
6. "According to clause 6.2, Four months..." casing; Tamil briefings had English AI risk reasons (now translated rule
   reasons or a translated "read this part carefully").
7. Tests read the developer's `.env`: conftest and the e2e servers now blank every AI key.
Voice: a synthetic spoken question recorded by Chromium (webm/opus) was transcribed exactly by Gemini; code-mixed
Hindi ("kiraya kitna hai") exact; Tamil needs a real speaker (the synthetic voice mispronounced it).
The user's real keys were first typed into `.env.example` (tracked); they were moved to `.env` (ignored) and the
example restored before any commit.

### 10.2 Repo and OCR (30 Nov 2026, 16:30 IST)
- Pushed to https://github.com/dharshinik07/SaySure (public), branch `main` (renamed from `master`).
- Vision OCR verified live with Gemini (photo and scanned PDF); health now names the vision service that is free.
- Still open: valid OpenAI/Groq keys, Tesseract on Windows, native Tamil/Hindi speech, Render deploy, demo video.

### 10.3 Live deploy, Groq, Tesseract (30 Nov 2026, 17:00–18:15 IST)
- Live: https://saysure.onrender.com (user deployed the Blueprint). Verified there: health, CSP/HSTS headers, Gemini
  briefing and answers, Tesseract scans (eng/tam/hin). Render did NOT auto-deploy later pushes: deploy by hand
  (Manual Deploy -> Deploy latest commit) and check `version` in `/api/health`.
- Groq "rejected key" was Cloudflare 1010 against Python's User-Agent: fixed (`USER_AGENT` in openai_provider.py).
- Tesseract installed at C:\Program Files\Tesseract-OCR (eng only); OCR reads in one pass, OSD only when needed.
- The local project folder was wiped while the user freed disk space (17:23); restored by cloning from GitHub.
  The local `.env` was lost with it: the user must recreate it (never commit it).

### 10.4 All three keys live (30 Nov 2026, 18:20-19:00 IST)
- OpenAI: "You have no credits remaining" (billing). Gemini free tier: ~20 requests/day on gemini-3.8-flash, 15/min on
  lite models. Groq free tier: 8,000 tokens/min per model (an answer sends ~4,000).
- Default order now Groq -> Gemini -> OpenAI; per-model limits on Gemini and Groq hand over to sibling models; a rate
  limit rests only that kind of request (`Failover._lane`), so Groq Whisper keeps listening when Groq chat is limited.
- Casing after "According to clause X," keeps only words the document capitalises mid-sentence.
- Render's free CPU: Tesseract ~30 s/page. Option for the owner: OCR_ENGINE=openai on Render uses the vision AI
  (Gemini, ~3 s/page) but sends the image unmasked (the app warns when it does).

### 10.5 OCR decision (30 Nov 2026, ~19:30 IST)
Owner asked me to decide between private Tesseract (~30 s/page on Render free) and Gemini vision (~3 s/page, unmasked).
Decision: private by default, plus a per-upload opt-in checkbox ("Read photos and scans faster with AI"), unticked every
time, never stored. Server: form field `ocr=ai` -> `ocr.read_with_consent` (ContextVar); `/api/health` ocr.ai_option.
Verified live locally: unticked = Tesseract with no note; ticked = Gemini plus a "You chose..." note in What we read.

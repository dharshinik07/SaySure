# SaySure: talk to your agreement

**Build for Bharat, Round 2. Theme: Everyday access for all. Team: Code Nest.**

Millions of people in India sign rental agreements, internship offers, loans and insurance papers
they can't really read: long, legal and in English. SaySure lets them **understand an agreement by
speaking and listening**. You get a spoken one-minute briefing, then you ask your own questions out
loud ("If I leave after four months, what do I pay?"). Every answer points to the exact clause and
page as proof. SaySure explains; it is not legal advice.

## How it looks

SaySure is designed like an interpreter's desk with an Indian stamp-paper agreement on it, not a dashboard.
On a laptop there are three panes: **the paper** (the original document in typewriter type, with rubber-stamp
"Serious" / "Check" marks on risky clauses), **the briefing player** in violet stamp-ink, and **the conversation**
with a seal-shaped mic. While SaySure speaks, the clause it is explaining lights up on the paper with a pulsing
seal in the margin; when it answers, the cited clause flashes. A **margin map** on the paper's edge marks every
stamped clause (tap a mark to jump there) and shows where the spoken line is. The violet player always shows what
SaySure is saying now: the briefing, or, in deeper ink with your question typed above it, **your answer**.
Every clause on the paper has **Explain this**. On a phone the paper opens as a sheet from **See the paper**. The
upload screen shows a live example: a highlighter draws across a legal line, a rubber stamp lands on it, and the
plain-words version appears.
Fonts: Mukta / Mukta Malar (Latin, Tamil, Devanagari), Noto Sans Kannada / Telugu / Malayalam and Courier Prime, from Google Fonts, with system fallbacks offline.

## The core voice flow (works end to end)

1. **Upload** a PDF or photo, or tap one of four built-in samples (PG rental, internship offer, shop loan, and a
   project report that is not an agreement). A reading screen shows real
   progress: pages read, clauses found (or sections, for documents without numbered clauses), and risks checked.
2. **SaySure starts talking by itself.** A "now speaking" player shows each sentence in large type with
   its clause chip ("Clause 3.1, p. 1") while it is spoken. Key amounts light up, and the written transcript
   highlights along. Controls: play/pause, previous/next sentence and **Slower**. Tap any sentence to replay from it.
3. **Ask out loud.** Tap the mic. Numbers, amounts and dates are **read back first** ("I heard four months.
   Is that right?"). Answer by saying "yes"/"no" (also "haan", "aama", "illa", "nahi") or tap.
4. The answer is spoken sentence by sentence on the player and in the conversation, with clause chips that open
   the exact text. On a phone the answer card scrolls into view above the mic.
   If the document doesn't cover it: "This agreement does not mention that." Ambiguous questions get tappable
   choices (AI mode). Serious clauses get a "consider speaking to a lawyer" prompt.
5. Say "skip to payment terms", "read clause 6.3 slowly", "next clause", "go back", "repeat that" or "stop".
   Tapping the mic while SaySure is talking interrupts it.
6. **End session** deletes the document.

**More than the core flow** (all from the blueprint, all working in the app):
- **Six languages: English, Tamil, Hindi, Kannada, Telugu, Malayalam** (header language switch, remembered on this
  device). The interface, briefing, answers, risk reasons, questions to ask, quiz and read-back switch language; quotes
  from an English document stay exact.
- **Speech in the chosen language, never English by mistake.** The device's own voice speaks when it really has that
  language (Edge, Android, Safari often do); otherwise SaySure's online voice (Gemini speech) speaks it. If neither can,
  the sentence stays on screen with a message saying there is no voice for that language: an English voice never reads
  Tamil or Kannada. Switching language silences the old one at once and resumes in the new one. Spoken audio is cached,
  so replays cost nothing.
- **Risks in plain order:** a count first ("2 serious · 6 to check"), each risk with its clause, AI-only findings marked
  "AI found this: check the clause", and a closing list of questions to ask the other party, each citing its clause.
  Risk reasons the AI wrote are translated into the chosen language in one call, keeping every number exactly. Code-mixed speech works: "clause 6.3 medhuva padi", "kiraya kitna hai?", "wapas jao".
- **"I'm the tenant"**: say or tap your role; risks are re-scored for you and marked *For you* (tenant/owner,
  student/employee, borrower/guarantor, policyholder/nominee, and person signing/business for terms and other
  agreements). Risks the AI found are re-rated too, the briefing gains a spoken *For you* line, and the AI answers
  your questions from your side.
- **Quick check**: a short spoken quiz on what the document says; answer by voice ("the second one", "doosra wala") or tap.
  A wrong answer replays the clause.
- **Reminders**: due dates and monthly payments become a calendar file (Google, Outlook, Apple) with an alert a day before.
- **Questions to ask** the other party for each risk, and a **free legal help** card (NALSA 15100, Tele-Law 14454,
  National Consumer Helpline 1915). Never "safe to sign".
- **Compare versions**: upload the old or new version and hear what changed, clause by clause.
- **Share** a summary to WhatsApp, only after you tick consent, with no names or ID numbers.
- **Save for later**, encrypted for 7 days with a key that stays in your browser. Off by default.
- **Capture**: PDF, phone photo (auto-crop and straighten), pasted text, or a link to online terms.
- **Record a spoken agreement** (a landlord or manager call), only after everyone consents. SaySure writes it down
  with times and plays back "what was promised" in the exact words said ("At 0:25, someone said: …"), then answers
  questions citing the moment. It reminds you to get spoken promises in writing.

**Any document, not only agreements.** Reports, plans, letters and notices are recognised as such and explained:
what it is, its main point, the key point of each section, key numbers and next steps (see below).

**Never a dead end.** If an AI service fails (quota, rate limit, network), the next configured one answers; if all
fail, SaySure switches to basic mode and says why: briefings, answers, voice input and speech keep working.

## Understanding, with or without an AI key

SaySure doesn't just read the agreement out. It works out what you asked and what the document means for you.

**With no AI key (basic mode)** a built-in engine (`app/qa/understand.py`) recognises the kind of question and
reasons over the document's own facts (every amount and what it is for, every period, due day, date and party):

| You ask | SaySure answers |
|---|---|
| "If I leave after four months, what do I pay?" | **"Yes, it costs you. 4 months is inside the 6 months lock-in (Clause 6.2)."** Then Clause 6.3 in plain words, with the sum worked out (2 × 12,500 = **Rs. 25,000**), the notice you must give (6.1) and when the rest of the deposit comes back (4.2). |
| "…after 8 months?" | "At 8 months, the early-leaving penalty does not apply to you." |
| "Can the lender change the interest rate?" | "Yes, the agreement allows it, with these terms": 15 days' notice (2.2). |
| "Can I prepay after 6 months?" | "Yes, you can, but it costs you. 6 months is inside the first 12 months": 4% charge (Clause 4). |
| "What happens if I miss two instalments?" | Loan recalled (7), and what Section 5 (the guarantee) then means. |
| "Summarise" / "Anything I should worry about?" | Parties, key amounts and periods; the risks ranked with plain reasons. |
| "When is rent due?" / "kiraya kitna hai?" | "The rent of Rs. 12,500 is due by the 5th of every month." |
| "Explain clause 6.3" / "What does hypothecation mean?" | The clause in plain words, why it matters, and what the legal term means (marked as a general meaning). |
| "Can I keep a pet?" | "This agreement does not mention that." (It never guesses.) |

Every sentence cites its clause; legal wording becomes plain ("shall" → "must", "forfeits" → "loses", the
tenant → "you" once you pick your role); every sum is shown and re-checked; the exact text is one tap away.
The briefing opens with **"In short: rent Rs. 12,500 a month, deposit Rs. 50,000, lock-in 6 months…"**, and
**Every clause** (a button in the player, or say "explain every clause") walks through the whole document so
nothing is skipped.

### Any document, not only agreements

Upload a report, project plan, research paper, letter, notice, resume or policy and SaySure **explains** it:

1. **What it is**: the kind of document (worked out from its structure, so a plan that mentions rent is still a plan),
   its title, and how it is organised ("It has 14 parts, covering Executive Summary, Problem Definition, …").
2. **The main point**, from its summary, abstract or introduction (or its most central sentences).
3. **Each section's key point**, chosen by how central each sentence is to that section and to the whole document;
   tables are summarised ("It covers 7 items by risk: wrong clause explanation, mis-heard numbers, legal liability…
   For each, it gives the mitigation").
4. **Key numbers** and **next steps** or what it asks you to do.

Questions go to the section they are about: "what are the risks?" → *Risks and Mitigations* (all of them, with
fixes); "how will rain delays be handled?" → the one row that answers it; "what is the roadmap?", "who is it for?",
"what does section 2 say?", "what should happen next?". **Every section** (in the player) goes through the whole
document with each section's key points and every table row. Reports never get contract risk flags. PDF tables are
read as tables, and running page headers and footers are removed so they don't end up inside sentences.

**With an AI key** the model reads the **whole document** (very long ones: every relevant part plus what it
refers to), connects clauses, applies them to your situation and may do arithmetic. Before anything is spoken:
every cited clause must exist, every sum is recomputed in Python, every number must come from the cited clauses,
your question or a checked sum, and a second model pass checks each claim against the cited text.

**Which AI?** Any of these, tried in order with automatic failover (a used-up OpenAI quota moves on to the next):

| `.env` | Service | Notes |
|---|---|---|
| `GEMINI_API_KEY` | Google Gemini | **Free tier**; chat, reading photos, and speech-to-text (it listens to the recording) when no Whisper service is free |
| `GROQ_API_KEY` | Groq | **Free tier**; chat and Whisper speech-to-text |
| `OPENAI_API_KEY` | OpenAI | chat, Whisper, voice, photos |
| `OPENROUTER_API_KEY` + `OPENROUTER_MODEL` | OpenRouter | any model it hosts |
| `OLLAMA_MODEL` | Ollama | local and offline, no key; set `OLLAMA_VISION=1` for a vision model (e.g. llama3.2-vision) to read photos |

Each capability goes to a service that has it; the browser covers the rest (speech recognition and voice).
`GET /api/health` lists the services, which one answered last, and any that are resting after an error.
Its `capabilities` are live: `asr` is false while every speech-to-text service is resting, and
`asr_engine` / `asr_retry_s` say who is listening and when a resting one is tried again.

**Simple questions always get an answer when the document has one.** Short documents (up to 15 clauses or
about 12,000 characters) go to the model whole with every question; long ones never fall back to the preamble alone.
Verification compares numbers by value ("two months" = "2 months", "Rs. 1.5 lakh" = "Rs. 1,50,000") but still
rejects a changed number. If the model says "not mentioned" on a clearly understood question (an amount, a date, the
parties), or every claim fails the check twice, SaySure answers with the document's own cited sentences instead.
Each not-found or unverified answer is logged with the clauses searched and the reasons.

**Answers fit the question.** "Tell me on which day the report is done. Only the date." gets "Nov 28, 2026.",
with the line it came from on screen, not the first two sections. "Only", "just", "in one sentence" and "yes or no"
are respected with or without AI. Title pages and PDF properties pasted onto a page ("File Type & Size: APPLICATION/PDF
... Submission Date: Nov 28, 2026 ...") are split into their own lines, and file properties, certificates and
acknowledgements are left out of briefings and answers unless you ask about them.

**Rate limits don't switch you to basic mode.** A per-minute limit (Gemini's free tier allows about 10 requests a
minute) is told apart from a used-up quota. If another service is free, the request moves there at once; if not,
SaySure waits (the service's own Retry-After, or 2 then 4 seconds, 6 at most) and tries the same one again. If it is
still busy, that one answer uses the document's own words, and the next question tries AI again. Speech-to-text
never waits: the browser's transcript takes over.

**Fewer requests per document.** Analysing an agreement takes two requests (extraction and briefing; no separate
classification), a report one. The briefing's check is skipped for claims that restate their clause almost word
for word, without dropping a "not" or an "unless"; answers to questions are always checked in full.

**One status line under the mic** says who answers ("AI: Gemini", or "AI busy for a moment: document's own words"),
who listens ("Voice: Groq Whisper"; tap to switch) and whose side you are on ("You: Tenant"). If server speech
fails, the browser reads the sentence in your language, with no error shown.

**Voice questions are never lost.** While SaySure records your question for the server, the browser's own
speech recognition (Chrome, Edge) listens silently alongside it. If the server can't transcribe (quota, network,
resting), the browser's transcript is used straight away, so you don't have to ask again. A small indicator under
the mic shows who is listening (for example "Voice: Groq Whisper", or "Voice: browser speech"); tap it to switch, or
to re-check a resting server. Problems are shown on screen, not spoken; only answers, read-backs and a blocked
microphone are said aloud. One AI failure no longer keeps a session in basic mode: answers return to AI as soon as a
service is free again.

**No file editing needed:** on the computer running SaySure, the upload screen shows **Connect a free AI**. Pick
Gemini or Groq, follow the link to get a free key, paste it, and SaySure tests it, saves it to `.env` (git-ignored)
and uses it at once. Keys are never sent back to the browser. A deployed site never lets visitors change keys
(`ALLOW_KEY_SETUP=0`, the default in Docker and Render).

## Run it with one command (Docker)

```bash
docker compose up --build
```

Then open **http://localhost:8000**. It starts with no secret keys (basic mode). For AI explanations, copy
`.env.example` to `.env` and set `GEMINI_API_KEY` and/or `GROQ_API_KEY` (both free); `compose.yaml` reads `.env` if it
exists and never copies it into the image. The image includes Tesseract with English, Tamil and Hindi for scans.

## Run it without Docker (about 2 minutes)

Requirements: Python 3.11+. Optional: Tesseract OCR, only for scanned PDFs and photos (see below).

### Photos and scanned PDFs (OCR)

Digital PDFs, pasted text, links and recordings need no OCR. For photos and scans SaySure uses, in order:

1. **Tesseract**, found automatically on PATH and in the usual install folders, so no `.env` edit is needed:
   - Windows: `winget install UB-Mannheim.TesseractOCR` (or the installer from github.com/UB-Mannheim/tesseract/wiki;
     tick *Tamil* and *Hindi* under additional languages). Restart the terminal and SaySure.
   - macOS: `brew install tesseract tesseract-lang`
   - Ubuntu/Debian: `sudo apt install tesseract-ocr tesseract-ocr-tam tesseract-ocr-hin tesseract-ocr-kan tesseract-ocr-tel tesseract-ocr-mal`
   - Installed somewhere unusual? Set `TESSERACT_CMD` in `.env`.
2. **OpenAI vision**, when Tesseract is missing and `OPENAI_API_KEY` is set. The image is sent as it is (names and
   numbers on it can't be masked); the upload screen and the document warnings say so. Set `OCR_ENGINE=tesseract`
   to never send images to the cloud.

**Private by default, faster by choice.** Where Tesseract reads photos on the server and a vision AI is configured, the
upload screen offers **Read photos and scans faster with AI**, unticked every time. Ticked, that one upload is read by
the vision AI (Gemini: about 3 s a page instead of about 30 s on Render's free CPU), and "What we read" notes that the
image was sent unmasked. The choice is never stored and never applies to the next upload.

Tamil and Hindi scans: Tesseract detects the script on each page and uses `tam`/`hin` data when installed.
`GET /api/health` shows which engine is active (`"ocr"`), and the upload screen says so before you upload.
Without either engine, the 3 OCR tests are **skipped** with the install command for your OS, not failed.

**macOS / Linux**
```bash
cd saysure/backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

**Windows (PowerShell)**
```powershell
cd saysure\backend
python -m venv .venv
.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

Open **http://localhost:8000** in Chrome or Edge and tap a sample. That's basic mode.

**Turn on AI mode (optional, free):** easiest is the **Connect a free AI** button on the upload screen (local machine
only). Or copy `.env.example` to `.env` in the project root, set `GEMINI_API_KEY=...` (free:
https://aistudio.google.com/apikey) and/or `GROQ_API_KEY=...` (free: https://console.groq.com/keys), and restart.
`OPENAI_API_KEY` works too (paid). Model names are configurable in `.env`; `.env` is git-ignored.

**Use it on a phone:** browsers only allow the microphone on `localhost` or HTTPS. Run
`cloudflared tunnel --url http://localhost:8000` (or `ngrok http 8000`) and open the HTTPS link.

## Production

| Area | What SaySure does |
|---|---|
| Security headers | Strict Content-Security-Policy (own scripts only, no inline code, Google Fonts allowed), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, microphone allowed only for this site, HSTS over HTTPS, `no-store` on every API response, no server banner |
| Abuse and cost control | Per-client rate limits (`RATE_LIMIT_PER_MIN`, default 240; `RATE_LIMIT_HEAVY_PER_MIN`, default 40 for uploads and AI calls) plus one shared ceiling for all clients (`RATE_LIMIT_GLOBAL_HEAVY_PER_MIN`, default 600), so faked client addresses can't run up AI costs; `429` with `Retry-After`. Bodies are size-checked as they arrive: files up to `MAX_UPLOAD_MB` (default 20), everything else 2 MB, `413` before a huge request is read. SSRF-safe link fetching |
| Memory | At most `MAX_SESSIONS` open sessions (default 200; Render blueprint 150 for 512 MB); the least recently used goes first. Speech audio cache capped at 40 MB |
| Speed | Pages, scripts, styles and JSON are gzipped (442 KB becomes 111 KB on a phone connection); audio is sent as is. Every browser request gives up after 3 minutes with a clear message instead of waiting forever; an offline notice appears when the connection drops |
| AI reliability | Several services with automatic failover; a service that runs out of quota rests 10 minutes; JSON-mode and model-name fallbacks; basic mode if all fail, never a dead end |
| Privacy | Phone/PAN/Aadhaar masked before any AI call and never spoken; sessions in memory, deleted on "End session" or after inactivity; saving is opt-in and encrypted with a key that stays in the browser; logs record method, path, status and time only |
| Errors | Every response has an `X-Request-ID`; unexpected errors return a short message with that reference, never a stack trace. Every error the user sees is shown in their chosen language, numbers kept |
| Logs | One line per API request (method, path, status, time, request ID; never document text, questions or keys). `LOG_FORMAT=json` gives one JSON object per line for log services |
| Keys | From environment variables only; in-app setup only on the local machine; never returned by the API |
| Container | Non-root user, health check, Tesseract with all six languages' data (English, Tamil, Hindi, Kannada, Telugu, Malayalam), one worker (sessions live in memory), graceful shutdown so a request in progress finishes during a redeploy, pinned package versions |
| CI | `.github/workflows/tests.yml`: every push runs the unit tests and browser checks, builds the production image, starts it and checks health, OCR languages and compression |

Settings: `LOG_LEVEL`, `LOG_FORMAT`, `TRUST_PROXY` (use `X-Forwarded-For` for rate limits; default 1), `ALLOW_KEY_SETUP`,
`SAVED_DIR`, `MAX_UPLOAD_MB`, `MAX_SESSIONS`, `RATE_LIMIT_PER_MIN`, `RATE_LIMIT_HEAVY_PER_MIN`,
`RATE_LIMIT_GLOBAL_HEAVY_PER_MIN`, plus the AI keys above.

## Deploy (live link)

- **Render:** push to GitHub → Render → *New → Blueprint* → pick the repo (`render.yaml` is included).
  It builds the `Dockerfile` and starts in basic mode. Add `GEMINI_API_KEY` and/or `GROQ_API_KEY` (free) or
  `OPENAI_API_KEY` in Render's environment settings for AI mode, never in the repo. The free tier sleeps when idle, so the first visit takes about a minute.
- **Any Docker host:** `docker compose up --build` (or `docker build -t saysure . && docker run -p 8000:8000 saysure`;
  add `-e GEMINI_API_KEY=...` or `-e GROQ_API_KEY=...` for AI mode).

## Tests

```bash
cd backend
pip install -r requirements-dev.txt && playwright install chromium
pytest                              # 406 unit + API tests (3 OCR tests skip without Tesseract)
python -m tests.e2e.run_e2e         # 122 browser checks through the running app (both modes, six languages)
python scripts/deck_shots.py --url http://127.0.0.1:8000   # retake deck screenshots + reprint the deck PDF
python scripts/eval_extraction.py   # risk-flag / extraction evaluation vs. gold labels
```

AI-mode tests use a scripted stand-in (`tests/stub_provider.py`), so they run offline and check SaySure's own
logic: grounding, verification, citations, UI and voice. Provider failover, JSON-mode fallback and model
fallback are tested against a local fake OpenAI-compatible server (`tests/test_providers.py`).

## How it works

```
PDF/photo -> text per page (pdfplumber; OCR for scans: Tesseract, or a vision AI as a fallback)
          -> clauses with numbers, pages and cross-references ("subject to Clause 6")
          -> document type + rule-based red flags
          -> [AI mode] extraction (strict JSON schema) via Gemini / Groq / OpenAI / OpenRouter / Ollama,
             with failover -> grounding checks
question  -> mishearing fixes -> navigation command? -> BM25 retrieval over clauses (+ referenced clauses)
          -> basic: best cited sentences | AI: cited claims -> verification pass -> spoken + on screen
```

- **Backend:** Python, Starlette + Uvicorn (`backend/app`). Every AI service is called over plain HTTPS
  (OpenAI-compatible APIs; Gemini's native API for listening to audio), with no SDK.
- **Frontend:** a dependency-free mobile-first PWA served by the backend (`frontend/`).
- **Privacy:** Aadhaar, PAN, phone, email, IFSC and account numbers are masked before any AI call.
  Documents live in memory only and are deleted on **End session** or after 2 idle hours.
- **Audit:** every answer is logged in the session with its source clauses (`GET /api/sessions/{id}/log`).

### Voice robustness
- **Noise:** browser noise suppression and echo cancellation, a noise floor measured before you speak,
  and a "hold the phone closer" hint in loud places.
- **Silence:** "I didn't hear anything. Tap the mic when you're ready."
- **Unclear speech:** never guesses ("Sorry, I didn't catch that…"). After two misses it suggests typing.
- **Accents and misheard words:** a legal-vocabulary prompt for Whisper, plus fixes such as
  "clothes 6" → "clause 6", "clause six point three" → "clause 6.3", "lock in" → "lock-in",
  "lean" → "lien" and "e m i" → "EMI".
- **Numbers:** Indian formatting (1,50,000; "1.5 lakh"), always read back before answering.
- **Errors:** shown on screen, never read aloud (only a blocked microphone is said), with a one-tap **Try again**.
- **Ambiguous questions (AI mode):** SaySure asks which one with tappable choices instead of guessing
  ("Do you mean the security deposit or what is deducted from it?"). In basic mode both matching clauses are shown.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status and mode |
| POST | `/api/documents` | Upload (`file`, or `text`, or `url`). Returns clauses, type and rule flags, and creates a session |
| POST | `/api/verbal` | A recorded conversation (`consent=all` plus `audio` or timed `utterances`). Creates a session |
| POST | `/api/sessions/{id}/analyze` | `{"language"}`. Briefing, risks and obligations (basic or AI) |
| POST | `/api/sessions/{id}/ask` | `{"text","language"}`. Returns a navigation result, a role change or a cited answer |
| POST | `/api/sessions/{id}/language` | `{"language": "en"/"ta"/"hi"}`. Re-makes the briefing in that language |
| POST | `/api/sessions/{id}/role` | `{"role"}`. Re-scores risks for the user's side, adds a *For you* briefing line, and returns a spoken confirmation |
| POST | `/api/sessions/{id}/quiz`, `/quiz/answer` | Comprehension check |
| GET | `/api/sessions/{id}/calendar.ics` | Reminders for due dates and monthly payments |
| POST | `/api/sessions/{id}/compare` | `file`: the other version. Returns what changed |
| POST | `/api/sessions/{id}/save`, `/api/saved/{id}/open`, `/delete` | Optional encrypted save (7 days) |
| POST | `/api/transcribe` | Whisper or Gemini (`audio`, `language`; AI mode). Returns text, read-back and `engine`; 503 with `fallback: browser` when no speech-to-text service is free |
| POST | `/api/readback` | `{"text","language"}`. Returns normalized text and read-back (any mode) |
| POST | `/api/tts` | `{"text","language"}`. WAV from Gemini speech (`gemini-3.8-flash-lite-tts`, then `gemini-3.8-flash-tts`; free tier 3 requests a minute each), else OpenAI `tts-1`. Cached per language and text (40 MB). 503 with `fallback: browser` and `retry_s` otherwise; the page uses the device voice for that language, waits `retry_s`, or says there is no voice |
| GET | `/api/sessions/{id}/log` | Answers with their source clauses |
| DELETE | `/api/sessions/{id}` | End session and delete the document |

## Limitations (honest)

- **Live AI check (30 Nov 2026, Gemini free tier):** briefings, risk extraction, cited answers with checked sums,
  "only the date", "yes or no", "does not mention that", Tamil answers to code-mixed questions, and voice questions
  (Chrome's webm recording transcribed by Gemini, then read back) all worked against the real API. What it took:
  `gemini-2.5-flash(-lite)` are closed to new keys, so the defaults are now `gemini-3.8-flash`,
  `gemini-flash-latest`, then the fast lite models; an overloaded (503), hanging or rate-limited model is set aside for
  a few minutes and its sibling answers; model citations like "Clause 6.2" are mapped to clause 6.2. Analysing a
  sample takes about 12–20 s on the free tier; an answer about 3–9 s. Photos and scans with no Tesseract installed: a
  skewed, blurred phone photo of the loan page and the 3-page scanned rental PDF were read by Gemini vision (7–9 s;
  the scan gave the same 24 clauses as the digital PDF) and answered correctly. **Groq** (after a fix: its Cloudflare blocked
  Python's default User-Agent with "403 error code: 1010", which looked like a bad key): chat ~1 s, Whisper transcribed a
  spoken English question exactly in 2.5 s. **Tesseract on Windows**: all OCR tests pass; one-pass reading made a 3-page
  scan 3x faster. **Live deploy:** https://saysure.onrender.com (Docker on Render's free tier, Gemini, Tesseract with
  English/Tamil/Hindi): briefing in ~13 s, answers in 1–4 s, scans read correctly. With all three keys, Groq answers first (2–6 s; its free tier allows ~8,000 tokens a minute
  per model, so a limited model hands over to its sibling, then to Gemini) and Groq Whisper listens.
  **Speech in six languages (12 Dec 2026):** SaySure's `/api/tts` audio for one rent sentence in each language was
  transcribed back by Groq Whisper with no language hint: it detected English, Tamil, Hindi, Kannada, Telugu and
  Malayalam correctly, with the words matching (~4–9 s a sentence, cached after).
  **Not checked live:** OpenAI chat and voice (the key is valid but the account has no credit); listening by a
  native speaker of each language. On Render's free CPU, Tesseract needs ~30 s a page (3-page scan 91 s, phone photo 34 s).
- **Basic mode understands common question types** (for agreements: money, periods, dates, leaving early, can/must,
  what-if, risks; for any document: summary, main point, a section's topic, next steps; for both: explain a
  clause or section, word meanings). It explains by selecting and simplifying the document's own sentences; it
  cannot rephrase freely or reason about something no sentence states. That needs an AI key (free options above).
- Rate limits and sessions are per server process (in memory). Running several instances needs a shared store.
- **Indian-language wording needs a native speaker's review.** Tamil and Hindi phrases were translated by hand;
  Kannada, Telugu and Malayalam were drafted with Gemini from the English, Tamil and Hindi and spot-checked, not yet
  reviewed by native speakers. In basic mode quotes stay in the document's own language.
- **Speech needs a voice for the language.** Without an AI key, speech uses the device's voices only: Chrome on a
  desktop has no Tamil, Kannada, Telugu or Malayalam voice, so SaySure shows the text and says so. With a Gemini key
  the online voice covers all six, within the free tier's 3 requests a minute per speech model (two models; the page
  waits a few seconds when both are busy).
- **Recorded conversations** don't separate speakers ("someone said"). Without a key they rely on the
  browser's live captions, which need Chrome or Edge.
- Accuracy numbers come from three sample agreements written for testing. Real agreements are needed
  for honest numbers.
- Screens are tested at phone (390px), tablet (820px) and desktop (1024–1440px) widths; on desktop the
  conversation and mic sit beside the document.
- Photos get rotation and contrast fixes only. Lettered sub-clauses (a), (b) stay inside their parent clause.
- Answers aren't streamed, so the first audio in AI mode takes a few seconds (blueprint target: 1.5 s).
- The stack is simpler than the blueprint's (Next.js, Supabase, LiveKit): one Python service and a
  dependency-free PWA, so it runs anywhere without accounts. The provider layer is swappable as asked.

## Blueprint traceability

Every requirement in *SaySure – Existing Technologies, Gaps and Build Blueprint*, and where it lives.

| Blueprint item | Status | Where |
|---|---|---|
| **MVP 1** Upload PDF or photo, auto-detect type | Done | `ingest/`, `analysis/classify.py` |
| **MVP 2** Spoken and on-screen 60-second briefing | Done | `qa/briefing.py`, player in `app.js` / `voice.js` |
| **MVP 3** Voice Q&A with clause citations | Done | `qa/answer.py`, `qa/basic.py`, `voice.js` |
| **MVP 4** Red/Amber/Green flags, top 5 risks | Done | `analysis/rules.py`, `analysis/assess.py` |
| **MVP 5** Obligations with dates and amounts | Done | `analysis/timeline.py`, *What you owe* tab |
| **MVP 6** English plus an Indian language | Done: Tamil **and** Hindi | `i18n.py`, `frontend/i18n.js` |
| **V2** More languages, code-mix | Done: Kannada, Telugu, Malayalam added; code-mix in Tamil/Hindi | `voice/normalize.py`, `tests/test_languages.py` |
| **V2** Comprehension quiz | Done | `qa/quiz.py`, *Quick check* |
| **V2** Reminders and calendar export | Done (.ics, monthly repeat, alert the day before) | `features.py` |
| **V2** Compare two versions, "what changed" | Done | `analysis/compare.py` |
| **V2** WhatsApp summary card with consent | Done | Share dialog |
| **V3** Verbal agreement capture (G13), with consent | Done | `verbal.py`, Record dialog |
| **V3** Questions to ask the other party | Done | `analysis/ask_questions.py` |
| **V3** Lawyer / legal-aid referral | Done (NALSA, Tele-Law, consumer helpline) | Help dialog |
| V3 Browser extension; B2B plan | Not built (out of prototype scope) | Pitch deck |
| **Pipeline** capture: PDF, photo, text paste, URL | Done (URL fetch is SSRF-safe) | `ingest/sources.py`, `ingest/photo.py` |
| Clause segmentation with numbering and cross-reference graph | Done; headings for unnumbered docs | `ingest/segment.py` |
| Type-specific checklist | Done | `analysis/classify.py` |
| Structured JSON extraction with source spans (Appendix A schema) | Done (AI mode, strict `json_schema`) | `analysis/extract.py` |
| Rules + LLM risk assessment | Done | `analysis/assess.py` |
| Retrieval, mandatory citations, verification pass | Done | `qa/retrieve.py`, `qa/answer.py` |
| Voice: VAD, interruption, TTS in chosen language | Done (not streamed) | `voice.js` |
| Memory: timeline, reminders, encrypted saved docs | Done | `storage.py` |
| "This agreement does not mention that." | Done | `qa/answer.py` |
| Numbers/dates normalised and read back | Done, in all six languages | `voice/numbers.py` |
| Not legal advice; lawyer prompt on high risk | Done | everywhere |
| Mask PII before model calls; IDs never spoken | Done | `privacy/` |
| Delete at session end; never train on user data | Done (memory only; no training) | `sessions.py` |
| Log every answer with its sources | Done | `GET /api/sessions/{id}/log` |
| Appendix B runtime prompt | Used verbatim as the system prompt | `qa/prompts.py` |
| Evaluation: clause/flag F1, type accuracy | F1 1.00, 3/3 on the samples (target 0.85) | `scripts/eval_extraction.py` |
| Evaluation: faithfulness, number accuracy, WER, latency, user study | Needs a live key and real users | Limitations |

## Submission checklist (Round 2)

- [x] Code on GitHub, public, **starts without any secret keys** (basic mode): https://github.com/dharshinik07/SaySure
      (no keys, no `.env`, no virtualenvs or caches tracked)
- [ ] YouTube demo, up to 3 minutes (shot list matched to the current UI: `docs/demo-script.md`)
- [x] Pitch deck PDF: `docs/SaySure-pitch-deck.pdf` (source: `docs/deck/deck.html`; screenshots retaken 30 Nov
      from the current UI with `backend/scripts/deck_shots.py`)
- [x] Live link: https://saysure.onrender.com (Render free tier: the first visit after idle takes ~1 minute to wake;
      `GET /api/health` shows the deployed commit)

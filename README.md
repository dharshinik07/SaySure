# SaySure: talk to your agreement

**Build for Bharat, Round 2. Theme: Everyday access for all. Team: Code Nest.**

Millions of people in India sign rental agreements, internship offers, loans and insurance papers
they can't really read: long, legal and in English. SaySure lets them **understand an agreement by
speaking and listening**. You get a spoken one-minute briefing, then you ask your own questions out
loud ("If I leave after four months, what do I pay?"). Every answer points to the exact clause and
page as proof. SaySure explains; it is not legal advice.

## The core voice flow (works end to end)

1. **Upload** a PDF or photo, or tap one of three built-in samples. A reading screen shows real
   progress: pages read, clauses found (or sections, for documents without numbered clauses), and risks checked.
2. **SaySure starts talking by itself.** A "now speaking" player shows each sentence in large type with
   its clause chip ("Clause 3.1, p. 1") while it is spoken. Key amounts light up, and the written transcript
   highlights along. Controls: play/pause, previous/next sentence and **Slower**. Tap any sentence to replay from it.
3. **Ask out loud.** Tap the mic. Numbers, amounts and dates are **read back first** ("I heard four months.
   Is that right?"). Answer by saying "yes"/"no" (also "haan", "aama", "illa", "nahi") or tap.
4. The answer is spoken sentence by sentence and highlighted, with clause chips that open the exact text.
   If the document doesn't cover it: "This agreement does not mention that." Ambiguous questions get tappable
   choices (AI mode). Serious clauses get a "consider speaking to a lawyer" prompt.
5. Say "skip to payment terms", "read clause 6.3 slowly", "next clause", "go back", "repeat that" or "stop".
   Tapping the mic while SaySure is talking interrupts it.
6. **End session** deletes the document.

**Any document, not only agreements.** Documents without numbered clauses (reports, notices, letters) are split
into titled sections by their headings and explained section by section, with "Section 2, p. 1" citations.
SaySure says plainly when a document doesn't look like an agreement.

**Never a dead end.** If OpenAI fails (quota, rate limit, network), SaySure switches to basic mode
automatically and says why: briefings, answers, voice input and speech keep working.

## Two modes, no secret keys needed

| | **Basic mode** (default, no keys) | **AI mode** (`OPENAI_API_KEY` set) |
|---|---|---|
| Briefing and answers | The agreement's **own sentences**, picked by relevance and cited. Nothing is generated, so nothing can be invented | Plain-English explanations from OpenAI. Every claim cites a clause and is **verified** against it; unsupported claims are dropped |
| Risk flags | Rule-based checks on clause text | Rules + AI reasoning, merged |
| Voice input | Browser speech recognition (Chrome/Edge, `en-IN`) | OpenAI Whisper with a legal-vocabulary prompt |
| Voice output | Browser voice | OpenAI text-to-speech (browser voice as fallback) |

Both modes share number read-back, mishearing fixes, navigation commands, interruption, obligations,
privacy masking and temporary sessions.

## Run it (about 2 minutes)

Requirements: Python 3.11+. Optional: Tesseract OCR, only for scanned PDFs and photos.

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

**Turn on AI mode (optional):** `cp .env.example .env` in the project root, set `OPENAI_API_KEY=...`,
and restart. Model names are configurable in `.env`.

**Use it on a phone:** browsers only allow the microphone on `localhost` or HTTPS. Run
`cloudflared tunnel --url http://localhost:8000` (or `ngrok http 8000`) and open the HTTPS link.

## Deploy (live link)

- **Render:** push to GitHub → Render → *New → Blueprint* → pick the repo (`render.yaml` is included).
  It builds the `Dockerfile` and starts in basic mode. Add `OPENAI_API_KEY` in Render's environment
  settings for AI mode. The free tier sleeps when idle, so the first visit takes about a minute.
- **Any Docker host:** `docker build -t saysure . && docker run -p 8000:8000 saysure`
  (add `-e OPENAI_API_KEY=...` for AI mode).

## Tests

```bash
cd backend
pip install -r requirements-dev.txt && playwright install chromium
pytest                              # 93 unit + API tests
python -m tests.e2e.run_e2e         # 48 browser checks through the running app (both modes)
python scripts/eval_extraction.py   # risk-flag / extraction evaluation vs. gold labels
```

AI-mode tests use a scripted stand-in for OpenAI (`tests/stub_provider.py`), so they run offline and
check SaySure's own logic: grounding, verification, citations, UI and voice. It is never used by the app.

## How it works

```
PDF/photo -> text per page (pdfplumber; Tesseract OCR for scans)
          -> clauses with numbers, pages and cross-references ("subject to Clause 6")
          -> document type + rule-based red flags
          -> [AI mode] OpenAI extraction (strict JSON schema) -> grounding checks
question  -> mishearing fixes -> navigation command? -> BM25 retrieval over clauses (+ referenced clauses)
          -> basic: best cited sentences | AI: cited claims -> verification pass -> spoken + on screen
```

- **Backend:** Python, Starlette + Uvicorn (`backend/app`). OpenAI is called over plain HTTPS, with no SDK.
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
- **Errors:** every error is spoken and shown, with a one-tap **Try again**.
- **Ambiguous questions (AI mode):** SaySure asks which one with tappable choices instead of guessing
  ("Do you mean the security deposit or what is deducted from it?"). In basic mode both matching clauses are shown.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status and mode |
| POST | `/api/documents` | Upload (`file`). Returns clauses, type and rule flags, and creates a session |
| POST | `/api/sessions/{id}/analyze` | Briefing, risks and obligations (basic or AI) |
| POST | `/api/sessions/{id}/ask` | `{"text"}`. Returns a navigation result or a cited answer |
| POST | `/api/transcribe` | Whisper (`audio`, AI mode). Returns text and read-back |
| POST | `/api/readback` | `{"text"}`. Returns normalized text and read-back (any mode) |
| POST | `/api/tts` | `{"text","slow"}`. Returns speech (AI mode) |
| GET | `/api/sessions/{id}/log` | Answers with their source clauses |
| DELETE | `/api/sessions/{id}` | End session and delete the document |

## Limitations (honest)

- **AI mode wasn't run against the live OpenAI API while building** (no key or network in the build
  environment). Requests follow OpenAI's documented Chat Completions (strict `json_schema`), Whisper
  and speech endpoints. Run one real document after adding a key.
- **Basic mode quotes legal wording.** It is accurate and cited, but not simplified.
- **Replies are in English.** Tamil, Hindi and code-mixed questions are understood best in AI mode
  (Whisper). Browser recognition is set to Indian English.
- Accuracy numbers come from three sample agreements written for testing. Real agreements are needed
  for honest numbers.
- Screens are tested at phone (390px), tablet (820px) and desktop (1024–1440px) widths; on desktop the
  conversation and mic sit beside the document.
- Photos get rotation and contrast fixes only. Lettered sub-clauses (a), (b) stay inside their parent clause.
- Answers aren't streamed, so the first audio in AI mode takes a few seconds.

## Submission checklist (Round 2)

- [x] Code on GitHub, public, **starts without any secret keys** (basic mode)
- [ ] YouTube demo, up to 3 minutes (script in `docs/demo-script.md`)
- [x] Pitch deck PDF: `docs/SaySure-pitch-deck.pdf` (source: `docs/deck/deck.html`)
- [ ] Live link (optional): Render blueprint included

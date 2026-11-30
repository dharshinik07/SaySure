# SaySure: notes for Claude Code

Read `CLAUDE_CODE_HANDOVER.md` before changing anything. It holds the full context, status and roadmap.

## Standing rules (from the project owner)
- **Keys:** API keys come from environment variables or `.env` (git-ignored) only. Never hardcode, print or commit
  them. Packages and zips exclude `.env`, virtual environments, `node_modules` and caches.
- **Honesty:** no fake or hardcoded analysis, answers or URLs. Never claim a feature works unless you have verified
  it, and say what you could not verify.
- **Tests:** don't break existing tests. After each change set, run
  `cd backend && OPENBLAS_NUM_THREADS=1 pytest -q` and `python -m tests.e2e.run_e2e`, and add tests for new
  behaviour.
- **Autonomy:** implement, don't just suggest; don't ask for approval of design or implementation choices. Work fast
  without cutting quality.
- **Preserve and extend:** keep the "stamp paper" design (violet `#3A2D8C`, Mukta and Courier Prime, the paper that
  lights up the spoken clause, rubber stamps, the seal mic), basic (no-key) mode, the grounding and verification
  pipeline, and the provider failover. Wispr Flow must never be required.
- **Answers:** answer exactly what was asked, briefly, in the user's language. Respect "only the date", "just the
  amount", "in one sentence" and "yes or no". Never dump sections, PDF metadata or cover pages.
- **Voice:** never lose a spoken question; show problems on screen instead of speaking them; fall back to browser
  speech quietly.

## Commands
- Run: `cd backend && uvicorn app.main:app --port 8000`, then open http://localhost:8000 in Chrome or Edge.
- Tests: 351 pytest (3 OCR tests skip without Tesseract) and 105 Playwright checks, as of 30 Nov 2026 (Windows run).
- Windows: server logs in e2e go to a temp file; deck screenshots: `python scripts/deck_shots.py --url http://127.0.0.1:8000`.
- Settings: see `.env.example`. Tests blank every AI key, so a developer's `.env` never makes them call a real service.
- Live AI: verified with Gemini on 30 Nov 2026 (see README Limitations and the handover addendum).

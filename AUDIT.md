# NoteMinds — Code Audit (Day 0, 22 May 2026)

## TL;DR

Code is **significantly more mature** than handoff doc section 12 suggests. App is already modularized into `ui_pkg/tabs/` with 14 tabs, including ones the handoff doc claims need to be built (onboarding, import). The 28-day plan should be **revised downward** in technical scope — we have less to build than the doc implies, more to polish and ship.

## What I read

`config.py`, `requirements.txt`, `model_manager.py` (full), `app.py` (top), file listing of root + `ui_pkg/tabs/`, function signatures of all .py files (via grep), `import_.py` + `onboarding.py` (top).

## Reality vs handoff doc

| Handoff doc says | Reality |
|---|---|
| `app.py` is the monolith with all UI | `app.py` is a thin shell, 230 lines. Real UI lives in `ui_pkg/tabs/*.py` |
| Importers exist but "need UI" | **`ui_pkg/tabs/import_.py` exists** — needs quality audit, not new build |
| Onboarding to be built | **`ui_pkg/tabs/onboarding.py` exists** — needs quality audit |
| 28 source files | Closer to 40+ source files including ui_pkg, graph, repositories layer |
| No mention of graph features | `graph.py` (36KB) + `graph.json` (135KB) + `graph_tab.py` + `cytoscape_js.py` — full knowledge graph UI |
| No data layer mentioned | `repositories.py`, `schemas.py`, `migrations.py`, `user_memory.py` exist |
| No reranking | `rerank.py` exists (~8KB) — semantic search reranker |
| Single Kokoro voice | 5 .wav voice samples present (bella/emma/isabella/nova/sarah) — voice selection likely implemented |

## What works (likely, based on file maturity)

- **Model inference** — `model_manager.py` is production-quality: thread-safe lock, GBNF grammar fallback for tool calls, flash_attn + KV quant performance tweaks, NVML VRAM reporting, robust output cleanup (emoji/special-token stripping)
- **UI shell** — 14 tabs, light/dark theme, proper modularization, brand SVG mark
- **Privacy monitor** — `privacy_monitor.py` + `privacy_log.json` (last update 20 May)
- **Education stack** — quiz, SRS, study plan, analytics, gap detector all present
- **Voice** — Whisper + Kokoro pipeline mature
- **Vector + graph** — Chroma + graph layer with rebuild hooks
- **Importers** — Apple Notes, Google Keep, Obsidian/Markdown all implemented as modules
- **Migrations** — `migrations.py` suggests data schema evolved already, with v2 migration

## Critical issues (must-fix before launch)

### 🔴 Blocker #1 — Gemma 4 hardcoded everywhere

- `config.py:6` → `LOCAL_MODEL_ID = "google/gemma-4-E2B-it"`
- `model_manager.py:41` → GGUF path hardcoded to `gemma-4-E2B-it-Q4_K_M.gguf`
- `model_manager.py:47` → mmproj hardcoded to `mmproj-gemma-4-E2B-it.gguf`
- `model_manager.py:124` → download instruction in error message hardcoded
- `model_manager.py:142` → `chat_format="gemma"` hardcoded
- Model file is locally present (`models/gemma-4-E2B-it-Q4_K_M.gguf`) — good for dev, bad for distribution

**Fix scope:** ~1 day. Add `MODEL_REGISTRY` dict in config (model_id, gguf_url, chat_format, mmproj_url, vram_gb). UI dropdown in settings tab. Default = Phi-3.5-mini.

### 🔴 Blocker #2 — Installation hostile (per handoff)

- `requirements.txt` requires CUDA-specific torch + llama-cpp-python wheels
- `setup_env.py` handles this but user must run it manually
- HF download command in error message requires HF account
- No .exe distribution path

**Fix scope:** 2-3 days. PyInstaller wrapping `setup_env.py` + first-run model downloader from a non-HF mirror (Hugging Face mirror, Cloudflare R2, or GitHub releases for Phi-3.5).

### 🔴 Blocker #3 — No license system

- No `~/.noteminds/license` referenced in code (grep returned nothing for "license" outside LICENSE file)
- No webhook receiver
- No trial expiration logic

**Fix scope:** 1 day. Lemon Squeezy webhook → simple FastAPI on VPS → email key → app checks at first run + 14-day trial.

## Yellow flags (fix-if-time)

1. **No git.** No `.git/` directory found in root. Any crash = data loss. **Priority: do today.**
2. **chat_history.json + privacy_log.json + tasks.json (68KB!) committed to working dir.** These are user data — must be in `.gitignore` and stored in `~/.noteminds/`, not project root.
3. **5 .wav files** (~600KB total) for voices — probably user-recorded samples, should not be in repo, move to `assets/voices/` or download on first run.
4. **`vision_pipeline.py`** exists but mmproj-Gemma-4 unlikely to ship → vision should be **explicitly disabled in MVP**, advertised as roadmap.
5. **`wifi_sync.py`** in root → handoff doc says "not in MVP" — should be moved to `experimental/` or deleted to reduce confusion.
6. **`KAGGLE_WRITEUP.md`, `SUBMISSION_CHECKLIST.md`, `noteminds_submission.ipynb`** — Kaggle leftovers, should be archived or deleted before going public.
7. **`tasks.json` (68KB)** — looks like dev test data committed. Need to confirm and clean.
8. **No tests directory.** Risky for paid product — at minimum smoke tests for model load, note pipeline, tool dispatch.

## Estimated launch-readiness state

- ✅ Core product: working
- ✅ UI: mostly done (14 tabs)
- ⚠️ Distribution: 0% (no installer, hardcoded gated model)
- ⚠️ Monetization: 0% (no license, no checkout)
- ⚠️ Marketing: 0% (no domain, no Twitter, no landing)
- ⚠️ Polish: 50% (need to audit each tab for crash-safety, error messages, demo data)

## Recommended Day 1–3 priority

1. **Day 0 (today):** git init + push to private GitHub. **Non-negotiable.**
2. **Day 1 (Mon May 25):** solve blocker #1 — model swap to Phi-3.5-mini + UI dropdown
3. **Day 1–2:** quality audit of `onboarding.py` and `import_.py` tabs (already exist!)
4. **Day 3:** start blocker #2 (installer prototype with PyInstaller)
5. **Day 4–5:** blocker #3 (license system)

## Open questions for user

1. **Was app run end-to-end "a couple days ago" with Gemma 4 working?** If yes, switching the model is the only blocker to demo-readiness.
2. **Hardware spec?** RTX 3060 mentioned in model_manager.py comment — confirm.
3. **Kaggle artefacts (writeup, ipynb) — delete or archive?**
4. **Voice cloning samples (.wav files) — yours? Or stock?** Affects whether we can ship them.

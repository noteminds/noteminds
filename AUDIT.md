# NoteMinds — Code Audit (Day 3, 24 May 2026 — closed)

> **Session-end update:** the audit triggered a 3-agent codebase sweep that
> surfaced 13 buyer-relevant issues; ALL 13 fixed in the same session
> across commits `5edfe3d`, `fd0d72c`, `c0aaf45`, `dbe9b61`. Additional
> launcher buffering bug (`2880bbd`) and timer perf reduction (`c75b379`)
> shipped after first install. Installer 0.2.2 built, installed, sanity
> walk + activation e2e tested. Detailed session log in
> `~/.claude/projects/.../memory/project_day3_done.md`. The rest of this
> file is the morning snapshot kept for context.



> Supersedes the original Day-0 audit (22 May). The three blockers it
> opened are resolved; this rewrite reflects the actual launch-readiness
> state with 23 days to BIG LAUNCH (Tue 16 Jun 2026).

## TL;DR

Product is shippable in mechanics: model swapped, packaged, installable,
licensable. **Remaining work is verification, not construction.** The
critical path is: (1) browser smoke of the recent UX polish, (2) VM
smoke of the 0.2.1 installer, (3) record the Lemon Squeezy demo video,
(4) wait on LS KYC approval to wire the real checkout URL.

## Resolved since the Day-0 audit

| Day-0 blocker | Resolution |
|---|---|
| Gemma 4 gated everywhere | Swapped to Phi-3.5-mini + `MODEL_REGISTRY` (commit `e1bc534`) |
| No installer / installation hostile | PyInstaller bundle + Inno Setup wrapper → `NoteMinds-Setup-0.2.1.exe` (~647 MB) |
| No license system | Lemon Squeezy webhook → FastAPI/SQLite license server + in-app client (`license_client.py`, `license_server/`); HMAC offline tokens |
| No git / no remote | Pushed to `https://github.com/noteminds/noteminds.git`, branch `main` up to date |
| User data committed to repo | Cleaned; `~/.noteminds/` separated via `DATA_DIR` (commit `699e2ea`) |
| Kaggle leftovers in root | Moved to `archive/` (commit `d80cca1`) |
| `wifi_sync.py` in root | Moved to `experimental/` |
| No tests | 6 smoke tests in `tests/` (model, hardware, importers, license, network log, demo gating) |
| No landing page | `landing/index.html` + `landing/license.html` (deployed at noteminds.app) |
| Hardcoded model in error message | `model_manager.py` first-run interactive downloader (commit `b4a5a35`) |

## What's actually built (as of HEAD `3320c5d`)

- **Runtime**: 14 NiceGUI tabs in `ui_pkg/tabs/`, splash + async backend init, pywebview-native launcher (`launcher.py`) that solves the Windows-spawn transformers-import crash via split-process design
- **Model layer**: thread-safe `model_manager.py`, MODEL_REGISTRY with Phi-3.5-mini default, hardware autodetect picks model per VRAM/RAM
- **Data**: ChromaDB vector store (CPU MiniLM), graph (`graph.py` + cytoscape), repositories/schemas/migrations, importers (Apple Notes, Google Keep, Obsidian/Markdown — wired into Import tab)
- **Voice**: Whisper STT + Kokoro TTS, voice picker
- **Education**: quiz engine, SRS, study plan, analytics, gap detector
- **Monetization**: license server skeleton (FastAPI + SQLite + HMAC), in-app client, demo-mode + hard-gate logic, Settings → Account UI
- **Privacy**: monitor logging every outbound call, plain-English /license page (FSL-1.1-ALv2 → auto-Apache after 2y)
- **Packaging**: `noteminds.spec` tuned (excludes that don't crash), Inno Setup `noteminds.iss`, per-user ISCC path documented, `SMOKE_TEST.md` checklist

## Open issues — Critical (launch-blocking)

### 🔴 VM smoke test of 0.2.1 installer — not done
- Need clean Win11 VM (snapshot), walk through `installer/SMOKE_TEST.md`
- ~2.5h active + ~1h passive ISO download
- Single biggest unknown: does the bundled exe work on a machine that's never had the dev environment?

### 🔴 Browser smoke of UX M-pack — not done
- 4 UI changes in commit `3320c5d` (search empty state, graph empty state, onboarding CTA, settings reload spinner) passed AST parsing but were never clicked through in `python app.py`
- ~15 minutes

### 🔴 Lemon Squeezy demo video — not recorded
- VO file `ls_demo_vo.wav` ready, script in `ls_demo_script.txt`
- Need 5 scenes in Loom / Win+G
- ~45 minutes
- Required for LS submission

### 🟡 LS webhook e2e — blocked externally
- KYC submitted 2026-05-23; LS approval window 1-3 business days
- Once approved: replace `PLACEHOLDER` in `landing/index.html` (3 occurrences) with real checkout URL, then end-to-end test purchase → key → activation

## Open issues — Yellow

1. **Installer is 647 MB** because the PyInstaller bundle ships full CUDA torch wheels (~2.7 GB pre-compression). MiniLM embeddings run CPU-only (`vector_store.py`); switching to CPU-only torch would cut the installer to ~1.5 GB. Tracked in `installer/README.md` as a "verify no `.cuda()` call path" task. Not launch-blocking.
2. **No code signing.** $300/yr in post-launch backlog. SmartScreen will warn on first download until enough installs accumulate reputation.
3. **`dist/NoteMinds/` is 2.6 GB** in the working directory after each rebuild. `.gitignore` covers it but worth a periodic `Remove-Item -Recurse` to free disk.
4. **Socket.IO MemoryError on 200+ notes** (NiceGUI cap). Acceptable for launch — typical first-week user has <50 notes — but flag in known-issues if a reviewer asks.

## Known things post-launch (not pre-launch)

- Code signing certificate
- README rewrite
- Mac / Linux ports
- `/simplify` refactors of hot paths
- Auto-update mechanism
- Socket.IO memory fix at scale

## Recommended sequencing (Day 3 → Day 22)

1. **Today (Day 3)**: browser smoke M-pack, push remaining work
2. **Day 4-5**: VM smoke + record LS demo video
3. **Day 6-7**: wait on LS approval, wire real URL when ready, do e2e purchase test
4. **Day 8-21**: build-in-public posts on @noteminds_app, PH launch assets (thumbnail, screenshots, copy)
5. **Day 22 (15 Jun)**: soft launch (Twitter + Reddit)
6. **Day 23 (16 Jun)**: BIG LAUNCH (Product Hunt 00:01 PT + Show HN)

# NoteMinds

> **Your notes stay on your machine by design.**
> An offline AI assistant for capturing, structuring, and recalling your notes — runs locally on your GPU, with a CPU-only fallback.

[![License: FSL-1.1-ALv2](https://img.shields.io/badge/license-FSL--1.1--ALv2-stone)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2B-blue)](https://www.microsoft.com/windows)
[![Backend: llama.cpp](https://img.shields.io/badge/backend-llama.cpp-purple)](https://github.com/ggml-org/llama.cpp)
[![Python: 3.12](https://img.shields.io/badge/python-3.12-brightgreen)](https://python.org)

---

## Demo

A walkthrough of NoteMinds, narrated using its own
on-device text-to-speech engine.

https://github.com/user-attachments/assets/451b0c24-aa0c-4e83-a808-254356b7b749


---

## Why NoteMinds

Cloud-based AI note apps can send your notes to remote servers for processing. Your journal entries, your tax notes, your half-formed business ideas, your medical scribbles — data you may prefer to keep on your own machine.

**NoteMinds runs the model on your machine.** Your notes, voice transcriptions, and chats with the assistant are designed to stay on your hard drive. Network access may be required for model downloads and the existing license verification mechanism. AI processing is local.

The Privacy tab keeps a live log of the latest 50 outbound events recorded by the application, and includes step-by-step instructions for verifying network activity with Chrome DevTools, `netstat`, or Wireshark.

---

## What it does

- 📝 **Capture** raw thoughts; the assistant categorizes them into 14 types (todo, meeting, idea, finance, travel, health, …), extracts dates, people, and action items.
- 🤖 **Ask** anything about your notes in natural language — "what do I owe Sarah?", "what's coming up this week?", "what was that book about decision-making?"
- ✅ **Tasks & calendar** populated automatically from your notes. Imported a brain-dump? The action items become a task list, the dates become events.
- 🃏 **Study & spaced repetition** — generate flashcards from your study notes, run active-recall quizzes, track retention with the SM-2 algorithm (same as Anki).
- 🎙️ **Voice in / out** — Whisper transcribes your speech (99 languages), Kokoro speaks responses back. All on-device.
- 📥 **Bulk import** — drop one or many `.txt` files; each chunk is categorized, indexed, and routed into Notes / Tasks / Schedule in one pass.
- 🔒 **Privacy dashboard** with live counters and a log of the latest 50 recorded outbound network events.

---

## Demo mode

The unactivated app runs in **demo mode**:
- All 20 sample notes from `demo_data/sample_notes.json` are loaded read-only.
- Chat, search, graph, and study features work against the demo data so you can explore the application.
- Capture, import, and editing are disabled until you activate a license.
- Local AI features require the relevant models to be installed; first-run downloads may require network access.

Development is currently paused, and the original commercial activation service may no longer be available.

---

## What runs where

| Component | Model / library | Hardware | Size |
|---|---|---|---|
| 🧠 Language model | Phi-3.5-mini-instruct Q4_K_M (default) or Qwen 2.5-3B | Local GPU | 2.3 GB |
| 🔍 Embeddings | all-MiniLM-L6-v2 | Local CPU | 80 MB |
| 🎙 Speech-to-text | Whisper base | Local CPU | 74 MB |
| 🔊 Text-to-speech | Kokoro (af_heart) | Local CPU | 82 MB |
| 🗄 Vector database | ChromaDB | Local disk | — |
| 📁 Note storage | JSON + ChromaDB | Local disk | — |

**Minimum:** Windows 10/11, 4 GB VRAM (e.g. RTX 3050 / 3060), 8 GB RAM, ~6 GB disk space.

**CPU-only fallback:** runs without a GPU, ~2–4 tok/s — usable for casual capture, slow for chat.

---

## Privacy commitment

NoteMinds is designed for local AI processing. Network access may be required for initial model downloads and the existing license verification mechanism:

- Once when you activate a license (sends your license key + an anonymous per-install machine ID)
- Once every 30 days to confirm the license is still valid

Notes, voice, and chat data are intended to be processed locally. The application-level log does not independently establish the absence of other network traffic.

The Privacy tab shows this live:
- A log of the latest 50 outbound network events recorded by the application, with timestamp, endpoint, and result.
- Counters for every local AI inference, note processed, transcription, and TTS call.
- Three step-by-step audit guides (Chrome DevTools, `netstat`/`lsof`, Wireshark) you can run yourself.

The log is limited to instrumented events; use an independent network monitoring tool to inspect traffic outside its coverage.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    NiceGUI UI (app.py)                       │
│  Chat │ Add Note │ Study │ Flashcards │ Import │ Privacy │… │
└───────────────────────┬─────────────────────────────────────┘
                        │
        ┌───────────────┼───────────────┐
        ▼               ▼               ▼
  MnemoAgent     note_pipeline    voice_manager
  (agent.py)     (text → struct)  (Whisper + Kokoro)
        │
        ├── model_manager.py  ← llama.cpp + Phi-3.5-mini Q4_K_M (~2.3 GB VRAM)
        │     n_gpu_layers=-1 (all layers on GPU when available)
        │     chat_format="chatml" (Phi) / "qwen" (Qwen)
        │
        ├── function_calling.py  ← 12 tools, gated for demo mode
        │     create_task │ list_tasks │ search_notes │ organize_note
        │     extract_contacts │ summarize_topic │ create_event │ get_schedule
        │     start_quiz │ prepare_for_event │ create_goal │ list_goals
        │
        ├── license_client.py  ← Offline-first activation + 30-day token cache
        │
        └── vector_store.py  ← ChromaDB + all-MiniLM-L6-v2 (CPU, 80 MB)
                                semantic search across all notes

Education layer:
  quiz_engine.py       ← Active Recall + Feynman evaluation
  spaced_repetition.py ← SM-2 algorithm, CardDeck, Anki export
  study_plan.py        ← Personalized study plan generation
  analytics.py         ← matplotlib charts

Privacy & scheduling:
  privacy_monitor.py   ← Thread-safe counters + outbound network log
  gap_detector.py      ← 4-type knowledge gap detection
  schedule_manager.py  ← Calendar with dateparser

Importers:
  importers/markdown_import.py  ← Obsidian, Bear, Notion, Drafts
  importers/google_keep.py      ← Google Takeout JSON
  importers/apple_notes.py      ← .txt (iPhone) / .md (Mac Tahoe+)
```

---

## Build from source

NoteMinds is a Python application. You can build and run it directly from source — useful for auditing the code or experimenting with Linux/macOS (the installer targets Windows). The existing activation mechanism may still restrict some features.

### Prerequisites
- **Python 3.12** (Kokoro requires `<3.13` — install from [python.org legacy installer](https://www.python.org/downloads/release/python-31210/))
- NVIDIA GPU with 4+ GB VRAM (optional — CPU works, slower)
- CUDA 12.4 drivers (only if using GPU)

### Setup

```powershell
git clone https://github.com/noteminds/noteminds.git
cd noteminds
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

python setup_env.py
pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 --no-cache-dir
pip install nvidia-ml-py imageio-ffmpeg

python app.py
```

On first run, the model downloader prompts you to fetch the active model GGUF (~2.3 GB). Then open **http://localhost:7860** in your browser.

To activate a license against a local server (development), set:

```powershell
$env:NOTEMINDS_LICENSE_SERVER = "http://localhost:8000"
```

---

## Configuration

All settings live in `config.py` and a handful of environment variables.

| Setting | Default | Description |
|---|---|---|
| `NOTEMINDS_DATA_DIR` (env) | `~/.noteminds` | Where notes, models, license, and preferences are stored |
| `NOTEMINDS_LICENSE_SERVER` (env) | `https://license.noteminds.app` | Original license server URL (may be unavailable) |
| `NOTEMINDS_N_GPU_LAYERS` (env) | `-1` | `-1` = all layers on GPU; `0` for CPU-only |
| Active model | Phi-3.5-mini-instruct | Switch in Settings → Diagnostics → Model |

User data lives entirely under `~/.noteminds/` — back that folder up and you've backed up everything.

---

## Hardware

| GPU class | VRAM | Estimated speed |
|---|---|---|
| RTX 3060 / 3050 | 4–6 GB | ~15–25 tok/s |
| RTX 4070 / 3070 / 2080 | 8–12 GB | ~30–50 tok/s |
| CPU only (no GPU) | uses RAM | ~2–4 tok/s |

---

## Project layout

```
noteminds/
├── app.py                    # NiceGUI entry — sidebar, tabs, header, lifecycle
├── config.py                 # Constants, paths, model registry
├── model_manager.py          # llama.cpp loader + streaming generate + tool parser
├── agent.py                  # Mnemo: ReAct-style chat orchestrator
├── function_calling.py       # 12 tool schemas + Python implementations (demo-gated)
├── note_pipeline.py          # Raw text → structured note
├── vision_pipeline.py        # Image → structured note (vision-capable models only)
├── vector_store.py           # ChromaDB + SentenceTransformer embeddings
├── schedule_manager.py       # Calendar events with dateparser
├── quiz_engine.py            # Active Recall quiz + Feynman evaluation
├── spaced_repetition.py      # SM-2 flashcards + Anki export
├── analytics.py              # matplotlib learning charts
├── privacy_monitor.py        # Counters + outbound network log
├── voice_manager.py          # Whisper STT + Kokoro TTS
├── license_client.py         # Offline-first license activation + token cache
├── license_server/           # FastAPI license server (deployed separately)
├── ui_pkg/                   # NiceGUI tabs, theme, shared widgets, state
├── tests/                    # pytest suite — license, demo gating, network log
├── installer/                # Inno Setup script for the Windows installer
└── demo_data/
    ├── sample_notes.json     # 20 pre-loaded notes across all categories
    └── chaotic_notes.txt     # Realistic mixed-content brain-dump for import demos
```

---

## Roadmap

Development is currently paused. The following items reflect the original roadmap:

- **macOS and Linux installers** — code is already cross-platform; just need the build/sign pipeline.
- **First-class importers** — parser modules for Apple Notes / Google Keep / Obsidian / Bear / Notion live in `importers/`; bringing them into the Import tab UI is the next big addition.
- **Multimodal vision (Phi-4-Vision)** — current Phi-3.5-mini is text-only; once Phi-4-Vision lands a stable GGUF + mmproj, photo notes are a single-config swap.
- **Custom voice clone** — F5-TTS / Chatterbox for reading responses in your own voice, still on-device.
- **Cross-device sync** — optional encrypted sync between your own machines via LAN, peer-to-peer, no cloud.

---

## License

NoteMinds source is released under the [**Functional Source License v1.1**](LICENSE) with an Apache 2.0 Future License (FSL-1.1-ALv2). In short:

- **You can** read, use, modify, self-build, and redistribute the source for permitted non-competing purposes, subject to the terms in [LICENSE](LICENSE).
- **You can't** use the software for a Competing Use as defined in the license.
- **After two years** from the release of each version, an additional Apache 2.0 license becomes available for that version.

Third-party components retain their original licenses (Phi-3.5-mini under [Microsoft Research License](https://huggingface.co/microsoft/Phi-3.5-mini-instruct/blob/main/LICENSE); llama.cpp, NiceGUI, ChromaDB, Whisper, Kokoro under their respective open-source licenses).

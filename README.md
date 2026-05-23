# NoteMinds

> **Your notes never leave your machine. Ever.**
> An offline AI assistant for capturing, structuring, and recalling your notes — runs entirely on your GPU.

[![License: FSL-1.1-ALv2](https://img.shields.io/badge/license-FSL--1.1--ALv2-stone)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2B-blue)](https://noteminds.app)
[![Backend: llama.cpp](https://img.shields.io/badge/backend-llama.cpp-purple)](https://github.com/ggml-org/llama.cpp)
[![Python: 3.12](https://img.shields.io/badge/python-3.12-brightgreen)](https://python.org)

---

## Why NoteMinds

Cloud-based AI note apps want your thoughts. Your journal entries, your tax notes, your half-formed business ideas, your medical scribbles — all uploaded to someone else's server, indexed for training, retained for "abuse detection."

**NoteMinds runs the model on your machine.** Your notes, voice transcriptions, photos, and chats with the assistant stay on your hard drive. The only network call the app makes is license verification — once when you activate, once every 30 days. Everything else is local.

You don't have to trust us. The Privacy tab keeps a live log of every outbound call, and includes step-by-step instructions for verifying with Chrome DevTools, `netstat`, or Wireshark. If anything ever leaves the machine besides the license check, it's a bug.

---

## What it does

- 📝 **Capture** raw thoughts; the assistant categorizes them into 14 types (todo, meeting, idea, finance, travel, health, …), extracts dates, people, and action items.
- 🤖 **Ask** anything about your notes in natural language — "what do I owe Sarah?", "what's coming up this week?", "what was that book about decision-making?"
- ✅ **Tasks & calendar** populated automatically from your notes. Imported a brain-dump? The action items become a task list, the dates become events.
- 🃏 **Study & spaced repetition** — generate flashcards from your study notes, run active-recall quizzes, track retention with the SM-2 algorithm (same as Anki).
- 🎙️ **Voice in / out** — Whisper transcribes your speech (99 languages), Kokoro speaks responses back. All on-device.
- 📥 **Bulk import** — drop one or many `.txt` files; each chunk is categorized, indexed, and routed into Notes / Tasks / Schedule in one pass.
- 🔒 **Privacy dashboard** with live counters and a complete log of every outbound network call.

---

## Buy it

NoteMinds is **$29 lifetime** for up to **3 devices**, with a **30-day no-questions refund**.

👉 **Buy and download at [noteminds.app](https://noteminds.app)**

What you get:
- A signed Windows installer (`NoteMinds-Setup-x.y.z.exe`) — one-click install, no Python or CUDA setup needed.
- One license key, activates up to 3 of your machines.
- Lifetime updates to the 1.x series.
- Email support from the developer.

No subscription. No telemetry. No "free tier with limits." The activated app is the full app.

### Demo mode

Before you buy, the unactivated app runs in **demo mode**:
- All 20 sample notes from `demo_data/sample_notes.json` are loaded read-only.
- Chat, search, graph, and study features work against the demo data so you can feel the product.
- Capture, import, and editing are disabled until you activate a license.
- Zero network traffic. The app does not phone home before you buy.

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

**Minimum:** Windows 10/11, 4 GB VRAM (RTX 3050 / 3060 / Steam Deck OLED), 8 GB RAM, ~6 GB disk space.

**CPU-only fallback:** runs without a GPU, ~2–4 tok/s — usable for casual capture, slow for chat.

---

## Privacy commitment

NoteMinds makes exactly **one type of network request: license verification.**

- Once when you activate a license (sends your license key + an anonymous per-install machine ID)
- Once every 30 days to confirm the license is still valid

That's it. **No telemetry. No analytics. No usage data. No notes, voice, chat, or files — ever.**

The Privacy tab shows this live:
- A complete log of every outbound network call the app has made, with timestamp, endpoint, and result.
- Counters for every local AI inference, note processed, transcription, and TTS call.
- Three step-by-step audit guides (Chrome DevTools, `netstat`/`lsof`, Wireshark) you can run yourself.

If you ever see a network call that isn't a license check, that's a bug — please [report it](mailto:support@noteminds.app).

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

NoteMinds is a Python application. If you have a license, you can also build and run it directly from source — useful for auditing or running on Linux/macOS (the official installer is Windows-only at launch).

### Prerequisites
- **Python 3.12** (Kokoro requires `<3.13` — install from [python.org legacy installer](https://www.python.org/downloads/release/python-31210/))
- NVIDIA GPU with 4+ GB VRAM (optional — CPU works, slower)
- CUDA 12.4 drivers (only if using GPU)

### Setup

```powershell
git clone <repo-url>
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
| `NOTEMINDS_LICENSE_SERVER` (env) | `https://license.noteminds.app` | License server URL |
| `NOTEMINDS_N_GPU_LAYERS` (env) | `-1` | `-1` = all layers on GPU; `0` for CPU-only |
| Active model | Phi-3.5-mini-instruct | Switch in Settings → Diagnostics → Model |

User data lives entirely under `~/.noteminds/` — back that folder up and you've backed up everything.

---

## Hardware

| GPU class | VRAM | Speed |
|---|---|---|
| RTX 3060 / 3050 / Steam Deck OLED | 4–6 GB | ~15–25 tok/s |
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

- **macOS and Linux installers** — code is already cross-platform; just need the build/sign pipeline.
- **First-class importers** — parser modules for Apple Notes / Google Keep / Obsidian / Bear / Notion live in `importers/`; bringing them into the Import tab UI is the next big addition.
- **Multimodal vision (Phi-4-Vision)** — current Phi-3.5-mini is text-only; once Phi-4-Vision lands a stable GGUF + mmproj, photo notes are a single-config swap.
- **Custom voice clone** — F5-TTS / Chatterbox for reading responses in your own voice, still on-device.
- **Cross-device sync** — optional encrypted sync between your own machines via LAN, peer-to-peer, no cloud.

---

## Support

- Email: [support@noteminds.app](mailto:support@noteminds.app)
- Bug reports: [github.com/noteminds-app/noteminds/issues](https://github.com/noteminds-app/noteminds/issues)
- Updates: [@noteminds_app](https://x.com/noteminds_app)

---

## License

NoteMinds source is released under the [**Functional Source License v1.1**](LICENSE) with an Apache 2.0 Future License (FSL-1.1-ALv2). In short:

- **You can** read, modify, and self-build the source for your own use; run it internally; use it for research, education, or evaluation; offer professional services around it that don't compete with NoteMinds.
- **You can't** redistribute it, resell it, host it as a service, or build a competing product from it — without a separate commercial agreement.
- **In two years** each released version automatically becomes Apache 2.0. No bait-and-switch — the open-source fallback is baked into the license itself.

A paid license is what entitles you to run the official NoteMinds app on up to 3 of your own machines (the activation gate enforced by the app). The FSL above governs the source code itself.

Third-party components retain their original licenses (Phi-3.5-mini under [Microsoft Research License](https://huggingface.co/microsoft/Phi-3.5-mini-instruct/blob/main/LICENSE); llama.cpp, NiceGUI, ChromaDB, Whisper, Kokoro under their respective open-source licenses).

Full commercial terms and FAQ at [noteminds.app/license](https://noteminds.app/license).

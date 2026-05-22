# NoteMinds 🧠

> **Your notes. Your GPU. Zero cloud.**
> A fully offline personal AI assistant that turns chaotic notes into structured knowledge — powered by Gemma 4 E2B running on llama.cpp.

[![Kaggle Gemma 4 Impact Challenge](https://img.shields.io/badge/Kaggle-Gemma%204%20Impact%20Challenge-blue)](https://www.kaggle.com)
[![Python 3.12](https://img.shields.io/badge/python-3.12-brightgreen)](https://python.org)
[![Model: Gemma 4 E2B](https://img.shields.io/badge/model-Gemma%204%20E2B%20Q4__K__M-orange)](https://huggingface.co/google/gemma-4-E2B-it)
[![Backend: llama.cpp](https://img.shields.io/badge/backend-llama.cpp-purple)](https://github.com/ggml-org/llama.cpp)
[![GPU: 4 GB+](https://img.shields.io/badge/GPU-4%20GB%2B%20VRAM-red)](https://www.nvidia.com)

---

## What is NoteMinds?

Hundreds of millions of people take notes every day — on their phones, in notebooks, on whiteboards. Most of those notes never turn into action. Cloud AI could help, but who wants to send their personal thoughts to a remote server?

**NoteMinds** runs entirely on your local GPU. No API key. No subscription. No data leaves your machine. It uses **Gemma 4 E2B** — Google's edge-targeted model (4B total / 2B active parameters via MatFormer) quantized to Q4_K_M GGUF, **~3 GB VRAM** — to:

- 📝 **Categorize & structure** raw notes into 14 intelligent categories
- 🤖 **Answer questions** about your notes ("what do I need to do today?")
- ✅ **Create tasks & calendar events** from natural language
- 📚 **Generate quizzes** from your study notes (Active Recall)
- 🃏 **Spaced repetition** flashcards with SM-2 algorithm (like Anki)
- 🧠 **Feynman Technique** evaluator — explain concepts to test understanding
- 📊 **Learning analytics** — quiz history, retention curves, knowledge gaps
- 🎙️ **Voice in and out** — Whisper STT (99 languages) + Kokoro TTS (`af_heart` voice)
- 🔒 **Privacy dashboard** — proof that 0 bytes go to the internet
- 📥 **Bulk .txt import** — drop one or many `.txt` files; each gets split on blank lines and routed through the full pipeline (categorize → tasks → schedule → notes) in one pass

---

## Quick Start

### 1. Prerequisites
- **Python 3.12** (Kokoro requires `<3.13`; install from [python.org legacy installer](https://www.python.org/downloads/release/python-31210/))
- NVIDIA GPU with **4+ GB VRAM** (RTX 3050 / 3060 / Steam Deck OLED — all fit)
- CUDA 12.4 drivers
- HuggingFace account + access to [`google/gemma-4-E2B-it`](https://huggingface.co/google/gemma-4-E2B-it) (free, instant)

### 2. Set up environment
```powershell
# Create venv with Python 3.12
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# HF login (paste your token from https://huggingface.co/settings/tokens)
pip install huggingface-hub
hf auth login

# Install PyTorch (CUDA), Whisper, Kokoro, ChromaDB, NiceGUI, etc.
python setup_env.py

# Install llama-cpp-python with CUDA 12.4 wheel
pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 --no-cache-dir
pip install nvidia-ml-py imageio-ffmpeg
```

### 3. Download Gemma 4 E2B GGUF (~2 GB)
```powershell
$env:HF_HUB_DISABLE_XET=1  # Windows-only: avoid xet-protocol stalling
hf download unsloth/gemma-4-E2B-it-GGUF gemma-4-E2B-it-Q4_K_M.gguf --local-dir .\models
```

### 4. Run
```powershell
python app.py
```
Open **http://localhost:7860** in your browser.

> **First run:** model loads in ~5 seconds from disk. ~3 GB of VRAM is reserved on `cuda:0`.

---

## Features

### 🤖 Mnemo Chat
Ask anything about your notes in natural language. Mnemo uses Gemma 4's tool-calling format to search your knowledge base, create tasks, and schedule events.

```
You:     "What do I need to do this week?"
Mnemo:  Based on your todo notes, three items stand out: renew your
         passport in three days, call the dentist about a checkup, and
         review the monthly budget spreadsheet.

         Sources: Travel reminders, Health, Finance
```

### 📝 Note Processing
Paste raw text → Gemma 4 categorizes, prioritizes, extracts tasks/dates/people, and stores it in ChromaDB for semantic search.

**14 categories:** todo · urgent · shopping · watchlist · education · meeting · contact · idea · health · finance · travel · reminder · event · reference

### 📚 Education Suite
| Feature | Description |
|---|---|
| Active Recall Quiz | Gemma generates questions from your study notes, evaluates answers (0–10), explains mistakes |
| Spaced Repetition | SM-2 algorithm (same as Anki) — schedules flashcard reviews for optimal retention |
| Feynman Technique | Explain a concept in simple terms → Gemma evaluates your understanding |
| Study Plan | Personalized day-by-day plan based on your weak topics and schedule |
| Anki Export | Export your flashcard deck as a .tsv file for Anki import |
| Knowledge Gaps | Automatically detects overdue, struggling, and uncovered topics |

### 🎙️ Voice in / out
- **Speech-to-text:** OpenAI Whisper `base` model on CPU, 99 languages, ~74 MB. Records browser audio → transcribes to text → sends to Mnemo.
- **Text-to-speech:** Kokoro `af_heart` voice on CPU, ~82 MB. Natural female voice with paragraph-level pauses.
- **Same voice everywhere:** `voiceover.py` is a standalone CLI that uses the same Kokoro voice, so demo videos and in-app responses sound identical.

### 📥 Bulk Import (.txt)
Drop one or more `.txt` files into the **Import** tab. Every file is split on blank-line boundaries and each chunk is processed by the same pipeline manual entries use — Gemma 4 categorises, extracts tasks and dates, ChromaDB indexes the note, and time-sensitive items are auto-scheduled. A single brain-dump file materialises a categorised note set, a populated task list, and seeded calendar events in one drop. Try `demo_data/chaotic_notes.txt` to see it on a realistic mixed-content sample.

### 🔒 Privacy Dashboard
Real-time counter showing every local AI call, every note processed, and **always 0 bytes sent to the internet**.

### ⚙️ Settings & Export
Switch Kokoro voice between six available `af_*` / `bf_*` female voices, reset Mnemo conversation, and one-click export all your notes, tasks, schedule, and flashcards as a single ZIP backup.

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
  (agent.py)      (text → struct)  (Whisper + Kokoro)
        │
        ├── model_manager.py  ← llama.cpp + Gemma 4 E2B Q4_K_M (~3 GB VRAM)
        │     n_gpu_layers=-1 (all layers on GPU)
        │     chat_format="gemma"
        │
        ├── function_calling.py  ← 9 tools, parsed from <tool_call>{…}</tool_call>
        │     create_task │ list_tasks │ search_notes │ organize_note
        │     extract_contacts │ summarize_topic │ create_event │ get_schedule │ start_quiz
        │
        └── vector_store.py  ← ChromaDB + all-MiniLM-L6-v2 (CPU, 80 MB)
                                semantic search across all notes

Education layer:
  quiz_engine.py       ← Active Recall + Feynman evaluation
  spaced_repetition.py ← SM-2 algorithm, CardDeck, Anki export
  study_plan.py        ← Personalized study plan generation
  analytics.py         ← matplotlib charts

Privacy & scheduling:
  privacy_monitor.py  ← Thread-safe counters, 0-bytes-to-internet proof
  gap_detector.py     ← 4-type knowledge gap detection
  schedule_manager.py ← Calendar with dateparser

Importers:
  importers/apple_notes.py   ← .txt (iPhone) / .md (Mac Tahoe+)
  importers/google_keep.py   ← Google Takeout JSON
  importers/markdown_import.py ← Obsidian, Bear, Notion, Drafts
```

### Why Gemma 4 E2B + llama.cpp?

| Feature | Gemma 4 E2B (this build) | Alternative |
|---|---|---|
| Truly offline | ✅ Open weights, GGUF on disk | ❌ API-only (GPT-4, Gemini) |
| Function calling | ✅ Native `<tool_call>` format | ❌ Prompt-engineering hacks |
| 4 GB GPU fits | ✅ Q4_K_M → 2–3 GB | ❌ Most LLMs need 8+ GB |
| 128K context capability | ✅ (we use 8K for chat speed) | ❌ Most small models cap at 4K |
| Stable on Windows + laptop GPU | ✅ llama.cpp doesn't segfault | ⚠️ transformers+bitsandbytes is fragile on Windows |
| MatFormer (effective vs total params) | ✅ 2B active, 4B total | ❌ Dense models don't have this option |

---

## Project Structure

```
noteminds/
├── app.py                  # NiceGUI UI — chat, notes, study, import, privacy, settings
├── config.py               # Constants, paths, model settings
├── model_manager.py        # llama.cpp loader + streaming generate + tool parser
├── voiceover.py            # Standalone Kokoro CLI for demo voice-overs
├── agent.py                # ReAct-style Mnemo agent (chat_stream + chat)
├── function_calling.py     # 9 tool schemas + Python implementations
├── note_pipeline.py        # Text → structured note
├── vision_pipeline.py      # Image → structured note (needs mmproj — see Roadmap)
├── vector_store.py         # ChromaDB + SentenceTransformer embeddings
├── schedule_manager.py     # Calendar events with dateparser
├── quiz_engine.py          # Active Recall quiz + Feynman evaluation
├── spaced_repetition.py    # SM-2 flashcards + Anki export
├── study_plan.py           # Personalized study plan generation
├── analytics.py            # matplotlib learning charts
├── privacy_monitor.py      # Thread-safe privacy counters
├── gap_detector.py         # Knowledge gap detection (4 types)
├── voice_manager.py        # Whisper STT + Kokoro TTS (af_heart by default)
├── setup_env.py            # One-command environment setup
├── requirements.txt        # Package list
├── noteminds_submission.ipynb  # Kaggle-style notebook with headless smoke demo
├── models/
│   └── gemma-4-E2B-it-Q4_K_M.gguf   # downloaded on first setup
├── screenshots/            # UI screenshots for the submission
└── demo_data/
    └── sample_notes.json   # 20 pre-loaded notes across all categories
```

---

## Configuration

All settings are in `config.py` and environment variables. Key options:

| Setting | Default | Description |
|---|---|---|
| `LOCAL_MODEL_ID` | `google/gemma-4-E2B-it` | HF repo (informational; actual weights are the GGUF in `./models/`) |
| `MAX_NEW_TOKENS` | `1024` | Max tokens per response |
| `TEMPERATURE` | `0.7` | Generation temperature |
| `NOTEMINDS_GGUF_PATH` (env) | `./models/gemma-4-E2B-it-Q4_K_M.gguf` | Path to GGUF weights |
| `NOTEMINDS_N_CTX` (env) | `8192` | Context window in tokens (model supports up to 131072) |
| `NOTEMINDS_N_GPU_LAYERS` (env) | `-1` | `-1` = all layers on GPU; set to `0` for CPU-only fallback |

---

## Hardware Requirements

| GPU class | VRAM | Speed |
|---|---|---|
| RTX 3060 / 3050 / Steam Deck OLED | 4–6 GB | ~15–25 tok/s |
| RTX 4070 / 3070 / 2080 | 8–12 GB | ~30–50 tok/s |
| CPU only (`NOTEMINDS_N_GPU_LAYERS=0`) | uses RAM | ~2–4 tok/s |

If you have **less than 4 GB VRAM**, set `NOTEMINDS_N_GPU_LAYERS=0` to run on CPU. Slower but works on any laptop.

---

## Reproducibility

```powershell
# Full setup from scratch (Windows PowerShell, Python 3.12):
git clone https://github.com/<your-username>/noteminds
cd noteminds
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install huggingface-hub
hf auth login
python setup_env.py
pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 --no-cache-dir
pip install nvidia-ml-py imageio-ffmpeg

$env:HF_HUB_DISABLE_XET=1
hf download unsloth/gemma-4-E2B-it-GGUF gemma-4-E2B-it-Q4_K_M.gguf --local-dir .\models

python model_manager.py   # smoke test
python app.py             # opens NiceGUI at :7860
```

Expected output of `model_manager.py`:
```
Loading gemma-4-E2B-it-Q4_K_M.gguf via llama.cpp ...
Model loaded.  VRAM: ~3.0 / 6 GB VRAM
--- Model output ---
Hello! I can help you organize notes, manage tasks, search your knowledge base ...
```

---

## Impact: Digital Equity

NoteMinds makes AI-powered personal organization accessible to **anyone with a consumer GPU**:

- **No subscription** — runs forever after initial setup
- **No internet required** — works in areas with unreliable connectivity (and on planes)
- **Privacy by design** — personal notes never leave the device
- **Multilingual** — Gemma 4 understands and replies in many languages; Whisper STT auto-detects 99 languages; Kokoro TTS speaks English (other languages fall back to system voice via pyttsx3)
- **Low hardware bar** — fits on a 4 GB GPU. An RTX 3050 laptop, a Steam Deck OLED, even an integrated GPU with 4 GB shared VRAM works.

> "The best AI tool is one you can actually trust with your personal data."

---

## Roadmap

- **First-class UI for vault importers** — parser modules for Apple Notes / Google Keep / Obsidian / Bear / Notion already exist in `importers/`. The Import tab today handles plain `.txt`; the next addition is a one-click bridge so those parsers feed into the same `process_note` flow.
- **iPhone WiFi sync** — a previous prototype exposed a local FastAPI endpoint that an Apple Shortcut could POST notes to over LAN. That code lives in `wifi_sync.py` and is being reworked into the unified Import flow so one drop-zone accepts files, pasted text, and remote pushes interchangeably.
- **Multimodal vision (photo notes)** — the underlying Gemma 4 E2B model supports vision via SigLIP encoder. The current llama.cpp build does not include the `mmproj-Gemma-4-E2B-Vision.gguf` adapter (~500 MB) needed for image input. Adding it is a single download + handler swap; planned for the next release.
- **Custom voice clone** — F5-TTS / ChatterboxTTS for reading in your own voice while keeping everything offline.
- **Cross-device sync** — optional encrypted sync between your own machines via a local LAN.

---

## Screenshots

UI previews live in [`screenshots/`](screenshots/) — judge-friendly previews without needing to run a 3 GB inference stack.

---

## License

[Apache 2.0](LICENSE). Gemma 4 model weights are subject to [Google's Gemma Terms of Use](https://ai.google.dev/gemma/terms).

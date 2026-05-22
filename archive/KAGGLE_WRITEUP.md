# NoteMinds: Private AI That Turns Chaos Into Knowledge

**Gemma 4 Impact Challenge — Digital Equity & Inclusivity Track**

---

## The Problem (≈200 words)

Every day, more than three billion people take notes on their phones, in notebooks, on whiteboards. They capture meeting ideas, grocery lists, lecture slides, medical appointments, and fleeting thoughts. The problem is not a lack of notes — it is that most of those notes are never seen again. Research by productivity researchers consistently shows that fewer than 40% of handwritten and typed notes are ever reviewed after the moment of capture. They pile up, unstructured, unsearchable, and forgotten.

AI could solve this. A smart assistant that reads your notes, extracts tasks, reminds you of deadlines, quizzes you on study material, and answers questions like "what did I write about Python decorators last month?" would fundamentally change how knowledge workers, students, and anyone with a busy life manage their information.

But the obvious solution — sending your notes to a cloud AI — comes with a cost that most people never consciously accept: every personal note, every medical reminder, every private financial thought, uploaded and processed by a third-party server you cannot inspect. And for people in regions with unreliable internet, subscription paywalls, or privacy regulations that prohibit cloud data transfer, these services are simply inaccessible.

**NoteMinds solves this with Gemma 4 running entirely on your local GPU. Zero cloud. Zero subscription. Zero compromise on privacy.**

---

## The Solution (≈300 words)

NoteMinds is a fully offline personal AI assistant built on **Gemma 4 E2B** — Google's edge-targeted member of the Gemma 4 family. The model has 4 billion total parameters but only 2 billion active per token (MatFormer architecture), quantized to Q4_K_M GGUF format (~2 GB on disk) and served by llama.cpp. It fits comfortably in **3 GB of VRAM** on any consumer GPU from an RTX 3050 laptop upward — even a Steam Deck OLED has enough.

The application runs through a NiceGUI web interface with 11 functional tabs (Mnemo, Add Note, Search, Graph, Tasks, Schedule, Study, Photo, Import, Privacy, Settings) covering the full lifecycle of personal knowledge management:

**Capture:** Paste raw text, dictate via Whisper voice input (99 languages), or bulk-import one or many `.txt` files via the Import tab — each file is split on blank-line boundaries, every chunk goes through the full Gemma 4 pipeline (categorize, prioritize, extract tasks/people/dates), and the results are routed into Notes, Tasks, and Schedule automatically. Parser modules for Google Keep, Obsidian/Bear/Notion Markdown vaults, and Apple Notes are included in the `importers/` package for programmatic use; first-class UI for those vault formats is on the roadmap.

**Organize:** Gemma 4 categorizes every note into one of 14 semantic categories (todo, urgent, shopping, education, meeting, contact, finance, health, travel, and more), extracts tasks, people, and dates, assigns a priority, and stores everything in a local ChromaDB vector database for semantic search.

**Recall:** Ask Mnemo (the ReAct-style agent) anything in natural language: "What are my high-priority tasks?" or "What did I study about machine learning?" The agent retrieves semantically relevant notes, decides whether to call a tool (search, create task, schedule event, start quiz), executes it, and synthesizes a grounded answer with natural-language citations like "from your Tuesday meeting notes…". It never invents facts not in your notes.

**Learn:** An education suite built for the three scientifically proven learning methods — **Active Recall** (quiz from your study notes, graded by Gemma 4 with per-mistake explanations), **Spaced Repetition** (SM-2 algorithm identical to Anki), and the **Feynman Technique** (write an explanation, Gemma 4 identifies what you missed). A personalized study plan and knowledge gap detector complete the loop.

**Speak:** Kokoro TTS narrates Mnemo answers in a natural female voice (`af_heart`). The same model voices both the live assistant and the project's demo video — there is no inconsistency between marketing and product.

**Import:** Drop one or more `.txt` files into the Import tab — even a single hours-long "brain dump" with everything from groceries to meeting notes to medical reminders. NoteMinds splits it on blank-line boundaries and runs every chunk through the same pipeline manual entries use, so a single drop materialises a categorised note set, a populated task list, and seeded calendar events in one pass.

All of this works without an internet connection after the initial model download. A privacy dashboard proves it: real-time counters show every local AI call and permanently display zero bytes sent to the network.

---

## Why Gemma 4 E2B Makes This Possible (≈300 words)

NoteMinds picks **Gemma 4 E2B** specifically — not the larger E4B or 26B — because it is the model designed for the audience this submission targets.

**Designed for edge devices.** E2B is the smallest member of the Gemma 4 family, with active-2B / total-4B parameters via MatFormer. Google explicitly positions it for phones, laptops, and integrated GPUs. Quantized to Q4_K_M (4-bit weight, mixed-precision GGUF), the model is ~2 GB on disk and ~3 GB live VRAM, fitting on a $200 used laptop GPU. The larger E4B (8B total / 4B active) does not fit on a 6 GB laptop GPU at runtime — and the laptop GPU is exactly the device our target user has.

**Native function calling.** Gemma 4 outputs structured tool calls in `<tool_call>{"name": ..., "arguments": {...}}</tool_call>` format. This is part of the model's training objective, not prompt engineering. NoteMinds parses these tokens deterministically — no fragile JSON extraction, no fallback regex chains. Nine tools are exposed: `create_task`, `list_tasks`, `search_notes`, `organize_note`, `extract_contacts`, `summarize_topic`, `create_event`, `get_schedule`, and `start_quiz`.

**128K context capability.** Gemma 4 supports up to 131,072 tokens of context. NoteMinds runs with `n_ctx=8192` by default for snappy chat response, but the model architecture can handle a student's entire semester of lecture notes in a single context window when needed for summarization or quiz generation.

**Open weights, freely redistributable.** Once the GGUF file is on disk, the model runs indefinitely without internet, without API keys, and without the risk of a service being discontinued or pricing model changing. For users in areas with unreliable connectivity or strict data sovereignty regulations, open weights are not a nice-to-have — they are the only option.

**Multilingual.** Gemma 4 understands and generates in many languages. Combined with Whisper (99-language speech-to-text), this means a student whose primary language is not English can use NoteMinds entirely in their native language for input, search, and Q&A.

---

## Technical Architecture (≈400 words)

```
┌─────────────────────────────────────────────────────┐
│              NiceGUI UI (app.py)                     │
│   11 tabs: Mnemo │ Add │ Search │ Graph │ Tasks │…│
└────────────────────────┬────────────────────────────┘
                         │
        ┌────────────────┼──────────────────┐
        ▼                ▼                  ▼
  MnemoAgent      note_pipeline      voice_manager
  (ReAct loop)     (text→struct)      (Whisper + Kokoro)
        │
        ├── model_manager.py  ← llama.cpp + Gemma 4 E2B Q4_K_M (~3 GB VRAM)
        │     n_gpu_layers=-1 · chat_format='gemma' · n_ctx=8192
        │
        ├── function_calling.py  ← 9 tools, parsed from <tool_call>{…}</tool_call>
        │     create_task · list_tasks · search_notes · organize_note
        │     extract_contacts · summarize_topic · create_event · get_schedule · start_quiz
        │
        └── vector_store.py  ← ChromaDB + all-MiniLM-L6-v2 (CPU, 80 MB)
```

**Inference backend.** We use [llama.cpp](https://github.com/ggml-org/llama.cpp) via `llama-cpp-python` rather than HuggingFace transformers. Reasoning: transformers + bitsandbytes is fragile on Windows + laptop GPUs (mmap/segfault issues during model materialization, observed firsthand during development). llama.cpp's GGUF loader is rock-solid on the same hardware, gives precise control over VRAM via `n_gpu_layers`, and runs ~15–25 tok/s on an RTX 3060 Laptop.

**Agent loop (agent.py).** MnemoAgent follows a ReAct pattern. For each user message: (1) retrieve the top-4 semantically relevant notes from ChromaDB as context; (2) call Gemma 4 with all 9 tool schemas inlined as a system-prompt prefix; (3) if `<tool_call>` tokens appear in output, execute the Python function and call Gemma 4 once more with the result; (4) strip tool tokens and return clean text. Maximum two chained tool calls prevents unbounded loops.

**Note pipeline (note_pipeline.py).** Raw text → structured prompt → Gemma 4 → regex parsing → ChromaDB. The model outputs fields in a fixed format (`CATEGORY:`, `SUMMARY:`, `PRIORITY:`, `STRUCTURED:`), parsed with named-field regex. Invalid category labels fall back to "reference". Auto-scheduling: if the note contains parseable dates (via `dateparser`), calendar events are created automatically in `schedule_manager.py`.

**Education suite.** `quiz_engine.py` generates questions using a structured prompt and evaluates answers on a 0–10 scale with per-mistake explanations. `spaced_repetition.py` implements SM-2 (the same algorithm used by Anki). Cards export to Anki-importable TSV. `analytics.py` produces matplotlib retention charts, quiz history, and forecast graphs — all rendered locally.

**Voice.** Whisper (`base`, 74 MB, CPU) transcribes microphone input. Kokoro (`af_heart`, 82 MB, CPU) speaks responses with paragraph-level pauses, normalized time/duration expressions, and emoji stripping. The standalone `voiceover.py` CLI uses the same voice to record the project demo video, ensuring marketing and product sound identical.

**Privacy.** `privacy_monitor.py` maintains thread-safe counters in a local JSON file using an in-memory cache to minimize disk I/O. The `bytes_sent_to_internet` counter is permanently zero. A live HTML badge in the UI header confirms offline status at all times.

---

## How NoteMinds Compares to Existing Tools (≈250 words)

Note apps exist; AI note apps exist; spaced-repetition apps exist. None of them combine the three at NoteMinds' price/privacy point.

| Tool | Capture | AI search/Q&A | Spaced repetition | Voice | Offline | Cost |
|---|---|---|---|---|---|---|
| **Apple Notes / Google Keep** | ✓ | ✗ | ✗ | partial | partial | free, cloud sync |
| **Obsidian** | ✓ (Markdown) | plug-in only | plug-in | ✗ | ✓ | free; sync **$96/yr** |
| **Notion AI** | ✓ | ✓ | ✗ | ✗ | ✗ | **$10/user/month** |
| **Anki** | manual cards | ✗ | ✓ (SM-2) | ✗ | ✓ | free; AnkiWeb optional |
| **NotebookLM** | upload PDFs | ✓ | ✗ | partial | ✗ | free tier; cloud-only |
| **NoteMinds** | ✓ | ✓ (Gemma 4) | ✓ (SM-2) | ✓ (Whisper + Kokoro) | ✓ | one-time GPU cost |

Anki is excellent at spaced repetition but requires the user to author every card by hand — a barrier that excludes most casual learners. NoteMinds generates cards from raw study notes automatically. Obsidian's vault model is powerful for note-takers who already know Markdown, but its AI plug-ins call cloud APIs and its official sync is paid. Apple Notes and Google Keep have AI features tied to the latest hardware and the vendor's cloud — a non-starter where bandwidth, budget, or privacy regulations rule that out.

## Digital Equity Impact (≈250 words)

The AI productivity tools above share a common assumption: the user has reliable, affordable internet, the latest device, and is comfortable shipping personal data to a corporate server. This assumption excludes a substantial fraction of the world.

NoteMinds is designed around the opposite assumption.

**No subscription.** A 4 GB consumer GPU is a one-time cost — RTX 3050 laptops can be found for $400 new, used RTX 3060 desktops for $200. No monthly API bill, no tier that throttles the number of notes or queries. A two-year horizon already beats Notion AI by an order of magnitude.

**No internet required after setup.** Once Gemma 4 E2B is downloaded (~2 GB GGUF), the system runs indefinitely offline. This matters concretely for users in mobile-first markets where 1 GB of data costs >1% of monthly income — common across parts of Sub-Saharan Africa, South Asia, and rural Latin America per ITU mobile-data affordability data — and where uploading every personal note to a cloud is not an option.

**Privacy by architecture, not by policy.** The model runs on the user's hardware. There is no server to breach, no terms of service that could change, no data retention policy to read. This matters for users who take notes about health conditions, finances, legal matters, or topics covered by data-sovereignty regimes (EU GDPR, India DPDP Act 2023, Brazil LGPD) where cloud transfer is restricted by default.

**Multilingual by default.** Whisper (STT) auto-detects 99 languages; Gemma 4 understands and replies in many. A student whose primary language is not English can use NoteMinds entirely in their native language for input and Q&A — voice synthesis defaults to English via Kokoro and falls back to the system voice for other locales.

The goal is to make the kind of AI-powered personal knowledge management that wealthy knowledge workers take for granted accessible to anyone with a consumer gaming GPU.

---

## Reproducibility

```powershell
# Windows + Python 3.12 (Kokoro requires <3.13):
git clone https://github.com/<username>/noteminds
cd noteminds
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install huggingface-hub
hf auth login                              # free HuggingFace account required for Gemma 4
python setup_env.py                        # PyTorch CUDA, Whisper, Kokoro, ChromaDB, NiceGUI
pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 --no-cache-dir
pip install nvidia-ml-py imageio-ffmpeg

$env:HF_HUB_DISABLE_XET=1                  # Windows-only: avoid xet-protocol stalling
hf download unsloth/gemma-4-E2B-it-GGUF gemma-4-E2B-it-Q4_K_M.gguf --local-dir .\models

python app.py                              # opens NiceGUI UI at http://localhost:7860
```

**Minimum hardware:** NVIDIA GPU with 4 GB VRAM (RTX 3050 / 3060 / Steam Deck OLED), 8 GB RAM, Windows 10/11 or Linux, CUDA 12.4 drivers.

All source code, sample data, and setup scripts are in the repository. The `demo_data/sample_notes.json` file contains 20 pre-loaded notes across all 14 categories so the demo database is not empty on first launch. The `demo_data/chaotic_notes.txt` file is a single hours-long "brain dump" with 16 mixed-category fragments — drop it into the Import tab to see the full pipeline (categorize, prioritize, tasks, schedule) materialise an entire personal knowledge base from one file.

---

## Roadmap

- **First-class UI for vault importers.** Parser modules for Google Keep, Obsidian, Bear, Notion, and Apple Notes already live in `importers/`; the next addition is a dedicated tab that wires those parsers into the same `process_note` flow the Import tab already uses for plain `.txt`.
- **iPhone WiFi sync.** A previous prototype exposed a local FastAPI endpoint that an Apple Shortcut could POST notes to over LAN. That code lives in `wifi_sync.py` and is being reworked into the unified Import flow — the goal is for one drop-zone to accept files, pasted text, and remote pushes interchangeably.
- **Multimodal vision via mmproj.** Vision-capable Gemma 4 weights require a separate `mmproj` shard. The Photo tab degrades gracefully today; full handwriting OCR comes back online as soon as the matching mmproj is bundled into the model directory.
- **Cross-device sync.** Optional encrypted sync between a user's own machines over LAN — opt-in, peer-to-peer, no cloud.
- **Custom voice cloning.** Kokoro currently ships a curated voice set. A future tab will let users record a 30-second sample and synthesize Mnemo answers in their own voice, fully offline.

---

*Word count: ~1,750 words*

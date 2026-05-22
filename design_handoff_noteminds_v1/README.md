# Handoff · NoteMinds UI revision v1

**Project:** NoteMinds — fully offline personal AI assistant (notes, tasks, study).
**Target:** pre-Kaggle Gemma 4 Impact Challenge submission. Jury sees screenshots and (possibly) live demo.
**Date:** 2026-05-18.
**Fidelity:** **High-fidelity.** Pixel-perfect mockups — final colors, type, spacing, interactions. Recreate as-is in the target codebase.

---

## 0. Read this first — the bundled files are design references, not shippable code

The `prototype/` folder contains **React + Babel HTML mockups**. Do not deploy them.
Your job is to **port these designs into the existing Python / NiceGUI app at `C:\Users\iwtlf\Desktop\kaggle\noteminds\`**, using NiceGUI / Quasar widgets and the existing `app.py` structure.

The mockups are pixel-perfect to what the final UI should look like, but they live in React for rapid iteration. The real product is Python.

### Target codebase

- **Language:** Python 3.12.10 (not 3.13 — Kokoro incompatibility).
- **UI framework:** NiceGUI (https://nicegui.io) on top of Quasar / Vue.
- **Single source file:** `app.py` (~2470 lines, 11 tabs, one per `build_<name>_tab()` function).
- **Backend:** ChromaDB (RAG), llama.cpp + Gemma 4 E2B (LLM), Whisper (STT), Kokoro (TTS), FastAPI for sync endpoints.
- **Hard constraint:** zero outbound network requests at runtime. Every byte stays on the user's machine.

### Hard rules (these are deal-breakers)

1. **Pure offline.** No `<script src="https://...">`, no Google Fonts, no CDN, no telemetry. All fonts in `static/fonts/`, all SVG inline.
2. **No emoji.** Anywhere — UI strings, code comments, model output, brand marks. Use the `Mark` SVG, `ui.icon("name")` (Material Icons load locally with NiceGUI), or inline SVG.
3. **No dark mode.** Light only. `ui.dark_mode().disable()` is already in `main_page()` — keep it.
4. **Tone is calm.** "Senior chief of staff briefing an executive." No "Great question!", no apologies, no decorative Unicode arrows (→ ✦ ※ are banned too).
5. **Concurrency.** All llama.cpp calls go through `model_manager._llm_lock`. UI calls model via `asyncio.to_thread(...)` — never block the event loop.

---

## 1. Brand system

### Wordmark

- **Product name:** NoteMinds (current). A **pivot to "Mnemo"** is under consideration — see §1.6 below.
- **Agent name:** Mnemo (used inside chat messages, regardless of product name).
- **Tagline:** "Local AI for your notes."

### Mark (logo)

The single brand mark is the **Curve M (#04)** — a soft, rounded M with quadratic curves, drawn cream (`#FDFCF6`) on coral (`#C96442`) inside a 64×64 canvas with a 14 px corner radius.

SVG source (one place — reuse everywhere):

```svg
<svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" aria-label="NoteMinds" role="img">
  <rect width="64" height="64" rx="14" fill="#C96442"/>
  <path d="M 12 50 L 12 22 Q 12 14 20 14 Q 26 14 30 22 L 32 26 L 34 22 Q 38 14 44 14 Q 52 14 52 22 L 52 50"
        fill="none" stroke="#FDFCF6" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
```

Standalone files: `assets/mnemo-mark.svg`, `assets/mnemo-favicon.svg`.

Used in:
- Header (size 30 px, radius 8 px)
- Chat assistant avatar (size 28 px, radius 7 px) — every bubble Mnemo sends
- Onboarding "Meet Mnemo" slide (size 56 px on a pulsing coral background)
- Settings → About (size 48 px, radius 12 px)
- Favicon (full 64×64)
- Lockup variants (horizontal / stacked / tiny) on the brand sheet

Never recolour outside the four allowed treatments (coral, reverse, ink, app bg). Never rotate. Never gradient. See `prototype/NoteMinds Brand.html` §10 for the full don't-list.

### Color tokens

| Token | Hex | Quasar/Tailwind | Use |
|---|---|---|---|
| `--nm-bg` | `#F5F4ED` | — | Page background |
| `--nm-bg-elev` | `#FFFFFF` | `white` | Cards, panels |
| `--nm-bg-soft` | `#FAF8F1` | — | Hover, soft surface |
| `--nm-text` | `#3D3929` | `stone-800` | Body text |
| `--nm-text-2` | `#6E6855` | `stone-600` | Secondary text |
| `--nm-text-3` | `#857F70` | `stone-500` | Tertiary text, metadata |
| `--nm-text-4` | `#B5AE9C` | `stone-400` | Disabled, placeholder |
| `--nm-border` | `#ECEAE0` | `stone-200` | Card borders |
| `--nm-border-strong` | `#E0DCCC` | `stone-300` | Input borders, dividers |
| `--nm-accent` | `#C96442` | `orange-9` | Primary CTA, brand |
| `--nm-accent-soft` | `rgba(201,100,66,0.10)` | — | Hover, accent surface |
| `--nm-success` | `#15803D` | `emerald-700` | OFFLINE pill, success |
| `--nm-success-bg` | `#DCFCE7` | `emerald-100` | |
| `--nm-warn` | `#B45309` | `amber-700` | High VRAM, warnings |
| `--nm-warn-bg` | `#FEF3C7` | `amber-100` | |
| `--nm-danger` | `#B91C1C` | `red-700` | Delete, destructive |
| `--nm-danger-bg` | `#FEE2E2` | `red-100` | |

Full set lives in `prototype/styles.css` at the top.

### Typography

**Primary — Plus Jakarta Sans** (display + UI). SIL Open Font License 1.1. Variable weights 400/500/600/700/800.
**Mono — JetBrains Mono** (code, numerals, telemetry). SIL Open Font License 1.1. Weights 400/500.

Both ship self-hosted from `/static/fonts/` — no Google Fonts at runtime. See `APPLY_TO_APP.md` §2 for the exact `@font-face` block and the curl commands to download the .ttf files.

**Type scale** (use exactly these — no in-between sizes):

| Step | Size / line-height | Weight | Letter-spacing | Use |
|---|---|---|---|---|
| Display | 56 / 60 px | 800 | -0.04em | Hero only |
| H1 | 36 / 42 px | 700 | -0.03em | Top of marketing page |
| **H2** | **24 / 29 px** | **700** | **-0.025em** | **Every tab page header** |
| H3 | 18 / 23 px | 600 | -0.02em | Card titles, section heads |
| Body | 14.5 / 22.5 px | 400 | -0.011em | Default body |
| Small | 12 / 18 px | 500 | -0.01em | Metadata, captions |
| Label | 11 px | 600 UPPER | +0.08em | Section labels (`SectionLabel`) |
| Mono | 13 / 22 px | 500 | — | Endpoint URLs, hex codes, distances |

### 1.6 Naming pivot — open question for the team

The brand sheet has a toggle that switches the wordmark between "NoteMinds" and "Mnemo". The argument for pivoting:

- One word collapses product + agent + brand
- Shorter, more distinctive, better .com odds
- Reuses every mark already designed (every option is M-themed)
- Tighter Kaggle write-up narrative

If the team picks Mnemo, run a global replace in `app.py`, `README.md`, `KAGGLE_WRITEUP.md`, and `wifi_sync.py`. The agent's `SYSTEM_PROMPT` already says "Mnemo".

---

## 2. Layout & navigation

### Global shell

```
┌─────────────────────────────────────────────────────────────┐
│  [Mark][NoteMinds] · Local AI for your notes    [OFFLINE]…  │  ← sticky header, 56 px, white, 1 px bottom border
├─────────┬───────────────────────────────────────────────────┤
│         │                                                   │
│ Sidebar │              Main content (max-width 1100)        │
│ 220 px  │              padding 28 / 32 px                   │
│         │                                                   │
│  Mnemo  │                                                   │
│  Add…   │                                                   │
│  …      │                                                   │
└─────────┴───────────────────────────────────────────────────┘
```

- **Sidebar groups (3):** Workspace (Mnemo / Add Note / Search / Graph) · Plan (Tasks / Schedule / Study) · Capture & system (Photo / Sync / Privacy / Settings).
- Active sidebar item: `background var(--nm-accent-soft)`, `color var(--nm-accent)`.
- Inactive: `color var(--nm-text-2)`, hover `background var(--nm-bg-soft)`.
- Sidebar footer: small "Offline since boot" pill with shield icon, success green.
- **Header pills:** OFFLINE (success, uppercase, tracking 0.05em) · VRAM `3.1 / 6.0 GB VRAM` (neutral pill, switches to amber background when > 5 GB — never red).
- **Responsive:** below 880 px the sidebar collapses and tabs lay out vertically. Stats grids drop from 5-col to 2-col.

The current NiceGUI app uses `ui.tabs()` across the top instead of a sidebar — the new design uses a left sidebar. Either rebuild navigation as a custom sidebar via `ui.column()` + manual tab-panel switching, or keep tabs and adapt the rest. **Recommended: rebuild as sidebar** — the screenshot story is much stronger.

### PageHead (used on every tab)

```
H2 title                                  [actions →]
text-stone-500 13 px subtitle
─────────────────────────────────────────────────────
```

- Title and subtitle on the left, actions toolbar on the right, `ui.space()` between.
- 24 px margin-bottom.
- Actions: primary button (`color=orange-9`) + flat secondary buttons + filter selects, all the same height.

### Card

`background #FFFFFF · border 1 px #ECEAE0 · border-radius 14 px · shadow 0 1px 2px rgba(61,57,41,0.04) · padding 16 px (or 20 px for "lg")`. Hover: shadow elevates to 0 2px 8px.

### Button variants

- **Primary** — `background #C96442 · color white · border-radius 10 px · padding 8/14 px · font-weight 600`. NiceGUI: `.props("color=orange-9")`.
- **Secondary** — `background var(--nm-accent-soft) · color var(--nm-accent)`. NiceGUI: `.props("flat color=orange-9")`.
- **Ghost** — transparent, hover gets soft accent bg.
- **Danger** — `color var(--nm-danger)`, hover `background var(--nm-danger-bg)`. NiceGUI: `.props("flat color=red-7")`.
- **Sizes:** default (13 px / 8-14 padding) · small (12 px / 5-10 padding, 8 px radius) · icon-only (square, no children).

### Badge / pill

Single line, 11 px, font-weight 600. Variants: `accent` (coral soft), `success` (emerald), `warn` (amber), `danger` (red), `info` (blue), `neutral` (stone). Optional leading dot (`dot` prop) or leading icon.

### Stats grid

`display: grid; grid-template-columns: repeat(2, 1fr)` mobile → `repeat(4, 1fr)` desktop → `repeat(5, 1fr)` when `--5` variant. Each tile:
- 14/16 px padding, 14 px radius, 1 px border, white bg
- Top row: label (11 px uppercase 600 tracking 0.08em) · optional small icon (14 px stone-400)
- Value: 22 px, font-weight 600, letter-spacing -0.02em
- Delta: 11 px stone-500

### Empty state

`text-align: center · padding 56/24 px · 1 px dashed border · soft bg · 14 px radius`. Stack:
- Icon 44 px, stroke 1.5, color #D6CFB8
- Title 15 px 600
- Hint 13 px stone-500
- Example: monospace, in a tiny pill `padding 6/12 · background white · border 1 px · radius 8 px · font-size 12`

### Modal

Backdrop `rgba(28,25,16,0.45)`, centered card width `min(560px, 92vw)`, radius 18 px, shadow `0 12px 32px rgba(61,57,41,0.12)`, fade-in 160 ms + modal-in 220 ms cubic-bezier(.2,.9,.3,1.2). Click backdrop or close button to dismiss.

---

## 3. Screens (11 tabs)

For each tab the prototype is the source of truth. Open `prototype/NoteMinds Redesign.html` and the matching `prototype/tabs/<name>.jsx`. Below is one paragraph per tab capturing intent + the must-haves the implementation has to nail.

### 3.1 Mnemo (chat)

`prototype/tabs/chat.jsx`

- PageHead title "Mnemo", subtitle "Powered by Gemma 4 E2B…". Actions: OFFLINE badge + Reset (ghost, icon `undo`).
- Chat area: card, max-height `58vh`, scrollable, 14 px gap between messages.
- Assistant bubble: white card border-radius 12 px with 1 px border. Has small `Mark` avatar (28 px) to the left and a meta line above ("Mnemo · 09:42").
- User bubble: coral, right-aligned, no avatar.
- First assistant message includes a `meta` block (dashed top border) "model: Gemma 4 E2B · ~3 GB VRAM · 100% local". This **only appears on the welcome message** — gives the screenshot self-contained meaning even without the global header.
- **Streaming indicator** — pulsing coral dot + "Mnemo is thinking…" appears while the model is generating. Implement: when the WebSocket / streaming generator hasn't yielded yet, show this.
- **Suggestion chips** — show 4 starter prompts under the chat area **only when there are no user messages yet**. Hide on first user send.
- **Reset** — opens a confirm modal "Reset conversation? This clears the chat in the UI. Your notes, tasks, and schedule remain untouched." Confirm wipes `chat_history.json`.
- **Right-click an assistant bubble** → menu with Copy / Speak / Regenerate. Below each assistant bubble, three small icon-only buttons mirror this.
- **Composer:** mic button + textarea (autogrow, min 44 / max 120 px) + primary Send. `Enter` sends, `Shift+Enter` newline.

### 3.2 Add Note

`prototype/tabs/add-note.jsx`

- One textarea card. Footer meta row inside the card: char count + "Auto-detect: category, priority, people, dates" + keyboard hint `⌘ + Enter` to process.
- **Sticky bottom bar** with the Process button. Survives long-textarea scroll.
- Results accumulate **top to bottom, latest first.** Cards have: category chip (color-coded per category — see `prototype/styles.css` `.nm-cat--*`), priority pill (flame icon), timestamp pill, per-card actions Edit / Open in Graph / Delete.
- Open-in-Graph triggers `_nmCy.fit()` on that node ID (the Graph tab's Cytoscape bridge).
- Status during processing: inline "Categorising with Gemma 4…" with a pulsing dot. **Never use `ui.notify(type="ongoing")`** — it doesn't auto-dismiss and was the original regression.

### 3.3 Search

`prototype/tabs/search.jsx`

- PageHead toolbar contains a **relevance slider** (binds to `DISTANCE_CUTOFF`, default 1.3, range 0.3 → 2.0, step 0.1).
- Big input with leading search icon, 48 px tall.
- Results **grouped by category** in collapsible sections. Each section shows: chevron + category badge + result count. Cards inside have title + cosine-distance badge + date + snippet with **`<mark>`-highlighted query terms** (highlight color `rgba(201,100,66,0.18)`, padded 0/2 px, radius 3).
- Sanitise everything else in the snippet — only `<mark>` is allowed HTML. Markdown bold is rendered, all other tags stripped.
- Per-card actions: Open / Graph / Copy.

### 3.4 Graph

`prototype/tabs/graph.jsx`

- PageHead actions toolbar: **Rebuild is primary**, all others (Concepts / Digest / Voice / Export) are ghost. Same icon weight across the row.
- Two columns (`grid-template-columns: 1fr 320px`):
  - **Left**: Cytoscape canvas inside a card with radial cream gradient background and a faint dot grid. Bottom-left legend: filled circle (note) · diamond (concept) · star (hub) · dashed coral line (duplicate edge). Bottom-right mini toolbar: zoom in / out / fit-to-view (small icon buttons).
  - **Right**: side panel split into **Read** (always visible: snippet + linked notes list) and **Edit** (collapsed by default — chevron down/up toggles a form with title input + category select + Save).
- Below: 4-tile stats grid (Notes / Concepts / Edges / Hubs).
- Existing Cytoscape config stays (`cose` layout, `idealEdgeLength: 160`, `nodeRepulsion: 8000`). Viewport persists in localStorage under `noteminds_graph_positions_v1` / `noteminds_graph_view_v1`.

### 3.5 Tasks

`prototype/tabs/tasks.jsx`

- 5-tile stats grid: Total / Open / High priority / Due soon / Completed. **`grid-cols-2 md:grid-cols-5`** so it doesn't blow out on narrow viewports.
- Task list: each row is a card-style line. Left: large checkbox (toggle done). Middle: text + (priority pill, due pill, source caption). Right: per-row actions Done / Skip / Reopen / Delete (only the ones relevant to the current status).
- Filter `<select>` in the PageHead actions: All / Open / Done / Skipped.
- Empty state per filter ("No skipped tasks" etc.).

### 3.6 Schedule

`prototype/tabs/schedule.jsx`

- **Week-view strip** at the top: full card containing 7 columns (Mon–Sun), each shows day-of-month, event count, and a small dot for today. Click a day to filter.
- Card header above the strip: "Week of Apr 14 — Apr 20, 2026" + prev/next/today buttons.
- Below: list of events for the selected day. Each event row: large coral time + small duration · vertical accent bar (coral or violet for personal) · title + tag badge + optional source · edit/delete actions.
- Empty state: "Nothing scheduled" with example `Add event: lunch Friday 1 pm`.

### 3.7 Study

`prototype/tabs/study.jsx`

- Segmented control of 4 sub-tabs: Quiz / Flashcards / Plan / Gaps. Active background `var(--nm-accent-soft)`, color `var(--nm-accent)`.
- **Summary line card** under the segmented control: small info icon + bold summary ("3 cards due today" / "2 quizzes this week" / "On track for May 31" / "1 weak topic detected") + "Review now to stay on schedule."
- Each sub-panel:
  - **Quiz** — Card with "Question 3 of 5" badge + topic chip · large question text · answer textarea · Skip / Reveal / Submit & next buttons.
  - **Flashcards** — Click-to-flip card; flipped state reveals 4 SM-2 grade buttons (Again / Hard / Good / Easy) coloured danger / warn / accent / success. Stats grid below.
  - **Plan** — list of topics with progress bars (`var(--nm-success)` ≥ 70%, else `var(--nm-accent)`).
  - **Gaps** — warning-icon cards with confidence label + "Quiz me" CTA.

### 3.8 Photo

`prototype/tabs/photo.jsx`

- Empty state: big dashed drop-zone (`min-height 360 px`, dashed border 2 px) — drag-over highlights with coral. Centered: icon `photo` 56 px stroke 1.4 · title "Drop a photo here" · subtitle "or click to browse · PNG, JPG, HEIC up to 10 MB" · primary "Choose file" button.
- Loaded state: **two columns side-by-side** (`grid-template-columns: 1fr 1fr`).
  - **Left (Before):** card with file name + size in the header, image preview with corner BEFORE label.
  - **Right (After):** card showing structured output (Title / Milestones list / Dates extracted as badges / People as badges). Corner AFTER label. Header has "processed" success badge and "1.4 s on RTX 3060".
- Bottom action bar: "Confidence: 0.87 · Review the output, then save to ChromaDB or discard." with Discard / Edit / Save note buttons.
- If `mmproj` isn't downloaded, show warning badge in PageHead: "mmproj not found — text-only fallback." Vision pipeline currently has graceful fallback — keep it.

### 3.9 Sync

`prototype/tabs/sync.jsx`

- Two columns at top (`260 px 1fr`):
  - **Left**: QR card (inline SVG QR — not a library; the prototype generates one deterministically; in the real app encode the endpoint URL).
  - **Right**: endpoint URL input (read-only, copyable) + 4-tile stats (Latest sync / Imported today / Imported all-time / Bytes inbound).
- "Recent imports" list (5 items). Each row: small upload icon in soft-accent tile · title + ts + source + byte size · Open icon button.
- Bottom card with 3-step iPhone Shortcut setup.

### 3.10 Privacy

`prototype/tabs/privacy.jsx`

- **Hero "0 bytes" card** — full-width, gradient `#ECFDF5 → #D1FAE5`, 1 px `#A7F3D0` border, 16 px radius. Inside: white rounded square holding a `shield_check` icon · the giant "0 bytes" headline with smaller "sent to the internet" subtitle · the verified-since-boot label · a flat-zero sparkline on the right.
- "Local activity (last 24h)" — 6 stat tiles, each with its own **sparkline** (70×20 inline SVG, coral, with last-point dot and faint area fill). Delta lines coloured `var(--nm-success)` ("↑ 142 last 24h").
- "Verify it yourself" — 3 cards: Chrome DevTools / netstat / Wireshark. Each opens a modal with 5–6 numbered steps. Critical for jury credibility.

### 3.11 Settings

`prototype/tabs/settings.jsx`

- 180 px left-rail of sections (Voice / Data / Diagnostics / About), main content on the right.
- **Voice:** TTS toggle, voice select (bella / emma / isabella / nova / sarah), push-to-talk toggle, "Play sample" button.
- **Data:** Reveal in Finder for ChromaDB path; Clear chat history; Export all; Reload sample notes. **Danger zone** card (red-tinted background, red icon, "Wipe local data" red button).
- **Diagnostics:** key/value table — Python version, llama.cpp, model, VRAM, ChromaDB, Whisper, Kokoro, FastAPI port. Reload model / Copy diagnostics / Run smoke test buttons.
- **About:** Mark + "NoteMinds v0.2.0 · Apache 2.0" header · description paragraph · big success-bg banner "100% local · 0 cloud" · GitHub / Kaggle write-up / Changelog / Credits buttons.

### Onboarding (modal, first launch)

`prototype/onboarding.jsx`

- 3-step stepper. Top bar: 3 numbered circles connected by progress lines. Each step shows title + body + content area.
- **Step 1 "Meet Mnemo"** — animated pulsing coral dots around the brand Mark + tagline paragraph.
- **Step 2 "Three things to try"** — 3 stacked rows, each: soft-accent icon tile + title + body. The three loops: Ask · Capture · Quiz.
- **Step 3 "Privacy verified"** — mini-preview of the Privacy hero card + quote "No data ever leaves this device."
- Bottom bar: Skip tour · Back · Next (or Get started on the last step).
- Show only when `localStorage.getItem("noteminds_onboarded") !== "1"`. Replay accessible via header info button + Settings.

---

## 4. Interactions & state

| Surface | State | Trigger | Effect |
|---|---|---|---|
| Chat | `streaming` (bool) | Model generator hasn't yielded | Show pulse dot + "Mnemo is thinking…" |
| Chat | `messages` (list) | User sends / model responds | Append to UI, persist to `chat_history.json` (last 40) |
| Add Note | `busy` (bool) | Process click | Disable button, show inline status, lock against double-click |
| Add Note | `results` (list) | Process completes | Prepend new card, don't clear prior |
| Search | `threshold` (float) | Slider | Re-filter results, hide rows with `dist > threshold` |
| Search | `expanded` (per-category) | Click chevron | Show/hide section body |
| Graph | `selected` (node id) | Click node OR `/_nm/graph/click?id=…` | Side panel hydrates from `META[id]` |
| Graph | `editing` (bool) | Click "Edit" header in side panel | Reveal form |
| Tasks | `filter` (string) | Select | Filter list |
| Tasks | `status` (per task) | Done/Skip/Reopen click | Mutate `tasks.json` |
| Schedule | `selectedDay` (0-6) | Click day in week strip | Filter events list |
| Study | `sub` (string) | Segmented control | Swap panel |
| Photo | `hasImage` (bool) | Drop / browse / discard | Toggle empty state vs before/after |
| Settings | `section` (string) | Left-rail click | Swap right column |
| Onboarding | `step` (0-2) | Next/Back | Swap content + advance progress bar |
| Tweaks | `t.*` | TweaksPanel control | Persist via `__edit_mode_set_keys`; reflect in UI live |
| Header | `vramGB` (number) | Polled from `model_manager.vram_info()` | Switch pill to amber-bg when > 5 GB (never red) |

---

## 5. Files in this bundle

```
design_handoff_noteminds_v1/
├── README.md                   ← you are here
├── APPLY_TO_APP.md             ← step-by-step patches for app.py (fonts, mark, favicon, rename audit)
├── assets/
│   ├── mnemo-mark.svg          ← drop in /static/ for the in-app SVG
│   └── mnemo-favicon.svg       ← drop in /static/ for ui.run(favicon=…)
└── prototype/
    ├── NoteMinds Redesign.html ← the clickable hi-fi prototype (open this in a browser)
    ├── NoteMinds Brand.html    ← brand sheet — logo system, type, color, do/don't
    ├── styles.css              ← design tokens + primitives (port the CSS to NOTEMINDS_HEAD_HTML)
    ├── components.jsx          ← shared React components — Mark, Button, Card, Badge, EmptyState, Sparkline, Modal, Toast
    ├── app.jsx                 ← shell with sidebar nav + tab routing
    ├── onboarding.jsx          ← stepper modal
    ├── tweaks-panel.jsx        ← in-design tweak controls (not for production)
    └── tabs/
        ├── chat.jsx
        ├── add-note.jsx
        ├── search.jsx
        ├── graph.jsx
        ├── tasks.jsx
        ├── schedule.jsx
        ├── study.jsx
        ├── photo.jsx
        ├── sync.jsx
        ├── privacy.jsx
        └── settings.jsx
```

---

## 6. Implementation order (suggested)

1. **Read `APPLY_TO_APP.md` end-to-end.** It maps the design system directly onto `app.py` patches.
2. **Drop the fonts** into `static/fonts/` (curl commands in §2 of that doc). Wire `@font-face`. Confirm DevTools → Network shows zero outbound during reload.
3. **Drop `mnemo-mark.svg` and `mnemo-favicon.svg`** into `static/`. Replace `ui.icon("psychology")` in the header. Set `favicon="static/mnemo-favicon.svg"`.
4. **Update `NOTEMINDS_HEAD_HTML`** with the full design-token set (port `prototype/styles.css` `:root` block + base typography + button overrides).
5. **Per tab, port the layout** from the matching `tabs/*.jsx` file. Use NiceGUI / Quasar widgets — don't try to inline React. Match the structure (PageHead → actions → grid → cards → empty state) row by row.
6. **Onboarding modal** — rebuild `maybe_show_onboarding()` as a 3-step `ui.dialog` using a `step` state. The current version is a single screen; the redesign is a stepper.
7. **Agent name** — `Mnemo` is used consistently across `app.py`, `README.md`, `KAGGLE_WRITEUP.md`, suggestion chips, and dialog text.
8. **Network audit.** DevTools → Network → Disable cache → Reload → click every tab. Every URL must be `localhost:7860`, `/_nm/*`, or `/static/*`. **Any other domain is a regression.**

---

## 7. Things to leave alone

These are working — don't refactor them as part of the visual port:

- `agent.py` intent routing (`_FORCED_TOOL_PATTERNS`) + GBNF grammar enforcement
- `model_manager._llm_lock` concurrency lock — every model call goes through it
- `voice_manager._clean_for_speech` Cyrillic skip + Kokoro pauses
- `quiz_engine.GENERATE_PROMPT` topic enforcement
- `_AUDIO_HISTORY` deque(5) file rotation
- `vector_store` distance cutoff (default 1.3) — the slider in Search just binds to this
- `wifi_sync.mount_api` FastAPI endpoint

---

## 8. Questions for the product owner

Capture these before starting:

1. Pivot to **Mnemo** as product name, or keep **NoteMinds**?
2. Sidebar nav (recommended) or stay with top tabs?
3. Per-card delete in Add Note — soft delete or hard delete from ChromaDB?
4. Edit mode in Graph side panel — does saving update the underlying note in ChromaDB or just the graph metadata?
5. Schedule week-view — Mon-first (current design) or Sun-first?
6. Onboarding replay — visible in header always, or only in Settings?

---

Good luck. Open `prototype/NoteMinds Redesign.html` in any modern browser to interact with the design, and read `APPLY_TO_APP.md` for the patch sequence.

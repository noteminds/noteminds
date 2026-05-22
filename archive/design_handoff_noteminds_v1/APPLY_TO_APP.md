# Applying the brand to NoteMinds (Python / NiceGUI app)

Two files change in your repo: **`app.py`** (the NiceGUI shell) and a new **`static/fonts/`** folder.
Both edits keep the strict offline rule — zero outbound traffic at runtime.

---

## 1. Fonts (one-time, on a connected machine)

Download both families from Google Fonts and drop them into `static/fonts/`.

```powershell
cd C:\Users\iwtlf\Desktop\kaggle\noteminds
mkdir static\fonts
# Plus Jakarta Sans (variable, 400-800)
curl -L -o static\fonts\PlusJakartaSans-Variable.ttf `
  "https://github.com/tokotype/PlusJakartaSans/raw/master/fonts/ttf/PlusJakartaSans%5Bwght%5D.ttf"
# JetBrains Mono (variable, 400-700)
curl -L -o static\fonts\JetBrainsMono-Variable.ttf `
  "https://github.com/JetBrains/JetBrainsMono/raw/master/fonts/variable/JetBrainsMono%5Bwght%5D.ttf"
```

Both are SIL Open Font License 1.1 — no attribution required, free to redistribute.
Commit them. Runtime never fetches anything.

---

## 2. `app.py` — `NOTEMINDS_HEAD_HTML` block

In `app.py` around line 21, add `@font-face` declarations at the top of the style block and swap the `font-family` to start with the brand fonts. NiceGUI auto-serves `static/` at `/static/`, so the paths below resolve to local files.

```python
NOTEMINDS_HEAD_HTML = """
<style>
    @font-face {
        font-family: "Plus Jakarta Sans";
        src: url("/static/fonts/PlusJakartaSans-Variable.ttf") format("truetype-variations");
        font-weight: 400 800;
        font-display: swap;
    }
    @font-face {
        font-family: "JetBrains Mono";
        src: url("/static/fonts/JetBrainsMono-Variable.ttf") format("truetype-variations");
        font-weight: 400 700;
        font-display: swap;
    }

    body, .nicegui-content, .q-page-container, .q-page {
        background: #F5F4ED !important;
        color: #3D3929 !important;
        font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont,
                     "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif !important;
        letter-spacing: -0.011em;
    }
    code, kbd, samp, pre, .nm-mono {
        font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace !important;
    }
    /* ...rest of the existing block unchanged... */
</style>
"""
```

If `font-display: swap` shows a flash of system font on first load (it will), it's harmless — every byte still comes from `/static/`.

---

## 3. The brand mark (Curve · #04)

Replace the existing `psychology` icon in the header with the polished Curve SVG. Three places in `app.py`:

### a. Header (around line 2690 — `main_page`)

```python
# Before:
ui.icon("psychology").classes("text-2xl text-orange-700")

# After:
ui.html('''
<div style="width:30px;height:30px;background:#C96442;border-radius:8px;display:grid;place-items:center;flex-shrink:0">
  <svg viewBox="0 0 64 64" width="21" height="21" aria-hidden="true">
    <path d="M 12 50 L 12 22 Q 12 14 20 14 Q 26 14 30 22 L 32 26 L 34 22 Q 38 14 44 14 Q 52 14 52 22 L 52 50"
          fill="none" stroke="#FDFCF6" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
  </svg>
</div>
''')
```

Pull the SVG into a `BRAND_MARK_SVG` constant at the top of `app.py` so it can be reused (chat avatar, onboarding modal, About card).

### b. Chat assistant name (around line 355)

```python
# Replace:
ui.chat_message(name="Mnemo", ...)
# With:
ui.chat_message(name="Mnemo", avatar=BRAND_MARK_DATA_URL, ...)
```

Where `BRAND_MARK_DATA_URL` is the SVG above wrapped in a `data:image/svg+xml,...` string.

### c. Favicon (in `ui.run(...)` at the bottom)

```python
# Before:
favicon="🧠",
# After:
favicon="static/mnemo-favicon.svg",
```

Save the same SVG to `static/mnemo-favicon.svg`.

---

## 4. Rename audit

Agent name is **Mnemo** throughout — the chat header shows the product wordmark (NoteMinds) in the global bar and the agent name (Mnemo) in the chat bubble.

If you pivot to **Mnemo** as the product, run a global replace `NoteMinds → Mnemo` in `app.py`, `README.md`, `KAGGLE_WRITEUP.md`, the wifi-sync description, and the onboarding dialog text.

---

## 5. Network audit after the change

```text
1. Restart `python app.py`.
2. DevTools → Network → Disable cache → Reload.
3. Click through every tab.
4. The only domains/paths allowed: localhost:7860 (any path), /_nm/*, /static/*.
5. fonts.googleapis.com / fonts.gstatic.com MUST NOT appear.
   If they do — you've still got the prototype's <link> tag somewhere. Remove it.
```

---

## What's in this design project

| File | What |
|---|---|
| `NoteMinds Redesign.html` | Full clickable prototype with all 11 tabs, new logo, new fonts |
| `NoteMinds Brand.html` | Brand sheet — 30 logo explorations + type system + voice + don'ts |
| `components.jsx` | Shared React components, including the `<Mark>` (the hourglass) |
| `styles.css` | Design tokens, fonts, primitives |
| `tabs/*.jsx` | One file per tab |

Curve = Mark #04, polished version. Same SVG ships to `app.py`, the favicon, the chat avatar, the brand sheet hero, and the lockups.

# NoteMinds — Landing Page Brief

> Paste this entire file into Claude (Design mode or general chat with artifacts on) as your prompt. Ask for a **single self-contained `index.html` file** with inline CSS and minimal vanilla JS, no build step.

---

## 0. The ask in one sentence

Design and produce a **single-file `index.html` landing page** for NoteMinds — a Windows desktop app with a local AI assistant for notes — that converts cold visitors into pre-orders ($29 lifetime, launching **June 16, 2026**) and is good enough to pass a Lemon Squeezy KYC review on a fresh domain. The page is a **strict application of the existing NoteMinds brand system** (defined in section 4 below). Do not invent visual style; execute the system.

## 1. Why this exists

LS rejects "under construction" or generic placeholder sites. The page must look like a real product site, not a coming-soon splash. It replaces a Caddy default page within the next 24 hours.

## 2. Hard constraints (do not violate)

- **One file only**: `index.html` with all CSS in `<style>` and all JS inline. No React, no build tooling, no external CSS frameworks. Runs by double-clicking it.
- **External resources allowed**: Google Fonts (Plus Jakarta Sans + JetBrains Mono — see section 4.3), inline SVG (no icon libraries), one Lemon Squeezy checkout link (placeholder for now).
- **Total page weight under 200KB** excluding fonts. Use SVG and CSS — never raster photos.
- **Works in Chrome, Edge, Firefox, Safari** latest two versions.
- **Mobile-first responsive**, breakpoints at 640px and 1024px. Looks great on a 375px iPhone.
- **Accessible**: WCAG 2.1 AA contrast, semantic HTML5, alt text on meaningful SVG, focus-visible on every interactive element, prefers-reduced-motion respected.
- **No tracking, no analytics, no cookies.** Practice what we preach.
- **No email capture** in v1. Single CTA → Lemon Squeezy checkout (placeholder `https://noteminds.lemonsqueezy.com/buy/PLACEHOLDER`).

---

## 4. Brand system (CANONICAL — execute, do not reinterpret)

NoteMinds has a fully defined brand system v1. Below is the slice that applies to the landing page. **Treat every value as a constant.** If something below isn't specified, default to "what the rest of the system would do."

### 4.1 Identity

- **Name:** NoteMinds
- **Domain:** noteminds.app
- **Assistant character name:** Mnemo (the local AI is *named* Mnemo — use this in product copy where you refer to the assistant by name, e.g. "Ask Mnemo")
- **One tagline, exactly:** `Local AI for your notes.` Do not pad with adjectives. Do not invent alternates. This is the tagline, full stop.
- **Optional secondary descriptors (use sparingly, never strung together):** "Offline by design.", "100% local.", "0 cloud."

### 4.2 Color tokens

Six tokens carry the whole product. Do not introduce new colors.

| Token | Hex | Role |
|---|---|---|
| `--coral` | `#C96442` | Primary — the one thing that matters most on a page (CTAs, key emphasis, mark) |
| `--coral-deep` | `#A04D31` | Coral hover/pressed |
| `--coral-soft` | `rgba(201,100,66,0.10)` | Tinted backgrounds, callouts |
| `--cream` | `#F5F4ED` | Page background |
| `--bg-2` | `#FAF8F1` | Secondary surface |
| `--paper` | `#FFFFFF` | Cards, elevated surfaces |
| `--ink` | `#3D3929` | Primary text |
| `--ink-2` | `#6E6855` | Body text on cards |
| `--ink-3` | `#857F70` | Secondary / captions |
| `--ink-4` | `#B5AE9C` | Disabled / faintest |
| `--border` | `#ECEAE0` | Default border |
| `--border-2` | `#E0DCCC` | Stronger border |
| `--success` | `#15803D` | **Status only — never decoration** |
| `--warn` | `#B45309` | **Status only — never decoration** |

**The page is LIGHT MODE.** Cream background, ink type, coral accent. No dark mode toggle in v1. (System has a dark editorial surface `#2A261C` but it's used for code blocks only on this page.)

### 4.3 Typography

Two families, both self-hosted in production. For this landing, load from Google Fonts via `<link>` (one-time use; we'll self-host later).

- **Display & UI:** `Plus Jakarta Sans` — weights 400 / 500 / 600 / 700 / 800
- **Mono:** `JetBrains Mono` — weights 400 / 500. **Reserved for:** endpoint URLs, hex codes, distance scores, VRAM readouts, timestamps, file paths, eyebrow/label microcopy. Never for body or headings.

System fallback:
```
font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
```

Base body: `font-feature-settings: "ss01", "ss02"; letter-spacing: -0.011em; line-height: 1.5; -webkit-font-smoothing: antialiased;`

### 4.4 Type scale (use these exact values — no other sizes)

| Role | Size / Line | Weight | Letter-spacing | Notes |
|---|---|---|---|---|
| Display (hero only) | 56 / 60 | 800 | −0.04em | Wordmark + hero headline |
| H1 | 36 / 42 | 700 | −0.03em | Section opener |
| H2 | 24 / 29 | 700 | −0.025em | Subsection |
| H3 | 18 / 23 | 600 | −0.02em | Card titles |
| Body | 14.5 / 22.5 | 400 | −0.011em | Default text |
| Small | 12 / 18 | 500 | −0.01em | Captions, microcopy |
| Label | 11 | 600 | +0.08em UPPERCASE | Eyebrows, tags — usually `--coral` |
| Mono | 13 / variable | 500 | n/a | JetBrains Mono only |

**Mobile:** scale Display down to ~40px, H1 to ~28px. Everything else unchanged.

### 4.5 The mark

The NoteMinds mark is a **coral rounded square** containing an abstract glyph.

- Canvas: 64 × 64
- Corner radius: 14px (on the 64 canvas; scale proportionally — at 32px use 7px, at 16px use 3px, at 22px use 6px)
- Background: `--coral`
- Glyph: cream (`--cream`)
- **Use this glyph (the "Pulse M" from the brand system):**

```svg
<svg viewBox="0 0 64 64" width="100%" height="100%">
  <path d="M 12 50 L 12 16 L 22 16 L 32 32 L 42 16 L 52 16 L 52 50"
        fill="none" stroke="#F5F4ED" stroke-width="6" stroke-linecap="square" stroke-linejoin="miter"/>
  <circle cx="32" cy="44" r="4" fill="#F5F4ED"/>
</svg>
```

Wrap that SVG inside a `--coral` rounded-square div. **Do not modify the glyph.** Use it everywhere you need the mark — header logo, hero, favicon, footer.

### 4.6 Lockups

Use the **horizontal lockup** in the nav: mark (44px) + wordmark `NoteMinds` (Plus Jakarta Sans 700, 22px, `--ink`) + optional faint `/ local AI` after a 14px gap (500 weight, `--ink-3`).

Use the **stacked lockup** in the hero or footer if needed: mark (72px) + `NoteMinds` (700, 18px) + tag `OFFLINE BY DESIGN` (mono, 11px, `--ink-3`, +0.06em, uppercase).

### 4.7 Voice — *the most important section*

> **Senior chief of staff briefing an executive. Direct. Useful. No apologies, no enthusiasm, no decorative Unicode. The product is calm because the assistant is calm.**

**Do:**
- "Note saved."
- "Couldn't reach the model. Check that `app.py` is running."
- "Hi, I'm Mnemo — your local AI assistant. Try one of the prompts below, or paste a note in **Add Note** to get started."

**Don't:**
- "Yay, your note is saved! Great job capturing your thoughts."
- "Hey there! Welcome to NoteMinds, I'm so glad you're here! Let's get started on your AI journey together."
- "Oh no, something went wrong! Don't worry though, we'll figure it out together."

Hard rules for the landing copy:
- No exclamation marks. None.
- No "revolutionary," "game-changing," "powerful," "magical," "amazing," "blazing-fast," "AI-powered" hype words.
- No emoji. Anywhere. Not in headings, not in feature bullets, not in microcopy.
- Checkmarks: use a small inline coral SVG (`<svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="3" fill="none" stroke-linecap="round"><path d="M5 12l5 5L20 7"/></svg>`), not `✓` or `✅`.
- Arrows: use `→` (real Unicode arrow) sparingly, only on CTA labels.
- Numbers as numerals (`$29`, `30 days`).
- Sentence case for headings. Oxford commas.

### 4.8 What NOT to do (these break the system)

- **Don't recolor the mark.** Coral on cream, cream on coral, ink on cream. That's the whole set.
- **No gradients.** Flat color only. Gradients read as AI slop.
- **No emoji.**
- **Don't substitute the wordmark font.** Plus Jakarta Sans 700. If it fails to load, fall back to system stack — never substitute another display font.
- **Don't change the mark silhouette.** 14px-radius square. Not a circle. Not a hexagon.
- **Don't rotate the mark.** Always upright.
- **No glows or drop-shadows on type.** For emphasis use weight or size.
- **Don't pad the wordmark with adjectives.**
- **`--success` and `--warn` are status colors, not decoration.** Don't use them in marketing copy or feature highlights.

---

## 5. Page structure

### 5.1 Sticky top nav (64px)
- Left: horizontal lockup (mark 32px + `NoteMinds` wordmark 18px 700)
- Right: text links — `Features`, `Privacy`, `Pricing`, `FAQ` (Plus Jakarta 500, 14px, `--ink-2`, hover → `--ink`) — and the primary button **`Pre-order $29 →`**
- Background: `--cream` with `backdrop-filter: blur(12px) saturate(180%)` and 1px bottom border `--border` once scrolled past hero
- Collapses to lockup + button only below 640px

### 5.2 Hero
- **Eyebrow** (label style — mono 11px 500 uppercase +0.08em, `--coral`): `LAUNCHING JUNE 16, 2026 · WINDOWS`
- **H1** (display scale, 56/60 800 -0.04em, `--ink`):
  `The notebook that thinks on your machine.`
- **Subhead** (18px 400 -0.015em, `--ink-2`, max-width 540px):
  `NoteMinds runs a local language model on your own hardware. Chat with your notes, search by meaning, transcribe meetings — without sending a single byte to anyone's cloud.`
- **Primary CTA** (coral filled button, Plus Jakarta 600 15px, padding 14×24, border-radius 10px, subtle shadow `0 1px 2px rgba(201,100,66,0.25)`):
  `Pre-order $29 lifetime →`
- **Secondary text link below CTA** (small 12px 500, `--ink-3`): `One-time payment. 30-day refund. Free updates for life.`
- **Right side / below on mobile**: A stylized SVG mockup of the app window — paper-white surface (`--paper`), 1px `--border` frame, 24px border-radius, soft shadow `0 12px 32px rgba(61,57,41,0.06)`. Inside, sketch: titlebar with 3 traffic-light dots in `--ink-4`, a left sidebar (220px) with 4 stacked note rows (mono labels in `--ink-3`), main pane with a faked note (3 lines of ink-2 rectangles), and on the right a chat panel docked — show one Mnemo bubble (`--paper` bg, `--border`, with the coral mark as 28px avatar) and one user bubble (`--coral` bg, cream text), exactly mirroring the brand sheet's in-context demo.

### 5.3 The problem (short, 2-3 sentences)
Centered, H2 scale:
> Every AI notes app today ships your private thoughts to someone else's server. Every subscription bills you forever for software you don't own. NoteMinds is the other path.

### 5.4 How it works — 3 column row
Each column: 44px coral-mark-style icon tile (rounded square, but `--bg-2` background with `--coral` glyph instead of cream-on-coral), H3 title, 1-2 lines body.

1. **Install** — One installer. No account. NoteMinds detects your CPU and GPU and picks the right local model automatically.
2. **Write** — Markdown, folders, tags, attachments. Import from Obsidian, Notion, Apple Notes, and plain text.
3. **Ask** — Chat with your notebook. Find a half-remembered idea from six months ago. Summarize today's meetings. All on your machine.

### 5.5 Features grid (2 columns desktop, 1 column mobile, 6 items)
Each: small inline coral SVG icon (24px, stroke-only style), H3 title, one-sentence body.

- **Offline-first AI** — Local LLM via llama.cpp. Notes never touch a network.
- **Semantic search** — Find ideas, not keywords. On-device embeddings.
- **Meeting transcription** — Whisper runs locally. Record, transcribe, summarize without uploading.
- **Voice in, voice out** — Kokoro TTS reads your notes aloud. Hands-free review.
- **Bring your own model** — Phi, Qwen, Gemma, or any GGUF. Swap models in two clicks.
- **Source available** — FSL-1.1-ALv2 on GitHub. Becomes Apache 2.0 two years after each release.

### 5.6 Privacy promise (full-width callout)
Background: `--coral-soft` (the rgba coral 10%). Border: 1px `--coral-soft`, left-border 3px `--coral`. Padding 48px. Inside, H2 + a 3-item ordered list with mono labels:

> **Three things NoteMinds will never do.**
>
> `01` Send your notes anywhere.
> `02` Phone home with usage data.
> `03` Hold your data hostage behind a subscription.
>
> Your `.noteminds` folder is plain files on your disk. Delete the app tomorrow and your notes still open in any text editor.

(The `01 02 03` are JetBrains Mono 500, `--coral`, with 0.08em tracking. The list is not actually `<ol>`-numbered; the mono markers are part of the layout.)

### 5.7 Pricing (single centered card)
- Card: `--paper` background, 1px `--border`, 24px border-radius, padding 48px, max-width 480px, soft shadow.
- Top: eyebrow `LIFETIME LICENSE` (label style, coral)
- Big number: `$29` (Display scale, 800, `--ink`)
- Below price (small, `--ink-3`): `One-time · One device per purchase · Free updates`
- Divider: 1px `--border`
- Bullet list with small coral check SVGs:
  - All features unlocked
  - Free updates for life
  - 30-day money-back guarantee — no questions asked
  - Source code available on GitHub
- Big CTA button: `Pre-order now →`
- Below button (12px, `--ink-3`): `Launches Tuesday, June 16, 2026. You'll receive a download link by email the moment it goes live.`

### 5.8 FAQ (accordion, 6 items, native `<details>`)
Each `<summary>` is Plus Jakarta 600 17px `--ink` with a coral `+` indicator that rotates to `×` when open. Open state reveals body in 14.5px 400 `--ink-2`. Animate `max-height` only, no transform.

1. **Will it run on my laptop?** — If your machine has 8 GB of RAM and runs Windows 10 or 11, yes. NoteMinds detects your hardware on first launch and picks the right model. Faster machines get larger models.
2. **Is it really offline?** — Yes. After installation you can pull the network cable and everything keeps working — notes, AI chat, search, transcription. The only network call NoteMinds makes is the one-time license check at first launch and an optional update check you can disable.
3. **What about Mac and Linux?** — Windows first. Mac is on the roadmap for late 2026. Linux is community-supported via the open-source build.
4. **What does "source available" mean?** — The full source is on GitHub under the Functional Source License. You can read it, audit it, modify it for personal use, and contribute fixes. It becomes Apache 2.0 automatically two years after each release.
5. **Why one-time payment instead of a subscription?** — Because software you paid for should keep working forever. Subscriptions exist when there's an ongoing server cost. NoteMinds has no server.
6. **What if I don't like it?** — Email within 30 days and you get a refund. No forms, no exit survey.

### 5.9 Footer (slim, single row on desktop)
- Left: tiny lockup (mark 22px + wordmark 14px 700) — small 12px `--ink-3`: `© 2026 NoteMinds`
- Center: links `GitHub`, `License`, `Privacy`, `Contact` (mailto:hello@noteminds.app) — all 12px 500 `--ink-3`, hover `--ink`
- Right: mono 11px `--ink-3` `OFFLINE BY DESIGN · 100% LOCAL · 0 CLOUD`

---

## 6. Interaction details

- Smooth scroll for anchor links.
- CTA hover: `translateY(-1px)` + shadow grows slightly. No color change.
- FAQ accordion: native `<details>`/`<summary>`, animate `max-height` 200ms ease.
- `prefers-reduced-motion`: kill all transitions and the hero mockup's subtle parallax.
- Focus rings: 2px `--coral` outline with 2px offset on every focusable element.

## 7. SEO / meta

```html
<title>NoteMinds — Local AI for your notes</title>
<meta name="description" content="A Windows note-taking app with a local AI assistant. Chat with your notes, search by meaning, transcribe meetings — entirely on your machine. $29 lifetime, launching June 16, 2026.">
<meta property="og:title" content="NoteMinds — Local AI for your notes">
<meta property="og:description" content="The notebook that thinks on your machine.">
<meta property="og:url" content="https://noteminds.app">
<meta property="og:type" content="website">
<meta name="theme-color" content="#F5F4ED">
<link rel="canonical" href="https://noteminds.app/">
<link rel="icon" type="image/svg+xml" href='data:image/svg+xml;utf8,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="%23C96442"/><path d="M 12 50 L 12 16 L 22 16 L 32 32 L 42 16 L 52 16 L 52 50" fill="none" stroke="%23F5F4ED" stroke-width="6" stroke-linecap="square"/><circle cx="32" cy="44" r="4" fill="%23F5F4ED"/></svg>'>
```

## 8. Deliverable

A single `index.html` file. The file will be served from the web root at `noteminds.app`.

## 9. What I'll do after you produce the file

- Swap the `PLACEHOLDER` checkout URL after Lemon Squeezy KYC clears.
- Add a real OG image (rendered app screenshot) before launch day.
- Replace the SVG mockup with a real screenshot once the UI is locked.

**Do not add features beyond this brief.** No newsletter modal, no chat widget, no "as seen on" logo bar, no testimonials, no blog teaser, no scroll-triggered animations beyond the nav backdrop. Execute the brand system, ship the spec, nothing more.

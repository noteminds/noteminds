"""
Visual theme: brand mark + global CSS injected into the document head.

Moved verbatim from app.py to keep app.py small. The data-URL form of the
brand mark is exported for any place that needs an <img src=...> tag.
"""
import urllib.parse


# ── Brand mark (Curve M #04 — see design_handoff_noteminds_v1/README.md §1) ─

BRAND_MARK_SVG = """<svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" aria-label="NoteMinds" role="img">
  <rect width="64" height="64" rx="14" fill="#C96442"/>
  <path d="M 12 50 L 12 22 Q 12 14 20 14 Q 26 14 30 22 L 32 26 L 34 22 Q 38 14 44 14 Q 52 14 52 22 L 52 50"
        fill="none" stroke="#FDFCF6" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

BRAND_MARK_DATA_URL = "data:image/svg+xml;utf8," + urllib.parse.quote(BRAND_MARK_SVG)

BRAND_MARK_DATA_URL = "data:image/svg+xml;utf8," + urllib.parse.quote(BRAND_MARK_SVG)


# ── Global CSS (NoteMinds design tokens — design_handoff_noteminds_v1) ──────

NOTEMINDS_HEAD_HTML = """
<style>
    /* Self-hosted fonts — every byte stays local */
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

    /* Design tokens (mirrors prototype/styles.css :root) */
    :root {
        --nm-bg: #F5F4ED;
        --nm-bg-elev: #FFFFFF;
        --nm-bg-soft: #FAF8F1;
        --nm-text: #3D3929;
        --nm-text-2: #6E6855;
        --nm-text-3: #857F70;
        --nm-text-4: #B5AE9C;
        --nm-border: #ECEAE0;
        --nm-border-strong: #E0DCCC;
        --nm-accent: #C96442;
        --nm-accent-soft: rgba(201,100,66,0.10);
        --nm-accent-softer: rgba(201,100,66,0.05);
        --nm-accent-border: rgba(201,100,66,0.20);
        --nm-success: #15803D;
        --nm-success-bg: #DCFCE7;
        --nm-warn: #B45309;
        --nm-warn-bg: #FEF3C7;
        --nm-danger: #B91C1C;
        --nm-danger-bg: #FEE2E2;
        --nm-info: #1D4ED8;
        --nm-info-bg: #DBEAFE;
        --nm-radius: 14px;
        --nm-radius-sm: 10px;
        --nm-shadow-sm: 0 1px 2px rgba(61,57,41,0.04);
        --nm-shadow-md: 0 2px 8px rgba(61,57,41,0.06);
        --nm-shadow-lg: 0 12px 32px rgba(61,57,41,0.12);
    }

    /* Body / page base */
    body, .nicegui-content, .q-page-container, .q-page {
        background: var(--nm-bg) !important;
        color: var(--nm-text) !important;
        font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont,
                     "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif !important;
        letter-spacing: -0.011em;
        font-size: 14px;
        line-height: 1.5;
        -webkit-font-smoothing: antialiased;
        -moz-osx-font-smoothing: grayscale;
    }
    /* Kill NiceGUI's default page padding so the shell starts flush against
       the header (otherwise q-page/q-pa-md leaves a ~16px gap below it). */
    .q-page-container, .q-page, .nicegui-content {
        padding: 0 !important;
        margin: 0 !important;
        gap: 0 !important;
    }
    .nicegui-content { min-height: calc(100vh - 56px); }
    h1, h2, h3, h4 { letter-spacing: -0.02em; margin: 0; font-weight: 600; color: var(--nm-text); }
    code, kbd, samp, pre, .nm-mono {
        font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace !important;
    }

    /* ── Header (sticky, white, 1 px bottom border) ── */
    .q-header { background: var(--nm-bg-elev) !important; border-bottom: 1px solid var(--nm-border); box-shadow: none !important; }
    .nm-header {
        background: var(--nm-bg-elev);
        border-bottom: 1px solid var(--nm-border);
        padding: 12px 24px;
        display: flex; align-items: center; gap: 12px;
        position: sticky; top: 0; z-index: 30;
    }
    .nm-header__brand { display: flex; align-items: center; gap: 10px; }
    .nm-header__logo {
        width: 30px; height: 30px;
        display: grid; place-items: center;
        background: var(--nm-accent);
        border-radius: 8px;
        color: white;
        flex-shrink: 0;
    }
    .nm-header__logo svg { display: block; }
    .nm-header__title { font-weight: 600; font-size: 16px; color: var(--nm-text); }
    .nm-header__sub { color: var(--nm-text-3); font-size: 13px; }
    .nm-header__divider { color: var(--nm-text-4); margin: 0 2px; }

    /* ── Status pills (OFFLINE / VRAM) ── */
    .nm-pill {
        display: inline-flex; align-items: center; gap: 6px;
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.05em;
        text-transform: uppercase;
    }
    .nm-pill--offline { background: var(--nm-success-bg); color: var(--nm-success); }
    .nm-pill--vram { background: #F1EFE6; color: var(--nm-text-2); letter-spacing: 0.02em; text-transform: none; font-weight: 500; }
    .nm-pill--vram.is-warn { background: var(--nm-warn-bg); color: var(--nm-warn); }
    .nm-pill--vram::before {
        content: "";
        width: 6px; height: 6px;
        background: currentColor;
        border-radius: 50%;
        opacity: 0.7;
    }
    /* Legacy alias used by status_chip — same visual treatment as .nm-pill--offline */
    .nm-offline-pill {
        display: inline-flex; align-items: center;
        background: var(--nm-success-bg) !important;
        color: var(--nm-success) !important;
        font-weight: 600;
        letter-spacing: 0.05em;
        font-size: 11px;
        padding: 4px 10px;
        border-radius: 999px;
        text-transform: uppercase;
    }

    /* ── Shell (sidebar + main) ── */
    .nm-shell { display: grid; grid-template-columns: 220px 1fr; min-height: calc(100vh - 56px); width: 100%; }
    .nm-sidebar {
        background: var(--nm-bg-elev);
        border-right: 1px solid var(--nm-border);
        padding: 16px 10px;
        display: flex; flex-direction: column;
        gap: 2px;
        position: sticky;
        top: 56px;
        align-self: start;
        height: calc(100vh - 56px);
        overflow-y: auto;
    }
    .nm-sidebar__group { font-size: 11px; color: var(--nm-text-4); text-transform: uppercase; letter-spacing: 0.08em; padding: 12px 10px 4px; font-weight: 600; }
    /* Sidebar items: rendered as Quasar flat buttons but coerced to the
       prototype's plain <button class="nm-sidebar__item"> look. The !important
       rules win the cascade fight against Quasar's q-btn color/bg internals. */
    .nm-sidebar__item.q-btn {
        display: flex !important; align-items: center; gap: 10px;
        padding: 8px 10px !important;
        border-radius: 8px !important;
        font-size: 13px !important;
        color: var(--nm-text-2) !important;
        background: transparent !important;
        width: 100%;
        text-align: left;
        font-weight: 500 !important;
        text-transform: none !important;
        letter-spacing: -0.01em;
        line-height: 1.3;
        min-height: 36px !important;
        box-shadow: none !important;
    }
    .nm-sidebar__item.q-btn .q-btn__content {
        justify-content: flex-start !important;
        flex-wrap: nowrap !important;
        gap: 10px;
        width: 100%;
    }
    .nm-sidebar__item.q-btn:hover { background: var(--nm-bg-soft) !important; color: var(--nm-text) !important; }
    .nm-sidebar__item.q-btn.is-active {
        background: var(--nm-accent-soft) !important;
        color: var(--nm-accent) !important;
    }
    .nm-sidebar__item.q-btn .q-focus-helper { display: none !important; }
    .nm-sidebar__item .material-icons { color: inherit !important; font-size: 18px; flex-shrink: 0; }
    .nm-sidebar__count {
        margin-left: auto;
        font-size: 11px;
        background: rgba(0,0,0,0.04);
        padding: 1px 7px;
        border-radius: 999px;
        color: var(--nm-text-3);
        font-weight: 600;
    }
    .nm-sidebar__item.q-btn.is-active .nm-sidebar__count { background: rgba(201,100,66,0.15); color: var(--nm-accent); }
    .nm-sidebar__footer {
        margin-top: auto;
        border-top: 1px solid var(--nm-border);
        padding: 12px 8px;
        font-size: 11px;
        color: var(--nm-text-3);
        display: flex; align-items: center; gap: 8px;
    }
    .nm-main { padding: 24px 40px; min-width: 0; width: 100%; overflow-x: hidden; }
    .nm-content { max-width: 1280px; margin: 0 auto; width: 100%; overflow-x: hidden; }
    /* Quasar's tab_panels / tab_panel add 16 px padding + a white card-like
       background. Strip both so every tab fills .nm-content uniformly. */
    .nm-content .q-tab-panels,
    .nm-content .q-panel-parent,
    .nm-content .q-tab-panel {
        background: transparent !important;
        padding: 0 !important;
        box-shadow: none !important;
        width: 100% !important;
    }
    .nm-content .q-tab-panel > .nicegui-column,
    .nm-content .q-tab-panel > .nicegui-row {
        width: 100% !important;
        max-width: 100% !important;
    }
    /* Every direct child of a tab panel (PageHead, .nm-card, .nm-stats-grid,
       columns, rows, …) stretches to the full width of .nm-content so the
       working area doesn't leave dead space on the right. */
    .nm-content .q-tab-panel > * {
        width: 100% !important;
        max-width: 100% !important;
        box-sizing: border-box;
    }
    /* Top-level Quasar wrappers Vue inserts between q-tab-panel and our content */
    .nm-content .q-tab-panel,
    .nm-content .q-tab-panel > .q-panel,
    .nm-content .q-tab-panel > .q-panel > .q-tab-panel {
        display: flex;
        flex-direction: column;
        width: 100% !important;
        max-width: 100% !important;
    }
    /* Top-level NiceGUI columns/rows (direct children of a tab panel) stretch
       to the full working width. Nested ones keep their natural sizing so
       horizontal layouts inside cards don't get force-stretched. */
    .nm-content .q-tab-panel > .nicegui-column,
    .nm-content .q-tab-panel > .nicegui-row {
        width: 100%;
        max-width: 100%;
    }
    /* Columns that explicitly opt-in via .w-full keep stretching everywhere */
    .nm-content .q-tab-panel .nicegui-column.w-full,
    .nm-content .q-tab-panel .nicegui-row.w-full {
        width: 100%;
        max-width: 100%;
    }
    /* Chat bubble column — content-sized, capped at 65 % so it shrinks for
       short replies but never crosses past the right side; opposite margin
       keeps the assistant/user visual distinction obvious. */
    #nm-chat-area .nicegui-column.nm-bubble-col {
        width: auto !important;
        max-width: 65% !important;
        flex: 0 1 auto !important;
        align-items: flex-start !important;
    }
    /* Primitive containers — make them full-width by default so we don't have
       to repeat .style("width:100%") on every ui.element("div").classes("nm-card") */
    .nm-content .nm-card,
    .nm-content .nm-page-head,
    .nm-content .nm-empty,
    .nm-content .nm-stats-grid,
    .nm-content .nm-zero-card {
        width: 100%;
        box-sizing: border-box;
    }
    /* Inside the chat stream, every direct child (each ui.html or ui.row that
       hosts a bubble) must span the chat-area width so flex-end / max-width
       work against the real horizontal extent. */
    #nm-chat-area > * { width: 100%; box-sizing: border-box; }
    #nm-chat-area .nicegui-html { width: 100%; display: block; }
    /* NiceGUI's ui.html wrapper is content-sized by default — make it
       transparent for layout so the inner .nm-empty / .nm-card / .nm-zero-card
       can actually be full-width. */
    .nm-content .nicegui-html:has(> .nm-empty),
    .nm-content .nicegui-html:has(> .nm-card),
    .nm-content .nicegui-html:has(> .nm-zero-card),
    .nm-content .nicegui-html:has(> .nm-stats-grid),
    .nm-content .nicegui-html:has(> .nm-page-head) {
        width: 100%;
        display: block;
    }
    /* NiceGUI's ui.column adds items-start by default; override for bubble
       columns so the bubble bg div stretches to its parent's width. */
    #nm-chat-area .nicegui-column.items-stretch { align-items: stretch !important; }
    /* Compact markdown inside chat bubbles — Prose defaults add huge vertical
       gaps between <p>, <ul>, <li>, making the welcome bubble feel sparse. */
    .nm-bubble p { margin: 0 0 6px 0; }
    .nm-bubble p:last-child { margin-bottom: 0; }
    .nm-bubble ul, .nm-bubble ol { margin: 4px 0 6px 0; padding-left: 20px; }
    .nm-bubble li { margin: 2px 0; }
    .nm-bubble li > p { margin: 0; }
    .nm-bubble .nicegui-markdown { line-height: 1.55; }
    .nm-bubble .nicegui-markdown > *:first-child { margin-top: 0; }
    .nm-bubble .nicegui-markdown > *:last-child { margin-bottom: 0; }

    /* ── Page head ── */
    .nm-page-head { display: flex; align-items: flex-end; gap: 16px; margin-bottom: 24px; }
    .nm-page-head__text { flex: 1; min-width: 0; }
    .nm-page-head__title { font-size: 24px; font-weight: 700; line-height: 1.2; letter-spacing: -0.025em; color: var(--nm-text); }
    .nm-page-head__sub { color: var(--nm-text-3); font-size: 13px; margin-top: 4px; }
    .nm-page-head__actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }

    /* ── Cards ── */
    .nm-card {
        background: var(--nm-bg-elev);
        border: 1px solid var(--nm-border);
        border-radius: var(--nm-radius);
        box-shadow: var(--nm-shadow-sm);
        transition: box-shadow 200ms ease, border-color 200ms ease;
    }
    .nm-card:hover { box-shadow: var(--nm-shadow-md); }
    .nm-related-row:hover { background: var(--nm-bg-soft) !important;
        border-color: var(--nm-accent-border) !important; }
    .nm-card--flat { box-shadow: none; }
    .nm-card__body { padding: 16px; }
    .nm-card__body--lg { padding: 20px; }
    /* Quasar cards inherit the design-token treatment */
    .q-card {
        background: var(--nm-bg-elev);
        border: 1px solid var(--nm-border);
        border-radius: var(--nm-radius);
        box-shadow: var(--nm-shadow-sm);
        transition: box-shadow 200ms ease;
    }
    .q-card:hover { box-shadow: var(--nm-shadow-md); }

    /* ── Buttons ── */
    .nm-btn {
        display: inline-flex; align-items: center; gap: 8px;
        padding: 8px 14px;
        border-radius: var(--nm-radius-sm);
        font-size: 13px;
        font-weight: 600;
        letter-spacing: -0.01em;
        border: 1px solid transparent;
        cursor: pointer;
        transition: all 140ms ease;
        background: transparent;
        color: var(--nm-text-2);
        white-space: nowrap;
    }
    .nm-btn:hover { background: var(--nm-bg-soft); color: var(--nm-text); }
    .nm-btn--primary { background: var(--nm-accent); color: white; box-shadow: 0 1px 2px rgba(201,100,66,0.25); }
    .nm-btn--primary:hover { background: #B5573A; color: white; }
    .nm-btn--secondary { background: var(--nm-accent-soft); color: var(--nm-accent); }
    .nm-btn--secondary:hover { background: var(--nm-accent-border); color: var(--nm-accent); }
    .nm-btn--ghost { color: var(--nm-accent); }
    .nm-btn--ghost:hover { background: var(--nm-accent-soft); color: var(--nm-accent); }
    .nm-btn--danger { color: var(--nm-danger); }
    .nm-btn--danger:hover { background: var(--nm-danger-bg); color: var(--nm-danger); }
    .nm-btn--sm { padding: 5px 10px; font-size: 12px; gap: 6px; border-radius: 8px; }
    .nm-btn--icon { padding: 6px; gap: 0; }
    .nm-btn[disabled] { opacity: 0.45; pointer-events: none; }

    /* Quasar primary CTA tuning */
    .q-btn { text-transform: none; letter-spacing: -0.01em; font-weight: 600; border-radius: var(--nm-radius-sm); }

    /* ── Inputs ── */
    .q-field--outlined .q-field__control {
        background: var(--nm-bg-elev) !important;
        border-radius: var(--nm-radius-sm) !important;
    }
    .q-field--outlined .q-field__control:before { border-color: var(--nm-border-strong) !important; }
    .q-field--focused .q-field__control:after { border-color: var(--nm-accent) !important; }
    .q-field__native, .q-field__input { color: var(--nm-text) !important; }
    .nm-input, .nm-textarea, .nm-select {
        width: 100%;
        padding: 10px 12px;
        background: var(--nm-bg-elev);
        border: 1px solid var(--nm-border-strong);
        border-radius: var(--nm-radius-sm);
        color: var(--nm-text);
        font-size: 14px;
        outline: none;
        transition: border-color 140ms ease, box-shadow 140ms ease;
    }
    .nm-input:focus, .nm-textarea:focus, .nm-select:focus {
        border-color: var(--nm-accent);
        box-shadow: 0 0 0 3px var(--nm-accent-soft);
    }
    .nm-textarea { resize: vertical; min-height: 120px; line-height: 1.55; }

    /* ── Badges / chips ── */
    .nm-badge {
        display: inline-flex; align-items: center; gap: 4px;
        padding: 2px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.01em;
    }
    .nm-badge--accent { background: var(--nm-accent-soft); color: var(--nm-accent); }
    .nm-badge--success { background: var(--nm-success-bg); color: var(--nm-success); }
    .nm-badge--warn { background: var(--nm-warn-bg); color: var(--nm-warn); }
    .nm-badge--danger { background: var(--nm-danger-bg); color: var(--nm-danger); }
    .nm-badge--info { background: var(--nm-info-bg); color: var(--nm-info); }
    .nm-badge--neutral { background: #F1EFE6; color: var(--nm-text-2); }
    .nm-badge--dot::before { content: ""; width: 6px; height: 6px; background: currentColor; border-radius: 50%; }

    .nm-chip {
        display: inline-flex; align-items: center; gap: 6px;
        padding: 5px 12px;
        border-radius: 999px;
        background: var(--nm-bg-elev);
        border: 1px solid var(--nm-border-strong);
        font-size: 12px;
        color: var(--nm-text-2);
        cursor: pointer;
        transition: all 140ms ease;
        font-weight: 500;
    }
    .nm-chip:hover { border-color: var(--nm-accent); color: var(--nm-accent); }
    .nm-chip--accent {
        background: var(--nm-accent-soft);
        color: var(--nm-text-2);
        border-color: var(--nm-accent-border);
    }
    .nm-chip--accent:hover { background: var(--nm-accent-border); color: var(--nm-accent); }

    /* Legacy suggestion chip alias (chat tab uses this) */
    .nm-suggestion {
        background: var(--nm-accent-soft);
        color: var(--nm-text-2);
        border-radius: 999px;
        padding: 5px 12px;
        font-size: 12px;
        font-weight: 500;
        transition: all 140ms ease;
        cursor: pointer;
        border: 1px solid var(--nm-accent-border);
    }
    .nm-suggestion:hover { background: var(--nm-accent-border); color: var(--nm-accent); }

    /* Slash-command palette item */
    .nm-slash-item { transition: background 120ms ease; }
    .nm-slash-item:hover { background: var(--nm-accent-soft); }

    /* ── Chat bubbles (Mnemo vs user) — prototype renders bubbles via inline
       styles in chat.jsx; the q-message-text overrides below only apply if
       a tab still uses NiceGUI's ui.chat_message. ── */
    .q-message-text--sent {
        background: var(--nm-accent) !important;
        color: #FFFFFF !important;
        border-radius: 14px !important;
    }
    .q-message-text:not(.q-message-text--sent) {
        background: var(--nm-bg-elev) !important;
        color: var(--nm-text) !important;
        border: 1px solid var(--nm-border) !important;
        border-radius: 14px !important;
        box-shadow: var(--nm-shadow-sm);
    }
    .q-message-name { color: var(--nm-text-3) !important; font-weight: 500; }

    /* ── Empty state ── */
    .nm-empty {
        text-align: center;
        padding: 56px 24px;
        border: 1px dashed var(--nm-border-strong);
        border-radius: var(--nm-radius);
        background: var(--nm-bg-soft);
    }
    .nm-empty__icon { color: #D6CFB8; margin-bottom: 12px; }
    .nm-empty__title { font-size: 15px; font-weight: 600; color: var(--nm-text); }
    .nm-empty__hint { color: var(--nm-text-3); font-size: 13px; margin-top: 6px; }
    .nm-empty__example {
        display: inline-block;
        margin-top: 14px;
        padding: 6px 12px;
        background: var(--nm-bg-elev);
        border: 1px solid var(--nm-border);
        border-radius: 8px;
        font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 12px;
        color: var(--nm-text-2);
    }

    /* ── Stats grid ── */
    .nm-stats-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0,1fr));
        gap: 12px;
    }
    @media (min-width: 720px) {
        .nm-stats-grid { grid-template-columns: repeat(4, minmax(0,1fr)); }
        .nm-stats-grid--5 { grid-template-columns: repeat(5, minmax(0,1fr)); }
    }
    .nm-stat {
        background: var(--nm-bg-elev);
        border: 1px solid var(--nm-border);
        border-radius: var(--nm-radius);
        padding: 14px 16px;
    }
    .nm-stat__label { font-size: 11px; color: var(--nm-text-3); text-transform: uppercase; letter-spacing: 0.08em; font-weight: 600; }
    .nm-stat__value { font-size: 22px; font-weight: 600; color: var(--nm-text); margin-top: 4px; letter-spacing: -0.02em; }
    .nm-stat__delta { font-size: 11px; color: var(--nm-text-3); margin-top: 4px; }

    /* ── Utilities ── */
    .nm-hidden { display: none !important; }
    .nm-graph-empty { display: flex; }
    .nm-graph-empty.nm-hidden { display: none !important; }

    /* ── Category swatches ── */
    .nm-cat--idea { color: #1D4ED8; background: #DBEAFE; }
    .nm-cat--task { color: var(--nm-accent); background: var(--nm-accent-soft); }
    .nm-cat--meeting { color: #6D28D9; background: #EDE9FE; }
    .nm-cat--reference { color: var(--nm-text-2); background: #F1EFE6; }
    .nm-cat--study { color: #047857; background: #D1FAE5; }
    .nm-cat--personal { color: #B45309; background: var(--nm-warn-bg); }

    /* ── Pulsing accent dot (chat streaming + onboarding) ── */
    .nm-pulse-dot {
        width: 10px; height: 10px;
        border-radius: 50%;
        background: var(--nm-accent);
        position: relative;
        flex-shrink: 0;
        display: inline-block;
    }
    .nm-pulse-dot::after {
        content: "";
        position: absolute; inset: 0;
        border-radius: 50%;
        background: var(--nm-accent);
        animation: nm-ping 1.4s ease-out infinite;
        opacity: 0.6;
    }
    @keyframes nm-ping { 0% { transform: scale(1); opacity: 0.6; } 80% { transform: scale(2.4); opacity: 0; } 100% { opacity: 0; } }

    /* ── Modal ── */
    .nm-modal-backdrop {
        position: fixed; inset: 0;
        background: rgba(28,25,16,0.45);
        display: grid; place-items: center;
        z-index: 90;
        animation: nm-fade-in 160ms ease;
    }
    @keyframes nm-fade-in { from { opacity: 0; } to { opacity: 1; } }
    .nm-modal {
        background: var(--nm-bg-elev);
        border-radius: 18px;
        width: min(560px, 92vw);
        max-height: 90vh;
        overflow: auto;
        box-shadow: var(--nm-shadow-lg);
        animation: nm-modal-in 220ms cubic-bezier(.2,.9,.3,1.2);
    }
    @keyframes nm-modal-in { from { opacity: 0; transform: translateY(12px) scale(.98); } to { opacity: 1; transform: translateY(0) scale(1); } }

    /* ── Privacy hero (preserved) ── */
    .nm-zero-card {
        background: linear-gradient(135deg, #ECFDF5 0%, #D1FAE5 100%) !important;
        border: 1px solid #A7F3D0 !important;
    }

    /* ── Toggle accent ── */
    .q-toggle__inner--truthy .q-toggle__track { background: var(--nm-accent) !important; opacity: 0.5 !important; }
    .q-toggle__inner--truthy .q-toggle__thumb { color: var(--nm-accent); }

    /* ── Scrollbars ── */
    ::-webkit-scrollbar { width: 10px; height: 10px; }
    ::-webkit-scrollbar-thumb { background: rgba(133,127,112,0.25); border-radius: 6px; }
    ::-webkit-scrollbar-thumb:hover { background: rgba(133,127,112,0.45); }
    ::-webkit-scrollbar-track { background: transparent; }

    /* ── kbd ── */
    kbd {
        font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
        font-size: 11px;
        background: #F1EFE6;
        border: 1px solid var(--nm-border-strong);
        padding: 1px 6px;
        border-radius: 4px;
        color: var(--nm-text-2);
    }

    /* ── Hidden tab bar (sidebar drives navigation) ── */
    .nm-tabs-hidden { display: none !important; }

    /* ── Responsive ── */
    @media (max-width: 880px) {
        .nm-shell { grid-template-columns: 1fr; }
        .nm-sidebar { display: none; }
        .nm-main { padding: 16px; }
        .nm-page-head { flex-direction: column; align-items: stretch; }
        .nm-page-head__actions { justify-content: flex-end; flex-wrap: wrap; }
    }
</style>
"""

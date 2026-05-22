/* eslint-disable */
/* NoteMinds shared components — Icon set, Button, Card, EmptyState, Badge, Pill, Modal, Toast */

const { useState, useEffect, useRef, useMemo, useCallback, createContext, useContext } = React;

// ── Icon set (inline SVG, Material-style 24px stroke) ───────────────────────
// All icons share viewBox 0 0 24 24 and stroke="currentColor"
const NM_ICONS = {
  brain: "M9.5 3a3 3 0 0 0-3 3v1.1A3.5 3.5 0 0 0 4 10.5a3.5 3.5 0 0 0 1.5 2.87V15a3 3 0 0 0 4 2.83V21h2V3.17A3 3 0 0 0 9.5 3Zm5 0a3 3 0 0 1 3 3v1.1A3.5 3.5 0 0 1 20 10.5a3.5 3.5 0 0 1-1.5 2.87V15a3 3 0 0 1-4 2.83V3.17A3 3 0 0 1 14.5 3Z",
  chat: "M21 12a8 8 0 0 1-12.5 6.6L4 20l1.4-4.5A8 8 0 1 1 21 12Z",
  add_note: "M12 4h-7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7m-3-9h5v5M14 4l7 7m-6 3v3h3",
  search: "M11 19a8 8 0 1 1 5.3-2.1L21 21",
  hub: "M12 9v6m-5-3a2 2 0 1 1 4 0 2 2 0 0 1-4 0Zm6 0a2 2 0 1 1 4 0 2 2 0 0 1-4 0Zm-3-7a2 2 0 1 1 4 0 2 2 0 0 1-4 0Zm0 14a2 2 0 1 1 4 0 2 2 0 0 1-4 0Z",
  task: "M9 11l3 3L22 4m0 8v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h11",
  calendar: "M3 9h18M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm3-2v4m8-4v4",
  school: "M3 10l9-5 9 5-9 5-9-5Zm4 3v5a8 8 0 0 0 10 0v-5",
  photo: "M3 7a2 2 0 0 1 2-2h3l2-2h4l2 2h3a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Zm9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z",
  sync: "M21 12a9 9 0 0 1-15 6.7L3 16m0-4a9 9 0 0 1 15-6.7L21 8M3 21v-5h5m13-13v5h-5",
  lock: "M5 11h14v10H5V11Zm2-1V7a5 5 0 1 1 10 0v3",
  settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm9 4-1.7-.8.5-1.8-1.5-1.5-1.8.5L15.5 6.7 14.7 5h-2.4l-.8 1.7-1.8-.5-1.5 1.5.5 1.8L7 11.2v2.4l1.7.8-.5 1.8 1.5 1.5 1.8-.5.8 1.7h2.4l.8-1.7 1.8.5 1.5-1.5-.5-1.8L21 13.6V12Z",
  close: "M6 6l12 12M18 6 6 18",
  send: "M3 11 22 2l-9 19-2-8-8-2Z",
  mic: "M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Zm-7 9a7 7 0 0 0 14 0M12 18v4",
  volume: "M11 4 6 9H3v6h3l5 5V4Zm5 4a5 5 0 0 1 0 8m3-12a9 9 0 0 1 0 16",
  copy: "M9 9V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-4M5 9h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2Z",
  refresh: "M21 12a9 9 0 0 1-15 6.7L3 16m0-4a9 9 0 0 1 15-6.7L21 8M3 21v-5h5m13-13v5h-5",
  trash: "M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6h14Z",
  edit: "M3 21v-3.5L17 3.5 20.5 7 6.5 21H3Z",
  check: "M5 12l5 5L20 7",
  cross: "M6 6l12 12M18 6 6 18",
  undo: "M9 14H4V9m1 1A9 9 0 1 1 4 17",
  plus: "M12 5v14M5 12h14",
  filter: "M3 5h18l-7 9v6l-4-2v-4L3 5Z",
  download: "M12 3v13m-5-5 5 5 5-5M5 21h14",
  upload: "M12 21V8m-5 5 5-5 5 5M5 3h14",
  warning: "M12 4 2 20h20L12 4Zm0 6v5m0 3v.5",
  info: "M12 8h.01M11 12h1v5h1M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
  shield: "M12 2 4 5v6c0 5 3.5 9 8 11 4.5-2 8-6 8-11V5l-8-3Z",
  shield_check: "M12 2 4 5v6c0 5 3.5 9 8 11 4.5-2 8-6 8-11V5l-8-3Zm-4 9 3 3 5-5",
  flame: "M12 2c1 4 6 5 6 11a6 6 0 0 1-12 0c0-3 2-5 2-8 2 1 3 3 4-3Z",
  clock: "M12 6v6l4 2m4-2a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z",
  arrow_right: "M5 12h14m-6-6 6 6-6 6",
  arrow_left: "M19 12H5m6 6-6-6 6-6",
  chevron_down: "M6 9l6 6 6-6",
  chevron_right: "M9 6l6 6-6 6",
  chevron_up: "M6 15l6-6 6 6",
  star: "M12 2l3 7h7l-5.5 4.5L18.5 21 12 16.5 5.5 21l2-7.5L2 9h7l3-7Z",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 9a7 7 0 0 1 14 0",
  link: "M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1m-3 9a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1",
  graph_export: "M4 20V4h16v16H4Zm4-8h8m-4-4v8",
  qr: "M3 3h7v7H3V3Zm0 11h7v7H3v-7Zm11-11h7v7h-7V3Zm0 11h3m0 4v-4m4 0v4m0-4v-3",
  network: "M12 3v4m0 10v4M3 12h4m10 0h4M5.6 5.6l2.8 2.8m7.2 7.2 2.8 2.8m0-12.8-2.8 2.8m-7.2 7.2-2.8 2.8",
  zap: "M13 2 4 14h7l-1 8 9-12h-7l1-8Z",
  pencil: "M3 21v-3.5L17 3.5 20.5 7 6.5 21H3Z",
  open_in: "M14 3h7v7m0-7L10 14m-1 7H4a1 1 0 0 1-1-1v-5m5 6h5",
  layers: "M12 3 2 9l10 6 10-6-10-6Zm-10 12 10 6 10-6m-10-2-7 4",
  flash: "M13 2 4 14h7l-1 8 9-12h-7l1-8Z",
  voice_wave: "M3 12h2m4-6v12m4-9v6m4-9v12m4-6h2",
  bell: "M6 19V11a6 6 0 1 1 12 0v8H6Zm4 2a2 2 0 0 0 4 0",
  drag: "M7 6h.01M7 12h.01M7 18h.01M13 6h.01M13 12h.01M13 18h.01",
  globe: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-18c3 4 3 14 0 18m0-18c-3 4-3 14 0 18M3 12h18",
  heart: "M12 21s-7-4.5-7-11a4 4 0 0 1 7-2.5A4 4 0 0 1 19 10c0 6.5-7 11-7 11Z",
  hash: "M5 9h14M5 15h14M10 3 8 21m8-18-2 18",
  book: "M4 3h13a3 3 0 0 1 3 3v15H7a3 3 0 0 1-3-3V3Zm0 15a3 3 0 0 1 3-3h13",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  grid: "M3 3h7v7H3V3Zm11 0h7v7h-7V3ZM3 14h7v7H3v-7Zm11 0h7v7h-7v-7Z",
  thumbs_up: "M7 22V10l5-8 1 2v6h7l-3 12H7Z",
  thumbs_down: "M17 2v12l-5 8-1-2v-6H4l3-12h10Z",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  shuffle: "M3 4h4l11 16h3m-3-16h3m0 0v3m0-3-4 4M3 20h4l5-7m9 4-3-3m3 3-3 3m3-3h-3",
  history: "M12 8v4l3 2m-3-9a9 9 0 1 1-6.3 2.6L3 9m0-4v4h4",
  bolt: "M13 2 4 14h7l-1 8 9-12h-7l1-8Z",
  scan: "M3 7V5a2 2 0 0 1 2-2h2m10 0h2a2 2 0 0 1 2 2v2m0 10v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M3 12h18",
  wand: "M15 4V2m0 8v-2M9 4v2m0 12v2M5 8H3m4 4H5m12 0h-2m4 4h-2M14 14l7 7-3 3-7-7m3-3-1.5-1.5L9 14l4 4 3.5-3.5-1.5-1.5Z",
  privacy: "M12 2v20M2 12h20M4 4l16 16M20 4 4 20",
  power: "M12 2v10m6 .5a8 8 0 1 1-12 0",
  database: "M4 5c0-1.66 3.58-3 8-3s8 1.34 8 3-3.58 3-8 3-8-1.34-8-3Zm0 0v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3",
  spark: "M12 3v3m0 12v3M3 12h3m12 0h3M5.6 5.6l2.1 2.1m8.6 8.6 2.1 2.1m0-12.8-2.1 2.1m-8.6 8.6-2.1 2.1",
  flask: "M9 3h6m-5 0v6L4 20a2 2 0 0 0 2 3h12a2 2 0 0 0 2-3l-6-11V3",
  wifi: "M5 12.55a11 11 0 0 1 14 0M2 8.82a16 16 0 0 1 20 0M8.5 16.34a6 6 0 0 1 7 0M12 20h.01",
};

function Icon({ name, size = 18, stroke = 1.75, fill = "none", className = "", style = {} }) {
  const d = NM_ICONS[name];
  if (!d) return <span className={"nm-icon " + className} style={style}>?</span>;
  return (
    <span className={"nm-icon " + className} style={style}>
      <svg width={size} height={size} viewBox="0 0 24 24" fill={fill} stroke="currentColor" strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round">
        <path d={d} />
      </svg>
    </span>
  );
}

// ── Brand mark (Curve · #04, original) ──────────────────────────────────────
// The single source of truth for the NoteMinds / Mnemo mark.
// `bg` controls the background tile color; `fg` is the foreground (mark) color.
// Defaults: cream-on-coral. Used in header, chat avatar, favicon, lockups.
function Mark({ size = 32, radius, bg = "var(--nm-accent)", fg = "#FDFCF6", className = "", style = {}, bare = false }) {
  const r = radius != null ? radius : Math.max(4, size * 0.22);
  const mark = (
    <svg viewBox="0 0 64 64" width={bare ? size : "70%"} height={bare ? size : "70%"} style={{ display: "block" }} aria-hidden="true">
      <path
        d="M 12 50 L 12 22 Q 12 14 20 14 Q 26 14 30 22 L 32 26 L 34 22 Q 38 14 44 14 Q 52 14 52 22 L 52 50"
        fill="none"
        stroke={fg}
        strokeWidth="7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
  if (bare) return mark;
  return (
    <span
      className={"nm-mark " + className}
      style={{ width: size, height: size, background: bg, borderRadius: r, display: "grid", placeItems: "center", flexShrink: 0, ...style }}
      aria-label="NoteMinds"
      role="img"
    >
      {mark}
    </span>
  );
}

// ── Button ───────────────────────────────────────────────────────────────────
function Button({ variant = "ghost", size = "md", icon, iconRight, children, onClick, disabled, loading, title, className = "", type = "button" }) {
  const cls = ["nm-btn"];
  if (variant === "primary") cls.push("nm-btn--primary");
  else if (variant === "secondary") cls.push("nm-btn--secondary");
  else if (variant === "ghost") cls.push("nm-btn--ghost");
  else if (variant === "danger") cls.push("nm-btn--danger");
  else cls.push("");
  if (size === "sm") cls.push("nm-btn--sm");
  if (!children) cls.push("nm-btn--icon");
  if (className) cls.push(className);
  return (
    <button type={type} disabled={disabled || loading} title={title} onClick={onClick} className={cls.join(" ")}>
      {loading ? <Icon name="refresh" size={size === "sm" ? 13 : 15} className="nm-spin" /> : icon ? <Icon name={icon} size={size === "sm" ? 13 : 15} /> : null}
      {children}
      {iconRight ? <Icon name={iconRight} size={size === "sm" ? 13 : 15} /> : null}
    </button>
  );
}

// ── Card ─────────────────────────────────────────────────────────────────────
function Card({ children, className = "", padding = "md", onClick, style }) {
  const pad = padding === "lg" ? "nm-card__body--lg" : "nm-card__body";
  return (
    <div className={"nm-card " + className} onClick={onClick} style={style}>
      {padding === "none" ? children : <div className={pad}>{children}</div>}
    </div>
  );
}

// ── Badge ────────────────────────────────────────────────────────────────────
function Badge({ tone = "neutral", dot, icon, children, className = "" }) {
  return (
    <span className={`nm-badge nm-badge--${tone} ${dot ? "nm-badge--dot" : ""} ${className}`}>
      {icon ? <Icon name={icon} size={11} /> : null}
      {children}
    </span>
  );
}

// ── EmptyState ───────────────────────────────────────────────────────────────
function EmptyState({ icon = "info", title, hint, example, action }) {
  return (
    <div className="nm-empty">
      <Icon name={icon} size={44} stroke={1.5} className="nm-empty__icon" />
      <div className="nm-empty__title">{title}</div>
      {hint ? <div className="nm-empty__hint">{hint}</div> : null}
      {example ? <div className="nm-empty__example">{example}</div> : null}
      {action ? <div style={{ marginTop: 16 }}>{action}</div> : null}
    </div>
  );
}

// ── PageHead ─────────────────────────────────────────────────────────────────
function PageHead({ title, subtitle, actions }) {
  return (
    <div className="nm-page-head">
      <div className="nm-page-head__text">
        <h2 className="nm-page-head__title">{title}</h2>
        {subtitle ? <div className="nm-page-head__sub">{subtitle}</div> : null}
      </div>
      {actions ? <div className="nm-page-head__actions">{actions}</div> : null}
    </div>
  );
}

// ── Modal ────────────────────────────────────────────────────────────────────
function Modal({ open, onClose, children, width = 560 }) {
  if (!open) return null;
  return (
    <div className="nm-modal-backdrop" onClick={onClose}>
      <div className="nm-modal" style={{ width }} onClick={e => e.stopPropagation()}>
        {children}
      </div>
    </div>
  );
}

// ── Toast (simple in-memory) ─────────────────────────────────────────────────
const ToastCtx = createContext(null);
function ToastProvider({ children }) {
  const [toast, setToast] = useState(null);
  const show = useCallback((msg) => {
    setToast(msg);
    setTimeout(() => setToast(null), 2400);
  }, []);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {toast ? <div className="nm-toast">{toast}</div> : null}
    </ToastCtx.Provider>
  );
}
const useToast = () => useContext(ToastCtx) || (() => {});

// ── Stat tile ────────────────────────────────────────────────────────────────
function Stat({ label, value, delta, icon, accent }) {
  return (
    <div className="nm-stat" style={accent ? { borderColor: "var(--nm-accent-border)" } : {}}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div className="nm-stat__label">{label}</div>
        {icon ? <Icon name={icon} size={14} style={{ color: "var(--nm-text-4)" }} /> : null}
      </div>
      <div className="nm-stat__value">{value}</div>
      {delta ? <div className="nm-stat__delta">{delta}</div> : null}
    </div>
  );
}

// ── Sparkline (tiny inline SVG, deterministic) ───────────────────────────────
function Sparkline({ data, color = "var(--nm-accent)", w = 110, h = 28, fill = true }) {
  if (!data?.length) return null;
  const max = Math.max(...data, 1);
  const min = 0;
  const stepX = w / (data.length - 1 || 1);
  const points = data.map((v, i) => {
    const x = i * stepX;
    const y = h - ((v - min) / (max - min || 1)) * (h - 4) - 2;
    return [x, y];
  });
  const path = "M " + points.map(p => p.join(",")).join(" L ");
  const area = path + ` L ${w},${h} L 0,${h} Z`;
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{ display: "block" }}>
      {fill && <path d={area} fill={color} opacity={0.12} />}
      <path d={path} fill="none" stroke={color} strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" />
      {points.length > 0 && (
        <circle cx={points[points.length-1][0]} cy={points[points.length-1][1]} r={2.5} fill={color} />
      )}
    </svg>
  );
}

// Export to window so other Babel scripts can use them
Object.assign(window, {
  Icon, Mark, Button, Card, Badge, EmptyState, PageHead, Modal, ToastProvider, ToastCtx, useToast, Stat, Sparkline, NM_ICONS,
});

// Small spin keyframe for loading icons (inserted once)
(function injectSpin() {
  if (document.getElementById("nm-spin-style")) return;
  const s = document.createElement("style");
  s.id = "nm-spin-style";
  s.textContent = "@keyframes nm-spin { from { transform: rotate(0); } to { transform: rotate(360deg); } } .nm-spin svg { animation: nm-spin 1s linear infinite; }";
  document.head.appendChild(s);
})();

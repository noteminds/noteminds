/* eslint-disable */
/* Mnemo Chat tab — sticky header, streaming dot, suggestion chips, reset dialog */

const { useState: cUseState, useEffect: cUseEffect, useRef: cUseRef } = React;

function ChatTab() {
  const [messages, setMessages] = cUseState(() => [
    {
      role: "assistant",
      ts: "09:42",
      text: "Hi, I'm Mnemo — your local AI assistant. Try one of the prompts below, or paste a note in **Add Note** to get started.",
      meta: "model: Gemma 4 E2B  ·  ~3 GB VRAM  ·  100% local",
    },
  ]);
  const [input, setInput] = cUseState("");
  const [streaming, setStreaming] = cUseState(false);
  const [resetOpen, setResetOpen] = cUseState(false);
  const [menuFor, setMenuFor] = cUseState(null);
  const toast = useToast();
  const scrollRef = cUseRef(null);

  cUseEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, streaming]);

  const suggestions = [
    "What's on my schedule today?",
    "Summarise notes about Q3 roadmap",
    "Quiz me on spaced repetition",
    "List my high-priority tasks",
  ];

  const send = (text) => {
    const t = (text ?? input).trim();
    if (!t) return;
    setInput("");
    setMessages(m => [...m, { role: "user", ts: now(), text: t }]);
    setStreaming(true);
    // Fake stream response
    const replies = {
      schedule: "You have **3 events** today:\n\n- 10:00 — Standup with Platform team\n- 13:30 — 1:1 with Anna about the Q3 roadmap\n- 16:00 — Review pull request #482\n\nNothing on the calendar after 17:00.",
      roadmap: "Pulled **4 notes** mentioning the Q3 roadmap. The dominant themes:\n\n- **Latency budgets** — graph rebuild ≤ 800ms\n- **iPhone Shortcut import** — needs a polished landing screen\n- **Vision pipeline** — graceful fallback when `mmproj` is missing\n- **Privacy story** — counters dashboard for the Kaggle submission",
      quiz: "Spaced repetition uses **SM-2**: each card has an ease factor (default 2.5) that adjusts based on recall quality. Want me to start a 5-card session from your study notes?",
      tasks: "**3 high-priority tasks** open:\n\n1. Wire `mmproj` GGUF download into setup\n2. Record demo screencast for Kaggle write-up\n3. Add verification dialogs to Privacy tab",
      default: "Got it. I've searched **27 notes** against that query. The top hit is a meeting log from last Thursday — want me to read it in full or summarise across the top three?",
    };
    let pick = replies.default;
    const lo = t.toLowerCase();
    if (lo.includes("schedule")) pick = replies.schedule;
    else if (lo.includes("roadmap") || lo.includes("summar")) pick = replies.roadmap;
    else if (lo.includes("quiz")) pick = replies.quiz;
    else if (lo.includes("task")) pick = replies.tasks;
    setTimeout(() => {
      setMessages(m => [...m, { role: "assistant", ts: now(), text: pick }]);
      setStreaming(false);
    }, 1200);
  };

  const resetChat = () => {
    setMessages([{ role: "assistant", ts: now(), text: "Conversation cleared. What would you like to do next?", meta: "model: Gemma 4 E2B  ·  ~3 GB VRAM  ·  100% local" }]);
    setResetOpen(false);
    toast("Conversation cleared");
  };

  const hasUserMsg = messages.some(m => m.role === "user");

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Mnemo"
        subtitle="Powered by Gemma 4 E2B running entirely on your local GPU. No internet, no API key."
        actions={
          <>
            <Badge tone="success" dot>OFFLINE</Badge>
            <Button icon="undo" variant="ghost" onClick={() => setResetOpen(true)}>Reset</Button>
          </>
        }
      />

      <Card padding="none">
        <div ref={scrollRef} style={{ padding: 18, maxHeight: "58vh", overflowY: "auto", display: "flex", flexDirection: "column", gap: 14 }}>
          {messages.map((m, i) => (
            <ChatMessage key={i} msg={m} onMenu={() => setMenuFor(i)} menuOpen={menuFor === i} onCloseMenu={() => setMenuFor(null)} onCopy={() => { navigator.clipboard?.writeText(m.text); toast("Copied"); setMenuFor(null); }} onSpeak={() => { toast("Kokoro TTS playing"); setMenuFor(null); }} onRegen={() => { toast("Regenerating…"); setMenuFor(null); }} />
          ))}
          {streaming && (
            <div style={{ display: "flex", gap: 10, alignItems: "center", paddingLeft: 4 }}>
              <span className="nm-pulse-dot" />
              <span style={{ color: "var(--nm-text-3)", fontSize: 12 }}>Mnemo is thinking…</span>
            </div>
          )}
        </div>

        {!hasUserMsg && (
          <div style={{ borderTop: "1px solid var(--nm-border)", padding: "12px 18px", display: "flex", flexWrap: "wrap", gap: 8 }}>
            {suggestions.map(s => (
              <button key={s} className="nm-chip" onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}

        <div style={{ borderTop: "1px solid var(--nm-border)", padding: 12, display: "flex", gap: 8, alignItems: "flex-end" }}>
          <button className="nm-btn" title="Voice command"><Icon name="mic" /></button>
          <textarea
            className="nm-textarea"
            placeholder="Ask Mnemo anything about your notes…"
            style={{ minHeight: 44, maxHeight: 120 }}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
          />
          <Button variant="primary" icon="send" onClick={() => send()} disabled={!input.trim() || streaming}>Send</Button>
        </div>
      </Card>

      <Modal open={resetOpen} onClose={() => setResetOpen(false)} width={420}>
        <div style={{ padding: 24 }}>
          <h3 style={{ fontSize: 16, marginBottom: 6 }}>Reset conversation?</h3>
          <div style={{ color: "var(--nm-text-3)", fontSize: 13, marginBottom: 20 }}>This clears the chat in the UI. Your notes, tasks, and schedule remain untouched.</div>
          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <Button onClick={() => setResetOpen(false)}>Cancel</Button>
            <Button variant="primary" icon="undo" onClick={resetChat}>Reset</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function ChatMessage({ msg, onMenu, menuOpen, onCloseMenu, onCopy, onSpeak, onRegen }) {
  const isUser = msg.role === "user";
  return (
    <div style={{ display: "flex", justifyContent: isUser ? "flex-end" : "flex-start", gap: 10 }}>
      {!isUser && (
        <Mark size={28} radius={7} />
      )}
      <div style={{ maxWidth: "72%", display: "flex", flexDirection: "column", gap: 4 }}>
        <div style={{ display: "flex", alignItems: "baseline", gap: 8, fontSize: 11, color: "var(--nm-text-3)", justifyContent: isUser ? "flex-end" : "flex-start" }}>
          <span style={{ fontWeight: 600 }}>{isUser ? "You" : "Mnemo"}</span>
          <span>·</span>
          <span>{msg.ts}</span>
        </div>
        <div
          onContextMenu={isUser ? null : (e) => { e.preventDefault(); onMenu(); }}
          style={{
            padding: "10px 14px",
            borderRadius: 12,
            background: isUser ? "var(--nm-accent)" : "var(--nm-bg-elev)",
            color: isUser ? "white" : "var(--nm-text)",
            border: isUser ? "none" : "1px solid var(--nm-border)",
            boxShadow: isUser ? "none" : "var(--nm-shadow-sm)",
            fontSize: 13.5,
            lineHeight: 1.55,
            whiteSpace: "pre-wrap",
            position: "relative",
          }}
        >
          {renderMarkdown(msg.text, isUser)}
          {msg.meta && (
            <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px dashed var(--nm-border)", fontSize: 11, color: "var(--nm-text-3)", fontFamily: "ui-monospace, Menlo, monospace" }}>{msg.meta}</div>
          )}
          {menuOpen && !isUser && (
            <div onMouseLeave={onCloseMenu} style={{ position: "absolute", top: "100%", left: 0, marginTop: 6, background: "var(--nm-bg-elev)", border: "1px solid var(--nm-border)", borderRadius: 10, boxShadow: "var(--nm-shadow-lg)", padding: 4, zIndex: 5, minWidth: 140 }}>
              {[{i:"copy",l:"Copy",f:onCopy},{i:"volume",l:"Speak",f:onSpeak},{i:"refresh",l:"Regenerate",f:onRegen}].map(o => (
                <button key={o.l} onClick={o.f} style={{ width: "100%", display: "flex", gap: 8, alignItems: "center", padding: "8px 10px", border: 0, background: "transparent", borderRadius: 6, fontSize: 13, color: "var(--nm-text)", cursor: "pointer" }} onMouseEnter={e => e.currentTarget.style.background = "var(--nm-bg-soft)"} onMouseLeave={e => e.currentTarget.style.background = "transparent"}>
                  <Icon name={o.i} size={14} /> {o.l}
                </button>
              ))}
            </div>
          )}
        </div>
        {!isUser && (
          <div style={{ display: "flex", gap: 4, marginTop: 2 }}>
            <Button size="sm" icon="copy" onClick={onCopy} title="Copy" />
            <Button size="sm" icon="volume" onClick={onSpeak} title="Speak" />
            <Button size="sm" icon="refresh" onClick={onRegen} title="Regenerate" />
          </div>
        )}
      </div>
    </div>
  );
}

function now() {
  const d = new Date();
  return `${String(d.getHours()).padStart(2,"0")}:${String(d.getMinutes()).padStart(2,"0")}`;
}

// Tiny markdown renderer for **bold** + lists + line breaks (NO emoji)
function renderMarkdown(text, lightOnDark) {
  const lines = text.split("\n");
  const out = [];
  let listBuf = [];
  const flushList = () => {
    if (listBuf.length) {
      out.push(<ul key={"u"+out.length} style={{ margin: "4px 0", paddingLeft: 18 }}>{listBuf.map((l, i) => <li key={i}>{inline(l)}</li>)}</ul>);
      listBuf = [];
    }
  };
  const inline = (s) => {
    const parts = s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return parts.map((p, i) => {
      if (p.startsWith("**") && p.endsWith("**")) return <strong key={i}>{p.slice(2,-2)}</strong>;
      if (p.startsWith("`") && p.endsWith("`")) return <code key={i} style={{ fontFamily: "ui-monospace, Menlo, monospace", fontSize: 12, background: lightOnDark ? "rgba(255,255,255,0.15)" : "var(--nm-bg-soft)", padding: "1px 5px", borderRadius: 4 }}>{p.slice(1,-1)}</code>;
      return p;
    });
  };
  lines.forEach((line, i) => {
    if (/^\s*[-*]\s/.test(line)) {
      listBuf.push(line.replace(/^\s*[-*]\s/, ""));
    } else if (/^\s*\d+\.\s/.test(line)) {
      listBuf.push(line.replace(/^\s*\d+\.\s/, ""));
    } else {
      flushList();
      if (line.trim() === "") out.push(<div key={i} style={{ height: 6 }} />);
      else out.push(<div key={i}>{inline(line)}</div>);
    }
  });
  flushList();
  return out;
}

window.ChatTab = ChatTab;

/* eslint-disable */
/* Add Note tab — sticky bottom bar, accumulating cards w/ Edit/Delete/Open-in-Graph */

function AddNoteTab() {
  const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [results, setResults] = React.useState(() => [
    sampleResult("Caught up with Anna about the Q3 roadmap. We agreed to push the vision pipeline to v0.2 and prioritise the iPhone Shortcut import flow first.", "meeting", "medium", "Reviewed Q3 roadmap with Anna"),
    sampleResult("Buy a 2nd USB-C cable for the demo rig before Thursday.", "task", "low", "Buy USB-C cable before Thursday"),
  ]);
  const toast = useToast();

  const process = () => {
    const raw = text.trim();
    if (!raw) return;
    setBusy(true);
    setTimeout(() => {
      const cats = ["idea", "task", "meeting", "reference", "study", "personal"];
      const cat = cats[Math.floor(Math.random() * cats.length)];
      const pri = ["low", "medium", "high"][Math.floor(Math.random() * 3)];
      const summary = raw.length > 60 ? raw.slice(0, 80) + "…" : raw;
      setResults(r => [sampleResult(raw, cat, pri, summary), ...r]);
      setText("");
      setBusy(false);
      toast("Note saved");
    }, 900);
  };

  return (
    <div className="nm-col" style={{ gap: 20, position: "relative", paddingBottom: 76 }}>
      <PageHead
        title="Add a note"
        subtitle="Paste raw text. Gemma 4 will categorize, prioritize, extract people and dates, and store it in ChromaDB for semantic search."
        actions={
          <>
            <Button icon="trash" variant="ghost" onClick={() => { setResults([]); toast("Results cleared"); }} disabled={results.length === 0}>Clear results</Button>
          </>
        }
      />

      <Card>
        <textarea
          className="nm-textarea"
          placeholder="e.g.  Meeting with Anna tomorrow at 3pm about the Q3 roadmap"
          value={text}
          onChange={e => setText(e.target.value)}
          style={{ border: 0, padding: 0, minHeight: 120 }}
        />
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 12, paddingTop: 12, borderTop: "1px dashed var(--nm-border)" }}>
          <div style={{ fontSize: 11, color: "var(--nm-text-3)", display: "flex", gap: 12 }}>
            <span><Icon name="hash" size={11} /> {text.length} chars</span>
            <span>·</span>
            <span>Auto-detect: category, priority, people, dates</span>
          </div>
          <div style={{ fontSize: 11, color: "var(--nm-text-3)" }}>
            <kbd>⌘</kbd> + <kbd>Enter</kbd> to process
          </div>
        </div>
      </Card>

      <div className="nm-col" style={{ gap: 12 }}>
        {results.length === 0 ? (
          <EmptyState
            icon="add_note"
            title="No notes yet this session"
            hint="Paste any thought above. Mnemo categorises, extracts dates and people, and saves it locally."
            example='"Lunch with Sam Friday 1pm — discuss Q4 hiring"'
          />
        ) : (
          results.map(r => <NoteResultCard key={r.id} r={r} onDelete={() => { setResults(rs => rs.filter(x => x.id !== r.id)); toast("Deleted"); }} onOpenGraph={() => toast("Opening in Graph…")} onEdit={() => toast("Edit mode")} />)
        )}
      </div>

      {/* Sticky bottom bar */}
      <div style={{ position: "sticky", bottom: 0, marginTop: 0, background: "linear-gradient(to top, var(--nm-bg) 70%, rgba(245,244,237,0))", padding: "12px 0", display: "flex", justifyContent: "flex-end", gap: 8, zIndex: 5 }}>
        {busy && <span style={{ alignSelf: "center", color: "var(--nm-text-3)", fontSize: 12, marginRight: 8 }}><span className="nm-pulse-dot" style={{ display: "inline-block", verticalAlign: "middle", marginRight: 6 }} /> Categorising with Gemma 4…</span>}
        <Button icon="wand" variant="primary" onClick={process} disabled={!text.trim()} loading={busy}>Process note</Button>
      </div>
    </div>
  );
}

function sampleResult(raw, category, priority, summary) {
  return {
    id: Math.random().toString(36).slice(2, 9),
    raw,
    category,
    priority,
    summary,
    ts: new Date().toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }),
    structured: [
      "**People**: " + (raw.match(/\b[A-Z][a-z]+\b/g)?.slice(0,3).join(", ") || "—"),
      "**Dates**: " + (raw.match(/\b(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|q[1-4])\b/i)?.[0] || "—"),
      "**Tags**: #" + category,
    ].join("\n"),
  };
}

function NoteResultCard({ r, onDelete, onOpenGraph, onEdit }) {
  return (
    <Card>
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
        <span className={`nm-badge nm-cat--${r.category}`} style={{ borderRadius: 999, padding: "2px 10px", fontSize: 11, fontWeight: 600, textTransform: "uppercase", letterSpacing: 0.06 }}>{r.category}</span>
        <span className={`nm-badge nm-badge--${r.priority === "high" ? "danger" : r.priority === "medium" ? "warn" : "neutral"}`}>
          <Icon name="flame" size={10} /> {r.priority}
        </span>
        <span className="nm-badge nm-badge--neutral"><Icon name="clock" size={10} /> {r.ts}</span>
        <span style={{ flex: 1 }} />
        <Button size="sm" icon="edit" title="Edit" onClick={onEdit} />
        <Button size="sm" icon="hub" title="Open in Graph" onClick={onOpenGraph} />
        <Button size="sm" icon="trash" variant="danger" title="Delete" onClick={onDelete} />
      </div>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>{r.summary}</div>
      <div style={{ color: "var(--nm-text-2)", fontSize: 13, lineHeight: 1.55, marginBottom: 10 }}>
        {r.raw.length > 200 ? r.raw.slice(0,200) + "…" : r.raw}
      </div>
      <div style={{ borderTop: "1px dashed var(--nm-border)", paddingTop: 10, fontSize: 12, color: "var(--nm-text-2)", lineHeight: 1.7 }}>
        {r.structured.split("\n").map((l, i) => <div key={i} dangerouslySetInnerHTML={{__html: l.replace(/\*\*([^*]+)\*\*/g, '<strong style="color:var(--nm-text);font-weight:600">$1</strong>')}} />)}
      </div>
    </Card>
  );
}

window.AddNoteTab = AddNoteTab;

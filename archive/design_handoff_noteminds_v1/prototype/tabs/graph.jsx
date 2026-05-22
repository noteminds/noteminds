/* eslint-disable */
/* Graph tab — toolbar w/ primary Rebuild, side panel split (Read/Edit), legend */

function GraphTab() {
  const [selected, setSelected] = React.useState("n3");
  const [editing, setEditing] = React.useState(false);
  const toast = useToast();

  // Synthetic node/edge data for the placeholder canvas
  const nodes = [
    { id: "n1", x: 140, y: 110, kind: "note", label: "Q3 roadmap" },
    { id: "n2", x: 280, y: 70, kind: "note", label: "Kaggle brief" },
    { id: "n3", x: 380, y: 180, kind: "hub", label: "NoteMinds vision" },
    { id: "n4", x: 240, y: 240, kind: "note", label: "Anna 1:1" },
    { id: "n5", x: 500, y: 110, kind: "concept", label: "RAG" },
    { id: "n6", x: 540, y: 240, kind: "concept", label: "Offline-first" },
    { id: "n7", x: 130, y: 260, kind: "note", label: "Standup Apr 9" },
    { id: "n8", x: 410, y: 320, kind: "note", label: "Vision pipeline" },
    { id: "n9", x: 600, y: 320, kind: "note", label: "iPhone Shortcut" },
    { id: "n10", x: 65, y: 180, kind: "concept", label: "Privacy" },
  ];
  const edges = [
    ["n1","n3"], ["n2","n3"], ["n4","n1"], ["n3","n5"], ["n3","n6"], ["n7","n1"], ["n3","n8"], ["n6","n9"], ["n1","n10"], ["n8","n5"], ["n2","n6"],
  ];
  const dup = [["n1","n4"]]; // duplicate-ish edge style

  const sel = nodes.find(n => n.id === selected) || nodes[0];

  const META = {
    n3: { title: "NoteMinds vision", category: "reference", priority: "high", date: "Mar 14", words: 412, links: 6, snippet: "The thesis: a fully offline AI assistant for personal knowledge — every operation runs on the user's machine. No telemetry, no cloud fallback, no exfiltration. Gemma 4 E2B + ChromaDB + Whisper + Kokoro give us the full stack locally on a 6 GB laptop GPU." },
    n1: { title: "Q3 roadmap", category: "meeting", priority: "high", date: "Apr 12", words: 218, links: 4, snippet: "Reviewed with Anna. Push vision pipeline to v0.2. Prioritise iPhone Shortcut import flow before Kaggle deadline." },
    n2: { title: "Kaggle brief", category: "reference", priority: "medium", date: "Mar 14", words: 156, links: 3, snippet: "Submission deadline May 31. Digital Equity & Inclusivity track." },
  };
  const meta = META[sel.id] || { title: sel.label, category: "reference", priority: "medium", date: "—", words: 0, links: 0, snippet: "Click a node in the graph to inspect it. Linked nodes appear in the side panel." };

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Knowledge graph"
        subtitle="Notes and extracted concepts, laid out by force-directed graph. PageRank surfaces hubs."
        actions={
          <>
            <Button variant="primary" icon="refresh" onClick={() => toast("Rebuilding graph from 142 notes…")}>Rebuild</Button>
            <Button variant="ghost" icon="zap" onClick={() => toast("Extracting concepts…")}>Concepts</Button>
            <Button variant="ghost" icon="book" onClick={() => toast("Daily digest generated")}>Digest</Button>
            <Button variant="ghost" icon="mic" onClick={() => toast("Listening…")}>Voice</Button>
            <Button variant="ghost" icon="download">Export</Button>
          </>
        }
      />

      <div style={{ display: "grid", gridTemplateColumns: "1fr 320px", gap: 16, alignItems: "stretch" }}>
        <Card padding="none" style={{ overflow: "hidden", position: "relative", minHeight: 460 }}>
          <svg viewBox="0 0 700 420" style={{ display: "block", width: "100%", height: "100%", background: "radial-gradient(ellipse at center, #FAF8F1, #F1EFE6)" }}>
            <defs>
              <pattern id="dot-grid" width="20" height="20" patternUnits="userSpaceOnUse">
                <circle cx="10" cy="10" r="0.8" fill="#D6CFB8" opacity="0.5" />
              </pattern>
            </defs>
            <rect width="700" height="420" fill="url(#dot-grid)" />
            {/* Edges */}
            {edges.map(([a,b], i) => {
              const A = nodes.find(n => n.id === a), B = nodes.find(n => n.id === b);
              const isDup = dup.some(([x,y]) => (x===a && y===b) || (x===b && y===a));
              return <line key={i} x1={A.x} y1={A.y} x2={B.x} y2={B.y} stroke={isDup ? "#C96442" : "#D6CFB8"} strokeWidth={isDup ? 1.5 : 1} strokeDasharray={isDup ? "4 3" : "none"} opacity={selected && (a===selected || b===selected) ? 0.95 : 0.55} />;
            })}
            {/* Nodes */}
            {nodes.map(n => {
              const active = n.id === selected;
              const fill = n.kind === "hub" ? "#C96442" : n.kind === "concept" ? "#FFFFFF" : "#3D3929";
              const stroke = n.kind === "concept" ? "#C96442" : n.kind === "hub" ? "#B5573A" : "#3D3929";
              const r = n.kind === "hub" ? 14 : 9;
              return (
                <g key={n.id} onClick={() => setSelected(n.id)} style={{ cursor: "pointer" }}>
                  {active && <circle cx={n.x} cy={n.y} r={r + 6} fill="none" stroke="#C96442" strokeWidth="2" opacity="0.5" />}
                  {n.kind === "concept" ? (
                    <rect x={n.x-r} y={n.y-r} width={r*2} height={r*2} transform={`rotate(45 ${n.x} ${n.y})`} fill={fill} stroke={stroke} strokeWidth="1.5" />
                  ) : n.kind === "hub" ? (
                    <polygon points={hubStar(n.x, n.y, r, 5)} fill={fill} stroke={stroke} strokeWidth="1" />
                  ) : (
                    <circle cx={n.x} cy={n.y} r={r} fill={fill} stroke="white" strokeWidth="1.5" />
                  )}
                  <text x={n.x} y={n.y + r + 14} textAnchor="middle" fontSize="11" fill="#6E6855" fontWeight={active ? 600 : 500} style={{ pointerEvents: "none", letterSpacing: -0.01 }}>{n.label}</text>
                </g>
              );
            })}
          </svg>
          {/* Legend */}
          <div style={{ position: "absolute", left: 14, bottom: 14, background: "rgba(255,255,255,0.92)", backdropFilter: "blur(4px)", border: "1px solid var(--nm-border)", borderRadius: 10, padding: "8px 12px", display: "flex", gap: 14, fontSize: 11, color: "var(--nm-text-2)", boxShadow: "var(--nm-shadow-sm)" }}>
            <span style={{ display: "flex", alignItems: "center", gap: 5 }}><svg width="10" height="10"><circle cx="5" cy="5" r="4" fill="#3D3929" /></svg>note</span>
            <span style={{ display: "flex", alignItems: "center", gap: 5 }}><svg width="10" height="10"><rect x="1.5" y="1.5" width="7" height="7" transform="rotate(45 5 5)" fill="white" stroke="#C96442" strokeWidth="1.2" /></svg>concept</span>
            <span style={{ display: "flex", alignItems: "center", gap: 5 }}><svg width="12" height="12"><polygon points={hubStar(6,6,5,5)} fill="#C96442" /></svg>hub</span>
            <span style={{ display: "flex", alignItems: "center", gap: 5 }}><svg width="20" height="3"><line x1="0" y1="1.5" x2="20" y2="1.5" stroke="#C96442" strokeDasharray="4 3" strokeWidth="1.4" /></svg>duplicate</span>
          </div>
          {/* Mini-toolbar bottom-right */}
          <div style={{ position: "absolute", right: 14, bottom: 14, display: "flex", gap: 6 }}>
            <Button size="sm" icon="plus" title="Zoom in" />
            <Button size="sm" icon="cross" title="Zoom out" />
            <Button size="sm" icon="scan" title="Fit to view" />
          </div>
        </Card>

        {/* Side panel: Read / Edit split */}
        <Card padding="none">
          <div style={{ padding: 16, borderBottom: "1px solid var(--nm-border)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className={`nm-badge nm-cat--${meta.category}`} style={{ fontSize: 10, textTransform: "uppercase", letterSpacing: 0.06 }}>{meta.category}</span>
              <span style={{ flex: 1 }} />
              <Button size="sm" icon="copy" title="Copy" onClick={() => toast("Copied")} />
              <Button size="sm" icon="trash" variant="danger" title="Delete" />
            </div>
            <div style={{ fontWeight: 600, fontSize: 16, marginTop: 8 }}>{meta.title}</div>
            <div style={{ display: "flex", gap: 10, fontSize: 11, color: "var(--nm-text-3)", marginTop: 4 }}>
              <span><Icon name="clock" size={10} /> {meta.date}</span>
              <span>·</span>
              <span>{meta.words} words</span>
              <span>·</span>
              <span>{meta.links} links</span>
            </div>
          </div>

          {/* Read section */}
          <div style={{ padding: 16 }}>
            <SectionLabel>Snippet</SectionLabel>
            <div style={{ color: "var(--nm-text-2)", fontSize: 13, lineHeight: 1.6 }}>{meta.snippet}</div>
          </div>

          <div style={{ padding: "0 16px 16px" }}>
            <SectionLabel>Linked notes</SectionLabel>
            <div className="nm-col" style={{ gap: 6 }}>
              {["Q3 roadmap", "Anna 1:1", "Vision pipeline"].map(t => (
                <button key={t} className="nm-btn" style={{ justifyContent: "flex-start", width: "100%", padding: "6px 10px" }}><Icon name="link" size={12} /> {t}</button>
              ))}
            </div>
          </div>

          {/* Edit section (collapsed) */}
          <div style={{ borderTop: "1px solid var(--nm-border)" }}>
            <button onClick={() => setEditing(e => !e)} style={{ width: "100%", display: "flex", alignItems: "center", gap: 8, padding: "12px 16px", border: 0, background: "transparent", cursor: "pointer" }}>
              <Icon name="edit" size={13} style={{ color: "var(--nm-text-3)" }} />
              <span style={{ fontWeight: 600, fontSize: 12, color: "var(--nm-text-2)", letterSpacing: 0.04, textTransform: "uppercase" }}>Edit</span>
              <span style={{ flex: 1 }} />
              <Icon name={editing ? "chevron_up" : "chevron_down"} size={14} style={{ color: "var(--nm-text-3)" }} />
            </button>
            {editing && (
              <div style={{ padding: "0 16px 16px", display: "flex", flexDirection: "column", gap: 10 }}>
                <div>
                  <SectionLabel>Title</SectionLabel>
                  <input className="nm-input" defaultValue={meta.title} />
                </div>
                <div>
                  <SectionLabel>Category</SectionLabel>
                  <select className="nm-select" defaultValue={meta.category}>
                    {["idea","task","meeting","reference","study","personal"].map(c => <option key={c}>{c}</option>)}
                  </select>
                </div>
                <Button variant="primary" icon="check" onClick={() => { setEditing(false); toast("Note updated"); }}>Save changes</Button>
              </div>
            )}
          </div>
        </Card>
      </div>

      <div className="nm-stats-grid">
        <Stat label="Notes" value="142" delta="+8 this week" icon="add_note" />
        <Stat label="Concepts" value="47" delta="+3 extracted" icon="zap" accent />
        <Stat label="Edges" value="318" delta="density 0.22" icon="link" />
        <Stat label="Hubs (PageRank top 5%)" value="6" delta="last: NoteMinds vision" icon="star" />
      </div>
    </div>
  );
}

function SectionLabel({ children }) {
  return <div style={{ fontSize: 10, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600, marginBottom: 6 }}>{children}</div>;
}

function hubStar(cx, cy, r, points) {
  const step = Math.PI / points;
  let pts = [];
  for (let i = 0; i < 2*points; i++) {
    const rad = i % 2 === 0 ? r : r * 0.45;
    const a = i * step - Math.PI/2;
    pts.push(`${cx + Math.cos(a)*rad},${cy + Math.sin(a)*rad}`);
  }
  return pts.join(" ");
}

window.GraphTab = GraphTab;

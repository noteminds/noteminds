/* eslint-disable */
/* Search tab — grouped by category, highlight, threshold slider */

function SearchTab() {
  const [q, setQ] = React.useState("roadmap");
  const [threshold, setThreshold] = React.useState(1.3);
  const [expanded, setExpanded] = React.useState({ meeting: true, reference: true, task: false, idea: false });

  const RESULTS = [
    { cat: "meeting", title: "Q3 roadmap sync with Anna", snippet: "Reviewed the **roadmap** with Anna. Agreed to push vision pipeline to v0.2 and prioritise the iPhone Shortcut import flow before the Kaggle deadline.", dist: 0.18, date: "Apr 12" },
    { cat: "meeting", title: "Standup — week of Apr 8", snippet: "Andrew flagged that the **roadmap** Notion page is out of date. We'll mirror milestones into NoteMinds and rebuild the knowledge graph weekly.", dist: 0.42, date: "Apr 9" },
    { cat: "reference", title: "Roadmap document v3", snippet: "Master **roadmap** doc: v0.1 (offline core), v0.2 (vision), v0.3 (voice cloning), v0.4 (multi-device sync).", dist: 0.31, date: "Mar 28" },
    { cat: "reference", title: "Kaggle Gemma 4 Impact Challenge brief", snippet: "Submission deadline May 31. Digital Equity & Inclusivity track. Judging on **roadmap** clarity, real-world impact, technical depth.", dist: 0.55, date: "Mar 14" },
    { cat: "task", title: "Update Notion roadmap mirror", snippet: "Pull current **roadmap** state from NoteMinds → Notion every Friday. Owner: Andrew. Due: ongoing.", dist: 0.71, date: "Apr 10" },
    { cat: "idea", title: "Roadmap visualisation in Graph tab", snippet: "Show **roadmap** milestones as a horizontal timeline above the knowledge graph. Filter notes by milestone tag.", dist: 1.12, date: "Apr 2" },
    { cat: "reference", title: "Old Q1 roadmap (archived)", snippet: "Pre-pivot **roadmap** before NoteMinds. Mostly irrelevant — keep for historical context.", dist: 1.45, date: "Jan 15" },
  ];

  const filtered = RESULTS.filter(r => r.dist <= threshold);
  const grouped = filtered.reduce((acc, r) => { (acc[r.cat] ||= []).push(r); return acc; }, {});
  const order = ["meeting", "reference", "task", "idea", "study", "personal"];

  const highlight = (snip) => {
    if (!q) return snip;
    const re = new RegExp(`\\b(${q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})\\b`, "gi");
    const parts = snip.split(/(\*\*[^*]+\*\*)/g);
    return parts.map((p, i) => {
      if (p.startsWith("**")) return <strong key={i} style={{ fontWeight: 600 }}>{p.slice(2,-2)}</strong>;
      const segs = p.split(re);
      return segs.map((s, j) => re.test(s) ? <mark key={i+"-"+j} style={{ background: "rgba(201,100,66,0.18)", color: "var(--nm-text)", padding: "0 2px", borderRadius: 3 }}>{s}</mark> : <span key={i+"-"+j}>{s}</span>);
    });
  };

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Search your notes"
        subtitle="Semantic recall across every note, powered by a local all-MiniLM-L6-v2 embedding model."
        actions={
          <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "6px 12px", background: "var(--nm-bg-elev)", border: "1px solid var(--nm-border)", borderRadius: 10 }}>
            <span style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.06, fontWeight: 600 }}>Relevance</span>
            <input type="range" min="0.3" max="2" step="0.1" value={threshold} onChange={e => setThreshold(parseFloat(e.target.value))} style={{ width: 100, accentColor: "var(--nm-accent)" }} />
            <span className="nm-mono" style={{ fontSize: 11, color: "var(--nm-text-2)", minWidth: 26 }}>{threshold.toFixed(1)}</span>
          </div>
        }
      />

      <div className="nm-input-wrap">
        <Icon name="search" />
        <input className="nm-input nm-input--with-icon" value={q} onChange={e => setQ(e.target.value)} placeholder="Try: roadmap, anna, kaggle, gemma…" style={{ height: 48, fontSize: 15 }} />
      </div>

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", color: "var(--nm-text-3)", fontSize: 12 }}>
        <span><strong style={{ color: "var(--nm-text-2)" }}>{filtered.length}</strong> result{filtered.length === 1 ? "" : "s"} across <strong style={{ color: "var(--nm-text-2)" }}>{Object.keys(grouped).length}</strong> categor{Object.keys(grouped).length === 1 ? "y" : "ies"}</span>
        <span>Sorted by cosine distance (lower = closer)</span>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon="search"
          title="No matches under that threshold"
          hint="Try a different query, or raise the relevance slider."
          example={`"${q}"`}
        />
      ) : (
        <div className="nm-col" style={{ gap: 14 }}>
          {order.filter(c => grouped[c]).map(cat => {
            const rs = grouped[cat].sort((a,b) => a.dist - b.dist);
            const open = expanded[cat] ?? true;
            return (
              <div key={cat}>
                <button onClick={() => setExpanded(e => ({...e, [cat]: !open}))} style={{ width: "100%", display: "flex", alignItems: "center", gap: 10, padding: "8px 4px", border: 0, background: "transparent", cursor: "pointer" }}>
                  <Icon name={open ? "chevron_down" : "chevron_right"} size={14} style={{ color: "var(--nm-text-3)" }} />
                  <span className={`nm-badge nm-cat--${cat}`} style={{ textTransform: "uppercase", letterSpacing: 0.06, fontSize: 10 }}>{cat}</span>
                  <span style={{ fontSize: 12, color: "var(--nm-text-3)" }}>{rs.length} result{rs.length === 1 ? "" : "s"}</span>
                </button>
                {open && (
                  <div className="nm-col" style={{ gap: 8, marginLeft: 24 }}>
                    {rs.map((r, i) => (
                      <Card key={i}>
                        <div style={{ display: "flex", alignItems: "baseline", gap: 8, marginBottom: 4 }}>
                          <div style={{ fontWeight: 600, fontSize: 14 }}>{r.title}</div>
                          <span style={{ flex: 1 }} />
                          <Badge tone="neutral" className="nm-mono">{r.dist.toFixed(2)}</Badge>
                          <span style={{ color: "var(--nm-text-3)", fontSize: 11 }}>{r.date}</span>
                        </div>
                        <div style={{ color: "var(--nm-text-2)", fontSize: 13, lineHeight: 1.55 }}>{highlight(r.snippet)}</div>
                        <div style={{ display: "flex", gap: 4, marginTop: 8 }}>
                          <Button size="sm" icon="open_in">Open</Button>
                          <Button size="sm" icon="hub">Graph</Button>
                          <Button size="sm" icon="copy">Copy</Button>
                        </div>
                      </Card>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

window.SearchTab = SearchTab;

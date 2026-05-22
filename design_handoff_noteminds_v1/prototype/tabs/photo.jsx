/* eslint-disable */
/* Photo tab — large drop-zone, before/after side-by-side */

function PhotoTab() {
  const [hasImage, setHasImage] = React.useState(true);
  const [dragOver, setDragOver] = React.useState(false);
  const toast = useToast();

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Photo to structured note"
        subtitle="Drop a whiteboard photo, screenshot, or handwriting. Mnemo extracts text, structure, and tags."
        actions={
          <>
            <Badge tone="warn" icon="warning">mmproj not found — text-only fallback</Badge>
          </>
        }
      />

      {!hasImage ? (
        <Card padding="none">
          <div
            onDragOver={e => { e.preventDefault(); setDragOver(true); }}
            onDragLeave={() => setDragOver(false)}
            onDrop={e => { e.preventDefault(); setDragOver(false); setHasImage(true); toast("Photo uploaded"); }}
            onClick={() => { setHasImage(true); toast("Photo uploaded"); }}
            style={{ minHeight: 360, border: `2px dashed ${dragOver ? "var(--nm-accent)" : "var(--nm-border-strong)"}`, borderRadius: 14, margin: 16, display: "grid", placeItems: "center", textAlign: "center", padding: 24, cursor: "pointer", background: dragOver ? "var(--nm-accent-soft)" : "var(--nm-bg-soft)", transition: "all 160ms" }}
          >
            <div>
              <Icon name="photo" size={56} stroke={1.4} style={{ color: "var(--nm-text-4)" }} />
              <div style={{ fontSize: 18, fontWeight: 600, marginTop: 12 }}>Drop a photo here</div>
              <div style={{ color: "var(--nm-text-3)", fontSize: 13, marginTop: 4 }}>or click to browse  ·  PNG, JPG, HEIC up to 10 MB</div>
              <Button variant="primary" icon="upload" className="" onClick={(e) => { e.stopPropagation(); setHasImage(true); toast("Photo uploaded"); }}><span style={{ marginLeft: 6 }}>Choose file</span></Button>
            </div>
          </div>
        </Card>
      ) : (
        <>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
            <Card padding="none">
              <div style={{ padding: "10px 16px", borderBottom: "1px solid var(--nm-border)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <Icon name="photo" size={14} style={{ color: "var(--nm-text-3)" }} />
                  <span style={{ fontWeight: 600, fontSize: 13 }}>whiteboard-apr16.jpg</span>
                  <span style={{ color: "var(--nm-text-3)", fontSize: 11 }}>2.4 MB</span>
                </div>
                <Button size="sm" icon="cross" onClick={() => setHasImage(false)} title="Remove" />
              </div>
              <div style={{ aspectRatio: "4/3", background: "linear-gradient(135deg, #E8E2D0 0%, #DDD6BE 100%)", position: "relative", overflow: "hidden" }}>
                {/* Whiteboard placeholder */}
                <svg viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice" style={{ width: "100%", height: "100%" }}>
                  <rect width="400" height="300" fill="#F5F1E5" />
                  <g stroke="#3D3929" fill="none" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                    <text x="30" y="50" fontSize="20" fontFamily="Caveat, cursive" stroke="none" fill="#3D3929" fontWeight="600">Q3 Roadmap</text>
                    <line x1="30" y1="60" x2="170" y2="60" />
                    <text x="30" y="100" fontSize="14" fontFamily="Caveat, cursive" stroke="none" fill="#3D3929">- v0.2 vision pipeline</text>
                    <text x="30" y="125" fontSize="14" fontFamily="Caveat, cursive" stroke="none" fill="#3D3929">- iPhone shortcut import</text>
                    <text x="30" y="150" fontSize="14" fontFamily="Caveat, cursive" stroke="none" fill="#3D3929">- Kaggle submission!</text>
                    <rect x="220" y="80" width="140" height="60" rx="4" stroke="#C96442" strokeWidth="2" />
                    <text x="240" y="115" fontSize="13" fontFamily="Caveat, cursive" stroke="none" fill="#C96442" fontWeight="600">May 31 deadline</text>
                    <path d="M 180 110 L 215 110 M 205 100 L 215 110 L 205 120" stroke="#3D3929" />
                    <text x="30" y="200" fontSize="14" fontFamily="Caveat, cursive" stroke="none" fill="#3D3929">+ Anna review Apr 12</text>
                    <text x="30" y="225" fontSize="14" fontFamily="Caveat, cursive" stroke="none" fill="#3D3929">+ Demo dry-run Apr 18</text>
                  </g>
                </svg>
                <div style={{ position: "absolute", left: 10, bottom: 10, background: "rgba(255,255,255,0.9)", padding: "4px 10px", borderRadius: 6, fontSize: 11, color: "var(--nm-text-3)", fontWeight: 600 }}>BEFORE</div>
              </div>
            </Card>

            <Card padding="none">
              <div style={{ padding: "10px 16px", borderBottom: "1px solid var(--nm-border)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <Icon name="wand" size={14} style={{ color: "var(--nm-accent)" }} />
                  <span style={{ fontWeight: 600, fontSize: 13 }}>Structured output</span>
                  <Badge tone="success" icon="check">processed</Badge>
                </div>
                <span style={{ fontSize: 11, color: "var(--nm-text-3)" }}>1.4 s on RTX 3060</span>
              </div>
              <div style={{ padding: 16, fontSize: 13, lineHeight: 1.6, position: "relative" }}>
                <div style={{ position: "absolute", right: 16, top: 16, fontSize: 11, color: "var(--nm-text-3)", background: "var(--nm-bg-soft)", padding: "2px 8px", borderRadius: 6, fontWeight: 600 }}>AFTER</div>
                <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>Title</div>
                <div style={{ fontWeight: 600, marginBottom: 12, color: "var(--nm-text)" }}>Q3 Roadmap (whiteboard)</div>
                <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>Milestones</div>
                <ul style={{ margin: "4px 0 12px", paddingLeft: 18 }}>
                  <li>v0.2 vision pipeline</li>
                  <li>iPhone shortcut import</li>
                  <li>Kaggle submission</li>
                </ul>
                <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>Dates extracted</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, margin: "6px 0 12px" }}>
                  <Badge tone="info"><Icon name="calendar" size={10} /> Apr 12 — Anna review</Badge>
                  <Badge tone="info"><Icon name="calendar" size={10} /> Apr 18 — Demo dry-run</Badge>
                  <Badge tone="danger"><Icon name="flame" size={10} /> May 31 — Deadline</Badge>
                </div>
                <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>People</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
                  <Badge tone="accent"><Icon name="user" size={10} /> Anna</Badge>
                </div>
              </div>
            </Card>
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "12px 16px", background: "var(--nm-bg-elev)", border: "1px solid var(--nm-border)", borderRadius: 12 }}>
            <div style={{ fontSize: 13, color: "var(--nm-text-2)" }}>Confidence: <strong>0.87</strong>  ·  Review the output, then save to ChromaDB or discard.</div>
            <div style={{ display: "flex", gap: 8 }}>
              <Button onClick={() => { setHasImage(false); toast("Discarded"); }}>Discard</Button>
              <Button icon="edit">Edit</Button>
              <Button variant="primary" icon="check" onClick={() => toast("Saved to ChromaDB")}>Save note</Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

window.PhotoTab = PhotoTab;

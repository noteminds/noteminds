/* eslint-disable */
/* Sync tab — QR + URL + latest sync chip + recent imports list */

function SyncTab() {
  const toast = useToast();
  const recents = [
    { ts: "12 min ago", title: "Idea: graph mini-map overlay", src: "iPhone Shortcut", size: "412 B" },
    { ts: "1 h ago", title: "Task: rebuild ChromaDB index Friday", src: "iPhone Shortcut", size: "188 B" },
    { ts: "Yesterday 18:04", title: "Meeting note: Andrew - latency budget", src: "iPhone Shortcut", size: "2.1 KB" },
    { ts: "Yesterday 09:11", title: "Reference: Kokoro voice IDs (en)", src: "iPhone Shortcut", size: "640 B" },
    { ts: "Apr 14", title: "Task: write Kaggle write-up draft", src: "iPhone Shortcut", size: "94 B" },
  ];
  const url = "http://192.168.1.42:7860/api/import_note";

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="WiFi sync"
        subtitle="Send notes from your iPhone (via Shortcut) directly to this machine. LAN only — never leaves your network."
        actions={<Badge tone="success" dot>Endpoint live</Badge>}
      />

      <div style={{ display: "grid", gridTemplateColumns: "260px 1fr", gap: 16 }}>
        <Card>
          <SectionLabelLocalSync>Point your iPhone here</SectionLabelLocalSync>
          <div style={{ marginTop: 10, padding: 14, background: "white", border: "1px solid var(--nm-border)", borderRadius: 12, display: "grid", placeItems: "center" }}>
            <QRCode />
          </div>
          <div style={{ fontSize: 11, color: "var(--nm-text-3)", marginTop: 10, textAlign: "center" }}>Scan in the Shortcuts app</div>
        </Card>

        <div className="nm-col" style={{ gap: 16 }}>
          <Card>
            <SectionLabelLocalSync>Endpoint URL</SectionLabelLocalSync>
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <input className="nm-input nm-mono" value={url} readOnly style={{ fontSize: 12.5 }} />
              <Button icon="copy" onClick={() => { navigator.clipboard?.writeText(url); toast("Copied"); }}>Copy</Button>
            </div>
            <div style={{ marginTop: 12, fontSize: 12, color: "var(--nm-text-3)" }}>
              POST a JSON payload <code className="nm-mono" style={{ background: "var(--nm-bg-soft)", padding: "1px 6px", borderRadius: 4 }}>{`{ "text": "…" }`}</code> to this URL. The note is processed by the same pipeline as manual entry.
            </div>
          </Card>

          <div className="nm-stats-grid">
            <Stat label="Latest sync" value="12 min ago" icon="clock" />
            <Stat label="Imported today" value="3" icon="upload" accent />
            <Stat label="Imported (all time)" value="84" icon="database" />
            <Stat label="Bytes inbound" value="4.2 KB" icon="network" />
          </div>
        </div>
      </div>

      <div>
        <div style={{ display: "flex", alignItems: "center", marginBottom: 10 }}>
          <SectionLabelLocalSync>Recent imports</SectionLabelLocalSync>
          <span style={{ flex: 1 }} />
          <Button size="sm" icon="refresh" onClick={() => toast("Refreshed")}>Refresh</Button>
        </div>
        <Card padding="none">
          {recents.map((r, i) => (
            <div key={i} style={{ display: "flex", alignItems: "center", gap: 12, padding: "12px 16px", borderTop: i ? "1px solid var(--nm-border)" : "none" }}>
              <div style={{ width: 28, height: 28, borderRadius: 8, background: "var(--nm-accent-soft)", display: "grid", placeItems: "center", flexShrink: 0 }}>
                <Icon name="upload" size={14} style={{ color: "var(--nm-accent)" }} />
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 500, fontSize: 13.5 }}>{r.title}</div>
                <div style={{ fontSize: 11, color: "var(--nm-text-3)", marginTop: 2 }}>{r.ts}  ·  {r.src}  ·  {r.size}</div>
              </div>
              <Button size="sm" icon="open_in" title="Open" />
            </div>
          ))}
        </Card>
      </div>

      <Card>
        <SectionLabelLocalSync>iPhone setup</SectionLabelLocalSync>
        <ol style={{ paddingLeft: 22, fontSize: 13, color: "var(--nm-text-2)", lineHeight: 1.7, margin: "10px 0 0" }}>
          <li>Open Shortcuts → <strong>+</strong> → name it "Send to NoteMinds".</li>
          <li>Add action <strong>Get Contents of URL</strong>. Method POST, URL above, Body JSON <code className="nm-mono" style={{ background: "var(--nm-bg-soft)", padding: "1px 6px", borderRadius: 4 }}>{`{"text": "<Shortcut Input>"}`}</code>.</li>
          <li>Settings → toggle <strong>Show in Share Sheet</strong>. Done.</li>
        </ol>
      </Card>
    </div>
  );
}

function QRCode() {
  // A static, decorative QR-style block grid (deterministic). No external lib.
  const size = 21;
  const cells = [];
  // Seeded pseudo-random
  let s = 17;
  const rnd = () => { s = (s * 9301 + 49297) % 233280; return s / 233280; };
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      const inFinder = (r < 7 && c < 7) || (r < 7 && c >= size-7) || (r >= size-7 && c < 7);
      if (inFinder) continue;
      if (rnd() > 0.55) cells.push([r, c]);
    }
  }
  const cell = 7;
  const finder = (r, c) => (
    <g>
      <rect x={c*cell} y={r*cell} width={cell*7} height={cell*7} fill="#3D3929" />
      <rect x={(c+1)*cell} y={(r+1)*cell} width={cell*5} height={cell*5} fill="white" />
      <rect x={(c+2)*cell} y={(r+2)*cell} width={cell*3} height={cell*3} fill="#3D3929" />
    </g>
  );
  return (
    <svg width={size*cell} height={size*cell} viewBox={`0 0 ${size*cell} ${size*cell}`}>
      <rect width={size*cell} height={size*cell} fill="white" />
      {cells.map(([r,c],i) => <rect key={i} x={c*cell} y={r*cell} width={cell} height={cell} fill="#3D3929" />)}
      {finder(0,0)} {finder(0,size-7)} {finder(size-7,0)}
    </svg>
  );
}

function SectionLabelLocalSync({ children }) {
  return <div style={{ fontSize: 10, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>{children}</div>;
}

window.SyncTab = SyncTab;

/* eslint-disable */
/* Privacy tab — hero zero card, sparklines, verification dialogs */

function PrivacyTab() {
  const [verifyOpen, setVerifyOpen] = React.useState(null);

  const counters = [
    { label: "Local inference calls", value: "1,247", delta: "↑ 142 last 24h", icon: "zap", spark: [3, 5, 4, 8, 7, 12, 10, 14, 18, 16, 20, 22] },
    { label: "Notes processed", value: "142", delta: "↑ 8 last 24h", icon: "add_note", spark: [0, 1, 2, 1, 3, 2, 4, 5, 3, 6, 7, 8] },
    { label: "Embedding queries", value: "3,418", delta: "↑ 287 last 24h", icon: "search", spark: [12, 18, 22, 19, 28, 24, 31, 36, 32, 40, 44, 46] },
    { label: "Whisper transcriptions", value: "84", delta: "↑ 6 last 24h", icon: "mic", spark: [0, 1, 1, 0, 2, 1, 3, 2, 4, 3, 5, 6] },
    { label: "TTS syntheses", value: "57", delta: "↑ 4 last 24h", icon: "volume", spark: [0, 1, 0, 1, 2, 1, 3, 2, 3, 4, 3, 4] },
    { label: "Graph rebuilds", value: "12", delta: "↑ 1 last 24h", icon: "hub", spark: [0, 0, 1, 0, 0, 1, 0, 1, 0, 1, 1, 1] },
  ];

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Privacy"
        subtitle="Live counters of everything that happens on this machine — and a definitive count of what leaves it."
      />

      {/* Hero zero card */}
      <Card padding="lg" style={{ background: "linear-gradient(135deg, #ECFDF5 0%, #D1FAE5 100%)", border: "1px solid #A7F3D0" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 24, flexWrap: "wrap" }}>
          <div style={{ width: 64, height: 64, borderRadius: 16, background: "white", display: "grid", placeItems: "center", boxShadow: "0 2px 8px rgba(21,128,61,0.15)", flexShrink: 0 }}>
            <Icon name="shield_check" size={36} style={{ color: "var(--nm-success)" }} stroke={1.6} />
          </div>
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={{ fontSize: 11, color: "var(--nm-success)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 700 }}>Verified since boot · {new Date().toLocaleString("en-US", { weekday: "short", hour: "2-digit", minute: "2-digit" })}</div>
            <div style={{ fontSize: 38, fontWeight: 700, color: "var(--nm-text)", letterSpacing: -0.03, marginTop: 4, lineHeight: 1 }}>0 bytes <span style={{ fontSize: 18, color: "var(--nm-success)", fontWeight: 600 }}>sent to the internet</span></div>
            <div style={{ marginTop: 6, color: "var(--nm-text-2)", fontSize: 13 }}>Outbound traffic to any non-localhost host since this process started.</div>
          </div>
          <div style={{ flexShrink: 0 }}>
            <Sparkline data={[0,0,0,0,0,0,0,0,0,0,0,0]} w={140} h={40} color="#15803D" />
            <div style={{ fontSize: 11, color: "var(--nm-success)", textAlign: "center", marginTop: 4, fontWeight: 600 }}>flat at zero</div>
          </div>
        </div>
      </Card>

      <SectionLabelLocalPriv>Local activity (last 24h)</SectionLabelLocalPriv>
      <div className="nm-stats-grid">
        {counters.map((c, i) => (
          <Card key={i} className="nm-stat" padding="none">
            <div style={{ padding: 14 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <div className="nm-stat__label">{c.label}</div>
                <Icon name={c.icon} size={14} style={{ color: "var(--nm-text-4)" }} />
              </div>
              <div className="nm-stat__value">{c.value}</div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", marginTop: 6 }}>
                <div className="nm-stat__delta" style={{ color: "var(--nm-success)" }}>{c.delta}</div>
                <Sparkline data={c.spark} w={70} h={20} />
              </div>
            </div>
          </Card>
        ))}
      </div>

      <SectionLabelLocalPriv>Verify it yourself</SectionLabelLocalPriv>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 12 }}>
        {[
          { id: "devtools", title: "Chrome DevTools", body: "Open Network tab. Reload. Click each request — every URL is localhost or /static.", icon: "scan" },
          { id: "netstat", title: "netstat / lsof", body: "Inspect active sockets at the OS level. Mnemo only binds 7860 on localhost.", icon: "network" },
          { id: "wireshark", title: "Wireshark", body: "Capture on your active interface. Filter by this PID. You'll see only loopback.", icon: "shield" },
        ].map(v => (
          <Card key={v.id} className="nm-card" onClick={() => setVerifyOpen(v.id)} style={{ cursor: "pointer" }}>
            <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
              <div style={{ width: 36, height: 36, borderRadius: 8, background: "var(--nm-accent-soft)", display: "grid", placeItems: "center", flexShrink: 0 }}>
                <Icon name={v.icon} size={18} style={{ color: "var(--nm-accent)" }} />
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>{v.title}</div>
                <div style={{ fontSize: 12, color: "var(--nm-text-3)", lineHeight: 1.5 }}>{v.body}</div>
                <div style={{ marginTop: 8, fontSize: 12, color: "var(--nm-accent)", fontWeight: 600, display: "flex", alignItems: "center", gap: 4 }}>How to verify <Icon name="arrow_right" size={12} /></div>
              </div>
            </div>
          </Card>
        ))}
      </div>

      <Modal open={!!verifyOpen} onClose={() => setVerifyOpen(null)} width={520}>
        {verifyOpen && <VerifyDialog id={verifyOpen} onClose={() => setVerifyOpen(null)} />}
      </Modal>
    </div>
  );
}

function VerifyDialog({ id, onClose }) {
  const content = {
    devtools: {
      title: "Verify with Chrome DevTools",
      steps: [
        "Open this page (http://localhost:7860).",
        "Right-click → Inspect → switch to the Network tab.",
        "Check 'Disable cache' and hit Reload.",
        "Click through every tab: Mnemo, Add Note, Search, Graph, Tasks, Schedule, Study, Photo, Sync, Privacy, Settings.",
        "Sort by Domain. You should see only localhost:7860 (or /_nm/, /static/).",
        "If anything else appears — fonts.googleapis.com, unpkg, cdnjs — open an issue. That's a regression, not a feature.",
      ],
    },
    netstat: {
      title: "Verify with netstat / lsof",
      steps: [
        "macOS / Linux: lsof -p $(pgrep -f noteminds) | grep -i tcp",
        "Windows (PowerShell): Get-NetTCPConnection -OwningProcess (Get-Process noteminds).Id",
        "You'll see one listening socket on port 7860, bound to 127.0.0.1 or 0.0.0.0 (LAN sync).",
        "Established connections: only loopback. No outbound to public IPs.",
      ],
      mono: true,
    },
    wireshark: {
      title: "Verify with Wireshark",
      steps: [
        "Install Wireshark, start a capture on your active network interface (Wi-Fi or Ethernet).",
        "In Wireshark, set capture filter: not host 127.0.0.1",
        "Use NoteMinds normally: add a note, search, run a quiz, transcribe a voice command.",
        "Stop the capture. Filter by your process IP — there should be zero packets matching NoteMinds activity.",
        "Loopback traffic is invisible by design — that's the entire point.",
      ],
    },
  }[id];
  return (
    <div style={{ padding: 24 }}>
      <div style={{ display: "flex", alignItems: "center", marginBottom: 16 }}>
        <h3 style={{ fontSize: 18, flex: 1 }}>{content.title}</h3>
        <Button icon="close" onClick={onClose} />
      </div>
      <ol style={{ paddingLeft: 22, margin: 0, color: "var(--nm-text-2)", fontSize: 13.5, lineHeight: 1.7 }}>
        {content.steps.map((s, i) => (
          <li key={i} style={{ marginBottom: 6 }}>
            {content.mono && /^[a-z]+(\s+[a-z\-]+|\s+--?)/i.test(s) ? <code className="nm-mono" style={{ background: "var(--nm-bg-soft)", padding: "2px 8px", borderRadius: 4, display: "inline-block" }}>{s}</code> : s}
          </li>
        ))}
      </ol>
      <div style={{ marginTop: 20, paddingTop: 16, borderTop: "1px solid var(--nm-border)", display: "flex", justifyContent: "flex-end", gap: 8 }}>
        <Button onClick={onClose}>Close</Button>
        <Button variant="primary" icon="check" onClick={onClose}>Got it</Button>
      </div>
    </div>
  );
}

function SectionLabelLocalPriv({ children }) {
  return <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600, marginTop: 8 }}>{children}</div>;
}

window.PrivacyTab = PrivacyTab;

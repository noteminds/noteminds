/* eslint-disable */
/* Settings tab — sections: Voice / Data / Diagnostics / About */

function SettingsTab() {
  const [section, setSection] = React.useState("voice");
  const sections = [
    { id: "voice", label: "Voice", icon: "volume" },
    { id: "data", label: "Data", icon: "database" },
    { id: "diagnostics", label: "Diagnostics", icon: "flask" },
    { id: "about", label: "About", icon: "info" },
  ];

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Settings"
        subtitle="Configure voice, manage local data, run diagnostics."
      />

      <div style={{ display: "grid", gridTemplateColumns: "180px 1fr", gap: 16 }}>
        <div className="nm-col" style={{ gap: 2 }}>
          {sections.map(s => (
            <button key={s.id} onClick={() => setSection(s.id)} className={`nm-sidebar__item ${s.id === section ? "is-active" : ""}`}>
              <Icon name={s.icon} size={15} />
              {s.label}
            </button>
          ))}
        </div>
        <div>
          {section === "voice" && <VoiceSection />}
          {section === "data" && <DataSection />}
          {section === "diagnostics" && <DiagSection />}
          {section === "about" && <AboutSection />}
        </div>
      </div>
    </div>
  );
}

function Row({ title, sub, children }) {
  return (
    <div style={{ display: "flex", alignItems: "center", padding: "14px 0", borderBottom: "1px solid var(--nm-border)", gap: 16 }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontWeight: 500 }}>{title}</div>
        {sub && <div style={{ fontSize: 12, color: "var(--nm-text-3)", marginTop: 2 }}>{sub}</div>}
      </div>
      <div style={{ flexShrink: 0 }}>{children}</div>
    </div>
  );
}

function Toggle({ on, onChange }) {
  return (
    <button onClick={() => onChange(!on)} style={{ width: 38, height: 22, borderRadius: 999, border: 0, background: on ? "var(--nm-accent)" : "var(--nm-border-strong)", position: "relative", cursor: "pointer", padding: 0, transition: "background 140ms" }}>
      <span style={{ position: "absolute", top: 2, left: on ? 18 : 2, width: 18, height: 18, borderRadius: "50%", background: "white", boxShadow: "0 1px 3px rgba(0,0,0,0.2)", transition: "left 160ms" }} />
    </button>
  );
}

function VoiceSection() {
  const [voice, setVoice] = React.useState("bella");
  const [tts, setTts] = React.useState(true);
  const [mic, setMic] = React.useState(false);
  const voices = ["bella", "emma", "isabella", "nova", "sarah"];
  return (
    <Card>
      <Row title="Speak responses out loud" sub="Kokoro TTS, English only. Cyrillic and CJK skip TTS automatically.">
        <Toggle on={tts} onChange={setTts} />
      </Row>
      <Row title="Voice" sub="Choose from local Kokoro voices.">
        <select className="nm-select" value={voice} onChange={e => setVoice(e.target.value)} style={{ width: 140 }}>
          {voices.map(v => <option key={v}>{v}</option>)}
        </select>
      </Row>
      <Row title="Voice command (push-to-talk)" sub="Browser MediaRecorder → Whisper. Hold Space anywhere in the app.">
        <Toggle on={mic} onChange={setMic} />
      </Row>
      <Row title="Test voice" sub="Plays a one-line sample using the selected voice.">
        <Button icon="volume" variant="secondary">Play sample</Button>
      </Row>
    </Card>
  );
}

function DataSection() {
  return (
    <>
      <Card>
        <Row title="Notes database (ChromaDB)" sub="~/.noteminds/chroma_db  ·  142 notes  ·  4.8 MB">
          <Button icon="open_in">Reveal in Finder</Button>
        </Row>
        <Row title="Chat history" sub="Last 40 exchanges, JSON.">
          <Button icon="trash" variant="danger">Clear</Button>
        </Row>
        <Row title="Tasks · Schedule · Cards" sub="Local JSON files. Backed up to your own disk on every change.">
          <Button icon="download">Export all</Button>
        </Row>
        <Row title="Sample notes" sub="Pre-populated demo data. Useful when starting fresh.">
          <Button icon="refresh">Reload</Button>
        </Row>
      </Card>
      <Card style={{ marginTop: 12, background: "var(--nm-danger-bg)", borderColor: "rgba(185,28,28,0.25)" }}>
        <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
          <Icon name="warning" size={22} style={{ color: "var(--nm-danger)", marginTop: 2 }} />
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 600, color: "var(--nm-danger)" }}>Danger zone</div>
            <div style={{ fontSize: 13, color: "var(--nm-text-2)", marginTop: 4 }}>Wipe every note, task, schedule entry, flashcard, and chat message. Cannot be undone.</div>
          </div>
          <Button variant="danger" icon="trash">Wipe local data</Button>
        </div>
      </Card>
    </>
  );
}

function DiagSection() {
  const rows = [
    ["Python", "3.12.10"],
    ["llama.cpp", "b3947"],
    ["Gemma 4 E2B (Q4_K_M)", "~2.9 GB resident"],
    ["VRAM", "3.1 / 6.0 GB"],
    ["ChromaDB", "0.5.0"],
    ["Whisper (small.en)", "loaded"],
    ["Kokoro", "v0.19  ·  5 voices"],
    ["FastAPI port", "7860 (localhost + LAN)"],
  ];
  return (
    <Card>
      <SectionLabel>System</SectionLabel>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "8px 24px", fontSize: 13, marginTop: 10 }}>
        {rows.map(([k,v]) => (
          <div key={k} style={{ display: "flex", justifyContent: "space-between", padding: "6px 0", borderBottom: "1px solid var(--nm-border)" }}>
            <span style={{ color: "var(--nm-text-3)" }}>{k}</span>
            <span className="nm-mono" style={{ color: "var(--nm-text)", fontSize: 12 }}>{v}</span>
          </div>
        ))}
      </div>
      <div style={{ display: "flex", gap: 8, marginTop: 16 }}>
        <Button icon="refresh">Reload model</Button>
        <Button icon="download">Copy diagnostics</Button>
        <Button icon="flask" variant="ghost">Run smoke test</Button>
      </div>
    </Card>
  );
}

function AboutSection() {
  return (
    <Card padding="lg">
      <div style={{ display: "flex", gap: 14, alignItems: "center", marginBottom: 16 }}>
        <Mark size={48} radius={12} />
        <div>
          <div style={{ fontSize: 18, fontWeight: 600 }}>NoteMinds</div>
          <div style={{ color: "var(--nm-text-3)", fontSize: 13 }}>v0.2.0  ·  Apache 2.0</div>
        </div>
      </div>

      <div style={{ fontSize: 14, lineHeight: 1.6, color: "var(--nm-text-2)" }}>A fully offline personal AI assistant for notes, tasks, and study. Built with Gemma 4 E2B, ChromaDB, Whisper, Kokoro, and a great deal of attention to keeping every byte on this machine.</div>

      <div style={{ marginTop: 18, padding: "14px 16px", background: "var(--nm-success-bg)", borderRadius: 10, display: "flex", alignItems: "center", gap: 12 }}>
        <Icon name="shield_check" size={20} style={{ color: "var(--nm-success)" }} stroke={1.7} />
        <div style={{ fontWeight: 700, color: "var(--nm-success)", letterSpacing: 0.04 }}>100% local  ·  0 cloud</div>
      </div>

      <div style={{ marginTop: 16, display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Button icon="link">GitHub</Button>
        <Button icon="book">Kaggle write-up</Button>
        <Button icon="info">Changelog</Button>
        <Button icon="heart" variant="ghost">Credits</Button>
      </div>
    </Card>
  );
}

function SectionLabel({ children }) {
  return <div style={{ fontSize: 10, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>{children}</div>;
}

window.SettingsTab = SettingsTab;

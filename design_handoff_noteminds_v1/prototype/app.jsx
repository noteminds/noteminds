/* eslint-disable */
/* NoteMinds shell — header, sidebar nav, page router, onboarding gate */

const TABS = [
  { id: "chat", label: "Mnemo", icon: "chat", count: null },
  { id: "add", label: "Add Note", icon: "add_note", count: null },
  { id: "search", label: "Search", icon: "search", count: null },
  { id: "graph", label: "Graph", icon: "hub", count: null },
  { id: "tasks", label: "Tasks", icon: "task", count: 4 },
  { id: "schedule", label: "Schedule", icon: "calendar", count: 3 },
  { id: "study", label: "Study", icon: "school", count: 3 },
  { id: "photo", label: "Photo", icon: "photo", count: null },
  { id: "sync", label: "Sync", icon: "sync", count: null },
  { id: "privacy", label: "Privacy", icon: "lock", count: null },
  { id: "settings", label: "Settings", icon: "settings", count: null },
];

function App() {
  const defaults = window.__nm_tweak_defaults || {};
  const [t, setTweak] = useTweaks(defaults);
  const [active, setActive] = React.useState(t.startTab || "chat");
  const [onboardingOpen, setOnboardingOpen] = React.useState(!!t.showOnboarding);

  React.useEffect(() => {
    if (t.showOnboarding) setOnboardingOpen(true);
  }, [t.showOnboarding]);

  React.useEffect(() => {
    if (t.startTab && t.startTab !== active) setActive(t.startTab);
  }, [t.startTab]);

  const tabs = [
    { id: "chat",     comp: ChatTab },
    { id: "add",      comp: AddNoteTab },
    { id: "search",   comp: SearchTab },
    { id: "graph",    comp: GraphTab },
    { id: "tasks",    comp: TasksTab },
    { id: "schedule", comp: ScheduleTab },
    { id: "study",    comp: StudyTab },
    { id: "photo",    comp: PhotoTab },
    { id: "sync",     comp: SyncTab },
    { id: "privacy",  comp: PrivacyTab },
    { id: "settings", comp: SettingsTab },
  ];
  const ActiveComp = tabs.find(x => x.id === active)?.comp || ChatTab;

  const vramGB = parseFloat(t.vram || 3.1);
  const vramWarn = vramGB > 5;

  return (
    <ToastProvider>
      <div className="nm-app">
        {/* Header */}
        <div className="nm-header">
          <div className="nm-header__brand">
            <Mark size={30} radius={8} />
            <div className="nm-header__title">NoteMinds</div>
            <span className="nm-header__divider">·</span>
            <div className="nm-header__sub">Local AI for your notes</div>
          </div>
          <div className="nm-header__spacer" />
          <div className="nm-header__meta">
            <span className="nm-pill nm-pill--offline">Offline</span>
            <span className={"nm-pill nm-pill--vram" + (vramWarn ? " is-warn" : "")}>{vramGB.toFixed(1)} / 6.0 GB VRAM</span>
            <Button size="sm" icon="info" title="Show onboarding" onClick={() => setOnboardingOpen(true)} />
          </div>
        </div>

        {/* Shell */}
        <div className="nm-shell">
          {/* Sidebar */}
          <nav className="nm-sidebar">
            <div className="nm-sidebar__group">Workspace</div>
            {TABS.slice(0, 4).map(tb => (
              <button key={tb.id} onClick={() => setActive(tb.id)} className={`nm-sidebar__item ${active === tb.id ? "is-active" : ""}`}>
                <Icon name={tb.icon} size={15} /> {tb.label}
                {tb.count != null && <span className="nm-sidebar__count">{tb.count}</span>}
              </button>
            ))}
            <div className="nm-sidebar__group">Plan</div>
            {TABS.slice(4, 7).map(tb => (
              <button key={tb.id} onClick={() => setActive(tb.id)} className={`nm-sidebar__item ${active === tb.id ? "is-active" : ""}`}>
                <Icon name={tb.icon} size={15} /> {tb.label}
                {tb.count != null && <span className="nm-sidebar__count">{tb.count}</span>}
              </button>
            ))}
            <div className="nm-sidebar__group">Capture &amp; system</div>
            {TABS.slice(7).map(tb => (
              <button key={tb.id} onClick={() => setActive(tb.id)} className={`nm-sidebar__item ${active === tb.id ? "is-active" : ""}`}>
                <Icon name={tb.icon} size={15} /> {tb.label}
                {tb.count != null && <span className="nm-sidebar__count">{tb.count}</span>}
              </button>
            ))}
            <div className="nm-sidebar__footer">
              <Icon name="shield_check" size={14} style={{ color: "var(--nm-success)" }} />
              <span>Offline since boot</span>
            </div>
          </nav>

          {/* Main */}
          <main className="nm-main">
            <div className="nm-content">
              <ActiveComp />
            </div>
          </main>
        </div>

        <Onboarding open={onboardingOpen} onClose={() => { setOnboardingOpen(false); setTweak("showOnboarding", false); }} />

        <TweaksPanel title="NoteMinds tweaks">
          <TweakSection label="Demo state">
            <TweakSelect label="Start tab" value={t.startTab} onChange={v => setTweak("startTab", v)} options={TABS.map(x => ({ value: x.id, label: x.label }))} />
            <TweakButton label="Replay onboarding" onClick={() => setOnboardingOpen(true)} />
          </TweakSection>
          <TweakSection label="Header status">
            <TweakSlider label="VRAM (GB)" value={vramGB} unit=" GB" onChange={v => setTweak("vram", v)} min={1} max={6} step={0.1} />
          </TweakSection>
        </TweaksPanel>
      </div>
    </ToastProvider>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);

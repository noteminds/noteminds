/* eslint-disable */
/* Onboarding stepper — 3 steps */

function Onboarding({ open, onClose }) {
  const [step, setStep] = React.useState(0);
  const steps = [
    {
      title: "Meet Mnemo",
      body: "Your local AI assistant for notes, tasks, and study. Powered by Gemma 4 E2B, running entirely on your GPU.",
      content: <MeetSlide />,
    },
    {
      title: "Three things to try",
      body: "Mnemo is built around three loops. Pick whichever fits the moment — they all reinforce each other.",
      content: <ThingsSlide />,
    },
    {
      title: "Privacy verified",
      body: "Every operation runs locally. You can prove it yourself with DevTools, netstat, or Wireshark.",
      content: <PrivacySlide />,
    },
  ];
  const s = steps[step];

  if (!open) return null;
  return (
    <Modal open={open} onClose={onClose} width={620}>
      <div style={{ padding: 0 }}>
        {/* Stepper bar */}
        <div style={{ padding: "18px 24px 0", display: "flex", alignItems: "center", gap: 10 }}>
          {steps.map((_, i) => (
            <React.Fragment key={i}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <div style={{ width: 22, height: 22, borderRadius: 999, background: i <= step ? "var(--nm-accent)" : "var(--nm-bg-soft)", color: i <= step ? "white" : "var(--nm-text-3)", display: "grid", placeItems: "center", fontSize: 11, fontWeight: 700, border: i === step ? "0" : i < step ? "0" : "1px solid var(--nm-border-strong)" }}>
                  {i < step ? <Icon name="check" size={12} /> : i + 1}
                </div>
                <span style={{ fontSize: 12, fontWeight: 600, color: i === step ? "var(--nm-text)" : "var(--nm-text-3)" }}>{steps[i].title.split(" ")[0]}</span>
              </div>
              {i < steps.length - 1 && <div style={{ flex: 1, height: 2, background: i < step ? "var(--nm-accent)" : "var(--nm-border)", borderRadius: 1 }} />}
            </React.Fragment>
          ))}
        </div>

        <div style={{ padding: "20px 24px 24px" }}>
          <div style={{ fontSize: 20, fontWeight: 600, letterSpacing: -0.02 }}>{s.title}</div>
          <div style={{ color: "var(--nm-text-3)", fontSize: 13, marginTop: 4 }}>{s.body}</div>
          <div style={{ marginTop: 18 }}>{s.content}</div>
        </div>

        <div style={{ padding: "14px 24px", borderTop: "1px solid var(--nm-border)", display: "flex", alignItems: "center", justifyContent: "space-between", background: "var(--nm-bg-soft)", borderBottomLeftRadius: 18, borderBottomRightRadius: 18 }}>
          <Button onClick={onClose}>Skip tour</Button>
          <div style={{ display: "flex", gap: 8 }}>
            {step > 0 && <Button icon="arrow_left" onClick={() => setStep(step - 1)}>Back</Button>}
            {step < steps.length - 1 ? (
              <Button variant="primary" iconRight="arrow_right" onClick={() => setStep(step + 1)}>Next</Button>
            ) : (
              <Button variant="primary" icon="check" onClick={onClose}>Get started</Button>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}

function MeetSlide() {
  return (
    <div style={{ padding: "20px 0", display: "flex", flexDirection: "column", alignItems: "center", gap: 18 }}>
      <div style={{ position: "relative", width: 96, height: 96, display: "grid", placeItems: "center" }}>
        <div style={{ position: "absolute", inset: 0, borderRadius: "50%", background: "var(--nm-accent-soft)", animation: "nm-ping 2.4s ease-out infinite" }} />
        <div style={{ position: "absolute", inset: 16, borderRadius: "50%", background: "var(--nm-accent-border)", animation: "nm-ping 2.4s ease-out 0.4s infinite" }} />
        <Mark size={56} radius={14} style={{ boxShadow: "0 6px 20px rgba(201,100,66,0.3)" }} />
      </div>
      <div style={{ textAlign: "center", fontSize: 13.5, color: "var(--nm-text-2)", maxWidth: 420, lineHeight: 1.6 }}>
        Mnemo turns raw thoughts into a searchable knowledge graph. Capture quickly, ask anything, study what you forget. Nothing ever leaves your machine.
      </div>
    </div>
  );
}

function ThingsSlide() {
  const items = [
    { icon: "chat", title: "Ask Mnemo", body: 'Try "what\'s on my schedule?" or "summarise the Q3 roadmap".' },
    { icon: "add_note", title: "Capture a note", body: "Paste any thought in Add Note. Gemma 4 categorises and tags it." },
    { icon: "school", title: "Quiz yourself", body: "Study → pick a topic from your notes, get active recall + SM-2 spacing." },
  ];
  return (
    <div className="nm-col" style={{ gap: 10 }}>
      {items.map(it => (
        <div key={it.title} style={{ display: "flex", gap: 14, padding: "12px 14px", border: "1px solid var(--nm-border)", borderRadius: 12, alignItems: "flex-start", background: "var(--nm-bg-elev)" }}>
          <div style={{ width: 36, height: 36, borderRadius: 8, background: "var(--nm-accent-soft)", display: "grid", placeItems: "center", flexShrink: 0 }}>
            <Icon name={it.icon} size={18} style={{ color: "var(--nm-accent)" }} />
          </div>
          <div>
            <div style={{ fontWeight: 600 }}>{it.title}</div>
            <div style={{ fontSize: 12.5, color: "var(--nm-text-3)", marginTop: 2, lineHeight: 1.5 }}>{it.body}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

function PrivacySlide() {
  return (
    <div>
      {/* Mini-preview of Privacy tab */}
      <div style={{ background: "linear-gradient(135deg, #ECFDF5 0%, #D1FAE5 100%)", border: "1px solid #A7F3D0", borderRadius: 12, padding: "14px 16px", display: "flex", alignItems: "center", gap: 14 }}>
        <Icon name="shield_check" size={32} style={{ color: "var(--nm-success)" }} stroke={1.6} />
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 11, color: "var(--nm-success)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 700 }}>Verified · since boot</div>
          <div style={{ fontWeight: 700, fontSize: 22, color: "var(--nm-text)", letterSpacing: -0.02 }}>0 bytes sent</div>
        </div>
        <Sparkline data={[0,0,0,0,0,0,0,0,0,0]} w={80} h={28} color="#15803D" />
      </div>
      <div style={{ marginTop: 14, fontSize: 13, color: "var(--nm-text-2)", lineHeight: 1.6 }}>
        The Privacy tab keeps a live counter and links to three verification methods. If you ever see a non-zero outbound, it's a regression — and Mnemo will tell you which call did it.
      </div>
      <div style={{ marginTop: 12, fontStyle: "italic", color: "var(--nm-text-3)", fontSize: 12, textAlign: "center" }}>"No data ever leaves this device."</div>
    </div>
  );
}

window.Onboarding = Onboarding;

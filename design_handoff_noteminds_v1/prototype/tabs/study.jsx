/* eslint-disable */
/* Study tab — sub-tabs with summary line; Quiz / Flashcards / Plan / Gaps */

function StudyTab() {
  const [sub, setSub] = React.useState("flashcards");
  const subs = [
    { id: "quiz", label: "Quiz", icon: "flask", summary: "2 quizzes this week" },
    { id: "flashcards", label: "Flashcards", icon: "layers", summary: "3 cards due today" },
    { id: "plan", label: "Study plan", icon: "calendar", summary: "On track for May 31" },
    { id: "gaps", label: "Knowledge gaps", icon: "warning", summary: "1 weak topic detected" },
  ];
  const active = subs.find(s => s.id === sub);

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Study"
        subtitle="Active recall, spaced repetition, gap detection — all driven by your notes."
      />

      <div style={{ display: "flex", gap: 4, padding: 4, background: "var(--nm-bg-elev)", border: "1px solid var(--nm-border)", borderRadius: 12 }}>
        {subs.map(s => (
          <button key={s.id} onClick={() => setSub(s.id)} style={{ flex: 1, display: "flex", alignItems: "center", gap: 8, padding: "8px 12px", border: 0, borderRadius: 8, background: s.id === sub ? "var(--nm-accent-soft)" : "transparent", color: s.id === sub ? "var(--nm-accent)" : "var(--nm-text-2)", cursor: "pointer", fontSize: 13, fontWeight: 600, justifyContent: "center" }}>
            <Icon name={s.icon} size={14} /> {s.label}
          </button>
        ))}
      </div>

      <Card>
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
          <Icon name="info" size={14} style={{ color: "var(--nm-accent)" }} />
          <span style={{ fontSize: 13, color: "var(--nm-text-2)" }}><strong style={{ color: "var(--nm-text)" }}>{active.summary}.</strong>  Review now to stay on schedule.</span>
        </div>
      </Card>

      {sub === "quiz" && <QuizPanel />}
      {sub === "flashcards" && <FlashcardsPanel />}
      {sub === "plan" && <PlanPanel />}
      {sub === "gaps" && <GapsPanel />}
    </div>
  );
}

function QuizPanel() {
  const toast = useToast();
  return (
    <Card>
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 16 }}>
        <Badge tone="accent">Question 3 of 5</Badge>
        <span style={{ flex: 1 }} />
        <span style={{ fontSize: 11, color: "var(--nm-text-3)" }}>Topic: Spaced repetition</span>
      </div>
      <div style={{ fontSize: 18, fontWeight: 600, lineHeight: 1.4, marginBottom: 20 }}>What is the default ease factor used in the SM-2 algorithm, and what range can it adjust into?</div>
      <textarea className="nm-textarea" placeholder="Type your answer…" rows={3} />
      <div style={{ display: "flex", justifyContent: "space-between", marginTop: 16 }}>
        <Button icon="arrow_left">Skip</Button>
        <div style={{ display: "flex", gap: 8 }}>
          <Button onClick={() => toast("Revealed")}>Reveal</Button>
          <Button variant="primary" iconRight="arrow_right" onClick={() => toast("Next question")}>Submit & next</Button>
        </div>
      </div>
    </Card>
  );
}

function FlashcardsPanel() {
  const [flipped, setFlipped] = React.useState(false);
  const toast = useToast();
  return (
    <>
      <Card padding="lg">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
          <Badge tone="accent">Card 1 of 3 due</Badge>
          <span style={{ fontSize: 11, color: "var(--nm-text-3)" }}>Ease 2.5 · Interval 4 d · Reps 3</span>
        </div>
        <div onClick={() => setFlipped(f => !f)} style={{ minHeight: 200, display: "grid", placeItems: "center", background: flipped ? "var(--nm-accent-soft)" : "var(--nm-bg-soft)", borderRadius: 12, padding: 32, cursor: "pointer", textAlign: "center", transition: "background 200ms" }}>
          {flipped ? (
            <div>
              <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600, marginBottom: 8 }}>Answer</div>
              <div style={{ fontSize: 18, fontWeight: 500, lineHeight: 1.5, maxWidth: 520 }}>ChromaDB stores embeddings + metadata locally on disk; queries return cosine-distance ranked results without any network call.</div>
            </div>
          ) : (
            <div>
              <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600, marginBottom: 8 }}>Question</div>
              <div style={{ fontSize: 20, fontWeight: 600 }}>How does ChromaDB keep retrieval offline?</div>
              <div style={{ marginTop: 14, fontSize: 12, color: "var(--nm-text-3)" }}>Click to reveal</div>
            </div>
          )}
        </div>
        {flipped && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 8, marginTop: 16 }}>
            {[{l:"Again",t:"danger"},{l:"Hard",t:"warn"},{l:"Good",t:"accent"},{l:"Easy",t:"success"}].map(o => (
              <button key={o.l} onClick={() => { setFlipped(false); toast(`Graded: ${o.l}`); }} style={{ padding: "10px 12px", border: "1px solid var(--nm-border-strong)", borderRadius: 10, background: "var(--nm-bg-elev)", cursor: "pointer", fontWeight: 600, color: "var(--nm-text-2)", fontSize: 13 }}>{o.l}</button>
            ))}
          </div>
        )}
      </Card>
      <div className="nm-stats-grid" style={{ marginTop: 14 }}>
        <Stat label="Due today" value="3" />
        <Stat label="Reviewed today" value="12" />
        <Stat label="Retention 30d" value="84%" delta="↑ 2.1%" />
        <Stat label="Streak" value="9 d" icon="flame" />
      </div>
    </>
  );
}

function PlanPanel() {
  const topics = [
    { name: "Gemma 4 tokenizer internals", progress: 0.8, due: "Apr 18" },
    { name: "RAG retrieval strategies", progress: 0.55, due: "Apr 22" },
    { name: "Whisper VAD tuning", progress: 0.3, due: "Apr 25" },
    { name: "Kokoro phoneme set", progress: 0.1, due: "May 4" },
  ];
  return (
    <Card>
      <SectionLabelLocal>Targets through May 31</SectionLabelLocal>
      <div className="nm-col" style={{ gap: 14, marginTop: 8 }}>
        {topics.map((t,i) => (
          <div key={i}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6, alignItems: "center" }}>
              <span style={{ fontWeight: 500 }}>{t.name}</span>
              <span style={{ fontSize: 11, color: "var(--nm-text-3)" }}>Target {t.due}  ·  {Math.round(t.progress*100)}%</span>
            </div>
            <div style={{ height: 6, background: "var(--nm-bg-soft)", borderRadius: 3, overflow: "hidden" }}>
              <div style={{ height: "100%", width: `${t.progress*100}%`, background: t.progress >= 0.7 ? "var(--nm-success)" : "var(--nm-accent)", borderRadius: 3 }} />
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}

function GapsPanel() {
  const gaps = [
    { topic: "Quantization formats (Q4_K_M vs Q5_K_M trade-offs)", confidence: "low", notes: 1 },
    { topic: "Cytoscape layout tuning beyond cose", confidence: "medium", notes: 2 },
  ];
  return (
    <div className="nm-col" style={{ gap: 10 }}>
      {gaps.map((g,i) => (
        <Card key={i}>
          <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
            <Icon name="warning" size={20} style={{ color: g.confidence === "low" ? "var(--nm-warn)" : "var(--nm-text-3)", marginTop: 2 }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600 }}>{g.topic}</div>
              <div style={{ fontSize: 12, color: "var(--nm-text-3)", marginTop: 4 }}>Confidence: <strong style={{ color: g.confidence === "low" ? "var(--nm-warn)" : "var(--nm-text-2)" }}>{g.confidence}</strong>  ·  {g.notes} note{g.notes === 1 ? "" : "s"} reference this</div>
            </div>
            <Button size="sm" variant="ghost" icon="flask">Quiz me</Button>
          </div>
        </Card>
      ))}
    </div>
  );
}

function SectionLabelLocal({ children }) {
  return <div style={{ fontSize: 10, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>{children}</div>;
}

window.StudyTab = StudyTab;

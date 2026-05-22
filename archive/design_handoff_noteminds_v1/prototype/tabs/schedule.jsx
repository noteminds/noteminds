/* eslint-disable */
/* Schedule tab — week-view strip on top, list below */

function ScheduleTab() {
  const [selectedDay, setSelectedDay] = React.useState(2); // Wed
  const toast = useToast();
  const days = [
    { d: 14, label: "Mon", count: 1 },
    { d: 15, label: "Tue", count: 2 },
    { d: 16, label: "Wed", count: 3, today: true },
    { d: 17, label: "Thu", count: 1 },
    { d: 18, label: "Fri", count: 2 },
    { d: 19, label: "Sat", count: 0 },
    { d: 20, label: "Sun", count: 0 },
  ];

  const events = [
    [{ t: "10:00", title: "Async standup", note: "Slack thread", tag: "work", dur: "30 min" }],
    [{ t: "09:30", title: "Pair w/ Andrew on Cytoscape", tag: "work", dur: "1 h" }, { t: "16:00", title: "Yoga", tag: "personal", dur: "1 h" }],
    [{ t: "10:00", title: "Standup with Platform team", tag: "work", dur: "30 min" }, { t: "13:30", title: "1:1 with Anna — Q3 roadmap", tag: "work", dur: "45 min" }, { t: "16:00", title: "Review pull request #482", tag: "work", dur: "30 min" }],
    [{ t: "11:00", title: "Submit Kaggle write-up draft", tag: "work", dur: "open" }],
    [{ t: "12:00", title: "Lunch with Sam — Q4 hiring", tag: "personal", dur: "1 h" }, { t: "15:00", title: "Demo dry run", tag: "work", dur: "1 h" }],
    [],
    [],
  ];

  const visibleEvents = events[selectedDay] || [];

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Schedule"
        subtitle="Events extracted from notes plus direct entries. Tap a day to see what's on."
        actions={
          <>
            <Button icon="calendar" variant="ghost">Week</Button>
            <Button icon="plus" variant="primary" onClick={() => toast("New event")}>New event</Button>
          </>
        }
      />

      <Card padding="none">
        <div style={{ padding: "12px 16px", borderBottom: "1px solid var(--nm-border)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div>
            <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600 }}>Week of</div>
            <div style={{ fontWeight: 600, fontSize: 15 }}>Apr 14 — Apr 20, 2026</div>
          </div>
          <div style={{ display: "flex", gap: 4 }}>
            <Button size="sm" icon="arrow_left" title="Prev week" />
            <Button size="sm">Today</Button>
            <Button size="sm" icon="arrow_right" title="Next week" />
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gap: 0 }}>
          {days.map((day, i) => {
            const active = i === selectedDay;
            return (
              <button key={i} onClick={() => setSelectedDay(i)} style={{ padding: "14px 8px", border: 0, borderRight: i < 6 ? "1px solid var(--nm-border)" : "none", background: active ? "var(--nm-accent-soft)" : "transparent", cursor: "pointer", textAlign: "center", transition: "background 140ms" }}>
                <div style={{ fontSize: 10, color: active ? "var(--nm-accent)" : "var(--nm-text-3)", fontWeight: 600, letterSpacing: 0.06, textTransform: "uppercase", marginBottom: 4 }}>{day.label}</div>
                <div style={{ fontSize: 20, fontWeight: 600, color: active ? "var(--nm-accent)" : day.today ? "var(--nm-text)" : "var(--nm-text-2)", letterSpacing: -0.02, position: "relative", display: "inline-flex", justifyContent: "center", alignItems: "center" }}>
                  {day.d}
                  {day.today && !active && <span style={{ position: "absolute", bottom: -4, width: 4, height: 4, borderRadius: "50%", background: "var(--nm-accent)" }} />}
                </div>
                <div style={{ marginTop: 6, fontSize: 10, color: day.count > 0 ? "var(--nm-text-3)" : "var(--nm-text-4)" }}>
                  {day.count > 0 ? `${day.count} event${day.count === 1 ? "" : "s"}` : "—"}
                </div>
              </button>
            );
          })}
        </div>
      </Card>

      <div>
        <div style={{ fontSize: 11, color: "var(--nm-text-3)", textTransform: "uppercase", letterSpacing: 0.08, fontWeight: 600, marginBottom: 10 }}>
          {days[selectedDay].label}, Apr {days[selectedDay].d}
        </div>
        {visibleEvents.length === 0 ? (
          <EmptyState icon="calendar" title="Nothing scheduled" hint="Tell Mnemo when something's coming up." example='"Add event: lunch Friday 1 pm"' />
        ) : (
          <div className="nm-col" style={{ gap: 8 }}>
            {visibleEvents.map((e, i) => (
              <Card key={i}>
                <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                  <div style={{ width: 64, flexShrink: 0, textAlign: "center" }}>
                    <div style={{ fontSize: 18, fontWeight: 600, color: "var(--nm-accent)", letterSpacing: -0.02 }}>{e.t}</div>
                    <div style={{ fontSize: 10, color: "var(--nm-text-3)" }}>{e.dur}</div>
                  </div>
                  <div style={{ width: 2, height: 32, background: e.tag === "personal" ? "#A78BFA" : "var(--nm-accent)", borderRadius: 1 }} />
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600 }}>{e.title}</div>
                    <div style={{ fontSize: 12, color: "var(--nm-text-3)", marginTop: 2 }}>
                      <Badge tone={e.tag === "personal" ? "info" : "accent"}>{e.tag}</Badge>
                      {e.note ? <span> ·  {e.note}</span> : null}
                    </div>
                  </div>
                  <Button size="sm" icon="edit" />
                  <Button size="sm" icon="trash" variant="danger" />
                </div>
              </Card>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

window.ScheduleTab = ScheduleTab;

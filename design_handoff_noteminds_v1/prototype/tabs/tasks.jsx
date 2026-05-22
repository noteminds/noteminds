/* eslint-disable */
/* Tasks tab — stats grid, filter, action buttons */

function TasksTab() {
  const [tasks, setTasks] = React.useState([
    { id: 1, text: "Wire mmproj GGUF download into setup_env", priority: "high", due: "tomorrow", status: "open", src: "Manual" },
    { id: 2, text: "Record 90s demo screencast for Kaggle write-up", priority: "high", due: "Apr 22", status: "open", src: "Apr 12 meeting note" },
    { id: 3, text: "Add verification dialogs to Privacy tab", priority: "medium", due: "this week", status: "open", src: "Apr 9 standup" },
    { id: 4, text: "Buy 2nd USB-C cable for demo rig", priority: "low", due: "Apr 18", status: "open", src: "Apr 10 note" },
    { id: 5, text: "Refresh roadmap visual for sidebar", priority: "medium", due: "—", status: "done", src: "Apr 8 idea" },
    { id: 6, text: "Reach out to Sam re: Q4 hiring lunch", priority: "low", due: "Friday", status: "skipped", src: "Apr 11 note" },
  ]);
  const [filter, setFilter] = React.useState("all");
  const toast = useToast();

  const setStatus = (id, status) => { setTasks(t => t.map(x => x.id === id ? {...x, status} : x)); toast(`Marked ${status}`); };
  const remove = (id) => { setTasks(t => t.filter(x => x.id !== id)); toast("Deleted"); };

  const visible = tasks.filter(t => filter === "all" ? true : filter === "open" ? t.status === "open" : t.status === filter);

  const stats = {
    total: tasks.length,
    open: tasks.filter(t => t.status === "open").length,
    done: tasks.filter(t => t.status === "done").length,
    high: tasks.filter(t => t.status === "open" && t.priority === "high").length,
    dueSoon: tasks.filter(t => t.status === "open" && /tomorrow|today|this week/.test(t.due)).length,
  };

  return (
    <div className="nm-col" style={{ gap: 20 }}>
      <PageHead
        title="Tasks"
        subtitle="Surfaced from your notes and direct entries. SM-2 prioritisation, no cloud sync."
        actions={
          <>
            <select className="nm-select" style={{ width: 140, padding: "6px 10px", fontSize: 13 }} value={filter} onChange={e => setFilter(e.target.value)}>
              <option value="all">All</option>
              <option value="open">Open</option>
              <option value="done">Done</option>
              <option value="skipped">Skipped</option>
            </select>
            <Button variant="primary" icon="plus" onClick={() => toast("New task")}>New task</Button>
          </>
        }
      />

      <div className="nm-stats-grid nm-stats-grid--5">
        <Stat label="Total" value={stats.total} icon="task" />
        <Stat label="Open" value={stats.open} icon="clock" accent />
        <Stat label="High priority" value={stats.high} icon="flame" />
        <Stat label="Due soon" value={stats.dueSoon} icon="bell" />
        <Stat label="Completed" value={stats.done} icon="check" />
      </div>

      {visible.length === 0 ? (
        <EmptyState icon="task" title={`No ${filter === "all" ? "" : filter} tasks`} hint='Tell Mnemo or type a quick task in the chat.' example='"Create a task: review PR, high priority"' />
      ) : (
        <div className="nm-col" style={{ gap: 8 }}>
          {visible.map(t => (
            <Card key={t.id} padding="none">
              <div style={{ padding: "12px 16px", display: "flex", alignItems: "center", gap: 12 }}>
                <button onClick={() => setStatus(t.id, t.status === "done" ? "open" : "done")} style={{ width: 22, height: 22, borderRadius: 6, border: t.status === "done" ? "0" : "1.5px solid var(--nm-border-strong)", background: t.status === "done" ? "var(--nm-success)" : "transparent", display: "grid", placeItems: "center", cursor: "pointer", flexShrink: 0 }}>
                  {t.status === "done" && <Icon name="check" size={14} style={{ color: "white" }} />}
                </button>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 500, color: t.status === "done" ? "var(--nm-text-3)" : "var(--nm-text)", textDecoration: t.status !== "open" ? "line-through" : "none" }}>{t.text}</div>
                  <div style={{ display: "flex", gap: 8, marginTop: 4, alignItems: "center", flexWrap: "wrap" }}>
                    <span className={`nm-badge nm-badge--${t.priority === "high" ? "danger" : t.priority === "medium" ? "warn" : "neutral"}`}>
                      <Icon name="flame" size={10} /> {t.priority}
                    </span>
                    <span className="nm-badge nm-badge--neutral"><Icon name="clock" size={10} /> {t.due}</span>
                    <span style={{ fontSize: 11, color: "var(--nm-text-4)" }}>·  from {t.src}</span>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 4 }}>
                  {t.status !== "done" && <Button size="sm" icon="check" title="Mark done" onClick={() => setStatus(t.id, "done")} />}
                  {t.status !== "skipped" && t.status !== "done" && <Button size="sm" icon="cross" title="Skip" onClick={() => setStatus(t.id, "skipped")} />}
                  {t.status !== "open" && <Button size="sm" icon="undo" title="Reopen" onClick={() => setStatus(t.id, "open")} />}
                  <Button size="sm" icon="trash" variant="danger" title="Delete" onClick={() => remove(t.id)} />
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

window.TasksTab = TasksTab;

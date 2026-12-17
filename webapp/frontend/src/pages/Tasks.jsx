import { useEffect, useState } from "react";
import { adminTasks, adminTasksUpsert, adminTasksDisable } from "../api.js";
import { useT } from "../i18n";

// ADMIN -> KANEO. Who may sign in to the task board at tasks.herkos.net, who administers it, and
// what each person did there.
//
// TWO SOURCES, NEVER BLENDED INTO ONE NUMBER:
//   the ROSTER   - the decision, written from this page (colt-web, /data/tasks/roster.json)
//   the SNAPSHOT - the measurement, read from Kaneo's own database by the droplet every 5 minutes
// A person on the roster who has not signed in yet is "invited", never shown with zero tasks as
// if they had been measured idle. A snapshot that is missing or stale is SAID at the top.
//
// PRESENTATION ONLY. Every /api/admin/tasks* route depends on _require_admin on the server.

const BOARD = "https://tasks.herkos.net/";
const STONE = { active: "ok", invited: "", disabled: "bad", domain: "warn" };

function when(v) {
  if (!v) return "—";
  try { return new Date(v * 1000).toISOString().slice(0, 16).replace("T", " "); } catch { return "—"; }
}

// A count that was not measured is not zero (the same rule as the Fleet page).
function n(v) {
  return v === null || v === undefined ? "—" : String(v);
}

function isAdminRole(role) {
  return String(role || "").split(",").map((s) => s.trim()).includes("admin");
}

export function TasksView({ d, t, onRefresh, onAdd, onToggleAdmin, onLock, busy, msg }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [admin, setAdmin] = useState(false);
  const people = d.people || [];
  const floor = new Set(d.floor || []);
  const totals = d.totals || {};
  const byStatus = totals.tasks_by_status || {};
  const taskTotal = Object.values(byStatus).reduce((a, b) => a + (Number(b) || 0), 0);

  function submit(ev) {
    ev.preventDefault();
    onAdd(email.trim().toLowerCase(), name.trim(), admin).then((ok) => {
      if (ok) { setEmail(""); setName(""); setAdmin(false); }
    });
  }

  return (
    <div className="fleet">
      <div className="admin-head">
        <h2>{t("tasks.h")}</h2>
        <a className="btn ghost sm" href={BOARD} target="_blank" rel="noopener noreferrer">{t("tasks.openBoard")}</a>
        <button type="button" className="btn ghost sm" onClick={onRefresh}>{t("tasks.refresh")}</button>
      </div>
      <p className="hint">{t("tasks.lede")}</p>

      {/* Raw exception text for whoever debugs it; translating it would hide it. */}
      {d.error ? <div className="err"><b>{d.error}</b></div> : null}
      {d.warning ? <div className="err">{d.warning}</div> : null}
      {msg ? <div className={msg.ok ? "ok" : "err"}>{msg.text}</div> : null}

      <div className="fleet-sum">
        <div className="fleet-stat"><b>{people.length}</b><span>{t("tasks.people")}</span></div>
        <div className="fleet-stat">
          <b>{people.filter((p) => p.state === "active").length}</b><span>{t("tasks.st.active")}</span>
        </div>
        <div className="fleet-stat"><b>{n(totals.projects)}</b><span>{t("tasks.projects")}</span></div>
        <div className="fleet-stat"><b>{d.totals ? taskTotal : "—"}</b><span>{t("tasks.tasks")}</span></div>
        <div className="fleet-stat"><b>{when(d.received_ts)}</b><span>{t("tasks.dataFrom")}</span></div>
      </div>

      <form className="card admin-new" onSubmit={submit}>
        <div className="assess-row">
          <div className="fld">
            <div className="label">{t("tasks.email")}</div>
            <input className="input" type="email" value={email} required autoComplete="off"
                   placeholder="name@s4biz.io" onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="fld">
            <div className="label">{t("tasks.name")}</div>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="fld fld-role">
            <div className="label">{t("tasks.role")}</div>
            <select className="input" value={admin ? "admin" : "member"} disabled={busy}
                    aria-label={t("tasks.role")}
                    onChange={(e) => setAdmin(e.target.value === "admin")}>
              <option value="member">{t("tasks.roleMember")}</option>
              <option value="admin">{t("tasks.roleAdmin")}</option>
            </select>
          </div>
        </div>
        <button type="submit" className="btn" disabled={busy}>{t("tasks.add")}</button>
      </form>

      <div className="tablewrap">
        <table className="admin-tbl">
          <thead>
            <tr>
              <th>{t("tasks.person")}</th>
              <th>{t("tasks.state")}</th>
              <th>{t("tasks.role")}</th>
              <th>{t("tasks.lastSeen")}</th>
              <th>{t("tasks.lastAction")}</th>
              <th>{t("tasks.openTasks")}</th>
              <th>{t("tasks.done")}</th>
              <th>{t("tasks.actions7d")}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {people.map((p) => {
              const k = p.kaneo || null;
              const fixed = floor.has(p.email);
              return (
                <tr key={p.email}>
                  <td><b>{p.name || p.email}</b><br /><span className="hint">{p.email}</span></td>
                  <td><span className={"pill " + (STONE[p.state] || "")}>{t("tasks.st." + p.state)}</span></td>
                  <td>
                    {p.admin ? t("tasks.roleAdmin") : t("tasks.roleMember")}
                    {fixed ? <span className="hint"> ({t("tasks.fixed")})</span> : null}
                    {k && isAdminRole(k.role) !== Boolean(p.admin) && p.state !== "domain"
                      ? <span className="hint"> ({t("tasks.pending")})</span> : null}
                  </td>
                  <td>{k ? when(k.last_seen_ts) : "—"}</td>
                  <td>{k ? when(k.last_action_ts) : "—"}</td>
                  <td>{k ? n(k.open_tasks) : "—"}</td>
                  <td>{k ? n(k.done_tasks) : "—"}</td>
                  <td>{k ? n(k.actions_7d) : "—"}</td>
                  <td className="admin-actions">
                    {fixed ? null : (
                      <>
                        <button type="button" className="btn ghost sm" disabled={busy || p.disabled}
                                onClick={() => onToggleAdmin(p)}>
                          {p.admin ? t("tasks.makeMember") : t("tasks.makeAdmin")}
                        </button>
                        {p.state === "domain" ? null : (
                          <button type="button" className="btn ghost sm" disabled={busy}
                                  onClick={() => onLock(p)}>
                            {p.disabled ? t("tasks.unlock") : t("tasks.lock")}
                          </button>
                        )}
                      </>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <h3>{t("tasks.activityH")}</h3>
      {(d.activity || []).length === 0 ? <p className="hint">{t("tasks.noActivity")}</p> : (
        <div className="tablewrap">
          <table className="admin-tbl">
            <thead>
              <tr>
                <th>{t("tasks.when")}</th>
                <th>{t("tasks.who")}</th>
                <th>{t("tasks.what")}</th>
                <th>{t("tasks.task")}</th>
              </tr>
            </thead>
            <tbody>
              {d.activity.map((a, i) => (
                <tr key={i}>
                  <td>{when(a.ts)}</td>
                  <td>{a.email || "—"}</td>
                  {/* Kaneo's own event type and text, shown as Kaneo wrote them. */}
                  <td><code>{a.type}</code>{a.content ? <span className="hint"> {a.content}</span> : null}</td>
                  <td>{a.project ? a.project + " · " : ""}{a.number ? "#" + a.number + " " : ""}{a.task || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function Tasks() {
  const [, , t] = useT();
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  async function load() {
    setErr("");
    try {
      setD(await adminTasks());                 // getJSON-backed: the parsed body
    } catch (e) {
      setErr(e && e.status === 403 ? t("admin.forbidden") : t("tasks.loadFail"));
    }
  }
  useEffect(() => {
    load();
    const h = setInterval(load, 60000);         // the droplet syncs every 5 minutes
    return () => clearInterval(h);
  }, []);                                       // eslint-disable-line react-hooks/exhaustive-deps

  async function act(fn) {
    setBusy(true); setMsg(null);
    const r = await fn();                       // postJSON-backed: { ok, status, data }
    setBusy(false);
    setMsg(r.ok ? { ok: true, text: t("tasks.saved") }
                : { ok: false, text: (r.data && r.data.detail) || t("tasks.saveFail") });
    await load();
    return r.ok;
  }

  if (err) return <div className="err">{err}</div>;
  if (!d) return <p className="hint">{t("tasks.loading")}</p>;
  return (
    <TasksView d={d} t={t} busy={busy} msg={msg} onRefresh={load}
               onAdd={(email, name, admin) => act(() => adminTasksUpsert(email, name, admin))}
               onToggleAdmin={(p) => act(() => adminTasksUpsert(p.email, p.name, !p.admin))}
               onLock={(p) => act(() => adminTasksDisable(p.email, !p.disabled))} />
  );
}

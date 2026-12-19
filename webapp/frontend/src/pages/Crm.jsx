import { useEffect, useState } from "react";
import { adminCrm, adminCrmUpsert, adminCrmDisable } from "../api.js";
import { useT } from "../i18n";

// ADMIN -> CRM. Who may use the CRM at crm.herkos.net (warpdrive), who administers it, and what
// each person did there. The same two sources as Admin -> Kaneo, never blended:
//   the ROSTER   - the decision, written here (colt-web, /data/crm/roster.json)
//   the SNAPSHOT - the measurement, read from warpdrive's own database every 5 minutes
// The CRM is @s4biz.io only, so this page cannot admit anyone new from outside the domain: it names
// administrators and locks people out. A lock-out is enforced at the gate at once and the sync
// marks the person inactive in warpdrive and revokes their sessions.
//
// PRESENTATION ONLY. Every /api/admin/crm* route depends on _require_admin on the server.

const APP = "https://crm.herkos.net/";
const STONE = { active: "ok", invited: "", disabled: "bad", domain: "warn" };
// warpdrive's email_accounts.status for the person's own Gmail; "none" = never connected.
const MAILBOX = { connected: "ok", disconnected: "bad", none: "" };

function when(v) {
  if (!v) return "—";
  try { return new Date(v * 1000).toISOString().slice(0, 16).replace("T", " "); } catch { return "—"; }
}

function n(v) {
  return v === null || v === undefined ? "—" : String(v);
}

// Pipeline value arrives as Postgres numeric text ("12000.00"): shown whole, with separators.
function money(v) {
  if (v === null || v === undefined || v === "") return "—";
  const x = Number(v);
  return Number.isFinite(x) ? "€" + Math.round(x).toLocaleString("en-GB") : String(v);
}

export function CrmView({ d, t, onRefresh, onAdd, onToggleAdmin, onLock, busy, msg }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [admin, setAdmin] = useState(false);
  const people = d.people || [];
  const floor = new Set(d.floor || []);
  const tot = d.totals || {};

  function submit(ev) {
    ev.preventDefault();
    onAdd(email.trim().toLowerCase(), name.trim(), admin).then((ok) => {
      if (ok) { setEmail(""); setName(""); setAdmin(false); }
    });
  }

  return (
    <div className="fleet">
      <div className="admin-head">
        <h2>{t("crm.h")}</h2>
        <a className="btn ghost sm" href={APP} target="_blank" rel="noopener noreferrer">{t("crm.openApp")}</a>
        <button type="button" className="btn ghost sm" onClick={onRefresh}>{t("tasks.refresh")}</button>
      </div>
      <p className="hint">{t("crm.lede")}</p>

      {/* Raw exception text for whoever debugs it; translating it would hide it. */}
      {d.error ? <div className="err"><b>{d.error}</b></div> : null}
      {d.warning ? <div className="err">{d.warning}</div> : null}
      {msg ? <div className={msg.ok ? "ok" : "err"}>{msg.text}</div> : null}

      <div className="fleet-sum">
        <div className="fleet-stat"><b>{people.length}</b><span>{t("tasks.people")}</span></div>
        <div className="fleet-stat">
          <b>{people.filter((p) => p.state === "active").length}</b><span>{t("tasks.st.active")}</span>
        </div>
        <div className="fleet-stat"><b>{n(tot.deals_open)}</b><span>{t("crm.openDeals")}</span></div>
        <div className="fleet-stat"><b>{n(tot.deals_won)}</b><span>{t("crm.won")}</span></div>
        <div className="fleet-stat"><b>{money(tot.open_value)}</b><span>{t("crm.openValue")}</span></div>
        <div className="fleet-stat"><b>{n(tot.mailboxes)}</b><span>{t("crm.mailboxes")}</span></div>
        <div className="fleet-stat"><b>{n(tot.threads_on_deals)}</b><span>{t("crm.onDeals")}</span></div>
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
        <button type="submit" className="btn" disabled={busy}>{t("crm.add")}</button>
      </form>

      <div className="tablewrap">
        <table className="admin-tbl">
          <thead>
            <tr>
              <th>{t("tasks.person")}</th>
              <th>{t("tasks.state")}</th>
              <th>{t("tasks.role")}</th>
              <th>{t("crm.lastSignin")}</th>
              <th>{t("tasks.lastAction")}</th>
              <th>{t("crm.openDeals")}</th>
              <th>{t("crm.won")}</th>
              <th>{t("crm.openValue")}</th>
              <th>{t("crm.changes7d")}</th>
              <th>{t("crm.mailbox")}</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {people.map((p) => {
              const k = p.crm || null;
              const fixed = floor.has(p.email);
              return (
                <tr key={p.email}>
                  <td><b>{p.name || (k && k.name) || p.email}</b><br /><span className="hint">{p.email}</span></td>
                  <td><span className={"pill " + (STONE[p.state] || "")}>{t("tasks.st." + p.state)}</span></td>
                  <td>
                    {p.admin ? t("tasks.roleAdmin") : t("tasks.roleMember")}
                    {fixed ? <span className="hint"> ({t("tasks.fixed")})</span> : null}
                    {k && Boolean(k.is_admin) !== Boolean(p.admin) && p.state !== "domain"
                      ? <span className="hint"> ({t("tasks.pending")})</span> : null}
                  </td>
                  <td>{k ? when(k.last_signin_ts) : "—"}</td>
                  <td>{k ? when(k.last_action_ts) : "—"}</td>
                  <td>{k ? n(k.open_deals) : "—"}</td>
                  <td>{k ? n(k.won_deals) : "—"}</td>
                  <td>{k ? money(k.open_value) : "—"}</td>
                  <td>{k ? n(k.changes_7d) : "—"}</td>
                  <td>
                    {k ? <span className={"pill " + (MAILBOX[k.mailbox || "none"] || "")}>
                      {t("crm.mb." + (k.mailbox === "connected" || k.mailbox === "disconnected" ? k.mailbox : "none"))}
                    </span> : "—"}
                    {k && k.mailbox_sync_ts ? <><br /><span className="hint">{when(k.mailbox_sync_ts)}</span></> : null}
                  </td>
                  <td className="admin-actions">
                    {fixed ? null : (
                      <>
                        <button type="button" className="btn ghost sm" disabled={busy || p.disabled}
                                onClick={() => onToggleAdmin(p)}>
                          {p.admin ? t("tasks.makeMember") : t("tasks.makeAdmin")}
                        </button>
                        <button type="button" className="btn ghost sm" disabled={busy}
                                onClick={() => onLock(p)}>
                          {p.disabled ? t("tasks.unlock") : t("tasks.lock")}
                        </button>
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
      {(d.activity || []).length === 0 ? <p className="hint">{t("crm.noActivity")}</p> : (
        <div className="tablewrap">
          <table className="admin-tbl">
            <thead>
              <tr>
                <th>{t("tasks.when")}</th>
                <th>{t("tasks.who")}</th>
                <th>{t("tasks.what")}</th>
                <th>{t("crm.subject")}</th>
              </tr>
            </thead>
            <tbody>
              {d.activity.map((a, i) => (
                <tr key={i}>
                  <td>{when(a.ts)}</td>
                  <td>{a.email || "—"}</td>
                  {/* warpdrive's own change-log vocabulary, shown as it wrote it. */}
                  <td><code>{a.entity_type}</code>{a.field ? <span className="hint"> {a.field}</span> : null}</td>
                  <td>{a.subject || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function Crm() {
  const [, , t] = useT();
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  async function load() {
    setErr("");
    try {
      setD(await adminCrm());                   // getJSON-backed: the parsed body
    } catch (e) {
      setErr(e && e.status === 403 ? t("admin.forbidden") : t("crm.loadFail"));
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
  if (!d) return <p className="hint">{t("crm.loading")}</p>;
  return (
    <CrmView d={d} t={t} busy={busy} msg={msg} onRefresh={load}
             onAdd={(email, name, admin) => act(() => adminCrmUpsert(email, name, admin))}
             onToggleAdmin={(p) => act(() => adminCrmUpsert(p.email, p.name, !p.admin))}
             onLock={(p) => act(() => adminCrmDisable(p.email, !p.disabled))} />
  );
}

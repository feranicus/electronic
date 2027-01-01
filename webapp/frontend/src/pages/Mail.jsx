import { useCallback, useEffect, useState } from "react";
import { getJSON, postJSON } from "../api.js";
import JobLog from "../components/JobLog.jsx";
import { useT } from "../i18n";

/* Mail reputation: is a mail server or the domain on a spam or abuse list, why, and how does it come off again. Backend: mailrep.py. */
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const list = (v) => (Array.isArray(v) ? v : []);
const clock = (ts) => new Date(Number(ts) * 1000).toLocaleString([], { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const LIGHTS = ["red", "yellow", "green", "open"];
const web = (u) => (/^https?:\/\//.test(txt(u)) ? txt(u) : "");

export function Bounce({ first = null }) {
  const [, , t] = useT();
  const [what, setWhat] = useState("");
  const [d, setD] = useState(first);
  const [err, setErr] = useState("");
  async function read(e) {
    e.preventDefault(); setErr("");
    const r = await postJSON("/api/mail/bounce", { what });
    if (r.ok) setD(r.data); else setErr(t("mail.fail"));
  }
  return (
    <form className="card camp-card" onSubmit={read}>
      <h3>{t("mail.bounce")}</h3><p className="hint">{t("mail.bounceNote")}</p>
      <textarea className="input" rows={4} value={what} maxLength={8000} onChange={(e) => setWhat(e.target.value)} placeholder="550 5.7.1 ..." aria-label={t("mail.bounce")} />
      <button className="btn ghost ra-go" disabled={what.trim().length < 8}>{t("mail.bounceGo")}</button>
      {err ? <div className="err" role="alert">{err}</div> : null}
      {d ? (list(d.hits).length ? list(d.hits).map((h) => (
        <div className="atk-s" key={txt(h.who)}><b>{txt(h.who)}</b><span>{txt(h.means)}</span><span>{txt(h.todo)} {web(h.url) ? <a href={web(h.url)} target="_blank" rel="noreferrer">{new URL(h.url).hostname}</a> : null}</span></div>))
        : <p className="hint">{t("mail.bounceNone")}</p>) : null}
      {d && list(d.ips).length ? <p className="hint">{t("mail.bounceIp")} {list(d.ips).map(txt).join(", ")}</p> : null}
    </form>
  );
}

export function View({ d, job, start, drop, watch, load, busy }) {
  const [, , t] = useT();
  const [what, setWhat] = useState("");
  const on = list(d.watch);
  return (
    <>
      <form className="card camp-card" onSubmit={(e) => { e.preventDefault(); start(what); }}>
        <h3>{t("mail.ask")}</h3><p className="hint">{t("mail.askNote")}</p>
        <input className="input" value={what} maxLength={300} onChange={(e) => setWhat(e.target.value)} placeholder="company.com" aria-label={t("mail.ask")} />
        <button className={"btn ra-go" + (busy ? " busy" : "")} disabled={busy || what.trim().length < 4}>{t("mail.go")}</button>
      </form>
      {job ? <div className="card camp-card"><JobLog key={job} job={job} onEnd={load} /></div> : null}
      <div className="card camp-card">
        <h3>{t("mail.runs")}</h3>
        <ul className="pipe-notes">{list(d.runs).map((r) => {
          const l = LIGHTS.includes(r.light) ? r.light : "open";
          const w = on.includes(r.domain);
          return (
            <li key={r.id}><b>{txt(r.domain)}</b> <small className="muted">{clock(r.ts)}</small>
              <div>{r.state === "ready" ? <span className={"tag " + { red: "bad", yellow: "warn", green: "ok", open: "muted" }[l]}>{txt(r.points)}/100 · {t("mail.l." + l)}</span> : <span className="tag muted">{t(r.state === "working" ? "job.running" : "job.failed")}</span>}</div>
              <div className="admin-actions">
                {r.state === "ready" ? <a className="btn sm" href={"/api/mail/" + r.id + "/report"} target="_blank" rel="noreferrer">{t("mail.open")}</a> : null}
                {r.state === "ready" ? <a className="btn ghost sm" href={"/api/mail/" + r.id + "/data"} download>JSON</a> : null}
                <a className="btn ghost sm" href={"/api/joblog/" + r.id + "/file"} download>{t("job.file")}</a>
                <button type="button" className="btn ghost sm" onClick={() => start(r.domain)} disabled={busy}>{t("mail.again")}</button>
                <button type="button" className="btn ghost sm" aria-pressed={w} onClick={() => watch(r.domain, !w)}>{t(w ? "mail.unwatch" : "mail.watch")}</button>
                <button type="button" className="btn ghost sm danger" onClick={() => drop(r.id)}>{t("in.drop")}</button>
              </div></li>);
        })}
          {!list(d.runs).length ? <li className="muted">{t("mail.none")}</li> : null}</ul>
        {on.length ? <p className="hint">{t("mail.watched")} {on.map(txt).join(", ")}</p> : null}
      </div>
      <Bounce />
      <p className="hint">{t("mail.lists")} {list(d.lists).map((l) => txt(l.name)).join(", ")}</p>
    </>
  );
}

export default function Mail() {
  const [, , t] = useT();
  const [d, setD] = useState(null);
  const [job, setJob] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const load = useCallback(() => getJSON("/api/mail").then((r) => {
    const x = r && r.runs ? r : { runs: [], watch: [], lists: [] };
    setD(x);
    const run = list(x.runs).find((y) => y.state === "working");
    setBusy(!!run);
    if (run) setJob(run.id);
  }).catch(() => setErr(t("mail.fail"))), [t]);
  useEffect(() => { load(); }, [load]);
  async function start(what) {
    setErr(""); setBusy(true);
    const r = await postJSON("/api/mail", { what });
    if (!r.ok || !r.data.id) { setBusy(false); setErr(txt(r.data && typeof r.data.detail === "string" ? r.data.detail : "") || t("mail.fail")); return; }
    setJob(r.data.id);
    load();
  }
  async function watch(what, on) {
    const r = await postJSON("/api/mail/watch", { what, on });
    if (!r.ok) setErr(txt(r.data && r.data.detail) || t("mail.fail"));
    load();
  }
  async function drop(i) {
    if (!window.confirm(t("in.dropAsk"))) return;
    await postJSON("/api/mail/" + i + "/delete", {});
    load();
  }
  return (
    <div className="page">
      <h1>{t("mail.h")}</h1>
      <p className="lede">{t("mail.lede")}</p>
      {err ? <div className="err" role="alert">{err}</div> : null}
      {d ? <View {...{ d, job, start, drop, watch, load, busy }} /> : <span className="spinner" />}
    </div>
  );
}

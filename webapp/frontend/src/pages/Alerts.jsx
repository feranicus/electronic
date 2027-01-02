import { useCallback, useEffect, useState } from "react";
import { getJSON, postJSON } from "../api.js";
import JobLog from "../components/JobLog.jsx";
import { Red } from "./Campaign.jsx";
import { useT } from "../i18n";

/* RED ALERTS. The machine reads the security news every hour, writes the report and the text for LinkedIn. A person reads, clicks once, and presses Post
   at LinkedIn. Backend: redalerts.py. Nothing is public before the click. */
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const list = (v) => (Array.isArray(v) ? v : []);
const clock = (ts) => (ts ? new Date(Number(ts) * 1000).toLocaleString([], { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "");
const day = (ts) => new Date(Number(ts) * 1000).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
const STATES = ["news", "working", "waits", "thin", "ready", "public"];
const web = (u) => (/^https?:\/\//.test(txt(u)) ? txt(u) : "#");

// What really happened after the click: a new report begins, or this incident has one already. Never "is being written" when nothing was started.
const said = (d, t) => t(d.started ? "ra.begun" : "ra.exists") + " " + txt(d.title);

function Case({ c, t, may, load, setErr, setOk }) {
  const [text, setText] = useState(txt(c.post));
  const [ours, setOurs] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setText(txt(c.post)); }, [c.post]);
  const st = STATES.includes(c.state) ? c.state : "news";
  const open = st === "ready" || st === "public";

  async function post() {
    // The window is opened inside the click, otherwise the browser blocks it; its address comes when the server has said yes.
    const w = window.open("", "_blank");
    setBusy(true); setErr(""); setOk("");
    const r = await postJSON("/api/alerts/" + c.id + "/post", { text });
    setBusy(false);
    if (!r.ok || !r.data.linkedin) { if (w) w.close(); setErr(txt(r.data && r.data.detail) || t("ra.fail")); return; }
    try { await navigator.clipboard.writeText(r.data.text); } catch { /* the text stands in the window of LinkedIn too */ }
    if (w) { w.opener = null; w.location.href = r.data.linkedin; }
    setOk(t("ra.posted"));
    load();
  }
  async function hide() {
    if (!window.confirm(t(c.public ? "ra.backAsk" : "ra.awayAsk"))) return;
    const r = await postJSON("/api/alerts/" + c.id + "/hide", {});
    if (!r.ok) setErr(t("ra.fail"));
    load();
  }
  async function again() {
    const r = await postJSON("/api/alerts/" + c.id + "/again", {});
    if (!r.ok) setErr(txt(r.data && r.data.detail) || t("ra.fail")); else setOk(said(r.data, t));
    load();
  }
  async function deep() {
    const r = await postJSON("/api/alerts", { what: txt(c.sources && c.sources[0] && c.sources[0].url) || txt(c.title) });
    if (!r.ok) setErr(txt(r.data && r.data.detail) || t("ra.fail")); else setOk(said(r.data, t));
    load();
  }
  return (
    <div className="card camp-card">
      <h3><span className="tag bad">{t("red.red")}</span> {txt(c.title)}</h3>
      <p className="hint">{t("ra.st." + st)} · {clock(c.ts)}{list(c.sources).length ? " · " : ""}{list(c.sources).map((s) => <span key={s.url}><a href={web(s.url)} target="_blank" rel="noreferrer">{txt(s.source)}</a> </span>)}</p>
      {c.log ? <JobLog key={c.id + st} job={c.id} onEnd={load} open={st === "working"} /> : null}
      {c.public ? <p className="hint"><a href={web(c.url)} target="_blank" rel="noreferrer">{txt(c.url)}</a></p> : null}
      {open ? (
        <>
          <div className="label">{t("ra.text")}</div>
          <textarea className="input ra-text" rows={9} value={text} maxLength={2900} readOnly={!may} aria-label={t("ra.text")} onChange={(e) => setText(e.target.value)} />
        </>) : null}
      <div className="admin-actions">
        {open && may ? <button type="button" className={"btn" + (busy ? " busy" : "")} disabled={busy} onClick={post}>{t("ra.create")}</button> : null}
        {open || st === "thin" ? <a className="btn ghost" href={"/api/alerts/" + c.id + "/report"} target="_blank" rel="noreferrer">{t("ra.read")}</a> : null}
        {open ? <button type="button" className="btn ghost" onClick={() => getJSON("/api/alerts/" + c.id + "/ours").then((r) => setOurs(list(r.rows))).catch(() => setErr(t("ra.fail")))}>{t("ra.ours")}</button> : null}
        {(st === "news" || st === "waits" || st === "thin") && may ? <button type="button" className="btn ghost" onClick={deep}>{t("ra.deep")}</button> : null}
        {st === "ready" && may ? <button type="button" className="btn ghost" onClick={again}>{t("ra.again")}</button> : null}
        {may ? <button type="button" className="btn ghost danger" onClick={hide}>{t(c.public ? "ra.back" : "ra.away")}</button> : null}
      </div>
      {ours ? <p className="hint">{ours.length ? t("ra.oursYes") + " " + ours.map((o) => txt(o.company)).join(", ") : t("ra.oursNo")}</p> : null}
    </div>
  );
}

export function Cases({ t, d, may, load, setErr, setOk, red = null }) {
  const [what, setWhat] = useState("");
  async function add(e) {
    e.preventDefault();
    setErr(""); setOk("");
    const r = await postJSON("/api/alerts", { what });
    if (r.ok) { setWhat(""); setOk(said(r.data, t)); load(); } else setErr(txt(r.data && r.data.detail) || t("ra.fail"));
  }
  return (
    <>
      {list(d.alerts).map((c) => <Case key={c.id} {...{ c, t, may, load, setErr, setOk }} />)}
      {!list(d.alerts).length ? <p className="muted">{t("ra.none")}</p> : null}
      {may ? (
        <form className="card camp-card" onSubmit={add}>
          <h3>{t("ra.add")}</h3><p className="hint">{t("ra.addNote")}</p>
          <input className="input" value={what} maxLength={400} onChange={(e) => setWhat(e.target.value)} placeholder={t("ra.addHint")} aria-label={t("ra.add")} />
          <button className="btn ra-go" disabled={what.trim().length < 8}>{t("ra.deep")}</button>
        </form>) : null}
      <Red t={t} may={() => may} setErr={setErr} setOk={setOk} first={red} />
    </>
  );
}

export function News({ t, d, may = false, load = () => {}, setErr = () => {}, setOk = () => {}, open = () => {} }) {
  const [busy, setBusy] = useState("");
  const red = new Set(list(d.alerts).map((c) => c.id));
  // One click: this headline becomes a red alert, its report starts, and the page goes to the live log.
  async function make(n) {
    setBusy(n.id); setErr(""); setOk("");
    const r = await postJSON("/api/alerts", { what: txt(n.url) || txt(n.title) });
    setBusy("");
    if (!r.ok) { setErr(txt(r.data && r.data.detail) || t("ra.fail")); return; }
    setOk(said(r.data, t));
    await load();
    open();
  }
  const days = {};
  list(d.news).forEach((n) => { (days[day(n.day)] = days[day(n.day)] || []).push(n); });
  const quiet = list(d.sources).filter((s) => !s.ok);
  return (
    <>
      <p className="hint">{t("ra.from")} {list(d.sources).filter((s) => s.ok).map((s) => txt(s.name)).join(", ")}</p>
      {quiet.length ? <p className="hint camp-warn">{t("leak.unasked")}: {quiet.map((s) => txt(s.name)).join(", ")}</p> : null}
      {Object.entries(days).map(([k, rows]) => (
        <div className="card camp-card" key={k}><h3>{k}</h3>
          <ul className="pipe-notes">{rows.map((n) => (
            <li key={n.id}><a href={web(n.url)} target="_blank" rel="noreferrer">{txt(n.title)}</a> <small className="muted">{txt(n.source)}, {clock(n.day)}</small>{n.line ? <div className="hint">{txt(n.line)}</div> : null}
              {red.has(n.case_id) ? <div><button type="button" className="btn ghost sm" onClick={open}>{t("ra.openAlert")}</button></div>
                : may ? <div><button type="button" className={"btn ghost sm" + (busy === n.id ? " busy" : "")} disabled={!!busy} onClick={() => make(n)}>{t("ra.toAlert")}</button></div> : null}</li>))}</ul>
        </div>))}
      {!list(d.news).length ? <p className="muted">{t("ra.noNews")}</p> : null}
    </>
  );
}

export default function Alerts({ perms = [] }) {
  const [, , t] = useT();
  const [tab, setTab] = useState("red");
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const may = perms.includes("campaign.work");
  const load = useCallback(() => getJSON("/api/alerts").then((r) => setD(r && r.alerts ? r : { alerts: [], news: [], sources: [] })).catch(() => setErr(t("ra.fail"))), [t]);
  useEffect(() => { load(); const i = setInterval(load, 30000); return () => clearInterval(i); }, [load]);
  return (
    <div className="page">
      <h1>{t("ra.h")}</h1>
      <p className="lede">{t("ra.lede")}</p>
      {err ? <div className="err" role="alert">{err}</div> : null}
      {ok ? <div className="ok" role="status">{ok}</div> : null}
      <div className="admin-tabs camp-tabs" role="tablist">
        {["red", "news"].map((k) => <button type="button" role="tab" key={k} aria-selected={tab === k} className={"admin-tab" + (tab === k ? " on" : "")} onClick={() => setTab(k)}>{t("ra.tab." + k)}</button>)}
      </div>
      {!d ? <span className="spinner" /> : tab === "red" ? <Cases {...{ t, d, may, load, setErr, setOk }} /> : <News {...{ t, d, may, load, setErr, setOk }} open={() => { setTab("red"); window.scrollTo(0, 0); }} />}
    </div>
  );
}

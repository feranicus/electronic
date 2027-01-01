import { useCallback, useEffect, useState } from "react";
import { getJSON, postJSON } from "../api.js";
import JobLog from "../components/JobLog.jsx";
import { useT } from "../i18n";

/* Inside the cloud (K10). The customer runs an open source check in the shell of his own cloud and gives us the result file. No login of his ever comes here.
   Backend: inside.py. The names of the permission travel in a header, never in the address. */
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const list = (v) => (Array.isArray(v) ? v : []);
const SEV = [["Critical", "bad"], ["High", "bad"], ["Medium", "warn"], ["Low", "muted"]];
const FIELDS = ["company", "by", "ref", "until", "accounts"];
const MOST = 60 * 1024 * 1024;

export function View({ t, d, isAdmin, load, setErr, setOk }) {
  const [f, setF] = useState({ company: "", by: "", ref: "", until: "", accounts: "" });
  const [busy, setBusy] = useState("");
  const [job, setJob] = useState("");
  const number = () => { const i = "in-" + Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join(""); setJob(i); return i; };
  const ready = f.company && f.by && f.ref && f.until;

  async function done(r) {
    const j = await r.json().catch(() => ({}));
    setBusy("");
    if (r.ok && j.id) { setOk(t("in.done")); load(); } else setErr(txt(typeof j.detail === "string" ? j.detail : "") || t("in.fail"));
  }
  async function send(e) {
    const file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    setErr(""); setOk("");
    if (file.size > MOST) { setErr(t("in.big")); return; }
    setBusy("file");
    const permit = btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(f))));
    try {
      await done(await fetch("/api/inside/file", { method: "POST", credentials: "include", headers: { "Content-Type": "application/octet-stream", "X-Permit": permit, "X-Job": number() }, body: file }));
    } catch { setBusy(""); setErr(t("in.fail")); }
  }
  async function own() {
    setErr(""); setOk(""); setBusy("own");
    const r = await postJSON("/api/inside/own", { job: number() });
    setBusy("");
    if (r.ok) { setOk(t("in.done")); load(); } else setErr(txt(r.data && r.data.detail) || t("in.fail"));
  }
  async function drop(i) {
    if (!window.confirm(t("in.dropAsk"))) return;
    await postJSON("/api/inside/" + i + "/delete", {});
    load();
  }
  return (
    <>
      {job ? <div className="card camp-card"><JobLog key={job} job={job} /></div> : null}
      {isAdmin ? (
        <div className="card camp-card"><h3>{t("in.own")}</h3><p className="hint">{t("in.ownNote")}</p>
          <button type="button" className={"btn" + (busy === "own" ? " busy" : "")} disabled={!!busy || !d.own} onClick={own}>{busy === "own" ? t("in.busy") : t("in.ownGo")}</button></div>) : null}
      <div className="card camp-card">
        <h3>{t("in.step1")}</h3><p className="hint">{t("in.step1d")}</p>
        {list(d.commands).map((c) => (
          <details key={c.cloud} className="camp-more"><summary>{txt(c.cloud)}</summary>
            <p className="hint">{t("in.where")}: {txt(c.where)}. {t("in.right")}: {txt(c.right)}.</p>
            <pre className="in-run">{txt(c.run)}</pre>
            <p className="hint">{t("in.file")}: <code>{txt(c.file)}</code></p>
            <button type="button" className="btn ghost sm" onClick={() => navigator.clipboard && navigator.clipboard.writeText(txt(c.run)).then(() => setOk(t("in.copied")))}>{t("in.copy")}</button>
          </details>))}
      </div>
      <div className="card camp-card">
        <h3>{t("in.step2")}</h3><p className="hint">{t("in.step2d")}</p>
        {FIELDS.map((k) => (
          <div className="fld" key={k}><div className="label">{t("in.f." + k)}</div>
            <input className="input" type={k === "until" ? "date" : "text"} maxLength={k === "accounts" ? 800 : 160} value={f[k]} aria-label={t("in.f." + k)} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></div>))}
        <label className={"btn ra-go" + (busy || !ready ? " busy" : "")}>{busy === "file" ? t("in.busy") : t("in.pick")}
          <input type="file" hidden disabled={!!busy || !ready} accept=".json,.gz" onChange={send} /></label>
        <p className="hint">{t("in.keep")}</p>
      </div>
      <div className="card camp-card">
        <h3>{t("in.runs")}</h3>
        <ul className="pipe-notes">{list(d.runs).map((r) => (
          <li key={r.id}><b>{txt(r.company)}</b> <small className="muted">{new Date(Number(r.ts) * 1000).toLocaleDateString()}, {list(r.accounts).map((a) => txt(a.provider) + " " + txt(a.id)).join(", ")}</small>
            <div>{SEV.map(([k, c]) => (r.count && r.count[k] ? <span className={"tag " + c} key={k}>{txt(r.count[k])} {t("in.s." + k)}</span> : null))}</div>
            <div className="admin-actions"><a className="btn sm" href={"/api/inside/" + r.id + "/report"} target="_blank" rel="noreferrer">{t("in.open")}</a>
              <button type="button" className="btn ghost sm danger" onClick={() => drop(r.id)}>{t("in.drop")}</button></div></li>))}
          {!list(d.runs).length ? <li className="muted">{t("in.none")}</li> : null}</ul>
      </div>
    </>
  );
}

export default function Inside({ isAdmin = false }) {
  const [, , t] = useT();
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const load = useCallback(() => getJSON("/api/inside").then((r) => setD(r && r.runs ? r : { runs: [], commands: [] })).catch(() => setErr(t("in.fail"))), [t]);
  useEffect(() => { load(); }, [load]);
  return (
    <div className="page">
      <h1>{t("in.h")}</h1>
      <p className="lede">{t("in.lede")}</p>
      {err ? <div className="err" role="alert">{err}</div> : null}
      {ok ? <div className="ok" role="status">{ok}</div> : null}
      {d ? <View {...{ t, d, isAdmin, load, setErr, setOk }} /> : <span className="spinner" />}
    </div>
  );
}

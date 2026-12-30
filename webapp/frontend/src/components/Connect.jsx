import { useEffect, useState } from "react";
import { delJSON, getJSON, postJSON } from "../api.js";
import { useT } from "../i18n";

/* A key for the customer's own tools, and a message when a report is ready (backend: connect.py).
   A key and a secret are shown once, right after they are made. The server keeps only a hash of the key. */
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const day = (ts) => (ts ? new Date(Number(ts) * 1000).toLocaleDateString() : "");

export default function Connect({ first = null }) {
  const [, , t] = useT();
  const [d, setD] = useState(first);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [once, setOnce] = useState(null);
  const [err, setErr] = useState("");
  const load = () => getJSON("/api/connect").then((r) => setD(r && r.keys ? r : { keys: [], hooks: [] })).catch(() => setD({ keys: [], hooks: [] }));
  useEffect(() => { load(); }, []);
  if (!d) return null;

  async function make(e, path, body, clear) {
    e.preventDefault(); setErr(""); setOnce(null);
    const r = await postJSON("/api/connect/" + path, body);
    const v = r.ok && (r.data.key || r.data.secret);
    if (!v) { setErr(txt(r.data.detail || t("conn.fail"))); return; }
    setOnce(v); clear(""); load();
  }
  async function drop(path) {
    if (!window.confirm(t("conn.dropAsk"))) return;
    await delJSON("/api/connect/" + path); load();
  }
  return (
    <section className="panel conn">
      <h2>{t("conn.h")}</h2>
      <p className="hint">{t("conn.note")}</p>
      {err ? <div className="err">{err}</div> : null}
      {once ? <div className="conn-once"><b>{t("conn.once")}</b><code>{txt(once)}</code></div> : null}
      <h3>{t("conn.keys")}</h3>
      <ul className="conn-list">{d.keys.map((k) => (
        <li key={k.id}><span><b>{txt(k.name)}</b> <small className="muted">hk_...{txt(k.tail)} · {k.used ? t("conn.used") + " " + day(k.used) : t("conn.unused")}</small></span>
          <button type="button" className="btn ghost sm" onClick={() => drop("keys/" + k.id)}>{t("conn.drop")}</button></li>))}</ul>
      <form className="conn-row" onSubmit={(e) => make(e, "keys", { name }, setName)}>
        <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={t("conn.keyName")} aria-label={t("conn.keyName")} />
        <button className="btn sm" disabled={!name.trim()}>{t("conn.keyNew")}</button>
      </form>
      <h3>{t("conn.hooks")}</h3>
      <ul className="conn-list">{d.hooks.map((h) => (
        <li key={h.id}><span><b>{txt(h.url)}</b> <small className="muted">{!h.state ? t("conn.waiting") : h.state === "ok" ? t("conn.ok") + " " + day(h.at) : t("conn.bad") + ": " + txt(h.state)}</small></span>
          <button type="button" className="btn ghost sm" onClick={() => drop("hooks/" + h.id)}>{t("conn.drop")}</button></li>))}</ul>
      <form className="conn-row" onSubmit={(e) => make(e, "hooks", { url }, setUrl)}>
        <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" aria-label={t("conn.hooks")} />
        <button className="btn sm" disabled={!url.trim()}>{t("conn.hookNew")}</button>
      </form>
      <pre className="conn-ex">{'curl -H "Authorization: Bearer hk_..." https://herkos.net/api/v1/assessments'}</pre>
    </section>
  );
}

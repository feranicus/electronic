import { useEffect, useState } from "react";
import { baitDrop, baitNew, baits } from "../api.js";
import { useT } from "../i18n";

/* Bait: a file with false keys, or a false login page. The first touch is the alarm. Backend: extras.py. */
const text = (v) => (v == null || typeof v === "object" ? "" : String(v));
const list = (v) => (Array.isArray(v) ? v : []);
const when = (s) => { const d = new Date(Number(s) * 1000); return Number.isNaN(d.getTime()) ? "" : d.toISOString().slice(0, 16).replace("T", " ") + " UTC"; };

export function BaitView({ rows, name, setName, add, drop, err, t }) {
  return (
    <section className="panel">
      <h2>{t("bait.h")}</h2>
      <p>{t("bait.sub")}</p>
      <div className="bait-new">
        <input className="input" maxLength={60} placeholder={t("bait.name")} aria-label={t("bait.name")} value={name} onChange={(e) => setName(e.target.value)} />
        <button className="btn btn-sm" type="button" onClick={() => add("key")}>{t("bait.key")}</button>
        <button className="btn btn-sm" type="button" onClick={() => add("page")}>{t("bait.page")}</button>
      </div>
      {err ? <div className="err">{err}</div> : null}
      <ul className="bait-l">{list(rows).map((b) => (
        <li key={b.id} className={list(b.touches).length ? "hot" : ""}>
          <div><b>{text(b.name)}</b> <span className={"tag " + (list(b.touches).length ? "warn" : "ok")}>{list(b.touches).length ? t("bait.hot") + " " + list(b.touches).length : t("bait.calm")}</span></div>
          {list(b.touches).slice(0, 5).map((x, i) => <small key={i} className="muted">{when(x.ts)} · {text(x.ip)} · {text(x.ua)}</small>)}
          <div><a className="btn btn-sm" href={"/api/bait/" + encodeURIComponent(text(b.id)) + "/file"} download>{t("bait.get")}</a>{" "}
            <button className="btn btn-sm" type="button" onClick={() => drop(b.id)}>{t("bait.drop")}</button></div>
        </li>))}</ul>
      <p className="hint">{t("bait.how")}</p>
    </section>
  );
}

export default function Baits() {
  const [, , t] = useT();
  const [rows, setRows] = useState([]);
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  const load = () => baits().then((r) => setRows(list(r && r.baits))).catch(() => {});
  useEffect(() => { load(); }, []);
  async function add(kind) {
    const { ok, data } = await baitNew(kind, name);
    setErr(ok ? "" : text(data && data.detail) || t("atk.fail"));
    if (ok) { setName(""); load(); }
  }
  async function drop(id) { await baitDrop(id); load(); }
  return <BaitView rows={rows} name={name} setName={setName} add={add} drop={drop} err={err} t={t} />;
}

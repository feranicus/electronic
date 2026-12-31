import { useEffect, useRef, useState } from "react";
import { assessCost, assessCostNew, assessWeekly, assessWeeklySet } from "../api.js";
import { useT } from "../i18n";

/* What would an attack cost? The person gives answers, the server rolls 10,000 years again (losses.py) and the numbers change.
   Beside it the switch for the weekly letter. Backend: extras.py. */
const text = (v) => (v == null || typeof v === "object" ? "" : String(v));
const list = (v) => (Array.isArray(v) ? v : []);
const FIELDS = ["day_income", "max_payment", "hours", "pay_days", "customers", "cover", "own_part"];
const CASES = ["theft", "stop", "supplier", "data"];
const money = (v, sym) => {
  const n = Number(v) || 0, a = Math.abs(n);
  return sym + (a >= 1e6 ? (n / 1e6).toFixed(a >= 1e8 ? 0 : 1) + "M" : a >= 1e3 ? Math.round(n / 1e3) + "k" : Math.round(n));
};

export function CostView({ d, f, set, busy, err, onDeck, t }) {
  const sym = text(d.currency && d.currency.symbol) || "$", y = d.year || {}, w = d.worst || {}, ins = d.insured, top = Math.max(1e-9, ...list(d.fixes).map((x) => Number(x.saves) || 0));
  const amt = (v) => (d.known ? money(v, sym) : (100 * (Number(v) || 0)).toFixed(1) + " %");
  const ex = list(f.excluded);
  return (
    <div className="panel cost">
      <h2>{t("cost.h")}{text(d.countryName) ? " · " + text(d.countryName) : ""}</h2>
      <p className="hint">{t("cost.sub")}</p>
      <div className="cost-big" aria-live="polite">
        <div className="bad"><small>{t("cost.worst")}</small><b>{amt(w.cost)}</b></div>
        <div><small>{t("cost.mean")}</small><b>{amt(y.mean)}</b></div>
        <div className="good"><small>{ins ? t("cost.insured") : t("cost.after")}</small><b>{amt(ins ? ins.mean : y.after)}</b></div>
      </div>
      {!d.known ? <p className="hint camp-warn">{t("cost.parts")}</p> : null}
      <div className="cost-f">{FIELDS.map((k) => (
        <label key={k}><span>{t("cost.f." + k)}</span>
          <input className="input" type="number" min="0" inputMode="decimal" value={text(f[k])} onChange={(e) => set({ ...f, [k]: e.target.value })} /></label>))}
      </div>
      {Number(f.cover) > 0 ? <div className="cost-ex"><span>{t("cost.excluded")}</span>{CASES.map((c) => (
        <label className="chip" key={c}><input type="checkbox" checked={ex.includes(c)} onChange={() => set({ ...f, excluded: ex.includes(c) ? ex.filter((x) => x !== c) : [...ex, c] })} /> {t("cost.c." + c)}</label>))}</div> : null}
      {err ? <div className="err">{err}</div> : null}
      <h3>{t("cost.fixes")}</h3>
      <ul className="cost-l">{list(d.fixes).slice(0, 7).map((x) => (
        <li key={x.name}><span>{text(x.name)}</span><i><u style={{ width: Math.max(1, (100 * x.saves) / top) + "%" }} /></i><b>{amt(x.saves)}</b></li>))}</ul>
      {list(d.duties).length ? <><h3>{t("cost.duties")}</h3><ul className="cost-d">{list(d.duties).map((x) => (
        <li key={x.law}><b>{text(x.who)}</b> {text(x.when)} <a href={/^https:\/\//.test(text(x.url)) ? x.url : undefined} target="_blank" rel="noreferrer">{text(x.law)}</a></li>))}</ul><p className="hint">{t("cost.lawyer")}</p></> : null}
      <button className="btn" type="button" disabled={busy} onClick={onDeck}>{busy ? <span className="spinner" /> : null} {t("cost.deck")}</button>
    </div>
  );
}

export default function CostPanel({ jobId, onDeck }) {
  const [, , t] = useT();
  const [d, setD] = useState(null);
  const [f, setF] = useState({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [week, setWeek] = useState(null);
  const turn = useRef(0);
  useEffect(() => {
    let live = true;
    setD(null); setF({}); setErr("");
    assessCost(jobId).then((r) => { if (live && r && r.year) { setD(r); setF(r.answers || {}); } }).catch(() => {});
    assessWeekly(jobId).then((r) => { if (live) setWeek(!!(r && r.on)); }).catch(() => {});
    return () => { live = false; };
  }, [jobId]);
  async function ask(next, deck) {
    const my = ++turn.current;
    const { ok, data } = await assessCostNew(jobId, next, deck);
    if (my !== turn.current) return;                       // an older answer never overwrites a newer one
    if (ok && data.year) { setD(data); setErr(""); if (deck) { if (data.deck) onDeck(data.deck); else setErr(t("cost.fail")); } } else setErr(text(data && data.detail) || t("cost.fail"));
  }
  function set(next) {
    setF(next);
    const my = ++turn.current;
    setTimeout(() => { if (my === turn.current) ask(next, false); }, 500);
  }
  async function deck() { setBusy(true); try { await ask(f, true); } catch { setErr(t("cost.fail")); } setBusy(false); }
  async function letters(on) { const { ok, data } = await assessWeeklySet(jobId, on); if (ok) setWeek(!!data.on); else setErr(text(data && data.detail) || t("cost.fail")); }
  return (
    <>
      {week === null ? null : (
        <div className="panel weekly"><label className="chip"><input type="checkbox" checked={week} onChange={(e) => letters(e.target.checked)} /> <b>{t("week.h")}</b></label><p className="hint">{t("week.sub")}</p></div>)}
      {d ? <CostView d={d} f={f} set={set} busy={busy} err={err} onDeck={deck} t={t} /> : null}
    </>
  );
}

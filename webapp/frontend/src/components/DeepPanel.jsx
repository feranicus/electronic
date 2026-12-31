import { useEffect, useRef, useState } from "react";
import { assessDeep, assessDeepStart, assessDeepStop } from "../api.js";
import { useT } from "../i18n";

const STEPS = ["read", "web", "prove", "judge", "scan", "deliver"];
const text = (v) => (v == null || typeof v === "object" ? "" : String(v));
const fill = (s, v) => Object.entries(v).reduce((o, [k, x]) => o.replace("{" + k + "}", x), s);
const http = (u) => (/^https?:\/\//i.test(text(u)) ? text(u) : "");

// The second, long look. The first result stays on the page; version 2 comes beside it.
export default function DeepPanel({ jobId, onDone }) {
  const [, , t] = useT();
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const told = useRef("");

  async function look() {
    try {
      const r = await assessDeep(jobId);
      setD(r && typeof r === "object" ? r : null);
      return r;
    } catch { return null; }
  }
  useEffect(() => {
    let live = true, id = null, was = "";
    const turn = async () => {
      const r = await look();
      if (!live) return;
      const st = (r && r.state) || "";
      if (st === "done" && told.current !== jobId) {
        told.current = jobId;
        if (was && was !== "done") onDone(r.decks || []);   // it finished while the page was open
      }
      was = st || was;
      if (!r || st === "waiting" || st === "running" || st === "none") id = setTimeout(turn, st === "none" ? 30000 : 8000);
    };
    turn();
    return () => { live = false; clearTimeout(id); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, busy]);

  async function press(fn) {
    setBusy(true); setErr("");
    const { ok, data } = await fn(jobId);
    if (!ok) setErr(text(data && (data.message || data.detail)) || t("deep.fail"));
    setBusy(false);                                        // the effect above looks again
  }
  if (!d || !d.state || d.state === "off") return null;
  // How far: the short steps are worth 2 percent each, the long search says its own number.
  const own = Number((/\[(\d+)%\]/.exec(text(d.note)) || [])[1]) || 0, k = STEPS.indexOf(d.step);
  const pct = d.state === "waiting" || k < 0 ? 1 : k < 4 ? 2 + k * 2 : k === 4 ? 10 + Math.round(own * 0.86) : 98;
  const log = Array.isArray(d.log) ? d.log : [];
  const r = d.result || {}, at = STEPS.indexOf(d.step), running = d.state === "waiting" || d.state === "running";
  const fresh = Array.isArray(r.new) ? r.new : [], facts = Array.isArray(r.facts) ? r.facts : [], srv = Array.isArray(r.servers) ? r.servers : [0, 0];
  return (
    <div className="panel deep">
      <div className="deep-h">
        <h2>{d.state === "done" ? t("deep.doneH") : t("deep.h")}</h2>
        {running && <button className="btn btn-sm btn-stop" type="button" disabled={busy} onClick={() => press(assessDeepStop)}>{t("deep.stop")}</button>}
        {(d.state === "none" || d.state === "failed" || d.state === "stopped") &&
          <button className="btn btn-sm" type="button" disabled={busy} onClick={() => press(assessDeepStart)}>{t(d.state === "none" ? "deep.start" : "deep.again")}</button>}
      </div>
      {running && <p className="page-sub">{t("deep.sub")}</p>}
      {running && <div className="prog"><div className="prog-top"><span className="prog-phase">{d.step ? t("deep.s." + d.step) : ""}</span><span className="prog-meta">{pct}%</span></div>
        <div className="prog-track"><div className="prog-fill" style={{ width: pct + "%" }} /></div></div>}
      {d.state === "waiting" && <div className="status-row"><span className="spinner" /> {fill(t("deep.waiting"), { n: Number(d.ahead) || 0 })}{d.note ? " " + t("deep.retry") + " " + text(d.note) : ""}</div>}
      {d.state === "running" && (
        <ol className="deep-steps">
          {STEPS.map((k, i) => (
            <li key={k} className={i < at ? "past" : i === at ? "now" : ""}>
              {i === at && <span className="spinner" />}{t("deep.s." + k)}
              {i === at && text(d.note) && <small>{text(d.note)}</small>}
            </li>))}
        </ol>)}
      {(running || d.state === "failed") && log.length > 0 && <div className="loglist deep-log">{log.map((l, i) => <div key={i} className="ln">{text(l)}</div>)}</div>}
      {d.state === "none" && <p className="page-sub">{t("deep.none")}</p>}
      {d.state === "failed" && <div className="err">{t("deep.failed")} {text(d.note)}</div>}
      {d.state === "stopped" && <p className="page-sub">{t("deep.stopped")}</p>}
      {d.state === "done" && (
        <>
          <p className="page-sub">{fill(t("deep.sum"), { n: fresh.length, a: Number(srv[0]) || 0, b: Number(srv[1]) || 0 })}{r.truncated ? " " + t("deep.partial") : ""}</p>
          {fresh.length > 0 && <ul className="deep-new">{fresh.map((f, i) => (
            <li key={i}><span className={"deep-sev s-" + text(f.sev).toLowerCase()}>{text(f.sev)}</span> {text(f.title)}</li>))}</ul>}
          {facts.length > 0 && <details><summary>{fill(t("deep.facts"), { n: facts.length })}</summary>
            <ul className="deep-facts">{facts.map((f, i) => (
              <li key={i}><b>{text(f.name) || text(f.domain)}</b> {text(f.domain)} {text(f.year)}{" "}
                {http(f.source) && <a href={http(f.source)} target="_blank" rel="noreferrer noopener">{t("deep.source")}</a>}</li>))}</ul></details>}
        </>)}
      {err && <div className="err">{err}</div>}
    </div>
  );
}

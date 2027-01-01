import { useEffect, useRef, useState } from "react";
import { getJSON } from "../api.js";
import { useT } from "../i18n";

/* The live log of one long job: bar, steps, time left, every line, and the whole log as a file. Every job that takes longer than some seconds shows it.
   Backend: joblog.py, GET /api/joblog/<job>?after=<line>. A job that is not there yet is asked for again, for one minute. */
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const list = (v) => (Array.isArray(v) ? v : []);
const STATES = ["running", "done", "waits", "failed", "stopped"];
const two = (n) => String(n).padStart(2, "0");
const span = (s) => { const n = Math.max(0, Math.round(Number(s) || 0)); return n < 60 ? n + " s" : Math.floor(n / 60) + ":" + two(n % 60) + " min"; };
const clock = (ts) => new Date(Number(ts) * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

export default function JobLog({ job, onEnd, first = null, open = true }) {
  const [, , t] = useT();
  const [v, setV] = useState(first);
  const [show, setShow] = useState(open);
  const box = useRef(null);
  const end = useRef(onEnd);
  end.current = onEnd;
  useEffect(() => {
    if (first || !job) return undefined;
    let live = true, timer = 0, last = 0, misses = 0, ran = false, lines = [];
    async function ask() {
      let wait = 1500;
      try {
        const r = await getJSON("/api/joblog/" + job + "?after=" + last);
        if (!live) return;
        if (r && Array.isArray(r.lines)) {
          misses = 0;
          lines = lines.concat(r.lines);
          last = Number(r.last) || last;
          setV({ ...r, lines });
          if (r.state === "running") ran = true;
          else { if (ran && end.current) end.current(r.state); return; }
        } else if (++misses > 30) return;
      } catch { wait = 5000; if (++misses > 30) return; }
      if (live) timer = setTimeout(ask, wait);
    }
    ask();
    return () => { live = false; clearTimeout(timer); };
  }, [job, first]);
  const n = v ? list(v.lines).length : 0;
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [n, show]);
  if (!v) return null;
  const st = STATES.includes(v.state) ? v.state : "running";
  const steps = list(v.steps);
  const done = steps.filter((s) => s.state === "done").length;
  return (
    <div className={"job job-" + st}>
      <div className="prog-top">
        <span className="prog-phase" role="status">{t("job." + st)}{st === "running" && steps.length ? " · " + t("job.step") + " " + Math.min(done + 1, steps.length) + "/" + steps.length : ""}</span>
        <span className="prog-meta">{Number(v.percent) || 0}% · {span(v.seconds)}{st === "running" ? " · " + (v.late ? t("job.late") : t("job.left") + " " + span(v.left)) : ""}</span>
      </div>
      <div className="prog-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Number(v.percent) || 0} aria-label={txt(v.title)}>
        <div className={st === "running" ? "prog-fill" : "job-fill"} style={{ width: (Number(v.percent) || 0) + "%" }} /></div>
      {v.why && st !== "done" ? <p className="job-why">{txt(v.why)}</p> : null}
      <ol className="job-steps">{steps.map((s) => <li key={txt(s.key)} className={s.state === "done" ? "fin" : s.state === "now" ? "now" : ""}>{txt(s.label)}{s.seconds !== null && s.seconds !== undefined ? <small> {span(s.seconds)}</small> : null}</li>)}</ol>
      <div className="admin-actions">
        <button type="button" className="btn ghost sm" aria-expanded={show} onClick={() => setShow(!show)}>{t(show ? "job.hide" : "job.show")} ({n})</button>
        <a className="btn ghost sm" href={"/api/joblog/" + txt(v.id) + "/file"} download>{t("job.file")}</a>
      </div>
      {show ? <div className="loglist job-lines" ref={box} tabIndex={0} aria-label={t("job.show")}>{list(v.lines).map((l) => <div key={l.n} className={"ln " + (["ok", "warn", "bad"].includes(l.level) ? "l-" + l.level : "")}><small>{clock(l.ts)}</small> {txt(l.text)}</div>)}</div> : null}
    </div>
  );
}

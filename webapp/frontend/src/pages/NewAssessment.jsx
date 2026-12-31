import { useEffect, useRef, useState } from "react";
import { startAssess, assessEventsUrl, ackPrivacy, assessStatus,
  assessClarify, assessRefine, assessCancel } from "../api.js";
import { NOTICE, useLegalLang, LangToggle } from "../legal";
import BrandChip from "../components/BrandChip.jsx";
import DeepPanel from "../components/DeepPanel.jsx";
import CostPanel from "../components/CostPanel.jsx";
import DeckList from "../components/DeckList.jsx";
import { useT } from "../i18n";
import { useDocLangs } from "../docLangs.js";
import { countryList } from "../countries.js";

function asText(v) {
  if (v == null) return "";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  if (typeof v === "object") {
    // pretty severity-style objects as "key: value" lines; else JSON
    try {
      const ents = Object.entries(v);
      if (ents.length && ents.every(([, x]) => typeof x !== "object"))
        return ents.map(([k, x]) => k + ": " + x).join("   ");
      return JSON.stringify(v, null, 2);
    } catch { return String(v); }
  }
  return String(v);
}

// What a person wants from the summary: the counts. Which model wrote the text belongs into the log.
const counts = (v) => (v && typeof v === "object" ? Object.fromEntries(["company", "critical", "high", "medium", "low"].filter((k) => k in v).map((k) => [k, v[k]])) : v);
// The engine writes each step twice, once for machines. A person reads the other one.
const forPeople = (ls) => ls.filter((l) => !/^\s*\{"evt"/.test(asText(l)));

function fmtTime(sec) {
  const m = Math.floor(sec / 60), r = sec % 60;
  return m ? `${m}m ${String(r).padStart(2, "0")}s` : `${r}s`;
}

export default function NewAssessment() {
  // `lang` below is the DOCUMENT language (what the decks are written in). The INTERFACE language
  // comes from the shared site store, so only the translator is pulled off useT() here.
  const [, , t] = useT();
  const [company, setCompany] = useState("");
  const [acquired, setAcquired] = useState("");   // companies they took over, as the person knows them
  const [country, setCountry] = useState("");        // the country that matters most: first in the report
  const [attacked, setAttacked] = useState(false);   // asked every time: a normal run must not start then
  // Document language: defaults to the SITE language when the engine can actually render it, English
  // otherwise, and the option list comes from the engine's own dictionaries. Reading
  // `localStorage.cg_legal_lang` directly here was correct while the site and the engine shipped the
  // same two languages; the site now ships six and the engine still ships two, so that shortcut
  // would have sent `--lang it` to an engine that silently answers in English. See docLangs.js.
  const { docs: docLangs, lang, setLang, unavailable: docLangUnavailable } = useDocLangs();
  const [pct, setPct] = useState(0);        // last REAL milestone reported by the engine
  const [phase, setPhase] = useState("");   // human label for the current phase
  const [notice, setNotice] = useState(""); // e.g. "model X timed out — switching to Y"
  // GDPR Art. 13: tell the user what is collected BEFORE the processing starts, not afterwards.
  // Acknowledged once per browser; the acknowledgement itself is logged for accountability (Art. 5(2)).
  const [legalLang, setLegalLang] = useLegalLang();
  const [ackd, setAckd] = useState(() => {
    try { return localStorage.getItem("cg_privacy_ack") === "1"; } catch { return false; }
  });
  const [shown, setShown] = useState(0);    // eased value actually drawn (never goes backwards)
  const [elapsed, setElapsed] = useState(0);
  const startedRef = useRef(0);
  const [status, setStatus] = useState("idle"); // idle | running | done | error | refused
  // HOW a run ended, when it did not end well. The server now carries this on the error frame
  // (cancelled / timeout / interrupted / error) because "assessment failed" described four very
  // different events in one sentence, and three of them are not failures at all.
  const [ending, setEnding] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [lines, setLines] = useState([]);
  const [decks, setDecks] = useState([]);
  const [summary, setSummary] = useState("");
  const [errMsg, setErrMsg] = useState("");
  // A REFUSAL IS NOT AN ERROR. The engine declines a shared zone (gov.ru, co.uk) because assessing
  // it would imply one owner for thousands of independent bodies. That is a fork in the road, not a
  // crash, so it gets its own state and its own presentation: the reason, what to do, and a button
  // to go ahead deliberately as a ZONE SURVEY.
  const [refused, setRefused] = useState(null);
  // post-run clarification loop (jobhuntwow gap->answer model): after the decks are delivered we ask
  // what recon could not resolve; the operator answers / adds facts and we REFINE.
  const [jobId, setJobId] = useState(null);
  const [clarify, setClarify] = useState(null);   // {questions, summary, company} | null
  const [answers, setAnswers] = useState({});      // keyed by question.maps_to (what /refine expects)
  const [refining, setRefining] = useState(false);
  const esRef = useRef(null);
  const logRef = useRef(null);

  useEffect(() => { try { if (jobId) sessionStorage.setItem("cg_last", jobId); } catch { /* private mode */ } }, [jobId]);

  async function loadClarify(id) {
    try {
      const data = await assessClarify(id);   // getJSON returns the raw object (not {ok,data})
      if (data && (data.questions || []).length) { setClarify(data); setAnswers({}); }
      else setClarify(null);
    } catch { setClarify(null); }
  }
  const ansMulti = (key, opt) => setAnswers((a) => {
    const cur = new Set(a[key] || []);
    cur.has(opt) ? cur.delete(opt) : cur.add(opt);
    return { ...a, [key]: [...cur] };
  });
  const ansText = (key, val) => setAnswers((a) => ({ ...a, [key]: val }));
  const hasAnswers = Object.entries(answers).some(([, v]) =>
    Array.isArray(v) ? v.length : (typeof v === "boolean" ? v : String(v || "").trim()));

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [lines]);

  // The engine reports milestones (4 -> 8 -> 56 -> 62 -> 91 -> 99). Recon alone is ~70s, so a bar
  // pinned to milestones would freeze at 8% and look hung. Between milestones we ease toward the
  // NEXT one and never reach it, so it always creeps but never lies about being finished.
  const LADDER = [4, 8, 56, 62, 89, 91, 97, 99, 100];
  useEffect(() => {
    if (status !== "running") return;
    const id = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startedRef.current) / 1000));
      setShown((cur) => {
        const target = LADDER.find((x) => x > pct) ?? 100;
        const ceiling = target - 1;               // never pre-announce the next phase
        if (cur >= ceiling) return cur;
        return Math.min(ceiling, cur + (target - cur) * 0.015);
      });
    }, 400);
    return () => clearInterval(id);
  }, [status, pct]);

  useEffect(() => { setShown((c) => Math.max(c, pct)); }, [pct]);   // snap forward on a real milestone

  useEffect(() => () => { if (esRef.current) esRef.current.close(); }, []);

  // Phones evict background tabs. If we left a job running, pick it back up on return instead of
  // showing an empty form while the engine is still working.
  useEffect(() => {
    let stale = false;
    (async () => {
      let jid = null;
      try { jid = localStorage.getItem("cg_job"); } catch { /* ignore */ }
      if (!jid) return;
      // `assessStatus` is getJSON-backed, so it returns the BODY — {ok, data} was always undefined
      // here, which meant the re-attach ALWAYS bailed and cleared cg_job. A phone that evicted the
      // tab could therefore never rejoin a running assessment: the whole point of storing the id.
      // getJSON throws on 401/network, so the try/catch is what "not ok" actually looks like.
      let data;
      try { data = await assessStatus(jid); }
      catch { try { localStorage.removeItem("cg_job"); } catch { /* ignore */ } return; }
      if (stale || !data || !data.status) {
        try { localStorage.removeItem("cg_job"); } catch { /* ignore */ } return;
      }
      if (data.status === "running" && data.running === false) {
        // THE DB ROW SAYS RUNNING AND THE SERVER SAYS NOTHING IS. Believe the measurement, not
        // the label: re-attaching here is what left the operator watching a dead job at 88%.
        setCompany(data.company || "");
        setLines(data.lines || []);
        setEnding("interrupted"); setErrMsg(t("assess.interrupted")); setStatus("error");
        try { localStorage.removeItem("cg_job"); } catch { /* ignore */ }
      } else if (data.status === "running") {
        setCompany(data.company || "");
        // do NOT preload lines here: a fresh EventSource sends no Last-Event-ID, so the stream
        // replays the log from the start. Preloading would double every line.
        setLines([]);
        setStatus("running");
        startedRef.current = Date.now();
        setNotice(t("assess.reconnected"));
        attach(jid);
      } else if (data.status === "done" && (data.decks || []).length) {
        setCompany(data.company || "");
        setLines(data.lines || []); setDecks(data.decks || []);
        setSummary(data.summary || ""); setStatus("done"); setPct(100); setShown(100);
        setJobId(jid); loadClarify(jid);
        try { localStorage.removeItem("cg_job"); } catch { /* ignore */ }
      } else {
        try { localStorage.removeItem("cg_job"); } catch { /* ignore */ }
      }
    })();
    return () => { stale = true; };
  }, []);

  function acknowledge() {
    try { localStorage.setItem("cg_privacy_ack", "1"); } catch { /* private mode */ }
    setAckd(true);
    ackPrivacy();                                   // server-side record of the acknowledgement
  }

  // ONE place that wires the stream — used both by a fresh run and by resuming an in-flight job.
  function attach(jobId) {
    setJobId(jobId);
    if (esRef.current) esRef.current.close();
    const es = new EventSource(assessEventsUrl(jobId), { withCredentials: true });
    esRef.current = es;

    es.onmessage = (ev) => {
      let payload;
      try { payload = JSON.parse(ev.data); } catch { return; }
      if (payload.evt === "progress") {
        setLines((cur) => [...cur, payload.line]);
        // engine emits:  PROGRESS: [56%] BGP/ASN resilience ...
        const m = /^PROGRESS:\s*(?:\[(\d+)%\]\s*)?(.+)$/.exec(payload.line || "");
        if (m) {
          if (m[1]) setPct(Number(m[1]));
          setPhase(m[2].trim());
          // the engine announces model failover on a PROGRESS line — promote it to a banner so the
          // operator sees "the AI stalled, we switched" instead of silently getting a poorer deck
          if (/switching to|recovered on/i.test(m[2])) setNotice(m[2].trim());
        }
      } else if (payload.evt === "done") {
        try { localStorage.removeItem("cg_job"); } catch { /* ignore */ }
        setPct(100); setShown(100);
        setDecks(payload.decks || []);
        setSummary(payload.summary || "");
        setStatus("done");
        loadClarify(jobId);                          // surface the clarification questions
        es.close();
      } else if (payload.evt === "assess_refused") {
        try { localStorage.removeItem("cg_job"); } catch { /* ignore */ }
        setRefused({ reason: payload.reason || "", hint: payload.hint || "",
                     code: payload.code || "refused" });
        setStatus("refused");
        es.close();
      } else if (payload.evt === "error") {
        try { localStorage.removeItem("cg_job"); } catch { /* ignore */ }
        setEnding(payload.status || "error");
        setErrMsg(payload.message || t("assess.errFailed"));
        setStatus("error");
        es.close();
      }
    };
    es.onerror = () => {
      // DO NOT close. EventSource reconnects by itself and replays Last-Event-ID, so we resume
      // exactly where we left off. The run lives on the server now — a locked phone, a tunnel or a
      // flaky radio is a pause, not a cancellation.
      setStatus((cur) => {
        if (cur === "running") setNotice(t("assess.dropped"));
        return cur;
      });
    };
    // Clearing the banner used to test startsWith("Connection dropped"), which only worked while the
    // string was hardcoded English. The banner is set to exactly t("assess.dropped"), so compare
    // against that same value — identical behaviour, in any language.
    es.onopen = () => setNotice((n) => (n === t("assess.dropped") ? "" : n));
  }

  // STOP A RUN. The button is not the mechanism: the server kills the engine subprocess and the
  // stream then delivers the ending like any other. So this does not fake a finished state — if
  // the cancel does not take, the page keeps saying running, which is the truth.
  async function cancel() {
    if (!jobId || cancelling || status !== "running") return;
    if (!window.confirm(t("assess.cancelConfirm"))) return;
    setCancelling(true);
    const { ok, data } = await assessCancel(jobId);
    if (!ok) { setCancelling(false); setNotice(t("assess.errFailed")); return; }
    try { localStorage.removeItem("cg_job"); } catch { /* ignore */ }
    // `stopped` false means there was no live engine behind the row — a different fact, and the
    // one the operator hit on 11 Nov. Say which happened rather than one reassuring sentence.
    setEnding(data.stopped ? "cancelled" : "interrupted");
    setErrMsg(data.stopped ? t("assess.cancelled") : t("assess.cancelOrphan"));
    setStatus("error");
    setCancelling(false);
    if (esRef.current) esRef.current.close();
  }

  async function run(e, zoneSurvey = false) {
    if (e && e.preventDefault) e.preventDefault();
    const name = company.trim();
    if (!name || status === "running") return;
    if (!ackd) { acknowledge(); }                   // first Assess click = notice was shown + accepted
    setStatus("running"); setLines([]); setDecks([]); setSummary(""); setErrMsg("");
    setClarify(null); setAnswers({}); setRefused(null);   // fresh run — drop the previous state
    setEnding(""); setCancelling(false);
    setPct(0); setShown(0); setElapsed(0); setPhase(t("assess.phaseStart")); setNotice("");
    startedRef.current = Date.now();

    const { ok, data } = await startAssess(name, lang, zoneSurvey, acquired.trim(), attacked, country);
    if (!ok || !data.job_id) {
      setStatus("error");
      setErrMsg(asText((data && (data.message || (typeof data.detail === "string" ? data.detail : ""))) || t("assess.errStart")));
      return;
    }
    try { localStorage.setItem("cg_job", data.job_id); } catch { /* ignore */ }
    attach(data.job_id);
  }

  // Refine: send the clarification answers -> a NEW child run, re-scoped, streamed like the original.
  async function submitRefine() {
    if (!jobId || !hasAnswers || refining) return;
    setRefining(true);
    const { ok, data } = await assessRefine(jobId, answers, lang);
    setRefining(false);
    if (!ok || !data.job_id) {
      setErrMsg(data.message || t("assess.errRefine"));
      return;
    }
    // reset the run view and stream the child exactly like a fresh assessment
    setStatus("running"); setLines([]); setDecks([]); setSummary(""); setErrMsg("");
    setClarify(null);
    setPct(0); setShown(0); setElapsed(0); setPhase(t("assess.phaseRescope")); setNotice("");
    startedRef.current = Date.now();
    try { localStorage.setItem("cg_job", data.job_id); } catch { /* ignore */ }
    attach(data.job_id);
  }

  return (
    <>
      <h1 className="page-h">{t("assess.h1")}</h1>
      <BrandChip />
      <p className="page-sub">{t("assess.sub")}</p>

      {!ackd && (
        <div className="panel gdpr-notice">
          <div className="gdpr-head">
            <div className="gdpr-title">{NOTICE[legalLang].title}</div>
            <LangToggle lang={legalLang} setLang={setLegalLang} />
          </div>
          <p>{NOTICE[legalLang].p1}</p>
          <p>{NOTICE[legalLang].p2}</p>
          <p><a href="/privacy" target="_blank" rel="noreferrer">{NOTICE[legalLang].link}</a></p>
          <button className="btn btn-sm" type="button" onClick={acknowledge}>
            {NOTICE[legalLang].ok}
          </button>
        </div>
      )}

      <div className="panel">
        <form className="assess-row" onSubmit={run}>
          <div className="fld">
            <div className="label">{t("assess.company")}</div>
            <input className="input" placeholder={t("assess.companyPh")}
              value={company} onChange={(e) => setCompany(e.target.value)}
              disabled={status === "running"} />
          </div>
          <div className="fld">
            <div className="label">{t("deep.taken")}</div>
            <input className="input" placeholder={t("deep.takenPh")} maxLength={300}
              value={acquired} onChange={(e) => setAcquired(e.target.value)}
              disabled={status === "running"} />
          </div>
          <div className="fld fld-lang">
            <div className="label">{t("assess.country")}</div>
            <select className="input" value={country} onChange={(e) => setCountry(e.target.value)} disabled={status === "running"}>
              <option value="">{t("assess.countryAll")}</option>
              {countryList(legalLang).map(([c, n]) => <option key={c} value={c}>{n}</option>)}
            </select>
          </div>
          <div className="fld fld-lang">
            {/* The <option>s are language ENDONYMS and are never translated. The LIST comes from
                /api/langs, i.e. the dictionaries the engine actually has on disk. */}
            <div className="label">{t("assess.docLang")}</div>
            <select className="input" value={lang} onChange={(e) => setLang(e.target.value)}
              disabled={status === "running"}>
              {docLangs.map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
            </select>
            {docLangUnavailable && <div className="hint">{t("assess.docLangNote")}</div>}
          </div>
          <button className="btn" type="submit" disabled={status === "running" || !company.trim()}>
            {status === "running" ? <><span className="spinner" /> {t("assess.running")}</> : t("assess.go")}
          </button>
        </form>
        <label className="hint assess-attack"><input type="checkbox" checked={attacked} onChange={(e) => setAttacked(e.target.checked)} disabled={status === "running"} /> {t("leak.ask")}</label>

        <div className="gdpr-mini">
          {NOTICE[legalLang].mini}
          <a href="/privacy" target="_blank" rel="noreferrer">{NOTICE[legalLang].link}</a>
        </div>

        {status === "running" && (
          <div className="prog">
            <div className="prog-top">
              {/* `phase` is ENGINE output (server data) — never translated. Only the idle
                  placeholder below is ours. */}
              <span className="prog-phase">{phase || t("assess.phaseIdle")}</span>
              <span className="prog-meta">{Math.floor(shown)}% · {fmtTime(elapsed)}</span>
            </div>
            <div className="prog-track"><div className="prog-fill" style={{ width: Math.max(2, shown) + "%" }} /></div>
            {notice && <div className="prog-notice">⚠ {notice}</div>}
            <div className="prog-note">
              {elapsed > 300 ? t("assess.noteLong") : t("assess.noteShort")}
              {" "}{t("assess.noteKeepOpen")}
            </div>
          </div>
        )}

        {(status === "running" || lines.length > 0) && (
          <div className="loglist" ref={logRef}>
            {lines.length === 0 && status === "running"
              ? <div className="ln muted">{t("assess.logStarting")}</div>
              : forPeople(lines).map((l, i) => <div key={i} className="ln">{l}</div>)}
          </div>
        )}

        {status === "running" && (
          <div className="status-row">
            <span className="spinner" /> {t("assess.statusWorking")}
            {/* The way out. Present from the first second of a run, not only once it looks stuck —
                an operator who has to wait for a timeout to get a button has no control at all. */}
            <button className="btn btn-sm btn-stop" type="button"
              onClick={cancel} disabled={cancelling || !jobId}>
              {cancelling ? t("assess.cancelling") : t("assess.cancel")}
            </button>
          </div>
        )}

        {/* FOUR ENDINGS, FOUR SENTENCES. `ending` comes from the server; the generic message is
            only used when the server did not say, so a new status can never render as blank. */}
        {status === "error" && (
          <div className={ending === "cancelled" || ending === "interrupted" ? "warn" : "err"}>
            {ending === "cancelled" ? t("assess.cancelled")
              : ending === "timeout" ? t("assess.timedOut")
              : ending === "interrupted" ? t("assess.interrupted")
              : asText(errMsg)}
          </div>
        )}

        {/* A DELIBERATE REFUSAL, presented as a choice rather than a failure. The engine explains
            why a shared zone is not one company and what to do; the operator can still insist, and
            the resulting run is labelled a ZONE SURVEY end-to-end. */}
        {status === "refused" && refused && (
          <div className="refused">
            <div className="refused-h">{t("assess.refusedH")}</div>
            <p>{asText(refused.reason)}</p>
            {refused.hint && <p className="refused-hint">{asText(refused.hint)}</p>}
            {refused.code === "public_suffix" && (
              <button className="btn" type="button" onClick={() => run(null, true)}>
                {t("assess.zoneSurveyGo")}
              </button>
            )}
          </div>
        )}

        {status === "done" && (
          <>
            <div className="ok">{t(decks.some((d) => /^v2_/.test(asText(d.name))) ? "assess.done" : "assess.doneFirst")}</div>
            <DeckList decks={decks} />
            {summary && <div className="summary">{asText(counts(summary))}</div>}
          </>
        )}
      </div>

      {status === "done" && jobId && (
        <DeepPanel jobId={jobId} onDone={(ds) => { if (ds.length) setDecks(ds); loadClarify(jobId); }} />
      )}

      {status === "done" && jobId && (
        <CostPanel jobId={jobId} onDeck={(d) => { window.location.assign(d.url); }} />
      )}

      {status === "done" && clarify && (clarify.questions || []).length > 0 && (
        <div className="panel clarify">
          <h2 className="page-h" style={{ fontSize: 20, marginTop: 0 }}>{t("assess.refineH")}</h2>
          <p className="page-sub" style={{ marginTop: 4 }}>{t("assess.refineSub")}</p>

          {clarify.questions.map((q) => (
            <div key={q.id} className="clarify-q">
              <div className="clarify-title">{q.title}</div>
              {q.body && <div className="clarify-body">{q.body}</div>}

              {(q.kind === "domains_multi" || q.kind === "hosts_multi") && (
                <div className="clarify-opts">
                  {(q.options || []).map((opt) => {
                    const on = (answers[q.maps_to] || []).includes(opt);
                    return (
                      <label key={opt} className={"chip" + (on ? " chip-on" : "")}>
                        <input type="checkbox" checked={on} onChange={() => ansMulti(q.maps_to, opt)} />
                        {opt}
                      </label>
                    );
                  })}
                </div>
              )}
              {(q.sources || []).filter((s) => /^https?:\/\//i.test(asText(s.url))).map((s) => (
                <div key={asText(s.domain)} className="clarify-src">
                  <b>{asText(s.domain)}</b> {asText(s.quote)}{" "}
                  <a href={asText(s.url)} target="_blank" rel="noreferrer noopener">{t("deep.source")}</a>
                </div>
              ))}

              {q.kind === "text" && (
                <input className="input" placeholder={q.placeholder || ""}
                  value={answers[q.maps_to] || ""}
                  onChange={(e) => ansText(q.maps_to, e.target.value)} />
              )}

              {q.kind === "yesno" && (
                <label className={"chip" + (answers[q.maps_to] ? " chip-on" : "")}>
                  <input type="checkbox" checked={!!answers[q.maps_to]}
                    onChange={(e) => ansText(q.maps_to, e.target.checked)} />
                  {t("assess.yes")}
                </label>
              )}
            </div>
          ))}

          <button className="btn" type="button" onClick={submitRefine}
            disabled={!hasAnswers || refining}>
            {refining ? <><span className="spinner" /> {t("assess.refineBusy")}</> : t("assess.refineGo")}
          </button>
          {!hasAnswers && <div className="gdpr-mini">{t("assess.refineHint")}</div>}
        </div>
      )}
    </>
  );
}

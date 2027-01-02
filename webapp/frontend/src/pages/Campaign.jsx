import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { delJSON, getJSON, postForm, postJSON } from "../api.js";
import { useT } from "../i18n";

/* Sales campaign. The machine finds companies, proves people, writes and waits; a person starts it,
   approves the first texts, presses Send on LinkedIn and answers people.

   EVERY NUMBER AND REASON COMES FROM THE SERVER. This page decides nothing: /api/campaign asks the
   verb of each step again, and the eight questions before a mail are asked there too.

   Every value is turned into text before it is shown: a changed answer must never white-screen the
   cabinet. */
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const day = (ts) => (ts ? new Date(Number(ts) * 1000).toLocaleDateString() : "");
const clock = (ts) => (ts ? new Date(Number(ts) * 1000).toLocaleString([], { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "");
const TABS = ["today", "camps", "radar", "companies", "people", "texts", "desk", "replies", "leaks", "rules"];
const LIST = { companies: "/api/campaign/companies", people: "/api/campaign/people", desk: "/api/campaign/linkedin",
  replies: "/api/campaign/replies", rules: "/api/campaign/rules", radar: "/api/campaign/radar", camps: "/api/campaign/radar", leaks: "/api/leaks" };
const GRADE = { A: "ok", B: "warn", C: "muted" };

export default function Campaign({ perms = [] }) {
  const [, , t] = useT();
  const [tab, setTab] = useState("today");
  const [b, setB] = useState(null);
  const [d, setD] = useState(null);
  const [state, setState] = useState("draft");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState("");
  const [flaw, setFlaw] = useState("");       // "CVE|product", chosen on the radar, used in the form
  const may = (v) => perms.includes(v);

  const load = useCallback(async (which = tab, st = state) => {
    try {
      const board = await getJSON("/api/campaign");
      setB(board);
      const url = which === "texts" ? "/api/campaign/messages?state=" + st : LIST[which];
      const list = url ? await getJSON(url) : null;
      setD(list ? { tab: which, ...list } : { tab: which });
    } catch (e) {
      setErr(t("leak.unasked"));
    }
  }, [tab, state, t]);
  useEffect(() => { load(); }, [load]);

  async function act(key, path, body, done) {
    setBusy(key); setErr(""); setOk("");
    const r = await postJSON("/api/campaign" + path, body || {});
    setBusy("");
    if (!r.ok) { setErr(txt((r.data && r.data.detail) || t("camp.saveFail"))); return null; }
    if (done) setOk(done);
    await load();
    return r.data;
  }

  const here = d && d.tab === tab ? d : null;
  const p = { t, b, d: here, flaw, setFlaw, act, busy, may, setErr, setOk, load };
  const n = (b && b.numbers) || {};
  const badge = { texts: n.to_approve, desk: b && b.today && b.today.linkedin, replies: b && b.today && b.today.answers.length };

  return (
    <div className="page">
      <h1>{t("camp.h1")}</h1>
      <p className="lede">{t("camp.lede")}</p>
      {err ? <div className="err" role="alert">{err}</div> : null}
      {ok ? <div className="ok" role="status">{ok}</div> : null}
      {b && b.search_off ? <div className="err">{t("camp.searchOff")} {txt(b.search_off)}</div> : null}
      {b && b.worker && b.worker.fault ? <div className="err">{t("camp.fault")} {txt(b.worker.fault)}</div> : null}

      <div className="admin-tabs camp-tabs" role="tablist">
        {TABS.map((k) => (
          <button type="button" role="tab" key={k} aria-selected={tab === k}
                  className={"admin-tab" + (tab === k ? " on" : "")}
                  onClick={() => { setErr(""); setOk(""); setTab(k); }}>
            {t("camp.tab." + k)}{badge[k] ? <span className="camp-n">{txt(badge[k])}</span> : null}
          </button>
        ))}
      </div>

      {!b ? <span className="spinner" /> : null}
      {b && tab === "today" ? <Today {...p} go={setTab} /> : null}
      {b && tab === "camps" ? <Camps {...p} /> : null}
      {b && tab === "radar" ? <Radar {...p} go={setTab} /> : null}
      {b && tab === "leaks" ? <Leaks {...p} /> : null}
      {b && tab === "companies" ? <Companies {...p} /> : null}
      {b && tab === "people" ? <People {...p} /> : null}
      {b && tab === "texts" ? <Texts {...p} state={state} setState={setState} /> : null}
      {b && tab === "desk" ? <Desk {...p} /> : null}
      {b && tab === "replies" ? <Replies {...p} /> : null}
      {b && tab === "rules" ? <Rules {...p} /> : null}
    </div>
  );
}

function Num({ v, label }) {
  return <div className="camp-num"><b>{txt(v ?? 0)}</b><span>{label}</span></div>;
}

/* ---- today: what waits for a person, then what the machine did ---- */
// The tabs are exported for the language audit (tools/i18n_audit.jsx), which renders them with invented data.
export function Today({ t, b, act, busy, may, go }) {
  const n = b.numbers, me = b.me;
  const steps = [
    [me.contacts > 0, t("camp.s1"), "people"], [me.readable, t("camp.s0"), "/app/admin"], [me.ok, t("camp.s2"), "rules"], [!!b.settings.address, t("camp.s3"), "rules"],
    [b.campaigns.length > 0, t("camp.s4"), "camps"], [b.campaigns.some((c) => c.state === "running"), t("camp.s5"), "camps"],
  ];
  const open = steps.filter((s) => !s[0]);
  return (
    <>
      {open.length ? (
        <div className="card camp-card">
          <h3>{t("camp.first")}</h3>
          <ol className="camp-steps">
            {steps.map(([done, label, to]) => (
              <li key={label} className={done ? "done" : ""}>
                <span aria-hidden="true">{done ? "✓" : "○"}</span>
                {done ? label : to[0] === "/" ? <Link to={to}>{label}</Link>
                  : <button type="button" className="linkish" onClick={() => go(to)}>{label}</button>}
              </li>
            ))}
          </ol>
        </div>
      ) : null}
      <div className="camp-nums">
        <Num v={n.companies} label={t("camp.nCompanies")} /><Num v={n.good} label={t("camp.nGood")} />
        <Num v={n.people} label={t("camp.nPeople")} /><Num v={n.mails} label={t("camp.nMails")} />
        <Num v={n.linkedin} label={t("camp.nLinkedin")} /><Num v={n.back} label={t("camp.nBack")} />
        <Num v={n.answers} label={t("camp.nAnswers")} /><Num v={n.yes} label={t("camp.nYes")} />
        <Num v={n.no} label={t("camp.nNo")} /><Num v={n.meetings} label={t("camp.nMeetings")} />
      </div>
      <div className="card camp-card">
        <h3>{t("camp.waits")}</h3>
        <ul className="pipe-notes">
          {n.to_approve ? <li><button type="button" className="linkish" onClick={() => go("texts")}>{t("camp.wTexts").replace("{n}", n.to_approve)}</button></li> : null}
          {b.today.linkedin ? <li><button type="button" className="linkish" onClick={() => go("desk")}>{t("camp.wDesk").replace("{n}", b.today.linkedin)}</button></li> : null}
          {b.today.answers.map((r) => (
            <li key={r.id}><button type="button" className="linkish" onClick={() => go("replies")}>{txt(r.sender)}</button>
              <span className="tag muted">{t("camp.k." + r.kind)}</span></li>
          ))}
          {b.today.calls.map((c) => (
            <li key={c.id}>{t("camp.call")} {txt(c.body)}{" "}
              {may("campaign.work") ? <button type="button" className="btn ghost sm" disabled={busy === c.id}
                onClick={() => act(c.id, "/linkedin/" + c.id, { action: "sent" })}>{t("camp.done")}</button> : null}</li>
          ))}
          {!n.to_approve && !b.today.linkedin && !b.today.answers.length && !b.today.calls.length
            ? <li className="muted">{t("camp.nothing")}</li> : null}
        </ul>
      </div>
      <div className="card camp-card">
        <h3>{t("camp.diary")}</h3>
        <p className="hint">{b.worker.alive ? t("camp.alive") : t("camp.asleep")} {t("camp.cost")
          .replace("{day}", txt(n.usd_today)).replace("{all}", txt(n.usd_total)).replace("{n}", txt(n.searches_today))}</p>
        <ul className="pipe-notes camp-log">
          {b.log.map((l, i) => <li key={i}><small className="muted">{clock(l.ts)}</small> {txt(l.line)}</li>)}
        </ul>
      </div>
    </>
  );
}

/* ---- campaigns ---- */
export function Camps({ t, b, d, act, busy, may, flaw = "", setFlaw = () => {} }) {
  const [kind, setKind] = useState(flaw ? "notice" : "");
  const [seen, setSeen] = useState(null);
  const rows = [...((d && d.rows) || []), ...((d && d.news) || []).filter((r) => r.list && !r.top)];        // the 30, and what the news brings
  const row = rows.find((r) => r.cve + "|" + r.key === flaw);
  const groups = [...new Set(rows.map((r) => r.group))];
  const [name, setName] = useState("");
  const [ccs, setCcs] = useState([]);
  const [kinds, setKinds] = useState([]);
  const [src, setSrc] = useState(["contacts", "web"]);
  const [max, setMax] = useState(100);
  const [paste, setPaste] = useState({});
  const flip = (list, set, k) => set(list.includes(k) ? list.filter((x) => x !== k) : [...list, k]);
  return (
    <>
      {b.campaigns.map((c) => (
        <div className="card camp-card" key={c.id}>
          <div className="admin-head">
            <h3>{txt(c.name)} <span className={"tag " + (c.state === "running" ? "ok" : "muted")}>{t("camp.st." + c.state)}</span></h3>
            {may("campaign.start") ? (
              <div className="admin-actions">
                {c.state !== "running" && c.state !== "ended" ? <button type="button" className="btn sm" disabled={busy === c.id}
                  onClick={() => act(c.id, "/campaigns/" + c.id + "/state", { state: "running" }, t("camp.started"))}>{t("camp.start")}</button> : null}
                {c.state === "running" ? <button type="button" className="btn ghost sm" disabled={busy === c.id}
                  onClick={() => act(c.id, "/campaigns/" + c.id + "/state", { state: "paused" })}>{t("camp.pause")}</button> : null}
                {c.state === "paused" ? <button type="button" className="btn ghost sm danger" disabled={busy === c.id}
                  onClick={() => window.confirm(t("camp.endAsk")) && act(c.id, "/campaigns/" + c.id + "/state", { state: "ended" })}>{t("camp.end")}</button> : null}
              </div>
            ) : null}
          </div>
          {c.kind === "notice" ? <p className="hint"><span className="tag warn">{t("camp.kindNotice")}</span> {txt(c.flaw.name)}, <a href={txt(c.flaw.link)} target="_blank" rel="noreferrer">{txt(c.flaw.cve)}</a></p> : null}
          {c.note ? <p className="hint camp-warn">{txt(c.note)}</p> : null}
          <p className="hint">{t("camp.from")} {txt(c.sender)} · {c.countries.join(", ")} · {t("camp.approved").replace("{n}", c.approved).replace("{of}", c.approve_first)}</p>
          {c.mailbox ? <p className="hint camp-warn">{txt(c.mailbox)}</p> : null}
          <div className="chips">
            {Object.entries(c.counts).map(([k, v]) => <span className="chip" key={k}>{t("camp.s." + k)}: <b>{txt(v)}</b></span>)}
          </div>
          {may("campaign.work") && c.state !== "ended" ? (
            <details className="camp-more"><summary>{t("camp.addList")}</summary>
              <textarea className="input" rows={4} value={paste[c.id] || ""} placeholder={t("camp.addHint")}
                        aria-label={t("camp.addList")} onChange={(e) => setPaste({ ...paste, [c.id]: e.target.value })} />
              <button type="button" className="btn sm" disabled={busy === "add" || !(paste[c.id] || "").trim()}
                      onClick={async () => {
                        const r = await act("add", "/campaigns/" + c.id + "/companies", { text: paste[c.id] });
                        if (r) setPaste({ ...paste, [c.id]: (r.not || []).join("\n") });
                      }}>{t("camp.add")}</button>
            </details>
          ) : null}
        </div>
      ))}
      {may("campaign.work") ? (
        <form className="card camp-card" onSubmit={async (e) => {
          e.preventDefault();
          const notice = kind === "notice";
          const r = await act("new", "/campaigns", { name: name.trim() || (row ? [row.name, ...ccs].join(" ") : ""), countries: ccs, types: kinds, sources: src, max_companies: Number(max) || 100,
            cve: notice && row ? row.cve : "", key: notice && row ? row.key : "" }, t("camp.made"));
          if (r) { setName(""); setCcs([]); setFlaw(""); setSeen(null); }
        }}>
          <h3>{t("camp.new")}</h3>
          <div className="label">{t("camp.kind")}</div>
          <div className="chips">{["", "notice"].map((k) => (
            <button type="button" key={k} className={"chip" + (kind === k ? " on" : "")} aria-pressed={kind === k} onClick={() => setKind(k)}>{t(k ? "camp.kindNotice" : "camp.kindPartner")}</button>))}</div>
          {kind === "notice" ? (
            <>
              <div className="fld"><div className="label">{t("camp.flaw")}</div>
                <select className="input" value={flaw} aria-label={t("camp.flaw")} onChange={(e) => { setFlaw(e.target.value); setSeen(null); }}>
                  <option value="">{t("camp.flawPick")}</option>
                  {groups.map((g) => (
                    <optgroup label={txt(g)} key={g}>
                      {rows.filter((r) => r.group === g).map((r) => (
                        <option key={r.cve} value={r.cve + "|" + r.key} disabled={!r.findable}>{txt(r.name)} · {txt(r.cve)} · {txt(r.since)}{r.findable ? "" : " · " + t("camp.hidden")}</option>))}
                    </optgroup>))}
                </select></div>
              {!rows.length ? <p className="hint camp-warn">{t("camp.radarEmpty")}</p> : null}
              {row ? <div className="camp-in"><p className="hint">{txt(row.text)}</p><p className="hint">{t("camp.noticeNote")}</p></div> : null}
            </>) : null}
          <div className="fld"><div className="label">{t("camp.name")}</div>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={t("camp.nameHint")} aria-label={t("camp.name")} /></div>
          <div className="label">{t("camp.countries")}</div>
          <div className="chips">
            {ccs.map((c) => {
              const x = b.countries.find((y) => y.code === c) || {};
              return <button type="button" className="chip on" key={c} onClick={() => flip(ccs, setCcs, c)}>{txt(x.name)} · {t("camp.d." + x.door)} ×</button>;
            })}
            <select className="input camp-pick" value="" aria-label={t("camp.countries")} onChange={(e) => e.target.value && flip(ccs, setCcs, e.target.value)}>
              <option value="">{t("camp.addCountry")}</option>
              {b.countries.filter((c) => !ccs.includes(c.code)).map((c) => <option key={c.code} value={c.code}>{txt(c.name)} · {t("camp.d." + c.door)}</option>)}
            </select>
          </div>
          {kind === "notice" ? null : <>
          <div className="label">{t("camp.types")}</div>
          <div className="chips">{b.types.map((k) => (
            <button type="button" key={k.key} className={"chip" + (kinds.includes(k.key) ? " on" : "")} aria-pressed={kinds.includes(k.key)}
                    onClick={() => flip(kinds, setKinds, k.key)}>{txt(k.label)}</button>))}</div>
          <div className="label">{t("camp.sources")}</div>
          <div className="chips">{["contacts", "web", "networks"].map((k) => (
            <button type="button" key={k} className={"chip" + (src.includes(k) ? " on" : "")} aria-pressed={src.includes(k)}
                    onClick={() => flip(src, setSrc, k)}>{t("camp.src." + k)}</button>))}</div>
          </>}
          {kind === "notice" && row && ccs.length ? (
            <p className="hint"><button type="button" className="btn ghost sm" disabled={busy === "count"} onClick={async () => {
              const r = await act("count", "/radar/count", { cve: row.cve, key: row.key, countries: ccs }); if (r) setSeen(r.count);
            }}>{t("camp.count")}</button>{" "}{seen ? Object.entries(seen).map(([c, n]) => c + ": " + txt(n)).join(" · ") + " " + t("camp.countNote") : ""}</p>) : null}
          <div className="fld camp-short"><div className="label">{t("camp.max")}</div>
            <input className="input" type="number" min="5" max="2000" value={max} onChange={(e) => setMax(e.target.value)} aria-label={t("camp.max")} /></div>
          <p className="hint">{t("camp.newNote")}</p>
          <button className="btn" disabled={busy === "new" || !ccs.length || (kind === "notice" ? !row : !name.trim())}>{t("camp.create")}</button>
        </form>
      ) : null}
    </>
  );
}

/* ---- the CVE Radar: 30 flaws attackers use now, ranked by code ---- */
const pct = (x) => Math.round(Number(x || 0) * 100) + " %";
export function Radar({ t, d, may, setFlaw, go }) {
  const [open, setOpen] = useState("");
  if (!d) return <span className="spinner" />;
  const rows = d.rows || [];
  return (
    <div className="card camp-card">
      <h3>{t("camp.radarH")}</h3>
      <p className="hint">{t("camp.radarNote")}</p>
      <div className="chips">{Object.entries(d.sources || {}).map(([k, v]) => (
        <span className="chip" key={k}>{txt(k)} <span className={"tag " + (v.ok ? "ok" : "warn")}>{v.ok ? txt(v.date) : t("camp.silent") + " " + txt(v.date)}</span></span>))}</div>
      <ul className="pipe-notes camp-list">
        {rows.map((r) => {
          const id = r.cve + "|" + r.key;
          return (
            <li key={r.cve}>
              <button type="button" className="linkish" aria-expanded={open === id} onClick={() => setOpen(open === id ? "" : id)}>
                <span className={"tag " + (r.score >= 60 ? "warn" : "muted")}>{txt(r.score)}</span> <b>{txt(r.name)}</b></button>{" "}
              <small className="muted">{txt(r.cve)} · {txt(r.since)} · EPSS {pct(r.epss)}</small>{" "}
              {r.ransomware ? <span className="tag warn">{t("camp.ransom")}</span> : null}{" "}
              {r.old ? <span className="tag muted">{t("camp.old")}</span> : null}{" "}
              {r.findable ? null : <span className="tag muted">{t("camp.hidden")}</span>}
              {open === id ? (
                <div className="camp-in">
                  <p className="hint">{txt(r.text)}</p>
                  <p className="hint">{(r.why || []).map(txt).join(" · ")}</p>
                  {(r.also || []).length ? <p className="hint">{t("camp.also")} {r.also.map(txt).join(", ")}</p> : null}
                  <p className="hint">{/^https:\/\//.test(txt(r.link)) ? <a href={r.link} target="_blank" rel="noreferrer">{t("camp.vendor")}</a> : null}{" "}
                    <a href={"https://nvd.nist.gov/vuln/detail/" + txt(r.cve)} target="_blank" rel="noreferrer">NVD</a>{" "}
                    {/^https:\/\//.test(txt(r.bsi)) ? <a href={r.bsi} target="_blank" rel="noreferrer">BSI</a> : null}</p>
                  {r.findable && may("campaign.work") ? <button type="button" className="btn sm" onClick={() => { setFlaw(id); go("camps"); }}>{t("camp.tell")}</button> : null}
                </div>) : null}
            </li>);
        })}
        {!rows.length ? <li className="muted">{t("camp.radarEmpty")}</li> : null}
      </ul>
      {(d.news || []).length ? <>
        <h3>{t("camp.newsH")}</h3>
        <p className="hint">{t("camp.newsNote")}</p>
        <ul className="pipe-notes camp-list">{(d.news || []).map((r) => (
          <li key={"n" + r.cve}><b>{txt(r.name) || txt(r.cve)}</b>{" "}<small className="muted">{txt(r.cve)} · {txt(r.day)} · EPSS {pct(r.epss)}{r.cvss ? " · CVSS " + txt(r.cvss) : ""}</small>{" "}
            <span className={"tag " + (r.list ? "warn" : "muted")}>{r.list ? t("camp.onList") + " " + txt(r.list) : t(r.claimed ? "camp.claimed" : "camp.talked")}</span>
            <p className="hint">{/^https:\/\//.test(txt(r.url)) ? <a href={r.url} target="_blank" rel="noreferrer">{txt(r.title)}</a> : txt(r.title)} ({txt(r.source)}){" "}
              <a href={"https://nvd.nist.gov/vuln/detail/" + txt(r.cve)} target="_blank" rel="noreferrer">NVD</a></p>
            {r.findable && may("campaign.work") ? <button type="button" className="btn sm" onClick={() => { setFlaw(r.cve + "|" + r.key); go("camps"); }}>{t("camp.tell")}</button> : null}</li>))}</ul></> : null}
      {(d.watch || []).length ? <>
        <h3>{t("camp.watchH")}</h3>
        <p className="hint">{t("camp.watchNote")}</p>
        <ul className="pipe-notes camp-list">{(d.watch || []).map((r) => (
          <li key={r.id}><span className={"tag " + (r.severity === "critical" ? "warn" : "muted")}>{txt(r.severity)}</span> <b>{txt(r.name)}</b>{" "}
            <small className="muted">{txt(r.cve) || txt(r.id)} · {txt(r.since)} · EPSS {pct(r.epss)}</small>
            <p className="hint">{txt(r.text)} {(r.fixed || []).length ? t("camp.watchFix") + " " + r.fixed.map(txt).join(", ") : ""} {/^https:\/\//.test(txt(r.link)) ? <a href={r.link} target="_blank" rel="noreferrer">{t("camp.vendor")}</a> : null}</p></li>))}</ul></> : null}
    </div>
  );
}

/* Which doors were open that day? Its own process, stored data only, administrator only. */
function Doors({ t, id, setErr }) {
  const [open, setOpen] = useState(false);
  const [r, setR] = useState(null);
  const [f, setF] = useState({ at: "", scope: "" });
  const url = "/api/leaks/incident/" + id + "/doors";
  const read = useCallback(async () => {
    try { const d = await getJSON(url); setR(d); if ((d.known || []).length) setF((x) => (x.scope ? x : { ...x, scope: d.known.join("\n") })); } catch { setR({ state: "none" }); }
  }, [url]);
  useEffect(() => { if (open) read(); }, [open, read]);
  useEffect(() => { if (!r || r.state !== "running") return undefined; const k = setTimeout(read, 5000); return () => clearTimeout(k); }, [r, read]);
  async function start(e) {
    e.preventDefault(); setErr("");
    const a = await postJSON(url, { at: f.at ? new Date(f.at).toISOString() : "", scope: f.scope });
    if (!a.ok) { setErr(txt((a.data && a.data.detail) || t("camp.saveFail"))); return; }
    read();
  }
  return (
    <div className="camp-more">
      <button type="button" className="btn ghost sm" aria-expanded={open} onClick={() => setOpen(!open)}>{t("leak.doors")}</button>
      {open ? (
        <div className="camp-in">
          <p className="hint">{t("leak.doorsNote")}</p>
          <form onSubmit={start}>
            <div className="fld camp-short"><div className="label">{t("leak.at")}</div><input className="input" type="datetime-local" value={f.at} onChange={(e) => setF({ ...f, at: e.target.value })} aria-label={t("leak.at")} /></div>
            <div className="fld"><div className="label">{t("leak.scope")}</div><textarea className="input" rows={4} value={f.scope} onChange={(e) => setF({ ...f, scope: e.target.value })} aria-label={t("leak.scope")} /></div>
            <button className="btn sm" disabled={!f.at || !f.scope.trim() || (r && r.state === "running")}>{r && r.state === "running" ? <span className="spinner" /> : t("leak.look")}</button>
          </form>
          {r && r.error ? <p className="hint camp-warn">{txt(r.error)}</p> : null}
          {r && r.doors ? (
            <>
              <p className="hint">{r.nothing_sent ? <span className="tag ok">{t("leak.nothingSent")}</span> : <span className="tag warn">{(r.receipt && r.receipt.blocked || []).map(txt).join(", ")}</span>}</p>
              {(r.notes || []).concat(r.scripts || []).map((n, i) => <p className="hint camp-warn" key={i}>{txt(n)}</p>)}
              <ol className="pipe-notes">{r.doors.map((d, i) => (
                <li key={i}><b>{txt(d.product)}</b> <span className={"tag " + (d.tier === "check first" ? "warn" : "muted")}>{txt(d.tier)}{d.sum ? " · " + txt(d.sum) : ""}</span>{" "}
                  <small className="muted">{(d.hosts || []).slice(0, 6).map(txt).join(", ")}{(d.hosts || []).length > 6 ? " +" + (d.hosts.length - 6) : ""}</small>
                  <div className="hint">{(d.evidence || []).map(txt).join(". ")}</div>
                  <div className="hint">{t("leak.against")} {txt(d.against)}</div>
                  <div className="hint">{t("leak.proves")} {txt(d.proves)}</div>
                  <div className="hint">{t("leak.clears")} {txt(d.clears)}</div>
                  <div className="hint">{t("leak.asks")} {txt(d.owner)}</div></li>))}</ol>
            </>) : null}
        </div>) : null}
    </div>
  );
}

/* ---- leak watch: claims of criminal groups, known breaches, fake sites. A person confirms. ---- */
/* The alarm watch: big companies of Europe and Angola. It watches by itself, nobody enters a list. */
export function Red({ t, may, setErr, setOk, first = null }) {
  const [d, setD] = useState(first);
  const get = () => getJSON("/api/leaks/red").then((r) => setD(r && r.alerts ? r : { alerts: [], sources: [] })).catch(() => setD({ alerts: [], sources: [], fault: true }));
  useEffect(() => { get(); }, []);
  if (!d) return <span className="spinner" />;
  async function wrong(a) {
    const r = await postJSON("/api/leaks/red/" + a.id + "/false", {});
    if (r && r.ok === false) { setErr(txt((r.data && r.data.detail) || t("camp.saveFail"))); return; }
    setOk(t("camp.saved")); get();
  }
  const quiet = (d.sources || []).filter((s) => s.ok === false);
  return (
    <div className="card camp-card">
      <h3>{t("red.h")} <span className="tag muted">{d.on ? t("red.n").replace("{n}", txt(d.companies)).replace("{c}", txt(d.countries)) : t("red.off")}</span></h3>
      <p className="hint">{t("red.note")}</p>
      {d.fault ? <p className="hint">{t("leak.unasked")}</p> : null}
      {quiet.length ? <p className="hint">{t("leak.unasked")}: {quiet.map((s) => t("red.s." + s.name)).join(", ")}</p> : null}
      <ul className="pipe-notes camp-list">
        {(d.alerts || []).map((a) => (
          <li key={a.id}><span className={"tag " + (a.level === "RED" ? "bad" : "warn")}>{a.level === "RED" ? t("red.red") : t("red.warning")}</span>{" "}
            <b>{txt(a.name)}</b> <small className="muted">{txt(a.country)}, {clock(a.ts)}{a.state === "false" ? " · " + t("red.false") : ""}</small>
            <div className="hint">{(a.kinds || []).map((k) => t("red.k." + k)).join(", ")}</div>
            <div className="admin-actions">
              <a className="btn sm" href={"/api/leaks/red/" + a.id}>{t("red.report")}</a>
              {may("campaign.work") && a.state === "open" ? <button type="button" className="btn ghost sm" onClick={() => window.confirm(t("red.falseAsk")) && wrong(a)}>{t("red.wrong")}</button> : null}</div></li>))}
        {!(d.alerts || []).length ? <li className="muted">{t("red.nothing")}</li> : null}
      </ul>
    </div>);
}


export function Leaks({ t, d, busy, may, setErr, setOk, load }) {
  const [f, setF] = useState({ company: "", domains: "", supplier_of: "" });
  if (!d) return <span className="spinner" />;
  async function send(path, body, done) {
    setErr(""); setOk("");
    const r = body === null ? await delJSON("/api/leaks" + path) : await postJSON("/api/leaks" + path, body);
    if (r && r.ok === false) { setErr(txt((r.data && r.data.detail) || t("camp.saveFail"))); return false; }
    if (done) setOk(done);
    await load();
    return true;
  }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const work = may("campaign.work"), full = f.company.trim() && f.domains.trim();
  return (
    <>
      <Red t={t} may={may} setErr={setErr} setOk={setOk} />
      <div className="card camp-card">
        <h3>{t("leak.h")}</h3>
        <p className="hint">{t("leak.note")}</p>
        <div className="chips">{(d.sources || []).map((s) => (
          <span className="chip" key={s.name}><a href={s.url} target="_blank" rel="noreferrer">{txt(s.name)}</a>{" "}
            <span className={"tag " + (s.ok && !s.old ? "ok" : "warn")}>{s.asked ? (s.ok ? clock(s.asked) : t("leak.unasked")) : t("leak.never")}{s.old ? " · " + t("leak.old") : ""}</span></span>))}</div>
        <ul className="pipe-notes camp-list">
          {(d.hits || []).map((h) => (
            <li key={h.id}><b>{txt(h.company)}</b>{h.supplier_of ? <small className="muted"> {t("leak.supplier")} {txt(h.supplier_of)}</small> : null}{" "}
              <span className={"tag " + (h.state === "new" ? "warn" : "muted")}>{t("leak.k." + h.kind)}</span>{h.how === "name" ? <span className="tag muted">{t("leak.nameOnly")}</span> : null}
              <div className="hint">{h.kind === "claim" ? t("leak.claimed").replace("{g}", txt(h.claimed_by)) + " " : ""}<i>{txt(h.title)}</i>, {day(h.seen)}{" "}
                <a href={h.url} target="_blank" rel="noreferrer">{t("deep.source")}</a></div>
              {h.state === "new" && work ? <div className="admin-actions">
                <button type="button" className="btn sm" onClick={() => send("/hits/" + h.id, { action: "yes" }, t("camp.saved"))}>{t("leak.yes")}</button>
                <button type="button" className="btn ghost sm" onClick={() => send("/hits/" + h.id, { action: "no" }, t("camp.saved"))}>{t("leak.no")}</button></div> : null}</li>))}
          {!(d.hits || []).length ? <li className="muted">{t("leak.nothing")}</li> : null}
        </ul>
      </div>
      {(d.incidents || []).length ? (
        <div className="card camp-card"><h3>{t("leak.attack")}</h3><p className="hint">{t("leak.attackNote")}</p>
          <ul className="pipe-notes">{d.incidents.map((x) => (
            <li key={x.id}><b>{txt(x.company)}</b> <small className="muted">{txt(x.why)}, {day(x.since)}</small>{" "}
              {work ? <button type="button" className="btn ghost sm" onClick={() => window.confirm(t("leak.closeAsk")) && send("/incident/" + x.id + "/close", {})}>{t("leak.close")}</button> : null}
              {may("campaign.rules") ? <Doors t={t} id={x.id} setErr={setErr} /> : null}</li>))}</ul>
        </div>) : null}
      <div className="card camp-card">
        <h3>{t("leak.watched")} <span className="tag muted">{(d.watch || []).length}</span></h3>
        <ul className="pipe-notes">{(d.watch || []).map((w) => (
          <li key={w.id}><b>{txt(w.company)}</b> <small className="muted">{(w.domains || []).map(txt).join(", ")}{w.supplier_of ? " · " + t("leak.supplier") + " " + txt(w.supplier_of) : ""}</small>{" "}
            {work ? <button type="button" className="btn ghost sm" onClick={() => window.confirm(t("leak.dropAsk")) && send("/watch/" + w.id, null)}>{t("leak.drop")}</button> : null}</li>))}</ul>
        {work ? (
          <form className="assess-row" onSubmit={async (e) => { e.preventDefault(); if (await send("/watch", f, t("camp.saved"))) setF({ company: "", domains: "", supplier_of: "" }); }}>
            <div className="fld"><div className="label">{t("leak.company")}</div><input className="input" value={f.company} onChange={set("company")} aria-label={t("leak.company")} /></div>
            <div className="fld"><div className="label">{t("leak.domains")}</div><input className="input" value={f.domains} onChange={set("domains")} placeholder="example.com, example.co.ao" aria-label={t("leak.domains")} /></div>
            <div className="fld"><div className="label">{t("leak.of")}</div><input className="input" value={f.supplier_of} onChange={set("supplier_of")} aria-label={t("leak.of")} /></div>
            <button className="btn sm" disabled={!full || busy === "w"}>{t("leak.watch")}</button>
            <button type="button" className="btn ghost sm danger" disabled={!full} onClick={() => window.confirm(t("leak.markAsk")) && send("/incident", f, t("camp.saved"))}>{t("leak.mark")}</button>
          </form>) : null}
      </div>
    </>
  );
}

/* ---- companies ---- */
export function Companies({ t, d, act, busy, may }) {
  const [open, setOpen] = useState("");
  const [f, setF] = useState("");
  if (!d) return <span className="spinner" />;
  const all = d.companies || [];
  const states = [...new Set(all.map((c) => c.state))];
  const go = (c, action) => act(c.id, "/companies/" + c.id, { action });
  return (
    <div className="card camp-card">
      <div className="chips">
        <button type="button" className={"chip" + (!f ? " on" : "")} onClick={() => setF("")}>{t("camp.all")} {all.length}</button>
        {states.map((s) => <button type="button" key={s} className={"chip" + (f === s ? " on" : "")} onClick={() => setF(s)}>{t("camp.s." + s)} {all.filter((c) => c.state === s).length}</button>)}
      </div>
      <ul className="pipe-notes camp-list">
        {all.filter((c) => !f || c.state === f).map((c) => (
          <li key={c.id}>
            <button type="button" className="linkish" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? "" : c.id)}>
              {c.grade ? <span className={"tag " + (GRADE[c.grade] || "muted")}>{txt(c.score)}</span> : null} <b>{txt(c.name)}</b>
            </button>{" "}
            <small className="muted">{[c.country_name, c.domain, c.ctype].filter(Boolean).map(txt).join(" · ")}</small>{" "}
            <span className="tag muted">{t("camp.s." + c.state)}</span>
            {c.why ? <div className="hint">{txt(c.why)}</div> : null}
            {open === c.id ? (
              <div className="camp-in">
                <p className="hint">{t("camp.sourceIs")} {txt(c.source)} · {t("camp.d." + c.door)}</p>
                {(c.parts || []).map((x) => (
                  <div key={x.key} className={"camp-part" + (x.points ? "" : " zero")}>
                    <b>{txt(x.points)}</b><span>{txt(x.why)}{c.facts[x.key] ? <i> “{txt(c.facts[x.key])}”</i> : null}</span>
                  </div>))}
                {may("campaign.work") ? (
                  <div className="admin-actions">
                    {c.state === "notforus" ? <button type="button" className="btn ghost sm" disabled={busy === c.id} onClick={() => go(c, "good")}>{t("camp.aGood")}</button> : null}
                    <button type="button" className="btn ghost sm" disabled={busy === c.id} onClick={() => go(c, "again")}>{t("camp.aAgain")}</button>
                    <button type="button" className="btn ghost sm" disabled={busy === c.id} onClick={() => go(c, "notforus")}>{t("camp.aNot")}</button>
                    <button type="button" className="btn ghost sm" disabled={busy === c.id} onClick={() => go(c, "meeting")}>{t("camp.aMeet")}</button>
                    <button type="button" className="btn ghost sm danger" disabled={busy === c.id}
                            onClick={() => window.confirm(t("camp.stopAsk").replace("{c}", txt(c.name))) && go(c, "stop")}>{t("camp.aStop")}</button>
                  </div>) : null}
              </div>) : null}
          </li>))}
        {!all.length ? <li className="muted">{t("camp.noCompanies")}</li> : null}
      </ul>
    </div>
  );
}

/* ---- people, and the contact list of this person ---- */
export function People({ t, b, d, may, setErr, setOk, load }) {
  const [up, setUp] = useState(false);
  async function send(e) {
    const file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file) return;
    setUp(true); setErr(""); setOk("");
    const r = await postForm("/api/campaign/contacts", { file });
    setUp(false);
    if (!r.ok) { setErr(txt((r.data && r.data.detail) || t("camp.saveFail"))); return; }
    setOk(t("camp.contactsOk").replace("{n}", txt(r.data.contacts)));
    load();
  }
  return (
    <>
      {may("campaign.work") ? (
        <div className="card camp-card">
          <h3>{t("camp.contacts")} {b.me.contacts ? <span className="tag ok">{txt(b.me.contacts)}</span> : null}</h3>
          <p className="hint">{t("camp.contactsHow")}</p>
          <div className="admin-actions">
            <label className="btn sm camp-file">{up ? t("camp.loading") : t("camp.contactsUp")}
              <input type="file" accept=".csv,.zip" onChange={send} disabled={up} /></label>
            {b.me.contacts ? <button type="button" className="btn ghost sm danger" onClick={async () => {
              if (!window.confirm(t("camp.contactsAsk"))) return;
              await delJSON("/api/campaign/contacts"); load();
            }}>{t("camp.contactsDel")}</button> : null}
          </div>
        </div>) : null}
      <div className="card camp-card">
        <h3>{t("camp.tab.people")}</h3>
        <ul className="pipe-notes camp-list">
          {((d && d.people) || []).map((x) => (
            <li key={x.id}><b>{x.url ? <a href={x.url} target="_blank" rel="noreferrer">{txt(x.name)}</a> : txt(x.name)}</b>{" "}
              <small className="muted">{txt(x.role)} · {txt(x.company_name)}</small>{" "}
              <span className="tag muted">{t("camp.p." + x.slot)}</span>
              <div className="hint">{t("camp.proof")} {txt(x.how)}, {day(x.proven)}</div></li>))}
          {d && !(d.people || []).length ? <li className="muted">{t("camp.noPeople")}</li> : null}
        </ul>
      </div>
    </>
  );
}

/* ---- texts to approve ---- */
const TEXT_STATES = ["draft", "approved", "sent", "back", "unknown", "refused", "cancelled"];
export function Texts({ t, b, d, act, busy, may, state, setState }) {
  const ms = (d && d.messages) || [];
  const first = ms.filter((m) => m.step === 0);
  const camp = b.campaigns.find((c) => c.state === "running") || b.campaigns[0];
  return (
    <div className="card camp-card">
      <div className="chips">{TEXT_STATES.map((s) => (
        <button type="button" key={s} className={"chip" + (state === s ? " on" : "")} onClick={() => setState(s)}>{t("camp.m." + s)}</button>))}</div>
      {state === "draft" && camp ? <p className="hint">{t("camp.textsNote").replace("{n}", camp.approve_first)}</p> : null}
      {state === "draft" && may("campaign.start") && first.length > 1 ? (
        <button type="button" className="btn ghost sm" disabled={busy === "many"}
                onClick={() => window.confirm(t("camp.manyAsk").replace("{n}", first.length)) && act("many", "/messages/approve", { ids: first.map((m) => m.id) }, t("camp.manyOk"))}>
          {t("camp.many").replace("{n}", first.length)}</button>) : null}
      {!d ? <span className="spinner" /> : null}
      {(state === "draft" ? first : ms).map((m) => <Letter key={m.id} {...{ t, m, act, busy, may }} more={ms.filter((x) => x.company === m.company && x.person === m.person && x.step > m.step)} />)}
      {d && !ms.length ? <p className="muted">{t("camp.noTexts")}</p> : null}
    </div>
  );
}

function Letter({ t, m, more, act, busy, may }) {
  const [edit, setEdit] = useState(null);
  const v = edit || m;
  return (
    <article className="camp-letter">
      <div className="camp-to"><b>{txt(m.person_name) || txt(m.company_name)}</b> <small className="muted">{[m.person_role, m.person_name ? m.company_name : "", m.country].filter(Boolean).map(txt).join(" · ")}</small>
        <small className="muted camp-addr">{txt(m.rcpt)}{m.due && m.state === "approved" ? " · " + clock(m.due) : ""}{m.sent ? " · " + clock(m.sent) : ""}</small></div>
      {edit ? (
        <>
          <input className="input" value={v.subject} aria-label={t("camp.subject")} onChange={(e) => setEdit({ ...v, subject: e.target.value })} />
          <textarea className="input" rows={14} value={v.body} aria-label={t("camp.text")} onChange={(e) => setEdit({ ...v, body: e.target.value })} />
        </>
      ) : <><p className="camp-subj">{txt(m.subject)}</p><pre className="camp-body">{txt(m.body)}</pre></>}
      {m.why ? <p className="hint camp-warn">{txt(m.why)}</p> : null}
      {more.length ? <details className="camp-more"><summary>{t("camp.followups").replace("{n}", more.length)}</summary>
        {more.map((x) => <pre className="camp-body" key={x.id}>{txt(x.body)}</pre>)}</details> : null}
      {m.state === "draft" && may("campaign.start") ? (
        <div className="admin-actions">
          <button type="button" className="btn sm" disabled={busy === m.id}
                  onClick={async () => { if (await act(m.id, "/messages/" + m.id, { action: "approve", subject: edit ? v.subject : "", body: edit ? v.body : "" }, t("camp.approvedOk"))) setEdit(null); }}>{t("camp.approve")}</button>
          <button type="button" className="btn ghost sm" onClick={() => setEdit(edit ? null : { ...m })}>{edit ? t("camp.undo") : t("camp.edit")}</button>
          <button type="button" className="btn ghost sm danger" disabled={busy === m.id} onClick={() => act(m.id, "/messages/" + m.id, { action: "drop" })}>{t("camp.drop")}</button>
        </div>) : null}
    </article>
  );
}

/* ---- LinkedIn: one click opens the profile with the text copied. The person presses Send. ---- */
export function Desk({ t, d, act, busy, may }) {
  const [copied, setCopied] = useState("");
  if (!d) return <span className="spinner" />;
  async function open(m) {
    try { await navigator.clipboard.writeText(m.body); setCopied(m.id); } catch { setCopied(""); }
    if (/^https:\/\/([a-z]+\.)?(linkedin|xing)\.com\//.test(txt(m.url))) window.open(m.url, "_blank", "noopener");
  }
  return (
    <div className="card camp-card">
      <h3>{t("camp.deskH").replace("{n}", txt(d.done)).replace("{of}", txt(d.of))}</h3>
      <p className="hint">{t("camp.deskNote")}</p>
      {(d.messages || []).map((m) => (
        <article className="camp-letter" key={m.id}>
          <div className="camp-to"><b>{txt(m.person_name)}</b> <small className="muted">{[m.person_role, m.company_name].filter(Boolean).map(txt).join(" · ")}</small>{" "}
            {m.template === "friend" ? <span className="tag ok">{t("camp.friend")}</span> : null}</div>
          <pre className="camp-body">{txt(m.body)}</pre>
          {may("campaign.work") ? (
            <div className="admin-actions">
              <button type="button" className="btn sm" onClick={() => open(m)}>{copied === m.id ? t("camp.copied") : t("camp.open")}</button>
              <button type="button" className="btn ghost sm" disabled={busy === m.id} onClick={() => act(m.id, "/linkedin/" + m.id, { action: "sent" })}>{t("camp.iSent")}</button>
              <button type="button" className="btn ghost sm" disabled={busy === m.id} onClick={() => act(m.id, "/linkedin/" + m.id, { action: "skip" })}>{t("camp.skip")}</button>
            </div>) : null}
        </article>))}
      {!(d.messages || []).length ? <p className="muted">{t("camp.nothing")}</p> : null}
    </div>
  );
}

/* ---- answers ---- */
export function Replies({ t, d, act, busy, may }) {
  if (!d) return <span className="spinner" />;
  const go = (r, action) => act(r.id, "/replies/" + encodeURIComponent(r.id), { action });
  return (
    <div className="card camp-card">
      <p className="hint">{t("camp.repliesNote")}</p>
      {(d.replies || []).map((r) => (
        <article className={"camp-letter" + (r.state === "done" ? " old" : "")} key={r.id}>
          <div className="camp-to"><b>{txt(r.company_name)}</b> <small className="muted">{txt(r.sender)} · {clock(r.ts)}</small>{" "}
            <span className={"tag " + (r.kind === "yes" ? "ok" : ["no", "never", "angry"].includes(r.kind) ? "warn" : "muted")}>{t("camp.k." + r.kind)}</span></div>
          <pre className="camp-body">{txt(r.body)}</pre>
          {r.draft && r.state === "open" ? <details className="camp-more"><summary>{t("camp.draft")}</summary><pre className="camp-body">{txt(r.draft)}</pre></details> : null}
          <div className="admin-actions">
            <a className="btn sm" href={txt(r.link)} target="_blank" rel="noreferrer">{t("camp.answer")}</a>
            {may("campaign.work") && r.state === "open" ? (
              <>
                <button type="button" className="btn ghost sm" disabled={busy === r.id} onClick={() => go(r, "meeting")}>{t("camp.aMeet")}</button>
                <button type="button" className="btn ghost sm" disabled={busy === r.id} onClick={() => go(r, "later")}>{t("camp.later")}</button>
                <button type="button" className="btn ghost sm" disabled={busy === r.id} onClick={() => go(r, "done")}>{t("camp.done")}</button>
                <button type="button" className="btn ghost sm danger" disabled={busy === r.id} onClick={() => go(r, "no")}>{t("camp.isNo")}</button>
              </>) : null}
          </div>
        </article>))}
      {!(d.replies || []).length ? <p className="muted">{t("camp.noReplies")}</p> : null}
    </div>
  );
}

/* ---- my mailbox, limits, countries, never again ---- */
export function Rules({ t, b, d, act, busy, may }) {
  const [name, setName] = useState(txt(b.me.name));
  const [addr, setAddr] = useState(txt(b.settings.address));
  const [who, setWho] = useState("");
  const [cc, setCc] = useState({ code: "", door: "open", note: "" });
  if (!d) return <span className="spinner" />;
  const boss = may("campaign.rules");
  const set = (key, value) => act(key, "/rules", { key, value }, t("camp.saved"));
  return (
    <>
      <div className="card camp-card">
        <h3>{t("camp.box")} {b.me.ok ? <span className="tag ok">{t("camp.on")}</span> : <span className="tag muted">{t("camp.off")}</span>}</h3>
        <p className="hint">{t("camp.boxNote").replace("{me}", txt(b.me.email))}</p>
        {b.me.ok && b.me.why ? <p className="hint camp-warn">{txt(b.me.why)}</p> : null}
        <div className="assess-row">
          <div className="fld"><div className="label">{t("camp.myName")}</div>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} aria-label={t("camp.myName")} /></div>
          <button type="button" className="btn sm" disabled={busy === "me"} onClick={() => act("me", "/me", { ok: !b.me.ok, name }, t("camp.saved"))}>
            {b.me.ok ? t("camp.boxOff") : t("camp.boxOn")}</button>
        </div>
        <ul className="pipe-notes">{(d.senders || []).map((s) => (
          <li key={s.email}><b>{txt(s.email)}</b> <span className={"tag " + (s.paused ? "warn" : s.ok ? "ok" : "muted")}>{s.paused ? t("camp.paused") : s.ok ? t("camp.on") : t("camp.off")}</span>{" "}
            <small className="muted">{t("camp.health").replace("{today}", txt(s.today)).replace("{sent}", txt(s.health.sent)).replace("{back}", txt(s.health.back))}</small>
            {s.paused ? <div className="hint camp-warn">{txt(s.paused)} {boss ? <button type="button" className="btn ghost sm" onClick={() => act("res", "/rules/resume", { who: s.email })}>{t("camp.resume")}</button> : null}</div> : null}</li>))}</ul>
      </div>

      <div className="card camp-card">
        <h3>{t("camp.limits")}</h3>
        <div className="assess-row">
          <div className="fld"><div className="label">{t("camp.address")}</div>
            <input className="input" value={addr} disabled={!boss} onChange={(e) => setAddr(e.target.value)} placeholder={t("camp.addressHint")} aria-label={t("camp.address")} /></div>
          <button type="button" className="btn sm" disabled={!boss || busy === "address"} onClick={() => set("address", addr)}>{t("camp.save")}</button>
        </div>
        <div className="camp-limits">
          {["day_usd", "day_searches", "demo_places", "linkedin_day"].map((k) => <Limit key={k} {...{ k, t, set, boss, busy }} value={d.settings[k]} />)}
        </div>
        <div className="admin-actions">
          <button type="button" className={"btn sm" + (d.settings.on ? " ghost danger" : "")} disabled={!boss || busy === "on"} onClick={() => set("on", !d.settings.on)}>{d.settings.on ? t("camp.stopAll") : t("camp.goAll")}</button>
          {may("campaign.start") ? <button type="button" className="btn ghost sm" disabled={busy === "try"} onClick={async () => {
            const r = await act("try", "/test-search");
            if (r) window.alert(r.ok ? t("camp.tryOk") : t("camp.tryBad") + " " + txt(r.why));
          }}>{t("camp.try")}</button> : null}
        </div>
      </div>

      <div className="card camp-card">
        <h3>{t("camp.never")}</h3>
        <p className="hint">{t("camp.neverNote").replace("{n}", txt(d.stopped)).replace("{y}", txt(d.yes))} <a href={txt(d.optin_page)} target="_blank" rel="noreferrer">{txt(d.optin_page)}</a></p>
        {may("campaign.work") ? <div className="assess-row">
          <div className="fld"><input className="input" value={who} onChange={(e) => setWho(e.target.value)} placeholder={t("camp.neverHint")} aria-label={t("camp.never")} /></div>
          <button type="button" className="btn sm" disabled={!who.trim() || busy === "stop"} onClick={async () => { if (await act("stop", "/rules/stop", { who }, t("camp.saved"))) setWho(""); }}>{t("camp.add")}</button>
        </div> : null}
      </div>

      <div className="card camp-card">
        <h3>{t("camp.countries")}</h3>
        <p className="hint">{t("camp.countriesNote")}</p>
        {boss ? <div className="assess-row camp-cc">
          <select className="input" value={cc.code} aria-label={t("camp.addCountry")} onChange={(e) => setCc({ ...cc, code: e.target.value })}>
            <option value="">{t("camp.addCountry")}</option>{d.countries.map((c) => <option key={c.code} value={c.code}>{txt(c.name)}</option>)}</select>
          <select className="input" value={cc.door} aria-label={t("camp.way")} onChange={(e) => setCc({ ...cc, door: e.target.value })}>
            {d.doors.map((x) => <option key={x} value={x}>{t("camp.d." + x)}</option>)}</select>
          <input className="input" value={cc.note} placeholder={t("camp.whoChecked")} aria-label={t("camp.whoChecked")} onChange={(e) => setCc({ ...cc, note: e.target.value })} />
          <button type="button" className="btn sm" disabled={!cc.code || !cc.note.trim() || busy === "cc"} onClick={() => act("cc", "/rules/country", cc, t("camp.saved"))}>{t("camp.save")}</button>
        </div> : null}
        {d.doors.map((x) => (
          <div key={x} className="camp-door"><b>{t("camp.d." + x)}</b>
            <span>{d.countries.filter((c) => c.door === x).map((c) => <span key={c.code} title={[c.by, c.note, day(c.ts)].filter(Boolean).join(", ")}>{txt(c.name)}{c.by ? " ✓" : ""}</span>)}</span></div>))}
      </div>
    </>
  );
}

function Limit({ k, value, t, set, boss, busy }) {
  const [v, setV] = useState(txt(value));
  return (
    <div className="fld"><div className="label">{t("camp.l." + k)}</div>
      <input className="input" type="number" step={k === "day_usd" ? "0.1" : "1"} value={v} disabled={!boss || busy === k} aria-label={t("camp.l." + k)}
             onChange={(e) => setV(e.target.value)} onBlur={() => v !== txt(value) && set(k, Number(v))} /></div>
  );
}

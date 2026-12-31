import { useState } from "react";
import Baits from "../components/Baits.jsx";
import { useT } from "../i18n";

/* Did a machine attack us? The person gives a log of the own web server or firewall, the server reads it and forgets it.
   Backend: POST /api/attack-check (attackcheck.py). Nobody can see an attack on somebody else from outside: this is the way that can. */
const txt = (v) => (v === null || v === undefined ? "" : typeof v === "string" ? v : String(v));
const list = (v) => (Array.isArray(v) ? v : []);
const SIGNS = ["names", "keys", "variety", "ladder", "mask", "guess"];
const VERDICTS = ["agent", "attack", "scan", "clean", "unread", "sensor"];
const MOST = 20 * 1024 * 1024;

export function Result({ d }) {
  const [, , t] = useT();
  const v = VERDICTS.includes(d.verdict) ? d.verdict : "unread";
  return (
    <>
      <section className={"panel atk-v " + v}>
        <h2>{t("atk.v." + v)}</h2>
        <p>{t("atk.d." + v)}</p>
        {v !== "unread" ? <p className="muted">{txt(d.lines)} {t("atk.lines")} · {txt(d.from)} → {txt(d.to)} UTC</p> : null}
      </section>
      {v === "sensor" ? (
        <section className="panel"><h2>{t("atk.kinds")}</h2>
          {list(d.kinds).map((k) => (
            <div className="atk-s" key={k.name}>
              <b>{txt(k.name)} {k.bad ? <span className="tag warn">{t("atk.today")}</span> : null}</b>
              <span className="muted">{txt(k.count)} · {txt(k.servers)} {t("atk.servers")} {txt(k.sev)}</span>
              <code>{list(k.hosts).map(txt).join("   ")}</code>
            </div>))}
        </section>) : null}
      {list(d.answered).length ? <section className="panel atk-v attack"><h2>{t("atk.leak")}</h2><p>{t("atk.leakD")}</p><p><code>{list(d.answered).map(txt).join("   ")}</code></p></section> : null}
      {list(d.signs).length ? (
        <section className="panel">
          <h2>{t("atk.signs")}</h2>
          {list(d.signs).filter((s) => SIGNS.includes(s.key)).map((s) => (
            <div className="atk-s" key={s.key}>
              <b>{t("atk.s." + s.key)}</b>
              <span className="muted">{txt(s.count)} · {txt(s.senders)} {t("atk.senders")} · {txt(s.first)}</span>
              <code>{list(s.sample).map(txt).join("   ")}</code>
            </div>))}
          <h3>{t("atk.who")}</h3>
          <ul className="conn-list">{list(d.senders).map((x) => <li key={x.address}><span><b>{txt(x.address)}</b> <small className="muted">{txt(x.requests)} {t("atk.req")} · {txt(x.first)} → {txt(x.last)}</small></span></li>)}</ul>
          <p className="hint">{t("atk.whoNote")}</p>
        </section>) : null}
    </>
  );
}

export default function AttackCheck({ first = null, bait = undefined }) {
  const [, , t] = useT();
  const [d, setD] = useState(first);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function read(e) {
    const f = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!f) return;
    setErr(""); setD(null);
    if (f.size > MOST) { setErr(t("atk.big")); return; }
    setBusy(true);
    try {
      const r = await fetch("/api/attack-check", { method: "POST", credentials: "include", headers: { "Content-Type": "application/octet-stream" }, body: f });
      const j = await r.json().catch(() => ({}));
      if (r.ok && j.verdict) setD(j); else setErr(txt(typeof j.detail === "string" ? j.detail : "") || t("atk.fail"));
    } catch { setErr(t("atk.fail")); }
    setBusy(false);
  }
  return (
    <div className="page atk">
      <h1>{t("atk.h")}</h1>
      <p className="sub">{t("atk.sub")}</p>
      <section className="panel">
        <label className={"btn" + (busy ? " busy" : "")}>{busy ? t("atk.busy") : t("atk.pick")}
          <input type="file" hidden disabled={busy} accept=".log,.txt,.json,.jsonl,.gz,.csv" onChange={read} /></label>
        <p className="hint">{t("atk.what")}</p>
        <p className="hint">{t("atk.keep")}</p>
        {err ? <div className="err">{err}</div> : null}
      </section>
      {d ? <Result d={d} /> : null}
      <section className="panel">
        <h2>{t("atk.more")}</h2>
        <p><b>{t("atk.m1")}</b> {t("atk.m1d")}</p>
        <p><b>{t("atk.m2")}</b> {t("atk.m2d")} <a href="https://www.shadowserver.org/what-we-do/network-reporting/get-reports/" target="_blank" rel="noreferrer">shadowserver.org</a></p>
      </section>
      {bait === undefined ? <Baits /> : bait}
    </div>
  );
}

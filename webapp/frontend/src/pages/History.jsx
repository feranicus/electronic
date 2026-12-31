import { useEffect, useState } from "react";
import { getHistory } from "../api.js";
import { useT } from "../i18n";
import DeckList from "../components/DeckList.jsx";
import Connect from "../components/Connect.jsx";

export default function History() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [, , t] = useT();

  useEffect(() => {
    getHistory()
      .then((d) => setRows(Array.isArray(d) ? d : []))
      .catch(() => setErr(t("hist.err")));
    // deps stay EMPTY on purpose: adding `t` would re-fire the fetch on every language switch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <>
      <h1 className="page-h">{t("hist.h1")}</h1>
      <p className="page-sub">{t("hist.sub")}</p>

      {err && <div className="err">{typeof err === "string" ? err : JSON.stringify(err)}</div>}
      {rows === null && !err && (
        <div className="status-row"><span className="spinner" /> {t("hist.loading")}</div>
      )}
      {rows !== null && rows.length === 0 && (
        <div className="panel muted">{t("hist.empty")}</div>
      )}
      {rows && rows.map((r) => (
        <div className="hrow" key={r.job_id}>
          <div>
            <div className="co">{r.company}</div>
            <div className="dt">{typeof r.date === "number" ? new Date(r.date * 1000).toLocaleString() : r.date}
              {["waiting", "running", "failed", "stopped"].includes(r.deep) && <a className={"tag v2 " + r.deep} href={"/app?job=" + r.job_id}>{t("hist.deep." + r.deep)}</a>}</div>
          </div>
          <details className="hist-files"><summary>{t("hist.files")} ({(r.decks || []).length})</summary><DeckList decks={r.decks} /></details>
        </div>
      ))}
      <Connect />
    </>
  );
}

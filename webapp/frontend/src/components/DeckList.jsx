import { useT } from "../i18n";

/* The files of a run, with a name a person understands. The file name stays small beneath it.
   Version 2 (the deep pass) stands on top; version 1 folds away as soon as there is a better one. */
const KINDS = [["findings", /_Herkos_Findings(_\w\w)?\.pptx$/i], ["cbiq", /_C-BIQ(_\w\w)?\.pptx$/i], ["geopol", /_GEOPOL(_\w\w)?\.pptx$/i], ["geoweb", /_GEOPOL_Animated(_\w\w)?\.html$/i],
  ["quantum", /_Quantum_Readiness(_\w\w)?\.pptx$/i], ["deltas", /_DELTAS(_\w\w)?\.pptx$/i], ["csv", /_Herkos_Findings\.csv$/i], ["json", /_Herkos_Findings\.json$/i],
  ["qcsv", /_Quantum_Findings\.csv$/i], ["cbom", /_Quantum_CBOM\.json$/i], ["foot", /_Digital_Footprint\.html$/i], ["mail", /_Mail_Reputation\.html$/i], ["log", /_Run_Log_\w+\.txt$/i]];
export const kindOf = (name) => { const i = KINDS.findIndex(([, rx]) => rx.test(name)); return i < 0 ? ["", 99] : [KINDS[i][0], i]; };
const plain = (n) => n.replace(/^v2_/, "").replace(/\.\w+$/, "").replace(/^[^_]*_/, "").replace(/_/g, " ");

function Cards({ decks, t }) {
  const rows = decks.map((d) => { const name = String(d.name || ""); return { ...d, name, k: kindOf(name) }; }).sort((a, b) => a.k[1] - b.k[1] || a.name.localeCompare(b.name));
  return (
    <div className="decks">{rows.map((d) => {
      const type = (d.name.split(".").pop() || "file").toUpperCase(), web = type === "HTML";
      return (
        <a key={d.name} className="deck" href={d.url} title={d.name} target={web ? "_blank" : undefined} rel={web ? "noreferrer" : undefined} download={web ? undefined : true}>
          <div className={"doc d-" + type.toLowerCase()}>{type}</div>
          <div className="deck-t"><div className="fn">{d.k[0] ? t("file." + d.k[0]) : plain(d.name)}</div><div className="deck-f">{d.name.replace(/^v2_/, "")}</div></div>
        </a>);
    })}</div>);
}

export default function DeckList({ decks }) {
  const [, , t] = useT();
  const all = Array.isArray(decks) ? decks : [];
  const two = all.filter((d) => /^v2_/.test(String(d.name))), one = all.filter((d) => !/^v2_/.test(String(d.name)));
  if (!two.length) return <Cards decks={one} t={t} />;
  return (
    <>
      <h3 className="deck-h">{t("file.v2")}</h3>
      <Cards decks={two} t={t} />
      {one.length > 0 && <details className="deck-old"><summary>{t("file.v1")} ({one.length})</summary><Cards decks={one} t={t} /></details>}
    </>
  );
}

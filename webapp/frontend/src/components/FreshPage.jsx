import { useEffect, useState } from "react";
import { useT } from "../i18n";

/* A tab that was open during a release keeps the old page. On 30 Dec 2026 that hid the whole deep pass from the person
   who had started it. So the page asks which build is live, and says so when it is not this one. */
export const buildOf = (html) => (/\/assets\/index-[\w-]+\.js/.exec(String(html || "")) || [""])[0];

export default function FreshPage({ old = false }) {
  const [, , t] = useT();
  const [stale, setStale] = useState(old);
  useEffect(() => {
    const mine = buildOf(document.documentElement.innerHTML);
    if (!mine) return undefined;                          // not a built page (dev)
    const look = async () => {
      if (document.visibilityState === "hidden") return;
      try {
        const r = await fetch("/app", { cache: "no-store" });
        const live = r.ok ? buildOf(await r.text()) : "";
        if (live && live !== mine) setStale(true);
      } catch { /* no network: nothing to say */ }
    };
    look();
    const id = setInterval(look, 120000);
    document.addEventListener("visibilitychange", look);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", look); };
  }, []);
  if (!stale) return null;
  const go = () => {
    try { const j = sessionStorage.getItem("cg_last"); if (j) localStorage.setItem("cg_job", j); } catch { /* private mode */ }
    window.location.reload();                             // the run that is on the page comes back
  };
  return <div className="fresh" role="status"><span>{t("fresh.text")}</span><button className="btn btn-sm" type="button" onClick={go}>{t("fresh.go")}</button></div>;
}

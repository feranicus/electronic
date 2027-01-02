import { NavLink, useNavigate } from "react-router-dom";
import { authLogout } from "../api.js";
import { useT } from "../i18n";

// Desktop: a left sidebar. Phone: the SAME DOM becomes a compact top bar + a bottom tab bar —
// driven entirely by CSS (see .topbar / .side in styles.css). One component, one set of routes:
// a second "mobile version" would drift the moment anyone adds a page.
//
// The second element is an i18n KEY, not a label: this array is module-scope so it cannot call the
// hook. Resolved with t() at render time. These labels are LENGTH-CONSTRAINED — the same four sit
// in the narrow desktop rail and in the phone bottom bar; see the note on side.* in locales/en.js.
const items = [
  ["/app", "side.assess", true, (
    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></svg>
  )],
  ["/app/compliance", "side.compliance", false, (
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z" /><path d="M9 12l2 2 4-4" /></svg>
  )],
  ["/app/attack", "side.attack", false, (
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4a5 5 0 0 0-5 5v4l-2 3h14l-2-3V9a5 5 0 0 0-5-5z" /><path d="M10 19a2 2 0 0 0 4 0" /></svg>
  )],
  ["/app/mail", "side.mail", false, (
    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3.5 7l8.5 6 8.5-6" /></svg>
  )],
  ["/app/assistant", "side.assistant", false, (
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a8 8 0 1 1-3.2-6.4" /><path d="M12 8v4l3 2" /></svg>
  )],
  ["/app/brand", "side.brand", false, (
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z" /><path d="M4 7l2-3h12l2 3" /><path d="M9 12h6" /></svg>
  )],
  ["/app/history", "side.history", false, (
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 4v4h4" /><path d="M12 8v4l3 2" /></svg>
  )],
];

// The administration entry. NOT in `items` above, because that array is rendered unconditionally
// and this one is not: it appears only when /api/me says is_admin. That is convenience only — every
// /api/admin/* route refuses a non-administrator server-side, so rendering this link for the wrong
// person would grant nothing.
const ADMIN_ITEM = ["/app/admin", "side.admin", (
  <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="3.2" /><path d="M5 20c0-3.6 3.1-5.6 7-5.6s7 2 7 5.6" /></svg>
)];

// Same reasoning, different question: this one appears when /api/me says the person holds
// `pipeline.view`. A VERB, never a domain or a title - the server asks the same thing of every
// /api/pipeline route, so showing the link to the wrong person would grant them a 403.
const PIPE_ITEM = ["/app/pipeline", "side.pipeline", (
  <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="5" height="16" rx="1" /><rect x="10" y="4" width="5" height="11" rx="1" /><rect x="17" y="4" width="4" height="7" rx="1" /></svg>
)];

// The sales campaign, below Admin. Every colleague at S4biz holds `campaign.view`; nobody else does.
const CAMP_ITEM = ["/app/campaign", "side.campaign", (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11v3a1 1 0 0 0 1 1h3l7 4V6L7 10H4a1 1 0 0 0-1 1z" /><path d="M17.5 9.5a4 4 0 0 1 0 6" /><path d="M8 15l1 5h2.5" /></svg>
)];

// Below the sales campaign, for the same house: the big incidents with a report and a post, and the look inside a cloud account.
const HOUSE_ITEMS = [["/app/alerts", "side.alerts", (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l9.5 17h-19z" /><path d="M12 10v4.5" /><path d="M12 17.4v.2" /></svg>
)], ["/app/inside", "side.inside", (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 18a4 4 0 0 1-.6-7.9A5.5 5.5 0 0 1 17 8.6 4.7 4.7 0 0 1 17.5 18z" /><path d="M10 13.5l1.6 1.6 3-3.2" /></svg>
)]];

export default function Sidebar({ email, isAdmin = false, perms = [] }) {
  const nav = useNavigate();
  const [, , t] = useT();
  async function logout() {
    try { await authLogout(); } catch { /* ignore */ }
    nav("/login");
  }
  return (
    <>
      {/* phone-only: brand + logout, so the bottom bar can be pure navigation */}
      <header className="topbar">
        <div className="brand"><span className="chev">❯</span> herkos</div>
        <button className="btn ghost sm" onClick={logout} aria-label={t("side.logout")}>{t("side.logout")}</button>
      </header>

      <aside className="side">
        <div className="brand"><span className="chev">❯</span> herkos</div>
        <nav className="nav">
          {items.map(([to, label, end, icon]) => (
            <NavLink key={to} to={to} end={!!end}>
              <span className="nav-ico">{icon}</span>
              <span className="nav-label">{t(label)}</span>
            </NavLink>
          ))}
          {(perms || []).includes("pipeline.view") ? (
            <NavLink key={PIPE_ITEM[0]} to={PIPE_ITEM[0]}>
              <span className="nav-ico">{PIPE_ITEM[2]}</span>
              <span className="nav-label">{t(PIPE_ITEM[1])}</span>
            </NavLink>
          ) : null}
          {isAdmin ? (
            <NavLink key={ADMIN_ITEM[0]} to={ADMIN_ITEM[0]}>
              <span className="nav-ico">{ADMIN_ITEM[2]}</span>
              <span className="nav-label">{t(ADMIN_ITEM[1])}</span>
            </NavLink>
          ) : null}
          {(perms || []).includes("campaign.view") ? (
            <NavLink key={CAMP_ITEM[0]} to={CAMP_ITEM[0]}>
              <span className="nav-ico">{CAMP_ITEM[2]}</span>
              <span className="nav-label">{t(CAMP_ITEM[1])}</span>
            </NavLink>
          ) : null}
          {(perms || []).includes("campaign.view") ? HOUSE_ITEMS.map(([to, label, icon]) => (
            <NavLink key={to} to={to}>
              <span className="nav-ico">{icon}</span>
              <span className="nav-label">{t(label)}</span>
            </NavLink>
          )) : null}
        </nav>
        <div className="who">
          {t("side.signedIn")}
          <b>{email || "…"}</b>
          <button className="btn ghost sm logout" onClick={logout}>{t("side.logout")}</button>
          <div className="side-legal">
            <a href="/impressum">{t("side.impressum")}</a><span>&middot;</span>
            <a href="/privacy">{t("side.privacy")}</a><span>&middot;</span>
            <a href="/contact">{t("side.contact")}</a>
          </div>
          <div className="side-legal">
            <NavLink to="/app/password">{t("side.password")}</NavLink>
          </div>
        </div>
      </aside>
    </>
  );
}

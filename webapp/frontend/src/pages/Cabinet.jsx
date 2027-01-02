import { useCallback, useEffect, useState } from "react";
import { Routes, Route, useNavigate } from "react-router-dom";
import Sidebar from "../components/Sidebar.jsx";
import FreshPage from "../components/FreshPage.jsx";
import NewAssessment from "./NewAssessment.jsx";
import Compliance from "./Compliance.jsx";
import AttackCheck from "./AttackCheck.jsx";
import Assistant from "./Assistant.jsx";
import History from "./History.jsx";
import Admin from "./Admin.jsx";
import Pipeline from "./Pipeline.jsx";
import Campaign from "./Campaign.jsx";
import Alerts from "./Alerts.jsx";
import Inside from "./Inside.jsx";
import Mail from "./Mail.jsx";
import WhiteLabel from "./WhiteLabel.jsx";
import ChangePassword from "./ChangePassword.jsx";
import { getMe } from "../api.js";
import { useT } from "../i18n";

export default function Cabinet() {
  const nav = useNavigate();
  const [, , t] = useT();
  const [me, setMe] = useState(null);
  const [checked, setChecked] = useState(false);

  // getMe is getJSON-backed: it returns the PARSED BODY { email, is_admin, must_change }, not
  // { ok, data }. Destructuring {ok, data} here would silently yield undefined for both and every
  // guard below would fail closed — the defect api_contract.mjs exists to catch.
  // ONLY A 401 MEANS "SIGNED OUT" (18 Dec 2026). Every other failure - a 502 from the proxy while
  // the new container starts, a dropped connection, a half-loaded response - used to send the
  // person to /login too, which is why every ship looked like it logged everybody out. Their cookie
  // was still valid; the server was simply restarting. Now anything but a 401 is retried quietly
  // (2s, 4s, 8s ... capped at 15s, for up to ~2 minutes) behind the spinner.
  const [retrying, setRetrying] = useState(false);
  const refresh = useCallback(function attempt(tries = 0) {
    if (!Number.isInteger(tries)) tries = 0;   // onDone={refresh} may be called with anything
    return getMe()
      .then((d) => { setMe(d); setChecked(true); setRetrying(false); return d; })
      .catch((e) => {
        if ((e && e.status === 401) || tries >= 10) { nav("/login"); return null; }
        setRetrying(true);
        return new Promise((res) => setTimeout(res, Math.min(15000, 2000 * 2 ** tries)))
          .then(() => attempt(tries + 1));
      });
  }, [nav]);

  useEffect(() => { refresh(); }, [refresh]);

  if (!checked) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
        <span className="spinner" style={{ width: 34, height: 34, borderWidth: 4 }} />
        {retrying ? <p className="hint" style={{ marginTop: 14 }}>{t("cab.reconnecting")}</p> : null}
      </div>
    );
  }

  // A password issued by an administrator is temporary. Until it is replaced the cabinet is not
  // rendered at all — but the real refusal is server-side (_require_ready returns 403
  // password_change_required), so a client that skipped this screen would still get nowhere.
  if (me && me.must_change) {
    return (
      <div className="cab">
        <Sidebar email={me.email} isAdmin={false} />
        <main className="main">
          <ChangePassword forced minLen={me.min_password_len} onDone={refresh} />
        </main>
      </div>
    );
  }

  return (
    <div className="cab">
      <Sidebar email={me?.email} isAdmin={!!(me && me.is_admin)} perms={(me && me.perms) || []} />
      <main className="main">
        <FreshPage />
        <Routes>
          <Route path="/" element={<NewAssessment />} />
          <Route path="compliance" element={<Compliance />} />
          <Route path="attack" element={<AttackCheck />} />
          <Route path="mail" element={<Mail />} />
          <Route path="assistant" element={<Assistant />} />
          <Route path="history" element={<History />} />
          <Route path="brand" element={<WhiteLabel />} />
          <Route path="password" element={<ChangePassword minLen={me && me.min_password_len} onDone={refresh} />} />
          {/* Rendered only for an administrator. This is convenience, not security: /api/admin/*
              refuses anyone not on colt_auth.ADMIN_EMAILS regardless of what the SPA renders. */}
          {/* THE ROUTE IS GATED BY THE VERB, not by a domain or a title. "just for users that are
              part of S4biz" is a PERMISSION - pipeline.view, held today by admin, s4biz_power,
              reseller_admin and sales_rep - so letting a partner's sales person in later is a role
              change rather than a code change. Hiding the route is presentation; /api/pipeline
              refuses on its own. */}
          {me && (me.perms || []).includes("pipeline.view")
            ? <Route path="pipeline" element={<Pipeline />} /> : null}
          {me && (me.perms || []).includes("campaign.view")
            ? <Route path="campaign" element={<Campaign perms={me.perms || []} />} /> : null}
          {me && (me.perms || []).includes("campaign.view")
            ? <Route path="alerts" element={<Alerts perms={me.perms || []} />} /> : null}
          {me && (me.perms || []).includes("campaign.view")
            ? <Route path="inside" element={<Inside isAdmin={!!me.is_admin} />} /> : null}
          {me && me.is_admin ? <Route path="admin" element={<Admin />} /> : null}
        </Routes>
      </main>
    </div>
  );
}

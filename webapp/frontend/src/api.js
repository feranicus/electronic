// All requests carry the session cookie.
const opts = (method, body) => ({
  method,
  credentials: "include",
  headers: { "Content-Type": "application/json" },
  ...(body ? { body: JSON.stringify(body) } : {}),
});

export async function getJSON(path) {
  const r = await fetch(path, { credentials: "include" });
  if (r.status === 401) { const e = new Error("unauthorized"); e.status = 401; throw e; }
  return r.json();
}
export async function postJSON(path, body) {
  const r = await fetch(path, opts("POST", body));
  let data = {};
  try { data = await r.json(); } catch { /* empty body ok */ }
  return { ok: r.ok, status: r.status, data };
}
// DELIBERATELY THE SAME SHAPE AS postJSON: { ok, status, data }. A third return contract is a third
// thing to remember, and api_contract.mjs exists because this file already had two. The gate is
// taught to treat delJSON as postJSON-backed, so its callers are checked the same way.
export async function delJSON(path) {
  const r = await fetch(path, opts("DELETE"));
  let data = {};
  try { data = await r.json(); } catch { /* empty body ok */ }
  return { ok: r.ok, status: r.status, data };
}

// SAME CONTRACT AGAIN: { ok, status, data }. The pipeline board PATCHes a card's stage and has to
// be able to put it back when the server refuses, which needs the status and the detail - a helper
// that threw or returned a bare body could not support an optimistic move.
export async function patchJSON(path, body) {
  const r = await fetch(path, opts("PATCH", body));
  let data = {};
  try { data = await r.json(); } catch { /* empty body ok */ }
  return { ok: r.ok, status: r.status, data };
}

// A file. Same contract as postJSON: { ok, status, data }.
export async function postForm(path, fields) {
  const body = new FormData();
  for (const [k, v] of Object.entries(fields)) body.append(k, v);
  const r = await fetch(path, { method: "POST", credentials: "include", body });
  let data = {};
  try { data = await r.json(); } catch { /* empty body ok */ }
  return { ok: r.ok, status: r.status, data };
}

// ---- Auth ----
export const authBegin  = (email, password) => postJSON("/api/auth/begin",  { email, password });
export const authVerify = (email, code)     => postJSON("/api/auth/verify", { email, code });
export const authLogout = ()                => postJSON("/api/auth/logout", {});
// getJSON-backed: returns the PARSED BODY { email, is_admin, must_change }, not { ok, data }.
export const getMe      = ()                => getJSON("/api/me");
export const changePassword = (currentPassword, newPassword) =>
  postJSON("/api/auth/change-password", { current_password: currentPassword, new_password: newPassword });

// ---- Administration (server-side gated on colt_auth.ADMIN_EMAILS; the nav item is cosmetic) ----
// getJSON-backed: the parsed body { users, store_ok, min_password_len, shared_password_active }.
export const adminUsers = () => getJSON("/api/admin/users");
export const adminFleet = () => getJSON("/api/admin/fleet");
// Admin -> Kaneo. getJSON-backed: the parsed body { people, activity, totals, warning, floor }.
export const adminTasks = () => getJSON("/api/admin/tasks");
// postJSON-backed: { ok, status, data }. Adding a person authorises them on tasks.herkos.net.
export const adminTasksUpsert = (email, name = "", admin = false) =>
  postJSON("/api/admin/tasks", { email, name, admin });
export const adminTasksDisable = (email, disabled = true) =>
  postJSON("/api/admin/tasks/disable", { email, disabled });
// Admin -> CRM (warpdrive at crm.herkos.net). Same shapes as Admin -> Kaneo; @s4biz.io only.
export const adminCrm = () => getJSON("/api/admin/crm");
export const adminCrmUpsert = (email, name = "", admin = false) =>
  postJSON("/api/admin/crm", { email, name, admin });
export const adminCrmDisable = (email, disabled = true) =>
  postJSON("/api/admin/crm/disable", { email, disabled });
// postJSON-backed: { ok, status, data }. data.password is the plaintext, returned ONCE.
export const adminSetUser = (email, password, mustChange = true, note = "", role = "") =>
  postJSON("/api/admin/users", { email, password, must_change: mustChange, note, role });
export const adminDisable = (email, disabled = true) =>
  postJSON(`/api/admin/users/${encodeURIComponent(email)}/disable?disabled=${disabled ? "true" : "false"}`, {});
export const adminDeleteUser = (email) => delJSON(`/api/admin/users/${encodeURIComponent(email)}`);
// The empty string clears the role, which is how somebody goes back to the default. The server
// decides whether this actor may: the picker only OFFERS what /api/admin/users said is grantable.
// Whose mailbox the pipeline may read. An administrative act with a named actor, recorded
// server-side; the page never decides it locally.
export const adminSetMail = (email, enabled) =>
  postJSON(`/api/admin/users/${encodeURIComponent(email)}/mail`, { enabled });

export const adminSetRole = (email, role) =>
  postJSON(`/api/admin/users/${encodeURIComponent(email)}/role`, { role });

// ---- White Label (Proteus) ----
// getJSON-backed: the parsed body { active, brand?, max_logo_kb }.
export const getBrand = () => getJSON("/api/brand");
// NOT postJSON-backed: this is multipart/form-data, so it cannot go through the JSON helper — a
// browser must set the boundary itself, which means NEVER setting Content-Type by hand here.
// It returns the SAME { ok, status, data } shape as postJSON deliberately: a third return contract
// is a third thing to remember, and api_contract.mjs exists because this file already had two.
export async function setBrand({ template, logo, name = "", panel = true,
                                 brandLight = "", brandMid = "", brandDark = "" }) {
  const fd = new FormData();
  if (template) fd.append("template", template);
  if (logo) fd.append("logo", logo);
  fd.append("name", name);
  fd.append("panel", panel ? "1" : "0");
  // The partner's own corrections. Sent only when they set one, because an empty field means
  // "leave it to the reading" and not "make it blank".
  if (brandLight) fd.append("brand_light", brandLight);
  if (brandMid) fd.append("brand_mid", brandMid);
  if (brandDark) fd.append("brand_dark", brandDark);
  const r = await fetch("/api/brand", { method: "POST", credentials: "include", body: fd });
  let data = {};
  try { data = await r.json(); } catch { /* empty body ok */ }
  return { ok: r.ok, status: r.status, data };
}
export const deleteBrand = () => delJSON("/api/brand");
// The upload returns a JOB immediately and the work continues server-side; poll this for phases.
// getJSON-backed: the parsed body { pct, done, error, brand, warnings, lines, total }.
export const brandJob = (job, since = 0) =>
  getJSON(`/api/brand/job/${encodeURIComponent(job)}?since=${since}`);

// ---- Assessment ----
export const startAssess = (company, lang = "en", zoneSurvey = false, acquired = "", incident = false, country = "") =>
  postJSON("/api/assess", { company, lang, zone_survey: zoneSurvey, acquired, incident, country });
export const assessCost = (jobId) => getJSON(`/api/assess/${encodeURIComponent(jobId)}/cost`);
export const assessCostNew = (jobId, answers, deck = false) => postJSON(`/api/assess/${encodeURIComponent(jobId)}/cost`, { answers, deck });
export const assessWeekly = (jobId) => getJSON(`/api/assess/${encodeURIComponent(jobId)}/weekly`);
export const assessWeeklySet = (jobId, on) => postJSON(`/api/assess/${encodeURIComponent(jobId)}/weekly`, { on });
export const baits = () => getJSON("/api/bait");
export const baitNew = (kind, name) => postJSON("/api/bait", { kind, name });
export const baitDrop = (id) => delJSON(`/api/bait/${encodeURIComponent(id)}`);
export const assessDeep = (jobId) => getJSON(`/api/assess/${encodeURIComponent(jobId)}/deep`);
export const assessDeepStart = (jobId) => postJSON(`/api/assess/${encodeURIComponent(jobId)}/deep`, {});
export const assessDeepStop = (jobId) => postJSON(`/api/assess/${encodeURIComponent(jobId)}/deep/stop`, {});
export const assessEventsUrl = (jobId) => `/api/assess/${encodeURIComponent(jobId)}/events`;
// records that the Art.13 notice was shown+accepted (accountability, Art. 5(2))
export const assessStatus = (jobId) => getJSON(`/api/assess/${encodeURIComponent(jobId)}/status`);
export const ackPrivacy = () => postJSON("/api/privacy/ack", {});
// post-run clarification loop (jobhuntwow gap->answer model)
export const assessClarify = (jobId) => getJSON(`/api/assess/${encodeURIComponent(jobId)}/clarify`);
export const assessRefine = (jobId, answers, lang = "en") =>
  postJSON(`/api/assess/${encodeURIComponent(jobId)}/refine`, { answers, lang });
// Stop a run. ENGINE-AGNOSTIC like the status/events endpoints, so Compliance uses it unchanged.
// Returns {ok, data:{status, stopped, already}} — `stopped` is true only when a live engine
// process was actually killed, false when the row was an orphan with nothing behind it.
export const assessCancel = (jobId) =>
  postJSON(`/api/assess/${encodeURIComponent(jobId)}/cancel`, {});

// ---- Compliance (regime set follows the JURISDICTION) ----
// Shares the assess streaming/status/clarify/deck endpoints (engine-agnostic); only start + refine
// are compliance-specific. `jurisdiction` MUST be carried on the refine call too, or the child run
// re-grades against the wrong regime set the moment the operator answers a question.
export const startCompliance = (company, lang = "en", jurisdiction = "") =>
  postJSON("/api/compliance", { company, lang, jurisdiction });
export const complianceRefine = (jobId, answers, lang = "en", jurisdiction = "") =>
  postJSON(`/api/compliance/${encodeURIComponent(jobId)}/refine`, { answers, lang, jurisdiction });

// ---- Assistant ----
export const assist = (message) => postJSON("/api/assist", { message });

// ---- History ----
export const getHistory = () => getJSON("/api/history");

// Which languages the UI ships in vs which the DECK ENGINE can actually render. See the /api/langs
// docstring: these are different sets, and defaulting the document language from the SITE language
// was silently sending `--lang it` to an engine that only has an English and a German dictionary.
export const getLangs = () => getJSON("/api/langs");
// getJSON-backed: returns the PARSED BODY, not {ok,data}. (api_contract.mjs enforces this — the
// docLangs hook once destructured {ok,data} from a getJSON call and the language list silently
// collapsed to English-only.)
export const getJurisdictions = () => getJSON("/api/jurisdictions");

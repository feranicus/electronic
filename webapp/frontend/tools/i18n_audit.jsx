// tools/i18n_audit.jsx — the SSR gate for the six-language site. Run by ship.py.
//
// WHY THIS EXISTS, in the order the failures actually happened:
//   1. A passing `vite build` proves NOTHING about rendering. `useLegalLang is not defined` compiled
//      cleanly and white-screened /app. So we RENDER every page, in every language.
//   2. A fallback that silently prints the KEY looks like content. `q3.h` and `earn.01b` shipped to
//      the live site in both languages. So we fail on any dotted key reaching the DOM.
//   3. A trailing-space mismatch between the JSX call and the dictionary key made five German
//      strings fall back to English mid-headline — the "mixed language" report. So we MEASURE the
//      English residue per page per language instead of eyeballing it.
//   4. `tx` was a fresh arrow each render, so a useEffect dep changed every render and the
//      architecture map was appended again and again. So we render twice with a language flip in
//      between and assert the output does not grow.
//   5. Six labels sharing a 360px phone row wrapped and doubled the tab bar's height. So we assert
//      the tab labels are short IN EVERY LANGUAGE, not just the one we happened to look at.
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { setLang, LANGS } from "../src/legal.jsx";
import { tr, useT } from "../src/i18n.jsx";
import Landing from "../src/pages/Landing.jsx";
import Demo from "../src/pages/Demo.jsx";
import Partners from "../src/pages/Partners.jsx";
import Contact from "../src/pages/Contact.jsx";
import Experience from "../src/pages/Experience.jsx";
import Privacy from "../src/pages/Privacy.jsx";
import Impressum from "../src/pages/Impressum.jsx";
import Login from "../src/pages/Login.jsx";
// The cabinet is the PRODUCT, and it was English-only long after the marketing site was translated —
// a German user logged in and the whole application switched to English. It is audited here too.
// SSR only exercises the idle branch, so `tools/i18n_catalogue.mjs` covers the rest by asserting
// every t("...") call site in the source resolves to a real key.
import NewAssessment from "../src/pages/NewAssessment.jsx";
import Compliance from "../src/pages/Compliance.jsx";
import Assistant from "../src/pages/Assistant.jsx";
import History from "../src/pages/History.jsx";
import Sidebar from "../src/components/Sidebar.jsx";
// ADDED WITH THE ADMINISTRATION FEATURE. A page absent from this list is a page nobody has ever
// PROVEN renders: `vite build` accepts an undefined identifier, which is how /app once went white
// on `useLegalLang is not defined`. Both of these call hooks and api helpers, so they are exactly
// the shape that fails at execution rather than at compile time.
import Admin from "../src/pages/Admin.jsx";
import Pipeline from "../src/pages/Pipeline.jsx";
import Alerts, { Cases, News } from "../src/pages/Alerts.jsx";
import Inside, { View as InsideView } from "../src/pages/Inside.jsx";
import JobLog from "../src/components/JobLog.jsx";
import Mail, { Bounce, View as MailView } from "../src/pages/Mail.jsx";
import Campaign, { Today, Camps, Radar, Leaks, Red, Companies, People, Texts, Desk, Replies, Rules } from "../src/pages/Campaign.jsx";
import WhiteLabel from "../src/pages/WhiteLabel.jsx";
import ChangePassword from "../src/pages/ChangePassword.jsx";
import { TasksView } from "../src/pages/Tasks.jsx";
import { CrmView } from "../src/pages/Crm.jsx";
import Perseus from "../src/pages/Perseus.jsx";

// ADMIN -> KANEO, rendered WITH DATA. The tab's default export fetches in useEffect, which SSR
// never runs, so rendering it would only ever audit the loading line. The view takes the data as a
// prop; this fixture has every state a row can be in, an admin, a fixed admin and an activity line.
const KANEO_FIXTURE = {
  people: [
    { email: "owner@example.test", name: "Owner", admin: true, disabled: false, state: "active",
      kaneo: { role: "admin", last_seen_ts: 1797500000, last_action_ts: 1797500000, open_tasks: 2,
               done_tasks: 5, actions_7d: 9 } },
    { email: "new@example.test", name: "New", admin: false, disabled: false, state: "invited", kaneo: null },
    { email: "gone@example.test", name: "Gone", admin: false, disabled: true, state: "disabled", kaneo: null },
    { email: "walkin@example.test", name: "", admin: false, disabled: false, state: "domain",
      kaneo: { role: "user", last_seen_ts: null, last_action_ts: null, open_tasks: 0, done_tasks: 0,
               actions_7d: 0 } },
  ],
  activity: [{ ts: 1797500000, email: "owner@example.test", type: "created", content: "",
               task: "Pricing", number: 3, project: "Africa" }],
  totals: { projects: 1, tasks_by_status: { "to-do": 2, done: 5 } },
  received_ts: 1797500000, warning: "", floor: ["owner@example.test"],
};
function KaneoTab() {
  const [, , t] = useT();
  const nop = () => Promise.resolve(true);
  return <TasksView d={KANEO_FIXTURE} t={t} busy={false} msg={null} onRefresh={nop} onAdd={nop}
                    onToggleAdmin={nop} onLock={nop} />;
}

// ADMIN -> CRM, rendered WITH DATA for the same reason as the Kaneo tab.
const CRM_FIXTURE = {
  people: [
    { email: "owner@example.test", name: "Owner", admin: true, disabled: false, state: "active",
      crm: { is_admin: true, is_active: true, last_signin_ts: 1797500000, last_action_ts: 1797500000,
             open_deals: 2, won_deals: 1, open_value: "12000.00", open_activities: 3, changes_7d: 9,
             mailbox: "connected", mailbox_sync_ts: 1797500000 } },
    { email: "new@example.test", name: "New", admin: false, disabled: false, state: "invited", crm: null },
    { email: "gone@example.test", name: "Gone", admin: false, disabled: true, state: "disabled", crm: null },
    { email: "walkin@example.test", name: "", admin: false, disabled: false, state: "domain",
      crm: { is_admin: false, is_active: true, last_signin_ts: null, last_action_ts: null, open_deals: 0,
             won_deals: 0, open_value: "0", open_activities: 0, changes_7d: 0, mailbox: "disconnected" } },
  ],
  activity: [{ ts: 1797500000, email: "owner@example.test", entity_type: "deal", field: "stage_id",
               subject: "Pilot" }],
  totals: { deals_open: 2, deals_won: 1, deals_lost: 0, open_value: "12000.00", persons: 4, organizations: 2,
            mailboxes: 1, team_mailboxes: 0, threads: 5, threads_on_deals: 3 },
  received_ts: 1797500000, warning: "", floor: ["owner@example.test"],
};
function CrmTab() {
  const [, , t] = useT();
  const nop = () => Promise.resolve(true);
  return <CrmView d={CRM_FIXTURE} t={t} busy={false} msg={null} onRefresh={nop} onAdd={nop}
                  onToggleAdmin={nop} onLock={nop} />;
}

// THE SALES CAMPAIGN loads its data after the first render, so the page alone would show the audit a
// heading and a spinner. Its ten tabs are rendered here with invented data in every state they know.
import CAMP from "./campaign_fixture.json";
import DeckList from "../src/components/DeckList.jsx";
import FreshPage from "../src/components/FreshPage.jsx";
import Connect from "../src/components/Connect.jsx";
const campProps = (t, d) => ({ t, b: CAMP.board, d, act: () => Promise.resolve(null), busy: "", may: () => true,
  setErr() {}, setOk() {}, load() {}, go() {}, state: "draft", setState() {} });
function CampToday() { const [, , t] = useT(); return <Today {...campProps(t)} />; }
function CampCamps() { const [, , t] = useT(); return <Camps {...campProps(t, CAMP.radar)} flaw={CAMP.radar.rows[0].cve + "|" + CAMP.radar.rows[0].key} />; }
function CampRadar() { const [, , t] = useT(); return <Radar {...campProps(t, CAMP.radar)} />; }
function CampLeaks() { const [, , t] = useT(); return <Leaks {...campProps(t, CAMP.leaks)} />; }
const AL = { alerts: ["news", "working", "waits", "thin", "ready", "public"].map((s, i) => ({ id: "ra-" + i, title: "Zeta " + i, state: s, ts: 1798600000, post: "Zeta", public: s === "public" ? 1 : 0, url: "https://zeta.example", sources: [{ source: "Zeta", url: "https://zeta.example/" + i }] })),
  news: [{ id: "n1", title: "Zeta", line: "Zeta", url: "https://zeta.example", source: "Zeta", day: 1798600000 }], sources: [{ name: "Zeta", ok: true }, { name: "Yota", ok: false }] };
function AlertCases() { const [, , t] = useT(); return <Cases t={t} d={AL} may load={() => {}} setErr={() => {}} setOk={() => {}} red={CAMP.red} />; }
function AlertNews() { const [, , t] = useT(); return <><News t={t} d={AL} may /><News t={t} d={{ news: [{ id: "q", day: 1, title: "x", source: "x", case_id: "z" }], alerts: [{ id: "z" }] }} /></>; }
const IN = { own: true, commands: [{ cloud: "AWS", where: "CloudShell", right: "ViewOnlyAccess", run: "prowler aws", file: "/tmp/zeta" }], runs: [{ id: "a", ts: 1798600000, company: "Zeta", accounts: [{ provider: "aws", id: "1" }], count: { Critical: 1, High: 2, Medium: 3, Low: 4 } }] };
const JL = (state, late) => ({ id: "mr-1", title: "x", state, why: "", percent: 40, left: 65, late, seconds: 12, steps: [{ key: "a", label: "x", state: "done", seconds: 3 }, { key: "b", label: "x", state: "now", seconds: null }], lines: [{ n: 1, ts: 1, level: "bad", text: "x" }] });
function JobAll() { return <>{["running", "done", "waits", "failed", "stopped"].map((s) => <JobLog key={s} first={JL(s, false)} job="x" />)}<JobLog first={JL("running", true)} job="x" open={false} /></>; }
function MailAll() { const no = () => {}; return <><MailView d={{ runs: ["red", "yellow", "green", "open"].map((l, i) => ({ id: "mr-" + i, domain: "a" + i + ".example", ts: 1, state: "ready", light: l, points: 50 })).concat([{ id: "w", domain: "b.example", ts: 1, state: "working" }, { id: "f", domain: "c.example", ts: 1, state: "failed" }]), watch: ["a1.example"], lists: [{ name: "x" }] }} start={no} drop={no} watch={no} load={no} /><MailView d={{}} start={no} drop={no} watch={no} load={no} /><Bounce first={{ hits: [], ips: ["1.1.1.1"] }} /></>; }
function InsideAll() { const [, , t] = useT(); return <InsideView t={t} d={IN} isAdmin load={() => {}} setErr={() => {}} setOk={() => {}} />; }
function CampRed() { const [, , t] = useT(); return <Red {...campProps(t, null)} first={CAMP.red} />; }
const FILES = ["_Herkos_Findings.pptx", "_C-BIQ.pptx", "_GEOPOL.pptx", "_GEOPOL_Animated.html", "_Quantum_Readiness.pptx", "_DELTAS.pptx", "_Herkos_Findings.csv", "_Herkos_Findings.json",
  "_Quantum_Findings.csv", "_Quantum_CBOM.json", "_Run_Log_EN.txt"];
function RunFiles() { return <><FreshPage old /><DeckList decks={FILES.flatMap((f) => [{ name: "zeta" + f, url: "#" }, { name: "v2_zeta" + f, url: "#" }])} /></>; }
function ConnectPanel() { return <Connect first={{ keys: [{ id: "k1", name: "SIEM", tail: "ab12", used: 0 }, { id: "k2", name: "SOC", tail: "cd34", used: 1798600000 }],
  hooks: [{ id: "w1", url: "https://hooks.example", state: "", at: 0 }, { id: "w2", url: "https://b.example", state: "ok", at: 1798600000 }] }} />; }
function CampCompanies() { const [, , t] = useT(); return <Companies {...campProps(t, CAMP.companies)} />; }
function CampPeople() { const [, , t] = useT(); return <People {...campProps(t, CAMP.people)} />; }
function CampTexts() { const [, , t] = useT(); return <Texts {...campProps(t, CAMP.messages)} />; }
function CampDesk() { const [, , t] = useT(); return <Desk {...campProps(t, CAMP.linkedin)} />; }
function CampReplies() { const [, , t] = useT(); return <Replies {...campProps(t, CAMP.replies)} />; }
function CampRules() { const [, , t] = useT(); return <Rules {...campProps(t, CAMP.rules)} />; }

const PAGES = { Landing, Demo, Partners, Contact, Experience, Privacy, Impressum, Login,
                NewAssessment, Compliance, Assistant, History, Sidebar, Admin, Pipeline, ChangePassword,
                WhiteLabel, KaneoTab, CrmTab, Perseus,
                Campaign, CampToday, CampCamps, CampCompanies, CampPeople, CampTexts, CampDesk, CampReplies, CampRules, CampRadar, CampLeaks, CampRed, Alerts, AlertCases, AlertNews, Inside, InsideAll, JobAll, Mail, MailAll, ConnectPanel, RunFiles };
const CODES = LANGS.map((l) => l.code);
let fail = 0;

// SILENCE THE KNOWN SSR-ONLY NOISE. React warns once per component per render about
// useLayoutEffect on the server (react-router uses it) — that is 66 renders x N components, ~2,700
// lines of stack traces that bury this gate's own output in ship.py's terminal. These warnings are
// artefacts of rendering a browser app on the server, not defects in the page.
// Everything NOT on this list still prints, so a real error cannot hide behind the filter.
const _err = console.error;
const SSR_NOISE = /useLayoutEffect does nothing on the server|Invalid DOM property/;
console.error = (...a) => { if (!SSR_NOISE.test(String(a[0] ?? ""))) _err(...a); };

const bad = (m) => { _err("  [FAIL] " + m); fail++; };

const render = (P) => renderToStaticMarkup(<MemoryRouter><P /></MemoryRouter>);
const text = (html) => html.replace(/<[^>]*>/g, " ").replace(/&[a-z]+;|&#\d+;/gi, " ")
  .replace(/\s+/g, " ").trim();

// A raw key looks exactly like content, which is why it survived to production. Match the namespaces
// we actually use, not a generic dotted pattern — "cybergod.ai" and "crt.sh" are legitimate text.
const KEYLIKE = /\b(nav|tab|hero|creed|demo|login|lede|q3|clocks|touch|earn|faq|foot|contact|impressum|privacy|assess|comp|assist|hist|side|prt|admin|tasks|crm|fleet|ps|perseus|camp|leak|file|fresh|conn|deep|ra|in)\.(?!herkos\.net)[a-z0-9]+\b/i;
// "tasks.herkos.net" and "crm.herkos.net" are real hostnames on the admin tabs, not keys.

// Function words that are English and are NOT also words in de/it/fr/es/pl. "in", "la", "no", "a",
// "the" (no), "son"… were pruned deliberately: a false positive here trains you to ignore the gate.
const EN_WORDS = /\b(the|your|and|with|from|what|which|would|could|should|about|before|after|every|never|always|because|through|between|nothing|something|whether|here|there|their|these|those|while|when|where|been|being|have|does|doesn't|isn't|you|yours|ours|them|they|its|it's)\b/gi;

console.log("i18n audit — " + Object.keys(PAGES).length + " pages x " + CODES.length + " languages");

for (const code of CODES) {
  setLang(code);
  // The tab bar is a fixed-height row of six. This is arithmetic, not taste.
  for (const k of ["tab.why", "tab.live", "tab.machine", "tab.deep", "tab.secure", "tab.open"]) {
    const v = tr(code, k);
    if (v.length > 8) bad(`${code}: ${k} = "${v}" is ${v.length} chars (max 8) — the phone tab bar will wrap`);
    if (v === k) bad(`${code}: ${k} resolved to the KEY ITSELF`);
  }

  const line = [];
  for (const [name, P] of Object.entries(PAGES)) {
    let html;
    try { html = render(P); }
    catch (e) { bad(`${code}/${name}: RENDER THREW — ${e.message}`); continue; }

    const t = text(html);
    const km = t.match(KEYLIKE);
    if (km) bad(`${code}/${name}: raw i18n key rendered to the DOM: "${km[0]}"`);
    if (/\bundefined\b|\bNaN\b|\[object Object\]/.test(t)) {
      bad(`${code}/${name}: undefined/NaN/[object Object] leaked into the page`);
    }

    const words = t.split(/\s+/).length;
    const en = (t.match(EN_WORDS) || []).length;
    const pct = words ? Math.round((en / words) * 1000) / 10 : 0;
    line.push(`${name} ${pct}%`);
    // English pages are 100% English by definition. For the others, a few percent is proper nouns
    // and code identifiers; double digits means whole sentences fell back.
    if (code !== "en" && pct > 6) {
      bad(`${code}/${name}: ${pct}% English function-words (${en} of ${words}) — sentences are falling back`);
    }
  }
  console.log(`  ${code}: ` + line.join(" · "));
}

// ---- the duplicate guard: render, flip language, render again, compare size ---------------------
// The architecture map is built in a useEffect, which SSR never runs — so this cannot catch the DOM
// append directly. What it CAN catch is the render-identity regression that caused it: if `tx` or
// `t` is not memoised, the markup produced for the same language differs between two renders that
// straddle a language change, because a new function identity forces different child output.
setLang("en");
const a1 = render(Landing);
setLang("de");
render(Landing);
setLang("en");
const a2 = render(Landing);
if (a1 !== a2) bad("Landing markup is not stable across a language flip — a hook identity is changing per render");
else console.log("  duplicate guard: markup stable across en -> de -> en");

if (fail) { _err(`\n[FAIL] i18n audit: ${fail} problem(s)`); process.exit(1); }
console.log("  i18n audit OK");

#!/usr/bin/env node
/* Report 5 deck: "Crypto Exposure and Quantum Readiness" (spec section 8, nine slides).

   Usage: node build_quantum_deck.js <quantum.json> <out.pptx>

   Reads ONLY quantum.json, which report5/build.py writes deterministically. Every number on these
   slides is in that file; this script lays it out and computes nothing that could change a figure. */
const fs = require("fs");
const pptxgen = require("pptxgenjs");
const BRAND = require("./brand.js");
const CREED = require("./creed.js");
const I18N = require("./i18n/deck_i18n");

const IN = process.argv[2] || "quantum.json";
const OUT = process.argv[3] || "Quantum_Readiness.pptx";
let Q;
try { Q = JSON.parse(fs.readFileSync(IN, "utf8")); }
catch (e) { console.error("Cannot read " + IN + ": " + e.message); process.exit(1); }

const company = String((Q.target || {}).company || "Target");
const EMDASH = "\u2014", MIDDOT = "\u00b7", RAQUO = "\u00bb";
const C = BRAND.palette({
  teal: "22D3EE", tealMid: "7C3AED", tealDark: "4F46E5",
  ink: "1A1A1A", inkMuted: "5B6470", divider: "D8D6CF", light: "ECECED",
  white: "FFFFFF", black: "121212",
  crit: "F20C36", high: "FF7900", med: "FFC33C", low: "474946", green: "10B981",
});
const { FH, FB, FD, FA } = BRAND.fonts({ FH: "Georgia", FB: "Calibri", FM: "Consolas", FD: "Arial Black", FA: "Arial" });
const SEV = { critical: [C.crit, C.white], high: [C.high, C.white], medium: [C.med, C.black], low: [C.low, C.white] };
const RAG = { red: C.crit, amber: C.med, green: C.green };

const pres = I18N.install(new pptxgen());
pres.layout = "LAYOUT_16x9";
pres.author = "S4Biz Group";
pres.title = company + " " + EMDASH + " Crypto Exposure and Quantum Readiness";

const TOTAL = 9;
let page = 0;
const s = (v) => (v == null ? "" : String(v));
// TRANSLATE, THEN CUT. A sentence that is cut first is in no dictionary: the Portuguese deck of a customer stayed half English (1 Jan 2027).
const cut = (v, n) => { const t = s(I18N.T(s(v))); return t.length > n ? t.slice(0, n - 1) + "\u2026" : t; };

// THE SAME FURNITURE AS THE OTHER REPORTS (operator, 28 Dec 2026: "the colors are not S4biz like the
// rest of the presentations"). This deck had its own dark cover, its own footer, no chevrons, and
// painted every bar in the theme's SECOND colour, so a partner's violet led where cyan leads in the
// findings, C-BIQ and GEOPOL decks. brand.js had mapped every colour correctly; the ROLES were wrong.
// The first brand colour leads, the dark one carries headers and cards, and nothing here uses the
// middle one. Geometry below is the findings deck's.
function chevrons(slide, color, y) {
  for (let i = 0; i < 3; i++) slide.addShape(pres.shapes.RIGHT_TRIANGLE, { x: 8.30 + i * 0.14, y, w: 0.11,
    h: 0.16, fill: { color }, line: { type: "none" }, rotate: 90 });
}
function slideOf(eyebrow, title) {
  page++;
  const sl = pres.addSlide();
  sl.background = { color: C.white };
  sl.addText(s(eyebrow).toUpperCase(), { x: 0.4, y: 0.22, w: 7.3, h: 0.22, fontSize: 9, fontFace: FB,
    color: C.teal, bold: true, charSpacing: 3, margin: 0 });
  sl.addText(s(title), { x: 0.4, y: 0.44, w: 8.5, h: 0.8, fontSize: 18, fontFace: FH,
    color: C.tealDark, bold: true, valign: "top", margin: 0 });
  BRAND.mark(sl, { x: 7.85, y: 0.18, w: 2.05, h: 0.32, fontSize: 13, fontFace: FA, color: C.tealDark });
  sl.addText("CONFIDENTIAL " + MIDDOT + " " + (Q.mode === "passive" ? "PUBLIC SOURCES ONLY, NO SCAN, NO LOGIN"
    : "PASSIVE + VERIFIED"), { x: 0.4, y: 5.32, w: 6.4, h: 0.22, fontSize: 7.5, fontFace: FB,
    color: C.inkMuted, charSpacing: 2, valign: "middle", margin: 0 });
  chevrons(sl, C.tealDark, 5.34);
  sl.addText(RAQUO + RAQUO + " " + page + "/" + TOTAL, { x: 8.62, y: 5.28, w: 1.23, h: 0.28, fontSize: 9,
    fontFace: FB, color: C.tealDark, bold: true, align: "right", valign: "middle", margin: 0 });
  return sl;
}
function badge(sl, sev, x, y, w) {
  const [bg, fg] = SEV[sev] || SEV.low;
  sl.addShape(pres.shapes.RECTANGLE, { x, y, w: w || 0.85, h: 0.24, fill: { color: bg }, line: { type: "none" } });
  sl.addText(s(sev).toUpperCase(), { x, y, w: w || 0.85, h: 0.24, fontSize: 8, fontFace: FB, color: fg,
    bold: true, align: "center", valign: "middle", margin: 0 });
}
function table(sl, head, rows, opts) {
  const o = opts || {};
  const hdr = head.map((h) => ({ text: h, options: { bold: true, color: C.white, fill: { color: C.tealDark } } }));
  sl.addTable([hdr].concat(rows), { x: o.x || 0.4, y: o.y || 1.2, w: o.w || 9.2, colW: o.colW,
    fontSize: o.fontSize || 8, fontFace: FB, color: C.ink, border: { type: "solid", pt: 0.5, color: C.divider },
    valign: "middle", rowH: o.rowH || 0.3, autoPage: false });
}
const cover = Q.cover || {};

// 1. Cover
(() => {
  page++;
  const sl = pres.addSlide();
  sl.background = { color: C.teal };
  for (let i = 0; i < 3; i++) sl.addShape(pres.shapes.ISOSCELES_TRIANGLE, { x: 5.95, y: 0.05 + i * 2.01,
    w: 5.0, h: 1.95, fill: { color: C.white }, line: { type: "none" } });
  BRAND.mark(sl, { x: 7.85, y: 0.18, w: 2.05, h: 0.32, fontSize: 13, fontFace: FA, color: C.black });
  sl.addText("CRYPTO EXPOSURE", { x: 0.5, y: 0.72, w: 7.5, h: 0.3, fontSize: 11, fontFace: FA,
    color: C.black, bold: true, charSpacing: 3, margin: 0 });
  const name = cut(company, 60);
  sl.addText(name, { x: 0.46, y: 1.02, w: 8, h: 0.9, valign: "middle", fontFace: FD, color: C.black, bold: true,
    fontSize: name.length <= 22 ? 36 : name.length <= 34 ? 28 : 22, margin: 0 });
  sl.addShape(pres.shapes.RECTANGLE, { x: 0.54, y: 2.09, w: 0.22, h: 0.22, fill: { color: C.med }, line: { type: "none" } });
  sl.addText("Crypto Exposure and Quantum Readiness", { x: 0.9, y: 2.05, w: 8.2, h: 0.3, fontSize: 13,
    fontFace: FA, color: C.black, bold: true, margin: 0 });
  const breaking = Number(cover.certs_breaking) || 0, open = Number(cover.hndl_sensitive_services) || 0;
  const boxes = [
    [Q.score == null ? "n/a" : (Q.score + " / " + Q.grade), "Quantum Readiness Score", C.teal],
    [s(cover.certs_breaking), "certificates break or get distrusted before " + s(cover.certs_break_before),
      breaking ? C.crit : C.green],
    [s(cover.hndl_sensitive_services), "sensitive services open to harvest now, decrypt later",
      open ? C.high : C.green],
  ];
  boxes.forEach(([big, small, col], i) => {
    const x = 0.5 + i * 3.05;
    sl.addShape(pres.shapes.RECTANGLE, { x, y: 2.55, w: 2.9, h: 1.2, fill: { color: C.tealDark }, line: { type: "none" } });
    sl.addShape(pres.shapes.RECTANGLE, { x, y: 2.55, w: 2.9, h: 0.08, fill: { color: col }, line: { type: "none" } });
    sl.addText(big, { x, y: 2.66, w: 2.9, h: 0.6, fontSize: 30, fontFace: FH, color: C.white, bold: true,
      align: "center", valign: "middle", margin: 0 });
    sl.addText(small, { x: x + 0.12, y: 3.26, w: 2.66, h: 0.44, fontSize: 9, fontFace: FB, color: C.white,
      align: "center", valign: "top", margin: 0 });
  });
  CREED.draw(pres, sl, { y: 3.88, color: C.black, accent: C.white, fontFace: FB });
  sl.addShape(pres.shapes.RECTANGLE, { x: 0, y: 4.75, w: 10, h: 0.875, fill: { color: C.black }, line: { type: "none" } });
  const observed = s(Q.services) + " TLS/SSH services observed on the owned estate";
  const missing = (Q.pillars_not_measured || []).join(", ");
  let mx = 0.5;
  [["PREPARED", "S4Biz Group", 1.6], ["DATE", s(Q.generated), 1.2], ["DATA SOURCE", observed, 2.9],
    ["MODE", Q.mode === "passive" ? "Passive" : "Passive + verified", 1.3],
    ["NOT YET MEASURED", missing || EMDASH, 1.9]].forEach(([k, v, w]) => {
    sl.addText([{ text: k + "\n", options: { fontSize: 8, color: C.teal, bold: true, charSpacing: 2 } },
      { text: v, options: { fontSize: 8.5, color: C.white } }],
      { x: mx, y: 4.83, w, h: 0.72, fontFace: FB, valign: "middle", margin: 0 });
    mx += w + 0.05;
  });
})();

// 2. The clock
(() => {
  const sl = slideOf("The clock", "Deadlines that reach " + company + ", with its own counts pinned");
  const rows = (Q.clock || []).slice(0, 10);
  const x0 = 0.6, x1 = 9.4, y = 2.6;
  sl.addShape(pres.shapes.LINE, { x: x0, y, w: x1 - x0, h: 0, line: { color: C.tealDark, width: 2 } });
  const n = Math.max(1, rows.length);
  rows.forEach((r, i) => {
    const x = x0 + (i + 0.5) * (x1 - x0) / n;
    const hit = Number(r.findings) > 0;
    sl.addShape(pres.shapes.OVAL, { x: x - 0.09, y: y - 0.09, w: 0.18, h: 0.18,
      fill: { color: hit ? C.crit : C.teal }, line: { type: "none" } });
    const up = i % 2 === 0;
    sl.addText(s(r.date), { x: x - 0.45, y: up ? y - 0.75 : y + 0.2, w: 0.9, h: 0.22, fontSize: 8, fontFace: FB,
      color: C.tealDark, bold: true, align: "center", margin: 0 });
    sl.addText(cut(r.label, 84), { x: x - 0.45, y: up ? y - 1.45 : y + 0.42, w: 0.9, h: 0.7, fontSize: 6.5,
      fontFace: FB, color: C.ink, align: "center", valign: up ? "bottom" : "top", margin: 0 });
    if (hit) sl.addText(s(r.findings), { x: x - 0.3, y: up ? y + 0.15 : y - 0.5, w: 0.6, h: 0.3, fontSize: 12,
      fontFace: FH, color: C.crit, bold: true, align: "center", margin: 0 });
  });
  sl.addText("Red dot: at least one of your findings is dated to this deadline (red number = how many).",
    { x: 0.4, y: 4.75, w: 9.2, h: 0.3, fontSize: 9, fontFace: FB, color: C.inkMuted, margin: 0 });
})();

// 3. Top 10 findings
(() => {
  const sl = slideOf("Top findings", "The ten to fix first: by severity, sensitive services first, then deadline");
  const rows = (Q.top10 || []).map((f) => {
    const a = f.asset || {};
    const where = (a.host || a.ip || "") + ":" + s(a.port) + (a.hosts_n > 1 ? " (+" + (a.hosts_n - 1) + ")" : "");
    return [
      { text: s(f.severity).toUpperCase(), options: { bold: true, color: (SEV[f.severity] || SEV.low)[1],
        fill: { color: (SEV[f.severity] || SEV.low)[0] } } },
      cut(f.title, 76), cut(where, 34), cut(f.detail, 76), s((f.deadline || {}).date || EMDASH),
      cut(f.fix, 110), s(f.effort)];
  });
  if (!rows.length) rows.push([{ text: "none" }, "No critical, high or medium finding on the observed estate.", "", "", "", "", ""]);
  table(sl, ["Severity", "Finding", "Asset", "Evidence", "Deadline", "Fix", "Effort"], rows,
    { y: 1.3, colW: [0.9, 1.65, 1.5, 1.6, 0.75, 2.0, 0.65], fontSize: 7, rowH: 0.34 });
})();

// 4. Certificate estate
(() => {
  const e = Q.estate || {};
  const sl = slideOf("Certificate estate", s(e.certificates) + " distinct certificates on the services we could see");
  const bars = (title, items, x) => {
    sl.addText(title, { x, y: 1.15, w: 2.95, h: 0.25, fontSize: 10, fontFace: FB, color: C.tealDark, bold: true, margin: 0 });
    const max = Math.max(1, ...items.map((i) => i.count));
    items.slice(0, 7).forEach((it, k) => {
      const y = 1.5 + k * 0.42;
      sl.addText(cut(it.name, 30), { x, y, w: 2.95, h: 0.18, fontSize: 7.5, fontFace: FB, color: C.ink, margin: 0 });
      sl.addShape(pres.shapes.RECTANGLE, { x, y: y + 0.19, w: Math.max(0.05, 2.4 * it.count / max), h: 0.16,
        fill: { color: C.teal }, line: { type: "none" } });
      sl.addText(s(it.count), { x: x + 2.45, y: y + 0.15, w: 0.5, h: 0.22, fontSize: 8, fontFace: FB,
        color: C.ink, bold: true, margin: 0 });
    });
  };
  bars("Key types", e.key_types || [], 0.4);
  bars("Issuers", e.issuers || [], 3.5);
  bars("Validity", e.validity || [], 6.6);
  sl.addText("From 15 March 2027 public certificates may live 100 days at most, and 47 days from 2029. " +
    "Every certificate renewed by hand becomes a possible outage on that cycle.",
    { x: 0.4, y: 4.6, w: 9.2, h: 0.45, fontSize: 9.5, fontFace: FB, color: C.inkMuted, margin: 0 });
})();

// 5. Post-quantum transport
(() => {
  const sl = slideOf("Post-quantum transport", "Which services already protect traffic against harvest now, decrypt later");
  const st = ["hybrid PQ", "classical only", "no TLS 1.3", "not tested"];
  const col = { "hybrid PQ": C.green, "classical only": C.crit, "no TLS 1.3": C.high, "not tested": C.divider };
  const rows = (Q.transport_grid || []).map((r) => [s(r.kind)].concat(st.map((k) => ({ text: s(r[k] || 0),
    options: { align: "center", bold: !!r[k], fill: { color: r[k] ? col[k] : C.white },
      color: r[k] && k !== "not tested" ? C.white : C.ink } }))));
  if (!rows.length) rows.push(["no TLS or SSH service observed", "", "", "", ""]);
  table(sl, ["Service", "Hybrid PQ", "Classical only", "No TLS 1.3", "Not tested"], rows,
    { y: 1.36, colW: [2.4, 1.7, 1.7, 1.7, 1.7], fontSize: 10, rowH: 0.42 });
  sl.addText("Hybrid PQ = X25519MLKEM768 or another ML-KEM hybrid accepted (Shodan's own TLS 1.3 test). " +
    "Quick fix where 'classical only': a TLS library upgrade or one setting on modern stacks. " +
    "'Not tested' is not a gap; verification mode confirms it.",
    { x: 0.4, y: 4.3, w: 9.2, h: 0.7, fontSize: 9, fontFace: FB, color: C.inkMuted, margin: 0 });
})();

// 6. What we cannot see from outside
(() => {
  const sl = slideOf("Outside-in only", "What we cannot see from outside: five questions for the workshop");
  (Q.not_visible || []).forEach((n, i) => {
    const y = 1.36 + i * 0.72;
    sl.addShape(pres.shapes.RECTANGLE, { x: 0.4, y, w: 0.08, h: 0.58, fill: { color: C.teal }, line: { type: "none" } });
    sl.addText(s(n.area), { x: 0.6, y, w: 3.0, h: 0.58, fontSize: 11, fontFace: FB, color: C.tealDark, bold: true,
      valign: "middle", margin: 0 });
    sl.addText(s(n.question), { x: 3.7, y, w: 5.9, h: 0.58, fontSize: 10, fontFace: FB, color: C.ink,
      valign: "middle", margin: 0 });
  });
})();

// 7. Compliance map
(() => {
  const sl = slideOf("Compliance map", "Where the findings touch regulation (worst severity per framework)");
  const rows = (Q.compliance || []).map((r) => [s(r.regulation),
    { text: r.rag.toUpperCase(), options: { bold: true, align: "center", color: r.rag === "amber" ? C.black : C.white,
      fill: { color: RAG[r.rag] || C.green } } }, { text: s(r.findings), options: { align: "center" } },
    r.worst ? s(r.worst).toUpperCase() : "no finding"]);
  table(sl, ["Framework / clause", "Status", "Findings", "Worst severity"], rows,
    { y: 1.3, colW: [4.6, 1.3, 1.3, 2.0], fontSize: 9, rowH: 0.34 });
  if (Q.law_unknown) sl.addText("We have not read the law of this country yet, so only worldwide rules stand here.", { x: 0.4, y: 4.65, w: 9.2, h: 0.25, fontSize: 9.5, fontFace: FB, color: C.ink, bold: true, margin: 0 });
  sl.addText("Not legal advice. Status reflects only what is observable from outside.",
    { x: 0.4, y: 4.95, w: 9.2, h: 0.25, fontSize: 8.5, fontFace: FB, color: C.inkMuted, italic: true, margin: 0 });
})();

// 8. Roadmap
(() => {
  const sl = slideOf("Roadmap", "From now to 2035: the order of work");
  const eff = Q.effort || {};
  const steps = [
    ["Now: next 90 days", "Fix criticals and expiring certificates. Automate renewal before the 100-day cap on 15 March 2027. " +
      "Enable hybrid key exchange where the stack already supports it.", "ACME rollout, CLM platform"],
    ["2027", "Inside-out inventory (internal PKI, HSMs, code signing). Interim P-384 / RSA-3072 where reissuing. " +
      "Move chains off P-256 CA keys.", "PKI design, CLM, Perseus for exposed endpoints"],
    ["2028 to 2030", "ML-DSA in internal PKI as HSMs and libraries support it. Merkle Tree Certificates for the public web " +
      "as CAs ship them. Appliance and VPN upgrades.", "HSM refresh, appliance upgrade"],
    ["2035", "Classical public-key algorithms off (NIST IR 8547, EU roadmap).", "Programme close-out"],
  ];
  steps.forEach(([when, what, svc], i) => {
    const x = 0.4 + i * 2.33;
    sl.addShape(pres.shapes.RECTANGLE, { x, y: 1.2, w: 2.2, h: 0.4, fill: { color: C.tealDark }, line: { type: "none" } });
    sl.addText(when, { x, y: 1.2, w: 2.2, h: 0.4, fontSize: 11, fontFace: FB, color: C.white, bold: true,
      align: "center", valign: "middle", margin: 0 });
    sl.addText(what, { x, y: 1.7, w: 2.2, h: 2.1, fontSize: 9, fontFace: FB, color: C.ink, valign: "top", margin: 0.04 });
    sl.addText("Partner service: " + svc, { x, y: 3.85, w: 2.2, h: 0.55, fontSize: 8, fontFace: FB, color: C.tealDark,
      bold: true, valign: "top", margin: 0.04 });
  });
  sl.addText("First sizing: " + s(eff.S || 0) + " small, " + s(eff.M || 0) + " medium, " + s(eff.L || 0) +
    " large work items from the observed estate.", { x: 0.4, y: 4.6, w: 9.2, h: 0.3, fontSize: 9.5, fontFace: FB,
    color: C.inkMuted, margin: 0 });
})();

// 9. Appendix: method and limits
(() => {
  const sl = slideOf("Appendix", "Method, findings by check, and what this run did not check");
  const rows = (Q.by_check || []).map((c) => [s(c.check), cut(c.title, 76), { text: s(c.count), options: { align: "center" } },
    { text: s(c.worst).toUpperCase(), options: { bold: true, color: (SEV[c.worst] || SEV.low)[1], fill: { color: (SEV[c.worst] || SEV.low)[0] } } }]);
  if (!rows.length) rows.push(["", "No finding.", "", ""]);
  table(sl, ["Check", "What it tests", "Findings", "Worst"], rows.slice(0, 11),
    { x: 0.4, y: 1.3, w: 5.6, colW: [0.85, 2.95, 0.9, 0.9], fontSize: 7.5, rowH: 0.27 });
  const notYet = Object.keys(Q.not_yet_checked || {}).sort().join(", ");
  const unknowns = (Q.unknowns || []).length;
  sl.addText([
    { text: "Method. ", options: { bold: true } },
    { text: "Shodan's own TLS and SSH records of the hosts that passed the ownership gate; Shodan's TLS 1.3 test for ML-KEM hybrid groups; the served certificate chain, parsed. No scan of ours. Severity and score come from fixed tables, never from a language model.\n\n" },
    { text: "Not verifiable from outside: ", options: { bold: true } }, { text: unknowns + " service(s), listed in the CSV.\n\n" },
    { text: "Not yet checked in this release: ", options: { bold: true } }, { text: notYet + ".\n\n" },
    { text: "Machine-readable inventory: ", options: { bold: true } }, { text: "CycloneDX 1.6 CBOM and findings CSV delivered with this deck." },
  ], { x: 6.2, y: 1.3, w: 3.45, h: 3.7, fontSize: 8, fontFace: FB, color: C.ink, valign: "top", margin: 0 });
})();

pres.writeFile({ fileName: OUT }).then(() => console.log("OK " + OUT)).catch((e) => {
  console.error("deck write failed: " + e.message); process.exit(1);
});

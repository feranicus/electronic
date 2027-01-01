#!/usr/bin/env node
/* Herkos Findings deck generator (data-driven).
   Layout ported verbatim from the hand-authored VIP builder (build_ubs_findings.js):
   palette C{}, fonts FH/FB/FM/FD/FA, corner()/bigChevrons()/tracer()/footer()/pageHeader(),
   sevBadge()/pill()/evidenceBlock()/content()/drawTable(), the title slide,
   the findings-index table, and the per-finding WHAT / EVIDENCE / WHY / REMEDIATION card.

   Usage: node build_findings_deck.js <findings.json> [out.pptx]

   findings.json schema (kept consuming, degrades gracefully if fields missing):
   { target:{company,audience,date,scope,exec_summary?},
     summary:{unique_ips,asns,dropped_false_positives,critical,high,medium,low,...},
     findings:[ {sev:"CRITICAL"|"HIGH"|"MEDIUM"|"LOW", id, title, what:[], evidence:[], why:[], rem:[], refs:[]} ] }

   NB: source is kept pure-ASCII; typographic glyphs (em-dash, middot, bullet) are
   emitted via \u escapes so the file survives cross-platform writes intact. */

const fs = require("fs");
const CREED = require("./creed.js");
const pptxgen = require("pptxgenjs");
const BRAND = require("./brand.js");   // White Label: re-colours at the render boundary

// typographic glyphs (avoid raw multibyte literals in source)
const EMDASH = "—";     // --
const MIDDOT = "·";     // middot
const BULLET = "•";     // bullet char
const RAQUO = "»";      // >>

// ---------- input ----------
const DATA = process.argv[2] || "findings.json";
let d = {};
try { d = JSON.parse(fs.readFileSync(DATA, "utf8")); }
catch (e) { console.error("Cannot read/parse " + DATA + ": " + e.message); process.exit(1); }
const t = d.target || {};
const sum = d.summary || {};
const findings = Array.isArray(d.findings) ? d.findings : [];
const strengths = Array.isArray(t.strengths) ? t.strengths.filter(x => x != null).map(String).filter(x => x.trim()) : [];
const mitigation = Array.isArray(t.colt_mitigation) ? t.colt_mitigation.filter(x => x && typeof x === "object") : [];
const OUT = process.argv[3] ||
  "./" + (t.company || "Target").replace(/[^A-Za-z0-9]+/g, "_") + "_Herkos_Findings.pptx";

// loose-JSON coercion helpers
const asLines = v => Array.isArray(v) ? v.filter(x => x != null).map(String)
  : (v == null || v === "" ? [] : [String(v)]);
const asText = v => Array.isArray(v) ? v.filter(x => x != null).map(String).join(" ")
  : (v == null ? "" : String(v));
const num = v => (v == null || v === "" || Number.isNaN(Number(v))) ? 0 : Number(v);
// tag map for VENDOR/COLT/PSF/OSS remediation rows (mirrors build_geopol_deck.js)
// DISPLAY LABEL for the remediation tag. The KEY stays "COLT" everywhere (tagMap, TAGWORDS,
// enrich's tag validation) because it is an ENUM and renaming an enum makes rows silently vanish —
// the project's own hard rule. Only the chip TEXT is rebranded. COLT semantically means "a managed
// service closes this", as against VENDOR (patch it), PSF (professional services) and OSS (free
// tooling), so "MANAGED" carries the same meaning and names no vendor.
const tagLabel = { COLT: "MANAGED", VENDOR: "VENDOR", PSF: "PSF", OSS: "OSS" };
// A SECOND colour table, so it goes through the same value mapping the palette does — see
// brand.js::recolor. Without this the MANAGED and PSF chips keep our teal on a partner deck.
const tagMap = BRAND.recolor({ VENDOR: ["FF7900", "FFFFFF"], COLT: ["22D3EE", "121212"], PSF: ["4F46E5", "FFFFFF"], OSS: ["474946", "FFFFFF"] });
// dedup repeated IP:port evidence lines (keeps first occurrence, preserves order)
const IPPORT = /\b\d{1,3}(?:\.\d{1,3}){3}:\d{1,5}\b/;
function dedupEvidence(lines) {
  const seen = new Set(); const out = [];
  for (const raw of (lines || [])) {
    const l = String(raw);
    const m = l.match(IPPORT);
    const key = m ? m[0] + "|" + l.replace(IPPORT, "").trim() : l.trim();
    if (seen.has(key)) continue;
    seen.add(key); out.push(l);
  }
  return out;
}
// pull a CVE id or a coarse "family" label from a finding for the index CVE/FAMILY column
function cveFamily(f) {
  const hay = [f.title, ...(asLines(f.refs)), ...(asLines(f.evidence))].join(" ");
  const cve = hay.match(/CVE-\d{4}-\d{3,7}/i);
  if (cve) return cve[0].toUpperCase();
  const t = String(f.title || "").toLowerCase();
  if (/rdp/.test(t)) return "RDP / T1133";
  if (/vpn|firewall mgmt/.test(t)) return "VPN / edge";
  if (/database|db\b|mongo|redis|elastic/.test(t)) return "Data-tier";
  if (/ics|scada|ot protocol/.test(t)) return "ICS / OT";
  if (/tls|certificate|cert/.test(t)) return "TLS";
  if (/panel|owa|admin|login/.test(t)) return "Panel / T1190";
  if (/vuln|cve/.test(t)) return "KEV / vuln";
  if (/banner|version/.test(t)) return "Banner";
  return "\u2014";
}
// remediation rows -> tagged {tag,title,body}. Accepts already-structured rows or plain strings.
function remRows(f) {
  const rem = f.rem;
  if (Array.isArray(rem) && rem.length && typeof rem[0] === "object") {
    return rem.map(r => ({ tag: String(r.tag || "COLT").toUpperCase(), title: r.title || "", body: r.body || "" }));
  }
  // infer a tag from plain-string remediation lines
  const TAGWORDS = [["COLT", /\bcolt\b|sase|ztna|ip guardian|managed (fw|firewall|ndr|waf|detection)/i],
                    ["PSF", /segment|immutable|backup|air-gap|psf/i],
                    ["OSS", /sigma|edr|open.?source|anycast|cdn|dmarc|rate-limit/i]];
  return asLines(rem).slice(0, 5).map(line => {
    let tag = "VENDOR";
    for (const [tg, re] of TAGWORDS) { if (re.test(line)) { tag = tg; break; } }
    return { tag, title: line, body: "" };
  });
}


// ---------- presentation ----------
const I18N = require("./i18n/deck_i18n");   // EN by default; DECK_LANG=de -> Hoch-Deutsch
const pres = I18N.install(new pptxgen());   // translates every string at the pptxgenjs boundary
pres.layout = "LAYOUT_16x9"; // 10 x 5.625"
pres.author = "S4Biz Group";
pres.title = (t.company || "Target") + " " + EMDASH + " Herkos Findings";

// ---- Palette (COLT_DESIGN_SYSTEM.md 1.4) -- copied verbatim from VIP builder ----
const C = BRAND.palette({
  teal: "22D3EE", tealMid: "7C3AED", tealDark: "4F46E5",
  black: "121212", dark: "474946", light: "ECECED",
  crit: "F20C36", high: "FF7900", med: "FFC33C", low: "474946",
  ink: "1A1A1A", inkMuted: "5B6470", divider: "D8D6CF",
  white: "FFFFFF", evidenceBg: "121212", evidenceInk: "ECECED",
  green: "10B981",
});
const { FH, FB, FM, FD, FA } = BRAND.fonts({ FH: "Georgia", FB: "Calibri", FM: "Consolas", FD: "Arial Black", FA: "Arial" });

let pageNum = 0;

// TOTAL page count (computed up-front so the tracer reads N / TOTAL correctly):
// 1 title + 1 exec + 1 findings-index + (per severity present: 1 divider + N cards)
const order = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];
const bySev = Object.fromEntries(order.map(sev =>
  [sev, findings.filter(f => (f.sev || "").toUpperCase() === sev)]));
const hasInventory = Array.isArray(sum.inventory) && sum.inventory.length > 0;
// ---- FINDINGS INDEX PAGINATION (angolacables.co.ao, 2026-10-07) ------------------------------
// The index was ONE table squeezed to fit (rowH floor 0.16"). PowerPoint grows a row to fit its
// wrapped text whatever height we ask for, so 21 findings with two-line titles ran through the
// footer and off the slide. Rows are now MEASURED (same character arithmetic as fitText) and split
// across as many index pages as they need. ONE plan, used for TOTAL and for rendering, so the
// N/TOTAL tracer cannot drift.
const IDX = { top: 1.30, bottom: 5.18, head: 0.28, colW: [0.85, 0.5, 4.3, 1.55, 2.1],
              fs: 7.6, fsMono: 7.2, anchorMax: 90 };
function idxAnchor(f) {
  const ev = asLines(f.evidence);
  const a = ev.length ? String(ev[0]) : EMDASH;
  return a.length > IDX.anchorMax ? a.slice(0, IDX.anchorMax - 1).trimEnd() + "\u2026" : a;
}
function idxLines(text, wIn, pt, mono) {
  const perLine = Math.max(6, Math.floor(((wIn - 0.14) * 72) / (pt * (mono ? 0.6 : 0.5))));
  return Math.max(1, Math.ceil(String(text || "").length / perLine));
}
function idxRowH(f) {
  const n = Math.max(idxLines(f.title || "Finding", IDX.colW[2], IDX.fs, false),
                     idxLines(cveFamily(f), IDX.colW[3], IDX.fsMono, true),
                     idxLines(idxAnchor(f), IDX.colW[4], IDX.fsMono, true));
  return Math.max(0.24, n * IDX.fs * 1.22 / 72 + 0.10);
}
function idxSplit(ordered, cap) {
  const pages = [];
  let cur = [], used = 0;
  for (const f of ordered) {
    const h = idxRowH(f);
    if (cur.length && used + h > cap) { pages.push(cur); cur = []; used = 0; }
    cur.push(f); used += h;
  }
  if (cur.length || !pages.length) pages.push(cur);
  return pages;
}
function indexPages() {
  const ordered = order.flatMap(sev => bySev[sev]);
  const room = IDX.bottom - IDX.top - IDX.head;
  const greedy = idxSplit(ordered, room);            // fewest pages that fit
  if (greedy.length < 2) return greedy;
  // Same page count, balanced by height: 9/10/2 reads as an afterthought, 7/7/7 as a table.
  const total = ordered.reduce((a, f) => a + idxRowH(f), 0);
  for (let cap = total / greedy.length; cap <= room; cap += 0.05) {
    const even = idxSplit(ordered, cap);
    if (even.length === greedy.length) return even;
  }
  return greedy;
}
const INDEX_PAGES = indexPages();
let TOTAL = 2 + INDEX_PAGES.length; // title + exec + findings-index page(s)
TOTAL += 1; // methodology & data scope
// SERVERS WHOSE OWNER ONLY THE CUSTOMER CAN NAME. Never in the counts, never in a severity: a slide
// of questions, one row per server. Written by shodan_recon.run() -> target.owned.owner_to_confirm.
const OWNED = (t && typeof t.owned === "object" && t.owned) ? t.owned : {};
const ASK = (() => {
  const by = new Map();
  for (const a of (Array.isArray(OWNED.owner_to_confirm) ? OWNED.owner_to_confirm : [])) {
    if (!a || !a.ip) continue;
    const e = by.get(a.ip) || { ip: a.ip, ports: [], sev: a.severity_if_owned || "LOW", why: a };
    if (a.port != null && !e.ports.includes(a.port)) e.ports.push(a.port);
    by.set(a.ip, e);
  }
  return [...by.values()];
})();
const CANDS = (Array.isArray(OWNED.domain_candidates) ? OWNED.domain_candidates : []).filter(c => c && c.domain);
const CUTS = Array.isArray(sum.truncated) ? sum.truncated : [];
const hasAsk = ASK.length + CANDS.length + CUTS.length > 0;
if (hasAsk) TOTAL += 1;
// WHAT CIRCULATES IN THE WORLD NOW AND SHOWS HERE (radar.py -> findings.json `radar`). Ranked by code from the lists of
// CISA, ENISA, FIRST, NIST and the BSI. No row, no slide: "not seen from outside" is no proof of "not there".
const RADAR = ((d.radar && Array.isArray(d.radar.rows)) ? d.radar.rows : []).filter(r => r && r.cve && Array.isArray(r.hosts) && r.hosts.length);
if (RADAR.length) TOTAL += 1;
if (hasInventory) TOTAL += 1; // asset inventory
// AI ATTACK AGENTS (agents.py): in every report since 31 Dec 2026.
const AGENTS = ((d.agents && Array.isArray(d.agents.rows)) ? d.agents.rows : []).filter(r => r && r.name);
if (AGENTS.length) TOTAL += 1;
// THE CLOUDS (clouds.py): who, where, what for, and the names that lead nowhere. Nothing seen = no slide.
const CLOUD = (d.cloud && Array.isArray(d.cloud.rows)) ? d.cloud : { rows: [] }, CROWS = CLOUD.rows.filter(r => r && r.name), CGONE = (Array.isArray(CLOUD.gone) ? CLOUD.gone : []).filter(g => g && g.name);
const REGION = (() => { try { return new Intl.DisplayNames([/^pt/i.test(process.env.DECK_LANG || "") ? "pt-PT" : process.env.DECK_LANG || "en"], { type: "region" }); } catch (e) { return null; } })();
const CTHRU = (Array.isArray(CLOUD.through) ? CLOUD.through : []).filter(t => t && t.supplier);
if (CROWS.length || CGONE.length || CTHRU.length) TOTAL += 1;
// WHAT THE COMPANY HAS SIGNED UP FOR (cloudfacts.py): services linked in its DNS, its Microsoft organisation, cloud storage its pages load from.
const CSERV = (Array.isArray(CLOUD.services) ? CLOUD.services : []).filter(x => x && x.name), CLOADS = (Array.isArray(CLOUD.loads) ? CLOUD.loads : []).filter(x => x && x.name);
if (CSERV.length || CLOADS.length) TOTAL += 1;
// THE FORENSIC LOOK (outlook.py, leakwatch.py): doors to check first, the last months, what criminals and fake sites do with the name.
const LOOK = (d.outlook && typeof d.outlook === "object") ? d.outlook : {}, arr = x => Array.isArray(x) ? x.filter(Boolean) : [];
const DOORS = arr(LOOK.doors), PAST = (LOOK.history && LOOK.history.checked) ? LOOK.history : null, SCRIPTS = arr(LOOK.scripts);
const LEAKS = (d.leaks && arr(d.leaks.sources).length) ? d.leaks : null, TWINS = (LOOK.lookalikes && LOOK.lookalikes.asked) ? LOOK.lookalikes : null;
const hasDoors = DOORS.some(x => arr(x.hosts).length);
TOTAL += (hasDoors ? 1 : 0) + (PAST ? 1 : 0) + (LEAKS || TWINS ? 1 : 0);
// ONE CHAPTER PER COUNTRY (owner, 30 Dec 2026: a bank in 16 countries, and the reader cares about one). The country somebody
// asked for comes first, with its findings AND its open questions in full; every other country follows with its list.
const FOCUS = String((d.identity && d.identity.seed_country) || "").toUpperCase();
const CARDS = (Array.isArray(OWNED.owner_cards) ? OWNED.owner_cards : []).filter(a => a && a.id);
const COUNTRIES = (() => {
  const by = new Map(), rank = s => Math.max(0, order.indexOf(String(s || "LOW").toUpperCase()));
  const at = cc => { if (!by.has(cc)) by.set(cc, { cc, rows: [], servers: new Set(), sev: [0, 0, 0, 0], ask: 0 }); return by.get(cc); };
  for (const f of findings.concat(CARDS)) {
    const part = new Map();
    for (const o of (Array.isArray(f.observed) ? f.observed : [])) if (o && o.address) {
      const cc = String(o.cc || ""); if (!part.has(cc)) part.set(cc, []); part.get(cc).push(o);
    }
    if (!part.size) part.set("", []);
    for (const [cc, obs] of part) {
      const c = at(cc), hosts = [...new Set(obs.map(o => String(o.address)))];
      if (!f.ask) hosts.filter(h => /^[\d.:a-f]+$/i.test(h)).forEach(h => c.servers.add(h));
      if (f.ask) c.ask += hosts.length; else c.sev[rank(f.sev)] += 1;
      c.rows.push({ f, sev: String(f.sev || "LOW").toUpperCase(), obs, hosts, last: obs.map(o => String(o.last_seen || "")).sort().pop() || "" });
    }
  }
  const out = [...by.values()];
  out.forEach(c => c.rows.sort((a, b) => rank(a.sev) - rank(b.sev) || (a.f.ask ? 1 : 0) - (b.f.ask ? 1 : 0)));
  const worst = c => c.sev.findIndex(n => n > 0) < 0 ? 9 : c.sev.findIndex(n => n > 0);
  return out.sort((a, b) => (b.cc === FOCUS) - (a.cc === FOCUS) || !a.cc - !b.cc || worst(a) - worst(b) || b.servers.size - a.servers.size || (a.cc < b.cc ? -1 : 1));
})();
const NAMED = COUNTRIES.filter(c => c.cc);
const byCountry = NAMED.length > 1 || (FOCUS && NAMED.length > 0);
const PER = 10, countryPages = c => Math.max(1, Math.ceil(c.rows.length / PER));
const inFocus = FOCUS ? (COUNTRIES.find(c => c.cc === FOCUS) || null) : null;
const focusFindings = inFocus ? findings.filter(f => f.country === FOCUS) : [];
const focusAsk = inFocus ? CARDS.filter(a => a.country === FOCUS && ["CRITICAL", "HIGH"].includes(a.sev)).slice(0, 6) : [];
if (byCountry) {
  TOTAL += Math.ceil(COUNTRIES.length / 16);                           // the overview
  TOTAL += COUNTRIES.reduce((n, c) => n + countryPages(c), 0);         // the lists
  if (inFocus) TOTAL += 1 + focusFindings.length + focusAsk.length;    // divider + its cards
}
// A finding of the chosen country has its card in that chapter. The rest keeps the order by severity.
const restBySev = Object.fromEntries(order.map(sev => [sev, bySev[sev].filter(f => !(byCountry && inFocus && f.country === FOCUS))]));
for (const sev of order) {
  if (!restBySev[sev].length) continue;
  if (sev === "LOW") TOTAL += 2;                 // divider + ONE combined LOW slide
  else TOTAL += 1 + restBySev[sev].length;           // divider + N cards
}
if (strengths.length) TOTAL += 1;
if (mitigation.length) TOTAL += 1;
TOTAL += 2; // caveats & confidence + next seven days

// ---------- helpers (copied from VIP builder) ----------
function corner(slide, color = C.black, size = 18) {
  BRAND.mark(slide, { x: 7.85, y: 0.18, w: 2.05, h: 0.32, fontSize: 13, fontFace: FA, color: color });
}
function bigChevrons(slide, opts = {}) {
  const x = opts.x ?? 0.5, w = opts.w ?? 9.0, yStart = opts.yStart ?? 0.20;
  const triH = opts.triH ?? 1.55, gap = opts.gap ?? 0.30, color = opts.color || C.white;
  for (let i = 0; i < 3; i++) {
    slide.addShape(pres.shapes.ISOSCELES_TRIANGLE, {
      x, y: yStart + i * (triH + gap), w, h: triH, fill: { color }, line: { type: "none" } });
  }
}
function tracer(slide, color = C.tealDark) {
  for (let i = 0; i < 3; i++) {
    slide.addShape(pres.shapes.RIGHT_TRIANGLE, { x: 8.30 + i * 0.14, y: 5.34, w: 0.11, h: 0.16,
      fill: { color }, line: { type: "none" }, rotate: 90 });
  }
  slide.addText(RAQUO + RAQUO + " " + pageNum + "/" + TOTAL, { x: 8.62, y: 5.28, w: 1.23, h: 0.28,
    fontSize: 9, fontFace: FB, color, bold: true, align: "right", valign: "middle", margin: 0 });
}
// FIT TEXT TO ITS BOX. The enrichment contract asks for 3 full sentences of `why` and rich
// WHY-COLT/WHAT-YOU-GET/HOW remediation bodies (~400 chars each), but these boxes were sized for
// one short line. The result was text running THROUGH the footer and through the next remediation
// row — "the text is slipping". Capacity is deterministic: ~0.5*pt per character wide,
// ~1.25*pt per line high, 72pt to the inch. Compute it, then trim on a word boundary.
function fitText(t, wIn, hIn, pt) {
  t = String(t == null ? "" : t).trim();
  if (!t) return t;
  const perLine = Math.max(8, Math.floor((wIn * 72) / (pt * 0.5)));
  const lines   = Math.max(1, Math.floor((hIn * 72) / (pt * 1.25)));
  const max     = perLine * lines;
  if (t.length <= max) return t;
  let cut = t.slice(0, max - 1);
  const sp = cut.lastIndexOf(" ");
  if (sp > max * 0.6) cut = cut.slice(0, sp);      // never break mid-word
  return cut.replace(/[\s,;:.\u2014-]+$/, "") + "\u2026";
}

function footer(slide) {
  slide.addText("INTERNAL " + EMDASH + " CONFIDENTIAL " + MIDDOT + " NOT FOR EXTERNAL DISTRIBUTION", {
    x: 0.4, y: 5.32, w: 6.4, h: 0.22, fontSize: 7.5, fontFace: FB, color: C.inkMuted,
    charSpacing: 2, valign: "middle", margin: 0 });
}
function pageHeader(slide, eyebrow, title) {
  slide.addText(String(eyebrow || "").toUpperCase(), { x: 0.4, y: 0.22, w: 8.4, h: 0.22,
    fontSize: 9, fontFace: FB, color: C.teal, charSpacing: 3, bold: true, margin: 0 });
  slide.addText(String(title || ""), { x: 0.4, y: 0.44, w: 8.5, h: 0.80,
    fontSize: 18, fontFace: FH, color: C.tealDark, bold: true, valign: "top", margin: 0 });
  corner(slide, C.tealDark, 16);
}
function sevBadge(slide, sev, x, y, w = 1.05) {
  const map = { CRITICAL: [C.crit, C.white], HIGH: [C.high, C.white],
    MEDIUM: [C.med, C.black], LOW: [C.low, C.white] };
  const [bg, fg] = map[sev] || map.LOW;
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h: 0.28, fill: { color: bg }, line: { type: "none" } });
  slide.addText(sev, { x, y, w, h: 0.28, fontSize: 10, fontFace: FB, color: fg, bold: true,
    align: "center", valign: "middle", charSpacing: 2, margin: 0 });
}
function pill(slide, text, x, y, w, bg, fg) {
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h: 0.25, fill: { color: bg }, line: { type: "none" } });
  slide.addText(text, { x, y, w, h: 0.25, fontSize: 8, fontFace: FB, color: fg, bold: true,
    align: "center", valign: "middle", charSpacing: 1, margin: 0 });
}
function evidenceBlock(slide, lines, x, y, w, h) {
  lines = (lines && lines.length) ? lines : ["(no evidence recorded)"];
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: C.evidenceBg }, line: { type: "none" } });
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w: 0.04, h, fill: { color: C.teal }, line: { type: "none" } });
  slide.addText(lines.map((l, i) => ({ text: l, options: {
    breakLine: i < lines.length - 1, fontSize: 7.2, fontFace: FM, color: C.evidenceInk } })),
    { x: x + 0.12, y: y + 0.05, w: w - 0.18, h: h - 0.10, valign: "top", margin: 0 });
}
function contentBg(slide) { slide.background = { color: C.white }; }

// content() factory: a blank branded content slide
function content(eyebrow, title) {
  pageNum++;
  const s = pres.addSlide();
  contentBg(s);
  pageHeader(s, eyebrow, title);
  return s;
}

// drawTable(): branded table with teal-dark header + divider borders
function drawTable(slide, rows, opts) {
  slide.addTable(rows, Object.assign({
    border: { type: "solid", color: C.divider, pt: 0.5 },
    fontFace: FB, color: C.ink, valign: "middle", align: "left",
  }, opts));
}

// ===================================================================
// SLIDE 1 -- TITLE  (HUGE company name in Arial Black, eyebrow, 3 white
//   chevrons bleeding off the right edge, `colt` wordmark, gold accent
//   square, 4-field footer strip PREPARED / FOR / DATA SOURCE / STATUS)
// ===================================================================
(function title() {
  pageNum++;
  const s = pres.addSlide();
  s.background = { color: C.teal };
  bigChevrons(s, { x: 5.95, w: 5.0, yStart: 0.05, triH: 1.95, gap: 0.06, color: C.white });
  corner(s, C.black, 22);
  s.addText("HERKOS FINDINGS", { x: 0.5, y: 1.20, w: 7.5, h: 0.3,
    fontSize: 11, fontFace: FA, color: C.black, bold: true, charSpacing: 3, margin: 0 });
  // COVER TITLE SIZE IS ARITHMETIC (defect class 45). It was a flat 70pt: "Angola Cables - Angola
  // Cables" (29 chars) wrapped onto three lines and ran through the eyebrow, the subtitle and the
  // creed. 36pt Arial Black is ~0.36in per glyph, so ~22 characters fit the 8in box on ONE line;
  // longer names step down and may take two lines, which the 1.05in box holds at <=28pt. Over 60
  // characters the name is clamped: the cover names the company, the scope line carries the rest.
  const _co = (() => { const v = String(t.company || "Target");
                       return v.length > 60 ? v.slice(0, 59).trimEnd() + "\u2026" : v; })();
  const _coSize = _co.length <= 22 ? 36 : _co.length <= 34 ? 28 : 22;
  s.addText(_co, { x: 0.46, y: 1.55, w: 8, h: 1.05, valign: "middle",
    fontSize: _coSize, fontFace: FD, color: C.black, bold: true, margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.54, y: 2.78, w: 0.22, h: 0.22,
    fill: { color: C.med }, line: { type: "none" } });
  s.addText("External attack surface assessment " + MIDDOT + " Critical " + MIDDOT + " High " + MIDDOT + " Medium " + MIDDOT + " Low",
    { x: 0.9, y: 2.74, w: 8.2, h: 0.3, fontSize: 13, fontFace: FA, color: C.black, bold: true, margin: 0 });
  s.addText(t.date || new Date().toISOString().slice(0, 10), { x: 0.5, y: 3.95, w: 4, h: 0.3,
    fontSize: 14, fontFace: FA, color: C.black, bold: true, margin: 0 });
  CREED.draw(pres, s, { y: 3.16, color: C.black, accent: C.white, fontFace: FB });
  // 4-field footer metadata strip
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 4.75, w: 10, h: 0.875,
    fill: { color: C.black }, line: { type: "none" } });
  // CLAMP. The title-slide footer boxes are 1.6-3.1in wide; target.scope is engine-supplied and
  // once carried a whole corporate group's 144 domains (~4,000 chars), which rendered as a solid
  // block of overlapping glyphs. _scope_line() now summarises upstream, but the RENDERER must not
  // depend on its input being sane — clamp here too. Guarded by test_deck_quality.py.
  const clamp = (v, n) => { const s = String(v == null ? "" : v);
                            return s.length > n ? s.slice(0, n - 1).trimEnd() + "\u2026" : s; };
  const meta = [
    ["PREPARED", "S4Biz Group"],
    ["FOR", clamp(t.audience || "Internal " + EMDASH + " S4Biz Group", 110)],
    ["DATA SOURCE", clamp(t.scope || "Public scan data, certificates, DNS, BGP", 190)],
    ["STATUS", (t.audit && t.audit.verdict === "unaudited") ? "NOT AUDITED " + EMDASH + " a person must check it first"
                                                            : "INTERNAL " + EMDASH + " CONFIDENTIAL"],
  ];
  let mx = 0.5;
  meta.forEach(([k, v], i) => {
    const w = (i === 1 || i === 2) ? 3.1 : 1.6;
    s.addText([{ text: k + "\n", options: { fontSize: 8, color: C.teal, bold: true, charSpacing: 2 } },
      { text: String(v), options: { fontSize: 8.5, color: C.white } }],
      { x: mx, y: 4.83, w, h: 0.72, fontFace: FB, valign: "middle", margin: 0 });
    mx += w + 0.05;
  });
  for (let i = 0; i < 3; i++) s.addShape(pres.shapes.RIGHT_TRIANGLE,
    { x: 8.30 + i * 0.14, y: 4.40, w: 0.11, h: 0.16, fill: { color: C.black }, line: { type: "none" }, rotate: 90 });
  s.addText("1 / " + TOTAL, { x: 8.80, y: 4.34, w: 1.05, h: 0.28,
    fontSize: 9, fontFace: FB, color: C.black, bold: true, align: "right", margin: 0 });
})();

// ===================================================================
// SLIDE 2 -- EXECUTIVE SUMMARY  (severity count cards + exec_summary paragraph)
// ===================================================================
(function exec() {
  const nCrit = num(sum.critical), nHigh = num(sum.high),
    nMed = num(sum.medium), nLow = num(sum.low);
  const totalFindings = (nCrit + nHigh + nMed + nLow) || findings.length;
  const s = content("EXECUTIVE SUMMARY", "Exposure at a glance");

  const paraFallback = "Passive external reconnaissance of " + (t.company || "the target") + " surfaced "
      + totalFindings + " finding" + (totalFindings === 1 ? "" : "s")
      + " across the internet-facing estate. All items are observed from public sources (no active scanning); each is mapped to remediation and the relevant managed service.";
  // On a truncated recon the deterministic fallback must not describe the estate as complete;
  // the model gets the same fact through enrich.py and is instructed to state it.
  const partialLead = (sum.partial_estate && sum.partial_estate.statement)
    ? String(sum.partial_estate.statement).trim() + " " : "";
  const para = t.exec_summary && String(t.exec_summary).trim()
    ? String(t.exec_summary).trim()
    : partialLead + paraFallback;
  s.addText(para, { x: 0.4, y: 1.32, w: 9.3, h: 1.05, fontSize: 10, fontFace: FB,
    color: C.ink, valign: "top", margin: 0 });

  const cards = [[String(nCrit), "CRITICAL", C.crit], [String(nHigh), "HIGH", C.high],
    [String(nMed), "MEDIUM", C.med], [String(nLow), "LOW", C.low]];
  let cx = 0.4;
  cards.forEach(([n, l, col]) => {
    s.addShape(pres.shapes.RECTANGLE, { x: cx, y: 2.55, w: 2.18, h: 1.02, fill: { color: C.tealDark }, line: { type: "none" } });
    s.addShape(pres.shapes.RECTANGLE, { x: cx, y: 2.55, w: 2.18, h: 0.08, fill: { color: col }, line: { type: "none" } });
    s.addText(n, { x: cx, y: 2.66, w: 2.18, h: 0.62, fontSize: 34, fontFace: FH,
      color: col, bold: true, align: "center", valign: "middle", margin: 0 });
    s.addText(l, { x: cx, y: 3.24, w: 2.18, h: 0.28, fontSize: 9, fontFace: FB, color: C.white,
      bold: true, align: "center", charSpacing: 2, margin: 0 });
    cx += 2.38;
  });

  // WHEN THE SCANNER IS BLIND, REPORT THE ESTATE THE CUSTOMER'S OWN DNS PROVES.
  // ns03.ru shipped "0 UNIQUE IPS / 0 ASNS / 0 COUNTRIES" to a company with 12 live hostnames on
  // 4 addresses. Their DNS resolves those names; they requested a certificate for each. What was
  // zero is what SHODAN saw -- the estate is SNI-only and filters scanners, which the playbook
  // documents as the normal outcome on this shape of target. Telling a customer they have no
  // internet presence is both false and the most damaging sentence this deck can print.
  const blind = !!sum.scanner_blind;
  const stats = blind
    ? [["hosts (DNS)", sum.dns_hosts], ["addresses", sum.dns_addresses],
       ["scanner records", sum.unique_ips], ["dropped FPs", sum.dropped_false_positives]]
    : [["unique IPs", sum.unique_ips], ["ASNs", sum.asns],
       ["countries", sum.countries], ["dropped FPs", sum.dropped_false_positives]];
  let sx = 0.4;
  stats.forEach(([l, n]) => {
    s.addText(n == null ? EMDASH : String(n), { x: sx, y: 3.80, w: 2.18, h: 0.46,
      fontSize: 22, fontFace: FH, bold: true, color: C.ink, align: "center", margin: 0 });
    s.addText(l.toUpperCase(), { x: sx, y: 4.24, w: 2.18, h: 0.24, fontSize: 8, fontFace: FB,
      color: C.inkMuted, align: "center", charSpacing: 1, margin: 0 });
    sx += 2.38;
  });

  // PARTIAL ESTATE (caixabank.es, 2026-09-30). When the recon wall-clock budget stopped the sweep,
  // the engine records it in summary.partial_estate and this banner REPLACES the passive-only
  // strip with the statement, in the same box (layout arithmetic unchanged). The sentences are
  // rendered as separate runs so deck_i18n can translate each by pattern. A partial estate must
  // never read as "nothing else is exposed": absence of evidence is never a finding.
  const partial = (sum.partial_estate && typeof sum.partial_estate === "object") ? sum.partial_estate : null;
  const partialSentences = partial ? asLines(partial.sentences).filter(x => x.trim()) : [];
  s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: 4.66, w: 9.3, h: 0.52, fill: { color: C.light }, line: { type: "none" } });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: 4.66, w: 0.07, h: 0.52, fill: { color: partial ? C.high : C.teal }, line: { type: "none" } });
  if (partial && partialSentences.length) {
    const runs = [{ text: "Partial estate.  ", options: { bold: true, color: C.high } }];
    partialSentences.forEach((x, i) => runs.push({ text: (i ? " " : "") + x, options: { color: C.ink } }));
    runs.push({ text: "  Passive only: every finding is observed from public sources.", options: { color: C.ink } });
    s.addText(runs, { x: 0.58, y: 4.70, w: 9.0, h: 0.44, fontSize: 8.2, fontFace: FB, valign: "middle", margin: 0 });
  } else {
    s.addText([{ text: "Passive only.  ", options: { bold: true, color: C.tealDark } },
      { text: "Every finding is observed from public sources (scan data, certificates, DNS, BGP) " + EMDASH + " visible is not vulnerable. Each maps to a remediation and the relevant managed service.", options: { color: C.ink } }],
      { x: 0.58, y: 4.70, w: 9.0, h: 0.44, fontSize: 8.6, fontFace: FB, valign: "middle", margin: 0 });
  }
  footer(s); tracer(s);
})();

// ===================================================================
// SLIDE 3 -- FINDINGS INDEX  (serif count header + severity-badged table,
//   columns [SEV | ID | FINDING | EVIDENCE ANCHOR], zebra rows)
// ===================================================================
(function index() {
  const nCrit = num(sum.critical), nHigh = num(sum.high),
    nMed = num(sum.medium), nLow = num(sum.low);
  const totalFindings = (nCrit + nHigh + nMed + nLow) || findings.length;
  const hdr = totalFindings + " findings " + MIDDOT + " " + nCrit + " critical " + MIDDOT + " "
    + nHigh + " high " + MIDDOT + " " + nMed + " medium " + MIDDOT + " " + nLow + " low";
  const sevFill = { CRITICAL: C.crit, HIGH: C.high, MEDIUM: C.med, LOW: C.low };
  const sevFg = { CRITICAL: C.white, HIGH: C.white, MEDIUM: C.black, LOW: C.white };
  const head = () => [[
    { text: "SEV", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "ID", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "FINDING", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "CVE / FAMILY", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "EVIDENCE ANCHOR", options: { fill: C.tealDark, color: C.white, bold: true } },
  ]];

  let zi = 0;
  INDEX_PAGES.forEach((page, p) => {
    // The eyebrow stays the EXACT dictionary key (a composed "FINDINGS INDEX 2/3" would stay
    // English in the DE/RU deck); the page counter is its own digits-only label.
    const s = content("FINDINGS INDEX", hdr);
    if (INDEX_PAGES.length > 1) {
      s.addText((p + 1) + " / " + INDEX_PAGES.length, { x: 8.5, y: 1.04, w: 1.2, h: 0.2,
        fontSize: 9, fontFace: FB, color: C.teal, bold: true, align: "right", margin: 0 });
    }
    const rows = head();
    const rowHs = [IDX.head];
    page.forEach(f => {
      const sev = (f.sev || "LOW").toUpperCase();
      const zebra = zi++ % 2 === 1 ? C.light : C.white;
      rows.push([
        { text: sev, options: { fill: sevFill[sev] || C.low, color: sevFg[sev] || C.white, bold: true, fontSize: 7.2, align: "center" } },
        { text: String(f.id || ""), options: { fill: zebra, bold: true, fontSize: IDX.fs } },
        { text: String(f.title || "Finding"), options: { fill: zebra, fontSize: IDX.fs } },
        { text: cveFamily(f), options: { fill: zebra, fontSize: IDX.fsMono, fontFace: FM, color: C.tealDark, bold: true } },
        { text: idxAnchor(f), options: { fill: zebra, fontSize: IDX.fsMono, fontFace: FM, color: C.inkMuted } },
      ]);
      rowHs.push(idxRowH(f));
    });
    if (!page.length) {
      rows.push([{ text: EMDASH, options: { align: "center" } },
        { text: "", options: {} },
        { text: "No findings recorded", options: {} },
        { text: EMDASH, options: {} },
        { text: EMDASH, options: {} }]);
      rowHs.push(0.30);
    }
    drawTable(s, rows, { x: 0.4, y: IDX.top, w: 9.3, colW: IDX.colW, rowH: rowHs });
    footer(s); tracer(s);
  });
})();

// ===================================================================
// METHODOLOGY & DATA SCOPE  (raw -> filtered host counts, filters, frameworks)
// ===================================================================
(function methodology() {
  const s = content("METHODOLOGY & DATA SCOPE", "How this surface was measured " + EMDASH + " passive, filtered, framework-mapped");
  const raw = num(sum.records);
  const filt = num(sum.unique_ips);
  const dropped = num(sum.dropped_false_positives);
  // funnel stat tiles: raw host-records -> filtered unique IPs -> findings
  const nF = findings.length;
  const tiles = [
    [raw ? String(raw) : EMDASH, "RAW HOST RECORDS", "scan records before filtering", C.inkMuted],
    (sum.scanner_blind
      ? [String(sum.dns_hosts || 0), "HOSTS FROM DNS + CT",
         "scanner saw none: SNI-only / filtered", C.tealDark]
      : [filt ? String(filt) : EMDASH, "FILTERED UNIQUE IPs",
         (sum.partial_estate ? "partial: recon stopped at time budget" : "after CDN/carrier + FP removal"),
         sum.partial_estate ? C.high : C.tealDark]),
    [dropped ? String(dropped) : "0", "DROPPED FALSE-POS", "carrier / CDN / noise removed", C.high],
    [String(nF), "FINDINGS RAISED", "mapped to severity + remediation", C.crit],
  ];
  let tx = 0.4; const tw = 2.24, tg = 0.18;
  tiles.forEach(([n, l, sub, col]) => {
    s.addShape(pres.shapes.RECTANGLE, { x: tx, y: 1.34, w: tw, h: 1.16, fill: { color: C.light }, line: { type: "none" } });
    s.addShape(pres.shapes.RECTANGLE, { x: tx, y: 1.34, w: tw, h: 0.08, fill: { color: col }, line: { type: "none" } });
    s.addText(String(n), { x: tx, y: 1.46, w: tw, h: 0.5, fontSize: 26, fontFace: FH, bold: true, color: col, align: "center", valign: "middle", margin: 0 });
    s.addText(l, { x: tx, y: 1.98, w: tw, h: 0.22, fontSize: 8, fontFace: FB, bold: true, color: C.ink, align: "center", charSpacing: 1, margin: 0 });
    s.addText(sub, { x: tx + 0.08, y: 2.20, w: tw - 0.16, h: 0.26, fontSize: 7, fontFace: FB, color: C.inkMuted, align: "center", valign: "top", margin: 0 });
    tx += tw + tg;
  });
  // filters + frameworks columns
  s.addText("FILTERS APPLIED", { x: 0.4, y: 2.70, w: 4.6, h: 0.22, fontSize: 9, fontFace: FB, bold: true, color: C.teal, charSpacing: 2, margin: 0 });
  const filters = (Array.isArray(t.filters) && t.filters.length) ? t.filters.map(String) : [
    "org / ASN / net scoping to the target estate",
    "CDN + carrier ASNs excluded (shared infra, not target)",
    "CRITICAL-severity elevation on KEV / exposed data-tier",
    "dedup by IP:port; false-positive banners dropped",
    "passive only " + EMDASH + " public sources, no active scanning",
  ];
  s.addText(filters.map((x, i) => ({ text: x, options: { breakLine: i < filters.length - 1, fontSize: 8.4, fontFace: FB, color: C.ink, bullet: { code: "2022", indent: 10 } } })),
    { x: 0.4, y: 2.92, w: 4.6, h: 1.9, valign: "top", margin: 0, paraSpaceAfter: 3 });
  s.addText("FRAMEWORKS MAPPED", { x: 5.15, y: 2.70, w: 4.6, h: 0.22, fontSize: 9, fontFace: FB, bold: true, color: C.teal, charSpacing: 2, margin: 0 });
  // FRAMEWORKS ARE BOUND TO JURISDICTION (adpolice.gov.ae, 2026-08 — the THIRD recurrence).
  // This list was hardcoded to a German automotive supplier: it put TISAX and UNECE R155 (vehicle
  // type-approval) in front of a law firm, a telecoms reseller and finally the Abu Dhabi Police,
  // alongside NIS2 and GDPR — EU law that does not reach an Emirati police force at all. Citing the
  // wrong regulator is worse than citing none: it tells the reader the document was not written for
  // them. The regime set now follows the estate's own country, which the recon already knows.
  const cc = String((d.target && (d.target.country || d.target.cc)) || "").toUpperCase();
  const EU = ["AT","BE","BG","HR","CY","CZ","DK","EE","FI","FR","DE","GR","HU","IE","IT","LV",
              "LT","LU","MT","NL","PL","PT","RO","SK","SI","ES","SE"];
  let fw;
  if (cc === "AE") {
    fw = ["UAE Information Assurance Standards " + EMDASH + " NESA / TDRA baseline controls",
          "ADDA / ADSIC Abu Dhabi information-security policy",
          "ISO/IEC 27001 " + EMDASH + " control-objective mapping",
          "CISA KEV " + EMDASH + " known-exploited vulnerabilities"];
  } else if (cc === "GB" || cc === "UK") {
    fw = ["NCSC Cyber Essentials " + EMDASH + " baseline technical controls",
          "UK GDPR / DPA 2018 " + EMDASH + " security of processing",
          "ISO/IEC 27001 " + EMDASH + " control-objective mapping",
          "CISA KEV " + EMDASH + " known-exploited vulnerabilities"];
  } else if (cc === "CH") {
    fw = ["revFADP " + EMDASH + " Swiss data-protection security duty",
          "NCSC-CH minimum ICT standard",
          "ISO/IEC 27001 " + EMDASH + " control-objective mapping",
          "CISA KEV " + EMDASH + " known-exploited vulnerabilities"];
  } else if (cc === "CA") {
    // Canada. B-13 §3.2.4 is quoted deliberately: it uses the words "minimizing its attack
    // surface", which is this deck's subject matter, so the mapping is direct rather than
    // rhetorical. PIPEDA cl. 4.7 is the "shall" clause (4.7.2/4.7.3 are "should" and are NOT
    // enforceable). The CCSPA is NOT listed: Part 2 is not in force and Schedule 2 is empty, so
    // citing it as an applicable framework would be the exact error the reference forbids.
    fw = ["OSFI B-13 §3.2.4 " + EMDASH + " minimize the external attack surface",
          "OSFI B-13 §3.2.6 / §3.1.3 " + EMDASH + " vulnerability identification and remediation",
          "OSFI E-21 " + EMDASH + " operational resilience (full adherence 1 Sep 2026)",
          "PIPEDA Sch. 1 cl. 4.7 " + EMDASH + " security safeguards",
          "CISA KEV " + EMDASH + " known-exploited vulnerabilities"];
  } else if (EU.indexOf(cc) >= 0) {
    // UNKNOWN IS NOT THE EU (aminagroup.com, 2026-08). This branch used to read `!cc || EU...`, so a
    // country the engine had DELIBERATELY refused to determine was treated as an EU member and the
    // deck cited NIS2 Art. 21 and GDPR Art. 32. AMINA is a Swiss bank: NIS2 does not apply in
    // Switzerland at all. Having just fixed the engine to stop adopting the hoster's country, the
    // deck then supplied the wrong jurisdiction anyway from the empty value. An unknown country now
    // falls through to the jurisdiction-neutral set below, which is the honest answer.
    fw = ["NIS2 Art. 21 " + EMDASH + " risk-management measures",
          "GDPR Art. 32 " + EMDASH + " security of processing",
          "ISO/IEC 27001 " + EMDASH + " control-objective mapping",
          "CISA KEV " + EMDASH + " known-exploited vulnerabilities"];
    if (cc === "DE") fw.splice(2, 0, "BSI TR-02102 " + EMDASH + " crypto / TLS baselines (DE)");
  } else {
    fw = ["ISO/IEC 27001 " + EMDASH + " control-objective mapping",
          "NIST CSF 2.0 " + EMDASH + " identify / protect / detect",
          "CISA KEV " + EMDASH + " known-exploited vulnerabilities"];
  }
  s.addText(fw.map((x, i) => ({ text: x, options: { breakLine: i < fw.length - 1, fontSize: 8.4, fontFace: FB, color: C.ink, bullet: { code: "2022", indent: 10 } } })),
    { x: 5.15, y: 2.92, w: 4.6, h: 1.9, valign: "top", margin: 0, paraSpaceAfter: 3 });
  s.addText("Network facts: RIPEstat, PeeringDB, RouteViews (www.routeviews.org, CC BY 4.0), CAIDA AS Rank, IPtoASN.", { x: 0.4, y: 4.68, w: 9.3, h: 0.15, fontSize: 7, fontFace: FB, color: C.inkMuted, margin: 0 });   // the licence of RouteViews asks for it
  s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: 4.86, w: 9.3, h: 0.42, fill: { color: C.light }, line: { type: "none" } });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: 4.86, w: 0.07, h: 0.42, fill: { color: C.teal }, line: { type: "none" } });
  s.addText([{ text: "Passive, non-intrusive.  ", options: { bold: true, color: C.tealDark } },
    { text: "Every finding derives from public sources (scan data, certificates, DNS, BGP) and the public website. No scan, no login, no attack. Visible is not the same as vulnerable.", options: { color: C.ink } }],
    { x: 0.58, y: 4.86, w: 9.0, h: 0.42, fontSize: 8.4, fontFace: FB, valign: "middle", margin: 0 });
  footer(s); tracer(s);
})();

// ===================================================================
// ASSET INVENTORY  (stat tiles + operator / ASN / country / role / host-count table)
// ===================================================================
// A country cell must stay readable in a ~1.1in column: 21 joined codes truncate mid-word
// ("AT,AU,BE,CH,DE,DK,ES,FI,FR,GB,HK,I"). Show three and count the rest.
function ccCell(v) {
  const cc = String(v || "").split(/[,\s]+/).filter(Boolean);
  if (!cc.length) return EMDASH;
  if (cc.length <= 3) return cc.join(", ");
  return cc.slice(0, 3).join(", ") + " +" + (cc.length - 3);
}

(function inventory() {
  if (!Array.isArray(sum.inventory) || !sum.inventory.length) return;
  const inv = sum.inventory;
  const s = content("ASSET INVENTORY", "The internet-facing estate " + EMDASH + " by operator, ASN, country and role");
  const totalHosts = inv.reduce((a, r) => a + num(r.hosts), 0);
  const nAsn = new Set(inv.map(r => r.asn).filter(Boolean)).size;
  // COUNTRY COUNT. Each inventory row stores its countries as a COMMA-JOINED STRING
  // ("AT,AU,BE,CH,..."), so counting distinct strings gave 1 for a 21-country estate while the
  // executive summary — computed from the real set — said 21. Prefer the authoritative number the
  // engine already published (sum.countries) and only derive it when that is missing; when we do
  // derive it, split the cell first.
  const nCountry = num(sum.countries) ||
    new Set(inv.flatMap(r => String(r.country || "").split(/[,\s]+/)).filter(c => c && c !== EMDASH)).size;
  // KNOWN BUT NOT SCANNED. Addresses the engine resolved from the customer's own DNS, attributed
  // to them and pinned, for which Shodan holds no host record.
  //
  // THE DEFECT THIS FIXES (mitrelli.com, 2026-10-27). That run pinned 19 addresses, including
  // 3cx.mitrelli.com on 213.8.178.20 and staging.mitrelli.com on 31.171.250.237. Five of them had
  // Shodan records, so the deck said "5 HOSTS" and the reader concluded the estate was five hosts.
  // The other fourteen were correctly withheld from the FINDINGS - "absence of evidence is never a
  // finding", and Shodan not having scanned a host says nothing about that host - and then
  // withheld from the INVENTORY as well, which is a different claim entirely. We knew those
  // addresses existed. Hiding an asset because we cannot say anything bad about it is the opposite
  // of the rule it was derived from. They are listed here, separately, with no severity attached.
  // READ THE SHAPE, DO NOT ASSUME IT (class 36, and I assumed it). run_assessment.py writes this
  // under `target.owned`, beside the other ownership evidence; the first version of this block
  // read `target.resolved_no_service`, which is empty on every real run. The unit test passed
  // because its fixture used the same wrong path I had assumed, so it tested my assumption rather
  // than the engine's output, and the mitrelli rerun shipped with KNOWN ADDRESSES = SCANNED HOSTS
  // and no block at all. clarify.py already read both spellings; the deck now does too.
  const owned = (t && typeof t.owned === "object" && t.owned) ? t.owned : {};
  const rawUnscanned = Array.isArray(owned.resolved_no_service) ? owned.resolved_no_service
                     : (Array.isArray(t.resolved_no_service) ? t.resolved_no_service : []);
  const unscanned = rawUnscanned.filter(x => x && (x.name || x.ip));
  // Addresses where Shodan DOES show an open port and the attribution gate could not tie it to
  // this customer. A different answer from "no scan record", and the one worth acting on.
  const unattr = (Array.isArray(owned.resolved_unattributable) ? owned.resolved_unattributable : [])
    .filter(x => x && (x.name || x.ip));
  const tiles = [[String(totalHosts), "SCANNED HOSTS"],
                 [String(totalHosts + unscanned.length), "KNOWN ADDRESSES"],
                 [String(nAsn), "ASNs"], [String(nCountry), "COUNTRIES"]];
  let tx = 0.4; const tw = 2.24, tg = 0.18;
  tiles.forEach(([n, l]) => {
    s.addShape(pres.shapes.RECTANGLE, { x: tx, y: 1.34, w: tw, h: 0.9, fill: { color: C.tealDark }, line: { type: "none" } });
    s.addText(n, { x: tx, y: 1.42, w: tw, h: 0.52, fontSize: 28, fontFace: FH, bold: true, color: C.teal, align: "center", valign: "middle", margin: 0 });
    s.addText(l, { x: tx, y: 1.96, w: tw, h: 0.24, fontSize: 8, fontFace: FB, bold: true, color: C.white, align: "center", charSpacing: 2, margin: 0 });
    tx += tw + tg;
  });
  const hopt = { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.6 };
  const rows = [[
    { text: "OPERATOR / HOLDER", options: hopt }, { text: "ASN", options: hopt },
    { text: "COUNTRY", options: hopt }, { text: "ROLE", options: hopt }, { text: "HOSTS", options: hopt },
  ]];
  // Fewer operator rows when there is a second block to fit under them: a table that runs to the
  // footer and a note nobody can read is worse than naming eight operators and counting the rest.
  const maxOps = unscanned.length ? 8 : 12;
  inv.slice(0, maxOps).forEach((r, i) => {
    const zebra = i % 2 === 1 ? C.light : C.white;
    rows.push([
      { text: String(r.holder || r.operator || EMDASH), options: { fill: zebra, fontSize: 7.6, color: C.tealDark, bold: true } },
      { text: String(r.asn || EMDASH), options: { fill: zebra, fontSize: 7.4, fontFace: FM } },
      { text: ccCell(r.country), options: { fill: zebra, fontSize: 7.4, align: "center" } },
      { text: String(r.role || "hosting / edge"), options: { fill: zebra, fontSize: 7.4, color: C.inkMuted } },
      { text: String(r.hosts == null ? EMDASH : r.hosts), options: { fill: zebra, fontSize: 7.6, fontFace: FM, bold: true, align: "center" } },
    ]);
  });
  const rowH = Math.max(0.22, Math.min(0.34, 2.6 / Math.max(rows.length, 1)));
  drawTable(s, rows, { x: 0.4, y: 2.44, w: 9.3, colW: [3.5, 1.6, 1.2, 2.0, 1.0], rowH });

  if (unscanned.length) {
    if (inv.length > maxOps) {
      s.addText("+" + (inv.length - maxOps) + " more operator(s) not shown",
        { x: 0.4, y: 2.44 + rows.length * rowH + 0.02, w: 9.3, h: 0.18, fontSize: 7,
          fontFace: FB, color: C.inkMuted, margin: 0 });
    }
    const y0 = 2.44 + rows.length * rowH + 0.26;
    s.addText("KNOWN ADDRESSES WITH NO SCAN RECORD", { x: 0.4, y: y0, w: 9.3, h: 0.2,
      fontSize: 8, fontFace: FB, bold: true, color: C.tealDark, charSpacing: 1.4, margin: 0 });
    s.addText(unscanned.length + " address(es) resolved from the customer's own DNS and attributed "
      + "to them, for which we hold no scan record. No service is claimed for these and no finding is "
      + "raised: a missing scan record says nothing about what runs there. They are listed because "
      + "they are part of the estate.",
      { x: 0.4, y: y0 + 0.2, w: 9.3, h: 0.42, fontSize: 7.6, fontFace: FB, color: C.inkMuted,
        margin: 0, valign: "top" });
    const shown = unscanned.slice(0, 8)
      .map(u => String(u.name || u.ip) + (u.name && u.ip ? "  " + u.ip : ""));
    s.addText(shown.join("     " + RAQUO + "  ")
      + (unscanned.length > shown.length ? "     +" + (unscanned.length - shown.length) + " more" : ""),
      { x: 0.4, y: y0 + 0.62, w: 9.3, h: 0.46, fontSize: 7.4, fontFace: FM, color: C.tealDark,
        margin: 0, valign: "top" });
  }

  if (unattr.length) {
    const y1 = 2.44 + rows.length * rowH + (unscanned.length ? 1.34 : 0.26);
    s.addText("OPEN PORTS WE COULD NOT ATTRIBUTE TO YOU", { x: 0.4, y: y1, w: 9.3, h: 0.2,
      fontSize: 8, fontFace: FB, bold: true, color: C.red || C.tealDark, charSpacing: 1.4,
      margin: 0 });
    // NO PROMISE THE ENGINE CANNOT KEEP. This block first said "confirm ownership and each
    // becomes a finding on the next run". It would not: an operator `--pin` lands in the same
    // set as an auto-resolved pin, and the attribution gate deliberately refuses both for a
    // nameless record. Honouring an operator's assertion differently from a DNS lookup is the
    // right next change; until it exists, this says what is true.
    s.addText(unattr.length + " name(s) in your DNS resolve to an address where a service IS "
      + "visible, on infrastructure that carries no identity of yours. We do not claim these as "
      + "yours, because a name can point at an address somebody else owns. Each is a question "
      + "for you rather than a finding about you.",
      { x: 0.4, y: y1 + 0.2, w: 9.3, h: 0.4, fontSize: 7.6, fontFace: FB, color: C.inkMuted,
        margin: 0, valign: "top" });
    s.addText(unattr.slice(0, 6)
      .map(u => String(u.name || u.ip) + "  " + String(u.ip || "")
                + (u.ports ? "  port " + u.ports : "")).join("     " + RAQUO + "  "),
      { x: 0.4, y: y1 + 0.58, w: 9.3, h: 0.3, fontSize: 7.4, fontFace: FM, color: C.tealDark,
        margin: 0, valign: "top" });
  }
  footer(s); tracer(s);
})();

// ===================================================================
// OWNER TO CONFIRM  (questions, never findings)
// ===================================================================
(function ownerToConfirm() {
  if (!hasAsk) return;
  const s = content("OWNER TO CONFIRM", "Questions only you can answer");
  s.addText("These are not findings and are not counted. Something ties each of them to your estate, nothing on them names the owner. A yes turns them into findings on the next run.",
    { x: 0.4, y: 1.24, w: 9.3, h: 0.36, fontSize: 9, fontFace: FB, color: C.inkMuted, margin: 0, valign: "top" });
  const hopt = { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.8 };
  const rows = [["SERVER", "PORTS", "IF IT IS YOURS", "WHY WE ASK"].map(x => ({ text: x, options: hopt }))];
  ASK.slice(0, 7).forEach((a, i) => {
    const z = i % 2 ? C.light : C.white, w = a.why;
    const card = CARDS.find(q => asLines(q.hosts).includes(a.ip));
    const why = w.old_name ? "Old name in scan data: " + w.old_name
      : "Same block as " + (Array.isArray(w.confirmed_neighbours) ? w.confirmed_neighbours : []).slice(0, 2).join(", ")
        + (w.cn ? "; certificate " + String(w.cn).slice(0, 28) : "");
    rows.push([{ text: a.ip, options: { fill: z, fontFace: FM, fontSize: 7.8, bold: true } },
      { text: a.ports.slice(0, 8).join(", "), options: { fill: z, fontFace: FM, fontSize: 7.6 } },
      { text: String(a.sev), options: { fill: z, fontSize: 7.8, bold: true, color: a.sev === "CRITICAL" ? C.crit : C.ink } },
      { text: (card ? [{ text: String(card.title).replace(/ \(\d+ hosts?\)$/, ""), options: { bold: true } }, { text: ". " }] : []).concat([{ text: why }]), options: { fill: z, fontSize: 7.4 } }]);
  });
  let y = 1.68;
  if (ASK.length) {
    drawTable(s, rows, { x: 0.4, y, w: 9.3, colW: [1.5, 1.9, 1.3, 4.6], rowH: 0.24 });
    y += rows.length * 0.36 + 0.1;
    if (ASK.length > 7) { s.addText("+" + (ASK.length - 7) + " more in the data file", { x: 0.4, y, w: 9.3, h: 0.18, fontSize: 7.4, fontFace: FB, color: C.inkMuted, margin: 0 }); y += 0.22; }
  }
  if (CANDS.length) {
    s.addText("DOMAINS THAT MAY BELONG TO YOU", { x: 0.4, y, w: 9.3, h: 0.2, fontSize: 8, fontFace: FB, bold: true, color: C.tealDark, charSpacing: 1.4, margin: 0 });
    s.addText(CANDS.slice(0, 12).map(c => c.domain).join("   " + MIDDOT + "   "), { x: 0.4, y: y + 0.2, w: 9.3, h: 0.34, fontSize: 8, fontFace: FM, color: C.ink, margin: 0, valign: "top" });
    y += 0.6;
  }
  if (CUTS.length && y < 4.9) {
    s.addText("LISTS THAT WERE NOT READ TO THE END", { x: 0.4, y, w: 9.3, h: 0.2, fontSize: 8, fontFace: FB, bold: true, color: C.tealDark, charSpacing: 1.4, margin: 0 });
    s.addText(CUTS.slice(0, 3).map(c => String(c.source) + ": " + c.kept + " / " + c.found).join("   " + MIDDOT + "   "),
      { x: 0.4, y: y + 0.2, w: 9.3, h: 0.3, fontSize: 8, fontFace: FB, color: C.ink, margin: 0, valign: "top" });
  }
  footer(s); tracer(s);
})();

// ===================================================================
// THE WORLD'S CURRENT PROBLEMS, SEEN IN THIS ESTATE
// ===================================================================
(function radarSlide() {
  if (!RADAR.length) return;
  const s = content("IN THE NEWS, AND IN YOUR ESTATE", "Flaws attackers use now that concern you");
  s.addText("Each of these flaws is on an official list of flaws used in real attacks. Next to it: why it concerns you, and what to do.",
    { x: 0.4, y: 1.24, w: 9.3, h: 0.3, fontSize: 9, fontFace: FB, color: C.inkMuted, margin: 0, valign: "top" });
  const hopt = { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.8 };
  const rows = [["FLAW", "WHERE", "WHY IT CONCERNS YOU", "WHAT YOU NEED TO DO"].map(x => ({ text: x, options: hopt }))];
  RADAR.slice(0, 4).forEach((r, i) => {
    const z = i % 2 ? C.light : C.white;
    const link = /^https:\/\//.test(String(r.link || "")) ? String(r.link) : "https://nvd.nist.gov/vuln/detail/" + r.cve;
    rows.push([
      { text: [{ text: String(r.name).slice(0, 44), options: { bold: true, breakLine: true } }, { text: r.cve, options: { fontFace: FM, breakLine: true, hyperlink: { url: link } } },
               { text: String(r.since) }], options: { fill: z, fontSize: 7.8 } },
      { text: r.hosts.slice(0, 3).join("\n") + (r.hosts.length > 3 ? "\n+" + (r.hosts.length - 3) : ""), options: { fill: z, fontFace: FM, fontSize: 7.4 } },
      { text: String(r.because), options: { fill: z, fontSize: 7.8, bold: r.level !== "product", color: r.level !== "product" ? C.crit : C.ink } },
      { text: String(r.do), options: { fill: z, fontSize: 7.8 } }]);
  });
  drawTable(s, rows, { x: 0.4, y: 1.6, w: 9.3, colW: [2.3, 1.3, 2.4, 3.3], rowH: [0.24].concat(rows.slice(1).map(() => 0.56)) });
  if (RADAR.length > 4) s.addText("+" + (RADAR.length - 4) + " more in the data file", { x: 0.4, y: 4.4, w: 9.3, h: 0.16, fontSize: 7.4, fontFace: FB, color: C.inkMuted, margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: 4.6, w: 9.3, h: 0.42, fill: { color: C.light }, line: { type: "none" } });
  s.addText(String(RADAR[0].help || ""), { x: 0.55, y: 4.6, w: 9.0, h: 0.42, fontSize: 9, fontFace: FB, bold: true, color: C.tealDark, margin: 0, valign: "middle" });
  s.addText("Sources: CISA KEV, ENISA EUVD, FIRST EPSS, NIST NVD, BSI. Scan data: Shodan.", { x: 0.4, y: 5.05, w: 8, h: 0.16, fontSize: 7, fontFace: FB, color: C.inkMuted, margin: 0 });
  footer(s); tracer(s);
})();

// ===================================================================
// AI ATTACK AGENTS: WHAT THEY WOULD TRY FIRST HERE
// ===================================================================
(function agentsSlide() {
  if (!AGENTS.length) return;
  const s = content("AI ATTACK AGENTS", "What a program like ARTEX would try first at your company");
  s.addText("ARTEX and similar free programs let AI models attack without a pause. They use old tricks, only much faster. The FBI reports intruders with administrator rights in less than three hours.",
    { x: 0.4, y: 1.0, w: 9.3, h: 0.34, fontSize: 8.6, fontFace: FB, color: C.inkMuted, margin: 0, valign: "top" });
  const rows = [["WHAT IT DOES", "SEEN AT YOUR COMPANY", "HOW TO SPOT IT", "HOW TO PROTECT AND DEFLECT"].map(x => ({ text: x, options: { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.8 } }))];
  AGENTS.slice(0, 5).forEach((r, i) => {
    const z = i % 2 ? C.light : C.white, hs = Array.isArray(r.hosts) ? r.hosts.filter(Boolean).map(String) : [], ids = Array.isArray(r.findings) ? r.findings.filter(Boolean) : [];
    const seen = hs.slice(0, 2).map(h => ({ text: h.length > 24 ? h.slice(0, 23) + "\u2026" : h, options: { fontFace: FM, breakLine: true } }));
    if (hs.length > 2) seen.push({ text: "+" + (hs.length - 2) + "   ", options: { fontFace: FM } });
    if (ids.length) seen.push({ text: ids.slice(0, 5).join(", "), options: { bold: true, color: C.crit } });
    rows.push([
      { text: [{ text: String(r.name), options: { bold: true, breakLine: true } }, { text: String(r.does) }], options: { fill: z, fontSize: 7.4 } },
      { text: seen.length ? seen : [{ text: String(r.none), options: { color: C.inkMuted } }], options: { fill: z, fontSize: 7.2 } },
      { text: String(r.spot), options: { fill: z, fontSize: 7.4 } },
      { text: String(r.protect), options: { fill: z, fontSize: 7.4 } }]);
  });
  drawTable(s, rows, { x: 0.4, y: 1.36, w: 9.3, colW: [2.7, 1.8, 2.2, 2.6], margin: [0.02, 0.08, 0.02, 0.08], rowH: [0.22].concat(rows.slice(1).map(() => 0.58)) });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: 4.66, w: 9.3, h: 0.36, fill: { color: C.light }, line: { type: "none" } });
  s.addText("An order of work, not a verdict. Nothing here says that such a program attacked you.", { x: 0.55, y: 4.66, w: 9.0, h: 0.36, fontSize: 9, fontFace: FB, bold: true, color: C.tealDark, margin: 0, valign: "middle" });
  s.addText("Sources: FBI FLASH-20261113-001, Microsoft (25 Nov 2026), Shadowserver (25 Nov 2026). Servers: this report.", { x: 0.4, y: 5.08, w: 8, h: 0.16, fontSize: 7, fontFace: FB, color: C.inkMuted, margin: 0 });
  footer(s); tracer(s);
})();

// ===================================================================
// YOUR CLOUDS
// ===================================================================
(function cloudSlide() {
  if (!(CROWS.length || CGONE.length || CTHRU.length)) return;
  const s = content("YOUR CLOUDS", "Which clouds you use, and where they stand");
  s.addText("Read from your public names and from the address lists that the cloud providers publish. Nobody signed in anywhere.",
    { x: 0.4, y: 1.0, w: 9.3, h: 0.22, fontSize: 8.6, fontFace: FB, color: C.inkMuted, margin: 0, valign: "top" });
  const cut = (x, n) => { x = String(x); return x.length > n ? x.slice(0, n - 1) + "\u2026" : x; };
  const rows = [["CLOUD", "COUNTRY AND REGION", "USED FOR", "SEEN ON"].map(x => ({ text: x, options: { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.8 } }))];
  const most = CGONE.length ? 5 : 7;
  CROWS.slice(0, most).forEach((r, i) => {
    const z = i % 2 ? C.light : C.white, list = k => (Array.isArray(r[k]) ? r[k].filter(Boolean) : []);
    const regs = list("regions"), lands = list("countries").map(countryName), svc = list("services"), seen = list("names").concat(list("names").length ? [] : list("hosts"));
    const sv = []; svc.slice(0, 4).forEach((x, j) => { if (j) sv.push({ text: ", " }); sv.push({ text: String(x) }); });
    const on = seen.slice(0, 2).map(h => ({ text: cut(h, 38), options: { fontFace: FM, breakLine: true } }));
    if (seen.length > 2) on.push({ text: "+" + (seen.length - 2), options: { fontFace: FM } });
    rows.push([
      { text: [{ text: String(r.name), options: { bold: true, breakLine: r.kind === "neo" } }].concat(r.kind === "neo" ? [{ text: "Cloud for AI" }] : []), options: { fill: z, fontSize: 8 } },
      { text: regs.length ? [{ text: cut(lands.slice(0, 4).join(", ") || "\u2013", 44), options: { bold: true, breakLine: true } }, { text: cut(regs.slice(0, 3).join(", "), 44), options: { fontFace: FM } }] : [{ text: "Not visible from outside", options: { color: C.inkMuted } }], options: { fill: z, fontSize: 7.6 } },
      { text: sv.length ? sv : [{ text: "Not visible from outside", options: { color: C.inkMuted } }], options: { fill: z, fontSize: 7.6 } },
      { text: on, options: { fill: z, fontSize: 7.2 } }]);
  });
  const n = rows.length - 1, h = 0.38;
  if (n) drawTable(s, rows, { x: 0.4, y: 1.28, w: 9.3, colW: [1.7, 2.6, 2.0, 3.0], margin: [0.02, 0.08, 0.02, 0.08], rowH: [0.22].concat(rows.slice(1).map(() => h)) });
  let y = n ? 1.28 + 0.22 + n * h + 0.1 : 1.3;
  if (CROWS.length > most) { s.addText("+" + (CROWS.length - most), { x: 0.4, y: y - 0.06, w: 1, h: 0.14, fontSize: 7.5, fontFace: FM, color: C.inkMuted, margin: 0 }); y += 0.1; }
  if (CGONE.length) {
    const free = CGONE.some(g => g.free), all = CGONE.filter(g => !free || g.free), g = all.slice(0, 3);
    s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y, w: 9.3, h: 0.78, fill: { color: C.light }, line: { type: "none" } });
    s.addText(free ? "These names lead to a cloud service that no longer exists. Somebody else may be able to order it and speak in your name." : "These names lead to a cloud service that no longer exists. Delete the records.",
      { x: 0.55, y: y + 0.03, w: 9.0, h: 0.2, fontSize: 9, fontFace: FB, bold: true, color: free ? C.crit : C.tealDark, margin: 0, valign: "middle" });
    s.addText(g.map((x, i) => ({ text: cut(x.name, 50) + "  \u2192  " + cut(x.to, 58), options: { breakLine: i < g.length - 1 } })), { x: 0.55, y: y + 0.24, w: 8.3, h: 0.5, fontSize: 7.2, fontFace: FM, color: C.ink, margin: 0, valign: "top" });
    if (all.length > 3) s.addText("+" + (all.length - 3), { x: 9.0, y: y + 0.5, w: 0.6, h: 0.2, fontSize: 7.5, fontFace: FM, align: "right", color: C.inkMuted, margin: 0 });
    y += 0.86;
  }
  if (CTHRU.length) s.addText([{ text: "Your suppliers use a cloud for you:", options: { bold: true } }, { text: "  " + CTHRU.slice(0, 4).map(t => t.supplier + " (" + t.provider + ")").join(", ") + (CTHRU.length > 4 ? ", +" + (CTHRU.length - 4) : "") }],
    { x: 0.4, y, w: 9.3, h: 0.2, fontSize: 8, fontFace: FB, color: C.ink, margin: 0, valign: "top" });
  s.addText([{ text: "Also looked for, in the same way:" }, { text: " " + (Array.isArray(CLOUD.neo_checked) ? CLOUD.neo_checked : []).filter(x => !CROWS.some(r => r.name === x)).join(", ") + "." }], { x: 0.4, y: 4.78, w: 9.3, h: 0.16, fontSize: 7.2, fontFace: FB, color: C.inkMuted, margin: 0 });
  s.addText("What has no public name or address cannot be seen from outside. Ask your own team for the full list.", { x: 0.4, y: 4.95, w: 9.3, h: 0.18, fontSize: 8, fontFace: FB, bold: true, color: C.tealDark, margin: 0 });
  footer(s); tracer(s);
})();

(function servicesSlide() {
  if (!(CSERV.length || CLOADS.length)) return;
  const s = content("ONLINE SERVICES", "Online services that hold your data"), cut = (x, n) => { x = String(x); return x.length > n ? x.slice(0, n - 1) + "\u2026" : x; };
  s.addText("Your DNS says it: each service asks for a proof text, or may send mail in your name. Does your list of suppliers name them all?",
    { x: 0.4, y: 1.0, w: 9.3, h: 0.22, fontSize: 8.6, fontFace: FB, color: C.inkMuted, margin: 0, valign: "top" });
  const by = new Map(); CSERV.forEach(x => { const k = String(x.group); if (!by.has(k)) by.set(k, []); by.get(k).push(x); });
  const rows = [["AREA", "SERVICES", "HOW WE KNOW"].map(x => ({ text: x, options: { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.8 } }))];
  [...by.entries()].slice(0, 8).forEach(([g, list], i) => {
    const z = i % 2 ? C.light : C.white, how = [...new Set(list.flatMap(x => Array.isArray(x.how) ? x.how : []))], h = [];
    how.slice(0, 3).forEach((x, j) => { if (j) h.push({ text: ", " }); h.push({ text: String(x) }); });
    rows.push([{ text: g, options: { fill: z, bold: true, fontSize: 8, color: g === "AI services" ? C.crit : C.ink } },
      { text: cut(list.map(x => x.name).join(", "), 130), options: { fill: z, fontSize: 8 } }, { text: h.length ? h : "\u2013", options: { fill: z, fontSize: 7.4, color: C.inkMuted } }]);
  });
  const n = rows.length - 1, h = 0.31; let y = 1.28;
  if (n) { drawTable(s, rows, { x: 0.4, y, w: 9.3, colW: [2.0, 4.6, 2.7], margin: [0.02, 0.08, 0.02, 0.08], rowH: [0.22].concat(rows.slice(1).map(() => h)) }); y += 0.22 + n * h + 0.1; }
  const t = (CLOUD.tenant && typeof CLOUD.tenant === "object") ? CLOUD.tenant : {};
  if (t.id || t.name) { s.addText([{ text: "Your Microsoft organisation:", options: { bold: true } }, { text: " " + [t.name, t.region, t.id].filter(Boolean).join(", ") }], { x: 0.4, y, w: 9.3, h: 0.18, fontSize: 8, fontFace: FB, color: C.ink, margin: 0 }); y += 0.22; }
  if (CLOADS.length && y < 4.45) {
    const k = Math.min(3, CLOADS.length, Math.floor((4.62 - y) / 0.14));
    s.addText([{ text: "Your pages load from:", options: { bold: true } }].concat(CLOADS.length > k ? [{ text: " +" + (CLOADS.length - k) }] : []), { x: 0.4, y, w: 9.3, h: 0.16, fontSize: 8, fontFace: FB, color: C.ink, margin: 0 });
    s.addText(CLOADS.slice(0, k).map((x, i) => ({ text: cut(x.name, 80) + "  (" + x.provider + ")", options: { breakLine: i < k - 1 } })), { x: 0.4, y: y + 0.17, w: 9.3, h: 0.14 * k, fontSize: 7.2, fontFace: FM, color: C.ink, margin: 0, valign: "top" });
  }
  s.addText("A proof text says that somebody linked the service once. It can be old. Ask who still uses it, and delete the rest.", { x: 0.4, y: 4.9, w: 9.3, h: 0.2, fontSize: 8, fontFace: FB, bold: true, color: C.tealDark, margin: 0 });
  footer(s); tracer(s);
})();

// ===================================================================
// SECTION DIVIDER  (big Arial-Black label + white chevrons)
// ===================================================================
function sectionDivider(label, bgColor, size = 88) {
  pageNum++;
  const s = pres.addSlide();
  s.background = { color: bgColor };
  bigChevrons(s, { x: 0.5, w: 9.0, yStart: 0.10, triH: 1.55, gap: 0.30, color: C.white });
  s.addText(label + ".", { x: 0, y: 1.85, w: 10, h: 1.80, fontSize: size, fontFace: FD,
    color: C.black, bold: true, align: "center", valign: "middle", margin: 0 });
  corner(s, C.black, 18);
  for (let i = 0; i < 3; i++) s.addShape(pres.shapes.RIGHT_TRIANGLE,
    { x: 8.30 + i * 0.14, y: 5.34, w: 0.11, h: 0.16, fill: { color: C.black }, line: { type: "none" }, rotate: 90 });
  s.addText(RAQUO + RAQUO + " " + pageNum + "/" + TOTAL, { x: 8.62, y: 5.28, w: 1.23, h: 0.28,
    fontSize: 9, fontFace: FB, color: C.black, bold: true, align: "right", valign: "middle", margin: 0 });
}

// ===================================================================
// FINDING CARD  (WHAT / EVIDENCE dark panel / WHY / REMEDIATION)
// ===================================================================
function countryName(cc) {
  try { return String((REGION && REGION.of(cc)) || cc); } catch (e) { return String(cc); }
}
const PROOF = { tested: "tested by the scanner, open", version: "affected version shown, not tested",
  observed: "seen directly", visible: "visible, no flaw proven" };

function findingCard(f) {
  const sev = (f.sev || "LOW").toUpperCase();
  const accent = { CRITICAL: C.crit, HIGH: C.high, MEDIUM: C.med, LOW: C.low }[sev] || C.low;
  const eyebrow = f.ask ? "OWNER TO CONFIRM" : (sev + "  " + MIDDOT + "  FINDING " + (f.id || "")).trim();
  const s = content(eyebrow, f.title || "Finding");

  sevBadge(s, sev, 0.4, 1.28);
  s.addText(String(f.id || "").toUpperCase(), { x: 1.55, y: 1.28, w: 0.55, h: 0.28,
    fontSize: 8.5, fontFace: FB, color: C.inkMuted, charSpacing: 2, bold: true, valign: "middle", margin: 0 });
  if (f.country) s.addText(countryName(f.country), { x: 6.6, y: 0.22, w: 1.2, h: 0.22, fontSize: 9, fontFace: FB, color: C.tealDark, bold: true, align: "right", margin: 0 });
  if (f.ask) s.addText("If it is yours. The owner is not proven yet, so it is not counted.", { x: 2.1, y: 1.28, w: 4.3, h: 0.28, fontSize: 8, fontFace: FB, bold: true, color: C.crit, valign: "middle", margin: 0 });
  const proof = f.proof || {}, owner = asLines(proof.owner).map(String);
  if (owner.length) s.addText([{ text: "Yours because of:", options: { bold: true } }, { text: "  " }].concat(
    owner.flatMap((o, i) => i ? [{ text: ", " }, { text: o }] : [{ text: o }])),
    { x: 2.1, y: 1.28, w: 4.3, h: 0.28, fontSize: 7.6, fontFace: FB, color: C.inkMuted, valign: "middle", margin: 0 });

  const refs = asLines(f.refs).slice(0, 2);
  let px = 9.7;
  refs.slice().reverse().forEach(r => { px -= 1.62; pill(s, r, px, 1.30, 1.55, C.dark, C.white); });

  s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: 1.70, w: 0.08, h: 0.24, fill: { color: accent }, line: { type: "none" } });
  s.addText("FINDING", { x: 0.56, y: 1.70, w: 2, h: 0.24, fontSize: 10, fontFace: FB,
    color: C.ink, bold: true, charSpacing: 2, valign: "middle", margin: 0 });

  s.addText("WHAT WE OBSERVED", { x: 0.4, y: 2.00, w: 4.5, h: 0.18, fontSize: 8.5, fontFace: FB,
    color: C.tealDark, bold: true, charSpacing: 2, margin: 0 });
  const what = asLines(f.what);
  s.addText((what.length ? what : [EMDASH]).map((x, i) => ({ text: x,
    options: { breakLine: i < what.length - 1, fontSize: 8.3, fontFace: FB, color: C.ink,
      bullet: { code: "2022", indent: 10 } } })),
    { x: 0.4, y: 2.18, w: 4.55, h: 1.05, valign: "top", margin: 0, paraSpaceAfter: 2 });

  s.addText("EVIDENCE", { x: 0.4, y: 3.26, w: 4.5, h: 0.18, fontSize: 8.5, fontFace: FB,
    color: C.tealDark, bold: true, charSpacing: 2, margin: 0 });
  // THE PROOF: who saw it, on which day, and how much it proves. "Visible" must never read as "vulnerable".
  if (PROOF[proof.state]) s.addText([
    { text: asLines(proof.sources).join(", ") }, { text: proof.last ? "  " + MIDDOT + "  " + proof.last + "  " + MIDDOT + "  " : "  " + MIDDOT + "  " },
    { text: PROOF[proof.state], options: { bold: true, color: proof.state === "tested" || proof.state === "observed" ? C.crit : C.ink } }],
    { x: 1.3, y: 3.26, w: 3.65, h: 0.18, fontSize: 7.2, fontFace: FB, color: C.inkMuted, align: "right", valign: "middle", margin: 0 });
  // SAY HOW MANY THERE ARE. Eight lines used to stand here whatever the finding held.
  const evAll = dedupEvidence(asLines(f.evidence_all && f.evidence_all.length ? f.evidence_all : f.evidence)).length;
  const evs = dedupEvidence(asLines(f.evidence)).map(l => l.length > 92 ? l.slice(0, 91) + "\u2026" : l);
  const evFit = evs.length > 7 ? 6 : evs.length;
  evidenceBlock(s, evs.slice(0, evFit).concat(evAll > evFit ? [evFit + " of " + evAll + " shown"] : []), 0.4, 3.46, 4.55, 1.14);

  s.addText("WHY IT MATTERS", { x: 0.4, y: 4.64, w: 4.5, h: 0.18, fontSize: 8.5, fontFace: FB,
    color: C.tealDark, bold: true, charSpacing: 2, margin: 0 });
  // y4.82 -> footer at y5.32 leaves 0.50in; at 7.6pt that is ~4 lines. Previously 0.46in at 8pt
  // (~243 chars) while deepseek writes ~400 — so it ran straight through the footer.
  s.addText(fitText(asText(f.why) || EMDASH, 4.55, 0.48, 7.6), { x: 0.4, y: 4.82, w: 4.55, h: 0.48,
    fontSize: 7.6, fontFace: FB, color: C.ink, valign: "top", margin: 0 });

  s.addShape(pres.shapes.RECTANGLE, { x: 5.05, y: 1.70, w: 0.08, h: 0.24, fill: { color: C.teal }, line: { type: "none" } });
  s.addText("REMEDIATION  &  SERVICE FIT", { x: 5.21, y: 1.70, w: 4.5, h: 0.24, fontSize: 10, fontFace: FB,
    color: C.ink, bold: true, charSpacing: 2, valign: "middle", margin: 0 });

  const rem = remRows(f);
  // ADAPTIVE ROW HEIGHT. rowH was a fixed 0.62in sized for five rows, so a finding with three rows
  // left 1.24in of the column empty WHILE its body text overflowed into the row below. Divide the
  // real estate by the rows we actually have, capped so two rows do not become absurdly tall.
  const rows = (rem.length ? rem : [{ tag: "VENDOR", title: EMDASH, body: "" }]).slice(0, 5);
  const startY = 2.06, endY = 5.24;                       // footer is at 5.32
  const rowH = Math.min(1.05, (endY - startY) / rows.length);
  const bodyH = Math.max(0.26, rowH - 0.30);
  rows.forEach((r, i) => {
    const y = startY + i * rowH;
    const [bg, fg] = tagMap[r.tag] || tagMap.VENDOR;
    s.addShape(pres.shapes.RECTANGLE, { x: 5.05, y: y + 0.03, w: 0.72, h: 0.24, fill: { color: bg }, line: { type: "none" } });
    s.addText(tagLabel[r.tag] || r.tag, { x: 5.05, y: y + 0.03, w: 0.72, h: 0.24, fontSize: 8, fontFace: FB,
      bold: true, color: fg, align: "center", valign: "middle", charSpacing: 1, margin: 0 });
    s.addText(fitText(r.title, 3.85, r.body ? 0.24 : rowH - 0.06, 8.6),
      { x: 5.85, y: r.body ? y - 0.01 : y, w: 3.85, h: r.body ? 0.24 : rowH - 0.06,
        fontSize: 8.6, fontFace: FB, color: C.ink, bold: !!r.body, valign: "middle", margin: 0 });
    if (r.body) s.addText(fitText(r.body, 3.85, bodyH, 7.4),
      { x: 5.85, y: y + 0.24, w: 3.85, h: bodyH, fontSize: 7.4, fontFace: FB,
        color: C.inkMuted, valign: "top", margin: 0 });
  });

  footer(s); tracer(s);
}

// ---------- combined LOW slide (collapse all LOW findings onto ONE slide) ----------
function lowCombinedSlide(items) {
  const s = content("LOW " + MIDDOT + " BASELINE & HYGIENE",
    items.length + " low-severity item" + (items.length === 1 ? "" : "s") + " " + EMDASH + " noted, not urgent");
  const clip = (t, n) => { t = String(t || ""); return t.length > n ? t.slice(0, n - 1) + "\u2026" : t; };
  const hopt = { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.6 };
  const rows = [[
    { text: "ID", options: hopt }, { text: "FINDING", options: hopt },
    { text: "WHY (BASELINE NOTE)", options: hopt }, { text: "ACTION", options: hopt },
  ]];
  items.slice(0, 10).forEach((f, i) => {
    const zebra = i % 2 === 1 ? C.light : C.white;
    const rem = remRows(f)[0];
    rows.push([
      { text: String(f.id || ""), options: { fill: zebra, bold: true, fontSize: 7.4, color: C.tealDark, align: "center" } },
      { text: clip(f.title, 60), options: { fill: zebra, fontSize: 7.4 } },
      { text: clip(asText(f.why), 60), options: { fill: zebra, fontSize: 7.2, color: C.inkMuted } },
      { text: clip(rem ? ((tagLabel[rem.tag] || rem.tag) + ": " + rem.title) : EMDASH, 44), options: { fill: zebra, fontSize: 7.2, color: C.tealDark } },  // tagLabel, NOT the raw enum: this line shipped "COLT: SASE/SSE..." to a customer-facing slide
    ]);
  });
  const rowH = Math.max(0.24, Math.min(0.40, 3.6 / Math.max(rows.length, 1)));
  drawTable(s, rows, { x: 0.4, y: 1.34, w: 9.3, colW: [0.55, 3.6, 3.1, 2.05], rowH });
  s.addText("Low-severity items are collapsed here: baseline exposure and hygiene notes to track for drift, not urgent remediation.",
    { x: 0.4, y: 5.02, w: 9.3, h: 0.24, fontSize: 7.8, fontFace: FB, color: C.inkMuted, italic: true, margin: 0 });
  footer(s); tracer(s);
}

// ===================================================================
// COUNTRY BY COUNTRY  (overview, then the chosen country in full, then a list for each other one)
// ===================================================================
const SEVC = { CRITICAL: [C.crit, C.white], HIGH: [C.high, C.white], MEDIUM: [C.med, C.black], LOW: [C.low, C.white] };
const headRow = xs => xs.map(x => ({ text: x, options: { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.8 } }));

function countriesOverview() {
  for (let p = 0; p * 16 < COUNTRIES.length; p++) {
    const s = content("COUNTRY BY COUNTRY", "Where your servers stand and what we found there");
    const rows = [headRow(["COUNTRY", "SERVERS", "CRITICAL", "HIGH", "MEDIUM", "LOW", "OWNER TO CONFIRM"])];
    COUNTRIES.slice(p * 16, p * 16 + 16).forEach((c, i) => {
      const z = c.cc && c.cc === FOCUS ? C.light : C.white, first = c.cc && c.cc === FOCUS;
      const n = (v, col) => ({ text: v ? String(v) : EMDASH, options: { fill: z, fontSize: 8.4, align: "center", bold: !!v, color: v ? col : C.inkMuted } });
      rows.push([{ text: c.cc ? countryName(c.cc) : "The whole group", options: { fill: z, fontSize: 8.6, bold: !!first, color: C.tealDark } },
        n(c.servers.size, C.ink), n(c.sev[0], C.crit), n(c.sev[1], C.high), n(c.sev[2], C.ink), n(c.sev[3], C.ink), n(c.ask, C.tealDark)]);
    });
    drawTable(s, rows, { x: 0.4, y: 1.3, w: 9.3, colW: [2.7, 1.1, 1.1, 1.1, 1.1, 1.1, 1.1], rowH: 0.21 });
    s.addText("A finding that shows in two countries is counted in both. A server belongs to the country its own name says, otherwise to the country of its address.",
      { x: 0.4, y: 5.02, w: 9.3, h: 0.24, fontSize: 7.8, fontFace: FB, color: C.inkMuted, italic: true, margin: 0 });
    footer(s); tracer(s);
  }
}

function countryList(c) {
  const pages = countryPages(c);
  for (let p = 0; p < pages; p++) {
    const s = content("COUNTRY BY COUNTRY", c.cc ? countryName(c.cc) : "The whole group");
    const k = [[c.servers.size, "servers"], [c.sev[0], "critical"], [c.sev[1], "high"], [c.sev[2], "medium"], [c.sev[3], "low"], [c.ask, "owner to confirm"]].filter((x, i) => i === 0 || x[0]);
    s.addText(k.flatMap(([n, l], i) => [{ text: (i ? "   " : "") + n + " ", options: { bold: true, color: C.tealDark } }, { text: l }]), { x: 0.4, y: 1.0, w: 8.0, h: 0.24, fontSize: 10, fontFace: FB, color: C.ink, margin: 0 });
    if (pages > 1) s.addText((p + 1) + " / " + pages, { x: 8.5, y: 1.04, w: 1.2, h: 0.2, fontSize: 9, fontFace: FB, color: C.teal, bold: true, align: "right", margin: 0 });
    const rows = [headRow(["SEV", "ID", "FINDING", "WHERE", "LAST SEEN"])];
    c.rows.slice(p * PER, p * PER + PER).forEach((x, i) => {
      const z = i % 2 ? C.light : C.white, [bg, fg] = x.f.ask ? [C.white, C.ink] : (SEVC[x.sev] || SEVC.LOW);
      const at = [...new Set(x.obs.map(o => String(o.address) + (o.port ? ":" + o.port : "")))];
      const where = at.length ? at.slice(0, 3).join(", ") + (at.length > 3 ? "  +" + (at.length - 3) : "") : String(asLines(x.f.evidence)[0] || EMDASH).slice(0, 70);
      const title = String(x.f.title || "Finding").replace(/ \(\d+ (hosts?|names?)\)$/, "");
      rows.push([{ text: x.sev, options: { fill: bg, color: x.f.ask && x.sev === "CRITICAL" ? C.crit : fg, bold: true, fontSize: 7, align: "center" } },
        { text: String(x.f.id || ""), options: { fill: z, bold: true, fontSize: 7.6 } },
        { text: (x.f.ask ? [{ text: "Is it yours?", options: { bold: true, color: C.crit } }, { text: "  " }] : []).concat([{ text: title.length > 92 ? title.slice(0, 91) + "\u2026" : title }]), options: { fill: z, fontSize: 7.8 } },
        { text: where, options: { fill: z, fontSize: 7, fontFace: FM } },
        { text: x.last || EMDASH, options: { fill: z, fontSize: 7.4, align: "center", color: C.inkMuted } }]);
    });
    drawTable(s, rows, { x: 0.4, y: 1.32, w: 9.3, colW: [0.8, 0.45, 3.85, 3.3, 0.9], rowH: [0.22].concat(rows.slice(1).map(() => 0.31)) });
    footer(s); tracer(s);
  }
}

// ===================================================================
// THE FORENSIC LOOK  (doors, the last months, leaks and fake names)
// ===================================================================
const lines = (xs, o = {}) => xs.map((t, i) => ({ text: String(t), options: Object.assign({ breakLine: i < xs.length - 1 }, o) }));

(function doorsSlide() {
  if (!hasDoors) return;
  const s = content("DOORS TO CHECK FIRST", "Where an attacker would try first");
  s.addText("An order of work, not a verdict. Nothing here shows a break-in. Each door has a reason, what speaks against it, and one test that settles it.",
    { x: 0.4, y: 1.0, w: 9.3, h: 0.24, fontSize: 8.6, fontFace: FB, color: C.inkMuted, margin: 0 });
  const rows = [headRow(["DOOR", "WHERE", "WHY EARLY", "WHAT SPEAKS AGAINST IT", "WHO CHECKS, AND WHAT PROVES IT"])];
  const seen = DOORS.filter(x => arr(x.hosts).length).slice(0, 5), always = DOORS.filter(x => !arr(x.hosts).length).slice(0, 2);
  const TIER = { "check first": C.crit, "check next": C.high };
  seen.concat(always).forEach((x, i) => {
    const z = i % 2 ? C.light : C.white, hs = arr(x.hosts), cc = arr(x.countries);
    rows.push([
      { text: [{ text: String(x.product), options: { bold: true, breakLine: true } }, { text: String(x.tier), options: { bold: true, color: TIER[x.tier] || C.inkMuted } }], options: { fill: z, fontSize: 7.8 } },
      { text: hs.length ? lines(hs.slice(0, 3).concat(hs.length > 3 ? ["+" + (hs.length - 3)] : [])).concat(cc.length ? [{ text: "", options: { breakLine: true } }, { text: cc.slice(0, 3).map(countryName).join(", "), options: { fontFace: FB, color: C.inkMuted } }] : []) : EMDASH, options: { fill: z, fontSize: 6.8, fontFace: FM } },
      { text: lines(arr(x.evidence).slice(0, 3)), options: { fill: z, fontSize: 7 } },
      { text: lines(String(x.against || "").split("; ").slice(0, 2)), options: { fill: z, fontSize: 7 } },
      { text: [{ text: String(x.owner), options: { bold: true, breakLine: true } }, { text: String(x.proves) }], options: { fill: z, fontSize: 7 } }]);
  });
  drawTable(s, rows, { x: 0.4, y: 1.28, w: 9.3, colW: [1.5, 1.45, 2.2, 1.75, 2.4], rowH: [0.22].concat(rows.slice(1).map(() => 0.5)) });
  footer(s); tracer(s);
})();

(function pastSlide() {
  if (!PAST) return;
  const s = content("THE LAST MONTHS", "What changed on your servers, seen from outside");
  s.addText([{ text: PAST.checked + " / " + PAST.of, options: { bold: true, color: C.tealDark } }, { text: "  " }, { text: "servers read, oldest record:" }, { text: " " + (PAST.oldest || EMDASH) }],
    { x: 0.4, y: 1.0, w: 9.3, h: 0.22, fontSize: 9, fontFace: FB, color: C.ink, margin: 0 });
  const ps = arr(PAST.rows).slice().sort((a, b) => (b.cc === FOCUS) - (a.cc === FOCUS)).slice(0, 12);
  const rows = [headRow(["SERVER", "COUNTRY", "WHAT WE SAW", "ASK YOURSELF"])];
  const Q = { maintenance: "Who closed it, why, and is the old server still there?", silent: "Was it switched off on purpose? Keep its disk and its log.", new: "Who opened it, and is it meant to be public?", updated: "Good sign. Was the log before that day checked too?" };
  ps.forEach((x, i) => {
    const z = i % 2 ? C.light : C.white;
    rows.push([{ text: String(x.host), options: { fill: z, fontFace: FM, fontSize: 7.4 } }, { text: x.cc ? countryName(x.cc) : EMDASH, options: { fill: z, fontSize: 7.6 } },
      { text: String(x.what), options: { fill: z, fontSize: 7.8 } }, { text: Q[x.kind] || EMDASH, options: { fill: z, fontSize: 7.8, color: C.tealDark } }]);
  });
  if (!ps.length) rows.push([{ text: EMDASH }, { text: EMDASH }, { text: "Nothing unusual in the stored records", options: { fontSize: 7.8 } }, { text: EMDASH }]);
  drawTable(s, rows, { x: 0.4, y: 1.3, w: 9.3, colW: [1.7, 1.2, 3.3, 3.1], rowH: [0.22].concat(rows.slice(1).map(() => 0.28)) });
  s.addText("A change is a question, not a finding. A planned change looks the same from outside.", { x: 0.4, y: 5.02, w: 9.3, h: 0.24, fontSize: 7.8, fontFace: FB, color: C.inkMuted, italic: true, margin: 0 });
  footer(s); tracer(s);
})();

(function nameSlide() {
  if (!LEAKS && !TWINS) return;
  const s = content("YOUR NAME OUT THERE", "Claims of criminals, known breaches, fake sites");
  let y = 1.3;
  if (LEAKS) {
    const KIND = { claim: "Did a ransomware group name you?", breach: "Is one of your services on the list of known breaches?", fake: "Are fake sites using your name?" };
    const rows = [headRow(["QUESTION", "ANSWER", "SOURCE, AS OF"])];
    arr(LEAKS.sources).forEach((q, i) => {
      const z = i % 2 ? C.light : C.white, hs = arr(LEAKS.hits).filter(h => h.source === q.name);
      const ans = !q.asof ? [{ text: "Not checked, the source did not answer", options: { bold: true } }]
        : !hs.length ? [{ text: "Nothing found in this list" }]
        : hs.slice(0, 3).flatMap((h, k) => [{ text: (h.day ? h.day + "  " : "") + String(h.title).slice(0, 60) + (h.by ? "  (" + h.by + ")" : ""), options: { bold: true, color: C.crit } },
            { text: h.how === "name" && q.kind === "claim" ? "  " : "", options: {} }, { text: h.how === "name" && q.kind === "claim" ? "same name, please check whether it is you" : "", options: { breakLine: k < Math.min(hs.length, 3) - 1 } }]).concat(hs.length > 3 ? [{ text: "  +" + (hs.length - 3) }] : []);
      rows.push([{ text: KIND[q.kind] || q.kind, options: { fill: z, fontSize: 8 } }, { text: ans, options: { fill: z, fontSize: 7.8 } }, { text: [{ text: q.name, options: /^https:\/\//.test(String(q.url || "")) ? { hyperlink: { url: String(q.url) } } : {} }, { text: q.asof ? ", " + q.asof : "" }], options: { fill: z, fontSize: 7.6, color: C.inkMuted } }]);
    });
    drawTable(s, rows, { x: 0.4, y, w: 9.3, colW: [3.0, 4.3, 2.0], rowH: [0.22].concat(rows.slice(1).map(() => 0.36)) });
    y += 0.3 + (rows.length - 1) * 0.42 + 0.12;
  }
  if (TWINS) {
    const tw = arr(TWINS.rows);
    s.addText([{ text: "NAMES THAT LOOK LIKE YOURS AND ARE ALIVE" }, { text: "   " + TWINS.alive + " / " + TWINS.asked, options: { color: C.inkMuted } }], { x: 0.4, y, w: 9.3, h: 0.2, fontSize: 8, fontFace: FB, bold: true, color: C.tealDark, charSpacing: 1.2, margin: 0 });
    const mail = tw.filter(x => x.mail && !x.parked), rest = tw.filter(x => !x.mail && !x.parked);
    s.addText([{ text: "Can receive and send mail:", options: { bold: true } }, { text: "  " + (mail.slice(0, 14).map(x => x.name).join(",  ") || EMDASH), options: { fontFace: FM, fontSize: 7.4, breakLine: true } },
      { text: "Website only:", options: { bold: true } }, { text: "  " + (rest.slice(0, 14).map(x => x.name).join(",  ") || EMDASH), options: { fontFace: FM, fontSize: 7.4 } }],
      { x: 0.4, y: y + 0.22, w: 9.3, h: 0.9, fontSize: 8, fontFace: FB, color: C.ink, valign: "top", margin: 0 });
    s.addText("Some of them may be your own. A name with mail that is not yours can write invoices to your customers: block it in your mail filter and ask the registrar to close it.",
      { x: 0.4, y: y + 1.14, w: 9.3, h: 0.3, fontSize: 7.8, fontFace: FB, color: C.tealDark, margin: 0, valign: "top" });
    y += 1.5;
  }
  if (SCRIPTS.length && y < 4.5) s.addText(lines(SCRIPTS.slice(0, 2)), { x: 0.4, y, w: 9.3, h: 0.4, fontSize: 7.8, fontFace: FB, color: C.crit, margin: 0, valign: "top" });
  s.addText("Closed forums and private channels are not covered, so nothing found is not the same as nothing leaked. A claim is what criminals say, not proof.",
    { x: 0.4, y: 5.02, w: 9.3, h: 0.24, fontSize: 7.8, fontFace: FB, color: C.inkMuted, italic: true, margin: 0 });
  footer(s); tracer(s);
})();

if (byCountry) {
  countriesOverview();
  if (inFocus) {
    const nm = countryName(FOCUS);
    sectionDivider(nm, C.teal, nm.length <= 8 ? 80 : nm.length <= 13 ? 54 : 34);
    countryList(inFocus);
    focusFindings.forEach(f => findingCard(f));
    focusAsk.forEach(f => findingCard(f));
  }
  COUNTRIES.filter(c => c !== inFocus).forEach(countryList);
}

// ---------- emit section dividers + finding cards ----------
for (const sev of order) {
  const items = restBySev[sev];
  if (!items.length) continue;
  const bg = { CRITICAL: C.crit, HIGH: C.high, MEDIUM: C.med, LOW: C.low }[sev];
  sectionDivider(sev, bg);
  if (sev === "LOW") { lowCombinedSlide(items); }
  else { items.forEach(f => findingCard(f)); }
}

// ===================================================================
// STRENGTHS -- "WHAT NOT TO TOUCH"  (green-checked cards; mirrors finding cards)
// ===================================================================
function strengthsSlide() {
  const s = content("STRENGTHS " + MIDDOT + " WHAT NOT TO TOUCH",
    "Things the customer already does right " + EMDASH + " respect them in the pursuit");

  const items = strengths.slice(0, 5);
  const cardH = 0.64, gap = 0.14, startY = 1.42;
  items.forEach((txt, i) => {
    const y = startY + i * (cardH + gap);
    s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y, w: 9.3, h: cardH, fill: { color: C.light }, line: { type: "none" } });
    s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y, w: 0.07, h: cardH, fill: { color: C.green }, line: { type: "none" } });
    // green check disc
    s.addShape(pres.shapes.OVAL, { x: 0.62, y: y + (cardH - 0.34) / 2, w: 0.34, h: 0.34, fill: { color: C.green }, line: { type: "none" } });
    s.addText("✓", { x: 0.62, y: y + (cardH - 0.34) / 2, w: 0.34, h: 0.34, fontSize: 15, fontFace: FB,
      color: C.white, bold: true, align: "center", valign: "middle", margin: 0 });
    s.addText(String(txt), { x: 1.12, y, w: 8.4, h: cardH, fontSize: 10.5, fontFace: FB,
      color: C.ink, valign: "middle", margin: 0 });
  });

  footer(s); tracer(s);
}

// ===================================================================
// MITIGATION MAPPING  (findings x service portfolio coverage table)
// ===================================================================
function mitigationSlide() {
  const s = content("MITIGATION MAPPING", "Findings " + MIDDOT + " service portfolio coverage");

  const rows = [[
    { text: "ID", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "FINDING", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "RECOMMENDED SERVICE", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "PSF", options: { fill: C.tealDark, color: C.white, bold: true } },
    { text: "OPEN SOURCE", options: { fill: C.tealDark, color: C.white, bold: true } },
  ]];

  const items = mitigation.slice(0, 12);
  items.forEach((m, i) => {
    const zebra = i % 2 === 1 ? C.light : C.white;
    const cell = v => (v == null || String(v).trim() === "") ? EMDASH : String(v);
    rows.push([
      { text: cell(m.id), options: { fill: zebra, bold: true, fontSize: 7.6 } },
      { text: cell(m.finding), options: { fill: zebra, fontSize: 7.6 } },
      { text: cell(m.colt), options: { fill: zebra, fontSize: 7.6, color: C.tealDark, bold: true } },
      { text: cell(m.psf), options: { fill: zebra, fontSize: 7.2, color: C.inkMuted } },
      { text: cell(m.oss), options: { fill: zebra, fontSize: 7.2, fontFace: FM, color: C.inkMuted } },
    ]);
  });
  if (!items.length) {
    rows.push([{ text: EMDASH, options: { align: "center" } },
      { text: "No mitigation mapping recorded", options: {} },
      { text: EMDASH, options: {} }, { text: EMDASH, options: {} }, { text: EMDASH, options: {} }]);
  }

  const rowH = Math.max(0.20, Math.min(0.34, 3.9 / Math.max(rows.length, 1)));
  drawTable(s, rows, { x: 0.4, y: 1.30, w: 9.3, colW: [0.55, 2.85, 3.05, 1.60, 1.25], rowH });
  footer(s); tracer(s);
}

// ---------- emit optional strengths + mitigation slides ----------
// ===================================================================
// CAVEATS & CONFIDENCE
// ===================================================================
function caveatsSlide() {
  const s = content("CAVEATS & CONFIDENCE", "What this assessment is " + EMDASH + " and what it is not");
  const hopt = { fill: C.tealDark, color: C.white, bold: true, fontSize: 7.8 };
  const rows = [[{ text: "TOPIC", options: hopt }, { text: "POSITION", options: hopt }]];
  const items = [
    ["Passive, point-in-time", "Public sources only; no active scanning. A snapshot that decays " + EMDASH + " re-scan for drift."],
    ["Visible \u2260 vulnerable", "An exposed service is an attack-surface observation, not proof of a working exploit path."],
    ["Severity is triage", "CRITICAL/HIGH/MED/LOW reflect exposure + exploitability signals (KEV/EPSS), not a penetration test."],
    ["No credentials used", "Findings are external-perspective only; internal/enterprise risk is out of scope here."],
    ["Confidence graded", "KEV-listed + banner-confirmed findings are high-confidence; version-only inferences are lower."],
    ["Internal pursuit material", "S4Biz confidential " + EMDASH + " not an audit finding; do not forward to the customer as fact."],
  ];
  items.forEach(([tt, b], i) => {
    const zebra = i % 2 === 1 ? C.light : C.white;
    rows.push([{ text: tt, options: { fill: zebra, bold: true, color: C.tealDark, fontSize: 8 } },
      { text: b, options: { fill: zebra, fontSize: 8, color: C.ink } }]);
  });
  const rowH = Math.max(0.4, Math.min(0.58, 3.6 / Math.max(rows.length, 1)));
  drawTable(s, rows, { x: 0.4, y: 1.36, w: 9.3, colW: [2.6, 6.7], rowH });
  footer(s); tracer(s);
}

// ===================================================================
// NEXT SEVEN DAYS  (immediate action plan)
// ===================================================================
function nextSevenDaysSlide() {
  const s = content("NEXT SEVEN DAYS", "The immediate moves " + EMDASH + " highest-leverage first");
  const nCrit = num(sum.critical), nHigh = num(sum.high);
  const acts = [
    ["DAY 1", "Triage CRITICAL exposures (" + nCrit + ")", "Remove KEV-listed / data-tier hosts from the internet or place behind a control today."],
    ["DAY 2\u20133", "Close HIGH exposures (" + nHigh + ")", "Enforce MFA on remote access, retire exposed panels/VPN, rotate certificates."],
    ["DAY 4\u20135", "Confirm & validate", "Re-scan the estate to confirm exposures are gone; verify no shadow assets remain."],
    ["DAY 6\u20137", "Stand up continuous watch", "Enable ongoing Shodan/Censys re-scan so the surface stays measured, not point-in-time."],
  ];
  let ay = 1.5; const ah = 0.86;
  acts.forEach(([when, title, body]) => {
    s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: ay, w: 9.3, h: ah - 0.12, fill: { color: C.light }, line: { type: "none" } });
    s.addShape(pres.shapes.RECTANGLE, { x: 0.4, y: ay, w: 0.08, h: ah - 0.12, fill: { color: C.teal }, line: { type: "none" } });
    s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: ay + 0.14, w: 1.35, h: 0.42, fill: { color: C.tealDark }, line: { type: "none" } });
    s.addText(when, { x: 0.6, y: ay + 0.14, w: 1.35, h: 0.42, fontSize: 10, fontFace: FB, bold: true, color: C.teal, align: "center", valign: "middle", charSpacing: 1, margin: 0 });
    s.addText(title, { x: 2.15, y: ay + 0.08, w: 7.35, h: 0.28, fontSize: 11, fontFace: FB, bold: true, color: C.tealDark, valign: "middle", margin: 0 });
    s.addText(body, { x: 2.15, y: ay + 0.36, w: 7.35, h: 0.34, fontSize: 8.8, fontFace: FB, color: C.ink, valign: "top", margin: 0 });
    ay += ah;
  });
  footer(s); tracer(s);
}

if (strengths.length) strengthsSlide();
if (mitigation.length) mitigationSlide();
caveatsSlide();
nextSevenDaysSlide();

// ---------- write ----------
pres.writeFile({ fileName: OUT })
  .then(fn => console.log("WROTE " + fn + "  pages: " + pageNum))
  .catch(e => { console.error(e); process.exit(1); });

#!/usr/bin/env node
/* GEOPOL: who would attack this company in this country, and why. Input: geopol.json, schema herkos.geopol/2, made by threats.py.
   Each page shows something about THIS company. There is no page about methods in general and no fixed list of groups.
   Usage: node build_geopol_deck.js <geopol.json> [out.pptx] */
"use strict";
const B = require("./deck_base.js");
const d = B.read(process.argv[2] || "geopol.json");
const list = v => (Array.isArray(v) ? v.filter(Boolean) : []);
const cust = d.customer || "Target", where = B.country(d.country) || "", here = d.here || {}, actors = list(d.actors), cases = list(d.cases), ways = list(d.ways), others = list(d.others), left = list(d.left);
const signs = d.signs || {}, path = d.path || {}, all3 = list((d.news || {}).themes), many = all3.filter(h => (Array.isArray(h.weeks) ? h.weeks : []).reduce((a, b) => a + Number(b), 0) >= 10);
// Four articles about one theme are no picture of a country: the page stands only with two themes that have something to say, or with the attacks.
const themes = many.length >= 2 || many.some(h => h.key === "attacks") ? many : [];
const yours = list(d.yours);
const TOTAL = (yours.length ? 1 : 0) + 3 + (cases.length ? 1 : 0) + (themes.length ? 1 : 0) + actors.length + (left.length ? 1 : 0) + 1 + (path.who ? 1 : 0) + 1 + (others.length ? 1 : 0) + 1;
const D = B.deck(cust + " GEOPOL", "INTERNAL \u00b7 CONFIDENTIAL \u00b7 WHO COULD ATTACK, NOT WHO WILL", TOTAL);
const { C, F, box, text, slide, table, badge, note } = D;
const place = where ? " \u00b7 " + where : "";
const run = (t, o) => ({ text: t, options: o || {} });
const count = s => list(here.findings).filter(f => f.sev === s).length;

// 1 title
D.title("WHO IS COMING,", "AND WHY YOU.", "GEOPOL", cust + place, [["COMPANY", cust], ["COUNTRY", where || "Whole company"], ["DATE", d.date || ""], ["USE", "Internal. Names real servers"]]);

// 2 in short
(() => {
  const s = slide("IN SHORT", "The answer on one page");
  const cards = [[String(count("CRITICAL") + count("HIGH")), "serious findings in this country", C.crit], [String(list(here.ask).length), "open questions about servers in this country", C.high], [String(actors.length), "groups that fit you", C.tealDark], [String(left.length), "known groups that do not fit you", C.low]];
  cards.forEach((c, i) => {
    const x = 0.4 + i * 2.33;
    box(s, x, 1.05, 2.2, 1.05, c[2]);
    text(s, c[0], x, 1.08, 2.2, 0.58, { fontSize: 30, fontFace: F.FH, bold: true, color: c[2] === C.high ? C.black : C.white, align: "center", valign: "middle" });
    text(s, c[1], x + 0.1, 1.66, 2.0, 0.4, { fontSize: 9, bold: true, color: c[2] === C.high ? C.black : C.white, align: "center" });
  });
  text(s, "WATCH THESE FIRST", 0.4, 2.3, 9, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  actors.slice(0, 3).forEach((a, i) => {
    const y = 2.58 + i * 0.72;
    badge(s, a.tier, 0.4, y);
    text(s, [run(a.name, { bold: true, color: C.tealDark }), run("  \u00b7  "), run(a.kind)], 1.55, y, 8.0, 0.25, { fontSize: 11, valign: "middle" });
    text(s, a.does, 1.55, y + 0.27, 8.0, 0.38, { fontSize: 9.5 });
  });
  note(s, 4.78, others.length ? "This report is about one country. The other countries of the group stand on one page near the end." : "Each name has points, and each point has a source or a server.");
})();

// 3 points
(() => {
  const s = slide("WHO FITS YOU", "Each group had to earn its place");
  table(s, 1.0, [1.0, 3.0, 1.2, 1.2, 1.35, 0.75, 0.7], ["LEVEL", "GROUP", "YOUR COUNTRY", "YOUR TRADE", "OPEN DOOR", "ACTIVE", "SUM"],
    actors.map(a => { const p = a.points || {}; const [bg, fg] = D.SEV[a.tier] || D.SEV.LOW; return [{ text: a.tier, fill: bg, color: fg, bold: true, align: "center", size: 8.4 }, { text: [run(a.name, { bold: true, breakLine: true }), run(a.kind, { color: C.inkMuted, fontSize: 8.4 })] },
      { text: p.place + " / 3", align: "center" }, { text: p.trade + " / 3", align: "center" }, { text: p.door + " / 3", align: "center" }, { text: p.fresh + " / 1", align: "center" }, { text: String(p.sum), align: "center", bold: true, color: C.tealDark, size: 11 }]; }), { rowH: 0.42 });
  text(s, "Your country: 3 a case here, 2 in this part of the world, 1 anywhere. Your trade: 3 it goes for companies like yours, 1 it takes everybody. Open door: 3 open here, 2 open but the owner must be confirmed, 1 open in another country, or not visible from outside. Active: in the last 12 months. Two points less when the police broke the group up.",
    0.4, 4.2, 9.2, 0.62, { fontSize: 9, color: C.inkMuted });
  note(s, 4.86, "8 to 10 is critical, 6 and 7 is high, 4 and 5 is medium. Code counts the points, no model does.", 0.36);
})();

// 4 cases
if (cases.length) (() => {
  const s = slide("WHAT REALLY HAPPENED AROUND YOU", "Real cases, the nearest first");
  table(s, 1.0, [0.9, 1.25, 2.2, 3.2, 1.65], ["DAY", "COUNTRY", "WHO", "WHAT HAPPENED", "SOURCE"], cases.slice(0, 9).map(c => [c.day, B.country(c.cc), { text: B.cut(c.who, 44), bold: true, color: c.own ? C.crit : C.ink },
    { text: B.cut(B.I18N.T(c.what), 110) }, { text: c.claim ? [run("Only the criminals say so. ", { color: C.crit }), run(c.src)] : c.src, size: 8 }]), { rowH: 0.41, size: 8.6 });
  text(s, d.deep ? "Found by the deep research of this run and in our list of public cases." : d.searched ? "From our list of public cases. The deep research found no further case with proof." : "From our list of public cases. The deep research adds more in version 2.", 0.4, 5.08, 9.2, 0.2, { fontSize: 8, color: C.inkMuted });
})();

// 4b the country in the newspapers
if (themes.length) (() => {
  const s = slide("YOUR COUNTRY IN THE NEWS", "What the newspapers wrote in the last 13 weeks");
  const NAME = { attacks: "Attacks and online fraud", outages: "Power and network failures", unrest: "Protests, strikes and elections" };
  themes.slice(0, 3).forEach((h, i) => {
    const yy = 1.0 + i * 1.27, w = (Array.isArray(h.weeks) ? h.weeks : []).map(Number), top = Math.max(1, ...w), sum = w.reduce((a, b) => a + b, 0), last = w.slice(-4).reduce((a, b) => a + b, 0);
    box(s, 0.4, yy, 9.2, 1.17, C.light);
    text(s, NAME[h.key] || h.key, 0.55, yy + 0.06, 3.4, 0.24, { fontSize: 11, bold: true, color: C.tealDark });
    text(s, [run(String(sum), { bold: true }), run(" articles, "), run(String(last), { bold: true }), run(" of them in the last four weeks")], 0.55, yy + 0.3, 3.4, 0.2, { fontSize: 8.6, color: C.inkMuted });
    w.forEach((v, k) => { const hh = Math.max(0.015, 0.52 * v / top); box(s, 0.55 + k * 0.25, yy + 1.1 - hh, 0.2, hh, k > 8 ? C.crit : C.tealDark); });
    const hs = list(h.heads);
    text(s, hs.length ? hs.reduce((o, a) => o.concat([run(a.day + "  ", { bold: true }), run(B.cut(a.title, 92)), run("  " + a.src, { color: C.inkMuted, fontSize: 7.6, breakLine: true })]), []) : "No headline to show", 4.15, yy + 0.06, 5.35, 1.06, { fontSize: 8.8 });
  });
  note(s, 4.86, "This counts articles, not attacks. Red: the last four weeks. Protests and power cuts are days when attackers are not noticed.", 0.34);
  text(s, [run("Source: ", { bold: true }), run("GDELT Project")], 0.4, 5.22, 5, 0.12, { fontSize: 7, color: C.inkMuted });
})();

// 4c the products of this company
if (yours.length) (() => {
  const s = slide("YOUR OWN PRODUCTS", "What was seen at your company, and who comes in this way");
  table(s, 1.0, [2.3, 2.4, 1.5, 1.35, 1.65], ["PRODUCT", "SERVER", "COUNTRY", "FLAW IN USE NOW", "GROUPS"], yours.map(r => [{ text: (r.ask ? [run("Is it yours? ", { bold: true, color: C.crit })] : []).concat([run(B.cut(B.I18N.T(r.product), 52), { bold: true, color: r.here ? C.tealDark : C.ink })]) }, { text: list(r.hosts).slice(0, 2).join("\n") + (r.more || list(r.hosts).length > 2 ? "  +" + (r.more + Math.max(0, list(r.hosts).length - 2)) : ""), mono: true, size: 7.6 },
    { text: list(r.countries).map(B.country).join(", "), size: 8.4, bold: r.here }, r.flaw ? { text: r.flaw, color: C.crit, bold: true, size: 8.4 } : { text: r.ask ? "\u2014" : "none known", color: C.inkMuted, size: 8.4 }, { text: list(r.who).map(B.I18N.T).join(", "), size: 8 }]), { rowH: 0.38, size: 9 });
  note(s, 4.82, "A flaw in this list is used by attackers somewhere now. Whether your version has it, your own team sees in one minute.", 0.38);
})();

// 5 one page for each group
actors.forEach(a => {
  const s = slide(B.I18N.T("GROUP") + " \u00b7 " + B.I18N.T(String(a.kind || "")).toUpperCase(), a.name);
  badge(s, a.tier, 0.4, 1.0);
  text(s, [run("Comes from: ", { bold: true }), run(a.from)], 1.55, 1.0, 5.5, 0.27, { valign: "middle" });
  if (a.posts) text(s, [run(String(a.posts), { bold: true, color: C.crit }), run(" new victims named by it in 90 days")], 6.2, 1.0, 3.4, 0.27, { valign: "middle", align: "right", fontSize: 9 });
  const head = (t, x, y) => text(s, t, x, y, 4.4, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  head("WHAT IT DOES", 0.4, 1.45); text(s, a.does, 0.4, 1.7, 4.4, 0.95, { fontSize: 10.5 });
  head("CASES WE KNOW", 0.4, 2.72);
  const cs = list(a.cases), how = list(a.methods).slice(0, a.broken ? 2 : 3);
  text(s, cs.length ? cs.slice(0, how.length ? 1 : 3).reduce((o, c, i) => o.concat([run(c.day + "  " + (B.country(c.cc) || "") + "  ", { bold: true }), run(B.cut(c.who, 46), { breakLine: true }), run(c.what, { color: C.inkMuted, breakLine: true })]), []) : [run("No single case near you is public. The points come from its area and its trade.")], 0.4, 2.97, 4.4, how.length ? 0.7 : 1.5, { fontSize: 9.5 });
  // without public methods the place shows where to start at THIS company, never an empty half of a page
  if (!how.length) {
    const fit = yours.filter(r => list(r.who).includes(a.name)).slice(0, 3), q = list(here.ask)[0] || list(here.findings)[0];
    head("START HERE AT YOUR COMPANY", 0.4, 3.62);
    text(s, fit.length ? fit.reduce((o, r) => o.concat([run(B.cut(B.I18N.T(r.product), 40) + "  ", { bold: true }), run(list(r.hosts).slice(0, 2).join("  "), { fontFace: F.FM, fontSize: 8, color: C.inkMuted, breakLine: true })]), [])
      : a.way === "people" ? [run("Who may approve a payment alone? Who can read customer codes? Who got new rights this year?")]
        : q ? [run("No server of yours fits this group for sure. Close the first open point of this country: "), run((q.id ? q.id + "  " : "") + B.cut(B.I18N.T(q.title), 60), { bold: true })] : [run("No server of yours fits this group for sure. Ask your team for the last backup test and its day.")], 0.4, 3.86, 4.4, 0.78, { fontSize: 9.5 });
  }
  if (how.length) { head("HOW IT WORKS, BY MITRE ATT&CK", 0.4, 3.76); text(s, how.reduce((o, m) => o.concat([run(m.id + "  ", { fontFace: F.FM, fontSize: 8, color: C.inkMuted }), run(m.does, { breakLine: true })]), []), 0.4, 4.0, 4.4, 0.62, { fontSize: 9.5 }); }
  box(s, 5.1, 1.42, 4.5, 1.62, C.evBg);
  text(s, "WHY YOU", 5.25, 1.5, 4.2, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  const p = a.points || {}, hs = list(a.hosts);
  const say = p.door === 3 ? "Its way in stands open in your country:" : p.door === 2 ? "Its way in stands open beside your servers. Is it yours?" : a.way === "people" ? "It comes through people. Nobody can see that from outside, so ask your own team." : hs.length ? "Its way in stands open in another country of the group:" : "How it comes in is not public, or it can not be seen from outside.";
  text(s, [run(say, { bold: true, color: C.white, breakLine: true })].concat(p.door > 1 || hs.length ? [run(hs.slice(0, 5).join("   "), { fontFace: F.FM, fontSize: 8.6, color: C.evInk, breakLine: true }), run(list(a.findings).join(", "), { bold: true, color: C.gold })] : []), 5.25, 1.76, 4.2, 0.66, { fontSize: 9.6 });
  const why = [p.place === 3 ? "It has a case in your country" : p.place === 2 ? "It works in your part of the world" : "It works everywhere", p.trade === 3 ? "It goes for companies like yours" : p.trade ? "It takes every company that stands open" : "", p.fresh ? "It was active in the last 12 months" : ""].filter(Boolean);
  text(s, why.map((t, i) => run(t, { bullet: true, breakLine: i < why.length - 1 })), 5.25, 2.44, 4.2, 0.56, { fontSize: 9, color: C.evInk, valign: "bottom" });
  text(s, "WHAT STOPS IT", 5.1, 3.18, 4.4, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  list(a.stops).slice(0, 3).forEach((t, i) => { box(s, 5.1, 3.45 + i * 0.4, 0.3, 0.3, C.green); text(s, String(i + 1), 5.1, 3.45 + i * 0.4, 0.3, 0.3, { bold: true, color: C.white, align: "center", valign: "middle" }); text(s, t, 5.5, 3.43 + i * 0.4, 4.1, 0.36, { fontSize: 10, valign: "middle" }); });
  if (a.broken) note(s, 4.68, "The police broke this group up. The method lives on, that is why it stands here.", 0.34);
  text(s, [run("Source: ", { bold: true }), run(a.src)], 0.4, 5.08, 9.2, 0.18, { fontSize: 8, color: C.inkMuted });
});

// 6 left out
if (left.length) (() => {
  const s = slide("WHO DOES NOT FIT YOU", "Famous names that we left out, and why");
  table(s, 1.0, [2.6, 2.6, 4.0], ["GROUP", "KIND", "WHY IT IS NOT IN YOUR LIST"], left.slice(0, 9).map(a => [{ text: a.name, bold: true }, a.kind, a.why]), { rowH: 0.38, size: 9.5 });
  note(s, 4.78, "They can still come. Money spent against them first would be spent in the wrong place.");
})();

// 7 ways in
(() => {
  const s = slide("YOUR WAYS IN", "Which doors stand open, and who uses them");
  table(s, 1.0, [2.35, 2.35, 2.35, 0.9, 1.25], ["WAY IN", "OPEN IN THIS COUNTRY", "OWNER TO CONFIRM", "GROUP", "USED BY"], ways.slice(0, 7).map(w => [{ text: w.name, bold: true },
    w.unseen ? { text: "Not visible from outside", color: C.inkMuted } : list(w.here).length ? { text: list(w.here).slice(0, 3).map(h => B.cut(h, 32)).join("\n"), mono: true, size: 8 } : list(w.ask).length ? { text: "Seen, owner not confirmed \u2192", color: C.crit, size: 8.6 } : w.group ? { text: "Not here, but in the group \u2192", color: C.inkMuted, size: 8.6 } : { text: "Nothing seen", color: C.inkMuted },
    list(w.ask).length ? { text: list(w.ask).slice(0, 3).join("\n"), mono: true, size: 8, color: C.crit } : "", { text: w.group ? String(w.group) : "", align: "center" }, { text: B.cut(list(w.who).map(B.I18N.T).join(", "), 60), size: 8 }]), { rowH: 0.54 });
  text(s, "Group: servers in other countries with the same way in. An attacker who is in there can come to you through the network of the group.", 0.4, 5.02, 9.2, 0.26, { fontSize: 8.6, color: C.inkMuted });
})();

// 8 the most likely way
if (path.who) (() => {
  const s = slide("THE MOST LIKELY WAY", "How it would go at your company, step by step");
  const steps = [["1  LOOK", [run("Finds these servers in public data within minutes:  "), run(list(path.hosts).slice(0, 3).join("   ") || "\u2014", { fontFace: F.FM, fontSize: 8.6 })]],
    ["2  COME IN", [run(path.way || "Not visible from outside", { bold: true }), run(path.sure ? ". This door is yours and it is open." : ". The owner is not confirmed. If it is yours, it is open.")]],
    ["3  SPREAD", [run("Takes stored passwords and moves to the next systems, also into other countries of the group.")]],
    ["4  HARM", [run(path.does)]]];
  steps.forEach((st, i) => {
    const y = 1.05 + i * 0.66;
    box(s, 0.4, y, 1.6, 0.56, i === 3 ? C.crit : C.tealDark);
    text(s, st[0], 0.4, y, 1.6, 0.56, { bold: true, color: C.white, align: "center", valign: "middle" });
    box(s, 2.0, y, 7.6, 0.56, C.light);
    text(s, st[1], 2.15, y, 7.3, 0.56, { valign: "middle" });
  });
  text(s, "BREAK IT EARLY", 0.4, 3.82, 9, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  list(path.stops).slice(0, 3).forEach((t, i) => text(s, [run(String(i + 1) + "  ", { bold: true, color: C.green }), run(t)], 0.4, 4.08 + i * 0.27, 9.2, 0.26, { fontSize: 10.5 }));
  text(s, [run("Group in this example: "), run(path.who, { bold: true })], 0.4, 5.0, 9.2, 0.22, { fontSize: 8.6, color: C.inkMuted });
})();

// 9 are you under attack now
(() => {
  const s = slide("ARE YOU UNDER ATTACK NOW?", "Four ways to know");
  const NAME = { attacks: "Your servers attack others", panel: "An attack program runs on your address", gone: "A page went away or says maintenance", names: "New names that look like yours and can send mail", claims: "Blackmailers name you" };
  const ST = { look: ["LOOK TODAY", C.crit, C.white], clear: ["nothing found", C.green, C.white], open: ["no answer", C.light, C.inkMuted] }, later = ["in version 2", C.light, C.inkMuted];
  text(s, "1  TRACES FROM OUTSIDE, CHECKED IN THIS RUN", 0.4, 0.98, 9.2, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 1 });
  table(s, 1.22, [3.6, 1.3, 3.2, 1.1], ["SIGN", "RESULT", "WHERE", "SOURCE"], list(signs.rows).map(r => { const t = r.state === "open" && d.version !== 2 && ["gone", "names"].includes(r.key) ? later : ST[r.state] || ST.open; return [{ text: NAME[r.key] || r.key, bold: true }, { text: t[0], fill: t[1], color: t[2], bold: true, align: "center", size: 8.4 }, { text: list(r.found).slice(0, 2).join("   "), mono: true, size: 8 }, { text: r.source, size: 8 }]; }), { rowH: 0.27 });
  const own = [["2  YOUR OWN LOG", "Upload a log of your web server or firewall on the page Attack check. It shows the attack itself: ARTEX, password guessing, one sender behind many addresses."],
    ["3  FREE SENSORS", "Order the free daily report of Shadowserver for your own network. It names 15 AI attack programs. Only you can order it, it takes one form."],
    ["4  BAIT", "Make a file with false keys on the page Attack check and put it where only an intruder looks. The first touch sends you an email."]];
  own.forEach((o, i) => {
    const x = 0.4 + i * 3.1;
    box(s, x, 3.02, 3.0, 1.42, C.light);
    text(s, o[0], x + 0.12, 3.08, 2.8, 0.24, { fontSize: 9.5, bold: true, color: C.tealDark });
    text(s, o[1], x + 0.12, 3.34, 2.78, 1.06, { fontSize: 9.2 });
  });
  note(s, 4.55, "Nobody can see from outside who knocks at your door. \"Nothing found\" never means \"not attacked\". Only way 2 shows an attack that runs now.", 0.46);
  if (signs.shadowserver) text(s, signs.shadowserver, 0.4, 5.08, 9.2, 0.18, { fontSize: 8, color: C.inkMuted });
})();

// 10 the others
if (others.length) (() => {
  const s = slide("THE OTHER COUNTRIES", "What stands open where the group has servers");
  const n = v => (v ? String(v) : "");
  table(s, 0.98, [1.75, 0.8, 0.7, 0.85, 0.95, 4.15], ["COUNTRY", "CRITICAL", "HIGH", "MEDIUM", "QUESTIONS", "FIRST THING TO LOOK AT"], others.slice(0, 12).map(o => [{ text: B.country(o.cc), bold: true }, { text: n(o.critical), align: "center", color: C.crit, bold: true }, { text: n(o.high), align: "center" }, { text: n(o.medium), align: "center" }, { text: n(o.ask), align: "center" },
    { text: [run(B.cut(B.I18N.T(o.first), 52), { breakLine: true }), run(list(o.hosts).slice(0, 2).join("   "), { fontFace: F.FM, fontSize: 7.4, color: C.inkMuted })], size: 8 }]), { rowH: 0.29, size: 8.6 });
  text(s, "Country = where the server stands, by the address register. A cloud server of your country can stand in another one.", 0.4, 5.1, 9.2, 0.18, { fontSize: 8, color: C.inkMuted });
})();

// 11 limits
(() => {
  const s = slide("WHAT THIS REPORT IS NOT", "Limits and sources");
  table(s, 1.0, [2.6, 6.6], ["POINT", "WHAT IT MEANS"], [["No prophecy", "It says who could attack you and why. Nobody knows who will."], ["A claim is a claim", "Criminals lie. Where only they say something, it is marked."], ["Visible is not broken", "An open door is no proof of a break-in, and no proof of a flaw."],
    ["Not every case is public", "Many companies never tell. The list of cases is too short, never too long."], ["Good for about 6 months", "Order a new run after that, or when something changes at your company."]].map(r => [{ text: r[0], bold: true }, r[1]]), { rowH: 0.46, size: 10 });
  text(s, [run("Sources: ", { bold: true }), run([...new Set(cases.map(c => c.src).concat(actors.map(a => a.src)))].join(" \u00b7 "))], 0.4, 3.78, 9.2, 1.0, { fontSize: 8.6, color: C.inkMuted });
  if (actors.some(a => list(a.methods).length)) text(s, "\u00a9 2026 The MITRE Corporation. This work is reproduced and distributed with the permission of The MITRE Corporation.", 0.4, 4.86, 9.2, 0.3, { fontSize: 7.6, color: C.inkMuted });
})();

D.save(process.argv[3] || "./" + String(cust).replace(/[^A-Za-z0-9]+/g, "_") + "_GEOPOL.pptx");

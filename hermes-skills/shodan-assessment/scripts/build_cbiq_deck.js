#!/usr/bin/env node
/* C-BIQ: what an attack would cost this company in this country. Input: cbiq.json, schema herkos.cbiq/2, made by losses.py.
   Both charts are drawn from the simulated years. When the company publishes no numbers, the report shows parts of a year's income and no money.
   Usage: node build_cbiq_deck.js <cbiq.json> [out.pptx] */
"use strict";
const B = require("./deck_base.js");
const d = B.read(process.argv[2] || "cbiq.json");
const list = v => (Array.isArray(v) ? v.filter(Boolean) : []);
const cust = d.customer || "Target", where = B.country(d.country) || "", m = d.money || {}, y = d.year || {}, sc = list(d.scenarios), real = list(d.real), others = list(d.others), pr = d.priced || {}, worst = d.worst || {};
const SYM = (d.currency && d.currency.symbol) || "$";
const ans = d.answers || {}, ins = d.insured, duty = list(d.duties);
const nums = list(d.numbers), mine = d.mine || {}, self = d.self || null, day = list(d.day), looked = list(d.looked), docs = list(d.docs);
const hereRows = list(mine.findings).map(f => [f, 0]).concat(list(mine.ask).map(f => [f, 1]));
const TOTAL = 10 + (real.length ? 1 : 0) + (others.length ? 1 : 0) + (self ? 1 : 0) + (day.length ? 1 : 0);
const D = B.deck(cust + " C-BIQ", "INTERNAL \u00b7 CONFIDENTIAL \u00b7 A MODEL WITH OPEN ASSUMPTIONS, NOT A MEASUREMENT", TOTAL);
const { C, F, box, text, slide, table, note } = D;
const run = (t, o) => ({ text: t, options: o || {} });
const pc = (v, n) => B.I18N.nfmt(v, n) + "%";
const dot = t => (/\.$/.test(t) ? t : t + ".");
const amt = v => (d.known ? B.I18N.money(v, SYM) : pc(100 * v, v < 0.01 ? 2 : 1));
const unit = d.known ? "" : "of a year's income";

// 1
D.title("WHAT WOULD", "IT COST YOU?", "C-BIQ", cust + (where ? " \u00b7 " + where : ""), [["COMPANY", cust], ["COUNTRY", where || "Whole company"], ["SIMULATED YEARS", B.I18N.nfmt(d.runs || 0)], ["MONEY", d.known ? "From your published numbers" : "Parts of a year's income"]]);

// 2 three numbers
(() => {
  const s = slide("IN SHORT", "Three numbers for the board");
  const cards = [["ONE BAD CASE", amt(worst.cost || 0), worst.name || "", C.crit], ["AN AVERAGE YEAR", amt(y.mean || 0), "All years together, the quiet ones too", C.tealDark], ["AFTER THE REPAIRS", amt(y.after || 0), "The same average year, with all repairs of this report", C.green]];
  cards.forEach((c, i) => {
    const x = 0.4 + i * 3.1;
    box(s, x, 1.05, 3.0, 1.75, c[3]);
    text(s, c[0], x, 1.13, 3.0, 0.25, { fontSize: 10, bold: true, color: C.white, align: "center", charSpacing: 1 });
    text(s, c[1], x, 1.42, 3.0, 0.62, { fontSize: 28, fontFace: F.FH, bold: true, color: C.white, align: "center", valign: "middle" });
    if (unit) text(s, unit, x, 2.02, 3.0, 0.2, { fontSize: 9, color: C.white, align: "center" });
    text(s, c[2], x + 0.15, 2.24, 2.7, 0.5, { fontSize: 9.5, color: C.white, align: "center" });
  });
  const lines = [[run(pc(y.none || 0, 0), { bold: true, color: C.tealDark }), run(" of the simulated years pass without a loss.")], [run("In 1 of 20 years the loss is above "), run(dot(amt(y.p95 || 0)), { bold: true, color: C.crit })], [run("In 1 of 100 years the loss is above "), run(dot(amt(y.p99 || 0)), { bold: true, color: C.crit })]];
  if (ins) lines.push([run("With your insurance "), run(amt(ins.mean), { bold: true, color: C.green }), run(" of an average year stay with you.")]);
  else if (worst.ofFunds) lines.push([run("The worst case would take "), run(pc(worst.ofFunds, 0), { bold: true, color: C.crit }), run(" of your own funds.")]);
  lines.forEach((l, i) => text(s, l, 0.4, 3.05 + i * 0.36, 9.2, 0.32, { fontSize: 12.5 }));
  note(s, 4.72, Object.keys(ans).length ? "Built on your own answers. Change one, and the years are rolled again." : d.known ? "Built on your published numbers. Five answers from you make it exact, see the last pages." : "We found no published numbers for this country yet, so we name no money. Five answers from you turn the parts into money.");
})();

// 3 what we know
(() => {
  const s = slide("WHAT WE KNOW ABOUT YOU", "The numbers behind this report");
  const ok = x => list(x).length;
  if (nums.length) {
    const sy = c => ({ USD: "$", EUR: "\u20ac", GBP: "\u00a3" }[c] || (c ? c + " " : ""));
    const cell = (r, strong) => (r ? { text: [run(B.I18N.money(r.value, sy(r.currency)), { bold: !!strong, color: strong ? C.tealDark : C.ink, breakLine: true }), run([r.end, r.src].filter(Boolean).join(" \u00b7 "), { fontSize: 6.8, color: C.inkMuted })], align: "right" } : { text: "\u2014", color: C.inkMuted, align: "right" });
    table(s, 0.98, [1.7, 2.5, 2.5, 2.5], ["NUMBER", where || "THE COMPANY", "NEWER THAN THE YEARLY REPORT", "THE WHOLE GROUP"], nums.slice(0, 7).map(r => [{ text: r.label, bold: true }, cell(r.year, true), cell(r.fresh), cell(r.group)]), { rowH: 0.4, size: 10 });
    const u = [];
    if (d.incomeHow === "estimated from the total assets") u.push(run("Income of a year, as we used it: "), run(B.I18N.money(d.incomeUsed, SYM), { bold: true }), run(". Estimated as 10 percent of the total assets. "));
    const pdf = docs.filter(x => x.numbers);
    if (pdf.length) u.push(run("Reports that we opened and read: "), run(pdf.map(x => x.url.split("/")[2] + " (" + x.pages + " " + B.I18N.T("pages") + ")").join(", ") + ". "));
    if (d.currency && d.currency.perUsd && d.currency.code !== "USD") u.push(run("1 dollar = "), run(B.I18N.nfmt(d.currency.perUsd, 2) + " " + d.currency.code, { bold: true }), run(", average of the year "), run(String(d.currency.rateYear) + " (World Bank)."));
    if (u.length) text(s, u, 0.4, 4.36, 9.2, 0.34, { fontSize: 8.8, color: C.inkMuted });
    note(s, 4.78, d.known ? "Every number stands word for word in its source. We count only with the company in this country." : "The company in this country publishes no income and no total assets. The group does, but its size is not yours, so we name no money.");
    return;
  }
  const L = [["total_assets", "Total assets"], ["own_funds", "Own funds"], ["income", "Income of a year"], ["profit", "Profit"], ["cash", "Cash at hand"], ["deposits", "Money of customers"]];
  const rows = L.map(([k, n]) => [{ text: n, bold: true }, m[k] ? { text: B.I18N.money(m[k], SYM), bold: true, color: C.tealDark, align: "right" } : { text: "not found", color: C.inkMuted, align: "right" }]);
  rows.push([{ text: "Customers", bold: true }, m.customers ? { text: B.I18N.nfmt(m.customers), bold: true, color: C.tealDark, align: "right" } : { text: "not found", color: C.inkMuted, align: "right" }]);
  table(s, 1.0, [2.6, 1.9], ["NUMBER", "VALUE"], rows, { rowH: 0.36, size: 10.5 });
  text(s, "WHAT WE COUNT", 5.2, 1.0, 4.4, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  text(s, [run("Only this country. ", { bold: true }), run("Servers in other countries are not priced here. They have their own page.")], 5.2, 1.26, 4.4, 0.5, { fontSize: 10.5 });
  const f = list(pr.findings), q = list(pr.ask);
  text(s, [run(String(f.length), { bold: true, color: C.crit }), run(" serious findings, confirmed", { breakLine: true })].concat(f.slice(0, 3).reduce((o, x) => o.concat([run((x.id || "") + "  ", { bold: true }), run(B.cut(B.I18N.T(x.title), 54), { breakLine: true })]), [])), 5.2, 1.85, 4.4, 1.0, { fontSize: 9.5 });
  text(s, [run(String(q.length), { bold: true, color: C.high }), run(" serious ones whose owner you must confirm", { breakLine: true })].concat(q.slice(0, 4).reduce((o, x) => o.concat([run((x.id || "") + "  ", { bold: true }), run(B.cut(B.I18N.T(x.title), 54), { breakLine: true })]), [])), 5.2, 2.9, 4.4, 1.2, { fontSize: 9.5 });
  if (d.incomeHow === "estimated from the total assets") text(s, [run("Income of a year, as we used it: "), run(B.I18N.money(d.incomeUsed, SYM), { bold: true }), run(". Estimated as 10 percent of the total assets.")], 0.4, 4.2, 9.2, 0.26, { fontSize: 9.5 });
  const pg = looked.reduce((a, x) => a + Number(x.pages || 0), 0);
  if (!m.source && ok(looked)) text(s, [run("Where we looked: ", { bold: true }), run(String(pg), { bold: true }), run(" public pages about the yearly report, the newest quarter and the group. None holds a number with proof.")], 0.4, 4.2, 9.2, 0.26, { fontSize: 9.5 });
  if (m.source) text(s, [run("Source: ", { bold: true }), run([m.source, m.name, m.asof].filter(Boolean).join(" \u00b7 "))], 0.4, 4.5, 9.2, 0.2, { fontSize: 8.6, color: C.inkMuted });
  note(s, 4.78, "An open question counts half as much as a confirmed finding. A yes or a no from you changes the numbers.");
})();

// 3b this country: what we found here
if (self) (() => {
  const s = slide("YOUR COUNTRY", "What stands open here, and what it can lead to");
  const nm = { theft: "Money is stolen", stop: "The business stands still", supplier: "A supplier fails", data: "Customer data is stolen" };
  const cards = [[String(self.all), "confirmed findings", C.tealDark], [String(self.ask), "open questions: is it yours?", C.high], [String(mine.services || 0), "services behind these questions", C.low]];
  cards.forEach((c, i) => { const x = 0.4 + i * 3.1; box(s, x, 0.98, 3.0, 0.5, c[2]); text(s, [run(c[0] + "  ", { bold: true, fontSize: 16, fontFace: F.FH }), run(c[1], { fontSize: 9.5 })], x + 0.12, 0.98, 2.8, 0.5, { color: i === 1 ? C.black : C.white, valign: "middle" }); });
  if (hereRows.length) table(s, 1.62, [0.9, 0.5, 3.7, 2.3, 1.8], ["LEVEL", "ID", "FINDING", "SERVER", "CAN LEAD TO"], hereRows.slice(0, 9).map(([f, q]) => { const [bg, fg] = D.SEV[f.sev] || D.SEV.LOW; return [{ text: f.sev, fill: bg, color: fg, bold: true, align: "center", size: 7.6 }, { text: f.id, bold: true }, { text: (q ? [run("Is it yours? ", { color: C.crit, bold: true })] : []).concat([run(B.cut(B.I18N.T(f.title), q ? 52 : 66))]) },
    { text: list(f.hosts).slice(0, 2).map(h => B.cut(h, 34)).join("\n") + (list(f.hosts).length > 2 ? "  +" + (list(f.hosts).length - 2) : ""), mono: true, size: 7.2 }, { text: list((mine.feeds || {})[f.id]).map(k => B.I18N.T(nm[k])).join(", "), size: 7.6 }]; }), { rowH: 0.3, size: 8.4 });
  else text(s, "Nothing of this company is visible in this country. Its servers stand in other countries, or behind a supplier.", 0.4, 1.8, 9.2, 0.5, { fontSize: 12 });
  note(s, 4.86, "An open question counts half as much as a confirmed finding. A yes or a no from you changes the numbers.", 0.36);
})();

// 3c one day
if (day.length) (() => {
  const s = slide("ONE DAY OF YOUR COMPANY", "What stands still when the systems stand still");
  day.slice(0, 6).forEach((r, i) => {
    const x = 0.4 + (i % 3) * 3.1, yy = 1.0 + Math.floor(i / 3) * 1.12;
    box(s, x, yy, 3.0, 1.0, i ? C.light : C.tealDark);
    text(s, r.money ? B.I18N.money(r.value, SYM) : B.I18N.nfmt(Math.round(r.value)), x, yy + 0.08, 3.0, 0.5, { fontSize: 20, fontFace: F.FH, bold: true, color: i ? C.tealDark : C.white, align: "center", valign: "middle" });
    text(s, [run(r.label)].concat(r.day ? [run(" \u00f7 365")] : []).concat(r.src ? [run("  " + r.src, { fontSize: 7, color: C.inkMuted })] : []), x + 0.1, yy + 0.6, 2.8, 0.34, { fontSize: 9, align: "center", color: i ? C.ink : C.white });
  });
  const stop = sc.find(x => x.id === "stop") || { cost: [0, 0, 0] }, dd = list(d.stopDays), yb = day.length > 3 ? 3.3 : 2.25;
  text(s, "HOW IT GOES IN YOUR TRADE", 0.4, yb, 9, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  table(s, yb + 0.26, [2.4, 4.4, 2.4], ["CASE", "WHAT IT MEANS FOR YOU", "LIKELY COST"], sc.slice(0, 4).map(x => [{ text: x.name, bold: true }, x.tell, { text: amt(x.cost[1]) + (unit ? " " + B.I18N.T(unit) : ""), bold: true, color: C.crit, align: "right" }]), { rowH: 0.26, size: 8.8 });
  if (dd.length) text(s, [run("Standstill in this trade, our assumption: "), run(dd[0] + " / " + dd[1] + " / " + dd[2], { bold: true }), run(" days (short, likely, long).")], 0.4, 4.93, 9.2, 0.22, { fontSize: 9, color: C.inkMuted });
})();

// 4 three cases
(() => {
  const s = slide("FOUR CASES", "What can happen, how likely, and what one case costs");
  table(s, 1.0, [3.35, 1.45, 1.2, 1.2, 1.2, 0.8], ["CASE", "CHANCE IN A YEAR", "LOW", "LIKELY", "HIGH", "DOORS"], sc.map(x => [{ text: [run(x.name, { bold: true, color: C.tealDark, fontSize: 11, breakLine: true }), run(x.tell, { color: C.inkMuted })] }, { text: pc(100 * x.chance, 0), align: "center", bold: true, size: 12 },
    { text: amt(x.cost[0]), align: "right" }, { text: amt(x.cost[1]), align: "right", bold: true }, { text: amt(x.cost[2]), align: "right", color: C.crit, bold: true }, { text: (list(x.doors.here).concat(list(x.doors.ask))).slice(0, 5).join(" "), size: 8 }]), { rowH: 0.56, size: 9.4 });
  text(s, "Ten open ports are one break-in, not ten. That is why we count cases and not findings.", 0.4, 3.62, 9.2, 0.28, { fontSize: 11.5, bold: true, color: C.tealDark });
  text(s, "The chance is our assumption: 10 percent for stolen money and for a supplier, 8 percent for the two others, up to twice as much when doors stand open. Doors = findings and questions that raise it.", 0.4, 3.94, 9.2, 0.5, { fontSize: 9.6 });
  if (unit) text(s, "All amounts are parts of a year's income.", 0.4, 4.42, 9.2, 0.24, { fontSize: 9.6 });
  note(s, 4.78, "You know your own past better than we do. Tell us how often it happened, and we roll the years again.");
})();

// 5 real cases
if (real.length) (() => {
  const s = slide("REAL LOSSES IN YOUR TRADE", "Where the range comes from");
  table(s, 1.0, [1.0, 1.2, 2.1, 3.4, 1.5], ["DAY", "COUNTRY", "WHO", "WHAT HAPPENED", "LOSS"], real.map(c => [c.day, B.country(c.cc), { text: c.who, bold: true }, c.what, { text: B.I18N.money(c.loss_usd, "$"), bold: true, color: C.crit, align: "right" }]), { rowH: 0.5, size: 9.4 });
  text(s, "Published cases are the big ones. Small ones stay secret, so our likely value lies below them.", 0.4, 4.35, 9.2, 0.3, { fontSize: 10 });
  text(s, [run("Source: ", { bold: true }), run([...new Set(real.map(c => c.src))].join(" \u00b7 "))], 0.4, 4.72, 9.2, 0.2, { fontSize: 8.6, color: C.inkMuted });
})();

// 6 curve
(() => {
  const s = slide("THE YEARS WE ROLLED", "How often a year costs more than a certain amount");
  const cv = d.curve || { steps: [], before: [], after: [] }, T = B.I18N.T;
  s.addChart(D.pres.charts.LINE, [{ name: T("Today"), labels: cv.steps.map(amt), values: cv.before }, { name: T("After the repairs"), labels: cv.steps.map(amt), values: cv.after }],
    { x: 0.4, y: 1.0, w: 9.2, h: 3.45, chartColors: [C.crit, C.green], lineSize: 3, showLegend: true, legendPos: "t", legendFontSize: 10, showTitle: false, catAxisLabelFontSize: 9, valAxisLabelFontSize: 9, valAxisLabelFormatCode: "0\"%\"", valAxisMinVal: 0, valGridLine: { color: "D8D6CF", size: 0.5 }, catGridLine: { style: "none" }, showCatAxisTitle: true, catAxisTitle: T("Loss in one year above"), catAxisTitleFontSize: 9 });
  text(s, [run(B.I18N.nfmt(d.runs || 0), { bold: true }), run(" years were really rolled with these four cases. The same input always gives the same curve.")], 0.4, 4.5, 9.2, 0.24, { fontSize: 9.6 });
  note(s, 4.82, "Read it like this: the red line says in how many of 100 years the loss is higher than the amount below it.", 0.38);
})();

// 7 repairs
(() => {
  const s = slide("WHAT EACH REPAIR IS WORTH", "Sorted by the loss it saves in an average year");
  const fx = list(d.fixes), top = Math.max(1e-9, ...fx.map(f => f.saves));
  fx.slice(0, 7).forEach((f, i) => {
    const yy = 1.0 + i * 0.46;
    text(s, f.name, 0.4, yy, 4.7, 0.4, { fontSize: 10.5, bold: i === 0, valign: "middle" });
    box(s, 5.2, yy + 0.06, 3.0, 0.28, C.light);
    box(s, 5.2, yy + 0.06, Math.max(0.04, 3.0 * f.saves / top), 0.28, C.green);
    text(s, amt(f.saves), 8.3, yy, 1.3, 0.4, { fontSize: 11, bold: true, color: C.tealDark, align: "right", valign: "middle" });
  });
  text(s, "Each bar is a new simulation with only this repair. Together they save less than the sum, because two repairs can stop the same case.", 0.4, 4.24, 9.2, 0.4, { fontSize: 9.4, color: C.inkMuted });
  note(s, 4.72, "A repair pays off when it costs less in a year than it saves. The effect of each repair is our assumption.");
})();

// 8 others
if (others.length) (() => {
  const s = slide("ALL COUNTRIES", "Your country first, then the others of the group");
  const first = self ? [[{ text: [run(B.country(self.cc), { bold: true }), run("  "), run("this report", { color: C.tealDark, bold: true, fontSize: 8.4 })], fill: C.evTint || "E8E6FB" }].concat([[self.serious, C.crit], [self.all, C.ink], [self.ask, C.ink]].map(v => ({ text: String(v[0]), align: "center", bold: true, color: v[1], fill: "E8E6FB" })))] : [];
  table(s, 1.0, [3.4, 2.0, 1.9, 1.9], ["COUNTRY", "SERIOUS FINDINGS", "ALL FINDINGS", "QUESTIONS"], first.concat(others.slice(0, self ? 10 : 11).map(o => [{ text: B.country(o.cc), bold: true }, { text: o.serious ? String(o.serious) : "", align: "center", bold: true, color: C.crit }, { text: o.all ? String(o.all) : "", align: "center" }, { text: o.ask ? String(o.ask) : "", align: "center" }])), { rowH: 0.31, size: 10 });
  note(s, 4.78, "Each company of the group has its own income and its own risk. Start a run with its country to get its price.");
})();

// 9 questions
(() => {
  const s = slide("FIVE ANSWERS MAKE IT EXACT", "What only you know");
  const said = [ans.day_income && B.I18N.money(ans.day_income, SYM), ans.max_payment && B.I18N.money(ans.max_payment, SYM), (ans.hours || ans.pay_days) && [ans.hours, ans.pay_days].filter(v => v != null).join(" / "),
    ans.customers && B.I18N.nfmt(ans.customers), ans.cover && B.I18N.money(ans.cover, SYM)];
  list(d.ask).slice(0, 5).forEach((q, i) => {
    const yy = 1.05 + i * 0.7;
    box(s, 0.4, yy, 0.5, 0.52, C.tealDark);
    text(s, String(i + 1), 0.4, yy, 0.5, 0.52, { fontSize: 16, fontFace: F.FH, bold: true, color: C.white, align: "center", valign: "middle" });
    box(s, 0.9, yy, 5.6, 0.52, C.light);
    text(s, q, 1.05, yy, 5.35, 0.52, { fontSize: 11, bold: true, valign: "middle" });
    s.addShape(D.pres.shapes.RECTANGLE, { x: 6.6, y: yy, w: 3.0, h: 0.52, fill: { color: C.white }, line: { color: C.tealDark, width: 1 } });
    if (said[i]) text(s, String(said[i]), 6.6, yy, 3.0, 0.52, { fontSize: 15, bold: true, color: C.tealDark, align: "center", valign: "middle" });
  });
  text(s, "Ask the finance director and the head of operations. One hour together is enough.", 0.4, 4.65, 9.2, 0.3, { fontSize: 10.5 });
})();

// 10 method
(() => {
  const s = slide("HOW WE COUNT", "Every assumption, open");
  const rows = [["Chance", "10 percent a year for stolen money and for a supplier, 8 percent for the two others. Open doors raise it, at most to twice as much."], ["Stolen money, bank", "370,000 to 10 million dollars, likely 1 million. From public cases of banks. Never more than a fifth of the cash at hand."], ["Stolen money, others", "0.05 to 3 percent of a year's income, likely 0.3 percent."],
    ["Standstill", [run(list(d.stopDays).length ? d.stopDays[0] + " / " + d.stopDays[1] + " / " + d.stopDays[2] + " " : "1 / 4 / 14 "), run("days in this trade (short, likely, long), with 60 percent of the income lost, plus repair of 0.3 to 3 percent of a year's income. A pay day costs three times as much.")]],
    ["Supplier fails", "0.3 to 3 days, likely 1, with 40 percent of the income lost."], ["Stolen data", "0.3 to 6 percent of a year's income, likely 1.5 percent."], ["Standards", "Open FAIR (how often, how much) and NIST IR 8286. The amounts between low and high follow a PERT curve."]];
  table(s, 1.0, [2.0, 7.2], ["POINT", "WHAT WE ASSUME"], rows.map(r => [{ text: r[0], bold: true }, r[1]]), { rowH: 0.44, size: 9.4 });
  if (Object.keys(ans).length) note(s, 4.72, "Where you gave an answer, it stands in the place of our assumption.");
  else note(s, 4.72, "Fines are not in it: the law of each country differs, and your lawyer knows it better.");
})();

// 11 whom to tell, and the insurance
(() => {
  const s = slide("AFTER AN ATTACK", "Whom you must tell, and what your insurance pays");
  if (duty.length) table(s, 1.0, [2.4, 4.1, 2.7], ["WHO", "WHEN", "LAW"], duty.slice(0, 4).map(r => [{ text: r.who, bold: true }, r.when, { text: r.law, size: 8.4, color: C.inkMuted }]), { rowH: 0.56, size: 9.4 });
  else { box(s, 0.4, 1.05, 9.2, 0.9, C.light); text(s, "We have not read the law of this country yet, so we name no time limit. Ask your lawyer today: whom must we tell, and within how many hours?", 0.6, 1.05, 8.8, 0.9, { fontSize: 12, bold: true, valign: "middle" }); }
  text(s, "YOUR INSURANCE", 0.4, 3.3, 9, 0.22, { fontSize: 9, bold: true, color: C.teal, charSpacing: 2 });
  if (ins) {
    const L = [["Average year before the insurance", amt(y.mean || 0), C.crit], ["Average year, what stays with you", amt(ins.mean), C.green], ["1 of 100 years, what stays with you", amt(ins.p99), C.high]];
    L.forEach((c, i) => { const x = 0.4 + i * 3.1; box(s, x, 3.56, 3.0, 0.86, C.light); text(s, c[1], x, 3.6, 3.0, 0.42, { fontSize: 18, fontFace: F.FH, bold: true, color: c[2], align: "center", valign: "middle" }); text(s, c[0], x + 0.1, 4.04, 2.8, 0.34, { fontSize: 9, align: "center" }); });
  } else text(s, "You have not told us what your insurance pays. Ask three things: how much does it pay for one attack, how much do you bear yourself, and what is excluded? Stolen money is often excluded.", 0.4, 3.58, 9.2, 0.7, { fontSize: 11 });
  note(s, 4.72, "This is a reminder, not legal advice. A local lawyer has to check it before you rely on it.");
})();

// 12 next
(() => {
  const s = slide("WHAT TO DO NOW", "Three steps");
  const top = list(d.fixes)[0] || {};
  [["THIS WEEK", "Answer the open questions about servers in this country. Each yes or no changes the numbers."], ["THIS MONTH", top.name || "Install the open security updates"], ["THIS QUARTER", "Give us the five answers. We roll the years again and show the board what changed."]].forEach((r, i) => {
    const yy = 1.15 + i * 1.05;
    box(s, 0.4, yy, 2.0, 0.85, [C.crit, C.high, C.green][i]);
    text(s, r[0], 0.4, yy, 2.0, 0.85, { fontSize: 13, bold: true, color: i === 1 ? C.black : C.white, align: "center", valign: "middle" });
    box(s, 2.4, yy, 7.2, 0.85, C.light);
    text(s, r[1], 2.6, yy, 6.8, 0.85, { fontSize: 13, valign: "middle" });
  });
})();

D.save(process.argv[3] || "./" + String(cust).replace(/[^A-Za-z0-9]+/g, "_") + "_C-BIQ.pptx");

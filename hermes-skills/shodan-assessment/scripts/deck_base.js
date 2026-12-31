/* deck_base.js - what the GEOPOL and the C-BIQ report share: page, head, foot, table, badge, country names, money. One home. */
"use strict";
const fs = require("fs");
const pptxgen = require("pptxgenjs");
const BRAND = require("./brand.js");
const CREED = require("./creed.js");
const I18N = require("./i18n/deck_i18n");
const LOC = I18N.LANG === "en" ? "en-GB" : I18N.LOCALE;
const REG = (() => { try { return new Intl.DisplayNames([LOC], { type: "region" }); } catch (e) { return null; } })();

function read(file) {
  try { return JSON.parse(fs.readFileSync(file, "utf8")); }
  catch (e) { console.error("Cannot read/parse " + file + ": " + e.message); process.exit(1); }
}
const country = cc => { try { return /^[A-Z]{2}$/.test(cc || "") && REG ? REG.of(cc) : (cc || ""); } catch (e) { return cc; } };
const cut = (t, n) => { t = String(t == null ? "" : t).replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n - 1).replace(/\s+\S*$/, "") + "\u2026" : t; };

function deck(title, foot, total) {
  const pres = I18N.install(new pptxgen());
  pres.layout = "LAYOUT_16x9"; pres.author = "S4Biz Group"; pres.title = title;
  const C = BRAND.palette({ teal: "22D3EE", tealMid: "7C3AED", tealDark: "4F46E5", black: "121212", light: "ECECED", crit: "F20C36", high: "FF7900", med: "FFC33C", low: "474946",
    ink: "1A1A1A", inkMuted: "5B6470", white: "FFFFFF", evBg: "4F46E5", evInk: "ECECED", green: "1E9E6A", gold: "F7C844" });
  const F = BRAND.fonts({ FH: "Georgia", FB: "Calibri", FM: "Consolas", FD: "Arial Black", FA: "Arial" });
  const SEV = { CRITICAL: [C.crit, C.white], HIGH: [C.high, C.black], MEDIUM: [C.med, C.black], LOW: [C.low, C.white] };
  const box = (s, x, y, w, h, color) => s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color }, line: { type: "none" } });
  const text = (s, t, x, y, w, h, o) => s.addText(t, Object.assign({ x, y, w, h, fontSize: 10, fontFace: F.FB, color: C.ink, margin: 0, valign: "top" }, o || {}));
  let page = 0;
  const mark = (s, color) => {
    for (let i = 0; i < 3; i++) s.addShape(pres.shapes.RIGHT_TRIANGLE, { x: 8.30 + i * 0.14, y: 5.34, w: 0.11, h: 0.16, fill: { color }, line: { type: "none" }, rotate: 90 });
    s.addText("\u00bb\u00bb " + page + "/" + total, { x: 8.62, y: 5.28, w: 1.23, h: 0.28, fontSize: 9, fontFace: F.FB, color, bold: true, align: "right", valign: "middle", margin: 0 });
  };
  function slide(eyebrow, head) {
    page++;
    const s = pres.addSlide(); s.background = { color: C.white };
    text(s, eyebrow, 0.4, 0.22, 7.3, 0.22, { fontSize: 9, color: C.teal, bold: true, charSpacing: 3 });
    text(s, head, 0.4, 0.46, 9.2, 0.42, { fontSize: 18, fontFace: F.FH, color: C.tealDark, bold: true });
    BRAND.mark(s, { x: 7.9, y: 0.16, w: 2.0, h: 0.28, fontSize: 12, fontFace: F.FA, color: C.tealDark });
    text(s, foot, 0.4, 5.34, 7.7, 0.2, { fontSize: 7, color: C.inkMuted, charSpacing: 1, valign: "middle" });
    mark(s, C.tealDark);
    return s;
  }
  /* rows: arrays of strings or cells {text, bold, color, fill, align, mono}. One real table, so that nobody has to move boxes. */
  function table(s, y, colW, head, rows, o) {
    o = o || {};
    const cell = (c, z) => {
      c = (c && typeof c === "object" && !Array.isArray(c)) ? c : { text: c };
      return { text: Array.isArray(c.text) ? c.text : String(c.text == null ? "" : c.text), options: { fill: { color: c.fill || z }, color: c.color || C.ink, bold: !!c.bold, align: c.align || "left", fontFace: c.mono ? F.FM : F.FB, fontSize: c.size || o.size || 9, valign: "middle" } };
    };
    const side = i => { const r = rows.find(x => x[i] && typeof x[i] === "object" && x[i].align); return r ? r[i].align : "left"; };
    const all = [head.map((h, i) => ({ text: h, options: { fill: { color: C.tealDark }, color: C.white, bold: true, fontSize: 8.4, valign: "middle", align: side(i), fontFace: F.FB } }))]
      .concat(rows.map((r, i) => r.map(c => cell(c, i % 2 ? C.light : C.white))));
    s.addTable(all, { x: o.x || 0.4, y, w: colW.reduce((a, b) => a + b, 0), colW, rowH: [0.26].concat(rows.map(() => o.rowH || 0.36)), border: { type: "none" }, margin: [0.02, 0.07, 0.02, 0.07] });
  }
  function badge(s, sev, x, y) {
    const [bg, fg] = SEV[sev] || SEV.LOW;
    box(s, x, y, 1.0, 0.27, bg);
    text(s, sev, x, y, 1.0, 0.27, { fontSize: 9, bold: true, color: fg, align: "center", valign: "middle" });
  }
  function note(s, y, t, h) {
    box(s, 0.4, y, 9.2, h || 0.42, C.light);
    text(s, t, 0.55, y, 8.9, h || 0.42, { fontSize: 10, bold: true, color: C.tealDark, valign: "middle" });
  }
  function title(big1, big2, name, line, cells) {
    page++;
    const s = pres.addSlide(); s.background = { color: C.teal };
    for (let i = 0; i < 3; i++) s.addShape(pres.shapes.ISOSCELES_TRIANGLE, { x: 5.9, y: 0.05 + i * 2.02, w: 5.0, h: 1.95, fill: { color: C.white }, line: { type: "none" } });
    BRAND.mark(s, { x: 7.9, y: 0.18, w: 2.0, h: 0.32, fontSize: 13, fontFace: F.FA, color: C.black });
    text(s, name, 0.5, 1.0, 8.7, 0.3, { fontSize: 11, fontFace: F.FA, bold: true, color: C.black, charSpacing: 2 });
    text(s, big1, 0.5, 1.4, 9, 0.9, { fontSize: 40, fontFace: F.FD, bold: true, color: C.black, valign: "middle" });
    text(s, big2, 0.5, 2.25, 9, 0.9, { fontSize: 40, fontFace: F.FD, bold: true, color: C.black, valign: "middle" });
    text(s, line, 0.5, 3.2, 8.8, 0.36, { fontSize: 13, fontFace: F.FA, color: C.black });
    CREED.draw(pres, s, { y: 3.66, color: C.black, accent: C.white, fontFace: F.FB });
    box(s, 0, 4.5, 10, 1.125, C.tealDark);
    cells.forEach((c, i) => {
      const x = 0.5 + i * 2.32;
      text(s, c[0], x, 4.64, 2.2, 0.2, { fontSize: 8, bold: true, color: C.teal, charSpacing: 1 });
      text(s, c[1], x, 4.86, 2.2, 0.56, { fontSize: 9.5, color: C.white });
    });
  }
  const save = out => pres.writeFile({ fileName: out }).then(fn => {
    if (page !== total) { console.error("page numbers are wrong: " + page + " of " + total); process.exit(1); }
    console.log("WROTE " + fn + "  slides: " + page + "/" + total);
  }).catch(e => { console.error(e); process.exit(1); });
  return { pres, C, F, SEV, box, text, slide, table, badge, note, title, save };
}
module.exports = { read, country, cut, deck, I18N };

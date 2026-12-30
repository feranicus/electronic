/* pptx_out.js - the last step of every deck: a PowerPoint file that opens everywhere, on the first try.
 *
 * pptxgenjs writes three things strict programs do not like (measured on 7 of our own files, 30 Dec 2026):
 *   1. its table of contents names a slide master for every slide, and only the first one is in the file.
 *      PowerPoint says "repair", some phones refuse. A deck of 21 slides promised 21 masters that were not there
 *   2. empty folder entries in the ZIP
 *   3. nothing is compressed, so a file is up to ten times bigger than needed
 * A fault here never costs the deck: then the file stays as the library wrote it, and the log says so.
 */
"use strict";
const fs = require("fs");
const JSZip = require("jszip");

async function clean(file) {
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  const out = new JSZip(), names = Object.keys(zip.files).filter(n => !zip.files[n].dir);
  const have = new Set(names.map(n => "/" + n));
  // [Content_Types].xml has to be the first entry: some readers look only there.
  names.sort((a, b) => (b === "[Content_Types].xml") - (a === "[Content_Types].xml"));
  let gone = 0;
  for (const n of names) {
    let data = await zip.files[n].async("nodebuffer");
    if (n === "[Content_Types].xml") {
      const seen = new Set();
      data = Buffer.from(data.toString("utf8").replace(/<Override\b[^>]*?PartName="([^"]+)"[^>]*?\/>/g, (all, part) => {
        if (!have.has(part) || seen.has(part)) { gone++; return ""; }
        seen.add(part);
        return all;
      }), "utf8");
    }
    out.file(n, data, { createFolders: false });
  }
  const buf = await out.generateAsync({ type: "nodebuffer", compression: "DEFLATE", compressionOptions: { level: 6 } });
  fs.writeFileSync(file + ".tmp", buf);
  fs.renameSync(file + ".tmp", file);
  return gone;
}

function install(pres) {
  if (!pres || typeof pres.writeFile !== "function" || pres.__clean) return pres;
  const write = pres.writeFile.bind(pres);
  pres.__clean = true;
  pres.writeFile = async function (o) {
    const made = await write(o);
    const file = typeof o === "string" ? o : (o && o.fileName) || made;
    try { await clean(file); }
    catch (e) { console.error("[pptx] the file was not cleaned: " + e.message); }
    return made;
  };
  return pres;
}
module.exports = { install, clean };

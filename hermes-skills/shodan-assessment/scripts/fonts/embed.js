/**
 * The design-system fonts (Manrope, Space Grotesk; SIL OFL 1.1, see OFL-*.txt) as one inline
 * <style> with base64 data: URLs. A report is a file handed to a customer: opening it must not
 * send the reader's IP to any third party, and it must look the same offline.
 */
const fs = require("fs");
const path = require("path");

module.exports = function fontStyle() {
  const css = fs.readFileSync(path.join(__dirname, "fonts.css"), "utf8").replace(
    /url\(([\w.-]+\.woff2)\)/g,
    (m, f) => "url(data:font/woff2;base64," + fs.readFileSync(path.join(__dirname, f)).toString("base64") + ")");
  return "<style>\n" + css + "</style>\n";
};

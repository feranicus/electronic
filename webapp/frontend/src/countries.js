// The countries the engine knows (places.py is the one home, tests/test_countries.py compares the two). Names come from the browser.
const CODES = "AE AL AM AO AR AT AU AZ BA BD BE BF BG BH BI BJ BO BR BW BY CA CD CF CH CI CL CM CN CO CR CV CY CZ DE DJ DK DO DZ EC EE EG ER ES ET FI FR GA GB GE GH GM GN GQ GR GT GW HK HN HR HU ID IE IL IN IQ IR IS IT JM JO JP KE KG KH KM KR KW KZ LA LB LI LK LR LS LT LU LV LY MA MC MD ME MG MK ML MM MN MR MT MU MW MX MY MZ NA NE NG NI NL NO NP NZ OM PA PE PH PK PL PT PY QA RO RS RU RW SA SC SD SE SG SI SK SL SN SO SS ST SV SZ TD TG TH TJ TM TN TR TW TZ UA UG US UY UZ VE VN YE ZA ZM ZW".split(" ");
const made = {};
export function countryList(lang) {
  if (!made[lang]) {
    let names = null;
    try { names = new Intl.DisplayNames([lang || "en"], { type: "region" }); } catch { /* an old browser shows the codes */ }
    made[lang] = CODES.map((c) => [c, (names && names.of(c)) || c]).sort((a, b) => a[1].localeCompare(b[1], lang || "en"));
  }
  return made[lang];
}

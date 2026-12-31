# GEOPOL and C-BIQ about one company in one country (31 Dec 2026)

**What was wrong, measured on a real run.** The company sits in one African country, the report was made for it.
* GEOPOL took its groups from a fixed list of five. A bank in Africa and a factory in Germany got the same names, points (73, 49, 32, 32) and
  sentences ("targets mid-market industry across DACH"). Version 1 and version 2 differed in four numbers.
* C-BIQ had one price for each kind of finding ("exposed VPN: 25 to 90 million euros"), whatever the size of the company. The result was up to 52 million euros a
  year for a bank whose own funds are about that much. All six priced findings stood in other countries, none in the country of the report.
* The slides said "10,000 Monte-Carlo runs". None was made: the distribution and the curve were numbers in the code.

**Now.** `threats.py`: each group earns points (place, trade, open door, active, minus broken up), each point has a source or a server, and groups that
do not fit are listed with the reason. Cases and groups live in `threat_library.json`, public sources only, no customer of ours in it. `losses.py`: three cases instead of
a price for each finding, scaled to the company's published numbers of THAT country, 10,000 years really rolled with a fixed start number, each repair
rolled again. No published number = no money in the report, only parts of a year's income. Findings of other countries have their own page and no price.
The deep research asks two questions more (`threat_questions`): attacks around the company, and its published numbers. A case or a number without its
sentence word for word in a page does not count. Public cases help the next company in the same country and trade (`threats.remember`), what concerns the
customer himself stays in his run.

**Is somebody attacking them now?** Nobody can see from outside who knocks at a server, Shodan included. So four ways, on a page of every GEOPOL:
traces from outside (`attacked.py`: own servers on the list of blocklist.de, consoles of 13 AI attack programs on own addresses, pages that went away, look-alike names, claims of
blackmailers), the own log (`attackcheck.py`, page "Attack check", in memory only), Shadowserver's free report that only the owner of a network gets, and bait.
The log check knows six signs. "mask" is what we saw on our own servers on 18 September 2026; "variety" and "ladder" are what Microsoft calls the most
reliable sign of ARTEX: many different requests and variations of one trick at machine speed. Names are the weakest sign.

**Limits.** The chances (10, 8, 8 percent) and the effect of the repairs are our assumptions and are printed. The library is short: more cases come with each deep run.
A country is where a server stands by the address register. A name in a certificate is no open door and gives no point.

## The same evening: the ten next ways, built

**CVE Radar.** The owner asked why PHP and React Router were not on the list. Measured on the live list: PHP2Shell (CVE-2026-109618, on CISA's list since 26 October, EPSS 0.99999, about four million visible servers) had
50 points. Twelve rows had 60 points with nothing for being new: flaws from 2023 to 2025, carried by "used by ransomware groups" (15 points). Second cause: CISA's enrichment (10 points) was asked for the first 60 rows only, so PHP never got it.
Now: a product's reach counts (`products.REACH`, counted on shodan.io), 20 points instead of 15 for the first 120 days, 10 for ransomware, 15 for visible, enrichment for the first 150 rows, at most 8 rows older than a year. Twelve products were
missing in the table (WordPress, OpenSSH, MikroTik, React Router ...). React Router is on NO official list of used flaws (checked on CISA's file of 30 December, EPSS 0.3 to 1.7 percent). One website says the opposite of CVE-2026-42211; CISA's own file does not
have it. So it stands in a second list, "new and serious, not on a list of used flaws", from the GitHub Advisory Database. The two lists are never mixed.

**GEOPOL.** `groupfacts.py`: methods by MITRE ATT&CK and victims by MISP galaxy, renewed once a week, 22 methods in plain words. A group that comes only from the list gets MEDIUM at most: no recent case stands behind it. `countrynews.py`: articles of the
country's newspapers in 13 weeks (GDELT); a theme that did not answer is missing, never zero. IODA (internet outages) was left out: its repository allows other than academic use only after a permission.

**C-BIQ.** Four cases instead of three (a supplier that fails), pay days, insurance, and the customer's own answers on the page (`extras.py`, `losses.clean`). `duties.py`: whom to tell and how fast, only from laws somebody read; a country without a row gets a question
for the lawyer, not an invented time.

**Weekly letter, bait, Shadowserver.** The letter is sent only when something is new. The bait answers a real and an invented token the same way, and the false login page has no field names, so no password can reach us. Shadowserver's table is read on the page Attack check.

**The scan that called a silent registry "CRITICAL".** Trivy fetched the image twice by itself; the second time the registry said "manifest unknown". Now one `docker pull` with six tries, then two looks at the local copy, and three different endings: clean, flaw, could not run.

**Not seen live:** GDELT refused our address all evening (429), so its form is tested with written examples only.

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

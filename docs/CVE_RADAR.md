# CVE Radar, security notices, leak watch, alarm watch

Built 30 December 2026. Tested here with replayed data, the Shodan searches were asked live on shodan.io. Not yet seen live on herkos.net.

## In one picture

```mermaid
flowchart LR
  A[CISA KEV<br/>ENISA EUVD<br/>FIRST EPSS<br/>NIST NVD<br/>BSI CERT-Bund] -->|every 6 hours| R[radar.py<br/>30 flaws, ranked by code]
  R --> D[Findings report<br/>why you, what to do, how we help]
  R --> P[Sales campaign<br/>page CVE Radar]
  P -->|flaw + country| S[Shodan<br/>who shows it]
  S --> O[Owner = name in the<br/>server's own certificate]
  O --> E[Exa: company, country,<br/>LangGraph: CISO, IT, director]
  E --> L[Notice to abuse@ or security@<br/>LinkedIn text for people]
  L --> Y{a person says yes}
  Y -->|still open in Shodan?| M[email leaves]
```

## Which lists, and what they need

| List | What it tells | Key | Cost |
|---|---|---|---|
| [CISA KEV](https://github.com/cisagov/kev-data) | used by attackers, since when, ransomware, the vendor's page | none | free |
| [ENISA EUVD](https://euvd.enisa.europa.eu/) | the same question answered in Europe | none | free |
| [FIRST EPSS](https://www.first.org/epss/) | chance of an attack in the next 30 days | none | free |
| [NIST NVD](https://nvd.nist.gov/developers) | affected versions, severity | none, 5 questions in 30 seconds | free |
| [BSI CERT-Bund](https://wid.cert-bund.de/) | German warnings by product | none | free |
| [CISA Vulnrichment](https://github.com/cisagov/vulnrichment) | can the attack be automated, does it give full control | none | free |
| [endoflife.date](https://endoflife.date/) | since when a version gets no more repairs (findings report) | none | free |

No database has to be connected or hosted. A list that does not answer is named on the page, its last copy is used.

## The points (100)

New: up to 30. Chance of an attack: up to 15. Visible from outside: 20. Ransomware: 15. Can be automated: 5. Gives full control: 5. Also on the
European list: 5. BSI warns now: 5.
At most two flaws of one product. No model ranks anything.

## How sure are we?

| Shodan shows | We say |
|---|---|
| its own test of this flaw answered | "answered as open" |
| a version that NVD lists | "one of the affected versions" |
| the product, no version | "please check the version, it may already be repaired" |
| a version that is not affected | nothing, no letter |

`products.py` is the one table of products. Add a product there: how it names itself, which rows of CISA's list concern it, which
Shodan search finds it. Ask the search on shodan.io first. A search with no answer in the whole world is a wrong search.

## Security notices, step by step

1. Sales campaign, **CVE Radar**: open a flaw, press **Warn the companies that have it**. Or: Campaigns, New campaign, Security notices.
2. Choose the country. **How many servers?** is free at Shodan.
3. Create, then Start. One search page of 100 servers takes one Shodan credit.
4. **Emails**: read and approve the first 20.
5. **LinkedIn**: the texts for people appear one day after the letter has left.

| Rule | Why |
|---|---|
| The owner is the name in the certificate, never the network | the network belongs to a provider |
| abuse@ first, then security@ | [RFC 2142](https://www.rfc-editor.org/rfc/rfc2142) reserves these names for this |
| People get a mail only where the country is "open" | a first mail to a person without a yes is not allowed everywhere. Rules, Countries changes a line |
| No offer of help in closed countries, only "if you have a question, answer" | a warning with an offer is an advertisement in some countries |
| The details never stand in the LinkedIn text | they belong to the security mailbox |
| Directly before sending Shodan is asked again | closed meanwhile = no letter |
| A customer or partner of ours is called, not mailed | |
| A company marked as under attack gets no letter | a person calls |

## Leak watch

Once a day: posts of ransomware groups ([RansomLook](https://www.ransomlook.io), CC BY 4.0), known breaches
([Have I Been Pwned](https://haveibeenpwned.com), CC BY 4.0), fake sites ([CERT Polska](https://cert.pl/en/warning-list/), Polish users).
The lists are loaded whole and compared here, so no source learns our customers. A person confirms every hit. A confirmed claim marks
the company as under attack: then no normal assessment starts.

**Which doors were open?** (administrator, on a marked company) reads up to 150 confirmed addresses from Shodan's history in a process that can
talk to Shodan only (`egress.py`). The answer is an order of work with a counter-argument, a proof and a clearing test for each door.
The order was not yet tested on known cases: do that with five public cases before a customer sees it.

## Alarm watch: big companies of Europe and Angola

`webapp/backend/app/sentinel.py`. It works by itself, nobody enters a list. Page: Sales campaign, Leak watch, first box.

**Who is watched:** the 100 biggest companies of each EU country, the UK, Switzerland, Norway, Iceland and Ukraine, and all companies of Angola with a
website, from [Wikidata](https://www.wikidata.org) (CC0), one country in each pass, new every week.

| Sign | Source | How often |
|---|---|---|
| newspapers report an attack | [GDELT](https://www.gdeltproject.org/), 65 languages, free with its name | every hour |
| a ransomware group names it | RansomLook | every day |
| a wave of fake sites with its name | CERT Polska; [Phishing.Database](https://github.com/Phishing-Database/Phishing.Database) (MIT) | every day |
| newly registered names with its name and a bait (login, payment, parcel, long number), all countries. 2 in a quiet week: warning, 10: wave | every name registered that day, about 380,000, by [smet.cz](https://smet.cz/) (CC BY 4.0) | every day, compared with the eight weeks before |
| its own service in a known breach | Have I Been Pwned | every day |
| a device under fresh attack answers there | Shodan's store and the CVE Radar, 50 companies in one question | every day, each group again after two weeks |
| new names that look like its own | [dnstwist](https://github.com/elceef/dnstwist) and public DNS, 15 companies a day | every day |

**RED ALERT** (Telegram and email at once, with a report as a file): a group names the company; or three different newspapers report an attack on it;
or 20 new fake sites or newly registered names in a week and four times the usual number, and Jev says they pretend to be the company; or two different proven signs within 14 days. A visible product plus some new names
is no alarm: that is the normal day of a big company. **Warning:** one sign alone, one list a day. More than 8 reds on a day end in one line.

Code finds, Jev reads (is the company itself attacked, or does it only warn others?), code decides. If Telegram or Gmail does not answer, it is tried
again every ten minutes for a day. **Nothing is written to the company by the machine.** The report has a text for them, a person sends it. A red alarm
by a claim or by the news also stops normal assessments of that company. "False alarm" silences these signs for 60 days.
Off: `SENTINEL=0`. The test server has it off, otherwise each alarm would come twice. Shodan pages a day: `SENTINEL_CREDITS` (100).

**Measured on 30 December 2026** with 129,410 real entries of the Polish list: the rule finds a real wave against customers of one large energy group
(31 fake payment and login sites in 6 days, before that 0 or 1 a week) and stays quiet for a shop that has hundreds every week.
**Measured on 25,433,435 newly registered names** of 28 October to 29 December (smet.cz) with 41 big brands: 1,936 names carry a brand, 160 of them also a
bait, and these are nearly all fraud: five "loginuser, verifyuser" names of one bank on one day, 23 parcel names of one carrier in a week. For the energy group
above two bait names were registered on 15 December, two days before the wave on the Polish list began. Not seen by this list: fake pages that are only a
subdomain of a foreign name. For these the next step is our own stream of new certificates.
**What it would not have seen:** a big attack in December had no wave of fake sites before it. There only the sign "device under fresh attack" was
visible in the week before, and one such sign alone is a warning, not red.

## The promise

"No scan, no login, no attack. Public sources and the public website, under our own name." What we open ourselves stands in the log of
each run (`contact.py`). The signed partner contracts still carry the old words ("no packet"): that needs an addendum.

## What we take from open source, and what not

Licences read at GitHub on 30 December 2026.

| Project | Licence | Decision |
|---|---|---|
| CISA KEV, EPSS, NVD, EUVD, BSI | free data | **in** |
| RansomLook, HIBP breach list, CERT Polska list | CC BY 4.0, free | **in**, as data |
| [CISA Vulnrichment](https://github.com/cisagov/vulnrichment) | CC0 | **in**: "can be automated" and "full control" give points |
| [endoflife.date](https://github.com/endoflife-date/endoflife.date) | MIT | **in**: "out of support" for every product it knows |
| [dnstwist](https://github.com/elceef/dnstwist) | Apache 2.0 | **in**: names that look like a company's |
| Wikidata, GDELT, Phishing.Database | CC0; free with its name; MIT | **in**: alarm watch |
| [smet.cz new domains](https://github.com/smetcz/newly-registered-domains) | CC BY 4.0, commercial use allowed | **in**: does what we wanted from urlscan.io, for the whole world |
| [certstream-server-rust](https://github.com/reloading01/certstream-server-rust) | MIT | next: new certificates by the second, sees names below a foreign domain too |
| [nuclei-templates](https://github.com/projectdiscovery/nuclei-templates) | MIT | later: it tests servers actively, so only with a written order of the customer. Its version checks are useful for our table |
| [Artemis](https://github.com/CERT-Polska/Artemis) | BSD 3 | later: active scanner, same condition |
| [Vulnerability-Lookup](https://github.com/vulnerability-lookup/vulnerability-lookup), [cve-search](https://github.com/cve-search/cve-search), [IntelOwl](https://github.com/intelowlproject/IntelOwl) | AGPL 3.0 | not needed: our five lists answer the same. As a separate service only |
| [urlscan.io](https://urlscan.io/pricing/) | paid | not in. The price of the OEM plan is not public (sales@urlscan.io). Free account: personal use only. Paid plans forbid automatic warnings to third parties, only OEM allows them. The goal is reached without it (smet.cz). A letter asks for their yes as an extra source |
| Shodan CVEDB | paid for business | not used |

## Two lists (31 December 2026)

1. **Used by attackers**: on CISA's or ENISA's list. 100 points: new 30, likely 15, visible 15, ransomware 10, reach 10, ENISA 5, BSI 5, runs by itself 5, full control 5. At most 2 rows of one product and 8 rows older than a year.
2. **New and serious, not on a list of used flaws**: critical and high advisories of the last 120 days for the parts very many websites are made of (`radar.WATCH`). Source: GitHub Advisory Database, CC BY 4.0.

Reach = servers in the world that answered to the product's own searches on shodan.io, counted on 30 and 31 December 2026 (`products.REACH`).

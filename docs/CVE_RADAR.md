# CVE Radar, security notices, leak watch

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

No database has to be connected or hosted. A list that does not answer is named on the page, its last copy is used.

## The points (100)

New: up to 35. Chance of an attack: up to 20. Visible from outside: 20. Ransomware: 15. Also on the European list: 5. BSI warns now: 5.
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

## The promise

"No scan, no login, no attack. Public sources and the public website, under our own name." What we open ourselves stands in the log of
each run (`contact.py`). The signed partner contracts still carry the old words ("no packet"): that needs an addendum.

## What we take from open source, and what not

Licences read at GitHub on 30 December 2026.

| Project | Licence | Decision |
|---|---|---|
| CISA KEV, EPSS, NVD, EUVD, BSI | free data | **in** |
| RansomLook, HIBP breach list, CERT Polska list | CC BY 4.0, free | **in**, as data |
| [CISA Vulnrichment](https://github.com/cisagov/vulnrichment) | CC0 | next: "can be automated" and "full control" as two more facts for the points |
| [endoflife.date](https://github.com/endoflife-date/endoflife.date) | MIT | next: "out of support" for every product instead of our short list |
| [dnstwist](https://github.com/elceef/dnstwist) | Apache 2.0 | next: names that look like a customer's |
| [nuclei-templates](https://github.com/projectdiscovery/nuclei-templates) | MIT | later: it tests servers actively, so only with a written order of the customer. Its version checks are useful for our table |
| [Artemis](https://github.com/CERT-Polska/Artemis) | BSD 3 | later: active scanner, same condition |
| [Vulnerability-Lookup](https://github.com/vulnerability-lookup/vulnerability-lookup), [cve-search](https://github.com/cve-search/cve-search), [IntelOwl](https://github.com/intelowlproject/IntelOwl) | AGPL 3.0 | not needed: our five lists answer the same. As a separate service only |
| [urlscan.io](https://urlscan.io/pricing/) | paid | the free account is for personal, not commercial use. Data in a product for customers needs their OEM plan |
| Shodan CVEDB | paid for business | not used |

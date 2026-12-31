# 30 December 2026: proof, API, homepage names, Perseus asks first, clean PowerPoint files

**Asked:** five things that came up in talks with a bank and with partners. Owner's yes on 30 December.

1. **PowerPoint "repair".** Measured on 7 of our files: pptxgenjs promises one slide master for each slide, only the first is in the file; 19 empty folder entries; nothing is compressed.
   `pptx_out.js` repairs it after every write, for every deck. A fault there leaves the file as it was. A 17-page deck passes the schema check.
2. **Proof.** Every finding says source, day, and `tested`, `version`, `observed` or `visible`. The weakest line speaks for the finding. A flaw counts only for kinds about flaws:
   a flaw of the web server proves nothing about its certificate.
3. **JSON, CSV, API, webhook.** `docs/API.md`. One way to start a run (`_start_assessment`) for the page and the key, so the stops can not differ. A webhook address is chosen by a stranger:
   https, public addresses only, connection to the checked address, no redirect.
4. **Homepage.** Names of their own domain go into the search. A login on another domain is a question; a yes covers exactly that name, never the supplier's domain.
5. **Perseus advises first.** The gate is unchanged (24 h, 3 of 4 vendors, a hostile match, no legitimate one). Then a Telegram message: what happened, what I advise, what could go wrong.
   Yes = the gate is asked again and the rule blocks within 10 minutes. No = put away. No answer = nothing changes, asked again after a week. `PERSEUS_AUTO=1` in the server's `.env` = the old way.
   Rules that already block stay. The built-in protection of each site (scanner limits, time-boxed blocks) works as before without a question.

**Found by the tests:** the first test set did not notice when the daily cycle blocked without a yes. Now it does.

**Not seen live yet:** the two buttons in Telegram, a real webhook, a proof line from a new production run.

# 30 December 2026, evening: a first result with one finding

**Measured in the run log of a large bank:** finding names took 153 of 150 seconds (one certificate list down: three tries of 30 s; 684 names looked up 32 at a time,
each group as slow as its slowest name). Shodan was asked 0 questions. The page said "Done", the quantum deck said 100/A. The morning run (300 s) had found 12.
The deep pass started by itself, saw 91 servers and 14 new findings in 9 minutes, but the person's tab was older than the release and had no panel for it.

**Now**

- The first phase has 45 percent of the time (`IDENTITY_SHARE`), names from certificates always get 15 s. The rest belongs to Shodan. What was left out is listed as incomplete.
- Both certificate lists at once; the slow one gets 12 s more. 64 names at a time, a slow one blocks only its own place, 2 s per try.
- No question answered = no report (`nothing_measured`), instead of a report that looks clean. No service seen = no quantum grade.
- First result: 180 s for the search instead of 150, 120 for the text instead of 150. The promise of 7 minutes holds.
- The page asks every two minutes which build is live and offers to load it. The first file of the page is never kept by a browser.
- The deep pass has a bar, its live log and its own log file. Files have names a person understands; version 2 stands first.

**Lesson:** a limit for the whole is no limit for its parts. The first part eats it all, and the last part is the one that finds something.

## The same evening: country by country, and two things that were still lost

- **A cluster server was missing even from the questions.** Its web port shows the factory certificate every new Kubernetes cluster has, for `ingress.local`. The engine read that as
  another company's name and dropped the server. Names that belong to nobody (`_NOBODY`) prove nothing now. The replay had been green because its rebuilt record left that port out: a fixture
  is copied from the real page, not from the part one remembers.
- **Names of admin consoles (grafana, redis-insight, longhorn)** were read from one certificate service only. It was down (503). Now every list of names counts, and crt.sh stands in for
  the certificate dates. What crt.sh does not say (revoked, CAA names) is not concluded.
- **One chapter per country** (`build_findings_deck.js`, owner's wish for every account). The chosen country (`--country`, a field on the start page) comes first: list, its findings in full, its
  open questions in full. Then one list for each other country, worst first. A server belongs to the country its own name says, otherwise to the country of its address.
- **A question is shown like a finding that waits for a yes** (`owner_cards`): title, evidence, what to do. Never counted.
- **Two independent proofs** put a bought company into the deep search without asking: its servers stand between the customer's own, and a public page says word for word that they bought it.

## The forensic look in every report (30 December, night)

**Asked:** use what a hand-made incident analysis taught us, in version 1 and in the deep version 2, for all customers.

| Mechanism | Where | Why there |
|---|---|---|
| Doors to check first | version 1 | uses records we hold, costs nothing |
| Ransomware claims, known breaches, fake sites | version 1 | whole public lists on our disk, renewed every day |
| Scripts from bad domains | version 1 and 2 | stored pages |
| Three months of history | version 2 | one request for each server, up to 80 |
| Look-alike names | version 2 | up to 3,000 DNS questions |

- The match and the lists moved from the web app into the engine (`leakwatch.py`), one home for the report and the daily watch.
- **Not measured:** what a history question costs in Shodan credits. The first live run shows it in the console of Shodan. `HISTORY_CAP` is the switch.
- **Not taken:** Hudson Rock (its terms do not say whether a paid product may use it), ransomware.live (needs written approval), closed forums.
- **Next idea of the same paper:** a weekly stored snapshot for each customer who agrees, so that in a year we have a year of history.

## The text of the findings: seven of twenty-one were never written (31 December)

Splitting by country made 21 findings out of 12, and that showed an old fault. The speed table was 3 to 15 times too low and one finding was planned with 600 tokens; measured are 989 to 1,800,
for gpt-oss 3,800 with its thinking. kimi got a limit of 840, so each of its answers was cut and thrown away. Work was given out by turns, so the fast model waited for the slow ones.

Now: measured numbers (`MODEL_TOK_S`, `MODEL_TOKENS`), eight calls at once, one finding for each slower model and the rest for whoever is done first, second tries side by side and
never with the model that just failed. A model that can not finish in the time is not asked. `tests/test_enrich_speed.py` replays the evening: the old code fails 8 of 9 of its first tests.

## Version 2 of a bank did not come (31 December)

**Measured** by starting it again and reading its live log: "Unable to connect to Shodan" for all 17 questions and all 34 addresses, 132 seconds after the start. Version 1 had asked Shodan
without trouble. Between the two stands the lookup of about 2,000 names through the server's own resolver, 64 at a time. The 40.x and 52.x addresses of Microsoft in the
customer's list show the same: the alias check had no answer either, and "no answer" was read as "not Microsoft's". The faster lookup of 30 December made the storm bigger.

- `names.py`: many names go to the public resolvers of Google and Cloudflare over HTTPS, by address. One answer holds addresses and aliases. No answer = unknown, and unknown is never pinned.
- Our own sources are remembered (`steady`), and `Patient` waits and asks Shodan again, three minutes at most in one run.
- The engine's reason reaches the page and the mail. A reason that passes by itself is tried again, three times, ten minutes apart. History shows the state of version 2.
- The checker threw out three true findings (Angola, medium): lines like "address:port" carry no name, and without a network of its own every such line looked foreign. The finding's own
  proof counts now.

**Lesson:** when everything fails at once, look at what stands before it. And a background job that fails has to tell somebody.

## 31 Dec 2026: the client could choose its own address

The blue team audit found it. `telemetry.client_ip()` and the Perseus sidecar took `CF-Connecting-IP` first, on the
assumption that only Cloudflare sets it. Cloudflare was never switched on. Caddy replaces `X-Forwarded-For` from an
unknown client, but it passes every other header on, so a new value in each request meant a new address for each request:
measured on the real `watch()`/`decide()`, 20 probes from one address ended in a block, 20 with a changing value did not.
Now the header counts only with `TRUST_CF_HEADER=1`. ORDER MATTERS: Cloudflare in front, origin closed to everybody else,
and only then the switch. The same change is in jobhw.org and s4biz.io (one `perseus/client.py`, four equal copies).
The Herkos API also stopped offering `/openapi.json`, `/docs` and `/redoc`. Tests: `tests/test_shield.py`, three mutations fail.

### What the log said, and what came out of it (31 Dec 2026)

The log held impossible addresses (10.x, 192.168.x, 1.2.3.4) since 9 August: at least 1,356 requests, 803 of them on 18 September
with 537 addresses in 38 minutes. No file left the server: the 200 answers were asked again against the code of that day with false
secret files beside it. RCA: `rca-reports/2026-12-31_two-security-holes.html`.

WHY NO GATE SAW IT: `authz_audit --local` walked the declared `/api/` routes only, and `authz_audit` against the live sites knew
`/openapi.json` since 7 September but no release called it. A check that never runs is no check.

1. `perseus/architect.py`: code asks the log fixed questions, four models look for what the signs mean together, Jev judges, code
   decides what is shown, a person acts. It writes no rule. `ship.do_security_audit()` runs it after each release (aftercare) and each
   morning (`--remediate`), after `authz_audit` looked at the live sites from outside. The public log gets numbers only.
2. A caller who sends CF-Connecting-IP is written down (`claim` in the http line). It decides nothing, it is a sign.
3. `agents.py`: one page "AI attack agents" in every findings report: five steps of a program like ARTEX, what of this company is
   visible for each, how to spot it, how to protect and deflect. It never says that somebody was attacked by one.
A search in Loki over 5 days with a regular expression over all lines blocked it for minutes. Use a plain `|= "text"` and hours.

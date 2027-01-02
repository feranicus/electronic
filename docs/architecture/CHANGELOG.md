# Architecture change log

One entry per version of `HERKOS_ARCHITECTURE.md` and its diagrams, newest first. Written by `archgen.py` from the two copies, so it lists only what was measured. Every version is kept in `versions/`.

## v031 - 2027-01-02 15:26 UTC (git `24d187f`)

Files: [`versions/v031_2027-01-02/`](versions/v031_2027-01-02/HERKOS_ARCHITECTURE.md)

**Summary:** New: devtasks.py, agents.yml Purpose changed: tasks/

Compared with v030_2027-01-02.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Backend modules | 60, and the packages campaign, deep | 61, and the packages campaign, deep |
| Test files | 156 | 157 |
| GitHub workflows | ci.yml (push / PR); codeql.yml (push / PR / cron 0 6 * * 2); crm-image.yml (push); cve-daily.yml (cron 40 5 * * *); finops-daily.yml (cron 20 6 * * *); go-rebuild.yml (push); pipeline.yml (push); provision-patchwatch.yml (manual); security.yml (push / PR / cron 0 6 * * 1); uptime.yml (cron */10 *... | agents.yml (cron 17 */3 * * *); ci.yml (push / PR); codeql.yml (push / PR / cron 0 6 * * 2); crm-image.yml (push); cve-daily.yml (cron 40 5 * * *); finops-daily.yml (cron 20 6 * * *); go-rebuild.yml (push); pipeline.yml (push); provision-patchwatch.yml (manual); security.yml (push / PR / cron 0 6... |
| Paths that need the owner's review | 19 | 21 |

**White paper**

- **1.2 The business process**: 2 lines added, 2 removed
  - added: | **3 MEET** | A meeting is booked: one card in the Pipeline. The minutes (MOM deck) become tasks on tasks.herkos.net (Kaneo) every hour, each task made once. Contacts and mails: crm.herkos.net (warpdrive) | no AI | a...
  - added: | **4 HOW BAD?** | Each finding shows its proof: tested, version, seen, or only visible.. Severity comes from what was seen and from CISA's list of exploited flaws.. CVE Radar shows which of the world's 30 current fla...
  - removed: | **3 MEET** | a meeting is booked: one card in the Pipeline. the minutes (MOM deck) become tasks on tasks.herkos.net (Kaneo) every hour. contacts and mails: crm.herkos.net (warpdrive) | no AI | a person | `momtasks.p...
  - removed: | **4 HOW BAD?** | proof for each finding: tested, version, seen, or only visible. severity from what was seen, and from the CISA list of exploited flaws. CVE Radar: which of the world's 30 current flaws show here | n...
- **19.1 What changed, release by release**: 3 lines added, 5 removed
  - added: **2027-01-02** (after `24d187f`)
  - added: - New: devtasks.py, agents.yml
  - added: - Purpose changed: tasks/
  - removed: **2026-12-30**
  - removed: - A deep pass now follows the first result: web search, proof by code, a judge, a long scan, and version 2 beside version 1.
  - removed: - Jev reads findings and doubtful company facts. It writes no text and only votes, the code decides.
  - removed: - Ownership has three answers: confirmed, owner to confirm, not theirs. A company they bought is asked, never added by itself.
  - removed: - The audit and a claim check by code run before any deck is drawn, so all decks come from one list.
- **19.2 Every part**: 5 lines added, 3 removed
  - added: **APPLICATION (webapp/backend/app): 63**
  - added: | `devtasks.py` **new 2027-01-02** | Seeds the board from backlog files, exports next AI tasks as JSON, and reports results back to move cards and log tokens. |
  - added: | `tasks/` **new 2026-12-17** | Runs on the droplet to install Kaneo, back up its database, prove the restore, and sync roster data. |
  - added: **GITHUB WORKFLOWS: 11**
  - added: | `agents.yml` **new 2027-01-02** | Runs every three hours or by hand: reads the board, develops one task, and has a person read the result. |
  - removed: **APPLICATION (webapp/backend/app): 62**
  - removed: | `tasks/` **new 2026-12-17** | Runs on the droplet to install Kaneo, back up its database, prove the restore, and sync roster and activity with colt-web. |
  - removed: **GITHUB WORKFLOWS: 10**
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Parts that no chapter above mentions yet: `devtasks.py`.
  - removed: Every part is mentioned in a chapter above.

**Diagrams**

- **architecture diagram**: new box 'AI developers - aidev/ on GitHub Actions (agents.yml, every 3 hours)'; 48 text lines changed
- **delivery diagram**: 2 text lines changed

## v030 - 2027-01-02 13:57 UTC (git `378e9c3`)

Files: [`versions/v030_2027-01-02/`](versions/v030_2027-01-02/HERKOS_ARCHITECTURE.md)

**Summary:** The pipeline now has a fits.py check that verifies the release files fit together. This check runs in one second on the PC before the push. It needs no server and no package.

Compared with v029_2027-01-02.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Test files | 155 | 156 |

**White paper**

- **19.1 What changed, release by release**: 4 lines added, 3 removed
  - added: **2027-01-02** (after `378e9c3`)
  - added: - The pipeline now has a fits.py check that verifies the release files fit together.
  - added: - This check runs in one second on the PC before the push.
  - added: - It needs no server and no package.
  - removed: **2026-12-29**
  - removed: - The Sales campaign finds partner companies, proves their people and writes from our own mailboxes after a person said yes.
  - removed: - Files of the job agent of jobhw.org are used here unchanged, each with a passport of its origin.
- **19.2 Every part**: 1 lines added, 1 removed
  - added: | `pipeline/` **new 2026-12-24** | fits.py checks whether the files of this release fit together, one second, no server, no package needed, on the PC before the push. |
  - removed: | `pipeline/` **new 2026-12-24** | Compares every release with keep.json and stops the release when something is missing without Jev's yes. |

**Diagrams**

- **architecture diagram**: 11 text lines changed

## v029 - 2027-01-02 10:54 UTC (git `ea70353`)

Files: [`versions/v029_2027-01-02/`](versions/v029_2027-01-02/HERKOS_ARCHITECTURE.md)

**Summary:** The architecture now has a new alert_mind module that picks the incident kind, victims and each reader's own steps. A new footprint module puts the digital footprint parts on one page, with pure build and assessment begin and finish calls. A new outside module asks five web search questions, reads up to three reports, and has Jev judge the numbers. A new trades module is the single home for C-BIQ, GEOPOL and web questions, with figures, four case texts and standstill length. The radar now shows the 30 flaws that matter and which our eyes can see, with news, two lists, arithmetic points and named sources. The web application now uses pypdf 7.4.2 and dnspython 2.9.2.

Compared with v028_2027-01-02.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 166 (main.py 48, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, extras.py 8, redalerts.py 8, taskgate.py 8, dealreg.py 7, mailrep.py 7, campaign/public.py 6, inside.py 5, assure.py 3, joblog.py 2) | 167 (main.py 48, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, redalerts.py 9, extras.py 8, taskgate.py 8, dealreg.py 7, mailrep.py 7, campaign/public.py 6, inside.py 5, assure.py 3, joblog.py 2) |
| Backend modules | 57, and the packages campaign, deep | 60, and the packages campaign, deep |
| Engine modules | 68 (+22 self-tests) | 69 (+22 self-tests) |
| Engine files hash-verified per deploy | 54 | 55 |
| Test files | 154 | 155 |

**White paper**

- **1.2 The business process**: 87 lines added, 4 removed
  - added: | **0 WATCH THE WORLD** | about 2,000 big companies of Europe and Angola, watched by itself: news, criminal groups, fake sites, devices under attack. red alert at once by Telegram and email with a report; one sign alo...
  - added: | **6 ASSESS WITH HERKOS** | name or domain in, decks out: the row below. on the page or in Telegram; White Label puts the partner's name on it. also: mail reputation, and a look inside his own cloud account | writes ...
  - added: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - added: | **3 WHOSE IS IT?** | Each asset now gets an ownership confidence grade: confirmed, owner to confirm, or not theirs.. Nearness still asks and a name still proves; each score shows the signals behind it. | no AI | cod...
  - added: #### The jobs that run as a graph
  - added: Each job below is a row of steps. LangGraph runs them and saves the state after each one, so a restart goes on where it stopped. The live log on the page shows the same steps. The words come from the program itself (`...
  - added: ##### Red alerts in detail - from a headline to a post
  - added: 13 security sources every hour, or a link that a colleague pastes. One report takes one to two minutes, every step stands in the live log. LangGraph runs the steps and saves the state after each. File: `redalerts.py`.
  - added: | Step | What happens | AI | Who decides |
  - added: |---|---|---|---|
  - added: | **COLLECT** (outside the graph) | 13 security papers and authorities, every hour: title, link, day. Or a colleague presses a button in the news or pastes a link; flaws (CVE) go to the radar too | no AI | code |
  - added: | **ONE INCIDENT** (outside the graph) | Headlines about the same company become one case; the news itself is the dictionary | no AI | code |
  - removed: | **0 WATCH THE WORLD** | We watch about 2,000 big companies in Europe and Angola ourselves: news, criminal groups, fake sites, devices under attack.. A red alert comes at once by Telegram and email with a report; one...
  - removed: | **6 ASSESS WITH HERKOS** | name or domain in, decks out: the row below. on the page or in Telegram; White Label puts the partner's name on it | writes the text | code: whose server it is and how bad | `run_assessmen...
  - removed: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - removed: | **3 WHOSE IS IT?** | Each asset is now graded for ownership confidence: confirmed, owner to confirm, or not theirs.. Nearness still asks; a name still proves. Each score shows the signals behind it. | no AI | code; ...
  - and 75 more lines (git diff shows all)
- **19.1 What changed, release by release**: 7 lines added, 2 removed
  - added: **2027-01-02** (after `ea70353`)
  - added: - The architecture now has a new alert_mind module that picks the incident kind, victims and each reader's own steps.
  - added: - A new footprint module puts the digital footprint parts on one page, with pure build and assessment begin and finish calls.
  - added: - A new outside module asks five web search questions, reads up to three reports, and has Jev judge the numbers.
  - added: - A new trades module is the single home for C-BIQ, GEOPOL and web questions, with figures, four case texts and standstill length.
  - added: - The radar now shows the 30 flaws that matter and which our eyes can see, with news, two lists, arithmetic points and named sources.
  - added: - The web application now uses pypdf 7.4.2 and dnspython 2.9.2.
  - removed: **2026-12-28**
  - removed: - Document signing (Documenso) runs on the test platform and is awake only while somebody uses it.
- **19.2 Every part**: 10 lines added, 5 removed
  - added: **APPLICATION (webapp/backend/app): 62**
  - added: | `alert_mind.py` **new 2027-01-02** | It decides the incident kind, the victims and each reader's own steps, using Jev, code and models, with reader influence written by people in alert_ways.READERS. |
  - added: | `footprint.py` **new 2027-01-02** | It puts the digital footprint parts on one page with one word each, and build() is pure while begin() and finish() are the assessment calls. |
  - added: | `outside.py` **new 2027-01-02** | It asks the web search five questions, reads up to three reports, has two models copy numbers, and Jev judges; faults cost numbers, never the report. |
  - added: **ENGINE (shodan-assessment/scripts): 59**
  - added: | `radar.py` **new 2026-12-30** | It shows the 30 flaws that matter and which our eyes can see, with news, two lists, arithmetic points and named sources. |
  - added: | `trades.py` **new 2027-01-02** | It is the one home for C-BIQ, GEOPOL and web questions, giving each trade its own figures, words for the four cases and standstill length. |
  - added: **LIBRARIES WE BUILD ON: 17**
  - added: | `dnspython` **new 2027-01-01** | Python library dnspython, version 2.9.2, used by the web application. |
  - added: | `pypdf` **new 2027-01-02** | Python library pypdf, version 7.4.2, used by the web application. |
  - removed: **APPLICATION (webapp/backend/app): 59**
  - removed: **ENGINE (shodan-assessment/scripts): 58**
  - removed: | `radar.py` **new 2026-12-30** | It lists the 30 flaws that matter today and which of them our eyes can see from outside, using CISA KEV, ENISA EUVD, FIRST EPSS, NIST NVD, BSI CERT-Bund, CISA Vulnrichment and GitHub ...
  - removed: **LIBRARIES WE BUILD ON: 16**
  - removed: | `dnspython` **new 2027-01-01** | Python library dnspython version 2.8.0, used by the web application. |

**Diagrams**

- **architecture diagram**: new box 'COLLECT'; new box 'ONE INCIDENT'; new box 'RED OR NEWS'; new box '1 ASK THE WEB: WHAT HAPPENED, WHY,'; new box 'WHAT TO DO'; new box '2 KEEP ONLY WHAT STANDS IN A SOURCE'; new box '3 WHAT KIND OF INCIDENT IS IT?'; new box '4 ASK DEEPER: WHO IS HIT, WHAT IS ONLY'; new box 'CLAIMED, WHAT COMES NEXT'; new box '5 WRITE STEPS FOR EACH KIND OF READER'; new box '6 CAN THIS READER REALLY DO IT'; new box 'HIMSELF?'; new box '7 WRITE THE TEXT FOR LINKEDIN'; new box '8 IS ENOUGH PROVEN?'; new box '9 BUILD THE REPORT'; new box 'A PERSON DECIDES'; new box 'PUBLIC'; new box 'DAILY LETTER'; new box 'PERMISSION'; new box 'CHECK RUNS THERE'; new box '1 CHECK THE PERMISSION'; new box '2 READ THE SETTINGS'; new box '3 PUT THE SAME FINDINGS TOGETHER'; new box '4 COMPARE WITH THE LAST TIME'; new box '5 SAY IT IN PLAIN WORDS'; new box '6 WRITE THE REPORT'; new box 'REPAIR TOGETHER'; new box 'ASK'; new box '1 READ WHO SENDS THE MAIL'; new box '2 CHECK THE NAMES OF THE SERVERS'; new box '3 TEST THE LISTS BEFORE WE TRUST THEM'; new box '4 ASK THE LISTS'; new box '5 LOOK FOR PUBLIC REPORTS'; new box '6 JUDGE AND COMPARE WITH THE LAST TIME'; new box '7 WRITE THE REPORT AND THE LETTERS'; new box 'REPAIR'; new box 'WATCH'; new box '1 READ'; new box '2 MEASURE'; new box '3 COMPARE'; new box '4 DRAFT'; new box '5 PLAN'; new box '6 PUBLISH'; new box 'SIGN'; new box 'START'; new box '1 ASK THE WEB: YEARLY REPORT, NEWEST'; new box 'QUARTER, THE GROUP, FIGURES OF THE'; new box 'TRADE, ATTACKS'; new box '2 CHECK EACH NUMBER AGAINST ITS'; new box 'SENTENCE'; new box '3 OPEN THE REPORTS AND FIND THE PAGES'; new box 'WITH THE NUMBERS'; new box '4 TWO MODELS READ THE PAGES, NONE SEES'; new box 'THE OTHER'; new box '5 JEV JUDGES THE NUMBERS THAT ONLY ONE'; new box 'READER SAW'; new box '6 YEARLY EXCHANGE RATE'; new box '7 ONE TABLE: THE COMPANY, ITS NEWEST'; new box 'QUARTER, ITS GROUP'; new box 'USE'; new box 'SENSORS'; new box '1 READ'; new box '2 JOIN'; new box '3 COMPARE'; new box '4 EXPLAIN'; new box '5 PUBLISH'; new box 'CLOSE THE GAP'; 351 text lines changed

## v028 - 2027-01-02 05:23 UTC (git `ea70353`)

Files: [`versions/v028_2027-01-02/`](versions/v028_2027-01-02/HERKOS_ARCHITECTURE.md)

Compared with v027_2027-01-01.

**White paper**

- **4.2 What the app does**: 5 lines added, 0 removed
  - added: | Red alerts | `Alerts`, `redalerts.py`, `alert_ways.py`, `alerts_seed.json` | reads 13 security news sources every hour, makes one case out of many headlines and writes the report and the LinkedIn text for the big on...
  - added: | Inside a cloud account (K10) | `Inside`, `inside.py`, `/api/inside/*` | the customer runs Prowler in his own cloud shell and gives us the result file; no key of his comes to us. Only failed checks are read, one find...
  - added: | Mail reputation | `Mail`, `mailrep.py`, `mail_lists.py`, `dnsq.py`, `/api/mail/*` | reads the mail setup of a domain from public DNS (MX, SPF, DMARC, DKIM, MTA-STS) and asks the block lists about its servers and the...
  - added: | Live log | `joblog.py`, `components/JobLog.jsx`, `/api/joblog/*` | one live log, progress bar and time left for every long job, in two small files per job, so a reload or a restart still sees it. The time left is th...
  - added: | Assurance and CMDB | `assure.py`, `cmdb.py`, `/api/admin/assure`, `/api/admin/cmdb` | administrators only. `assure.py` puts the answers of `deploy/estate/practices.py` on the 93 controls of ISO 27001:2022 every day,...
- **5.3 Classification and passive checks**: 4 lines added, 0 removed
  - added: A port alone proves nothing, so `cloudfacts.service()` reads the stored answer of a service: AI programs, consoles, open storage
  - added: lists and kinds of keys in pages (the kind only, never the key, and a key is never tried). `cloudfacts.signed()` reads which online
  - added: services the company has linked in its DNS. RIPEstat and PeeringDB are asked first, as before; when RIPEstat is silent, `netfacts.py`
  - added: answers from IPtoASN (our own copy of the table), RouteViews and CAIDA, and their names stand on the method slide.
- **10.4 A private repository, and what may never leave**: new section
- **11.1 Finding**: 3 lines added, 0 removed
  - added: - **Our own practice** (`deploy/estate/practices.py`): questions from OpenSSF Scorecard, SLSA, S2C2F, NIST SSDF and the CIS Docker and
  - added: GitHub benchmarks, measured in the files of any of our repositories (yes, no, or "not in the files"). zizmor runs on the workflows.
  - added: `assure.py` maps the answers onto ISO 27001:2022 (section 4.2); `tests/test_assure.py` stops a step back.
- **11.2 Repairing, without breaking**: 6 lines added, 1 removed
  - added: `python ship.py --remediate` does the same without a release (`stagegate.os_only()`).
  - added: **The next kernel line first.** On 1 Jan 2027 all CRITICAL and HIGH lines of the server SBOM stood on the Ubuntu 24.04 kernel package, every image
  - added: had none. Kernel 7.0 comes to 24.04 as an ordinary package (hwe): the test platform takes it (`stagegate.OS_UPDATE`), production follows after two
  - added: good days there (`patchwatch.new_kernel_line`), and the old kernel stays two days as the way back (`critfix.kernel_plan` in `deploy/critfix/agent.py`).
  - added: Stop: `KERNEL_LINE=stay` in patchwatch.env, `/opt/stagegate/keep_kernel` on the test platform. Ubuntu 26.04 comes on new servers, not by an
  - added: upgrade in place. A release no longer puts the
  - removed: `python ship.py --remediate` does the same without a release (`stagegate.os_only()`). A release no longer puts the
- **12. Data, backups and the past**: 4 lines added, 0 removed
  - added: - **CMDB** (`deploy/estate/cmdb.py`, `webapp/backend/app/cmdb.py`): the code is read at each release and the server every hour; once a day
  - added: and after a release a LangGraph graph (read, join, compare, explain, publish) says what hangs on what, what is new and what runs but
  - added: stands in no code. CycloneDX 1.6 at `/api/admin/cmdb` and beside the SBOM reports. A blind sensor is named and never reads as
  - added: "everything is gone".
- **15. Honest limits**: 5 lines added, 0 removed
  - added: - Mail reputation: the answers of the block lists were not seen live from the workshop. Spamhaus, URIBL and SURBL are free only for small or
  - added: non-commercial use; before the first paying customer the owner decides on contracts or `MAIL_LISTS_OFF=spamhaus,dbl,surbl,uribl`.
  - added: - Red alerts: the feeds of Microsoft and Unit 42 were not seen live.
  - added: - Log searches can load the shared Loki: until it has its own memory limit an audit searches windows of 6 hours at most, 20 searches, and
  - added: looks at `/api/health` after every fifth.
- **16. Where things live**: 3 lines added, 0 removed
  - added: | `deploy/pipeline/keep.py`, `keep.json`, `removed.json` | what may never leave a product without the owner's yes |
  - added: | `deploy/estate/practices.py`, `deploy/estate/cmdb.py` | our own security practice; the code half of the CMDB |
  - added: | `webapp/backend/app/redalerts.py`, `inside.py`, `mailrep.py`, `joblog.py`, `assure.py`, `cmdb.py` | red alerts, inside a cloud, mail reputation, live log, ISO 27001, CMDB |
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Every part is mentioned in a chapter above.
  - removed: Parts that no chapter above mentions yet: `dnsq.py`, `joblog.py`, `mail_lists.py`, `mailrep.py`.

## v027 - 2027-01-01 20:00 UTC (git `f79af6c`)

Files: [`versions/v027_2027-01-01/`](versions/v027_2027-01-01/HERKOS_ARCHITECTURE.md)

**Summary:** The architecture now includes a DNS query module that asks the name system through the local resolver or directly to a zone's servers. A new job log module keeps live logs, progress bars and time estimates for long jobs in two small disk files. A new mail lists module holds what people wrote about mail lists as of 1 Jan 2027 and marks off lists as not asked. A new mailrep module checks whether company mail arrives and whether its servers or domain are on a list. The web application has a new Mail page that calls the server with getJSON and postJSON. The web application now uses the dnspython library, version 2.8.0.

Compared with v026_2027-01-01.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 157 (main.py 48, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, extras.py 8, redalerts.py 8, taskgate.py 8, dealreg.py 7, campaign/public.py 6, inside.py 5, assure.py 3) | 166 (main.py 48, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, extras.py 8, redalerts.py 8, taskgate.py 8, dealreg.py 7, mailrep.py 7, campaign/public.py 6, inside.py 5, assure.py 3, joblog.py 2) |
| Backend modules | 53, and the packages campaign, deep | 57, and the packages campaign, deep |
| UI pages | 26: Admin, Alerts, Assistant, AttackCheck, Cabinet, Campaign, ChangePassword, Compliance, Contact, Crm, DealReg, Demo, Experience, Fleet, History, Impressum, Inside, Landing, Login, NewAssessment, Partners, Perseus, Pipeline, Privacy, Tasks, WhiteLabel | 27: Admin, Alerts, Assistant, AttackCheck, Cabinet, Campaign, ChangePassword, Compliance, Contact, Crm, DealReg, Demo, Experience, Fleet, History, Impressum, Inside, Landing, Login, Mail, NewAssessment, Partners, Perseus, Pipeline, Privacy, Tasks, WhiteLabel |
| Test files | 152 | 154 |
| ship.py flags | --add-developer --aftercare --bots --break-lock --databases --decommission --direct --dry-run --fast-stage --fix-ci-key --fleet --go-private --going-back --image-owner --joplin --model-bakeoff --new-inference-key --no-preview --no-stage --no-test --pr --predeploy --promote --remediate --retire-st... | --add-developer --aftercare --bots --break-lock --databases --decommission --direct --dry-run --fast-stage --fix-ci-key --fleet --go-private --going-back --image-owner --joplin --model-bakeoff --new-inference-key --no-preview --no-stage --no-test --pr --predeploy --promote --remediate --retire-st... |

**White paper**

- **19.1 What changed, release by release**: 7 lines added, 0 removed
  - added: **2027-01-01** (after `f79af6c`)
  - added: - The architecture now includes a DNS query module that asks the name system through the local resolver or directly to a zone's servers.
  - added: - A new job log module keeps live logs, progress bars and time estimates for long jobs in two small disk files.
  - added: - A new mail lists module holds what people wrote about mail lists as of 1 Jan 2027 and marks off lists as not asked.
  - added: - A new mailrep module checks whether company mail arrives and whether its servers or domain are on a list.
  - added: - The web application has a new Mail page that calls the server with getJSON and postJSON.
  - added: - The web application now uses the dnspython library, version 2.8.0.
- **19.2 Every part**: 9 lines added, 3 removed
  - added: **APPLICATION (webapp/backend/app): 59**
  - added: | `dnsq.py` **new 2027-01-01** | Asks the name system questions, either through this machine's resolver or straight to one zone's servers, and returns values, [], or None. |
  - added: | `joblog.py` **new 2027-01-01** | Keeps a live log, progress bar and time estimate for each long job in two small disk files, and works with components/JobLog.jsx. |
  - added: | `mail_lists.py` **new 2027-01-01** | Holds what people wrote about the mail lists, read at the lists on 1 Jan 2027, and names a list that is off as not asked. |
  - added: | `mailrep.py` **new 2027-01-01** | Checks whether the company's mail arrives and whether its servers or domain are on a list, using mail_lists.py and joblog.py. |
  - added: **PAGES (webapp/frontend/src/pages): 27**
  - added: | `Mail` **new 2027-01-01** | Page of the web application that calls the server with getJSON and postJSON. |
  - added: **LIBRARIES WE BUILD ON: 16**
  - added: | `dnspython` **new 2027-01-01** | Python library dnspython version 2.8.0, used by the web application. |
  - removed: **APPLICATION (webapp/backend/app): 55**
  - removed: **PAGES (webapp/frontend/src/pages): 26**
  - removed: **LIBRARIES WE BUILD ON: 15**
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Parts that no chapter above mentions yet: `dnsq.py`, `joblog.py`, `mail_lists.py`, `mailrep.py`.
  - removed: Every part is mentioned in a chapter above.

**Diagrams**

- **architecture diagram**: 50 text lines changed

## v026 - 2027-01-01 14:01 UTC (git `7a50e14`)

Files: [`versions/v026_2027-01-01/`](versions/v026_2027-01-01/HERKOS_ARCHITECTURE.md)

Compared with v025_2027-01-01.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Test files | 151 | 152 |

## v025 - 2027-01-01 13:42 UTC (git `1802b78`)

Files: [`versions/v025_2027-01-01/`](versions/v025_2027-01-01/HERKOS_ARCHITECTURE.md)

**Summary:** The architecture now has new apps for incident actions, ISO 27001 controls, assurance, cloud name checks, CMDB, cloud account review, security alerts and step workflows. New engines find company clouds, public cloud facts and network facts without storing or testing keys. New Alerts and Inside pages call the server through getJSON and postJSON. The estate agent now writes one JSON line per subject to Loki and proves Grafana dashboards. The pipeline agent now compares each release with keep.json and stops it when something is missing without Jev's yes.

Compared with v024_2027-01-01.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 140 (main.py 47, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, extras.py 8, taskgate.py 8, dealreg.py 7, campaign/public.py 6) | 157 (main.py 48, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, extras.py 8, redalerts.py 8, taskgate.py 8, dealreg.py 7, campaign/public.py 6, inside.py 5, assure.py 3) |
| Admin routes | 13 | 14 |
| Backend modules | 45, and the packages campaign, deep | 53, and the packages campaign, deep |
| UI pages | 24: Admin, Assistant, AttackCheck, Cabinet, Campaign, ChangePassword, Compliance, Contact, Crm, DealReg, Demo, Experience, Fleet, History, Impressum, Landing, Login, NewAssessment, Partners, Perseus, Pipeline, Privacy, Tasks, WhiteLabel | 26: Admin, Alerts, Assistant, AttackCheck, Cabinet, Campaign, ChangePassword, Compliance, Contact, Crm, DealReg, Demo, Experience, Fleet, History, Impressum, Inside, Landing, Login, NewAssessment, Partners, Perseus, Pipeline, Privacy, Tasks, WhiteLabel |
| Engine modules | 65 (+22 self-tests) | 68 (+22 self-tests) |
| Engine files hash-verified per deploy | 51 | 54 |
| Test files | 141 | 151 |
| ship.py flags | --add-developer --aftercare --bots --break-lock --databases --decommission --direct --dry-run --fast-stage --fix-ci-key --fleet --going-back --image-owner --joplin --model-bakeoff --new-inference-key --no-preview --no-stage --no-test --pr --predeploy --promote --remediate --retire-stack --rollbac... | --add-developer --aftercare --bots --break-lock --databases --decommission --direct --dry-run --fast-stage --fix-ci-key --fleet --go-private --going-back --image-owner --joplin --model-bakeoff --new-inference-key --no-preview --no-stage --no-test --pr --predeploy --promote --remediate --retire-st... |

**White paper**

- **1.2 The business process**: 3 lines added, 3 removed
  - added: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - added: | **5 WRITE** | Each finding gets a plain-language risk, what it means, and how to fix it.. The report is now built in parallel parts, and every finding is checked to be covered.. For incidents, the response steps com...
  - added: | **6 CHECK** | Each claim is checked against the evidence, and no reader answered, so the cover says NOT AUDITED.. A different vendor's model reviews every finding and its evidence hosts, and flags ones that look lik...
  - removed: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - removed: | **5 WRITE** | risk, meaning and repair for each finding | in turn: deepseek-v4.1-flash-1214, openai-gpt-oss-120b, mistral-3-14B, kimi-k2.6 | code refuses text that does not fit its finding | `enrich.py`, `enrich_par...
  - removed: | **6 CHECK** | each claim against the evidence. no reader answered: the cover says NOT AUDITED | another model reads; Jev says yes or no | code: flags are signals | `claims.py`, `audit_fp.py`, `jev.py` |
- **19.1 What changed, release by release**: 6 lines added, 0 removed
  - added: **2027-01-01** (after `1802b78`)
  - added: - The architecture now has new apps for incident actions, ISO 27001 controls, assurance, cloud name checks, CMDB, cloud account review, security alerts and step workflows.
  - added: - New engines find company clouds, public cloud facts and network facts without storing or testing keys.
  - added: - New Alerts and Inside pages call the server through getJSON and postJSON.
  - added: - The estate agent now writes one JSON line per subject to Loki and proves Grafana dashboards.
  - added: - The pipeline agent now compares each release with keep.json and stops it when something is missing without Jev's yes.
- **19.2 Every part**: 19 lines added, 6 removed
  - added: **APPLICATION (webapp/backend/app): 55**
  - added: | `alert_ways.py` **new 2027-01-01** | It gives what a company does about an incident by kind of incident, written by people, and redalerts.py puts the proven facts in front of it. |
  - added: | `assure.py` **new 2027-01-01** | It measures the 93 controls against code, server and papers, compares with yesterday, drafts one paper a day, plans the next sprint and publishes the Statement of Applicability. |
  - added: | `cloudwatch.py` **new 2027-01-01** | Once a day it asks two public name resolvers whether the cloud names in the newest report still lead where they led yesterday, and sends one letter. |
  - added: | `cmdb.py` **new 2027-01-01** | It reads code.json and live.json, joins how things hang together, compares with the day before, explains gaps and publishes cmdb.cdx.json in CycloneDX 1.6. |
  - added: | `inside.py` **new 2027-01-01** | It reads what stands in a cloud account from a Prowler file or our own DigitalOcean account, drops raw settings, compares with the last look and explains. |
  - added: | `iso27001.py` **new 2027-01-01** | It holds the 93 controls of ISO/IEC 27001:2022 Annex A and the papers an auditor asks for, with names in our own words. |
  - added: | `redalerts.py` **new 2027-01-01** | It collects security headlines every hour, weighs incidents, proves facts with web search, writes a report with what to do, and posts only on a person's click. |
  - added: | `steps.py` **new 2027-01-01** | It runs a row of steps as a LangGraph graph, saves the state after each step, and runs the same steps in a loop without LangGraph. |
  - added: **PAGES (webapp/frontend/src/pages): 26**
  - added: | `Alerts` **new 2027-01-01** | Page of the web application that calls getJSON and postJSON on the server. |
  - added: | `Inside` **new 2027-01-01** | Page of the web application that calls getJSON and postJSON on the server. |
  - removed: **APPLICATION (webapp/backend/app): 47**
  - removed: **PAGES (webapp/frontend/src/pages): 24**
  - removed: **ENGINE (shodan-assessment/scripts): 55**
  - removed: | `seedparse.py` **new 2026-12-01** | Parses the seed input so one customer with several anchors is one assessment, not two. |
  - removed: | `estate/` **new 2026-12-23** | Measures what is true about the estate on the droplet every 5 minutes and pushes one JSON line per subject to Loki for Grafana. |
  - removed: | `pipeline/` **new 2026-12-24** | Promotes one scanned image set to production, verifies it on the live site, and restores the kept previous images when anything is wrong. |
  - and 7 more lines (git diff shows all)

**Diagrams**

- **architecture diagram**: 105 text lines changed

## v024 - 2027-01-01 05:24 UTC (git `1802b78`)

Files: [`versions/v024_2027-01-01/`](versions/v024_2027-01-01/HERKOS_ARCHITECTURE.md)

Compared with v023_2026-12-31.

**White paper**

- **4.2 What the app does**: 2 lines added, 0 removed
  - added: | Attack check | `AttackCheck` (in `Cabinet`), `POST /api/attack-check`, engine `attackcheck.py` | reads the customer's own web server or firewall log in memory and names six signs of a machine attack (names, keys, va...
  - added: | Cost, weekly letter, bait | `CostPanel` on `NewAssessment`, `Baits` on `AttackCheck`, `extras.py` | `/api/assess/{id}/cost` rolls `losses.py` again with the customer's own answers (a deck on request); `/api/assess/{...
- **5.2 Recon and the ownership gates (`shodan_recon.py`)**: 4 lines added, 0 removed
  - added: - **Many names without breaking the resolver** (`names.py`): thousands of names go to the public resolvers of Google and
  - added: Cloudflare over HTTPS, one answer holds addresses and aliases, names our own sources found are remembered, and no answer is
  - added: "unknown", never pinned. Before 31 Dec 2026 the long pass of a bank asked the server's own resolver for 2,000 names and nothing,
  - added: api.shodan.io included, could be found for minutes.
- **5.5 Artifacts**: 15 lines added, 0 removed
  - added: **GEOPOL and C-BIQ are about one company in one country** (since 31 Dec 2026; `docs/decisions/2026-12-tailored-reports.md`).
  - added: `threats.py` gives each attacker group points (place, trade, open door, active in the last 12 months, minus 2 when the police broke it up),
  - added: each point with a source or a server, from cases in `threat_library.json` (public sources only); groups that do not fit are listed with the
  - added: reason. `groupfacts.py` adds methods from MITRE ATT&CK and victims from MISP galaxy, 22 methods in plain words, renewed once a week by the
  - added: deep worker; a group that comes only from that list gets MEDIUM at most. `countrynews.py` counts articles of the country's newspapers
  - added: (GDELT) about attacks, outages and unrest, so the slide says how much was written, never how many attacks. `losses.py` is the brain of
  - added: C-BIQ: four cases (money stolen, standstill, a supplier that fails, data stolen), scaled to the company's published numbers of that country,
  - added: 10,000 years really rolled with a fixed start number; without a published number the report shows no money, only parts of a year's income.
  - added: Findings of other countries have their own page and no price. `duties.py` is one table of whom a company must tell after an attack and how
  - added: fast, each line read in the law or on the authority's page; a country without a line gets a question for the lawyer. Both decks share
  - added: page, head, foot, table and money formatting in `deck_base.js`. In every report `attacked.py` lists what can be known from outside
  - added: (own servers on blocklist.de, consoles of attack programs on own addresses, pages that went away, look-alike names, blackmailer claims)
  - and 3 more lines (git diff shows all)
- **5.5a CVE Radar and leak watch**: 4 lines added, 1 removed
  - added: Guide: `docs/CVE_RADAR.md`. `radar.py` ranks the 30 flaws attackers use now by code, from CISA KEV, ENISA EUVD, FIRST EPSS, NIST NVD, BSI CERT-Bund and CISA
  - added: Vulnrichment, refreshed every 6 hours in colt-web (`campaign/worker.py`). A product's reach counts (`products.REACH`, counted on
  - added: shodan.io), a new flaw counts more for its first 120 days, and at most 8 rows are older than a year. A second list, "new and serious,
  - added: not on a list of used flaws", comes from the GitHub Advisory Database; the two lists are never mixed. `products.py` is the
  - removed: Guide: `docs/CVE_RADAR.md`. `radar.py` ranks the 30 flaws attackers use now from five free lists (CISA, ENISA, FIRST, NIST, BSI), by code. `products.py` is the
- **8. Defence: Perseus and the shield**: 7 lines added, 0 removed
  - added: - **The security audit** (`perseus/architect.py`, since 31 Dec 2026). `ship.do_security_audit()` first lets `authz_audit.py`
  - added: look at the live sites from outside, then runs `hub.py --audit` inside colt-web after each release and each morning
  - added: (`--remediate`). Code asks the log of all projects fixed questions (addresses nobody can have, strangers reading the route list,
  - added: requests only an AI attack agent makes, flaws in use that name a part of our own stack) and remembers what was never seen before.
  - added: Four models say what could explain the signs, each idea must name its sign; Jev votes, code drops an idea without a real sign, and
  - added: "agreed" needs two vendors. A person acts on the mail and Telegram: the audit writes no rule and blocks nothing. A project without
  - added: log lines is named as not checked.
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Every part is mentioned in a chapter above.
  - removed: Parts that no chapter above mentions yet: `perseus/architect.py`.

## v023 - 2026-12-31 22:20 UTC (git `a80bcc7`)

Files: [`versions/v023_2026-12-31/`](versions/v023_2026-12-31/HERKOS_ARCHITECTURE.md)

**Summary:** The app now has extras.py, which gives the cost from the customer's own answers, the weekly letter and the bait, and works with losses.py and the touch token. A new countrynews.py counts newspaper articles about attacks, outages and unrest by country, using GDELT data in 65 languages. A new duties.py holds one table of whom a company must tell after an attack and how fast, read from the law or authority page. A new groupfacts.py keeps plain methods of attacker groups from MITRE ATT&CK and MISP galaxy, renewed weekly from GitHub. attackcheck.py now reads a company's web server or firewall log and says whether a machine attacked it and which kind, storing and sending nothing. losses.py now estimates what an attack would cost this company in this country, using published numbers and five answers, and radar.py lists the 30 flaws that matter today from seven sources.

Compared with v022_2026-12-31.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 132 (main.py 47, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) | 140 (main.py 47, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, extras.py 8, taskgate.py 8, dealreg.py 7, campaign/public.py 6) |
| Backend modules | 44, and the packages campaign, deep | 45, and the packages campaign, deep |
| Engine modules | 62 (+22 self-tests) | 65 (+22 self-tests) |
| Engine files hash-verified per deploy | 47 | 51 |
| Test files | 140 | 141 |

**White paper**

- **1.2 The business process**: 4 lines added, 4 removed
  - added: | **0 WATCH THE WORLD** | We watch about 2,000 big companies in Europe and Angola ourselves: news, criminal groups, fake sites, devices under attack.. A red alert comes at once by Telegram and email with a report; one...
  - added: | **9 RUN + GROW** | Perseus learns every day, checks every 10 minutes, and sends warnings by Telegram and email.. A new assessment shows what changed, and offers renewal or more.. For one live incident, Perseus asks ...
  - added: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - added: | **3 WHOSE IS IT?** | Each asset is now graded for ownership confidence: confirmed, owner to confirm, or not theirs.. Nearness still asks; a name still proves. Each score shows the signals behind it. | no AI | code; ...
  - removed: | **0 WATCH THE WORLD** | We watch about 2,000 big companies in Europe and Angola ourselves: news, criminal groups, fake sites, devices under attack.. A red alert comes at once by Telegram and email with a report; one...
  - removed: | **9 RUN + GROW** | Perseus learns every day, watches every 10 minutes and warns by Telegram and email. a new assessment shows what changed; renewal or more | models explain an attack | a person allows each new rule ...
  - removed: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - removed: | **3 WHOSE IS IT?** | Each asset is now graded for ownership confidence: confirmed, owner to confirm, or not theirs.. Nearness still asks; a name still proves. Each score shows the signals behind it. | no AI | code; ...
- **19.1 What changed, release by release**: 7 lines added, 0 removed
  - added: **2026-12-31** (after `a80bcc7`)
  - added: - The app now has extras.py, which gives the cost from the customer's own answers, the weekly letter and the bait, and works with losses.py and the touch token.
  - added: - A new countrynews.py counts newspaper articles about attacks, outages and unrest by country, using GDELT data in 65 languages.
  - added: - A new duties.py holds one table of whom a company must tell after an attack and how fast, read from the law or authority page.
  - added: - A new groupfacts.py keeps plain methods of attacker groups from MITRE ATT&CK and MISP galaxy, renewed weekly from GitHub.
  - added: - attackcheck.py now reads a company's web server or firewall log and says whether a machine attacked it and which kind, storing and sending nothing.
  - added: - losses.py now estimates what an attack would cost this company in this country, using published numbers and five answers, and radar.py lists the 30 flaws that matter today from seven sources.
- **19.2 Every part**: 9 lines added, 5 removed
  - added: **APPLICATION (webapp/backend/app): 47**
  - added: | `extras.py` **new 2026-12-31** | It provides the cost with the customer's own answers, the weekly letter, and the bait, and works with losses.py and the touch token. |
  - added: **ENGINE (shodan-assessment/scripts): 55**
  - added: | `attackcheck.py` **new 2026-12-31** | It reads a company's web server or firewall log and says whether a machine attacked it and which kind, with nothing stored or sent. |
  - added: | `countrynews.py` **new 2026-12-31** | It counts newspaper articles about attacks, outages and unrest by country, using GDELT Project data in 65 languages. |
  - added: | `duties.py` **new 2026-12-31** | It holds one table of whom a company must tell after an attack and how fast, read from the law or authority page. |
  - added: | `groupfacts.py` **new 2026-12-31** | It keeps plain methods of attacker groups from MITRE ATT&CK and MISP galaxy, renewed weekly from MISP galaxy files on GitHub. |
  - added: | `losses.py` **new 2026-12-31** | It estimates what an attack would cost this company in this country, using the company's published numbers and five answers. |
  - added: | `radar.py` **new 2026-12-30** | It lists the 30 flaws that matter today and which of them our eyes can see from outside, using CISA KEV, ENISA EUVD, FIRST EPSS, NIST NVD, BSI CERT-Bund, CISA Vulnrichment and GitHub ...
  - removed: **APPLICATION (webapp/backend/app): 46**
  - removed: **ENGINE (shodan-assessment/scripts): 52**
  - removed: | `attackcheck.py` **new 2026-12-31** | Reads the company's own web server or firewall log and says whether a machine attacked it and which kind. |
  - removed: | `losses.py` **new 2026-12-31** | Prices what an attack would cost this company in this country, using its own published numbers and a simulation. |
  - removed: | `radar.py` **new 2026-12-30** | radar.py lists the 30 flaws that matter today and which our eyes can see from outside. |

**Diagrams**

- **architecture diagram**: 61 text lines changed

## v022 - 2026-12-31 16:33 UTC (git `8303f20`)

Files: [`versions/v022_2026-12-31/`](versions/v022_2026-12-31/HERKOS_ARCHITECTURE.md)

**Summary:** The attack check now reads the company's own server or firewall log and says if a machine attacked it and how. A new page shows four ways to find an attack: outside traces, own logs, Shadowserver sensors, and bait. Losses are now priced from the company's own published numbers in its country, using a real simulation instead of fixed prices. Threat groups are now scored for this company and country, with sources, and groups that do not fit are listed with reasons. The web application has a new AttackCheck page that does not call the server.

Compared with v021_2026-12-31.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 131 (main.py 46, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) | 132 (main.py 47, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) |
| UI pages | 23: Admin, Assistant, Cabinet, Campaign, ChangePassword, Compliance, Contact, Crm, DealReg, Demo, Experience, Fleet, History, Impressum, Landing, Login, NewAssessment, Partners, Perseus, Pipeline, Privacy, Tasks, WhiteLabel | 24: Admin, Assistant, AttackCheck, Cabinet, Campaign, ChangePassword, Compliance, Contact, Crm, DealReg, Demo, Experience, Fleet, History, Impressum, Landing, Login, NewAssessment, Partners, Perseus, Pipeline, Privacy, Tasks, WhiteLabel |
| Engine modules | 57 (+22 self-tests) | 62 (+22 self-tests) |
| Engine files hash-verified per deploy | 39 | 47 |
| Test files | 139 | 140 |

**White paper**

- **1.2 The business process**: 3 lines added, 3 removed
  - added: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - added: | **3 WHOSE IS IT?** | Each asset is now graded for ownership confidence: confirmed, owner to confirm, or not theirs.. Nearness still asks; a name still proves. Each score shows the signals behind it. | no AI | code; ...
  - added: | **4 HOW BAD?** | proof for each finding: tested, version, seen, or only visible. severity from what was seen, and from the CISA list of exploited flaws. CVE Radar: which of the world's 30 current flaws show here | n...
  - removed: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - removed: | **3 WHOSE IS IT?** | confirmed, owner to confirm, or not theirs. nearness asks, a name proves | no AI | code; a doubt becomes a question | `attribution.py`, `shodan_recon.py` |
  - removed: | **4 HOW BAD?** | proof for each finding: tested, version, seen, or only visible. severity from what was seen, and from the CISA list of exploited flaws. CVE Radar: which of the world's 30 current flaws show here | n...
- **19.1 What changed, release by release**: 6 lines added, 0 removed
  - added: **2026-12-31** (after `8303f20`)
  - added: - The attack check now reads the company's own server or firewall log and says if a machine attacked it and how.
  - added: - A new page shows four ways to find an attack: outside traces, own logs, Shadowserver sensors, and bait.
  - added: - Losses are now priced from the company's own published numbers in its country, using a real simulation instead of fixed prices.
  - added: - Threat groups are now scored for this company and country, with sources, and groups that do not fit are listed with reasons.
  - added: - The web application has a new AttackCheck page that does not call the server.
- **19.2 Every part**: 7 lines added, 2 removed
  - added: **PAGES (webapp/frontend/src/pages): 24**
  - added: | `AttackCheck` **new 2026-12-31** | Page of the web application, without calls of the server. |
  - added: **ENGINE (shodan-assessment/scripts): 52**
  - added: | `attackcheck.py` **new 2026-12-31** | Reads the company's own web server or firewall log and says whether a machine attacked it and which kind. |
  - added: | `attacked.py` **new 2026-12-31** | Shows four ways to find an attack: outside traces, own logs read by attackcheck.py, Shadowserver sensors, and bait. |
  - added: | `losses.py` **new 2026-12-31** | Prices what an attack would cost this company in this country, using its own published numbers and a simulation. |
  - added: | `threats.py` **new 2026-12-31** | Scores which groups could attack this company in this country and why, using threat_library.json and deep research. |
  - removed: **PAGES (webapp/frontend/src/pages): 23**
  - removed: **ENGINE (shodan-assessment/scripts): 48**

**Diagrams**

- **architecture diagram**: 51 text lines changed

## v021 - 2026-12-31 13:33 UTC (git `7b00eee`)

Files: [`versions/v021_2026-12-31/`](versions/v021_2026-12-31/HERKOS_ARCHITECTURE.md)

Compared with v020_2026-12-31.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Test files | 138 | 139 |

## v020 - 2026-12-31 10:15 UTC (git `65defd7`)

Files: [`versions/v020_2026-12-31/`](versions/v020_2026-12-31/HERKOS_ARCHITECTURE.md)

**Summary:** The architecture now includes AI attack agents that describe what they would try first at this company, using only the findings. These agents run after the false positive audit. A new security audit runs after every release and once a day. It asks for signs, four models, JEV and code, and changes nothing itself.

Compared with v019_2026-12-31.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Engine modules | 56 (+22 self-tests) | 57 (+22 self-tests) |
| Engine files hash-verified per deploy | 38 | 39 |
| Test files | 136 | 138 |
| Perseus modules | abuse.py, advice.py, client.py, hub.py, incident.py, ruleset.py, vet.py | abuse.py, advice.py, architect.py, client.py, hub.py, incident.py, ruleset.py, vet.py |

**White paper**

- **1.2 The business process**: 1 lines added, 1 removed
  - added: | **8 DEEP PASS** | It starts by itself after the first result is on the page: a web check, then ten times as long for the sources.. It looks at three months of stored history and names that look like theirs, and desc...
  - removed: | **8 DEEP PASS** | starts by itself: the web, then ten times the time for the sources. three months of stored history, names that look like theirs. steps: read, web, prove, judge, scan, deliver | DeepSeek + Exa ask t...
- **19.1 What changed, release by release**: 5 lines added, 0 removed
  - added: **2026-12-31** (after `65defd7`)
  - added: - The architecture now includes AI attack agents that describe what they would try first at this company, using only the findings.
  - added: - These agents run after the false positive audit.
  - added: - A new security audit runs after every release and once a day.
  - added: - It asks for signs, four models, JEV and code, and changes nothing itself.
- **19.2 Every part**: 4 lines added, 2 removed
  - added: **ENGINE (shodan-assessment/scripts): 48**
  - added: | `agents.py` **new 2026-12-31** | It describes AI attack agents and what they would try first at this company, using only the findings, and runs after the false positive audit. |
  - added: **SERVER AGENTS AND DEFENCE (deploy, perseus): 21**
  - added: | `perseus/architect.py` **new 2026-12-31** | It runs the security audit after every release and once a day, asking signs, four models, JEV and code, and changes nothing itself. |
  - removed: **ENGINE (shodan-assessment/scripts): 47**
  - removed: **SERVER AGENTS AND DEFENCE (deploy, perseus): 20**
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Parts that no chapter above mentions yet: `perseus/architect.py`.
  - removed: Every part is mentioned in a chapter above.

**Diagrams**

- **architecture diagram**: 35 text lines changed

## v019 - 2026-12-31 09:02 UTC (git `a042a2b`)

Files: [`versions/v019_2026-12-31/`](versions/v019_2026-12-31/HERKOS_ARCHITECTURE.md)

Compared with v018_2026-12-31.

**White paper**

- **1.2 The business process**: 1 lines added, 1 removed
  - added: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - removed: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
- **19.2 Every part**: 1 lines added, 1 removed
  - added: | `names.py` **new 2026-12-31** | Looks up thousands of names over HTTPS to Google and Cloudflare public resolvers, keeps lines open, and remembers found names so the server's own resolver is not overloaded. |
  - removed: | `names.py` **new 2026-12-31** | thousands of names looked up without breaking the server's own name service. |

**Diagrams**

- **architecture diagram**: 4 text lines changed

## v018 - 2026-12-31 06:50 UTC (git `a042a2b`)

Files: [`versions/v018_2026-12-31/`](versions/v018_2026-12-31/HERKOS_ARCHITECTURE.md)

**Summary:** Names over HTTPS, patience with Shodan, version 2 says why it stopped

Compared with v017_2026-12-31.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Engine modules | 55 (+22 self-tests) | 56 (+22 self-tests) |
| Engine files hash-verified per deploy | 37 | 38 |
| Test files | 135 | 136 |

**White paper**

- **19.1 What changed, release by release**: 2 lines added, 0 removed
  - added: **2026-12-31** (after `a042a2b`)
  - added: - New: names.py
- **19.2 Every part**: 2 lines added, 1 removed
  - added: **ENGINE (shodan-assessment/scripts): 47**
  - added: | `names.py` **new 2026-12-31** | thousands of names looked up without breaking the server's own name service. |
  - removed: **ENGINE (shodan-assessment/scripts): 46**

**Diagrams**

- **architecture diagram**: 11 text lines changed

## v017 - 2026-12-31 05:24 UTC (git `a042a2b`)

Files: [`versions/v017_2026-12-31/`](versions/v017_2026-12-31/HERKOS_ARCHITECTURE.md)

**Summary:** Weekly review: shield parts, abuse reporting, compliance and demo builders, enrichment speed table, critfix database and disk steps described

Compared with v016_2026-12-30.

**White paper**

- **4. colt-web: the application**: 3 lines added, 1 removed
  - added: bound to `127.0.0.1:8090` only; Caddy is its only client. Its configuration comes from the environment
  - added: (`settings.py`, the same names the bots use). The assessment history is a small SQLite table keyed by
  - added: the user's email (`store.py`): job metadata and deck file names, never a secret.
  - removed: bound to `127.0.0.1:8090` only; Caddy is its only client.
- **4.2 What the app does**: 2 lines added, 0 removed
  - added: | Operations mail | `daily_report.py`, `release_notes.py`, `ship_log.py` | at 07:00 UTC the use of the day before (assessments, sign-ins, visitors, model cost) goes to the alert mailbox; after every release the four p...
  - added: | Security headers | `security_headers.py` | HSTS, CSP, X-Frame-Options and the other headers on every answer of the site |
- **5.4 Enrichment: the only place a model is called**: 6 lines added, 2 removed
  - added: - `enrich_parallel.py` shards findings and sizes each shard to its model's measured speed
  - added: (`enrich.MODEL_TOK_S`) and measured length of one answer (`enrich.MODEL_TOKENS`, `tokens_for()`; gpt-oss
  - added: counts its thinking), with a wall-clock budget; a stop is reported as `enrich_truncated`. Eight calls run
  - added: at once (`ENRICH_WORKERS`). Each slower model gets one finding and the rest go to whoever is done first; a
  - added: second try never goes to the model that just failed, and a model that cannot finish in the time left is
  - added: not asked (measured on 30 Dec, `tests/test_enrich_speed.py`).
  - removed: - `enrich_parallel.py` shards findings and sizes each shard to the measured throughput of its model
  - removed: (`enrich.MODEL_TOK_S`), with a wall-clock budget; a stop is reported as `enrich_truncated`.
- **5.5 Artifacts**: 10 lines added, 0 removed
  - added: The main deck is `<company>_Herkos_Findings.pptx`, because the estate comes from certificates, DNS, routing
  - added: data and scan data, not from Shodan alone; the quantum deck uses its cover, footer and colours.
  - added: Beside the security decks: `compliance_assess.py` runs the Compliance module from a company name alone.
  - added: `compliance_enrich.py` asks a model for structured JSON grounded only in the committed reference, with a fixed
  - added: fallback, then the decks and the HTML report are built by code, and `compliance_clarify.py` asks the operator
  - added: afterwards to confirm the scoping the model inferred. `author_geopol.py` writes the two scenes of the
  - added: geopolitics HTML with the same inference and puts them into the fixed shell. `demo_build.py` makes the public
  - added: demo from invented findings with the same builders, so a visit costs no Shodan credit and no model call.
  - added: `pptx_preview.py` draws one slide of a partner's deck as SVG for White Label, so a person looks before it
  - added: ships. `run_log.py` turns the raw engine log into a log the assessed company may read.
- **5.5a CVE Radar and leak watch**: 3 lines added, 1 removed
  - added: under fresh attack) and sends a RED ALERT by Telegram and email when several signs come together. `sentinel.newborn()` reads every name
  - added: registered that day worldwide (smet.cz, CC BY 4.0, credited) and keeps only names that carry a watched company's name and a bait word (login,
  - added: payment, parcel), nine weeks back for comparison. `eol.py` says since when a product is out of support.
  - removed: under fresh attack) and sends a RED ALERT by Telegram and email when several signs come together. `eol.py` says since when a product is out of support.
- **6. The model layer, estate-wide**: 3 lines added, 2 removed
  - added: | Are they callable | `modelcheck.py` calls each one (listed is not callable; a suffix is a different model); `model_watch.py --chain` probes the production contract every deploy; in the engine `model_probe.py` checks...
  - added: | What is in force | `engine_config.py` is the one place that answers which chain and settings are actually in force, instead of guessing between the code default, compose files and env files |
  - added: | One key, many homes | one DigitalOcean key in `assess-bot/.env` (droplet `/opt/colt-stack/assess-bot/.env`), copied to s4biz.io by its `import_secrets.py`; `set_secret.py` proves a key before writing every home; shi...
  - removed: | Are they callable | `modelcheck.py` calls each one (listed is not callable; a suffix is a different model); `model_watch.py --chain` probes the production contract every deploy |
  - removed: | One key, many homes | one DigitalOcean key in `assess-bot/.env` (droplet `/opt/colt-stack/assess-bot/.env`), copied to s4biz.io by its `import_secrets.py`; `set_secret.py` proves a key before writing every home; shi...
- **8. Defence: Perseus and the shield**: 14 lines added, 1 removed
  - added: - **Inside colt-web.** `shield_console.py` reports an attack in Telegram with buttons: reversible, time-boxed
  - added: steps (tarpit, a 15-minute block, the alert) happen at once, anything with a longer reach is asked first.
  - added: `shield_panel.py` lets the same four models review the shield's decisions every six hours; `shield_tuning.py`
  - added: is the only thing they may change, six numbers inside bounds that `shield.py` enforces on every read.
  - added: `attack_digest.py` writes the daily digest of what is new, and `threat_intel.py` maps the events to MITRE
  - added: ATT&CK with a lookup table, not a model. Evidence that must outlive a restart of colt-web is on disk
  - added: (`slow_store.py`). These only label, never block: `ip_reputation.py` (a person or infrastructure),
  - added: `geoip.py` (country only, DB-IP Lite, credited on the privacy page), `client_truth.py` (does the client's
  - added: behaviour match its claim) and `asset_trace.py` (did a browser engine render the page; zero assets proves nothing).
  - added: - **Telling the provider.** In the daily cycle `perseus/abuse.py` sends repeat offenders to AbuseIPDB through
  - added: `abuse_report.py` (only when `ABUSEIPDB_KEY` is set) and writes to a hoster's abuse desk only when every gate
  - added: holds: seen on at least 2 days, at most 5 complaints a day, one per /24 in 30 days, never about research
  - removed: 2013/40, CFAA, Canada CC 342.1); the lawful path is a complaint to the provider, filed by a person.
  - and 2 more lines (git diff shows all)
- **10.2 The road**: 2 lines added, 1 removed
  - added: they advise, code decides. A gate that cannot run is a no. Every engine file in the container is compared
  - added: with a list made from the commit (`stagegate.engine_manifest`).
  - removed: they advise, code decides. A gate that cannot run is a no.
- **11.2 Repairing, without breaking**: 15 lines added, 0 removed
  - added: Before any repair (added after the CRM and Tasks databases stopped on a full disk, 22 Dec):
  - added: - `databases()` looks at every Postgres, running or not; `autopsy()` prints its last log lines; `revive()` repairs
  - added: an empty `postmaster.pid`, or copies and starts an exited database when there is room on the disk. Applications of
  - added: a project whose database is down are not swapped. `python ship.py --databases` stops there.
  - added: - `backup_first()` dumps a database, restores it into a throwaway copy without network and counts, before any
  - added: database swap.
  - added: - `make_room()` removes what nothing uses when less than 8 GB are free; below 4 GB `disk_stop()` builds, pulls
  - added: and scans nothing.
  - added: - `host_remedies()` removes kernels older than the running one, with their headers and tools, only when apt's
  - added: own simulation removes nothing else; the running kernel and one waiting for a reboot are never touched.
  - added: - `heal_pages()` puts a stack's own image back when that repairs its page, and bans ours.
  - added: `python ship.py --remediate` does the same without a release (`stagegate.os_only()`). A release no longer puts the
  - and 3 more lines (git diff shows all)
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Every part is mentioned in a chapter above.
  - removed: Parts that no chapter above mentions yet: `perseus/abuse.py`, `abuse_report.py`, `asset_trace.py`, `attack_digest.py`, `client_truth.py`, `daily_report.py`, `geoip.py`, `ip_reputation.py`, `release_notes.py`, `securit...

## v016 - 2026-12-30 22:14 UTC (git `a042a2b`)

Files: [`versions/v016_2026-12-30/`](versions/v016_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** AI text: work is shared by measured speed

Compared with v015_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Test files | 134 | 135 |

## v015 - 2026-12-30 21:40 UTC (git `4191e96`)

Files: [`versions/v015_2026-12-30/`](versions/v015_2026-12-30/HERKOS_ARCHITECTURE.md)

Compared with v014_2026-12-30.

**White paper**

- **1.2 The business process**: 2 lines added, 2 removed
  - added: | **7 PROVE IT** | Herkos: proof of concept, then a pilot.. Perseus: 30 days, it only watches; report of attacks.. Before a ready rule blocks, a person gets a message with two buttons; it blocks only after an administ...
  - added: | **2 DISCOVER** | We look up the company in public sources only: network registries, certificate records, and public lists of leaks and fake sites.. We match the company name to its networks, find names it still uses...
  - removed: | **7 PROVE IT** | Herkos: proof of concept, then a pilot. Perseus: 30 days, it only watches; report of attacks | 4 models propose a protection rule | code: 24 h of watching and no harm; then a person says yes in Tele...
  - removed: | **2 DISCOVER** | Shodan, certificates, DNS, network registries: public sources only | no AI | code, with a time limit | `shodan_recon.py`, `cert_intel.py`, `asn_sources.py` |
- **19.2 Every part**: 8 lines added, 8 removed
  - added: | `brand.py` | Stores one partner brand per user in theme.json and logo.png on the shared colt_events volume, read by the web app and the bots. |
  - added: | `connect.py` **new 2026-12-30** | Gives a customer's own tools a key for four assessment calls and a signed webhook when a run is finished. |
  - added: | `compliance_assess.py` | Orchestrates the Compliance module from one company name, building compliance.json, four decks, an HTML report and clarify.json, and streams progress to stdout and events.log. |
  - added: | `compliance_enrich.py` | Produces compliance.json for a company across NIS2, CRA and the EU AI Act, grounded only in the committed reference, with a deterministic fallback. |
  - added: | `findings_export.py` **new 2026-12-30** | Exports one run's findings as JSON and CSV for a security team's own tools, with only the listed fields leaving. |
  - added: | `leakwatch.py` **new 2026-12-30** | Checks whether a company's name appears on public lists of ransomware, breaches and fake sites, collecting whole lists and comparing locally. |
  - added: | `outlook.py` **new 2026-12-30** | Adds a forensic look to every report: doors, script pages, three months of stored records and lookalikes, using stored data except lookalikes. |
  - added: | `perseus/advice.py` **new 2026-12-30** | Sends a person a message with two buttons before a ready rule blocks, and blocks only after an administrator's tap and a second gate check. |
  - removed: | `brand.py` | White Label storage: one partner brand per user, shared by the web app and the bots. |
  - removed: | `connect.py` **new 2026-12-30** | Herkos for machines: a key for the customer's own tools, and a message when a report is ready. |
  - removed: | `compliance_assess.py` | the Compliance module orchestrator (parallel to run_assessment.py). |
  - removed: | `compliance_enrich.py` | produce compliance.json for a company across NIS2, CRA and the EU AI Act. |
  - removed: | `findings_export.py` **new 2026-12-30** | the findings of one run for machines: JSON and CSV, for a security team's own tools. |
  - removed: | `leakwatch.py` **new 2026-12-30** | is this company's name on the public lists of criminals, breaches and fake sites? |
  - removed: | `outlook.py` **new 2026-12-30** | what a forensic look adds to EVERY report, not only after an attack. |
  - removed: | `perseus/advice.py` **new 2026-12-30** | perseus.advice -- Perseus advises, a person says yes. |

**Diagrams**

- **architecture diagram**: 44 text lines changed

## v014 - 2026-12-30 21:34 UTC (git `4191e96`)

Files: [`versions/v014_2026-12-30/`](versions/v014_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** Forensic look in every report: doors, claims, history, look-alike names

Compared with v013_2026-12-30.

**White paper**

- **5.8 The forensic look in every report**: new section
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Parts that no chapter above mentions yet: `perseus/abuse.py`, `abuse_report.py`, `asset_trace.py`, `attack_digest.py`, `client_truth.py`, `daily_report.py`, `geoip.py`, `ip_reputation.py`, `release_notes.py`, `securit...
  - removed: Parts that no chapter above mentions yet: `perseus/abuse.py`, `abuse_report.py`, `asset_trace.py`, `attack_digest.py`, `client_truth.py`, `daily_report.py`, `geoip.py`, `ip_reputation.py`, `release_notes.py`, `securit...

## v013 - 2026-12-30 21:30 UTC (git `4191e96`)

Files: [`versions/v013_2026-12-30/`](versions/v013_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** Forensic look in every report: doors, claims, history, look-alike names

Compared with v012_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Engine modules | 53 (+22 self-tests) | 55 (+22 self-tests) |
| Engine files hash-verified per deploy | 35 | 37 |
| Test files | 133 | 134 |

**White paper**

- **1.2 The business process**: 2 lines added, 2 removed
  - added: | **7 VERSION 1** | findings, changes, compliance, geopolitics, post-quantum: decks on the page. findings country by country, the chosen one first; doors to check first; claims, breaches and fake sites. the findings a...
  - added: | **8 DEEP PASS** | starts by itself: the web, then ten times the time for the sources. three months of stored history, names that look like theirs. steps: read, web, prove, judge, scan, deliver | DeepSeek + Exa ask t...
  - removed: | **7 VERSION 1** | findings, changes, compliance, geopolitics, post-quantum: decks on the page. findings country by country, the chosen one first. the findings as JSON and CSV, by key for the customer's own tools | n...
  - removed: | **8 DEEP PASS** | starts by itself: the web, then ten times the time for the sources. steps: read, web, prove, judge, scan, deliver | DeepSeek + Exa ask the web, Jev reads doubts | code proves every quote | `graph.p...
- **19.1 What changed, release by release**: 1 lines added, 0 removed
  - added: - New: leakwatch.py, outlook.py
- **19.2 Every part**: 3 lines added, 1 removed
  - added: **ENGINE (shodan-assessment/scripts): 46**
  - added: | `leakwatch.py` **new 2026-12-30** | is this company's name on the public lists of criminals, breaches and fake sites? |
  - added: | `outlook.py` **new 2026-12-30** | what a forensic look adds to EVERY report, not only after an attack. |
  - removed: **ENGINE (shodan-assessment/scripts): 44**
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Parts that no chapter above mentions yet: `perseus/abuse.py`, `abuse_report.py`, `asset_trace.py`, `attack_digest.py`, `client_truth.py`, `daily_report.py`, `geoip.py`, `ip_reputation.py`, `release_notes.py`, `securit...
  - removed: Parts that no chapter above mentions yet: `perseus/abuse.py`, `abuse_report.py`, `asset_trace.py`, `attack_digest.py`, `client_truth.py`, `daily_report.py`, `geoip.py`, `ip_reputation.py`, `release_notes.py`, `securit...

**Diagrams**

- **architecture diagram**: 20 text lines changed

## v012 - 2026-12-30 21:18 UTC (git `4191e96`)

Files: [`versions/v012_2026-12-30/`](versions/v012_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** Findings country by country, the chosen country first; questions with what to do

Compared with v011_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Test files | 132 | 133 |

**White paper**

- **1.2 The business process**: 1 lines added, 1 removed
  - added: | **7 VERSION 1** | findings, changes, compliance, geopolitics, post-quantum: decks on the page. findings country by country, the chosen one first. the findings as JSON and CSV, by key for the customer's own tools | n...
  - removed: | **7 VERSION 1** | findings, changes, compliance, geopolitics, post-quantum: decks on the page. the findings as JSON and CSV, by key for the customer's own tools | no AI | code builds | `build_findings_deck.js`, `fin...
- **5.7 Proof, files for machines, homepage names**: 2 lines added, 0 removed
  - added: The findings deck goes **country by country**: the country chosen at the start first and in full, then one list for each other one
  - added: (`shodan_recon.country_of`, `build_findings_deck.js`). Servers whose owner is open stand there as "Is it yours?" (`owner_cards`), never counted.

**Diagrams**

- **architecture diagram**: 2 text lines changed

## v011 - 2026-12-30 21:01 UTC (git `4191e96`)

Files: [`versions/v011_2026-12-30/`](versions/v011_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** The first look always asks Shodan; live deep pass; page tells when it is old; Ubuntu updates on the test platform first

Compared with v010_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| Test files | 131 | 132 |

**White paper**

- **5.6 The deep pass**: 1 lines added, 1 removed
  - added: The first result comes in 3 to 7 minutes; finding names may use 45 percent of the search time, the rest belongs to Shodan. Then `deep` (package in `webapp/backend/app`) goes on by itself, one company at
  - removed: The first result comes in 3 to 7 minutes. Then `deep` (package in `webapp/backend/app`) goes on by itself, one company at
- **11.2 Repairing, without breaking**: 2 lines added, 0 removed
  - added: **Ubuntu's own updates go to the test platform first** (`stagegate.update_os`), with a restart and all checks, on every release and
  - added: every morning. Then `prove_os` tells production which versions worked, and patchwatch installs those and nothing else.

## v010 - 2026-12-30 20:45 UTC (git `4191e96`)

Files: [`versions/v010_2026-12-30/`](versions/v010_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** Proof for each finding, API and webhook, homepage names, Perseus asks first, clean PowerPoint files

Compared with v009_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 122 (main.py 46, campaign/api.py 25, leaks.py 11, crmgate.py 10, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) | 131 (main.py 46, campaign/api.py 25, leaks.py 11, crmgate.py 10, connect.py 9, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) |
| Backend modules | 43, and the packages campaign, deep | 44, and the packages campaign, deep |
| Engine modules | 51 (+22 self-tests) | 53 (+22 self-tests) |
| Engine files hash-verified per deploy | 33 | 35 |
| Test files | 127 | 131 |
| Perseus modules | abuse.py, client.py, hub.py, incident.py, ruleset.py, vet.py | abuse.py, advice.py, client.py, hub.py, incident.py, ruleset.py, vet.py |

**White paper**

- **1.2 The business process**: 4 lines added, 4 removed
  - added: | **7 PROVE IT** | Herkos: proof of concept, then a pilot. Perseus: 30 days, it only watches; report of attacks | 4 models propose a protection rule | code: 24 h of watching and no harm; then a person says yes in Tele...
  - added: | **9 RUN + GROW** | Perseus learns every day, watches every 10 minutes and warns by Telegram and email. a new assessment shows what changed; renewal or more | models explain an attack | a person allows each new rule ...
  - added: | **4 HOW BAD?** | proof for each finding: tested, version, seen, or only visible. severity from what was seen, and from the CISA list of exploited flaws. CVE Radar: which of the world's 30 current flaws show here | n...
  - added: | **7 VERSION 1** | findings, changes, compliance, geopolitics, post-quantum: decks on the page. the findings as JSON and CSV, by key for the customer's own tools | no AI | code builds | `build_findings_deck.js`, `fin...
  - removed: | **7 PROVE IT** | Herkos: proof of concept, then a pilot. Perseus: 30 days, it only watches; report of attacks | 4 models propose a protection rule | code: 24 h of watching and no harm to real visitors before a rule ...
  - removed: | **9 RUN + GROW** | Perseus learns every day, watches every 10 minutes and warns by Telegram and email. a new assessment shows what changed; renewal or more | models explain an attack | code blocks; a person renews |...
  - removed: | **4 HOW BAD?** | severity from what was seen, and from the CISA list of exploited flaws. CVE Radar: which of the world's 30 current flaws show here | no AI | code | `kev.py`, `radar.py`, `products.py` |
  - removed: | **7 VERSION 1** | findings, changes, compliance, geopolitics, post-quantum: decks on the page | no AI | code builds | `build_findings_deck.js`, `build_compliance_deck.js`, `build_quantum_deck.js` |
- **5.7 Proof, files for machines, homepage names**: new section
- **8. Defence: Perseus and the shield**: 2 lines added, 1 removed
  - added: hostile match, zero clean hits) decide when a rule is ready. Then `advice.py` asks a person in Telegram: what happened, what
  - added: changes, what could go wrong. No yes, no block (`PERSEUS_AUTO=1` skips the question). `review()` demotes a rule that refused a person.
  - removed: hostile match, zero clean hits) decide, and `review()` demotes a rule that refused a person.
- **19.1 What changed, release by release**: 2 lines added, 0 removed
  - added: **2026-12-30** (after `4191e96`)
  - added: - New: connect.py, findings_export.py, perseus/advice.py
- **19.2 Every part**: 6 lines added, 3 removed
  - added: **APPLICATION (webapp/backend/app): 46**
  - added: | `connect.py` **new 2026-12-30** | Herkos for machines: a key for the customer's own tools, and a message when a report is ready. |
  - added: **ENGINE (shodan-assessment/scripts): 44**
  - added: | `findings_export.py` **new 2026-12-30** | the findings of one run for machines: JSON and CSV, for a security team's own tools. |
  - added: **SERVER AGENTS AND DEFENCE (deploy, perseus): 20**
  - added: | `perseus/advice.py` **new 2026-12-30** | perseus.advice -- Perseus advises, a person says yes. |
  - removed: **APPLICATION (webapp/backend/app): 45**
  - removed: **ENGINE (shodan-assessment/scripts): 43**
  - removed: **SERVER AGENTS AND DEFENCE (deploy, perseus): 19**

**Diagrams**

- **architecture diagram**: 44 text lines changed

## v009 - 2026-12-30 19:55 UTC (git `dc86edc`)

Files: [`versions/v009_2026-12-30/`](versions/v009_2026-12-30/HERKOS_ARCHITECTURE.md)

Compared with v008_2026-12-30.

**White paper**

- **1.2 The business process**: 1 lines added, 1 removed
  - added: | **0 WATCH THE WORLD** | We watch about 2,000 big companies in Europe and Angola ourselves: news, criminal groups, fake sites, devices under attack.. A red alert comes at once by Telegram and email with a report; one...
  - removed: | **0 WATCH THE WORLD** | about 2,000 big companies of Europe and Angola, watched by itself: news, criminal groups, fake sites, devices under attack. red alert at once by Telegram and email with a report; one sign alo...
- **19.2 Every part**: 2 lines added, 2 removed
  - added: | `dealmatch.py` | Matches an email to a deal using weighted signals and returns the evidence, so the card can show why. |
  - added: | `sentinel.py` **new 2026-12-30** | Watches big companies of Europe and Angola from open sources and raises the alarm to us by Telegram and email. |
  - removed: | `dealmatch.py` | WHICH DEAL IS THIS EMAIL ABOUT? Deterministic, explainable, refuses to guess. |
  - removed: | `sentinel.py` **new 2026-12-30** | watches the big companies of Europe and Angola by itself and raises the alarm. |

**Diagrams**

- **architecture diagram**: 22 text lines changed

## v008 - 2026-12-30 19:23 UTC (git `dc86edc`)

Files: [`versions/v008_2026-12-30/`](versions/v008_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** The alarm watch reads every domain registered in the world each day (smet.cz, CC BY 4.0). Two bait names in a quiet week are a warning, ten are a wave. No paid source is needed.

Compared with v007_2026-12-30.

**White paper**

- **19.1 What changed, release by release**: 2 lines added, 0 removed
  - added: **2026-12-30** (after `dc86edc`)
  - added: - Purpose changed: sentinel.py
- **19.2 Every part**: 1 lines added, 1 removed
  - added: | `sentinel.py` **new 2026-12-30** | watches the big companies of Europe and Angola by itself and raises the alarm. |
  - removed: | `sentinel.py` **new 2026-12-30** | Watches big companies of Europe and Angola from Wikidata and open sources, and raises Telegram and email alarms on red signs. |

**Diagrams**

- **architecture diagram**: 13 text lines changed

## v007 - 2026-12-30 18:49 UTC (git `a19f7fb`)

Files: [`versions/v007_2026-12-30/`](versions/v007_2026-12-30/HERKOS_ARCHITECTURE.md)

Compared with v006_2026-12-30.

**White paper**

- **19.2 Every part**: 9 lines added, 9 removed
  - added: | `crmboard.py` **new 2026-12-18** | Holds the CRM roster and snapshot files in colt-web's /data volume, written by an administrator and the droplet agent, using taskboard's shared helpers. |
  - added: | `dealreg.py` | Defines deal registration rules as channel-sales market defaults with named sources, to be replaced when the real programme guide is written. |
  - added: | `sentinel.py` **new 2026-12-30** | Watches big companies of Europe and Angola from Wikidata and open sources, and raises Telegram and email alarms on red signs. |
  - added: | `shield_panel.py` | Asks four models to review the shield's evidence, requires consensus of at least 3 of 4, clamps changes through shield_tuning.propose(), and sends one report. |
  - added: | `siege.py` | Feeds the public siege page from an in-memory ring buffer, truncating addresses on the way in and echoing paths only when they match the probe corpus. |
  - added: | `eol.py` **new 2026-12-30** | Answers whether a software version is still supported using endoflife.date, loaded weekly, with no statement when data is missing. |
  - added: | `radar.py` **new 2026-12-30** | radar.py lists the 30 flaws that matter today and which our eyes can see from outside. |
  - added: | `dnstwist` **new 2026-12-30** | dnstwist is a Python library, version 20250130, used by the web application. |
  - added: | `security.yml` | security.yml is the Security workflow. |
  - removed: | `crmboard.py` **new 2026-12-18** | who may use the CRM (warpdrive, crm.herkos.net), who administers it, and what they do there. |
  - removed: | `dealreg.py` | deal registration: a reseller tells us about a large deal BEFORE it closes, and in return gets price protection, a discount and dedicated support on it. |
  - removed: | `sentinel.py` **new 2026-12-30** | watches the big companies of Europe and Angola by itself and raises the alarm. |
  - removed: | `shield_panel.py` | the SAME four models, now reviewing what the shield did. |
  - removed: | `siege.py` | Live attack feed for the public siege page - redacted at the source. |
  - removed: | `eol.py` **new 2026-12-30** | is this version still supported by its maker? |
  - removed: | `radar.py` **new 2026-12-30** | the 30 flaws that matter in the world today, and which of them our eyes can see from outside. |
  - removed: | `dnstwist` **new 2026-12-30** | Python library dnstwist, version 20250130, used by the web application. |
  - removed: | `security.yml` | Security. |

**Diagrams**

- **architecture diagram**: 26 text lines changed

## v006 - 2026-12-30 18:28 UTC (git `a19f7fb`)

Files: [`versions/v006_2026-12-30/`](versions/v006_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** Alarm watch: big companies of Europe and Angola are watched by themselves, RED ALERT by Telegram and email. Vulnrichment, endoflife.date and dnstwist joined. The business steps and the news on the picture renew themselves at each release.

Compared with v005_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 119 (main.py 46, campaign/api.py 25, crmgate.py 10, pipeline.py 9, leaks.py 8, taskgate.py 8, dealreg.py 7, campaign/public.py 6) | 122 (main.py 46, campaign/api.py 25, leaks.py 11, crmgate.py 10, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) |
| Backend modules | 42, and the packages campaign, deep | 43, and the packages campaign, deep |
| Engine modules | 50 (+22 self-tests) | 51 (+22 self-tests) |
| Engine files hash-verified per deploy | 32 | 33 |
| Test files | 126 | 127 |

**White paper**

- **1.2 The business process**: 2 lines added, 1 removed
  - added: *Made from `docs/architecture/archflow.py`, `process.json` and `pipeline.STAGES_BY_TRACK`. Do not edit by hand.*
  - added: | **0 WATCH THE WORLD** | about 2,000 big companies of Europe and Angola, watched by itself: news, criminal groups, fake sites, devices under attack. red alert at once by Telegram and email with a report; one sign alo...
  - removed: *Made from `docs/architecture/archflow.py` and `pipeline.STAGES_BY_TRACK`. Do not edit by hand.*
- **5.5a CVE Radar and leak watch**: 2 lines added, 0 removed
  - added: `sentinel.py` watches about 2,000 big companies of Europe and Angola by itself (Wikidata, GDELT news, ransomware claims, fake-site lists, lookalike names, devices
  - added: under fresh attack) and sends a RED ALERT by Telegram and email when several signs come together. `eol.py` says since when a product is out of support.
- **17. Keeping this current**: 2 lines added, 1 removed
  - added: `pipeline.py`. The first words of a step are written by a person. When its parts change, or a new part joins, DeepSeek writes the
  - added: step again, code checks the words, and `process.json` keeps them; a person's edit wins again. "What is new" under it comes from the last releases. A test
  - removed: `pipeline.py`. The words of the steps are written by a person: the weekly review compares them with what changed. A test
- **19.1 What changed, release by release**: 3 lines added, 0 removed
  - added: **2026-12-30** (after `a19f7fb`)
  - added: - New: sentinel.py, eol.py, dnstwist
  - added: - Purpose changed: radar.py
- **19.2 Every part**: 7 lines added, 4 removed
  - added: **APPLICATION (webapp/backend/app): 45**
  - added: | `sentinel.py` **new 2026-12-30** | watches the big companies of Europe and Angola by itself and raises the alarm. |
  - added: **ENGINE (shodan-assessment/scripts): 43**
  - added: | `eol.py` **new 2026-12-30** | is this version still supported by its maker? |
  - added: | `radar.py` **new 2026-12-30** | the 30 flaws that matter in the world today, and which of them our eyes can see from outside. |
  - added: **LIBRARIES WE BUILD ON: 15**
  - added: | `dnstwist` **new 2026-12-30** | Python library dnstwist, version 20250130, used by the web application. |
  - removed: **APPLICATION (webapp/backend/app): 44**
  - removed: **ENGINE (shodan-assessment/scripts): 42**
  - removed: | `radar.py` **new 2026-12-30** | Lists the 30 flaws that matter today and which of them our eyes can see from outside, with arithmetic points and no model ranking anything. |
  - removed: **LIBRARIES WE BUILD ON: 14**

**Diagrams**

- **architecture diagram**: new box '0 WATCH THE WORLD'; 173 text lines changed

## v005 - 2026-12-30 17:50 UTC (git `ecc4cf1`)

Files: [`versions/v005_2026-12-30/`](versions/v005_2026-12-30/HERKOS_ARCHITECTURE.md)

Compared with v004_2026-12-30.

**White paper**

- **19.2 Every part**: 130 lines added, 130 removed
  - added: | `abuse_report.py` | Submits hostile IPs to AbuseIPDB by HTTPS POST, opt-in via ABUSEIPDB_KEY, rate-limited and deduped locally so an IP is not reported twice within a day. |
  - added: | `alerts.py` | Runs in-memory sliding-window detection rules that send Telegram and email alerts, rate-limited by a cooldown and a global storm cap, and never blocks requests. |
  - added: | `asset_trace.py` | Records whether a browser engine rendered a page, and may only confirm a browser, never conclude that something is a script. |
  - added: | `assistant.py` | Calls a DeepSeek LLM with a MEDDPICC, outreach and help-desk system prompt, plus an allowlisted live-research OSINT fetch that treats fetched web content as data, never instructions. |
  - added: | `attack_digest.py` | Builds a daily attack digest whose unknowns() reads the event log for sources that collected 404s across many distinct paths and subtracts what the corpus already names. |
  - added: | `auth.py` | Provides an in-memory colt_auth.Auth instance using email as uid and signed session cookies, adding both candidate colt_auth locations to sys.path. |
  - added: | `campaign/` **new 2026-12-30** | Finds companies that can become partners, proves their people, writes, waits and listens, sending nothing before a person approves. |
  - added: | `client_truth.py` | Reads one already-written evt=http record and returns a list of reasons comparing the client's claim against its own behaviour, labelling only and never blocking or scoring. |
  - added: | `crmgate.py` **new 2026-12-18** | Gates crm.herkos.net behind herkos.net sign-in using strict OpenID Connect, with Caddy checking /api/crmgate/check before every request. |
  - added: | `daily_report.py` | Emails ALERT_EMAIL who used cybergod.ai yesterday and what they ran, reading the jobs SQLite and events.log as a background task inside colt-web. |
  - added: | `dealreg_panel.py` | Gives a four-model second opinion on whether two registrations are the same deal, raising flags for humans and writing the partner reply, while dealreg.duplicate_of() decides. |
  - added: | `deep/` **new 2026-12-30** | Takes a second, long look at a company after the first result is on the page, with research, graph and runner. |
  - removed: | `abuse_report.py` | submit hostile IPs to AbuseIPDB (the correct, community-consumed way). |
  - removed: | `alerts.py` | secure-by-design detection for cybergod.ai. Sliding-window rules -> Telegram + email. |
  - removed: | `asset_trace.py` | did a BROWSER ENGINE actually render the page this address asked for? |
  - removed: | `assistant.py` | Cassandra assistant , ported from cassandra-bot/cassandra_bot.py for the web app. |
  - removed: | `attack_digest.py` | The daily attack digest: what happened, what is NEW, and what the four models say to change. |
  - removed: | `auth.py` | Auth glue: an in-memory colt_auth.Auth instance (email as uid) + signed session cookies. |
  - removed: | `campaign/` **new 2026-12-30** | The Sales campaign: find companies that can become partners, prove their people, write, wait, listen. |
  - removed: | `client_truth.py` | does the client's OWN behaviour agree with the client's OWN claim? |
  - removed: | `crmgate.py` **new 2026-12-18** | herkos.net's sign-in in front of the CRM (warpdrive, crm.herkos.net). |
  - removed: | `daily_report.py` | "who used cybergod.ai yesterday, and what did they run?" -> emailed to ALERT_EMAIL. |
  - removed: | `dealreg_panel.py` | the four-model second opinion on "are these two registrations the same deal?" |
  - removed: | `deep/` **new 2026-12-30** | deep - the second, long look at a company, after the first result is already on the page. |
  - and 236 more lines (git diff shows all)

**Diagrams**

- **architecture diagram**: 260 text lines changed

## v004 - 2026-12-30 17:25 UTC (git `ecc4cf1`)

Files: [`versions/v004_2026-12-30/`](versions/v004_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** CVE Radar, security notices, leak watch, the stop for a company under attack, and the new promise: no scan, no login, no attack.

Compared with v003_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 109 (main.py 46, campaign/api.py 23, crmgate.py 10, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) | 119 (main.py 46, campaign/api.py 25, crmgate.py 10, pipeline.py 9, leaks.py 8, taskgate.py 8, dealreg.py 7, campaign/public.py 6) |
| Backend modules | 41, and the packages campaign, deep | 42, and the packages campaign, deep |
| Engine modules | 45 (+22 self-tests) | 50 (+22 self-tests) |
| Engine files hash-verified per deploy | 26 | 32 |
| Test files | 122 | 126 |

**White paper**

- **1.1 The rules everything else follows**: 1 lines added, 1 removed
  - added: | **No scan, no login, no attack on the company assessed.** What we open ourselves is in the log (`contact.py`). Active probing needs `ACTIVE_PROBE=1` AND a written authorisation reference. | `active_probe.enabled()` |
  - removed: | **Not one packet to the company assessed.** Active probing needs `ACTIVE_PROBE=1` AND a written authorisation reference. | `active_probe.enabled()` |
- **1.2 The business process**: 4 lines added, 4 removed
  - added: | **1 FIND PARTNERS** | Sales campaign: own LinkedIn contacts, web search, public list of networks. one company = up to 100 points; owner, head of sales, head of partners. or warn companies: one flaw of the CVE Radar,...
  - added: The first result takes 3 to 7 minutes, the deep pass 30 to 60. No scan, no login, no attack.
  - added: | **1 ASK** | a name, a domain, a network number, companies they bought. anything unclear is asked back. under attack right now? then it does not start | no AI | the person who starts it | `seedparse.py`, `clarify.py`...
  - added: | **4 HOW BAD?** | severity from what was seen, and from the CISA list of exploited flaws. CVE Radar: which of the world's 30 current flaws show here | no AI | code | `kev.py`, `radar.py`, `products.py` |
  - removed: | **1 FIND PARTNERS** | Sales campaign: own LinkedIn contacts, web search, public list of networks. one company = up to 100 points; owner, head of sales, head of partners | models read the web (Exa) and must quote the...
  - removed: The first result takes 3 to 7 minutes, the deep pass 30 to 60. Not one packet is sent to the company assessed.
  - removed: | **1 ASK** | a name, a domain, a network number, companies they bought. anything unclear is asked back | no AI | the person who starts it | `seedparse.py`, `clarify.py` |
  - removed: | **4 HOW BAD?** | severity from what was seen, and from the CISA list of exploited flaws | no AI | code | `kev.py`, `shodan_recon.py` |
- **5.5a CVE Radar and leak watch**: new section
- **19.1 What changed, release by release**: 6 lines added, 0 removed
  - added: **2026-12-30** (after `26b3c0a`)
  - added: - New: egress.py, entry_point.py
  - added: - Purpose changed: kev.py
  - added: **2026-12-30** (after `26b3c0a`)
  - added: - New: leaks.py, contact.py, products.py, radar.py
  - added: - Purpose changed: shield_console.py, cert_intel.py, email_auth.py, naming.py, campaign/
- **19.2 Every part**: 8 lines added, 2 removed
  - added: **APPLICATION (webapp/backend/app): 44**
  - added: | `leaks.py` **new 2026-12-30** | leak watch: did a criminal group name one of our customers or its suppliers, is one of its services on the list of known breaches, and are fake sites using its name? |
  - added: **ENGINE (shodan-assessment/scripts): 42**
  - added: | `contact.py` **new 2026-12-30** | what we open at the company itself, in one place and under one name. |
  - added: | `egress.py` **new 2026-12-30** | stored-only mode: this process may talk to data providers and to nobody else. |
  - added: | `entry_point.py` **new 2026-12-30** | "this company was attacked on day D. Which doors were open, and what do you check first?" |
  - added: | `products.py` **new 2026-12-30** | the ONE table that names products: in a scan record, in CISA's list, and in a Shodan search. |
  - added: | `radar.py` **new 2026-12-30** | the 30 flaws that matter in the world today, and which of them our eyes can see from outside. |
  - removed: **APPLICATION (webapp/backend/app): 43**
  - removed: **ENGINE (shodan-assessment/scripts): 37**

**Diagrams**

- **architecture diagram**: new box '1. Scope (no scan, no login)'; box removed '1. Scope (no packet to the target)'; 47 text lines changed

## v003 - 2026-12-30 16:34 UTC (git `ecc4cf1`)

Files: [`versions/v003_2026-12-30/`](versions/v003_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** The business process stands on top of the diagram: one customer and one assessment, step by step, with who decides. Documenso by name.

Compared with v002_2026-12-30.

**White paper**

- **1.2 The business process**: new section
- **9. Business tools**: 2 lines added, 2 removed
  - added: - **Document signing, Documenso** (`deploy/sign/agent.py`, guide `docs/SIGNING.md`): Documenso at sign.herkos.net on the test platform. It
  - added: label never moves a card; the gates are signatures, and a person moves the card.
  - removed: - **Document signing** (`deploy/sign/agent.py`, guide `docs/SIGNING.md`): Documenso at sign.herkos.net on the test platform. It
  - removed: label never moves a card, signature events do.
- **17. Keeping this current**: 3 lines added, 0 removed
  - added: - **The business process** (`archflow.py`) stands on top of the diagram and in section 1.2. The stages are read from
  - added: `pipeline.py`. The words of the steps are written by a person: the weekly review compares them with what changed. A test
  - added: fails when a step names a file that is gone.
- **19.3 For the weekly review**: 1 lines added, 1 removed
  - added: Parts that no chapter above mentions yet: `perseus/abuse.py`, `abuse_report.py`, `asset_trace.py`, `attack_digest.py`, `client_truth.py`, `daily_report.py`, `geoip.py`, `ip_reputation.py`, `release_notes.py`, `securit...
  - removed: Parts that no chapter above mentions yet: `perseus/abuse.py`, `abuse_report.py`, `asset_trace.py`, `attack_digest.py`, `client_truth.py`, `daily_report.py`, `geoip.py`, `ip_reputation.py`, `notify.py`, `release_notes....

**Diagrams**

- **architecture diagram**: new box '1 FIND PARTNERS'; new box '2 WRITE'; new box '3 MEET'; new box '4 SIGN THE NDA'; new box '5 REGISTER THE DEAL'; new box '6 ASSESS WITH HERKOS'; new box '7 PROVE IT'; new box '8 CONTRACT + MONEY'; new box '9 RUN + GROW'; new box '1 ASK'; new box '2 DISCOVER'; new box '3 WHOSE IS IT?'; new box '4 HOW BAD?'; new box '5 WRITE'; new box '6 CHECK'; new box '7 VERSION 1'; new box '8 DEEP PASS'; new box '9 VERSION 2'; new box 'DOCUMENSO - signing'; box removed 'Document signing (deploy/sign)'; 172 text lines changed

## v002 - 2026-12-30 16:11 UTC (git `ecc4cf1`)

Files: [`versions/v002_2026-12-30/`](versions/v002_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** Jev, the deep pass, the Sales campaign and document signing are drawn. From now on code finds every part at each release and DeepSeek describes it.

Compared with v001_2026-12-30.

**Facts** (measured from the code)

| Fact | Before | After |
|---|---|---|
| HTTP routes | 80 (main.py 46, crmgate.py 10, pipeline.py 9, taskgate.py 8, dealreg.py 7) | 109 (main.py 46, campaign/api.py 23, crmgate.py 10, pipeline.py 9, taskgate.py 8, dealreg.py 7, campaign/public.py 6) |
| Backend modules | 41 | 41, and the packages campaign, deep |
| The judge | (none) | `typesafe-jev-1.13.0` |
| Deep pass | (none) | read -> web -> prove -> judge -> scan -> deliver; at most 25 a day |

**White paper**

- **(top of the document)**: 3 lines added, 2 removed
  - added: > is MEASURED from the repository and from the operator's last production scan. Chapter 19 (every
  - added: > part, and what each release changed) is found by code and worded by DeepSeek at every release; the other
  - added: > chapters are reviewed every week. Where this text and the code disagree, the code is right and this text is a bug.
  - removed: > is MEASURED from the repository and from the operator's last production scan; the narrative is
  - removed: > reviewed every week. Where this text and the code disagree, the code is right and this text is a bug.
- **2. Topology**: 2 lines added, 2 removed
  - added: | **Staging twin 165.245.244.174** (same size, image, region) | the release gate's copy of colt-web; jobhw.org's 24/7 apply agent; document signing (`deploy/sign`, sign.herkos.net), awake only while somebody uses it |...
  - added: | **DigitalOcean Serverless Inference** | the four-model chain (see Facts), the web search tool (Exa), and Jev, the judge, through the System One API | - |
  - removed: | **Staging twin 165.245.244.174** (same size, image, region) | the release gate's copy of colt-web; jobhw.org's 24/7 apply agent | `pipeline.yml` deploys and reboots every release here first |
  - removed: | **DigitalOcean Serverless Inference** | the four-model chain (see Facts) | - |
- **4.2 What the app does**: 2 lines added, 0 removed
  - added: | Deep pass | `DeepPanel` on the assessment page, `/api/assess/*/deep`, package `deep` | version 2 of a result, see section 5.6 |
  - added: | Sales campaign | `Campaign`, `/api/campaign/*`, package `campaign` | finds companies, proves people, writes, sends after a person's yes; its own purse and stop list. `docs/SALES_CAMPAIGN.md` |
- **5.2 Recon and the ownership gates (`shodan_recon.py`)**: 4 lines added, 0 removed
  - added: - **Three answers, not two:** confirmed; owner to confirm (servers beside confirmed ones, or tied only by a host name that
  - added: no longer exists: asked on a slide of its own, never counted); not theirs (dropped, with the reason).
  - added: - **A list that was cut or not read to its end is written down** and forbids the conclusions that need all of it.
  - added: - **The country** a seed names by itself (`places.py`) sets priority and wording, never a guess.
- **5.3 Classification and passive checks**: 4 lines added, 2 removed
  - added: `classify_all()` names every condition of a service and `rate()` takes the severity from evidence: a flaw on
  - added: CISA's list of exploited flaws (`kev.py`, loaded daily) or a device of a company they bought is CRITICAL, a firewall
  - added: whose version nobody sees is HIGH with the flaw to check. Exposed PBX and NAS, secrets managers, cluster
  - added: ports and SNMP have rules of their own. Passive modules add email authentication
  - removed: `classify()` grades what it found (edge appliances such as WatchGuard or Barracuda are CRITICAL,
  - removed: exposed PBX and NAS, secrets managers, SNMP). Passive modules add email authentication
- **5.4 Enrichment: the only place a model is called**: 5 lines added, 2 removed
  - added: - **Claim check:** `claims.py` compares what a model wrote with the evidence, by code, before a slide is drawn. A cloud,
  - added: malware or a CVE that no evidence names loses its sentence.
  - added: - **Audit:** `audit_fp.py` lets every finding be read by a model that did not write it, and by **Jev** (`jev.py`),
  - added: a System One model that answers yes or no with a probability and never writes a word. A flag is a vote, ownership
  - added: data decides. When nobody could read the report, the cover says NOT AUDITED.
  - removed: - **False-positive audit:** `audit_fp.py` asks a different model, from a different vendor, to flag
  - removed: suspects. It is a signal; deterministic ownership data decides.
- **5.6 The deep pass**: new section
- **6. The model layer, estate-wide**: 1 lines added, 0 removed
  - added: | The judge | Jev, through its own key `JEV_API_KEY`, which ship.py takes from jobhw.org's env file; `modelcheck.py` asks it one question at every check |
- **9. Business tools**: 2 lines added, 0 removed
  - added: - **Document signing** (`deploy/sign/agent.py`, guide `docs/SIGNING.md`): Documenso at sign.herkos.net on the test platform. It
  - added: sleeps, wakes for a signature and stays asleep during a release test. `python ship.py --sign` installs or repairs it.
- **17. Keeping this current**: 7 lines added, 2 removed
  - added: - **Every part, at every release** (`archparts.py`): code finds each module, package, page, agent, workflow, library and
  - added: model outside the chain. The first DeepSeek model of the chain describes what is new or changed and writes what the
  - added: release changed in the architecture. Code checks each sentence: a file it names must exist, a number must stand in the source.
  - added: Without a model the part's own first sentence is taken, so a new part is never missing. `parts.json` keeps the result.
  - added: sections, then the next ship publishes them. Chapter 19.3 names
  - added: the parts that no chapter mentions yet: that list is its work.
  - added: - To regenerate by hand: `python docs/architecture/archgen.py`, without a model: `--no-model`.
  - removed: sections, then the next ship publishes them.
  - removed: - To regenerate by hand: `python docs/architecture/archgen.py`.
- **19. Every part, and what each release changed**: new section
- **19.1 What changed, release by release**: new section
- **19.2 Every part**: new section
- **19.3 For the weekly review**: new section

**Diagrams**

- **architecture diagram**: new box 'Deep pass - version 2 (app/deep)'; new box 'Sales campaign (app/campaign)'; new box 'Document signing (deploy/sign)'; new box 'Jev - the judge'; 369 text lines changed

## v001 - 2026-12-30 16:06 UTC (git `ecc4cf1`)

Files: [`versions/v001_2026-12-30/`](versions/v001_2026-12-30/HERKOS_ARCHITECTURE.md)

**Summary:** Weekly review of 28 Dec 2026: Joplin, the estate agent and disk report, MOM to tasks, the CRM Gmail patch and the new critfix guards described with their files; the Go rebuilds and two timers measured again on a Windows checkout. From this version on every version is kept in versions/ and logged here.

First versioned copy, compared with the newest committed one that differs (git `ecc4cf1`). Before it: 16 commits changed the white paper since 2026-12-21; `git log -- docs/architecture/` holds them.

**White paper**

- **(top of the document)**: 2 lines added, 0 removed
  - added: > **Versions.** This file is always the newest version. Every earlier one is kept in `versions/`, and
  - added: > `CHANGELOG.md` says what changed in each.
- **17. Keeping this current**: 8 lines added, 0 removed
  - added: - **Every version is kept.** When the white paper or a diagram changes in substance, `archgen.py` freezes
  - added: the white paper and both diagrams in `docs/architecture/versions/vNNN_<date>/` and writes an entry at the
  - added: top of `docs/architecture/CHANGELOG.md`: the facts before and after, the sections with the lines added and
  - added: removed, and the diagram boxes that appeared or went. The entry is measured by comparing the two copies,
  - added: so it lists nothing that was not changed. A new time or commit alone is no new version.
  - added: - The files in `docs/architecture/` keep their names and are always the newest version, so links keep
  - added: working. The version number stands in the generated line of the Facts section. The Word file and the PNGs
  - added: are only kept for the newest version, because they are made from the copies in `versions/`.


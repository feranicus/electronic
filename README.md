# Herkos + Perseus

**See it. Fix it. Guard it.**

We're an AI cybersecurity assessment tool that looks at an organisation from an attacker's point of
view and turns that into business-ready evidence that even non-technical leaders can act on in
minutes, all without accessing their systems.

This repository is the whole of it: the assessment engine, the web app at
[herkos.net](https://herkos.net), the Telegram bots, the Perseus guard, and the automation that
tests, ships and watches all of it. Built and run by S4Biz Group, hosted in Frankfurt.

---

## The two products

| | **Herkos** (see) | **Perseus** (guard) |
|---|---|---|
| What it does | Type a company name. About two minutes later: every exposed system, the risk in euros, who would attack, and which laws apply. | Sits in front of websites and apps, recognises scanners and attackers, and blocks them in milliseconds. |
| What touches the customer | No scan, no login, no attack. Public sources and a few pages of the public website, under our own name. | Nothing underneath changes: it runs in front of what already exists, with no firewall or network change. |
| What comes out | Four decks (findings, risk in euros, likely attackers, value of the fix), a live animated report, and compliance decks for NIS2, the Cyber Resilience Act and the EU AI Act (plus the Canadian set). | Time-boxed blocks that expire by themselves, alerts in Grafana and Telegram, and a weekly review of every rule. |
| How it is sold | A one-off assessment or a report seat. | A monthly subscription. |

**Fix** is the partner's part. We sell through telcos, MSPs and IT integrators who already own the
customer relationship: the Herkos report is their reason to call, the fix (a patch, a firewall, a
managed service) is what they sell, and Perseus is the monthly service on top. One partner contract
covers both products, and a partner can white-label the artifacts.

## How an assessment works

```mermaid
flowchart LR
    A["A company name<br/>(web app or Telegram)"] --> G["Zero-trust sign-in<br/>email + password + emailed code"]
    G --> E["Engine"]
    E --> F["Footprint<br/>RIPE, CAIDA, PeeringDB,<br/>CT logs, DNS"]
    E --> S["Shodan<br/>what is exposed"]
    F --> O["Scope guards<br/>ownership, not guesswork"]
    S --> O
    O --> M["Four AI models,<br/>four vendors, write the prose"]
    M --> X["A second model from another<br/>vendor audits for false positives"]
    X --> D["Decks + live report<br/>EN, DE, RU"]
    D --> Q["Clarify: it asks what it<br/>could not resolve, then rebuilds"]
```

The rules the engine never breaks are the reason the reports can be trusted:

- **Absence of evidence is never a finding.** A failed lookup reports "unknown", not a gap.
- **A match is not ownership.** A shared hoster, a public certificate authority or a common word
  never pulls somebody else's servers into a customer's report.
- **No invented identifiers.** A CVE that is not in the raw scan evidence is stripped before it
  reaches a slide, and the removal is logged.
- **CVE Radar, security notices, leak watch, alarm watch (RED ALERT):** `docs/CVE_RADAR.md`.
- **No scan, no login, no attack.** Public sources and the company's public website, under our own name.

## How Perseus works

```mermaid
flowchart LR
    V["Visitor or scanner"] --> P["Shared proxy<br/>(Caddy)"]
    P --> C["Perseus sidecar<br/>inside each app"]
    C -->|"clean"| APP["Herkos, jobhw.org,<br/>s4biz.io, ..."]
    C -->|"scanner / attack"| B["Time-boxed block<br/>(expires by itself)"]
    C --> H["Perseus hub<br/>daily cycle, weekly review,<br/>10-minute watch"]
    H --> Q["Four models, four vendors,<br/>propose and vote"]
    Q --> R["Plain code: a rule is ready only<br/>after watch-only time, a quorum<br/>and zero hits on clean traffic"]
    R --> Y["A person says yes<br/>in Telegram"]
    Y --> C
    C --> OBS["Grafana + Telegram alerts"]
```

Models propose, code checks, a person says yes in Telegram (`PERSEUS_AUTO=1` skips the question). Enforcement is HTTP-layer inside our own containers; the host
firewall is never touched. A rule that starts refusing real visitors demotes itself, and an
authenticated session is never blocked.

## What runs where

| | |
|---|---|
| Production | One droplet in Frankfurt (FRA1). Every site sits behind one shared Caddy proxy. |
| Staging twin | A second droplet of the same size and region. Every release is built, rebooted and checked there before production sees it. |
| Sites | `estate.py` is the one list of what is live, what is leaving and what is retired. |
| AI | Four models from four vendors through DigitalOcean's inference gateway. The chain is `enrich._FALLBACKS`; every call is metered and priced. |
| Observability | Loki and Grafana at `herkos.net/observe` (eight boards as code in `deploy/estate/`, fed by a collector every 5 minutes, every panel proved against real data by each ship), Telegram alerts, an off-box uptime workflow. |
| Team board | Kaneo at `tasks.herkos.net`, behind the same emailed-code sign-in ([docs/TASKS_KANEO.md](docs/TASKS_KANEO.md)). |
| Deep pass | After the first result (3 to 7 minutes) Herkos goes on for 30 to 60 minutes: web search, all certificates, more servers, a judge. Version 2 on the page, a link by email ([docs/DEEP_PASS.md](docs/DEEP_PASS.md)). |
| API, JSON, CSV, webhook | A key for the customer's own tools, made on the page History ([docs/API.md](docs/API.md)). |
| Sales campaign | Finds partner companies, proves their people, writes from our own mailboxes after a person approved it ([docs/SALES_CAMPAIGN.md](docs/SALES_CAMPAIGN.md)). |
| Red alerts | Reads 13 security sources every hour. For big incidents: a full report with public address and a LinkedIn text, one click by a person (`webapp/backend/app/redalerts.py`). |
| CVE Radar | The 30 flaws attackers use now, serious new ones in website parts, and every flaw the security press names in the last 14 days (`radar.py`, fed by `redalerts.cves`). |
| Mail reputation | Is a mail server or the domain of a company on a spam or abuse list? 15 lists, each tested first, with cause, way out, letters, a reader for refused mails and a daily watch (`mailrep.py`, facts in `mail_lists.py`, `dnsq.py`). Free key for Spamhaus: `python ship.py --spamhaus-key`. |
| Company numbers | C-BIQ counts with the company's own yearly report, its newest quarter and its group, in any currency (`outside.py`, figures of each trade in `trades.py`). Beside each run, from version 1 on. Off: `OUTSIDE=0`. |
| Digital footprint | One page for each run: look-alike names, blackmailers, press, open storage, mail, doors, flaws in use, and what we do not cover (`footprint.py`). |
| AI developers | They take cards from tasks.herkos.net, write the change and its test, and leave it on a branch for a person. `aidev/README.md`. Stop: repository variable `AGENTS=off`. |
| Backlog to board | Every open point of `SPRINTS.md` and `BACKLOG.md` is a card in project DEV, by itself (`deploy/tasks/backlog.py`, `app/devtasks.py`). Off: `SHIP_BACKLOG=0`. |
| Live log | Every job longer than some seconds shows a bar, its steps, the time left and every line, and gives the whole log as a file (`joblog.py`, `components/JobLog.jsx`). A new long job without it fails `tests/test_joblog.py`. |
| Inside the cloud | The company runs Prowler with its own login and gives us the result file, or we read our own DigitalOcean account (`inside.py`). |
| Our own house | Good practice and the 93 controls of ISO 27001, measured every day, with the next sprint: `/api/admin/assure` (`assure.py`, `deploy/estate/practices.py`). |
| CRM | warpdrive at `crm.herkos.net`, behind the same emailed-code sign-in ([docs/CRM_WARPDRIVE.md](docs/CRM_WARPDRIVE.md)). |

## Repository map

| Path | What it is |
|---|---|
| `hermes-skills/shodan-assessment/scripts/` | The engine: recon, ownership gates, classification, AI prose, decks, compliance. |
| `webapp/backend/app/` | FastAPI: sign-in, assessments, compliance, admin, the partner pipeline, the sales campaign (`campaign/`), Perseus client. |
| `webapp/frontend/` | The React site and app, in six interface languages (en, de, it, fr, es, pl). |
| `assess-bot/`, `cassandra-bot/` | The two Telegram bots: the assessor and the research assistant. |
| `perseus/` | The Perseus hub: rules, vetting, abuse handling, incidents, and `architect.py`, the security audit after each release and each morning (`python ship.py` runs it, `SHIP_AUDIT=0` skips it). |
| `deploy/` | Committed Caddy blocks, the proxy guard, backups, log shipping, the task board. |
| `tests/` | The suite that gates every release (run by `python ship.py --test` locally and in CI). |
| `docs/` | Runbooks and decisions. `docs/decisions/` is the history of every incident and why each rule exists. |
| `ship.py` | The one command that tests, commits, pushes, gates on staging, deploys, verifies and writes the release notes. |

## Working on it

```
python preview.py        see the site on your own machine, nothing deployed
python ship.py           pull request, gate, merge, then follow GitHub to production (the only road, for everybody)
python ship.py --test    the same tests CI runs, and nothing else
python ship.py --add-developer NAME   invite a developer; reviews are on from then (docs/CONTRIBUTING.md)
python ship.py --direct  emergency, GitHub is down: test and deploy from the owner's PC
python ship.py --fleet   every project: jobhw.org, s4biz.io, then herkos.net
python ship.py --storage             what fills both droplets, old versions out, HTML report (every ship ends with it too)
python ship.py --databases           an outage: check and repair the databases, then stop
python ship.py --new-inference-key   rotate the DigitalOcean inference key, then ship (works with --fleet)
```

Every `python ship.py` run keeps its whole console output in `release-logs/` (one file per run,
named `<date>_<time>_<commit>_<OK|FAILED|INTERRUPTED>.log`, plus `latest.log`), and the same file is
mailed to the alert mailbox and sent to Telegram (`shiplog.py` + `webapp/backend/app/ship_log.py`).
The folder is gitignored. `SHIP_LOG=0` turns it off; it never runs in CI.

Every release and every morning (`.github/workflows/cve-daily.yml`), `cvewatch.py` checks the whole
estate for CRITICAL / HIGH / MEDIUM CVEs: every pinned Python and npm package in every project repo
(OSV), every image of every running container on the droplet and the host's apt security updates
(trivy, on the box, read-only). It writes the update plan (the version that fixes each package and
how to install it) to `security-reports/latest.md` (gitignored) and mails + Telegrams it.
`SHIP_CVE=0` skips it in a ship.
Every running image gets a CycloneDX SBOM (kept on the droplet, re-scanned daily) and every project
repo one in `security-reports/sbom/`. `python cvewatch.py --who-has <package>` answers "where do we run
it, and is it vulnerable" from the last scan.
The same scan renders one interactive HTML page (scan2html v0.3.27, SHA-256 pinned) on the droplet,
which colt-web uploads to the "SBOM Herkos" Google Drive folder (`webapp/backend/app/drive_put.py`).
A Windows task installed by the ship, "Herkos SBOM report" (daily 08:15, catches up if the PC was off),
copies it to `~/Downloads/SBOM Herkos` (`SBOM_PC_DIR` overrides). Details:
`docs/decisions/2026-12-scan2html.md`.

When something breaks: [`docs/RCA_PLAYBOOK.md`](docs/RCA_PLAYBOOK.md). Every ship first checks the databases and the
disk, and no database image is swapped before its backup was restored and counted.

Every CRITICAL and HIGH with a fix in a running container is repaired by `critfix.py`, every morning on GitHub and after
every release. Nothing goes live that did not first work in a closed copy with restored data (`docs/decisions/2026-12-one-road.md`):
measured by trivy, newer image or derived patch or replacement, health-checked, rolled back on failure,
re-asserted hourly. The server itself comes first: old kernels, kernel headers and tools, leftover
directories, and the pinned Trivy binary. `docs/decisions/2026-12-critfix.md`.
An application whose own base image will not be fixed moves to another one (`REBASE` in the agent; today: Joplin).
Go services whose upstream image is still built with a vulnerable Go can be rebuilt from their release source
on GitHub (needs `.github/workflows/go-rebuild.yml`, versions in `deploy/critfix/agent.py` `REBUILDS`). To pull in
new OS fixes for the images we build, move the `OS_PATCH_LEVEL` date in their Dockerfiles.

MOM decks to tasks: every action item in every S4biz MOM deck (`~/Downloads/Tactiq`, the same files
as Drive "S4biz Team > MOM") becomes a task in the MOM project on tasks.herkos.net, assigned to the
administrator, once each (`momtasks.py` -> `app.mom_tasks`; no LLM). Runs after every ship and hourly
on the PC. Needs `KANEO_API_KEY` once: `docs/decisions/2026-12-mom-to-tasks.md`.

The architecture is three documents in `docs/architecture/`: the diagram (`herkos_architecture.svg`),
the white paper (`HERKOS_ARCHITECTURE.md`) and its Word copy (`HERKOS_ARCHITECTURE.docx`).
`docs/architecture/archgen.py` measures them from the code and every `python ship.py` refreshes them
before it commits; the narrative is reviewed weekly.


Every other script in the root is a building block that `ship.py` calls, or a read-only diagnostic
(`recover.py`, `fleet.py`, `cost_report.py`, `secaudit.py`, ...). New developers start with
[docs/DEVELOPER-ONBOARDING.md](docs/DEVELOPER-ONBOARDING.md); the full engineering reference
(the estate, the pipeline, every gate) is [docs/ENGINEERING.md](docs/ENGINEERING.md), and the
rules every change must respect are in [CLAUDE.md](CLAUDE.md).

**This repository is public.** Secrets live only in GitHub Actions secrets and on the servers;
`gitleaks` runs on every change, and no file containing people's personal data may be committed
(`tests/test_no_personal_data.py`).

## Contact

S4Biz Group · [herkos.net](https://herkos.net) · feranicus@s4biz.io

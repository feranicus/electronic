# 2026-12-22 - every CRITICAL in every running container, fixed in one ship

## Asked

"create a ship.py to take care of all the critical issues no next ... all critical issues must be
updated/fixed etc.... do not move anything from it to next what so ever". This explicit instruction
is the authority for touching stacks this repo used to leave alone (operating principle 4: VideoDead's
caddy/loki/grafana, joplin). It is recorded here because the principle in CLAUDE.md still reads
"never disturb"; for CRITICAL vulnerabilities the operator has overruled it.

## Measured (scan2html report of 22 Dec, 20 images; pipeline run #81)

| Where | CRITICAL | Cause |
|---|---|---|
| colt-web, cassandra (pipeline gate RED) | certifi 2026.6.17 | pip 26.2 VENDORS certifi 2026.6.17 (`pip/_vendor/vendor.txt`); the daily task's pip bump put it there |
| colt-web | node-undici, node-postcss (Debian, no fix) | `apt-get install nodejs npm` |
| cassandra | libxml2 CVE-2026-6653 | Debian marks it `<no-dsa>`; Ubuntu 24.04 fixed it (2.9.14+dfsg-1.3ubuntu3.8) |
| tasks-kaneo 2.49.0 | nginx, cross-spawn | upstream release |
| tasks/crm postgres:16-alpine | Go stdlib in gosu | upstream now ships gosu 1.20 in 16.16-alpine3.25 |
| joplin-db postgres:16 (Debian) | libxml2 (no fix in Debian) + perl/gnutls/gosu | |
| 4 x grafana/promtail:3.0.0 | Go stdlib, grpc, docker, Debian 11 | promtail is end of life |
| videodead loki 3.0.0, grafana, cadvisor, caddy | Go stdlib/grpc/openssl/brotli | old images |
| videodead-api | 32 CRITICAL | a retired product's API |
| ever-jobs | cross-spawn, handlebars, proxy-addr | npm |

## Built

1. **Images we build** (gated by the pipeline): pip is removed from colt-web and cassandra after it
   has installed the pinned manifests (nothing installs at runtime); colt-web takes the `node` binary
   and the lockfile's node_modules from `node:22-slim` instead of Debian's nodejs/npm; cassandra is
   on `ubuntu:24.04` (colttechbot's proven base). colt-promtail is Grafana Alloy v1.23.0 with the
   same job/labels/JSON stages (`obs/alloy-reuse.alloy`), same container name.
2. **Our pinned upstreams**: Kaneo 2.53.0 (backup first when the image changes: Kaneo migrates
   forward only), Postgres 16.16-alpine3.25 for tasks and crm (same major; restore images too).
3. **`critfix.py` + `deploy/critfix/agent.py`** for everything else, run by ship.py after the CVE
   watch: per container, trivy measures; a newer same-major image is pulled and scanned BEFORE any
   swap; a derived image patches exactly the OS and npm packages trivy named (same-major fixed
   version only); promtail becomes Alloy with Alloy's own `convert`; joplin's Debian Postgres moves
   to the same major on Alpine by `pg_dumpall` + restore into a NEW volume with every table's
   `count(*)` compared before the switch (old volume untouched, dump kept in /var/lib/critfix);
   videodead-api is retired. Swaps are compose override files, health-checked (and an HTTPS probe of
   the public sites when the shared caddy is swapped), rolled back to the exact previous image
   (re-tagged `critfix/rollback:*` before any pull). `critfix.timer` re-applies hourly whatever a
   stack's own deploy reverts. Anything still CRITICAL is printed per container, by CVE, and the
   ship line is loud.

## Limits stated plainly

A CRITICAL inside a Go binary cannot be patched in place: only a newer upstream image fixes it, and
critfix will say so by CVE if none exists. The agent never upgrades a major version of anything.

Tests: `tests/test_critfix.py` (21). Mutations caught: rollback to a moved tag, major-version npm
fix, pipeline images touched, override kept after a failed swap.

# 2026-12-22 (daily run) - what the first critfix run left, and the fix for each class

## Measured

First critfix run (ship 08:31-09:04 UTC, commit 7366131, reports of 08:47-08:50): the droplet went from
about 2,900 CRITICAL/HIGH findings to **1,088**. What was left, by cause:

| Left | Where | Cause |
|---|---|---|
| 266 x 2 | s4biz-promtail, polara-promtail | Alloy's converter refuses `-config.expand-env` |
| 65 x 2 | jhw-web, s4biz-web (colt-web has the same 65) | Debian 13 under python:3.12-slim, status "affected": no fixed package |
| 141 | grafana | the pull died on `no space left on device` |
| 30 x 2, 33 | crm-postgres, tasks-postgres, joplin-db | Go stdlib in gosu (CVE-2025-68121 CRITICAL + 29 HIGH) |
| 22 x 2, 25, part of 49 | crm-app, crm-ws, kaneo, ever-jobs | npm bundled in the node base image: tar 7 (fixed in 8), undici, promzard CVE-2026-127109 (no fix) |
| 27 | crm-worker | a good swap rolled back for ONE restart |
| 27 | ever-jobs (app) | nx, @graphql-tools/utils, deepmerge-ts, parse5 need majors; and two fixed versions of one package were written over each other, the last one listed winning |
| 4 / 6 / 9 / 12 / 16 | loki, node-exporter, caddy, prometheus, cadvisor | Go: stdlib CVE-2026-97044, -97048, -97049, -97050, -97053 (fixed in 1.26.12 / 1.27.5), x/net CVE-2026-97044 (0.64.0), klauspost/compress CVE-2026-116591, go-jose/v3 CVE-2026-116587 (no v3 fix) |
| 101, 2, 266 | cassandra, colttechbot, colt-promtail | fixed in git, never built (below) |

colt-web / jhw-web / s4biz-web, the same 20 CVEs each: CVE-2025-69720, CVE-2026-119373, -119374, -119379,
-119586, -12064, -137717, -144713, -146838, -154739, -154740, -16742, -54369, -76642, -78408, -78409, -78410,
-8458, -91094, -9538. colttechbot: CVE-2026-150246 (login, passwd). cassandra: 47, led by CVE-2026-6653
(CRITICAL, libxml2).

## The one that made a committed fix invisible

`ship.py::do_bots` skipped the bots when the ENGINE files matched. cassandra moved off Debian and
colt-promtail to Alloy in 7366131, the ship printed "already runs the current engine - skipping the
rebuild", and production kept the old images. The bots and the shipper now carry a label, `colt.inputs`,
a hash of everything they are built from (`deploy.bots_inputs_hash`); a different label rebuilds.

## Built

1. **colt-web on ubuntu:24.04** (jhw-web and s4biz-web too, in their repos), pip removed after use.
   `ARG OS_PATCH_LEVEL=<date>` keys the `apt-get upgrade` layer in all three images: a cached upgrade
   upgrades nothing, so moving that date is how the next OS fix arrives. The bots build with `--pull`.
2. **Go services rebuilt from their release source** (`go-rebuild.yml`, `deploy/critfix/rebuild.py`,
   table `agent.REBUILDS`): caddy 2.11.9, prometheus 3.17.0, node-exporter 1.13.1, cadvisor 0.61.1, loki
   3.6.24, with Go 1.27.5 and x/net 0.64.0. On a GitHub runner, never on the 4 GB droplet; the tag is
   checked against the pinned commit; a binary whose build info does not show the wanted versions is not
   published. The droplet checks the sha256, lays it over the upstream image, scans, and swaps only for
   fewer findings. For caddy the build first tries smallstep/certificates 0.31.0, which drops go-jose/v3.
3. **critfix**: bundled npm removed where neither the start command nor its scripts call it; gosu
   recognised (trivy leaves PkgPath empty for Go binaries, the file is in Target) and replaced by su-exec;
   the highest fixed version per directory; every candidate measured WITH its patch, and the next best
   tried when a swap fails; Alloy compared with what it replaces instead of having to be spotless; one or
   two restarts while starting allowed; unused images it pulled are removed after each container.
4. **Overrides**: a second swap is MERGED into the first. Before this, the next patch of joplin-db (33
   findings left, so due on the next ship) would have dropped the `volumes` entry and started it on the
   pre-migration volume, with the old data. An override also records the image it was made for: the
   hourly timer no longer puts an old patch back over a newer release, and the tasks/crm agents ignore an
   override made for another version, so a version bump in compose.yml takes effect.

Merged with the parallel change of the same morning (live progress, disk room, env expansion, gosu).

## The second run (ship 09:28, commit e5f7ee5) showed the same gaps: 1,066 left

- **joplin-db lost its migrated volume at 09:44 UTC**, as point 4 describes: its override kept only
  `image`. What it then served is the volume from before the 08:54 migration, so anything Joplin synced
  between 08:54 and 09:44 UTC is only in the volume `critfix_joplin_pg16_alpine` (inferred from the code
  and the log, not looked at on the droplet). critfix now recognises this state (`lost_volume`), dumps what
  the database serves NOW, restores it into a NEW volume, compares every table's row count and switches.
  No existing volume is written to or deleted, so those 50 minutes stay recoverable.
- gosu was not recognised (30 left on three databases), promtail stayed (Alloy itself had 3 HIGH by then),
  crm-worker was rolled back again, the bots were skipped again.
- The record of what a patched container first ran was overwritten. It is now read from the stack's own
  compose files, without our override.
- The droplet had 0.5 GB free. jobhw's build, the first of a rollout, now clears untagged layers and build
  cache when under 10 GB.

## Proved, and not proved

`python -m pytest tests/ -q` offline (SHIP_GATES_OFFLINE=1, no network): 2000 passed, 23 skipped. Loki
3.6.24 really compiled with Go 1.27.5 (x/net 0.64.0 in its build info). All three web manifests install on
Ubuntu 24.04's own Python 3.12. NOT run: any docker build, the other four Go builds, a scan of the new
images (no registry or Go proxy reachable from the sandbox), and `ship.py --test`. The ship's own gates,
staging and trivy are the first to see those.

## Known limits

`.github/workflows/go-rebuild.yml` was written and tested for shape but NOT placed in the repo by the daily
run: its connection may not write workflow files. Until the file is added, nothing builds the Go services,
critfix does not wait for them, and their findings stay (loki 4, node-exporter 6, caddy 9, prometheus 12,
cadvisor 16).
Grafana 13.4 is built with Go 1.27.4 and x/net 0.63.0, so CVE-2026-97044 and the stdlib CVEs above stay
until its next release (not rebuilt here: bundled plugin binaries and generated code).
joplin/server:latest cannot be scanned (trivy fails on one layer); the end of the error is now printed.

# 2026-12-23 (daily run) - the images were fixed and could not start; the scanner read a removed file

## Measured

Report of 22 Dec 23:53 UTC (21 scans), then the critfix run of that same ship (23:58 to 00:21 UTC, commit b31a7b8):
**326 CRITICAL/HIGH left in running containers** (3 CRITICAL, 323 HIGH), plus 7,867 rows for the server itself.

| Left after critfix | Where | Cause |
|---|---|---|
| 30 x 3 (CVE-2025-68121 CRITICAL + 29 HIGH) | crm-postgres, tasks-postgres, joplin-db | gosu WAS replaced on joplin-db; trivy still read it (below) |
| 22, 22, 27, 22 | crm-app, crm-ws, crm-worker, tasks-kaneo | patched images with 0 findings were built and rolled back: they did not come up |
| 85 | grafana | every one in 14 bundled data source plugins, none in the server (13.4.1 is built with Go 1.27.5) |
| 16, 12, 9, 6, 4 | cadvisor, prometheus, caddy, node-exporter, loki | Go 1.27.5 / x/net 0.64.0 rebuilds are not published: go-rebuild.yml is not in the repo |
| 8 | ever-jobs | the new image was never built: disk full (jobhw repo, same date) |
| 1 x 3 | alloy | x/net CVE-2026-97044 in v1.23.0, the newest release |

Server: ~640 kernel CVEs repeated over the headers, modules and tools of 6.8.0-151 and -155 and linux-libc-dev;
trivy 0.69.3 (CVE-2026-33186 and CVE-2026-37236 CRITICAL, CVE-2026-54448, -55092; 80+ rows);
/opt/videodead/frontend/node_modules (vite CVE-2026-140097 CRITICAL, esbuild's Go CVE-2025-68121 CRITICAL, postcss,
nanoid, browserslist, source-map-js); /opt/colt-stack/venv (soupsieve CVE-2026-126190, -126191, -49476, -49477);
tailscale 1.106.6 (Go 1.27.4, x/net 0.62.0).

## crm-postgres was down

The ship log at 23:49 UTC: `dependency failed to start: container crm-postgres exited (1)`. At about 08:50 UTC on 23 Dec
https://crm.herkos.net/api/health answered 500 from outside. The CRM was healthy at 09:36 UTC the day before, on the
same image. In between, the disk was full (ENOSPC in jobhw's build at 23:26). A full disk leaving an empty
postmaster.pid would fit an endless "exited (1)", but the container's log was not read: this is the likely cause,
not a proven one. The CRM rollbacks fit a missing database better than a bad image. Kaneo's cause is unknown.

## Built

1. **Databases first.** Before any swap critfix looks at every Postgres that is not running (or unhealthy) and prints
   its last log lines. One state is repaired: `lock file "postmaster.pid" is empty` (or bogus), and only a file
   without a process id, while the container is stopped. Anything else is printed and left. Applications of a
   project whose database is down are not swapped. Every failed swap now carries the container's last log lines.
2. **gosu leaves in a layer of its own.** Reproduced with trivy 0.69.3 and 0.77.0 on a hand-made image: a file
   replaced by a symlink inside one layer leaves no whiteout, so the binary below is still reported.
3. **Grafana loses the bundled plugins no data source uses.** The types come from grafana.db, read-only; an
   unreadable or empty answer removes nothing.
4. **The server itself** (`host_remedies`, first in every --fix): packages of kernels older than the running one,
   kernel headers, tools and linux-libc-dev, only when apt's own simulation removes nothing beyond compilers and
   -dev packages; linux-image-virtual is marked manual, so kernel updates keep coming; the running kernel and a newer
   one waiting for a reboot are never touched. COST: 6.8.0-151 was the fallback kernel in the boot menu; it goes.
   The two leftover directories go, unless a container mounts them.
5. **Trivy 0.69.3 -> 0.77.0** on the droplet, pinned by sha256, and it must complete a scan before it replaces the old
   one. The old pin was deliberate (0.69.4 was malicious, March 2026). Aqua's advisory names 0.69.2 and 0.69.3 as
   clean and says nothing about later releases; 0.77.0 is an immutable release and its download matched GitHub's
   digest. The workflows still pin 0.69.3.
6. **The tasks install** failed at 09:36 and 23:49 with "could not read the image list": critfix had patched both
   images, so nothing was left to pull and the empty list read as an error. It also skipped the backup.

## Cannot be fixed today

- The running kernel, 6.8.0-155: Ubuntu lists about 640 CRITICAL/HIGH as "affected", no fixed package.
- tailscale, grafana/alloy v1.23.0, the Grafana plugins in use, and what is left in trivy 0.77.0 (Go 1.27.4, x/net
  0.62.0, docker/docker): no upstream release with Go 1.27.5 and x/net 0.64.0 (tags and changelog read 23 Dec 2026).
- caddy, prometheus, node-exporter, cadvisor, loki: need go-rebuild.yml. The daily run's file tool refuses
  `.github/workflows` as protected, so the operator has to save that file himself.

## 23 Dec 2026 (operator) - the databases-first step could not see a stopped database

`containers()` lists `docker ps -q`, which is RUNNING containers only, so an exited crm-postgres never
reached `databases()`, the one function written to look at it (class 1). It now asks
`docker ps -aq` (`include_stopped=True`); every other caller still sees running containers only.
`python critfix.py --databases` is the outage path: every Postgres running or not, the last 40 lines of
any that is down, the one known repair (empty postmaster.pid), then the running containers of that
project restarted so they reconnect. Nothing is swapped. tests/test_critfix.py (mutation-checked).

## 23 Dec 2026 (operator) - "we use ship.py as main orchestrator!!! why did you create other py files"

He was right. Principle 7 was in CLAUDE.md throughout, and within two days he was handed
`perseus.py --rollout --new-inference-key` and `critfix.py --databases`, plus a new root script,
inference_key.py. Now: every ship checks the databases first; `--databases` stops there; `--fleet` ships
every project; `--new-inference-key` rotates the key. inference_key.py is gone, its code is in
set_secret.py. The old test that forbade ship.py to name --rollout was guarding against recursion; the
guard is now an environment mark a fleet child refuses on. tests/test_one_orchestrator.py freezes the
list of root scripts.

## 23 Dec 2026 - the CRM outage, and what it changed

The full report is `rca-reports/2026-12-22_crm-down.html` on the operator's PC (not public). Measured: the 500
comes from the CRM app; the sign-in gate answers correctly. crm-postgres was healthy at 09:36 UTC on 22 Dec and
"exited (1)" at 23:49. In between production ran out of disk at 18:06 (s4biz scan) and 23:26 (jobhw build), after
0.5 GB free that morning. Why Postgres would not start again is not proven until its log is read.

Correction: two entries above say a stopped database was invisible to `docker ps -q`. True for an exited one, but
crm-postgres was in that list at 23:58, so it was looping (restart: unless-stopped), not stopped. Crash loops are
now recognised by their restart count.

Changed: `backup_first()` (dump, restore in a throwaway without network, count) before any database swap; the
CRM's backup runs before its install; `disk_stop()` at 4 GB, and 3 GB in both sibling deploys; `autopsy()` before
any repair; hourly `watch()` with a Telegram alert on the change; crm.herkos.net/api/health in uptime.yml; a
failed nightly backup says so; ship.py can no longer end "everything is live" over a recorded failure.

## 23 Dec 2026, later - the cause is proven, and Tasks was down too

crm-postgres' own log, 22 Dec 21:17:44 UTC: `PANIC: could not write to file
"pg_logical/replorigin_checkpoint.tmp": No space left on device`; its recovery failed on the same error and it shut
down at 21:17:45. No start after that. So the entry above ("it was looping") is wrong, and the first reading
(stopped) was right. tasks-postgres' log stops at 21:15:10 in the middle of a checkpoint. The 12:02 run found both
and revived neither: `revive()` only knew an empty postmaster.pid. An exited database whose project still runs is
now copied as found and started; a stack stopped as a whole is left alone.

DigitalOcean showed the disk at 91% in a quiet hour. `make_room()` now also removes tagged images that no container
uses (older than 3 days, never a rollback tag, never forced) when less than 8 GB are free, and prints what is largest.

The Windows failure of that run was a test comparing backslash paths with the agent's Linux paths.

# 23 Dec 2026 - Grafana rebuilt (`deploy/estate/`)

Operator: "it has many old projects and it must be updated ... super accuracy". Measured in the committed JSON: ten
panels on the herkos board and the same ten on the jobhw boards had no site filter, so both showed one mixed number;
`| json | unwrap x` made a series out of every log line. Now: eight boards as code, a collector every 5 minutes, and
`agent.py --grafana` runs every query of every panel against the live Loki; a broken or blind panel fails the ship.
Old boards are exported to /var/backups/grafana and moved to "Archive - old projects"; nothing is deleted.
The JSON boards and import-dashboards.yml are gone. Checked here with Grafana's own LogQL grammar (139 queries); not
yet seen on the live server.

# 23 Dec 2026 - storage: every version was kept, and Grafana was counting history

Read live through the operator's own Grafana session.

**Disk.** node-exporter: 15.4 GB free on 16 Dec, 13.8 on the 18th, 6.0 on the 19th, 4.0 on the 20th, 2.3 on the
21st; zero touched on 21 Dec 18:37, 22 Dec 07:37, 13:07, 19:37 to 21:07 and 22:37 to 23:37 (half-hour minima, UTC).
Cause in the code: `pipeline.yml` pulls images tagged with the commit, and every cleanup we had was
`docker image prune -f`, which by Docker's manual keeps unused TAGGED images. How many GB that is has to come from
the server: `ship.py --storage` measures it. Policy in `deploy/estate/storage.py`: used, one previous version per
image, rollback tags; the rest goes at every ship and at 02:20. Volumes and folders of retired projects are only
reported. docuum was considered: it evicts by age of last use down to a size, and cannot keep "the previous version of
each app"; build cache is not its job either.

**Logs.** 22 Dec 23:00 UTC: colt-promtail became Alloy with an empty position store and re-sent all of events.log
stamped "now": 1,446.8 MB in that hour, 4.26 million lines in the day. herkos.net showed 223,918 requests by people in
24 h; its container output says 843 once the shield's duplicate line, our own health checks and the gate's
sub-requests are left out. Now `tail_from_end` and the event's own `ts`. Site boards read container output.
Assessment counts covering 22 Dec 22:00 to 23 Dec 01:00 UTC stay too high.

**s4biz.io** never wrote its events file: the directory belonged to root and `except: pass` hid it. No line with
job="s4biz" in Loki. Directory owner fixed in the image and on the box, the first failure is printed, and each site board
has a "Log lines received" panel that fails the ship when it is empty.

# 23 Dec 2026, evening - critfix broke the CRM's pages and called it healthy

parse5 8.0.1 was replaced by 8.1.1 (CVE-2026-133245) with `npm pack` + `tar` over the old directory. 8.1.1 depends on
entities ^9, the image has 8.0.0, so jsdom and every page that imports it threw. `/api/health` does not, so Docker, the
swap and the ship all said OK from 22 Dec 08:51:56 UTC until the operator opened the page on 23 Dec 16:14. crm-worker had
crashed on the same image at 08:52:59 with the cause in its log. Reproduced on warpdrive v2.31.1's own lock file.

Now: `npm install --install-strategy=nested`, so a package brings its dependencies inside itself; `PROVE` loads every
replaced package and its users before and after, in the build; `pages()` opens the front page before and after a swap;
`heal_pages()` (first phase of a ship, hourly, and at the end) puts the stack's own image back when that repairs the page
and bans ours; images made the old way are recognised by their layers and rebuilt from the original.

# 23 Dec 2026, evening - housekeeping

Measured in the 15:18 ship: 27.13 GB build cache on the test platform, 0.0 freed by `until=48h`. Now a size limit (5 GB,
`--keep-storage`, Docker's own option), and the line prints the size before and after. Docker's builder limit and log
rotation go into /etc/docker/daemon.json, merged, checked with `dockerd --validate`, never with a restart: the test
platform restarts in every ship, production gets the file only once it ran there. journald, logrotate, systemd-tmpfiles,
apt autoclean, snap retain and trivy's own `clean` do the rest. Images of programs that no longer run (chromium,
stratos-app) are junk after 14 days when they can be pulled again, "you decide" when built here.
Reports: one file per run (`history.jsonl` keeps the numbers), made again at the end of every ship and delivered.

# 2026-12-24 (daily run) - what no upstream release fixes yet

## Measured

Report of 23 Dec 16:54 UTC (22 scans), then the critfix run of that ship (17:00 UTC): CRM 28 -> 0 in all three services.
**75 HIGH left in containers, no CRITICAL**, plus colt-promtail 3 and the server.

| Left | Where | Findings |
|---|---|---|
| 16 | cadvisor | Go stdlib, x/net, x/crypto, x/text, grpc, klauspost/compress |
| 12, 9, 6, 4 | prometheus, caddy, node-exporter, loki | Go stdlib CVE-2026-97044, -97048, -97049, -97050, -97053; x/net CVE-2026-97044; caddy also go-jose/v3 CVE-2026-116587, compress CVE-2026-116591 |
| 12 | grafana | the same Go findings, all in the bundled loki and prometheus plugins |
| 1 x 3, 3 | alloy; colt-promtail | x/net CVE-2026-97044; login and passwd CVE-2026-150246 |
| 10 | ever-jobs | jobhw repo, same date |
| 2 | tasks-kaneo | domutils 3.2.2, CVE-2026-145164, -145165 |
| 1 | jhw-web | pypdf CVE-2026-150312, fixed in jobhw 274fbe3, not deployed yet |
| 18 | server | tailscale, tailscaled, trivy: Go 1.27.4 and x/net 0.62.0 |
| 43 CRITICAL, 595 HIGH | server | kernel 6.8.0-155 |

## Built

1. **The five Go rebuilds are published** (go-rebuild.yml ran at 08:43 UTC on 3fffec7). Downloaded and read: checksums match,
   Go 1.27.5, x/net 0.64.0 or newer, and caddy no longer contains go-jose/v3 at all.
2. **cadvisor would not have used its own.** Its recorded origin was a `critfix/` name, which matches no rebuild.
   `upstream_of()` reads the upstream from the name when nothing else knows it.
3. **Five more rebuilds**: Grafana Alloy v1.23.0, the Grafana plugins loki 13.2.6 and prometheus 13.3.2, tailscale 1.106.8,
   trivy 0.77.0. The keys of the first five did not change, so nothing is built twice.
4. **Grafana's plugins** (`overlay_plugins`). Grafana refuses a plugin whose files differ from its signed manifest. So the
   manifest goes and exactly those plugins are allowed without a signature. COST: Grafana no longer checks their signature; our
   sha256 does, once, at download. The rehearsal now reads "Plugin validation failed" in the log: every page answers without
   the plugin, so the pages alone would have passed it. Another plugin version than the rebuilt one is left alone.
5. **colt-promtail** is patched by critfix now. It is in colt-stack, but nobody builds that image, so nobody fixed it.
6. **tailscale and trivy on the server** (`host_go`): must run before they replace anything; tailscaled's state must be the
   same after the restart, otherwise the old files go back. A newer upstream release is never replaced.
7. **domutils 3 -> 4 for Kaneo.** The agent never takes a major by itself. This one was tried: version 4 dropped seven names,
   and 443 of 463 cheerio operations threw. With two added lines all 463 results are the same bytes as with version 3. With
   the pair Kaneo uses (htmlparser2 8, css-select 5) two things differ: entities are written `&#252;` instead of `&#xfc;`,
   and innerText() returns text where version 3 returned nothing. `MAJORS` holds the version and the lines together.

## The kernel

The scanner says "no fix" for all of it. Ubuntu's own pages, read one by one for the 43 CRITICAL: **29 are fixed in or assigned
to 6.8.0-163.163 or older**, and that kernel has begun to appear as "Fixed" since 23 Dec. patchwatch installs it and reboots on its
own schedule (next: 25 Dec 04:17 UTC), after its backup. Nothing was added for that.
**14 have no fixed Ubuntu kernel**: CVE-2026-139103, -139565, -143099, -143136, -143137, -143201, -143205, -143234, -143253, -143290,
-143346, -143490, -145924, -146177. For the two looked at (-143290, -146177) the 7.0 HWE kernel is listed vulnerable as well.
Some of those pages were copies up to two weeks old. The 595 HIGH were not read one by one.

## Not proven here

No docker, no Go module proxy and no server was reachable: the five new builds have not been compiled, and no new image was
started. A build that fails publishes nothing, and critfix then leaves what runs today. The Alloy build is the least certain
one (large, and without cgo: no journal reader, no web page). If it is not finished when critfix runs, the next daily run takes it.

# 25 Dec 2026 - a security fix found a service that could not be started again

cve-daily, run 51786199667, 12:43 UTC on production. joplin-server published on 172.29.172.1, the address of the Amnezia VPN's
network, which `stackretire.py amnezia` removed on 20 Dec. critfix recreated the container for 1,228 findings. Docker said "cannot
assign requested address" for the new image and for the old one, so the way back failed too. The rehearsal had passed: it starts
the image without its ports, and Joplin exposes none, so "stays up" was all it could say. After it `heal_pages()` printed "every
service on this server answers", because it only looked at running containers. Grafana's collector had it right (up=0).

Changed: `lost_address()` stops a swap before the running container is touched; `heal_stopped()` starts what should run and
reports what does not come up, hourly by Telegram through `watch()`; `web_ports()` finds the port in APP_PORT, so Joplin's page is
rehearsed and checked; the lab sets MAX_TIME_DRIFT=0, Joplin asks a time server at the start and the lab has no way out;
`stackretire` refuses while another container publishes on an address of the stack.

Joplin itself: `ship.py --joplin`, `deploy/joplin/`, guide in `docs/JOPLIN.md`. The operator wants to move from Evernote. 127.0.0.1 plus
`tailscale serve`, not the server's Tailscale address: at boot Docker starts before Tailscale has one, and it would be the same
fault again. The server was in an older Tailscale network; it gets a second profile, the old one stays known.

Not proven here: no server, Docker or Tailscale was reachable. The first `--joplin` run is the operator's.
How many findings Joplin 3.8.1 has is measured by the ship after it; today's `latest` had 351, patched 216.

# 26 Dec 2026 (daily run) - Joplin moves to Ubuntu 24.04, because its own base will not be fixed

## Measured

Report of 25 Dec 17:44 UTC (21 images and the server), then the repair of the same ship (17:46 to 17:52 UTC, commit e18f8fe). The report
is made BEFORE the repair, so it shows more than what runs: 351 in joplin-server and 3 in colt-promtail.

| After that repair | CRITICAL | HIGH | Cause |
|---|---|---|---|
| joplin-server 3.8.1, the newest release | 4 | 212 | below |
| every other container | 0 | 0 | colt-promtail 3 -> 0 (CVE-2026-150246 login and passwd, CVE-2026-97044 x/net) |
| committed code, three repos | 0 | 0 | 5 npm lockfiles, every Python pin, read again today |
| the server's kernel 6.8.0-163 | 18 | 351 | no fixed kernel, see the end |

Joplin's four CRITICAL: CVE-2023-45853 (zlib1g, Debian says "will not fix") and CVE-2026-59873 (tar, three copies). The HIGH ones:
- **tar 6 and 7**, seven copies: CVE-2026-140118, -140119, -140229, -140230, -140231, -140234, -140235, -140236, -140238, -140239 and others.
  Fixed in tar 8 only.
- **nodemailer 6.10.1**: CVE-2025-14874, CVE-2026-82659, CVE-2026-82662, GHSA-2x7j-588g-ccc2, GHSA-v53p-9fqp-m79j. Fixed in 10.0.6.
- **markdown-it 13** CVE-2026-111759, **linkify-it 4** CVE-2026-48801 and -59887, **html-minifier** CVE-2022-37620 (no fix at all) and
  CVE-2026-140010, **image-size** CVE-2025-71330.
- **@xmldom/xmldom 0.8.13** CVE-2026-83605, -83607, -83608, -83613 to -83616, -83619: our own mistake, see 2.
- **pm2**: basic-ftp CVE-2026-102990, js-yaml CVE-2026-59869 and -84375. **npm**: tar, undici, promzard CVE-2026-127109 (no fix).
- **Debian 12**, no fixed package: CVE-2026-91094 dpkg, -41992 gzip, -54369 libacl1, -146838 libc, -16742 systemd, -9538 perl,
  CVE-2025-69720 ncurses.

## Built

1. **`REBASE`**: Joplin's own files, users, environment and start command on ubuntu:24.04, the base our three websites use with 0
   CRITICAL and 0 HIGH. What the running server never loads stays behind: npm, pm2, sqlite3's compile tools, pacote, html-minifier (only the
   desktop's web clipper) and image-size (only the desktop's HTML export). `start-prod` runs `node dist/index.js` directly; that
   file passes signals and the exit code on, and Docker restarts the container (`restart: unless-stopped`) as pm2 did.
2. **Below 1.0 the minor is the major.** `pick_fixed` gave xmldom 0.8.13 the release 0.9.11; samlify refused it and 8 findings stayed. Now 0.8.15.
3. **The candidate is the full tag.** `joplin/server:3.8` does not exist on Docker Hub ("manifest unknown" in the ship of 25 Dec).
4. New majors for Joplin only: nodemailer 10.6.7, markdown-it 14.3.4, linkify-it 5.0.4, tar 8.1.9.

## Tried against the real application

Joplin's source at tag server-v3.8.1 was built the way its Dockerfile does it (Node 24.22.1), and the package versions matched the
image's findings. The recipe's own lines ran on that tree: all 52 replacements went in, all 116 packages that loaded before still load.
Old and new then ran on empty PostgreSQL 16 databases:
- 10 public pages, sign-in, saving and reading a note, a 300 KB attachment, the change list, a published note, a new user, 12
  signed-in pages: same answers. The published note is the same file, byte for byte. SIGTERM ends both the same way.
- The mail for a new user, received by a test mail server: same but for its random parts.
- 655 of Joplin's own Markdown files, each rendered twice: 1,298 of 1,310 identical; 12 differ only in invisible spaces.
- npm's advisory list for the whole tree: 8 CRITICAL and 277 HIGH before, 0 and 0 after.

NOT done here: no docker image was built and trivy did not run (no registry is reachable). SAML sign-in was only loaded, not used;
this server does not use it. On the server the usual order holds: build, scan, rehearsal on a copy of the notes, page by page against
today's image, only then the swap. If any step fails, what runs today stays.

## The kernel

Ubuntu's archive on 26 Dec: 6.8.0-163 is the newest 6.8 kernel, 7.0.0-56 the newest 7.0 one, nothing newer in "proposed". Ubuntu's page of
each of the 18 CRITICAL says "Vulnerable" for 6.8, with no fixed version. For 12 of them a fix is being prepared in 7.0.0-60, not
published. For the other six (CVE-2026-143290, -143346, -146271, -146371, -157425, -157469) not even that. The 351 HIGH were not read one by one.
Tests: `tests/test_critfix_rebase.py`, `tests/test_critfix.py`, `tests/test_joplin.py`.

# 30 Dec 2026 (evening) - "I do not see that the amount of high and critical is getting any lower"

## Measured: report herkos_sbom_2026-12-30_191136, 22 images and the server

| Where | CRITICAL | HIGH | Why |
|---|---|---|---|
| colt-promtail, grafana/alloy:v1.23.0 | 0 | 3 | CVE-2026-150246 (login, passwd), CVE-2026-97044 (golang.org/x/net). Repaired seven minutes later, every time |
| the other 21 images | 0 | 0 | |
| server, kernel 6.8.0-163 | 18 | 383 | no released fix: Ubuntu's archive had 6.8.0-166 only in noble-proposed at 16:47 UTC |

404 findings, 401 of them one package. Three faults of our own made it look worse, or were not the operator's method:

1. **Every release put the unpatched collector back.** The compose file names the upstream image, `up -d` recreated it, critfix
   patched it again at the end. patchwatch's own `compose up` did the same. Now `deploy.start_ghcr()` starts it with critfix's override
   when that patch was made for exactly the image this release names (`KEEP_PATCH`); if anything does not fit, all is as before.
   A container that is not recreated keeps reading its old config file (the mount follows the inode), so the two are compared.
2. **The report was made before the repair.** `ship.run_critfix()` makes it again when a container was changed.
3. **Ubuntu's updates went to production first.** patchwatch ran `full-upgrade` on production every third day; the test platform had
   kernel -155 while production had -163, so its restart test proved a kernel nobody runs. Now:
   - `stagegate.update_os()` installs all pending updates on the test platform before the checks and the restart of every release;
   - after a GO `prove_os()` writes the kernel that ran and every package version to production, `/opt/patchwatch/twin.json`;
   - patchwatch installs those versions only. Anything else waits and is named in its message. No proof: no install, no snapshot;
   - `ship.py --remediate` (05:40 UTC) does the same without a release (`stagegate.os_only()`), so a fix waits for a day, not a ship.
   caddyguard compares patchwatch.py by content now. It looked for one word, so an installed copy was never refreshed.

COST: a security update reaches production up to three days after the test. A package that only production has (the test platform
may run another Docker package) waits until a person decides; the message names it every time.

What did not change: critfix still rehearses patched container images in a closed copy ON production, not on the test platform, because
the rehearsal needs the restored customer data and that does not leave production (docs/decisions/2026-12-one-road.md).

## What others report about these updates

- Grafana Alloy 1.23.0: a crash in `loki.source.journal` is reported (grafana/alloy#8046, named in a third party's notes; not read at the
  source). Our config reads one file and no journal. The breaking changes of the release are in the OpenTelemetry parts, not used here.
- Kernel 6.8.0-163 and -166: a search found no report of a fault on a virtual server like ours. That is a search, not a proof;
  the proof is the restart on the test platform.

## Not proven here

No server, Docker or GitHub was reachable. apt, docker and ssh were stand-ins (`tests/test_twin_first.py`, 13 of 13 deliberate breaks caught).
The first real run is the operator's next `python ship.py`: the test platform moves to kernel -163 there.

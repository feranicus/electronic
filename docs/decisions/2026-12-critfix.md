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

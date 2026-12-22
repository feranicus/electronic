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

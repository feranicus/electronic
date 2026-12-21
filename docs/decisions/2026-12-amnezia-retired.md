# Amnezia VPN retired from production; VideoDead is NOT gone (20 Dec 2026)

**Ask.** "Please remove Amnezia VPN from our server and I think we had removed already the video
dead project as well from our server no?"

**Amnezia.** The operator reversed his own principle 4 for Amnezia only (CLAUDE.md now reads
"Never disturb VideoDead / joplin (Amnezia: retired)"). Measured on the 20 Dec 11:23 ship: one
container, `amnezia-awg2`, image `amnezia-awg2`, UDP 44610 published on 0.0.0.0 and [::].

`stackretire.py amnezia` (run by `python ship.py --retire-stack amnezia`, after a VERIFIED ship):
measure -> back up (the config inside the container via `docker cp`, every bind mount, /opt/amnezia,
the inspect JSON) to `/opt/retired/amnezia-<stamp>.tgz`, chmod 600, listed back with `tar -tzf`,
removal REFUSED if it cannot be read -> stop/rm the container, rm its own networks (name starts with
`amnezia` and nothing attached), rm its image, rm /opt/amnezia -> verify nothing named amnezia is
left, the port no longer listens, no other container stopped, and the public sites answer.
The archive holds VPN private keys, so it stays on the box and is never uploaded or printed.
Firewall: never touched; any ufw/iptables line still naming 44610 is printed for the DO console.
`RETIRABLE` is the decision list; NEVER (videodead, joplin, caddy, loki, grafana, colt, jhw, s4biz,
crm, tasks) cannot be retired by this tool. Tests: `tests/test_stackretire.py` against a simulated
docker (backup-before-remove order, foreign networks kept even when empty, unreadable backup
removes nothing, firewall read-only, idempotent second run).

**VideoDead: still running, and it carries the estate.** The 11:23 inventory lists 12 VideoDead
containers. Three are not VideoDead's any more in practice:
- `videodead-caddy-1` owns :80/:443 for EVERY site (herkos.net, jobhw.org, s4biz.io, crm, tasks).
- `videodead-loki-1` is the one Loki every promtail ships into.
- `videodead-grafana-1` is https://herkos.net/observe/.
Removing the VideoDead compose project as it stands is a total outage. The app half (api, worker,
browser/chromium, cookie-exporter, redis, prometheus, cadvisor, node-exporter, its promtail) can
go, but only after caddy, loki and grafana are moved into an estate-owned stack. That is its own
planned change; it was not started here.

## 16:23 ship failed before retiring anything, and the cause was mine

`python ship.py --retire-stack amnezia` stopped at "[X] colt-web STILL runs stale code" (log
`2026-12-20_162305_433a3e7_FAILED.log`). Nothing was retired: the retirement only runs behind a
verified ship. Cause: the in-container hash dump was parsed by three copies of
`if len(parts) == 2 and "/" in parts[0]`, so the root-level package.json / package-lock.json /
requirements.txt I had added to ENGINE_FILES that morning were dropped and read as MISSING on a
container that was current (class 36: the consumer had a shape I did not read; class 32: three
copies). Now ONE parser, `ship._engine_line()`, accepts a line when its path is one we asked for;
`test_every_engine_file_survives_the_hash_parser` derives the check from ENGINE_FILES.

## VideoDead: the app half, gated per container (operator: "be very careful")

`RETIRABLE["videodead-app"]` names five containers: api, worker, browser, cookie-exporter, redis.
caddy, loki and grafana are `KEEP_MUST_RUN` and can never be candidates; prometheus, cadvisor,
node-exporter and VideoDead's promtail feed /observe and are not listed. Each candidate must PASS,
measured on the box (`deploy/stackretire/partial.py`): no kept container declares a compose
depends_on on it (iterated to a fixed point, so a kept api keeps redis); none of its host names
appears in a kept container's env/command or as an UPSTREAM (`name:port`) in the live Caddyfile
read through the proxy's own bind mount ("/api/" is a path, not the api service); no kept container
is connected IN to one of its listening ports right now (a Prometheus scrape is noted, not
blocking; a connection check that cannot run KEEPS the container). Only `docker stop` + `docker rm`
(no -v, no rmi, no network rm, no compose down): volumes, images and the compose file stay, and
each container's inspect JSON is saved chmod 600 under /opt/retired/. Verify: nothing else
stopped, caddy/loki/grafana running, every public site answering.
Known risk left: legacy `deploy_jobhuntwow_caddy.py` runs `docker compose up -d caddy` without
`--no-deps`; if VideoDead's caddy declares depends_on on an app service, that legacy script would
recreate it. The gate above would have KEPT that service in the first place.

**Gate 4, ACTIVITY (operator: "check first if they are idle or in use").** Before deciding, each
candidate is MEASURED read-only: uptime, restarts, CPU / memory / network now (`docker stats`), log
lines in the last 24h and 7 days and the last log line (`docker logs`), and live inbound
connections. Only IDLE (no connection, nothing logged in 7 days) or QUIET (nothing in 24h) can be
removed; ACTIVE? / IN USE / UNKNOWN keep the container, and the gate runs BEFORE the dependency
fixed point, so a busy worker also keeps the redis it depends on. A connection from an address that
is no container (the host via a published port, or the internet) now means IN USE as well.
`python stackretire.py videodead-app` prints all of it and changes nothing.

**First real read (20 Dec 17:00 UTC, `python stackretire.py videodead-app`), and three fixes it caused.**
Measured: api logged NOTHING since its start on 10 Dec (uvicorn writes an access line per request, so
no request in 10 days); worker writes a health line every 20 min (`queued=0 ongoing=0`, counters
cumulative) and restarted 3 times, last 19 Dec 06:00; cookie-exporter rewrites YouTube cookies
every 5 min (288 lines/day) and shares the browser's network namespace (identical net counters);
the browser logged one clipboard warning; redis is connected to only by api and worker.
1. "IN USE" counted the group talking to itself (redis <- api/worker). Now only a peer OUTSIDE the
   candidate group is use, and gate 4 blocks on IN USE / UNKNOWN only; log lines from the group's
   own timers are shown, not treated as use, because they would run forever.
2. "herkos.net 404, s4biz.io 404" was the bot gate answering curl's user agent. Both remote
   scripts now probe with `check_bot_gate.BROWSER` (one home), passed shell-quoted.
3. "ever-jobs names it in its env/command (api)" did not say WHERE. It now prints the env
   variable NAME (never its value: those are API keys) or "command", so the one external tie can
   be judged.

**Second read (17:05 UTC).** The one external tie was `ever-jobs SWAGGER_PATH=api`: ever-jobs'
own Swagger docs PATH (and ENABLE_SWAGGER=false), not a host. A bare `VAR=name` now counts as a
host only when the variable says it holds one (HOST/ADDR/SERVER/UPSTREAM/BACKEND/TARGET/ENDPOINT/
BROKER/REDIS/_URL/URI); `name:port`, `//name` and `@name` count anywhere. With that, the measured
plan is all five app containers REMOVE; redis was only kept because api stayed.

## jev.best, 21 Dec 2026 ("retire all jev.best")

Its vhosts have been off the proxy since 19 Nov (`estate.RETIRED`, applied by caddyguard every
ship) and perseus stopped rolling it out on 6 Dec, but the `jev-api` container kept running and the
18:09 CVE watch found 2 CRITICALs in it (perl-base, certifi). `RETIRABLE["jev"]` = `["jev-api"]`
through the same measured gates as VideoDead's app; the report now also prints each container's
compose working directory so the source left on the box can be found. Image and source stay.

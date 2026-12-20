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

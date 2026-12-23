#!/usr/bin/env python3
"""import_dashboard.py - the estate's Grafana. A BUILDING BLOCK: `python ship.py` runs it.

One ssh session installs deploy/estate/ on production and then:
  1. measures the estate every 5 minutes (estate.timer) and sends the numbers to the shared Loki
  2. installs the eight dashboards of deploy/estate/boards.py in the folder "Herkos estate"
  3. exports every other dashboard and moves it to the folder "Archive - old projects" (nothing is deleted)
  4. runs EVERY query of every panel against the real data and fails when one is broken or blind

It needs no Grafana token: it runs beside Grafana and uses the admin login that container already holds.
The sites come from estate.py, the one home of what is live.
"""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REMOTE = "/opt/estate"
SERVICE = """[Unit]
Description=estate: measure droplet, containers, sites and backups for Grafana
After=docker.service
[Service]
Type=oneshot
Nice=10
ExecStart=/usr/bin/python3 /opt/estate/agent.py --collect
TimeoutStartSec=1200
"""
TIMER = """[Unit]
Description=estate every 5 minutes
[Timer]
OnCalendar=*:0/5
Persistent=false
[Install]
WantedBy=timers.target
"""


def config():
    import estate
    rows = [{"name": n, "url": u, "ok": list(ok)} for n, (u, ok) in list(estate.LIVE.items()) + list(estate.LIVE_PATHS.items())]
    # The gate answers for both stacks even when they are dead. Only the CRM has a health page behind it;
    # Tasks is judged by its containers.
    rows += [{"name": "crm.herkos.net", "url": "https://crm.herkos.net/api/health", "ok": ["200"]},
             {"name": "tasks.herkos.net sign-in", "url": "https://tasks.herkos.net/", "ok": ["200", "302", "303"]}]
    return {"sites": rows}


def script():
    files = {REMOTE + "/config.json": json.dumps(config()).encode(),
             "/etc/systemd/system/estate.service": SERVICE.encode(), "/etc/systemd/system/estate.timer": TIMER.encode()}
    for f in ("agent.py", "boards.py"):
        with open(os.path.join(HERE, "deploy", "estate", f), "rb") as fh:
            files[REMOTE + "/" + f] = fh.read()
    lines = ["set -u", "umask 077", "mkdir -p " + REMOTE]
    for path, data in files.items():
        lines.append("echo '%s' | base64 -d > %s.new && mv %s.new %s" % (base64.b64encode(data).decode(), path, path, path))
    lines += ["systemctl daemon-reload && systemctl enable --now estate.timer >/dev/null 2>&1 || echo '[X] estate.timer not armed'",
              "rm -f %s/hourly.stamp" % REMOTE,
              "python3 %s/agent.py --collect || echo '[X] the first measurement did not reach Loki'" % REMOTE,
              "sleep 5",
              "python3 %s/agent.py --grafana; RC=$?" % REMOTE,
              "echo \"#### ESTATE rc=$RC\"", "exit $RC"]
    return "\n".join(lines) + "\n"


def main():
    from recover import ssh_script
    print("  GRAFANA - herkos.net/observe: one folder, every panel proved against real data")
    out, err, rc = ssh_script(script(), timeout=1800)
    for ln in (out or "").splitlines():
        if not ln.startswith("####"):
            print("  " + ln)
    if "#### ESTATE rc=" not in (out or ""):
        print("  [X] Grafana step did not finish (rc %s): %s" % (rc, (err or "").strip()[-300:]))
        return 1
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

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
import subprocess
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


def code_half(now=None):
    """What the code says we have, for the CMDB (deploy/estate/cmdb.py, webapp/backend/app/cmdb.py)."""
    import ast
    sys.path.insert(0, os.path.join(HERE, "deploy", "estate"))
    import cmdb
    with open(os.path.join(HERE, "hermes-skills", "shodan-assessment", "scripts", "enrich.py"), encoding="utf-8") as fh:
        models = next((ast.literal_eval(n.value) for n in ast.parse(fh.read()).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_FALLBACKS"), [])
    c = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True, text=True).stdout.strip()
    return cmdb.code_facts(HERE, models=models, sites=config()["sites"], commit=c, now=now)


# THE LAST LINE OF DEFENCE (1 Jan 2027). Memory and swap were empty, and Linux did not end anything: it moved pages to and from
# the disk for 30 minutes and no site answered. earlyoom (a small Ubuntu package) acts in that second: under 5 % of free memory AND
# under 10 % of free swap it ends the ONE biggest program, docker starts it again. Never the proxy, a database, docker or ssh.
AVOID = "^(caddy|postgres|redis-server|dockerd|containerd.*|sshd|systemd.*|tailscaled|fail2ban-server|earlyoom)$"
GUARD = r"""
echo "== memory guard"
GRC=0
if ! command -v earlyoom >/dev/null 2>&1; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq earlyoom >/dev/null 2>&1 \
    || { apt-get update -qq >/dev/null 2>&1; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq earlyoom >/dev/null 2>&1; }
fi
if command -v earlyoom >/dev/null 2>&1; then
  printf 'EARLYOOM_ARGS="-m 5,3 -s 10,5 -r 3600 --avoid %s"\n' "'@AVOID@'" > /etc/default/earlyoom
  systemctl enable earlyoom >/dev/null 2>&1; systemctl restart earlyoom; sleep 2
  if systemctl is-active --quiet earlyoom; then echo "memory guard: on"; else echo "[X] memory guard: earlyoom does not run"; GRC=1; fi
else
  echo "[X] memory guard: earlyoom could not be installed"; GRC=1
fi
SW=$(awk '/SwapTotal/{print int($2/1024)}' /proc/meminfo); FREE=$(df -Pm / | awk 'NR==2{print $4}')
if [ "$SW" -lt 3500 ] && [ "$FREE" -gt 12000 ] && [ ! -e /swapfile-guard ]; then
  if fallocate -l 2G /swapfile-guard && chmod 600 /swapfile-guard && mkswap /swapfile-guard >/dev/null && swapon /swapfile-guard; then
    grep -q '^/swapfile-guard ' /etc/fstab || echo '/swapfile-guard none swap sw 0 0' >> /etc/fstab
  else
    swapoff /swapfile-guard 2>/dev/null; rm -f /swapfile-guard; echo "[X] no more swap could be added"; GRC=1
  fi
fi
echo "memory: $(free -m | awk '/Mem:/{print $7" MB free of "$2} /Swap:/{print "MB, swap "$4" MB free of "$2" MB"}' | tr '\n' ' ')"
"""


def script():
    files = {REMOTE + "/config.json": json.dumps(config()).encode(),
             "/etc/systemd/system/estate.service": SERVICE.encode(), "/etc/systemd/system/estate.timer": TIMER.encode()}
    try:
        files[REMOTE + "/code.json"] = json.dumps(code_half()).encode()
    except Exception as e:                                   # the list keeps yesterday's half and says how old it is
        print("  [!] CMDB: the facts of the code could not be read (%s: %s)" % (type(e).__name__, str(e)[:100]))
    for f in ("agent.py", "boards.py", "cmdb.py"):
        with open(os.path.join(HERE, "deploy", "estate", f), "rb") as fh:
            files[REMOTE + "/" + f] = fh.read()
    lines = ["set -u", "umask 077", "mkdir -p " + REMOTE]
    for path, data in files.items():
        lines.append("echo '%s' | base64 -d > %s.new && mv %s.new %s" % (base64.b64encode(data).decode(), path, path, path))
    lines += ["systemctl daemon-reload && systemctl enable --now estate.timer >/dev/null 2>&1 || echo '[X] estate.timer not armed'",
              "rm -f %s/hourly.stamp" % REMOTE,
              "python3 %s/agent.py --collect || echo '[X] the first measurement did not reach Loki'" % REMOTE,
              GUARD.replace("@AVOID@", AVOID).strip(),
              "sleep 5",
              "python3 %s/agent.py --grafana; RC=$?" % REMOTE, "[ $GRC -eq 0 ] || RC=1",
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

#!/usr/bin/env python3
"""tasks.py - Kaneo, the team task board, at https://tasks.herkos.net. A BUILDING BLOCK.

ship.py calls it after the web deploy; the operator never runs it (CLAUDE.md principle 7). It is
idempotent: an installed, healthy board costs one ssh session and changes nothing.

ONE SSH SESSION does all of it (class 43):
    install   compose project `-p tasks` (Kaneo 2.53.0 + Postgres 16), /opt/tasks/.env converged
              on the droplet (secrets generated THERE, never in git, never replaced), health
    route     the Caddy fragment `tasks:kaneo` through `caddyguard write` - validated, rolled back
              on failure - and only when colt-web's gate REFUSES an anonymous request (fail closed)
    backup    pg_dump, read back, uploaded to Spaces beside the other databases
    restore   the newest dump restored into a throwaway Postgres with no network, rows counted
    sync      the Admin -> Kaneo roster (colt-web) applied to Kaneo's roles, and Kaneo's users and
              activity handed back to colt-web for that tab; tasks-sync.timer repeats it every 5 min
    timer     tasks-backup.timer: the same backup + restore proof every night

SIGN-IN IS herkos.net's (17 Dec 2026): an @s4biz.io address, the access password and a 6-digit code
mailed to that address. colt-web's gate (webapp/backend/app/taskgate.py) stands in front of every
request; Kaneo signs people in through colt-web's OIDC endpoints, so one code is the whole sign-in.
No Google client, nothing to configure in a console except the DNS record below.

THE ONE CONSOLE JOB: Squarespace, A record `tasks` -> 64.225.108.200. It is NOT a precondition any
more: the board is gated, so publishing the route before DNS exists is safe, and the page simply
starts answering when the record does. The outside check reports DNS as pending, not as a failure.
Exit codes: 0 ok, 1 failed, 3 installed and gated but not reachable from outside yet (DNS).
"""
import base64
import os
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

HOST = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER = os.environ.get("DROPLET_USER", "root")
NAME = "tasks.herkos.net"
URL = "https://%s" % NAME
OK, FAILED, WAITING = 0, 1, 3

SERVICE = """[Unit]
Description=Kaneo (tasks) database backup and restore proof
After=docker.service

[Service]
Type=oneshot
ExecStart=/bin/sh -c '/usr/bin/python3 /opt/tasks/agent.py backup && /usr/bin/python3 /opt/tasks/agent.py verify-restore'
"""

TIMER = """[Unit]
Description=Kaneo (tasks) database backup, daily

[Timer]
OnCalendar=*-*-* 03:37:00
Persistent=true

[Install]
WantedBy=timers.target
"""


SYNC_SERVICE = """[Unit]
Description=Kaneo (tasks) roster -> roles, activity -> herkos.net Admin tab
After=docker.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/tasks/agent.py sync
"""

# Every 5 minutes: the Admin -> Kaneo tab reports a snapshot older than 20 minutes as STALE,
# naming this timer, so a dead timer shows up on the page instead of as a quiet, frozen team.
SYNC_TIMER = """[Unit]
Description=Kaneo (tasks) sync, every 5 minutes

[Timer]
OnBootSec=3min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
"""


def _b64(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return base64.b64encode(data).decode()


def _read_bytes(*parts):
    with open(os.path.join(HERE, *parts), "rb") as fh:
        return fh.read()


def dns_points_here(resolver=socket.getaddrinfo, host=NAME, droplet=HOST):
    """True / False, or None when this machine cannot resolve anything (UNKNOWN, not a pass)."""
    try:
        ips = {ai[4][0] for ai in resolver(host, None, socket.AF_INET)}
        return droplet in ips
    except socket.gaierror:
        try:
            resolver("herkos.net", None, socket.AF_INET)
        except Exception:
            return None
        return False
    except Exception:
        return None


def build_script():
    """The whole remote run as one bash script, sent over ssh STDIN. Pure: the tests read it."""
    files = [
        ("/opt/tasks/compose.yml", _read_bytes("deploy", "tasks", "compose.yml"), "600"),
        ("/opt/tasks/agent.py", _read_bytes("deploy", "tasks", "agent.py"), "700"),
        ("/opt/tasks/tasks.caddy", _read_bytes("deploy", "caddy", "tasks.caddy"), "600"),
        ("/etc/systemd/system/tasks-backup.service", SERVICE.encode(), "644"),
        ("/etc/systemd/system/tasks-backup.timer", TIMER.encode(), "644"),
        ("/etc/systemd/system/tasks-sync.service", SYNC_SERVICE.encode(), "644"),
        ("/etc/systemd/system/tasks-sync.timer", SYNC_TIMER.encode(), "644"),
    ]
    lines = ["set -u", "umask 077", "mkdir -p /opt/tasks && chmod 700 /opt/tasks"]
    for path, data, mode in files:
        lines.append("echo '%s' | base64 -d > %s && chmod %s %s" % (_b64(data), path, mode, path))
    lines += [
        "echo '#### INSTALL'",
        "python3 /opt/tasks/agent.py install; RC_INSTALL=$?",
        "echo '#### ROUTE'",
    ]
    lines.append('if [ "$RC_INSTALL" -eq 0 ]; then python3 /opt/tasks/agent.py route; '
                 'RC_ROUTE=$?; else echo "   skipped: install failed"; RC_ROUTE=1; fi')
    lines += [
        "echo '#### BACKUP'",
        'if [ "$RC_INSTALL" -eq 0 ]; then python3 /opt/tasks/agent.py backup; RC_BACKUP=$?; '
        'else RC_BACKUP=1; fi',
        "echo '#### VERIFY_RESTORE'",
        'if [ "$RC_BACKUP" -eq 0 ]; then python3 /opt/tasks/agent.py verify-restore; RC_RESTORE=$?; '
        'else echo "   skipped: no fresh backup"; RC_RESTORE=1; fi',
        "echo '#### SYNC'",
        'if [ "$RC_INSTALL" -eq 0 ]; then python3 /opt/tasks/agent.py sync; RC_SYNC=$?; '
        'else echo "   skipped: install failed"; RC_SYNC=1; fi',
        "echo '#### TIMER'",
        "systemctl daemon-reload && systemctl enable --now tasks-backup.timer tasks-sync.timer "
        ">/dev/null 2>&1",
        "systemctl list-timers tasks-backup.timer tasks-sync.timer --no-pager | head -3",
        'echo "#### RESULT install=$RC_INSTALL route=$RC_ROUTE backup=$RC_BACKUP '
        'restore=$RC_RESTORE sync=$RC_SYNC"',
        "echo '#### END'",
    ]
    return "\n".join(lines) + "\n"


def parse_result(out):
    """{'install': int, ...} from the RESULT line, or {} when the run never got there."""
    for ln in out.splitlines():
        if ln.startswith("#### RESULT"):
            return {k: int(v) for k, v in (p.split("=") for p in ln.split()[2:])}
    return {}


def _status(url, timeout=20):
    """(status, location, error) of ONE request, redirects NOT followed."""
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    op = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(
        context=ssl.create_default_context()))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) tasks.py"})
    try:
        with op.open(req, timeout=timeout) as r:
            return r.status, r.headers.get("Location", ""), ""
    except urllib.error.HTTPError as e:
        return e.code, (e.headers or {}).get("Location", ""), ""
    except Exception as e:
        return 0, "", "%s: %s" % (type(e).__name__, str(e)[:160])


def outside_probe(tries=6, wait=10):
    """What a stranger sees, through the public name. The gate is working when the board's front
    page sends them to the sign-in page and the board's API refuses them. Retries, because Caddy
    fetches the certificate on the first request after the route appears."""
    last = (0, "", "")
    for i in range(tries):
        front = _status(URL + "/")
        api = _status(URL + "/api/health")
        if front[0] and api[0]:
            return front, api
        last = front if not front[0] else api
        if i < tries - 1:
            time.sleep(wait)
    return last, last


def verdict(result, probe, dns):
    """(exit code, lines). Pure."""
    lines = []
    if not result:
        return FAILED, ["[X] the remote run did not finish - no RESULT line"]
    code = OK
    for step in ("install", "route", "backup", "restore"):
        if result.get(step, 1) != 0:
            lines.append("[X] %s failed" % step)
            code = FAILED
    if code != OK:
        return code, lines
    # The Admin tab's data. Advisory: the board works without it, and the tab says STALE itself.
    if result.get("sync", 0) != 0:
        lines.append("[!] sync failed - Admin -> Kaneo shows the last good snapshot (see SYNC above)")
    front, api = probe
    if not front[0]:
        if dns is not True:
            lines.append("[ ] %s is not reachable from outside yet: DNS (%s)" % (NAME, front[2]))
            return WAITING, lines
        lines.append("[X] %s resolves here but does not answer: %s" % (NAME, front[2]))
        return FAILED, lines
    gated = front[0] in (302, 303) and "/api/gate/login" in front[1] and api[0] == 401
    if gated:
        lines.append("[ok] from outside: / -> %s %s, /api/health -> 401 (gated)"
                     % (front[0], front[1]))
        return OK, lines
    lines.append("[X] the board is NOT gated from outside: / -> %s %s, /api/health -> %s"
                 % (front[0], front[1] or "", api[0]))
    return FAILED, lines


def main():
    dns = dns_points_here()
    print("=" * 74)
    print("  TASKS (Kaneo) - %s   on %s   sign-in: herkos.net code" % (URL, HOST))
    print("=" * 74)
    if dns is not True:
        print("  [ ] DNS: %s %s" % (NAME, "does not point at %s yet" % HOST if dns is False
                                    else "could not be measured from this machine"))
        print("      Squarespace -> herkos.net -> DNS -> Custom records: A  tasks  %s" % HOST)

    script = build_script()
    ssh = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
           "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
           "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]
    key = os.environ.get("SSH_KEY", "")
    if key and os.path.exists(key):
        ssh += ["-i", key]
    try:
        p = subprocess.run(ssh + ["%s@%s" % (USER, HOST), "bash -s"],
                           input=script.encode("utf-8"),        # BYTES: never a Windows \r
                           capture_output=True, timeout=1500)
    except subprocess.TimeoutExpired:
        # Not retried: install and route create things (class 41). The state is UNKNOWN.
        print("  [X] timed out after 1500s - the remote state is UNKNOWN, not failed")
        return FAILED
    except OSError as e:
        print("  [X] could not start ssh: %s" % e)
        return FAILED
    out = (p.stdout or b"").decode("utf-8", "replace")
    for ln in out.splitlines():
        if ln.startswith("#### RESULT") or ln.startswith("#### END"):
            continue
        print(("\n  --- %s ---" % ln[5:]) if ln.startswith("####") else "  " + ln)
    err = (p.stderr or b"").decode("utf-8", "replace").strip()
    if err:
        print("  [stderr] %s" % err[-400:])
    result = parse_result(out)
    probe = outside_probe() if result.get("route") == 0 else ((0, "", ""), (0, "", ""))
    code, lines = verdict(result, probe, dns)
    print("")
    for ln in lines:
        print("  " + ln)
    print("  TASKS: %s" % {OK: "OK", FAILED: "FAILED", WAITING: "INSTALLED AND GATED, WAITING FOR DNS"}[code])
    return code


if __name__ == "__main__":
    sys.exit(main())

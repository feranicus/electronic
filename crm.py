#!/usr/bin/env python3
"""crm.py - the CRM (warpdrive) at https://crm.herkos.net. A BUILDING BLOCK.

ship.py calls it after the web deploy, right after tasks.py; the operator never runs it (CLAUDE.md
principle 7). Idempotent: an installed, healthy CRM costs one ssh session and changes nothing.

ONE SSH SESSION does all of it (class 43):
    install   the pinned image (built in CI, a release asset, sha256-checked), compose project
              `-p crm` (app, realtime, worker, Postgres 16, Garage), /opt/crm/.env converged on the
              droplet (secrets generated THERE, never in git, never replaced), health
    route     the Caddy fragment `crm:warpdrive` through `caddyguard write` - only when colt-web's
              gate REFUSES an anonymous request for crm.herkos.net (fail closed)
    backup    pg_dump + Garage files, read back, uploaded to Spaces beside the other databases
    restore   the newest dump restored into a throwaway Postgres with no network, rows counted
    timer     crm-backup.timer: the same backup + restore proof every night

SIGN-IN IS herkos.net's (18 Dec 2026): an @s4biz.io address, the access password and a 6-digit code
mailed to that address, then straight into the CRM through colt-web's OIDC provider
(webapp/backend/app/crmgate.py). No Google client.

THE IMAGE: .github/workflows/crm-image.yml builds deploy/crm/VERSION on a GitHub runner after the
push. On the very first ship it may still be building when this runs; this step then WAITS for it
(up to IMAGE_WAIT_S) and, if it is still not there, reports WAITING and the next ship installs it.

THE ONE CONSOLE JOB: Squarespace, two A records - `crm` and `s3.crm` -> 64.225.108.200. Not a
precondition: the CRM is gated, so the route is safe to publish first.
Exit codes: 0 ok, 1 failed, 3 waiting (image still building, or DNS not there yet).
"""
import base64
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import tasks as _tasks       # noqa: E402  - ONE home for parse_result, _status and dns_points_here

HOST = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER = os.environ.get("DROPLET_USER", "root")
NAME = "crm.herkos.net"
URL = "https://%s" % NAME
OK, FAILED, WAITING = 0, 1, 3
IMAGE_WAIT_S = int(os.environ.get("CRM_IMAGE_WAIT_S", "1500"))
RELEASES = "https://github.com/feranicus/electronic/releases/download"

SERVICE = """[Unit]
Description=CRM (warpdrive) backup and restore proof
After=docker.service

[Service]
Type=oneshot
ExecStart=/bin/sh -c '/usr/bin/python3 /opt/crm/agent.py backup && /usr/bin/python3 /opt/crm/agent.py verify-restore'
"""

TIMER = """[Unit]
Description=CRM (warpdrive) backup, daily

[Timer]
OnCalendar=*-*-* 03:52:00
Persistent=true

[Install]
WantedBy=timers.target
"""


SYNC_SERVICE = """[Unit]
Description=CRM (warpdrive) roster -> admins and lock-outs, activity -> herkos.net Admin tab
After=docker.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/crm/agent.py sync
"""

# Every 5 minutes: Admin -> CRM reports a snapshot older than 20 minutes as STALE, naming this timer.
SYNC_TIMER = """[Unit]
Description=CRM (warpdrive) sync, every 5 minutes

[Timer]
OnBootSec=4min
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


def pin():
    out = {}
    for ln in _read_bytes("deploy", "crm", "VERSION").decode("utf-8").splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#") and "=" in ln:
            k, v = ln.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def image_published(tag, opener=urllib.request.urlopen):
    """Is the checksum asset there? It is uploaded LAST, so its presence means the image is whole.
    True / False, or None when this machine cannot ask."""
    url = "%s/crm-warpdrive-%s/warpdrive-%s.tar.gz.sha256" % (RELEASES, tag, tag)
    try:
        with opener(urllib.request.Request(url, method="HEAD",
                                           headers={"User-Agent": "herkos-crm"}), timeout=20) as r:
            return 200 <= r.status < 400
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None


def wait_for_image(tag, wait_s=IMAGE_WAIT_S, poll_s=30, opener=urllib.request.urlopen,
                   sleep=time.sleep):
    have = image_published(tag, opener)
    t0 = time.time()
    while have is False and time.time() - t0 < wait_s:
        print("  [ ] image warpdrive %s is still being built by crm-image.yml - waiting (%ds)"
              % (tag, int(time.time() - t0)), flush=True)
        sleep(poll_s)
        have = image_published(tag, opener)
    return have


def build_script():
    """The whole remote run as one bash script, sent over ssh STDIN. Pure: the tests read it."""
    files = [
        ("/opt/crm/compose.yml", _read_bytes("deploy", "crm", "compose.yml"), "600"),
        ("/opt/crm/garage.toml", _read_bytes("deploy", "crm", "garage.toml"), "644"),
        ("/opt/crm/VERSION", _read_bytes("deploy", "crm", "VERSION"), "644"),
        ("/opt/crm/agent.py", _read_bytes("deploy", "crm", "agent.py"), "700"),
        ("/opt/crm/crm.caddy", _read_bytes("deploy", "caddy", "crm.caddy"), "600"),
        ("/etc/systemd/system/crm-backup.service", SERVICE.encode(), "644"),
        ("/etc/systemd/system/crm-backup.timer", TIMER.encode(), "644"),
        ("/etc/systemd/system/crm-sync.service", SYNC_SERVICE.encode(), "644"),
        ("/etc/systemd/system/crm-sync.timer", SYNC_TIMER.encode(), "644"),
    ]
    lines = ["set -u", "umask 077", "mkdir -p /opt/crm && chmod 700 /opt/crm"]
    for path, data, mode in files:
        lines.append("echo '%s' | base64 -d > %s && chmod %s %s" % (_b64(data), path, mode, path))
    lines += [
        # BACKUP FIRST, THEN CHANGE (operator, 23 Dec 2026). It used to run after the install, so the
        # copy taken "of this release" was of a database the release had already touched.
        "echo '#### BACKUP_BEFORE_CHANGE'",
        'if [ "$(docker inspect -f "{{.State.Health.Status}}" crm-postgres 2>/dev/null)" = healthy ]; then '
        'python3 /opt/crm/agent.py backup; RC_PRE=$?; '
        'else echo "   the database is not up (first install, or down) - nothing to copy"; RC_PRE=9; fi',
        "echo '#### INSTALL'",
        'if [ "$RC_PRE" -eq 1 ]; then echo "   [X] no backup, no change: the CRM stays as it is"; RC_INSTALL=1; '
        'else python3 /opt/crm/agent.py install; RC_INSTALL=$?; fi',
        "echo '#### ROUTE'",
        'if [ "$RC_INSTALL" -eq 0 ]; then python3 /opt/crm/agent.py route; RC_ROUTE=$?; '
        'else echo "   skipped: install did not complete"; RC_ROUTE=1; fi',
        "echo '#### BACKUP'",
        'if [ "$RC_PRE" -eq 0 ]; then echo "   taken before the change, above"; RC_BACKUP=0; '
        'elif [ "$RC_INSTALL" -eq 0 ]; then python3 /opt/crm/agent.py backup; RC_BACKUP=$?; '
        'else RC_BACKUP=1; fi',
        "echo '#### VERIFY_RESTORE'",
        'if [ "$RC_BACKUP" -eq 0 ]; then python3 /opt/crm/agent.py verify-restore; RC_RESTORE=$?; '
        'else echo "   skipped: no fresh backup"; RC_RESTORE=1; fi',
        "echo '#### SYNC'",
        'if [ "$RC_INSTALL" -eq 0 ]; then python3 /opt/crm/agent.py sync; RC_SYNC=$?; '
        'else echo "   skipped: install did not complete"; RC_SYNC=1; fi',
        "echo '#### TIMER'",
        "systemctl daemon-reload && systemctl enable --now crm-backup.timer crm-sync.timer "
        ">/dev/null 2>&1",
        "systemctl list-timers crm-backup.timer crm-sync.timer --no-pager | head -3",
        'echo "#### RESULT install=$RC_INSTALL route=$RC_ROUTE backup=$RC_BACKUP '
        'restore=$RC_RESTORE sync=$RC_SYNC"',
        "echo '#### END'",
    ]
    return "\n".join(lines) + "\n"


def outside_probe(tries=6, wait=10):
    last = (0, "", "")
    for i in range(tries):
        front = _tasks._status(URL + "/")
        api = _tasks._status(URL + "/api/trpc/x")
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
    if result.get("install") == WAITING:
        return WAITING, ["[ ] the CRM image is not published yet - the next ship installs it"]
    for step in ("install", "route", "backup", "restore"):
        if result.get(step, 1) != 0:
            lines.append("[X] %s failed" % step)
    if lines:
        return FAILED, lines
    if result.get("sync", 0) != 0:      # advisory: the CRM works without its Admin-tab data
        lines.append("[!] sync failed - Admin -> CRM shows the last good snapshot (see SYNC above)")
    front, api = probe
    if not front[0]:
        if dns is not True:
            return WAITING, ["[ ] %s is not reachable from outside yet: DNS (%s)" % (NAME, front[2])]
        return FAILED, ["[X] %s resolves here but does not answer: %s" % (NAME, front[2])]
    gated = front[0] in (302, 303) and "/api/crmgate/login" in front[1] and api[0] == 401
    if gated:
        return OK, lines + ["[ok] from outside: / -> %s %s, /api/* -> 401 (gated)"
                            % (front[0], front[1])]
    return FAILED, ["[X] the CRM is NOT gated from outside: / -> %s %s, /api/* -> %s"
                    % (front[0], front[1] or "", api[0])]


def main():
    dns = _tasks.dns_points_here(host=NAME)
    print("=" * 74)
    print("  CRM (warpdrive) - %s   on %s   sign-in: herkos.net code" % (URL, HOST))
    print("=" * 74)
    if dns is not True:
        print("  [ ] DNS: %s %s" % (NAME, "does not point at %s yet" % HOST if dns is False
                                    else "could not be measured from this machine"))
        print("      Squarespace -> herkos.net -> DNS -> Custom records: A  crm  %s  and  "
              "A  s3.crm  %s" % (HOST, HOST))
    tag = pin().get("TAG", "")
    if wait_for_image(tag) is False:
        print("  [ ] the image is still not published after %ds - the next ship installs it"
              % IMAGE_WAIT_S)
        print("  CRM: WAITING FOR THE IMAGE BUILD")
        return WAITING

    ssh = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
           "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
           "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]
    key = os.environ.get("SSH_KEY", "")
    if key and os.path.exists(key):
        ssh += ["-i", key]
    try:
        p = subprocess.run(ssh + ["%s@%s" % (USER, HOST), "bash -s"],
                           input=build_script().encode("utf-8"),   # BYTES: never a Windows \r
                           capture_output=True, timeout=2400)
    except subprocess.TimeoutExpired:
        print("  [X] timed out after 2400s - the remote state is UNKNOWN, not failed")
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
    result = _tasks.parse_result(out)
    probe = outside_probe() if result.get("route") == 0 else ((0, "", ""), (0, "", ""))
    code, lines = verdict(result, probe, dns)
    print("")
    for ln in lines:
        print("  " + ln)
    print("  CRM: %s" % {OK: "OK", FAILED: "FAILED", WAITING: "WAITING"}[code])
    return code


if __name__ == "__main__":
    sys.exit(main())

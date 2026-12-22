#!/usr/bin/env python3
"""critfix.py - fix every CRITICAL and HIGH vulnerability in every running container. ship.py runs it.

    python critfix.py            install the droplet agent + hourly timer, then fix and verify
    python critfix.py --status   what is overridden on the droplet and why (read-only)

The images this repo BUILDS (colt-web, colttechbot, cassandra) are fixed in their Dockerfiles and
gated by the pipeline's scan (CRITICAL stops promotion). Everything else that runs on the droplet
(Kaneo, the CRM's Postgres, VideoDead's proxy and monitoring, joplin's database, Ever Jobs, every
promtail) is fixed by deploy/critfix/agent.py: measured with trivy, remedied (newer image, derived
patch, replacement or retirement), health-checked, rolled back on failure. The agent's docstring
has the details; docs/decisions/2026-12-critfix.md has the why.

ONE SSH SESSION: the agent travels on stdin, the install + run script in argv. Exit 0 = nothing
CRITICAL left; 3 = something is, and every remaining finding is printed with its container.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(HERE, "deploy", "critfix", "agent.py")
REMOTE_AGENT = "/opt/critfix/agent.py"

UNITS = """cat > /etc/systemd/system/critfix.service <<'EOF'
[Unit]
Description=critfix: re-apply CRITICAL remedies a stack's own deploy reverted (no scans, no pulls)
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/critfix/agent.py --reassert
TimeoutStartSec=900
EOF
cat > /etc/systemd/system/critfix.timer <<'EOF'
[Unit]
Description=critfix hourly re-assert
[Timer]
OnCalendar=hourly
RandomizedDelaySec=300
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload && systemctl enable --now critfix.timer >/dev/null 2>&1 && echo '  critfix.timer armed (hourly)'
"""


def remote_script(mode="--fix"):
    return ("set -e; mkdir -p /opt/critfix && umask 077 && cat > %s.tmp && mv %s.tmp %s && chmod 700 %s\n"
            % (REMOTE_AGENT, REMOTE_AGENT, REMOTE_AGENT, REMOTE_AGENT)
            + UNITS + "set +e; python3 %s %s; exit $?\n" % (REMOTE_AGENT, mode))


def parse(out):
    for ln in out.splitlines():
        if ln.startswith("CRITFIX_JSON "):
            try:
                return json.loads(ln[len("CRITFIX_JSON "):])
            except ValueError:
                return None
    return None


def render(res):
    lines = []
    for r in res.get("results", []):
        mark = "OK  " if r["ok"] else "[!!]"
        to = (" -> %s" % r["to"]) if r.get("to") else ""
        lines.append("  %s %s (%s%s): %d CRITICAL/HIGH before, %d left. %s"
                     % (mark, r["name"], r["ref"], to, r.get("before", 0), len(r["left"]), r.get("detail", "")))
        for cve, pkg, status in r["left"]:
            lines.append("         left: %s %s (%s)" % (cve, pkg, status or "?"))
    return lines


def run(runner=subprocess.run, ssh_cmd=None, target=None, mode="--fix"):
    if ssh_cmd is None:
        import cvewatch
        ssh_cmd, target = cvewatch.default_ssh()
    with open(AGENT, "rb") as fh:
        agent = fh.read()
    try:
        r = runner(list(ssh_cmd) + [target, remote_script(mode)], input=agent, capture_output=True, timeout=5400)
    except Exception as e:
        print("  [!!] CRITFIX could not run: %s: %s" % (type(e).__name__, e))
        return 2
    out = (r.stdout or b"").decode("utf-8", "replace")
    err = (r.stderr or b"").decode("utf-8", "replace")
    res = parse(out)
    print("  CRITICAL + HIGH FIX (every running container, measured by trivy)")
    for ln in out.splitlines():
        if ln.startswith("  critfix.timer") or ln.startswith("== ") or ln.startswith("   "):
            print("  " + ln)
    if res is None:
        print("  [!!] CRITFIX gave no answer (rc %s): %s" % (r.returncode, (err or out).strip()[-400:]))
        return 2
    if mode != "--fix":
        print(json.dumps(res, indent=1))
        return 0
    for ln in render(res):
        print(ln)
    left = res.get("unresolved", 0)
    print("  CRITICAL/HIGH left in running containers: %d" % left)
    return 0 if left == 0 else 3


def main():
    mode = "--status" if "--status" in sys.argv else "--fix"
    return run(mode=mode)


if __name__ == "__main__":
    sys.exit(main())

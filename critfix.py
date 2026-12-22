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


# The builds agent.REBUILDS downloads come from this workflow; without it there is nothing to wait for.
GO_WORKFLOW = os.path.join(HERE, ".github", "workflows", "go-rebuild.yml")


def rebuild_wait_s():
    return 900 if os.path.exists(GO_WORKFLOW) else 0


def remote_script(mode="--fix"):
    return ("set -e; mkdir -p /opt/critfix && umask 077 && cat > %s.tmp && mv %s.tmp %s && chmod 700 %s\n"
            % (REMOTE_AGENT, REMOTE_AGENT, REMOTE_AGENT, REMOTE_AGENT)
            + UNITS + "set +e; CRITFIX_REBUILD_WAIT_S=%d python3 %s %s; exit $?\n"
            % (rebuild_wait_s(), REMOTE_AGENT, mode))


def parse(out):
    for ln in out.splitlines():
        if ln.startswith("CRITFIX_JSON "):
            try:
                return json.loads(ln[len("CRITFIX_JSON "):])
            except ValueError:
                return None
    return None


def tally(left):
    """[(id, pkg, status, severity)] -> {'CRITICAL': (fixable, nofix), 'HIGH': (...)}."""
    t = {"CRITICAL": [0, 0], "HIGH": [0, 0]}
    for item in left:
        sev = item[3] if len(item) > 3 else ""
        if sev in t:
            t[sev][0 if item[2] == "fixed" else 1] += 1
    return t


def render(res):
    lines = []
    total = {"CRITICAL": [0, 0], "HIGH": [0, 0]}
    for r in res.get("results", []):
        mark = "OK  " if r["ok"] else "[!!]"
        to = (" -> %s" % r["to"]) if r.get("to") else ""
        t = tally(r["left"])
        for k in total:
            total[k][0] += t[k][0]
            total[k][1] += t[k][1]
        lines.append("  %s %-26s CRITICAL %3d  HIGH %4d   (before %d)  %s%s  %s"
                     % (mark, r["name"], sum(t["CRITICAL"]), sum(t["HIGH"]), r.get("before", 0),
                        r["ref"], to, r.get("detail", "")))
        for item in r["left"]:
            if (item[3] if len(item) > 3 else "") == "CRITICAL":
                lines.append("         CRITICAL left: %s %s (%s)" % (item[0], item[1], item[2] or "?"))
    lines.append("  " + "-" * 70)
    lines.append("  LEFT  CRITICAL %d (fixable %d, no fix published %d)   HIGH %d (fixable %d, no fix published %d)"
                 % (sum(total["CRITICAL"]), total["CRITICAL"][0], total["CRITICAL"][1],
                    sum(total["HIGH"]), total["HIGH"][0], total["HIGH"][1]))
    return lines


def stream(cmd, payload, timeout=5400):
    """Run ssh, feed the agent on stdin, print every progress line the moment it arrives."""
    import threading
    import time
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p.stdin.write(payload)
    p.stdin.close()
    errbuf = []
    t = threading.Thread(target=lambda: errbuf.append(p.stderr.read()), daemon=True)
    t.start()
    lines, start = [], time.time()
    for raw in iter(p.stdout.readline, b""):
        ln = raw.decode("utf-8", "replace").rstrip("\r\n")
        lines.append(ln)
        if not ln.startswith("CRITFIX_JSON "):
            print("  [%4dm] %s" % ((time.time() - start) // 60, ln), flush=True)
        if time.time() - start > timeout:
            p.kill()
            break
    p.wait()
    t.join(5)
    return "\n".join(lines), (errbuf[0] if errbuf else b"").decode("utf-8", "replace"), p.returncode


def run(runner=subprocess.run, ssh_cmd=None, target=None, mode="--fix"):
    if ssh_cmd is None:
        import cvewatch
        ssh_cmd, target = cvewatch.default_ssh()
    with open(AGENT, "rb") as fh:
        agent = fh.read()
    print("  CRITICAL + HIGH FIX (every running container, measured by trivy) - live progress below",
          flush=True)
    cmd = list(ssh_cmd) + [target, remote_script(mode)]
    try:
        if runner is subprocess.run:
            # STREAMED, NOT CAPTURED (22 Dec 2026: "is it stuck or what?"). Scanning, pulling and
            # swapping twenty images takes tens of minutes; a captured subprocess prints nothing
            # until the end and is indistinguishable from a hung one.
            out, err, rc = stream(cmd, agent)
            r = type("R", (), {"returncode": rc})
        else:
            r = runner(cmd, input=agent, capture_output=True, timeout=5400)
            out = (r.stdout or b"").decode("utf-8", "replace")
            err = (r.stderr or b"").decode("utf-8", "replace")
            for ln in out.splitlines():
                if ln.startswith("  critfix.timer") or ln.startswith("== ") or ln.startswith("   "):
                    print("  " + ln)
    except Exception as e:
        print("  [!!] CRITFIX could not run: %s: %s" % (type(e).__name__, e))
        return 2
    res = parse(out)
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

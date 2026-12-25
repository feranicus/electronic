"""stackretire.py - take a whole non-web stack OFF the production droplet, backed up first.

A BUILDING BLOCK. The operator runs `python ship.py --retire-stack amnezia`; ship.py calls this
after a VERIFIED ship (same slot as --decommission). Run alone it only PLANS (dry run).

WHY THIS EXISTS (operator, 20 Dec 2026): "Please remove Amnezia VPN from our server". Until that
day CLAUDE.md principle 4 said never to touch it; the operator reversed his own rule, for Amnezia
only. VideoDead and joplin are still never touched, and this file cannot be pointed at them:
only a stack listed in RETIRABLE can be retired, and the list is the decision.

WHAT --apply DOES, in this order, in ONE ssh session (Windows OpenSSH, defect class 43):
  1. MEASURE: every container whose name matches the stack, its image, mounts, networks, ports.
     Nothing found = nothing to do, said out loud (idempotent: the second run is a no-op).
  2. BACK UP before anything is removed: the config directory inside each container (`docker cp`),
     every bind-mount source, the stack's host directory, and the `docker inspect` JSON, into
     /opt/retired/<stack>-<stamp>.tgz, chmod 600. The archive is LISTED back (`tar -tzf`) and the
     removal refuses to start if it cannot be read. It holds VPN private keys: it stays on the
     box, it is never uploaded and never printed.
  3. REMOVE: stop + rm the containers, rm the stack's networks once nothing is attached, rm the
     images nothing else uses, rm the host directory (already in the archive).
  4. VERIFY: no container left, the stack's ports no longer listen, every OTHER container that was
     running before is still running, and the public sites still answer.

IT NEVER TOUCHES THE FIREWALL (principle 4, and the shield's own rule). Firewall rules that still
mention the stack's ports are REPORTED, read-only, so the operator can close them in the DO
console if he wants to.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# THE DECISION LIST. A stack is retirable only when the operator said so, in his words, with a date.
RETIRABLE = {
    "amnezia": {
        "said": "20 Dec 2026: Please remove Amnezia VPN from our server",
        "container_prefix": "amnezia",
        "inner_dirs": ["/opt/amnezia"],      # where AmneziaVPN keeps its server config + keys
        "host_dirs": ["/opt/amnezia"],
    },
    # PARTIAL: VideoDead's APP half. Its caddy (:443 for every site), loki (every project's logs)
    # and grafana (herkos.net/observe) carry the estate and are never candidates; its monitoring
    # (prometheus, cadvisor, node-exporter, its promtail) feeds that grafana and stays too.
    # Each candidate must still PASS the gates in deploy/stackretire/partial.py on the day.
    "videodead-app": {
        "said": "20 Dec 2026: remove parts of video dead that only can be removed without "
                "affecting the rest of the projects",
        "containers": ["videodead-api-1", "videodead-worker-1", "videodead-browser-1",
                       "videodead-cookie-exporter-1", "videodead-redis-1"],
    },
    # jev.best: retired 19 Nov 2026 (estate.RETIRED; its vhosts already come off the proxy every
    # ship), but its container kept running for a month and carried 2 CRITICAL CVEs (perseus
    # client never imported it either). Operator, 21 Dec 2026: "retire all jev.best".
    "jev": {
        "said": "21 Dec 2026: retire all jev.best",
        "containers": ["jev-api"],
    },
}
# Never, whatever the list says: these stack keys carry every site or someone else's data.
NEVER = ("videodead", "joplin", "colt", "jhw", "s4biz", "crm", "tasks", "caddy", "loki", "grafana")
PARTIAL = os.path.join(HERE, "deploy", "stackretire", "partial.py")

REMOTE = r'''
import json, os, subprocess, sys, time
MODE, STACK, PREFIX = sys.argv[1], sys.argv[2], sys.argv[3]
INNER = [d for d in sys.argv[4].split(",") if d]
HOSTD = [d for d in sys.argv[5].split(",") if d]
SITES = [s for s in sys.argv[6].split(",") if s and s != "-"]
UA = sys.argv[7] if len(sys.argv) > 7 else "Mozilla/5.0"

def sh(a, t=120):
    try:
        r = subprocess.run(a, capture_output=True, timeout=t)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except Exception as e:
        return 1, "", str(e)

def running():
    rc, out, _ = sh(["docker", "ps", "--format", "{{.Names}}"])
    return sorted(n for n in out.split() if n)

def inspect(name):
    rc, out, _ = sh(["docker", "inspect", name])
    try:
        return json.loads(out)[0]
    except Exception:
        return {}

R = {"mode": MODE, "stack": STACK, "steps": []}
def step(s): R["steps"].append(s)

rc, out, _ = sh(["docker", "ps", "-a", "--format", "{{.Names}}"])
mine = sorted(n for n in out.split() if n.startswith(PREFIX))
before = running()
info = {n: inspect(n) for n in mine}
R["containers"] = [{"name": n, "image": (i.get("Config") or {}).get("Image", ""),
                    "image_id": i.get("Image", ""),
                    "state": (i.get("State") or {}).get("Status", ""),
                    "mounts": [m.get("Source") for m in i.get("Mounts") or [] if m.get("Source")],
                    "networks": sorted(((i.get("NetworkSettings") or {}).get("Networks") or {})),
                    "ports": sorted(((i.get("NetworkSettings") or {}).get("Ports") or {}))}
                   for n, i in info.items()]
ports = sorted({p.split("/")[0] + "/" + p.split("/")[1] for c in R["containers"] for p in c["ports"]})
R["ports"] = ports
R["host_dirs_present"] = [d for d in HOSTD if os.path.exists(d)]
rc, fw1, _ = sh(["sh", "-c", "ufw status 2>/dev/null"])
rc, fw2, _ = sh(["sh", "-c", "iptables -S 2>/dev/null; iptables -t nat -S 2>/dev/null"])
nums = [p.split("/")[0] for p in ports]
R["firewall_mentions"] = [l for l in (fw1 + fw2).splitlines() if any(n and n in l for n in nums)][:20]

# An address other containers publish on may belong to the stack's own network. Without it they run until their next
# restart and then never again: joplin-server lost the VPN's address on 20 Dec 2026 and died on the 25th.
import ipaddress
subnets = []
for net in sorted({x for c in R["containers"] for x in c["networks"] if x.startswith(PREFIX)}):
    subnets += [s["Subnet"] for s in ((inspect(net).get("IPAM") or {}).get("Config") or []) if s.get("Subnet")]
R["needed_by"] = []
for n in [x for x in out.split() if x not in mine] if subnets else []:
    for bs in ((inspect(n).get("HostConfig") or {}).get("PortBindings") or {}).values():
        for b in bs or []:
            ip = b.get("HostIp") or "0.0.0.0"
            if any(ipaddress.ip_address(ip) in ipaddress.ip_network(s) for s in subnets if (":" in ip) == (":" in s)):
                R["needed_by"].append("%s publishes on %s" % (n, ip))
if MODE == "apply" and R["needed_by"]:
    R["refused"] = "%s, an address of this stack: move it first. NOTHING was removed." % "; ".join(R["needed_by"])
    print("RETIRE_JSON " + json.dumps(R)); sys.exit(0)

if MODE == "apply" and mine:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    RD = os.environ.get("RETIRE_DIR", "/opt/retired")
    stage = "%s/.%s-%s" % (RD, STACK, stamp)
    arch = "%s/%s-%s.tgz" % (RD, STACK, stamp)
    os.makedirs(stage, exist_ok=True)
    os.chmod(RD, 0o700)
    for n in mine:
        with open(os.path.join(stage, n + ".inspect.json"), "w") as fh:
            json.dump(info[n], fh)
        for d in INNER:
            rc, _, err = sh(["docker", "cp", "%s:%s" % (n, d), os.path.join(stage, n + d.replace("/", "_"))])
            step("copied %s:%s" % (n, d) if rc == 0 else "no %s inside %s (%s)" % (d, n, err.strip()[:80]))
    srcs = sorted({m for c in R["containers"] for m in c["mounts"]} | set(R["host_dirs_present"]))
    rc, _, err = sh(["tar", "-czf", arch, "-C", "/", os.path.relpath(stage, "/")] +
                    [os.path.relpath(s, "/") for s in srcs if os.path.exists(s)], 600)
    if os.path.exists(arch):
        os.chmod(arch, 0o600)
    rc2, listing, _ = sh(["tar", "-tzf", arch], 120)
    entries = len([l for l in listing.splitlines() if l])
    sh(["rm", "-rf", stage])
    if rc != 0 or rc2 != 0 or entries == 0:
        R["refused"] = "backup unreadable (tar rc %s/%s, %d entries): NOTHING was removed. %s" % (
            rc, rc2, entries, err.strip()[:160])
        print("RETIRE_JSON " + json.dumps(R)); sys.exit(0)
    R["backup"] = {"path": arch, "entries": entries, "bytes": os.path.getsize(arch)}
    for n in mine:
        sh(["docker", "stop", "-t", "30", n], 90)
        rc, _, err = sh(["docker", "rm", "-f", n], 90)
        step("removed container %s" % n if rc == 0 else "FAILED to remove %s: %s" % (n, err.strip()[:120]))
    for net in sorted({x for c in R["containers"] for x in c["networks"]}):
        if net in ("bridge", "host", "none"):
            continue
        rc, out, _ = sh(["docker", "network", "inspect", "-f", "{{len .Containers}}", net])
        if rc == 0 and out.strip() == "0" and net.startswith(PREFIX):
            rc, _, err = sh(["docker", "network", "rm", net])
            step("removed network %s" % net if rc == 0 else "kept network %s: %s" % (net, err.strip()[:80]))
        else:
            step("kept network %s (not the stack's, or still in use)" % net)
    for img in sorted({c["image_id"] for c in R["containers"] if c["image_id"]}):
        rc, _, err = sh(["docker", "rmi", img], 120)
        step("removed image %s" % img[:19] if rc == 0 else "kept image %s (%s)" % (img[:19], err.strip()[:80]))
    for d in R["host_dirs_present"]:
        if d.startswith("/opt/" + STACK):
            rc, _, err = sh(["rm", "-rf", "--one-file-system", d])
            step("removed %s (it is in the archive)" % d if rc == 0 else "FAILED rm %s" % d)

# VERIFY (in both modes: in plan mode it is the baseline)
rc, out, _ = sh(["docker", "ps", "-a", "--format", "{{.Names}}"])
R["left"] = sorted(n for n in out.split() if n.startswith(PREFIX))
after = running()
R["others_lost"] = sorted(set(before) - set(after) - set(mine))
rc, ss, _ = sh(["sh", "-c", "ss -ulnt 2>/dev/null"])
R["ports_still_listening"] = [p for p in ports if (":" + p.split("/")[0] + " ") in ss]
R["sites"] = {}
for s in SITES:
    rc, code, _ = sh(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "10", "-A", UA,
                      "--resolve", "%s:443:127.0.0.1" % s, "https://%s/" % s], 20)
    R["sites"][s] = code.strip() if rc == 0 else "err%d" % rc
print("RETIRE_JSON " + json.dumps(R))
'''


def _ssh():
    sys.path.insert(0, HERE)
    try:
        import cvewatch
        return cvewatch.default_ssh()
    except Exception:
        return (["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"],
                "root@" + os.environ.get("DROPLET_HOST", "64.225.108.200"))


def _sites():
    try:
        sys.path.insert(0, HERE)
        import estate
        return [h for h in sorted(estate.LIVE) if not h.startswith("www.")]
    except Exception:
        return []


def _ua():
    """The browser user agent the bot gate serves. ONE HOME: check_bot_gate.BROWSER."""
    try:
        sys.path.insert(0, HERE)
        import check_bot_gate
        return check_bot_gate.BROWSER[1]
    except Exception:
        return "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"


def plan_args(stack, apply, sites):
    cfg = RETIRABLE[stack]
    if "containers" in cfg:
        return ["python3", "-", "apply" if apply else "plan", stack, ",".join(cfg["containers"]),
                ",".join(sites) or "-", _ua()]
    return ["python3", "-", "apply" if apply else "plan", stack, cfg["container_prefix"],
            ",".join(cfg["inner_dirs"]), ",".join(cfg["host_dirs"]), ",".join(sites) or "-", _ua()]


def run(stack, apply=False, runner=subprocess.run):
    stack = (stack or "").strip().lower()
    if stack not in RETIRABLE or stack in NEVER:
        print("  [X] %r is not a retirable stack. Retirable: %s. Never: %s."
              % (stack, ", ".join(RETIRABLE), ", ".join(NEVER)))
        return 2
    ssh_cmd, target = _ssh()
    sites = _sites()
    # QUOTED: the user agent has spaces and parentheses, and ssh hands this line to a shell.
    import shlex
    cmd = list(ssh_cmd) + [target, " ".join(shlex.quote(x) for x in plan_args(stack, apply, sites))]
    try:
        if "containers" in RETIRABLE[stack]:
            with open(PARTIAL, "rb") as fh:
                script = fh.read()
        else:
            script = REMOTE.encode("utf-8")
        r = runner(cmd, input=script, capture_output=True, timeout=900)
    except subprocess.TimeoutExpired:
        # A timeout is an UNKNOWN outcome, never retried (class 41).
        print("  [?] the droplet did not answer in 900s - state UNKNOWN. Run it again to see the plan.")
        return 2
    out = (r.stdout or b"").decode("utf-8", "replace")
    res = None
    for ln in out.splitlines():
        if ln.startswith("RETIRE_JSON "):
            res = json.loads(ln[len("RETIRE_JSON "):])
    if res is None:
        err = (r.stderr or b"").decode("utf-8", "replace").strip()[-300:]
        print("  [?] no answer from the droplet (rc %s): %s" % (r.returncode, err))
        return 2
    return report(res, RETIRABLE[stack])


def report_partial(res, cfg):
    stack, mode = res["stack"], res["mode"]
    print("  RETIRE %s  (%s, named containers only)   the operator: \"%s\"" % (stack, mode.upper(), cfg["said"]))
    if res.get("refused"):
        print("  [X] " + res["refused"])
        return 1
    print("    live Caddyfile read from %s" % res.get("caddyfile", "?"))
    for c in res.get("containers", []):
        print("    candidate %-28s %-8s image %s  connected in: %s"
              % (c["name"], c["state"], c["image"], ", ".join(c.get("peers") or []) or "nobody"))
        if c.get("workdir"):
            print("              compose dir %s (kept: source and compose file stay on the box)" % c["workdir"])
    act = res.get("activity") or {}
    if act:
        print("    IS ANYBODY USING IT? (measured now, read-only)")
        for n, x in sorted(act.items()):
            print("      %-28s %s" % (n, x.get("verdict", "?")))
            print("        up since %s, restarts %s, cpu %s, mem %s, net %s, log lines 24h/7d %s/%s"
                  % (x.get("started") or "?", x.get("restarts"), x.get("cpu", "-"), x.get("mem", "-"),
                     x.get("net", "-"), x.get("log_lines_24h"), x.get("log_lines_168h")))
            if x.get("last_log"):
                print("        last log line: %s" % x["last_log"])
    for n in res.get("remove", []):
        print("    REMOVE    %s" % n)
    for n, why in sorted((res.get("keep") or {}).items()):
        print("    KEEP      %-28s %s" % (n, why))
    for ln in res.get("steps", []):
        print("    - " + ln)
    if res.get("backup"):
        print("    saved     %s (docker inspect of each removed container, chmod 600, stays on the box)"
              % res["backup"]["path"])
    sites = res.get("sites", {})
    bad_sites = {s: c for s, c in sites.items() if not c.startswith(("2", "3", "401"))}
    freed = (res.get("mem_after_kb", 0) - res.get("mem_before_kb", 0)) // 1024
    if mode == "plan":
        print("    sites now: %s" % (", ".join("%s %s" % kv for kv in sorted(sites.items())) or "-"))
        print("  DRY RUN - nothing changed. `python ship.py --retire-stack %s` removes the REMOVE lines."
              % stack)
        return 0
    ok = not res.get("left") and not res.get("others_lost") and not res.get("must_run_down") \
        and not bad_sites
    print("    verify    left=%s  other containers stopped=%s  proxy/loki/grafana down=%s  sites=%s  memory %+d MB"
          % (res.get("left") or "none", res.get("others_lost") or "none",
             res.get("must_run_down") or "none",
             ", ".join("%s %s" % kv for kv in sorted(sites.items())) or "-", freed))
    dirs = sorted({c.get("workdir") for c in res.get("containers", []) if c.get("workdir")}) or ["its compose dir"]
    print("  %s" % ("OK  %d %s container(s) removed; volumes, images and compose file kept, so "
                    "`docker compose up -d <service>` in %s restores any of them"
                    % (len(res.get("remove", [])), stack, ", ".join(dirs))
                    if ok else "[X] retirement did not verify - read the lines above"))
    return 0 if ok else 1


def report(res, cfg):
    if res.get("partial"):
        return report_partial(res, cfg)
    stack, mode = res["stack"], res["mode"]
    print("  RETIRE %s  (%s)   the operator: \"%s\"" % (stack, mode.upper(), cfg["said"]))
    if not res.get("containers"):
        print("  nothing named %s* on the droplet - already gone." % cfg["container_prefix"])
    for c in res.get("containers", []):
        print("    container %-18s %-10s image %s  ports %s" % (c["name"], c["state"], c["image"],
                                                               ", ".join(c["ports"]) or "-"))
    for d in res.get("host_dirs_present", []):
        print("    host dir  %s" % d)
    for ln in res.get("steps", []):
        print("    - " + ln)
    for ln in res.get("needed_by", []):
        print("    [!] %s, an address that goes with this stack" % ln)
    if res.get("refused"):
        print("  [X] " + res["refused"])
        return 1
    if res.get("backup"):
        b = res["backup"]
        print("    backup    %s  (%d entries, %d KB, chmod 600, stays on the box: it holds VPN keys)"
              % (b["path"], b["entries"], b["bytes"] // 1024))
    for ln in res.get("firewall_mentions", []):
        print("    [i] firewall rule still mentions the port (NOT changed by this script): " + ln.strip())
    sites = res.get("sites", {})
    bad_sites = {s: c for s, c in sites.items() if not c.startswith(("2", "3", "401"))}
    if mode == "plan":
        print("  DRY RUN - nothing changed. `python ship.py --retire-stack %s` removes it." % stack)
        return 0
    ok = not res.get("left") and not res.get("others_lost") and not res.get("ports_still_listening") \
        and not bad_sites
    print("    verify    left=%s  other containers lost=%s  ports still listening=%s  sites=%s"
          % (res.get("left") or "none", res.get("others_lost") or "none",
             res.get("ports_still_listening") or "none",
             ", ".join("%s %s" % kv for kv in sorted(sites.items())) or "-"))
    print("  %s" % ("OK  %s is off the droplet" % stack if ok else "[X] retirement did not verify - read the lines above"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description="Retire a whole non-web stack from the droplet (dry run by default).")
    ap.add_argument("stack", help="one of: " + ", ".join(RETIRABLE))
    ap.add_argument("--apply", action="store_true", help="back up, remove, verify")
    a = ap.parse_args()
    return run(a.stack, apply=a.apply)


if __name__ == "__main__":
    sys.exit(main())

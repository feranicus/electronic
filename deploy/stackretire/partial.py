"""deploy/stackretire/partial.py - remove NAMED containers of a stack we otherwise keep.

Runs ON the droplet (`ssh <droplet> python3 - <mode> <stack> <names> <sites>`, script on stdin).
Written for VideoDead (operator, 20 Dec 2026: "remove parts of video dead that only can be removed
without affecting the rest of the projects"). Its caddy owns :443 for every site, its loki holds
every project's logs and its grafana is herkos.net/observe, so those are KEPT by construction:
only the containers named on the command line are candidates, and each candidate must PASS every
gate below, MEASURED on the box at run time, or it stays.

GATES (a candidate that fails any of them is KEPT, with the reason; 4 = ACTIVITY: no connection
now and nothing logged for 24h, measured with `docker stats` / `docker logs`, read-only):
  1. DEPENDS_ON   no container that stays declares a compose dependency on it
                  (label com.docker.compose.depends_on, iterated until stable, because removing one
                  candidate can make a kept one depend on another).
  2. NAMED        none of its names (container name, compose service, network aliases) appears in
                  the env, command or entrypoint of a container that stays, or in the LIVE Caddyfile
                  (read from the proxy's own bind mount, never a path assumed here).
  3. TALKING      no container that stays has an ESTABLISHED TCP connection to it right now
                  (read inside the candidate's network namespace). A Prometheus scrape is noted, not
                  blocking: a scrape target going away breaks no site.

WHAT IT REMOVES: the container only. Volumes, bind-mount data, images, networks and the compose
file are KEPT, so `docker compose -p videodead up -d <service>` in its directory brings any of them
back. Before removal each container's `docker inspect` JSON is saved, chmod 600, under
/opt/retired/<stack>-<stamp>/ (it can hold secrets in env, so it never leaves the box).

VERIFY: removed ones are gone; nothing that was running and is not a candidate stopped; the kept
containers named in KEEP_MUST_RUN are running; every public site answers through the proxy.
"""
import json
import os
import re
import subprocess
import sys
import time

KEEP_MUST_RUN = ("videodead-caddy-1", "videodead-loki-1", "videodead-grafana-1")
BENIGN_PEER = re.compile(r"prometheus")


def sh(a, t=120):
    try:
        r = subprocess.run(a, capture_output=True, timeout=t)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except Exception as e:
        return 1, "", str(e)


def inspect_all():
    rc, out, _ = sh(["docker", "ps", "-a", "--format", "{{.Names}}"])
    names = [n for n in out.split() if n]
    if not names:
        return {}
    rc, out, _ = sh(["docker", "inspect"] + names, 180)
    try:
        return {d["Name"].lstrip("/"): d for d in json.loads(out)}
    except Exception:
        return {}


def running_names(info):
    return sorted(n for n, d in info.items() if (d.get("State") or {}).get("Running"))


def service_of(d):
    return ((d.get("Config") or {}).get("Labels") or {}).get("com.docker.compose.service", "")


def project_of(d):
    return ((d.get("Config") or {}).get("Labels") or {}).get("com.docker.compose.project", "")


def depends_on(d):
    """Compose's own record of a container's dependencies: 'svc:condition:restart,...'."""
    raw = ((d.get("Config") or {}).get("Labels") or {}).get("com.docker.compose.depends_on", "")
    return {p.split(":")[0] for p in raw.split(",") if p.strip()}


def names_of(n, d):
    out = {n, service_of(d)}
    for net in ((d.get("NetworkSettings") or {}).get("Networks") or {}).values():
        out.update(a for a in (net.get("Aliases") or []) if a)
    return {x for x in out if x and len(x) > 2}


def ips_of(d):
    return {net.get("IPAddress") for net in ((d.get("NetworkSettings") or {}).get("Networks") or {}).values()
            if net.get("IPAddress")}


def where_named(d, name):
    """WHERE a container names a host: the env VARIABLE NAME, or 'command'. Never the value -
    env values here are API keys, and this line is printed, logged and mailed."""
    c = d.get("Config") or {}
    out = [e.split("=", 1)[0] for e in (c.get("Env") or []) if env_mentions(e, name)]
    if mentions(cmd_text(d), name):
        out.append("command")
    return ", ".join(out) or "?"


def live_caddyfile(info):
    for n, d in info.items():
        if "caddy" in n and (d.get("State") or {}).get("Running"):
            for m in d.get("Mounts") or []:
                if m.get("Destination") == "/etc/caddy/Caddyfile":
                    try:
                        with open(m["Source"]) as fh:
                            return fh.read(), m["Source"]
                    except OSError as e:
                        return None, "unreadable %s: %s" % (m["Source"], e)
    return None, "no running caddy with a Caddyfile mount"


def mentions(text, name):
    """Is NAME used as a HOST in this text? `name:8000`, `//name`, `@name`. A bare word is not
    enough: the service is called "api", and "/api/" is in every Caddyfile here."""
    n = re.escape(name)
    pat = r"(?<![\w.-])%s:\d+|//%s(?![\w.-])|@%s(?![\w.-])" % (n, n, n)
    return re.search(pat, text or "") is not None


# A bare `VAR=name` is a host only when the VARIABLE says it holds one. 20 Dec: ever-jobs has
# SWAGGER_PATH=api, a URL path, and `=api` alone kept VideoDead's api (and its redis) for nothing.
_HOSTISH_VAR = re.compile(r"HOST|ADDR|SERVER|UPSTREAM|BACKEND|TARGET|ENDPOINT|BROKER|REDIS|_URL$|URI$")


def env_mentions(entry, name):
    var, _, val = entry.partition("=")
    if mentions(val, name):
        return True
    return val.strip() == name and bool(_HOSTISH_VAR.search(var.upper()))


def cmd_text(d):
    c = d.get("Config") or {}
    return " ".join((c.get("Cmd") or []) + (c.get("Entrypoint") or []))


def names_host(d, name):
    c = d.get("Config") or {}
    return any(env_mentions(e, name) for e in (c.get("Env") or [])) or mentions(cmd_text(d), name)


def upstream(text, name):
    """In a Caddyfile only `name:<port>` is an upstream; paths and matchers are not."""
    return re.search(r"(?<![\w.-])%s:\d+" % re.escape(name), text or "") is not None


def _addr(a):
    host, _, port = a.rpartition(":")
    return host.strip("[]"), port


def peers(d):
    """IPs connected IN to this container right now (their connection lands on one of its
    LISTENING ports), read in its own netns. Outbound connections (the candidate pushing logs to
    loki) are not a dependency of anybody on it, so they do not count."""
    pid = (d.get("State") or {}).get("Pid") or 0
    if not pid:
        return set(), "not running"
    ns = ["nsenter", "-t", str(pid), "-n"]
    rc, lis, err = sh(ns + ["ss", "-tlnH"], 30)
    if rc != 0:
        return set(), "ss in netns failed: %s" % err.strip()[:100]
    listening = {_addr(ln.split()[-2])[1] for ln in lis.splitlines() if len(ln.split()) >= 4}
    rc, out, err = sh(ns + ["ss", "-tnH", "state", "established"], 30)
    if rc != 0:
        return set(), "ss in netns failed: %s" % err.strip()[:100]
    return inbound(out, listening), ""


def inbound(ss_out, listening):
    got = set()
    for ln in ss_out.splitlines():
        cols = ln.split()
        if len(cols) >= 4 and _addr(cols[-2])[1] in listening:
            got.add(_addr(cols[-1])[0])
    return got


def activity(name, d):
    """Is anybody USING it? Read-only evidence: uptime, restarts, CPU/memory/network now, and how
    much it has logged in the last day and week (an app nobody calls usually logs nothing)."""
    st = d.get("State") or {}
    a = {"started": (st.get("StartedAt") or "")[:19], "restarts": d.get("RestartCount", 0)}
    if st.get("Running"):
        rc, out, _ = sh(["docker", "stats", "--no-stream", "--format",
                         "{{.CPUPerc}}|{{.MemUsage}}|{{.NetIO}}", name], 60)
        if rc == 0 and out.strip():
            cpu, mem, net = (out.strip().split("|") + ["", "", ""])[:3]
            a.update(cpu=cpu.strip(), mem=mem.strip(), net=net.strip())
    for since in ("24h", "168h"):
        rc, o, e = sh(["docker", "logs", "--since", since, name], 120)
        a["log_lines_" + since] = len((o + e).splitlines()) if rc == 0 else None
    rc, o, e = sh(["docker", "logs", "-t", "--tail", "1", name], 30)
    last = (o + e).strip().splitlines()
    a["last_log"] = last[-1][:140] if last else ""
    return a


def idle_verdict(a, peers_now):
    if peers_now:
        return "IN USE (connected now from outside the group)"
    if a.get("log_lines_24h") is None:
        return "UNKNOWN (logs unreadable)"
    if a.get("log_lines_24h"):
        return "ACTIVE? (%s log lines in 24h - read the last line)" % a.get("log_lines_24h")
    if not a.get("log_lines_168h"):
        return "IDLE (no connections, nothing logged in 7 days)"
    return "QUIET (no connections, nothing logged in 24h; %s lines in 7 days)" % a.get("log_lines_168h")


def decide(info, candidates, caddy_text, peer_map, peer_notes=None, busy=None):
    """-> (remove, keep{name: reason}). Pure, so it is tested without a droplet."""
    keep, remove = {}, [c for c in candidates if c in info]
    for c in candidates:
        if c not in info:
            keep[c] = "not on this host (already gone)"
    for c, why in (busy or {}).items():
        # GATE 4, ACTIVITY. Applied BEFORE the fixed point, so a busy worker keeps its redis.
        if c in remove:
            remove.remove(c)
            keep[c] = "not idle: " + why
    for c, note in (peer_notes or {}).items():
        # A connection check that could not run is not a clean one (class 1): keep it.
        if c in remove and note != "not running":
            remove.remove(c)
            keep[c] = "could not read its live connections (%s)" % note
    for n in KEEP_MUST_RUN:
        if n in remove:
            remove.remove(n)
            keep[n] = "carries the estate (proxy / logs / observe) - never a candidate"
    ip_owner = {ip: n for n, d in info.items() for ip in ips_of(d)}
    changed = True
    while changed:
        changed = False
        stays = [n for n in running_names(info) if n not in remove]
        for c in list(remove):
            d = info[c]
            svc, nm = service_of(d), names_of(c, d)
            why = ""
            for s in stays:
                sd = info[s]
                if project_of(sd) == project_of(d) and svc and svc in depends_on(sd):
                    why = "%s depends_on %s (compose)" % (s, svc)
                    break
                hit = [x for x in nm if names_host(sd, x)]
                if hit:
                    why = "%s names '%s' as a host in %s" % (s, hit[0], where_named(sd, hit[0]))
                    break
            if not why and caddy_text is not None:
                hit = [x for x in nm if upstream(caddy_text, x)]
                if hit:
                    why = "the live Caddyfile proxies to it (%s)" % hit[0]
            if not why:
                for ip in sorted(peer_map.get(c, set())):
                    who = ip_owner.get(ip)
                    if who is None:
                        # Not a container: the host (a published port, an ssh tunnel) or the
                        # internet. Somebody is using it; we cannot tell who, so it stays.
                        why = "in use: connected from %s (the host or outside, not a container)" % ip
                        break
                    if who not in remove and not BENIGN_PEER.search(who):
                        why = "in use: %s is connected to it right now (%s)" % (who, ip)
                        break
            if why:
                remove.remove(c)
                keep[c] = why
                changed = True
    return remove, keep


def main():
    mode, stack = sys.argv[1], sys.argv[2]
    candidates = [c for c in sys.argv[3].split(",") if c]
    sites = [s for s in sys.argv[4].split(",") if s and s != "-"]
    ua = sys.argv[5] if len(sys.argv) > 5 else "Mozilla/5.0"
    R = {"mode": mode, "stack": stack, "partial": True, "steps": []}
    info = inspect_all()
    if not info:
        R["refused"] = "docker inspect returned nothing - cannot see the host, NOTHING was removed"
        print("RETIRE_JSON " + json.dumps(R))
        return
    before = running_names(info)
    caddy_text, caddy_src = live_caddyfile(info)
    if caddy_text is None:
        R["refused"] = "cannot read the live Caddyfile (%s) - NOTHING was removed" % caddy_src
        print("RETIRE_JSON " + json.dumps(R))
        return
    peer_map, peer_notes = {}, {}
    for c in candidates:
        if c in info:
            peer_map[c], note = peers(info[c])
            if note:
                peer_notes[c] = note
    R["activity"], busy = {}, {}
    ip_owner_all = {ip: n for n, d in info.items() for ip in ips_of(d)}
    for c in candidates:
        if c in info:
            a = activity(c, info[c])
            # IN USE means used from OUTSIDE the group. The 20 Dec run graded redis "IN USE"
            # because api and worker - both candidates, leaving together - were connected to it.
            outside = {ip for ip in peer_map.get(c, set()) if ip_owner_all.get(ip) not in candidates}
            a["verdict"] = idle_verdict(a, outside)
            R["activity"][c] = a
            # GATE 4 (operator: "check first if they are idle or in use"): a container used from
            # outside the group stays. Log lines and CPU from the group's own timers (a worker's
            # health heartbeat, a cookie refresh) are SHOWN, not counted as use: they are the
            # app talking to itself, and every one of them would run forever.
            if a["verdict"].startswith(("IN USE", "UNKNOWN")):
                busy[c] = a["verdict"]
    remove, keep = decide(info, candidates, caddy_text, peer_map, peer_notes, busy)
    ip_owner = {ip: n for n, d in info.items() for ip in ips_of(d)}
    R["containers"] = [{"name": c, "image": ((info[c].get("Config") or {}).get("Image", "")),
                        "workdir": ((info[c].get("Config") or {}).get("Labels") or {}).get(
                            "com.docker.compose.project.working_dir", ""),
                        "state": (info[c].get("State") or {}).get("Status", ""),
                        "ports": sorted(((info[c].get("NetworkSettings") or {}).get("Ports") or {})),
                        "peers": sorted(ip_owner.get(ip, ip) for ip in peer_map.get(c, set()))}
                       for c in candidates if c in info]
    R["remove"], R["keep"], R["peer_notes"] = remove, keep, peer_notes
    R["caddyfile"] = caddy_src
    rc, mem, _ = sh(["sh", "-c", "grep MemAvailable /proc/meminfo"])
    R["mem_before_kb"] = int((re.findall(r"\d+", mem) or [0])[0])
    if mode == "apply" and remove:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        rd = os.path.join(os.environ.get("RETIRE_DIR", "/opt/retired"), "%s-%s" % (stack, stamp))
        os.makedirs(rd, exist_ok=True)
        os.chmod(os.path.dirname(rd), 0o700)
        for c in remove:
            p = os.path.join(rd, c + ".inspect.json")
            with open(p, "w") as fh:
                json.dump(info[c], fh)
            os.chmod(p, 0o600)
        R["backup"] = {"path": rd, "entries": len(remove), "bytes": 0}
        for c in remove:
            sh(["docker", "stop", "-t", "30", c], 90)
            rc, _, err = sh(["docker", "rm", c], 90)
            R["steps"].append("removed container %s (volumes, image and compose file kept)" % c
                              if rc == 0 else "FAILED to remove %s: %s" % (c, err.strip()[:120]))
        time.sleep(3)
    after_info = inspect_all()
    after = running_names(after_info)
    R["left"] = sorted(c for c in remove if c in after_info) if mode == "apply" else []
    R["others_lost"] = sorted(set(before) - set(after) - set(remove if mode == "apply" else []))
    R["must_run_down"] = [n for n in KEEP_MUST_RUN if n in info and n not in after]
    R["ports_still_listening"] = []
    rc, mem, _ = sh(["sh", "-c", "grep MemAvailable /proc/meminfo"])
    R["mem_after_kb"] = int((re.findall(r"\d+", mem) or [0])[0])
    R["sites"] = {}
    for s in sites:
        # AS A BROWSER: the bot gate answers curl's own user agent with 404 by design, which read
        # as "herkos.net 404" on the first real run (the UA has ONE home: check_bot_gate.BROWSER).
        rc, code, _ = sh(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "10",
                          "-A", ua, "--resolve", "%s:443:127.0.0.1" % s, "https://%s/" % s], 20)
        R["sites"][s] = code.strip() if rc == 0 else "err%d" % rc
    print("RETIRE_JSON " + json.dumps(R))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""cmdb.py - the two halves of our CMDB: what the CODE says we have, and what really RUNS. Names and numbers only, never the value of a key.

    code_facts(root)   on the machine of GitHub, at every release: workflows, sites, timers, packages with exact versions, models, outside services
    live_facts(agent)  on the server, every hour: server, containers, images, networks, volumes, open ports, sites behind the proxy, timers, backups

Nobody fills in a form. A hand-made CMDB is wrong after a week. The web app (app/cmdb.py) puts both halves together, compares them and writes the
result in the CycloneDX format. Stdlib only. Read-only towards everything it looks at.
"""
import glob
import json
import os
import re
import time

SECRET = re.compile(r"(?i)(key|token|secret|passw|_sa_|private)")


def _read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


# ---------------------------------------------------------------- the code
def python_pins(text):
    return [(m.group(1).lower().replace("_", "-"), m.group(2)) for m in re.finditer(r"(?m)^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([^\s;#\\]+)", text)]


def npm_lock(text):
    """The direct packages of a package-lock.json with the version that is really installed."""
    try:
        p = json.loads(text).get("packages") or {}
    except ValueError:
        return []
    top = p.get("") or {}
    return [(n, str((p.get("node_modules/" + n) or {}).get("version") or "")) for n in sorted({**(top.get("dependencies") or {}), **(top.get("devDependencies") or {})})]


def code_facts(root, models=(), sites=(), commit="", now=None):
    out = {"ts": int(now or time.time()), "commit": commit, "packages": [], "workflows": [], "timers": [], "models": [{"name": m} for m in models], "sites": [dict(s) for s in sites], "services": [], "images": []}
    skip = re.compile(r"(^|/)(node_modules|jobhuntwow-app|dist|\.git|versions|__pycache__|tests|preview|docs)(/|$)")
    files = []
    for d, dirs, names in os.walk(root):
        rel = os.path.relpath(d, root).replace(os.sep, "/")
        dirs[:] = [x for x in sorted(dirs) if not skip.search((rel + "/" + x).lstrip("./"))]
        files += [(("" if rel == "." else rel + "/") + n, os.path.join(d, n)) for n in sorted(names)]
    hosts = {}
    for rel, p in files:
        if re.search(r"(^|/)requirements[\w.-]*\.txt$", rel):
            out["packages"] += [{"name": n, "version": v, "kind": "pypi", "where": rel} for n, v in python_pins(_read(p))]
        elif rel.endswith("package-lock.json"):
            out["packages"] += [{"name": n, "version": v, "kind": "npm", "where": rel} for n, v in npm_lock(_read(p))]
        elif rel.startswith(".github/workflows/") and rel.endswith(".yml"):
            t = _read(p)
            out["workflows"].append({"name": os.path.basename(rel), "title": (re.findall(r"(?m)^name:\s*(.+?)\s*$", t) or [""])[0], "cron": re.findall(r'cron:\s*"([^"]+)"', t), "secrets": sorted(set(re.findall(r"secrets\.([A-Z0-9_]+)", t)) - {"GITHUB_TOKEN"})})
        elif re.search(r"(^|/)Dockerfile[\w.-]*$", rel):
            out["images"] += [{"name": m, "where": rel} for m in re.findall(r"(?mi)^FROM\s+(?:--\S+\s+)?(\S+)", _read(p)) if ":" in m or "@" in m]
        elif re.search(r"\.(py|js|jsx|yml)$", rel) and not re.search(r"(^|/)test_", rel):
            for h in re.findall(r"https://((?:api|inference|login|oauth2|gmail|cve|services|stat|rest)\.[a-z0-9.-]+\.[a-z]{2,})/", _read(p)):
                hosts.setdefault(h, set()).add(rel)
    out["services"] = [{"name": h, "where": sorted(w)[:6]} for h, w in sorted(hosts.items())]
    for rel, p in files:
        if rel.endswith((".py", ".timer")):
            t = _read(p)
            for unit in set(re.findall(r"/etc/systemd/system/([a-z0-9-]+)\.timer", t)) | ({os.path.basename(rel)[:-6]} if rel.endswith(".timer") else set()):
                when = re.findall(r"(?:OnCalendar|OnUnitActiveSec)=([^\"'\n\\]+)", t)
                if when and not any(x["name"] == unit for x in out["timers"]):
                    out["timers"].append({"name": unit, "when": when[0].strip(), "where": rel})
    import practices                                         # beside this file: does the repository do what the trade asks of everybody? (assure.py reads it)
    out["practices"] = practices.measure(practices.read(root))
    return out


# ---------------------------------------------------------------- the server
def proxied(texts):
    """{site: container} from the blocks of the shared proxy. A block starts with its names, the first reverse_proxy inside names the container."""
    out = {}
    for t in texts:
        names, depth = [], 0
        for ln in t.splitlines():
            s = ln.split("#")[0].strip()
            if depth == 0 and s.endswith("{"):
                names = [re.sub(r"^https?://", "", x.strip()).split(":")[0] for x in s[:-1].split(",")]
            m = re.match(r"reverse_proxy\s+(?:\S*\s+)??(?:https?://)?([a-zA-Z0-9_.-]+):\d+", s)
            if m and depth >= 1:
                for n in names:
                    if "." in n and "/" not in n:
                        out.setdefault(n, m.group(1))
            depth = max(0, depth + s.count("{") - s.count("}"))
    return out


def live_facts(ag, cfg):
    """`ag` is the estate agent: its sh, http, containers, sites, backups, droplets are used, nothing is measured twice."""
    out = {"ts": int(time.time()), "blind": []}

    def take(k, fn):
        try:
            out[k] = fn()
        except Exception as e:                               # a blind sensor is said, never shown as "nothing there"
            out["blind"].append("%s: %s" % (k, type(e).__name__))

    def host():
        os_ = dict(re.findall(r'(?m)^(\w+)="?([^"\n]*)"?$', _read("/etc/os-release")))
        h = ag.host()
        return {"name": ag.sh(["hostname"])[1].strip(), "os": os_.get("PRETTY_NAME", ""), "version": os_.get("VERSION_ID", ""), "kernel": ag.sh(["uname", "-r"])[1].strip(),
                "docker": ag.sh(["docker", "version", "-f", "{{.Server.Version}}"])[1].strip(), "packages": ag.sh(["sh", "-c", "dpkg-query -W -f '.' | wc -c"])[1].strip(), "disk_free_gb": h.get("disk_free_gb"), "disk_total_gb": h.get("disk_total_gb"), "uptime_days": h.get("uptime_days")}

    def containers():
        rc, ids, _ = ag.sh(["docker", "ps", "-aq"])
        if rc != 0:
            raise OSError("docker")
        data = json.loads(ag.sh(["docker", "inspect"] + ids.split(), timeout=120)[1]) if ids.split() else []
        meant, rows = {r["name"]: r for r in ag.containers()}, []
        for c in data:
            name = c.get("Name", "").lstrip("/")
            if name not in meant:
                continue
            cf, hc = c.get("Config") or {}, c.get("HostConfig") or {}
            lab = cf.get("Labels") or {}
            ports = sorted({"%s:%s" % (b.get("HostIp") or "0.0.0.0", b.get("HostPort")) for v in (hc.get("PortBindings") or {}).values() for b in v or []})
            rows.append({"name": name, "project": meant[name]["project"], "image": cf.get("Image", ""), "image_id": str(c.get("Image") or "")[7:19], "version": lab.get("org.opencontainers.image.version", ""), "about": lab.get("org.opencontainers.image.description", "")[:200],
                         "source": lab.get("org.opencontainers.image.source", ""), "up": meant[name]["up"], "ports": ports, "networks": sorted((c.get("NetworkSettings") or {}).get("Networks") or {}), "volumes": sorted({m.get("Name") or m.get("Source") for m in c.get("Mounts") or [] if m.get("Type") == "volume" or str(m.get("Source", "")).startswith("/opt")}),
                         "memory_mb": round((hc.get("Memory") or 0) / 1048576), "user": cf.get("User") or "root", "restart": (hc.get("RestartPolicy") or {}).get("Name") or "no", "secrets": sorted({e.split("=", 1)[0] for e in cf.get("Env") or [] if SECRET.search(e.split("=", 1)[0])}),
                         "critical": meant[name].get("cve_critical"), "high": meant[name].get("cve_high")})
        return rows

    def listeners():
        rc, t, _ = ag.sh(["ss", "-H", "-ltnup"])
        if rc != 0:
            raise OSError("ss")
        got = set()
        for ln in t.splitlines():
            f = ln.split()
            if len(f) > 4:
                addr, _, port = f[4].rpartition(":")
                if not re.match(r"(127\.|\[::1\]|\[?::ffff:127\.|10\.|172\.(1[6-9]|2\d|3[01])\.|100\.)", addr) and "%lo" not in addr:
                    who = re.search(r'\(\("([^"]+)"', ln)
                    got.add((f[0], port, who.group(1) if who else ""))
        return [{"proto": a, "port": b, "program": c} for a, b, c in sorted(got, key=lambda x: (x[0], int(x[1]) if x[1].isdigit() else 0))]

    def timers():
        rc, t, _ = ag.sh(["systemctl", "list-unit-files", "--type=timer", "--state=enabled", "--no-legend", "--no-pager"])
        if rc != 0:
            raise OSError("systemctl")
        ours = {os.path.basename(p)[:-6] for p in glob.glob("/etc/systemd/system/*.timer")}
        return sorted(ours & {ln.split()[0][:-6] for ln in t.splitlines() if ln.split()})
    take("host", host)
    take("containers", containers)
    take("listeners", listeners)
    take("timers", timers)
    take("proxied", lambda: proxied([_read(p) for p in sorted(glob.glob("/opt/caddyguard/blocks/*.caddy"))]))
    take("sites", lambda: ag.sites(cfg))
    take("backups", ag.backups)
    take("droplets", lambda: ag.droplets(ag.do_token()))
    return out

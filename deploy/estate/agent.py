#!/usr/bin/env python3
"""estate agent - what is true about the estate right now, measured on the droplet, for Grafana.

    agent.py --collect    every 5 minutes (estate.timer): measure, push to Loki
    agent.py --grafana    from every ship: install the dashboards, archive the old ones, PROVE each panel

WHY ITS OWN NUMBERS (operator, 23 Dec 2026: "our Grafana ... has many old projects ... must provide super
accuracy"). Two boards showed the same mixed traffic for two different sites because their panels had no
site filter, nothing showed a dead database, and the disk filled three times in a day unseen. This agent
asks docker, the kernel, the sites themselves and DigitalOcean, and writes one JSON line per subject.

A FIELD THAT COULD NOT BE MEASURED IS LEFT OUT, never written as 0. A panel without data says "no data".
Lines go straight to Loki (no file on the disk this exists to protect). Labels: job="estate" and evt only.
Read-only towards everything it measures. Root, on the host, stdlib only.
"""
import base64
import calendar
import glob
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")            # written by import_dashboard.py from estate.py
CRITFIX_STATE = "/opt/critfix/state.json"
BACKUPS = {"herkos.net": "/var/backups/cybergod-db", "crm": "/var/backups/crm-db", "tasks": "/var/backups/tasks-db"}
ARCHIVE = "/var/backups/grafana"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/127.0.0.0 Safari/537.36 cybergod-monitor/1.0")
HOURLY = os.path.join(HERE, "hourly.stamp")


def sh(args, timeout=60):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)


def http(url, data=None, headers=None, method=None, timeout=20):
    """-> (status or 0, body text). Redirects are NOT followed: a 302 is an answer of its own."""
    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    req = urllib.request.Request(url, data=data, headers=dict({"User-Agent": UA}, **(headers or {})), method=method)
    try:
        with urllib.request.build_opener(Stay).open(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (OSError, ValueError) as e:
        return 0, "%s: %s" % (type(e).__name__, e)


# ------------------------------------------------------------------------------------- measuring

def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def cpu_times():
    f = [int(x) for x in read("/proc/stat").split("\n", 1)[0].split()[1:]]
    return sum(f), f[3] + f[4]


def host():
    out = {}
    t0, i0 = cpu_times()
    time.sleep(2)
    t1, i1 = cpu_times()
    if t1 > t0:
        out["cpu_pct"] = round(100 * (1 - (i1 - i0) / (t1 - t0)), 1)
    mem = {k: int(v.split()[0]) for k, _, v in (ln.partition(":") for ln in read("/proc/meminfo").splitlines()) if v.split()}
    if mem.get("MemTotal"):
        out["mem_pct"] = round(100 * (1 - mem.get("MemAvailable", 0) / mem["MemTotal"]), 1)
    if mem.get("SwapTotal"):
        out["swap_pct"] = round(100 * (1 - mem.get("SwapFree", 0) / mem["SwapTotal"]), 1)
    d = shutil.disk_usage("/")
    out.update(disk_pct=round(100 * d.used / (d.used + d.free), 1), disk_free_gb=round(d.free / 1e9, 2),
               disk_total_gb=round(d.total / 1e9, 1))
    st = os.statvfs("/")
    if st.f_files:
        out["inode_pct"] = round(100 * (1 - st.f_ffree / st.f_files), 1)
    out["load1"] = float(read("/proc/loadavg").split()[0])
    out["uptime_days"] = round(float(read("/proc/uptime").split()[0]) / 86400, 2)
    out["reboot_needed"] = int(os.path.exists("/var/run/reboot-required"))
    return out


def _bytes(text):
    m = re.match(r"([\d.]+)\s*([kKMGT]?i?)B", text.strip())
    if not m:
        return None
    p = {"": 0, "k": 1, "m": 2, "g": 3, "t": 4}[m.group(2)[:1].lower()]
    return float(m.group(1)) * (1024 if m.group(2).endswith("i") else 1000) ** p


def containers():
    """One row per container that is meant to run. A finished one-shot job (no restart policy, exit 0) is
    not an outage and is left out; so is a stack that is stopped as a whole."""
    rc, out, _ = sh(["docker", "ps", "-aq"])
    ids = out.split()
    if rc != 0 or not ids:
        return []
    rc, out, _ = sh(["docker", "inspect"] + ids, timeout=120)
    try:
        data = json.loads(out)
    except ValueError:
        return []
    stats = {}
    rc, out, _ = sh(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}|{{.MemPerc}}"], 90)
    for ln in out.splitlines() if rc == 0 else []:
        p = ln.split("|")
        if len(p) == 4:
            stats[p[0]] = p
    left = json_file(CRITFIX_STATE).get("cves") or {}
    proj = lambda c: ((c.get("Config") or {}).get("Labels") or {}).get("com.docker.compose.project", "")
    alive = {proj(c) for c in data if (c.get("State") or {}).get("Running")}
    rows = []
    for c in data:
        s, name = c.get("State") or {}, c.get("Name", "").lstrip("/")
        policy = ((c.get("HostConfig") or {}).get("RestartPolicy") or {}).get("Name") or "no"
        if not s.get("Running") and (proj(c) not in alive or (policy == "no" and s.get("ExitCode") == 0)):
            continue
        health = (s.get("Health") or {}).get("Status", "")
        r = {"name": name, "project": proj(c) or "(none)", "image": (c.get("Config") or {}).get("Image", ""),
             "state": health or s.get("Status", ""),
             "up": int(bool(s.get("Running")) and not s.get("Restarting") and health != "unhealthy"),
             "restarts": c.get("RestartCount") or 0, "oom": int(bool(s.get("OOMKilled")))}
        try:
            r["age_h"] = round((time.time() - calendar.timegm(time.strptime(s.get("StartedAt", "")[:19], "%Y-%m-%dT%H:%M:%S"))) / 3600, 1)
        except ValueError:
            pass
        if name in stats:
            _, cpu, use, pct = stats[name]
            used = _bytes(use.split("/")[0])
            for k, v in (("cpu_pct", cpu), ("mem_pct", pct)):
                try:
                    r[k] = float(v.strip().rstrip("%"))
                except ValueError:
                    pass
            if used is not None:
                r["mem_mb"] = round(used / 1048576, 1)
        if name in left:
            r["cve_critical"], r["cve_high"] = left[name]["critical"], left[name]["high"]
        rows.append(r)
    return rows


def json_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def tls_days(name):
    try:
        with socket.create_connection((name, 443), timeout=10) as s:
            ctx = ssl.create_default_context()
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            with ctx.wrap_socket(s, server_hostname=name) as t:
                return round((ssl.cert_time_to_seconds(t.getpeercert()["notAfter"]) - time.time()) / 86400, 1)
    except (OSError, ValueError, KeyError):
        return None


def sites(cfg):
    rows = []
    for s in cfg.get("sites", []):
        t0 = time.time()
        code, _ = http(s["url"])
        r = {"site": s["name"], "code": code, "up": int(str(code) in s["ok"]), "ms": int((time.time() - t0) * 1000)}
        days = tls_days(s["url"].split("/")[2])
        if days is not None:
            r["tls_days"] = days
        rows.append(r)
    return rows


def backups():
    rows = []
    for name, d in BACKUPS.items():
        files = [os.path.join(d, f) for f in (os.listdir(d) if os.path.isdir(d) else [])
                 if not f.endswith((".json", ".sha256"))]
        if files:                                          # none: no line, the panel says "no data"
            new = max(files, key=os.path.getmtime)
            rows.append({"what": name, "age_h": round((time.time() - os.path.getmtime(new)) / 3600, 1),
                         "mb": round(os.path.getsize(new) / 1e6, 2)})
    return rows


def security():
    out = {}
    rc, log, _ = sh(["journalctl", "-t", "sshd", "-t", "sshd-session", "--since", "-1h", "--no-pager", "-o", "cat"], 60)
    if rc == 0:
        bad = [ln for ln in log.splitlines() if re.search(r"Failed password|Invalid user|authentication failure", ln)]
        out["ssh_failed_1h"] = len(bad)
        out["ssh_ok_1h"] = sum(1 for ln in log.splitlines() if ln.startswith("Accepted "))
        out["ssh_failed_ips_1h"] = len(set(re.findall(r"from (\S+)", "\n".join(bad))))
    rc, sim, _ = sh(["apt-get", "-s", "-o", "Debug::NoLocking=true", "upgrade"], 120)
    if rc == 0:
        inst = [ln for ln in sim.splitlines() if ln.startswith("Inst ")]
        out["packages_pending"] = len(inst)
        out["security_pending"] = sum("-security" in ln for ln in inst)
    return out


def droplets(token):
    """Every droplet of the account, as DigitalOcean measures it from outside (its monitoring API)."""
    if not token:
        return []
    h = {"Authorization": "Bearer " + token}
    code, body = http("https://api.digitalocean.com/v2/droplets?per_page=200", headers=h)
    if code != 200:
        print("estate: DigitalOcean answered %s for the droplet list" % code)
        return []
    now, rows = int(time.time()), []

    def last(metric, did):
        code, body = http("https://api.digitalocean.com/v2/monitoring/metrics/droplet/%s?host_id=%s&start=%d&end=%d"
                          % (metric, did, now - 1200, now), headers=h)
        try:
            res = json.loads(body)["data"]["result"] if code == 200 else []
        except (ValueError, KeyError, TypeError):
            res = []
        res = [r for r in res if r.get("metric", {}).get("mountpoint", "/") == "/" and r.get("values")]
        return float(res[0]["values"][-1][1]) if res else None
    for d in json.loads(body).get("droplets", []):
        r = {"droplet": d["name"], "active": int(d.get("status") == "active")}
        for key, free, total in (("disk_pct", "filesystem_free", "filesystem_size"),
                                 ("mem_pct", "memory_available", "memory_total")):
            f, t = last(free, d["id"]), last(total, d["id"])
            if f is not None and t:
                r[key] = round(100 * (1 - f / t), 1)
        rows.append(r)
    return rows


def disk_use():
    rows = []
    paths = [p for g in ("/var/lib/docker/*", "/var/lib/containerd", "/var/log", "/var/backups", "/var/lib/critfix",
                         "/opt", "/usr", "/home", "/root", "/tmp", "/var/cache", "/swap*") for p in glob.glob(g)]
    rc, out, _ = sh(["ionice", "-c3", "nice", "-n19", "du", "-xsk"] + paths, 900)
    for ln in out.splitlines():
        kb, _, p = ln.partition("\t")
        if kb.isdigit() and int(kb) > 50000:
            rows.append({"path": p, "gb": round(int(kb) / 1e6, 2)})
    vols = glob.glob("/var/lib/docker/volumes/*/_data")
    rc, out, _ = sh(["ionice", "-c3", "nice", "-n19", "du", "-xsk"] + vols, 900) if vols else (1, "", "")
    for ln in out.splitlines():
        kb, _, p = ln.partition("\t")
        if kb.isdigit() and int(kb) > 50000:
            rows.append({"path": "volume " + p.split("/")[-2], "gb": round(int(kb) / 1e6, 2)})
    return rows


# ------------------------------------------------------------------------------------------- Loki

def container_url(service, port):
    """http://ip:port of a compose service beside the shared proxy, asked of docker, never assumed."""
    rc, out, _ = sh(["docker", "ps", "--filter", "label=com.docker.compose.project=videodead",
                     "--filter", "label=com.docker.compose.service=" + service, "--format", "{{.Names}}"])
    name = out.split()[0] if rc == 0 and out.split() else ""
    if not name:
        return "", ""
    rc, out, _ = sh(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", name])
    ips = out.split()
    return name, "http://%s:%d" % (ips[0], port) if ips else ""


def push(loki, rows):
    """[(evt, dict)] -> one stream per evt. -> '' or the error."""
    now, streams = time.time_ns(), {}
    for i, (evt, row) in enumerate(rows):
        streams.setdefault(evt, []).append([str(now + i), json.dumps(row, separators=(",", ":"))])
    body = {"streams": [{"stream": {"job": "estate", "evt": e}, "values": v} for e, v in streams.items()]}
    code, text = http(loki + "/loki/api/v1/push", json.dumps(body).encode(), {"Content-Type": "application/json"}, "POST")
    return "" if code == 204 else "Loki answered %s: %s" % (code, text[:200])


def query(loki, expr, retries=1):
    """Instant query -> (error, number of series or lines)."""
    from urllib.parse import urlencode
    path = "/loki/api/v1/query?" + urlencode({"query": expr, "limit": 5})
    for i in range(retries):
        code, text = http(loki + path, timeout=60)
        if code == 400 and "log queries are not supported" in text:       # a log panel needs a range
            code, text = http(loki + "/loki/api/v1/query_range?" + urlencode(
                {"query": expr, "limit": 5, "start": time.time_ns() - 86400 * 10**9, "end": time.time_ns()}), timeout=60)
        if code == 200:
            return "", len(json.loads(text)["data"]["result"])
        if code not in (0, 429, 500, 502, 503, 504):
            break
        time.sleep(3)
    return "%s %s" % (code, text.strip()[:160]), 0


def do_token():
    rc, out, _ = sh(["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", "colt-web"])
    return next((ln.split("=", 1)[1].strip() for ln in out.splitlines() if ln.startswith("DO_API_TOKEN=")), "")


def cmdb_out(cfg):
    """The two halves of the CMDB into the web app's own volume, where app/cmdb.py puts them together (cmdb.py beside this file)."""
    import cmdb
    sent = {}
    for name, data in (("code.json", json_file(os.path.join(HERE, "code.json"))), ("live.json", cmdb.live_facts(sys.modules[__name__], cfg))):
        if not data:
            continue
        p = subprocess.run(["docker", "exec", "-i", "colt-web", "python3", "-c", PUT, name], input=json.dumps(data).encode(), capture_output=True, timeout=60)
        sent[name.split(".")[0]] = int(p.returncode == 0)
    return sent


# Written only when it is new: the time of code.json says when a release came.
PUT = ("import os,sys;d='/data/cmdb';os.makedirs(d,exist_ok=True);p=os.path.join(d,sys.argv[1]);b=sys.stdin.buffer.read()\n"
       "if not os.path.exists(p) or open(p,'rb').read()!=b:\n open(p+'.tmp','wb').write(b);os.replace(p+'.tmp',p)")


# ------------------------------------------------------------------------------------------- memory: the warning BEFORE
# 26 to 31 Dec 2026 the memory jumped by about 1 GB in half a minute, several times a day, and once 175 MB were left. Prometheus
# had every jump, nobody was told, and on 1 Jan 2027 the next one took the server down. A look every 5 minutes does not see a
# jump of 30 seconds, so this asks Prometheus, which looks every 30 seconds.
MEM_TOLD = os.path.join(HERE, "memory_told.json")
JUMP_MB, FLOOR_MB, GROW_MB, QUIET_S = 450, 400, 250, 6 * 3600


def prom(url, expr):
    """-> [(labels, number)] or None when Prometheus did not answer."""
    from urllib.parse import quote
    code, text = http(url + "/api/v1/query?query=" + quote(expr), timeout=20)
    try:
        return [(r["metric"], float(r["value"][1])) for r in json.loads(text)["data"]["result"]] if code == 200 else None
    except (ValueError, KeyError, TypeError):
        return None


def memory_facts(url):
    use = "(container_memory_rss{name!=''}+container_memory_swap{name!=''})"
    got = {"jump": prom(url, "max_over_time((node_memory_AnonPages_bytes - node_memory_AnonPages_bytes offset 1m)[6m:30s])/1048576"),
           "least": prom(url, "min_over_time(node_memory_MemAvailable_bytes[6m])/1048576"),
           "swap": prom(url, "node_memory_SwapFree_bytes/1048576"),
           "grew": prom(url, "topk(1, max_over_time(%s[6m:30s]) - min_over_time(%s[6m:30s]))/1048576" % (use, use))}
    out = {k: round(got[k][0][1]) for k in ("jump", "least", "swap") if got[k]}
    if got["grew"]:
        out.update(who=got["grew"][0][0].get("name", "?"), grew=round(got["grew"][0][1]))
    return out


def memory_alarm(f, told, now):
    """-> (kind, words) or ("", ""). Pure. One kind speaks once in 6 hours: a warning that comes all day is not read."""
    if "least" in f and f["least"] < FLOOR_MB:
        kind, words = "floor", "Only %d MB of memory were left on the production server." % f["least"]
    elif f.get("jump", 0) >= JUMP_MB:
        kind, words = "jump", "The memory of the production server jumped by %d MB in one minute. It did not fall over this time." % f["jump"]
    else:
        return "", ""
    if now - float(told.get(kind) or 0) < QUIET_S:
        return "", ""
    if f.get("grew", 0) >= GROW_MB:
        words += " It was %s: plus %d MB." % (f["who"], f["grew"])
    return kind, "MEMORY WARNING\n%s\nFree swap: %s MB. Look at Grafana, board 2 and 3, now: the next jump can stop all sites." % (words, f.get("swap", "?"))


def tell_him(text):
    """Through colt-web, the one home of the bot's key. The text goes over stdin."""
    try:
        p = subprocess.run(["docker", "exec", "-i", "colt-web", "python3", "-c", "import sys; from app import notify; sys.exit(0 if notify.telegram(sys.stdin.read()) else 1)"],
                           input=text.encode(), capture_output=True, timeout=60)
        return p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def memory():
    name, url = container_url("prometheus", 9090)
    f = memory_facts(url) if url else {}
    if "least" not in f:
        raise RuntimeError("Prometheus did not answer")
    told = json_file(MEM_TOLD)
    kind, words = memory_alarm(f, told, time.time())
    if kind and tell_him(words):                     # written down only when it arrived
        told[kind] = time.time()
        with open(MEM_TOLD + ".new", "w") as fh:
            json.dump(told, fh)
        os.replace(MEM_TOLD + ".new", MEM_TOLD)
    return dict(f, alarm=kind)


def collect():
    cfg, rows = json_file(CONFIG), []

    def take(evt, fn):
        try:
            got = fn()
            rows.extend((evt, r) for r in (got if isinstance(got, list) else [got]) if r)
        except Exception as e:                       # one blind sensor never blinds the others, and says so
            print("estate: %s not measured (%s: %s)" % (evt, type(e).__name__, e))
            rows.append(("blind", {"sensor": evt, "why": "%s: %s" % (type(e).__name__, str(e)[:150])}))
    take("host", host)
    take("container", containers)
    take("memory", memory)
    take("site", lambda: sites(cfg))
    take("backup", backups)
    take("security", security)
    take("droplet", lambda: droplets(do_token()))
    if not os.path.exists(HOURLY) or time.time() - os.path.getmtime(HOURLY) > 3500:
        take("disk_use", disk_use)
        take("cmdb", lambda: cmdb_out(cfg))
        open(HOURLY, "w").close()
    name, loki = container_url("loki", 3100)
    err = push(loki, rows) if loki else "no Loki container found"
    counts = {}
    for e, _ in rows:
        counts[e] = counts.get(e, 0) + 1
    print("estate: %s | %s" % (" ".join("%s=%d" % kv for kv in sorted(counts.items())), err or "sent to " + name))
    return 1 if err else 0


# ---------------------------------------------------------------------------------------- Grafana

class Grafana:
    """Its own API, with the admin login the container already holds. Nothing new is minted or printed."""

    def __init__(self):
        self.name, url = container_url("grafana", 3000)
        self.error, self.base = "" if url else "no Grafana container found", ""
        rc, out, _ = sh(["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", self.name]) if url else (1, "", "")
        env = dict(ln.split("=", 1) for ln in out.splitlines() if "=" in ln)
        pw = env.get("GF_SECURITY_ADMIN_PASSWORD", "")
        if not pw and env.get("GF_SECURITY_ADMIN_PASSWORD__FILE"):
            pw = sh(["docker", "exec", self.name, "cat", env["GF_SECURITY_ADMIN_PASSWORD__FILE"]])[1].strip()
        login = "%s:%s" % (env.get("GF_SECURITY_ADMIN_USER") or "admin", pw or "admin")
        self.h = {"Authorization": "Basic " + base64.b64encode(login.encode()).decode(), "Content-Type": "application/json"}
        codes = []
        for prefix in ("/observe", "") if url else ():
            code, body = http(url + prefix + "/api/org", headers=self.h)
            codes.append(code)
            if code == 200 and body.lstrip().startswith("{"):
                self.base = url + prefix
                break
        if url and not self.base:
            self.error = "Grafana refused its own admin login (HTTP %s)" % ", ".join(map(str, codes))

    def call(self, method, path, body=None):
        code, text = http(self.base + path, json.dumps(body).encode() if body is not None else None, self.h, method, 60)
        try:
            return code, json.loads(text)
        except ValueError:
            return code, text


def concrete(expr, hours=24):
    """The query a panel really sends, with Grafana's variables filled in."""
    return (expr.replace("$__range", "%dh" % hours).replace("$__interval", "10m").replace("$__auto", "10m"))


def provisioned_file(name, uid):
    """The host file a provisioned dashboard comes from: Grafana refuses to move those itself."""
    rc, out, _ = sh(["docker", "inspect", "-f", "{{range .Mounts}}{{println .Source}}{{end}}", name])
    for root in out.split("\n"):
        files = [root] if root.endswith(".json") and os.path.isfile(root) else \
            [os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f.endswith(".json")] if os.path.isdir(root) else []
        for p in files:
            d = json_file(p)
            if (d.get("dashboard") or d).get("uid") == uid:
                return p
    return ""


def grafana():
    sys.path.insert(0, HERE)
    import boards
    g = Grafana()
    if g.error:
        print("[X] " + g.error)
        return 1
    code, ds = g.call("GET", "/api/datasources")
    loki_uid = next((d["uid"] for d in ds if d.get("type") == "loki"), "") if code == 200 else ""
    _, loki = container_url("loki", 3100)
    if not loki_uid or not loki:
        print("[X] Grafana has no Loki data source (HTTP %s)" % code)
        return 1
    for uid, title in ((boards.FOLDER, "Herkos estate"), (boards.OLD_FOLDER, "Archive - old projects")):
        code, _ = g.call("GET", "/api/folders/" + uid)
        if code != 200:
            g.call("POST", "/api/folders", {"uid": uid, "title": title})
    mine, bad = boards.build(loki_uid, json_file(CONFIG)), []
    for d in mine:
        code, res = g.call("POST", "/api/dashboards/db", {"dashboard": boards.for_grafana(d), "folderUid": boards.FOLDER,
                                                         "overwrite": True, "message": "ship.py"})
        if code != 200:
            bad.append("%s was refused (HTTP %s %s)" % (d["title"], code, str(res)[:160]))
    # EVERYTHING ELSE IS OLD: exported first, then moved to the archive folder. Nothing is deleted.
    keep = {d["uid"] for d in mine}
    code, found = g.call("GET", "/api/search?type=dash-db&limit=5000")
    stamp, moved, stuck = time.strftime("%Y%m%d-%H%M%S"), [], []
    for x in found if code == 200 else []:
        if x["uid"] in keep or x.get("folderUid") == boards.OLD_FOLDER:
            continue
        code, full = g.call("GET", "/api/dashboards/uid/" + x["uid"])
        if code != 200:
            stuck.append("%s (could not be exported)" % x["title"])
            continue
        os.makedirs(os.path.join(ARCHIVE, stamp), mode=0o700, exist_ok=True)
        with open(os.path.join(ARCHIVE, stamp, re.sub(r"[^\w.-]", "_", x["uid"]) + ".json"), "w", encoding="utf-8") as fh:
            json.dump(full, fh)
        dash = dict(full["dashboard"], id=None)
        if full.get("meta", {}).get("provisioned"):
            src = provisioned_file(g.name, x["uid"])
            if not src:
                stuck.append("%s (comes from a file I cannot find)" % x["title"])
                continue
            shutil.move(src, os.path.join(ARCHIVE, stamp, "file-" + os.path.basename(src)))
            dash["uid"] = "old-" + hashlib.sha256(x["uid"].encode()).hexdigest()[:16]
        code, res = g.call("POST", "/api/dashboards/db", {"dashboard": dash, "folderUid": boards.OLD_FOLDER,
                                                         "overwrite": True, "message": "archived by ship.py"})
        (moved if code == 200 else stuck).append(x["title"] if code == 200 else "%s (HTTP %s)" % (x["title"], code))
    g.call("PATCH", "/api/org/preferences", {"homeDashboardUID": boards.HOME})
    print("boards installed: %d" % (len(mine) - len(bad)))
    for d in mine:
        print("   %s" % d["title"])
    print("old boards moved to the archive folder: %d%s" % (len(moved), " (copies in %s/%s)" % (ARCHIVE, stamp) if moved else ""))
    for t in sorted(moved):
        print("   " + t)
    for t in stuck:
        print("   [!] still in the list: " + t)

    # PROOF: every query of every panel, against the real data, now.
    asked = empty = 0
    for d in mine:
        for title, expr, must in boards.queries(d):
            asked += 1
            err, n = query(loki, concrete(expr), retries=3)
            if err:
                bad.append("%s / %s: the query fails: %s" % (d["title"], title, err))
            elif n == 0 and must:
                bad.append("%s / %s: NO DATA" % (d["title"], title))
            elif n == 0:
                empty += 1
                print("   nothing in the last 24 h (can be true): %s / %s" % (d["title"], title))
    print("panel queries run against the real data: %d, failed or blind: %d, empty: %d" % (asked, len(bad), empty))
    for b in bad:
        print("[X] " + b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(grafana() if "--grafana" in sys.argv else collect())

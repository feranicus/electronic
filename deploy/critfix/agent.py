"""deploy/critfix/agent.py - every CRITICAL in a running container, fixed on the droplet.

Installed at /opt/critfix/agent.py by critfix.py (which ship.py runs after every release).

    python3 /opt/critfix/agent.py --fix        measure, remedy, swap, verify (ship.py, once per ship)
    python3 /opt/critfix/agent.py --reassert   no scans: put back any remedy a stack's own deploy
                                               reverted (critfix.timer, hourly)
    python3 /opt/critfix/agent.py --status     print what is overridden and why

Operator, 22 Dec 2026: "create a ship.py to take care of all the critical issues ... all critical
issues must be updated/fixed ... do not move anything from it to next". That instruction is the
authority for touching stacks this repo used to leave alone (VideoDead's caddy/loki/grafana,
joplin). docs/decisions/2026-12-critfix.md records it.

MEASURE, THEN ACT, THEN MEASURE AGAIN. Nothing here trusts a tag name: every candidate image is
pulled and scanned with trivy BEFORE any container is touched, a swap happens only when the new
image has fewer CRITICAL findings, and the container is health-checked after the swap and rolled
back to the exact previous image (re-tagged before any pull) when it does not come up.

THE REMEDIES, in the order they are tried for one container:
  1. a newer image of the same thing (CANDIDATES; same major version only)
  2. a DERIVED image on top of the best candidate: OS packages upgraded (apk / apt) and Node
     packages replaced in place with the fixed release from npm (same major), exactly the
     packages trivy named and nothing else
  3. a REPLACEMENT the operator's rules allow: promtail (end of life, Go stdlib) -> Grafana Alloy
     with the config converted by Alloy's own converter; Debian postgres (libxml2 CVE-2026-6653,
     <no-dsa> in Debian) -> the same PostgreSQL major on Alpine, by dump and restore into a NEW
     volume (the old one is never written to)
  4. RETIREMENT for a service the operator already retired (videodead-api: its domain is gone)

HOW A SWAP IS MADE WITHOUT EDITING ANYBODY'S FILES. Every container here belongs to a compose
project. The swap is a compose OVERRIDE file (/opt/critfix/overrides/<project>.yml) applied with
the project's own files, so the original compose files are untouched and a revert is deleting one
service from one override. Our own agents (tasks, crm) include the override when it exists; for
stacks whose own deploys do not, critfix.timer re-applies it hourly.

colt-stack is NOT handled here: colt-web, cassandra and colttechbot are built and scanned by the
pipeline (CRITICAL stops promotion), so their fix lives in their Dockerfiles, not on the box.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

BASE = os.environ.get("CRITFIX_DIR", "/opt/critfix")
OVR_DIR = os.path.join(BASE, "overrides")
STATE = os.path.join(BASE, "state.json")
WORK = os.path.join(BASE, "work")
BACKUPS = os.environ.get("CRITFIX_BACKUPS", "/var/lib/critfix")
CVEWATCH_REPORTS = "/var/lib/cvewatch/reports"
MEM_FLOOR_MB = 500
# WHAT "FIXED" MEANS. Operator, 22 Dec 2026, the daily run: "solve in one go all Critical and High".
# The pipeline gate still stops promotion on CRITICAL only; this agent remedies both.
SEVERITIES = tuple(s.strip() for s in os.environ.get("CRITFIX_SEVERITY", "CRITICAL,HIGH").split(",") if s.strip())
SCAN_TIMEOUT_S = 900

# Projects whose images the PIPELINE builds and gates. Never swapped here.
PIPELINE_PROJECTS = {"colt-stack"}

# Newer images of the same thing, best first. Keys match the image reference exactly, then the
# repository. SAME MAJOR ONLY: a major upgrade of a database or a log store is a migration, and
# the two that need one (Debian postgres, promtail) are named in SPECIAL instead.
CANDIDATES = {
    "postgres:16-alpine": ["postgres:16.16-alpine3.25"],
    "grafana/loki": ["grafana/loki:3.6.24"],
    "gcr.io/cadvisor/cadvisor": ["ghcr.io/google/cadvisor:latest", "gcr.io/cadvisor/cadvisor:latest"],
}
ALLOY_IMAGE = "grafana/alloy:v1.23.0"
PG_ALPINE = {"16": "postgres:16.16-alpine3.25"}
NPM_FETCH_IMAGE = "node:22-alpine"

# Replacements and retirements, matched on the repository (or the service, for retirement).
SPECIAL_REPO = {"grafana/promtail": "alloy", "postgres": "pgmigrate"}
RETIRE_SERVICES = {("videodead", "api"): "VideoDead's domain was retired in Dec 2026; this API serves nothing"}

# Containers whose death takes every public site down. They get an HTTP probe after a swap.
EDGE_PROBE_HOSTS = ("herkos.net", "jobhw.org", "s4biz.io")


# ------------------------------------------------------------------------------------------ util

def log(msg):
    print(msg, flush=True)


def sh(args, timeout=300, input=None, env=None):
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout, input=input, env=env)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after %ss" % timeout
    except OSError as e:
        return 127, "", str(e)


def _nice(args):
    return ["nice", "-n", "19", "ionice", "-c3"] + list(args)


def slug(s):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)[:120]


def mem_available_mb():
    try:
        with open("/proc/meminfo") as fh:
            for ln in fh:
                if ln.startswith("MemAvailable:"):
                    return int(ln.split()[1]) // 1024
    except OSError:
        pass
    return -1


def repo_of(ref):
    """'grafana/loki:3.0.0' -> 'grafana/loki'; 'ghcr.io/x/y:1@sha256:..' -> 'ghcr.io/x/y'."""
    r = ref.split("@", 1)[0]
    last = r.rsplit("/", 1)[-1]
    if ":" in last:
        r = r[: len(r) - len(last)] + last.split(":", 1)[0]
    return r


def tag_of(ref):
    last = ref.split("@", 1)[0].rsplit("/", 1)[-1]
    return last.split(":", 1)[1] if ":" in last else "latest"


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    os.replace(path + ".tmp", path)


# ------------------------------------------------------------------------------- docker facts

def containers():
    rc, out, _ = sh(["docker", "ps", "-q"])
    ids = out.split()
    if rc != 0 or not ids:
        return []
    rc, out, _ = sh(["docker", "inspect"] + ids, timeout=120)
    try:
        data = json.loads(out)
    except ValueError:
        return []
    res = []
    for c in data:
        lab = (c.get("Config") or {}).get("Labels") or {}
        res.append({
            "name": c.get("Name", "").lstrip("/"),
            "ref": (c.get("Config") or {}).get("Image", ""),
            "image_id": c.get("Image", ""),
            "project": lab.get("com.docker.compose.project", ""),
            "service": lab.get("com.docker.compose.service", ""),
            "workdir": lab.get("com.docker.compose.project.working_dir", ""),
            "files": [f for f in lab.get("com.docker.compose.project.config_files", "").split(",") if f],
            "has_health": bool(((c.get("Config") or {}).get("Healthcheck") or {}).get("Test")),
            "env": (c.get("Config") or {}).get("Env") or [],
            "cmd": (c.get("Config") or {}).get("Cmd") or [],
            "mounts": c.get("Mounts") or [],
            "user": (c.get("Config") or {}).get("User", ""),
        })
    return res


def image_id(ref):
    rc, out, _ = sh(["docker", "image", "inspect", "-f", "{{.Id}}", ref])
    return out.strip() if rc == 0 else ""


def pull(ref):
    """Anonymous pull (a stale registry login answers 'denied' for public images)."""
    cfg = tempfile.mkdtemp(prefix="critfix-docker-")
    try:
        with open(os.path.join(cfg, "config.json"), "w") as fh:
            fh.write("{}")
        rc, out, err = sh(["docker", "pull", "--quiet", ref], timeout=1200, env=dict(os.environ, DOCKER_CONFIG=cfg))
        return rc == 0, (err or out).strip()[-200:]
    finally:
        shutil.rmtree(cfg, ignore_errors=True)


# ------------------------------------------------------------------------------- measurement

def criticals(report):
    """Trivy JSON -> list of CRITICAL findings, every status (an unfixed CRITICAL still counts)."""
    out = []
    for res in (report or {}).get("Results") or []:
        for v in res.get("Vulnerabilities") or []:
            if v.get("Severity") not in SEVERITIES:
                continue
            out.append({"id": v.get("VulnerabilityID"), "pkg": v.get("PkgName"), "severity": v.get("Severity"),
                        "installed": v.get("InstalledVersion", ""), "fixed": v.get("FixedVersion", ""),
                        "status": v.get("Status", ""), "class": res.get("Class", ""),
                        "type": res.get("Type", ""), "path": v.get("PkgPath", "") or ""})
    return out


def scan(ref):
    """-> (criticals, blind). The image must exist locally."""
    mem = mem_available_mb()
    if 0 <= mem < MEM_FLOOR_MB:
        return None, "skipped: %d MB available, under %d" % (mem, MEM_FLOOR_MB)
    rc, out, err = sh(_nice(["trivy", "image", "--quiet", "--scanners", "vuln", "--severity", ",".join(SEVERITIES),
                             "--parallel", "1", "--format", "json", "--timeout", "%ds" % (SCAN_TIMEOUT_S - 60),
                             ref]), timeout=SCAN_TIMEOUT_S)
    if rc != 0:
        lines = (err or out).strip().splitlines()
        return None, "trivy rc %d: %s" % (rc, lines[-1][:200] if lines else "no output")
    try:
        return criticals(json.loads(out)), ""
    except ValueError as e:
        return None, "unreadable trivy output: %s" % e


def current_criticals(c):
    """The running image's findings: cvewatch's report from this ship when it exists, else a scan."""
    rep = load_json(os.path.join(CVEWATCH_REPORTS, slug(c["ref"]) + ".json"), None)
    if rep is not None:
        return criticals(rep), ""
    return scan(c["ref"])


def os_family(report_or_crits):
    for f in report_or_crits:
        if f.get("class") == "os-pkgs" and f.get("type"):
            return f["type"]
    return ""


# ---------------------------------------------------------------------------- derived images

def pick_fixed(installed, fixed):
    """'7.1.0, 6.0.7' for installed 7.0.6 -> '7.1.0' (same major; never a major jump)."""
    opts = [x.strip() for x in (fixed or "").split(",") if x.strip()]
    major = (installed or "").split(".")[0]
    same = [o for o in opts if o.split(".")[0] == major]
    return same[0] if same else ""


def derive_plan(crits):
    """-> (os_family, [os packages], [(name, version, dir)], [unpatchable findings])."""
    fam, os_pkgs, npm, rest = "", [], [], []
    for f in crits:
        if f["class"] == "os-pkgs" and f["fixed"] and f["type"] in ("alpine", "debian", "ubuntu"):
            fam = f["type"]
            if f["pkg"] not in os_pkgs:
                os_pkgs.append(f["pkg"])
        elif f["type"] == "gobinary" and f["path"].rstrip("/").endswith("bin/gosu"):
            # gosu is a Go binary, so its stdlib CVEs only leave with the binary. The official
            # Postgres image itself ships su-exec as gosu's stand-in ("backwards compatibility");
            # same CLI (`gosu user cmd`), C, no Go runtime. Used only on Alpine images.
            if "gosu" not in os_pkgs:
                os_pkgs.append("gosu")
        elif f["type"] == "node-pkg" and f["path"].endswith("package.json"):
            ver = pick_fixed(f["installed"], f["fixed"])
            d = "/" + os.path.dirname(f["path"]).lstrip("/")
            if ver and (f["pkg"], ver, d) not in npm:
                npm.append((f["pkg"], ver, d))
            elif not ver:
                rest.append(f)
        else:
            rest.append(f)
    return fam, os_pkgs, npm, rest


def dockerfile_for(base, fam, os_pkgs, npm, user):
    lines = []
    if npm:
        lines += ["FROM %s AS npmfetch" % NPM_FETCH_IMAGE, "WORKDIR /p",
                  "RUN npm pack --silent " + " ".join("%s@%s" % (n, v) for n, v, _ in sorted(set((n, v, "") for n, v, _ in npm)))]
    lines += ["FROM %s" % base, "USER root"]
    swap_gosu = "gosu" in os_pkgs
    os_pkgs = [p for p in os_pkgs if p != "gosu"]
    if swap_gosu:
        lines.append("RUN apk add --no-cache su-exec && rm -f /usr/local/bin/gosu "
                     "&& ln -s /sbin/su-exec /usr/local/bin/gosu && gosu nobody true")
    if os_pkgs and fam == "alpine":
        lines.append("RUN apk upgrade --no-cache " + " ".join(sorted(os_pkgs)))
    elif os_pkgs:
        lines.append("RUN apt-get update && apt-get install -y --only-upgrade --no-install-recommends "
                     + " ".join(sorted(os_pkgs)) + " && rm -rf /var/lib/apt/lists/*")
    if npm:
        lines.append("COPY --from=npmfetch /p /tmp/critfix-npm")
        steps = []
        for n, v, d in npm:
            tgz = "/tmp/critfix-npm/%s-%s.tgz" % (n.lstrip("@").replace("/", "-"), v)
            steps.append("rm -rf '%s' && mkdir -p '%s' && tar xzf '%s' -C '%s' --strip-components=1"
                         % (d, d, tgz, d))
        lines.append("RUN set -e; " + "; ".join(steps) + "; rm -rf /tmp/critfix-npm")
    lines.append("USER %s" % (user or "root"))
    return "\n".join(lines) + "\n"


def derive(base, crits, user):
    """Build critfix/<repo>:<hash> on top of base. -> (ref, note) or ("", why)."""
    fam, os_pkgs, npm, _ = derive_plan(crits)
    if not os_pkgs and not npm:
        return "", "nothing patchable in place (Go binaries or unfixed packages)"
    df = dockerfile_for(base, fam, os_pkgs, npm, user)
    tag = "critfix/%s:%s" % (slug(repo_of(base)).lower().replace(".", "-")[:60],
                             hashlib.sha256((image_id(base) + df).encode()).hexdigest()[:12])
    if image_id(tag):
        return tag, "derived image already built"
    d = tempfile.mkdtemp(prefix="critfix-build-", dir=WORK if os.path.isdir(WORK) else None)
    try:
        with open(os.path.join(d, "Dockerfile"), "w") as fh:
            fh.write(df)
        rc, out, err = sh(_nice(["docker", "build", "--pull=false", "-t", tag, d]), timeout=1800)
        if rc != 0:
            lines = [ln for ln in (err or out).splitlines() if ln.strip()]
            return "", "derived build failed: %s" % (lines[-1][:200] if lines else "rc %d" % rc)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return tag, "derived: %d OS package(s), %d npm package(s)" % (len(os_pkgs), len(npm))


# ------------------------------------------------------------------------- overrides and swaps

def ovr_path(project):
    return os.path.join(OVR_DIR, "%s.yml" % project)


def read_ovr(project):
    return load_json(ovr_path(project), {"services": {}, "volumes": {}})


def write_ovr(project, data):
    """JSON is YAML; compose reads it. Empty services -> the file is removed."""
    data.setdefault("volumes", {})
    if not data.get("services"):
        try:
            os.remove(ovr_path(project))
        except FileNotFoundError:
            pass
        return
    if not data["volumes"]:
        data = {"services": data["services"]}
    save_json(ovr_path(project), data)


def compose_up(c, service=None):
    svc = service or c["service"]
    args = ["docker", "compose", "-p", c["project"]]
    if c["workdir"]:
        args += ["--project-directory", c["workdir"]]
    for f in c["files"]:
        args += ["-f", f]
    if os.path.exists(ovr_path(c["project"])):
        args += ["-f", ovr_path(c["project"])]
    args += ["up", "-d", "--no-deps", "--no-build", "--pull", "never", svc]
    return sh(args, timeout=600)


def healthy(name, has_health, wait=150):
    end = time.time() + wait
    seen_running = 0
    while time.time() < end:
        rc, out, _ = sh(["docker", "inspect", "-f", "{{.State.Status}}|{{.RestartCount}}|"
                         "{{if .State.Health}}{{.State.Health.Status}}{{end}}", name])
        if rc == 0:
            status, restarts, health = (out.strip().split("|") + ["", "", ""])[:3]
            if status == "running" and restarts in ("0", "") and (not has_health or health == "healthy"):
                seen_running += 1
                if seen_running >= 3:
                    return True, "running" + (", healthy" if has_health else "")
            elif status in ("exited", "dead") or (restarts not in ("0", "")):
                return False, "status=%s restarts=%s" % (status, restarts)
        time.sleep(5)
    return False, "did not become %s within %ds" % ("healthy" if has_health else "stable", wait)


def edge_ok():
    bad = []
    for h in EDGE_PROBE_HOSTS:
        rc, out, _ = sh(["curl", "-sk", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "15",
                         "--resolve", "%s:443:127.0.0.1" % h, "https://%s/" % h], timeout=30)
        code = out.strip()
        if not code or code == "000" or code.startswith("5"):
            bad.append("%s=%s" % (h, code or "none"))
    return not bad, ", ".join(bad)


def swap(c, svc_patch, volumes=None, reason=""):
    """Apply an override for one service, verify, roll back on failure. -> (ok, detail)."""
    if not c["project"] or not c["service"]:
        return False, "not a compose container - nothing safe to swap"
    ov = read_ovr(c["project"])
    before = json.loads(json.dumps(ov))
    ov.setdefault("services", {})[c["service"]] = dict(svc_patch, **{"labels": {"critfix.reason": reason[:200]}})
    if volumes:
        ov.setdefault("volumes", {}).update(volumes)
    write_ovr(c["project"], ov)
    rc, out, err = compose_up(c)
    ok, detail = (rc == 0), (err or out).strip()[-200:]
    if ok:
        ok, detail = healthy(c["name"], c["has_health"])
    if ok and c["project"] == "videodead" and c["service"] == "caddy":
        ok, bad = edge_ok()
        detail = "sites answer" if ok else "sites failing after swap: " + bad
    if not ok:
        # A pull over the same tag moved it: the way back is the image that WAS running, kept
        # under critfix/rollback before anything was pulled, never the tag name.
        if image_id(c["ref"]) != c["image_id"] and image_id(rollback_tag(c)):
            before.setdefault("services", {})[c["service"]] = {"image": rollback_tag(c)}
        write_ovr(c["project"], before)
        rc2, _, err2 = compose_up(c)
        return False, "rolled back (%s)%s" % (detail, "" if rc2 == 0 else "; ROLLBACK FAILED: " + err2.strip()[-160:])
    return True, detail


# ------------------------------------------------------------------------------ the remedies

def rollback_tag(c):
    return "critfix/rollback:%s" % slug(c["name"]).lower()


def keep_rollback(c):
    """Re-tag the running image so a pull over its tag cannot take the way back away."""
    tag = rollback_tag(c)
    sh(["docker", "tag", c["image_id"], tag])
    return tag


def remedy_image(c, cur):
    """Newer image, then derived patch. -> result dict."""
    keep_rollback(c)
    cands = CANDIDATES.get(c["ref"]) or CANDIDATES.get(repo_of(c["ref"])) or [c["ref"]]
    best = (c["ref"], cur, "running image")
    tried = []
    for cand in cands:
        ok, why = pull(cand)
        if not ok:
            tried.append("%s: pull failed (%s)" % (cand, why))
            continue
        if cand == c["ref"] and image_id(cand) == c["image_id"]:
            tried.append("%s: no newer build published" % cand)
            continue
        found, blind = scan(cand)
        if found is None:
            tried.append("%s: %s" % (cand, blind))
            continue
        tried.append("%s: %d CRITICAL" % (cand, len(found)))
        if len(found) < len(best[1]):
            best = (cand, found, "newer image")
    if best[1]:
        dref, note = derive(best[0], best[1], c["user"])
        tried.append(note)
        if dref:
            found, blind = scan(dref)
            if found is not None and len(found) < len(best[1]):
                best = (dref, found, note)
            elif found is not None:
                tried.append("derived image still has %d CRITICAL" % len(found))
    if best[0] == c["ref"] and image_id(best[0]) == c["image_id"]:
        return {"ok": False, "left": best[1], "tried": tried}
    ok, detail = swap(c, {"image": best[0]}, reason="%s -> %s" % (c["ref"], best[0]))
    return {"ok": ok and not best[1], "swapped": ok, "to": best[0], "detail": detail,
            "left": best[1] if ok else cur, "tried": tried}


def remedy_retire(c, why):
    keep_rollback(c)
    rc, _, err = sh(["docker", "stop", "-t", "30", c["name"]], timeout=90)
    rc2, _, err2 = sh(["docker", "rm", c["name"]], timeout=60)
    st = load_json(STATE, {})
    st.setdefault("retired", {})[c["name"]] = {"project": c["project"], "service": c["service"],
                                               "why": why, "ts": int(time.time())}
    save_json(STATE, st)
    ok = rc == 0 and rc2 == 0
    return {"ok": ok, "detail": "retired: %s" % why if ok else "retire failed: %s" % (err or err2).strip()[-160:],
            "left": [] if ok else None}


def expand_env(text, env_list):
    """promtail's -config.expand-env: ${VAR} and ${VAR:-default}, from the container's env."""
    env = dict(e.split("=", 1) for e in env_list if "=" in e)

    def sub(m):
        name, default = m.group(1), m.group(3)
        return env.get(name, default if default is not None else "")
    import re
    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:-([^}]*))?\}", sub, text)


def _cfg_from_cmd(cmd):
    for i, a in enumerate(cmd):
        if a.startswith("-config.file="):
            return a.split("=", 1)[1]
        if a in ("-config.file", "--config.file") and i + 1 < len(cmd):
            return cmd[i + 1]
    return "/etc/promtail/config.yml"


def _host_path(c, inside):
    """The host file behind a path inside the container (bind mounts only)."""
    for m in c["mounts"]:
        dst = m.get("Destination", "")
        if m.get("Type") == "bind" and (inside == dst or inside.startswith(dst.rstrip("/") + "/")):
            return m.get("Source", "").rstrip("/") + inside[len(dst):]
    return ""


def remedy_alloy(c):
    """promtail -> Grafana Alloy, config converted by Alloy itself. Same mounts, same env."""
    ok, why = pull(ALLOY_IMAGE)
    if not ok:
        return {"ok": False, "detail": "pull %s failed: %s" % (ALLOY_IMAGE, why), "left": None}
    found, blind = scan(ALLOY_IMAGE)
    if found:
        return {"ok": False, "detail": "%s itself has %d CRITICAL - not an improvement" % (ALLOY_IMAGE, len(found)),
                "left": None}
    inside = _cfg_from_cmd(c["cmd"])
    src = _host_path(c, inside)
    if not src or not os.path.isfile(src):
        return {"ok": False, "detail": "promtail config %s is not a host file I can read" % inside, "left": None}
    outdir = os.path.join(BASE, "alloy", slug(c["name"]))
    os.makedirs(outdir, exist_ok=True)
    # 22 Dec 2026, measured: Alloy's promtail converter refuses `--extra-args` ("extra arguments
    # are not supported for the promtail converter"), so -config.expand-env is done HERE, with the
    # container's own environment, before converting.
    if any("expand-env" in a for a in c["cmd"]):
        with open(src, encoding="utf-8") as fh:
            text = expand_env(fh.read(), c["env"])
        src = os.path.join(outdir, "promtail.expanded.yml")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(src, 0o600)
    rc, out, err = sh(["docker", "run", "--rm", "--network", "none",
                       "-v", "%s:/in/promtail.yml:ro" % src, "-v", "%s:/out" % outdir,
                       ALLOY_IMAGE, "convert", "--source-format=promtail", "--bypass-errors",
                       "--output=/out/config.alloy", "/in/promtail.yml"], timeout=120)
    conf = os.path.join(outdir, "config.alloy")
    if rc != 0 or not os.path.isfile(conf) or os.path.getsize(conf) < 50:
        return {"ok": False, "detail": "alloy convert failed: %s" % (err or out).strip()[-200:], "left": None}
    patch = {"image": ALLOY_IMAGE, "user": "0",
             "command": ["run", "--storage.path=/var/lib/alloy/data",
                         "--server.http.listen-addr=127.0.0.1:12345", "/etc/alloy/config.alloy"],
             "volumes": ["%s:/etc/alloy/config.alloy:ro" % conf]}
    keep_rollback(c)
    ok, detail = swap(c, patch, reason="promtail end of life -> alloy")
    return {"ok": ok, "swapped": ok, "to": ALLOY_IMAGE, "detail": detail, "left": [] if ok else None}


def _env(c, key, default=""):
    for e in c["env"]:
        if e.startswith(key + "="):
            return e.split("=", 1)[1]
    return default


def _exact_counts(container, user):
    """count(*) per table, every database: the comparison that proves the restore."""
    script = ("for d in $(psql -U %(u)s -At -c \"SELECT datname FROM pg_database WHERE datallowconn AND "
              "datname <> 'template1' ORDER BY 1\"); do "
              "for t in $(psql -U %(u)s -d \"$d\" -At -c \"SELECT quote_ident(schemaname)||'.'||quote_ident(tablename) "
              "FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema') ORDER BY 1\"); do "
              "echo \"$d $t $(psql -U %(u)s -d \"$d\" -At -c \"SELECT count(*) FROM $t\")\"; done; done") % {"u": user}
    rc, out, err = sh(["docker", "exec", container, "sh", "-c", script], timeout=900)
    return (out.strip() if rc == 0 else ""), err.strip()[-200:]


def remedy_pgmigrate(c, cur):
    """Debian postgres -> the same major on Alpine, by dump and restore into a NEW volume."""
    major = tag_of(c["ref"]).split(".")[0].split("-")[0]
    target = PG_ALPINE.get(major)
    if not target:
        return {"ok": False, "detail": "no Alpine target for postgres major %r" % major, "left": None}
    pgdata = _env(c, "PGDATA", "/var/lib/postgresql/data")
    data_mount = next((m for m in c["mounts"] if pgdata == m.get("Destination", "")
                       or pgdata.startswith(m.get("Destination", "").rstrip("/") + "/")), None)
    if not data_mount:
        return {"ok": False, "detail": "cannot find the mount that holds %s" % pgdata, "left": None}
    mount_at = data_mount["Destination"]
    ok, why = pull(target)
    if not ok:
        return {"ok": False, "detail": "pull %s failed: %s" % (target, why), "left": None}
    found, blind = scan(target)
    if found is None or len(found) >= len(cur):
        return {"ok": False, "detail": "%s is not better (%s)" % (target, blind or "%d CRITICAL" % len(found)),
                "left": None}
    user = _env(c, "POSTGRES_USER", "postgres")
    ts = time.strftime("%Y%m%d%H%M%S")
    os.makedirs(BACKUPS, exist_ok=True)
    dump = os.path.join(BACKUPS, "%s-%s.sql" % (slug(c["name"]), ts))
    # 1. the writers stop, so the dump is the whole truth
    peers = [x for x in containers() if x["project"] == c["project"] and x["name"] != c["name"]]
    for p in peers:
        sh(["docker", "stop", "-t", "30", p["name"]], timeout=90)
    try:
        before, why = _exact_counts(c["name"], user)
        rc, out, err = sh(["sh", "-c", "umask 077; docker exec %s pg_dumpall -U %s > %s" % (c["name"], user, dump)],
                          timeout=1800)
        tail = open(dump, "rb").read()[-200:].decode("utf-8", "replace") if os.path.exists(dump) else ""
        if rc != 0 or "dump complete" not in tail or not before:
            return {"ok": False, "detail": "dump failed or unverifiable (%s %s)" % (err.strip()[-120:], why),
                    "left": None}
        # 2. restore into a brand-new volume through a throwaway container with no network
        vol = "critfix_%s_pg%s_alpine" % (slug(c["project"]), major)
        tmp = "critfix-pgrestore-%s" % ts
        sh(["docker", "volume", "create", vol])
        env = ["-e", "POSTGRES_USER=%s" % user, "-e", "POSTGRES_PASSWORD=%s" % _env(c, "POSTGRES_PASSWORD", "x"),
               "-e", "POSTGRES_DB=%s" % _env(c, "POSTGRES_DB", user), "-e", "PGDATA=%s" % pgdata]
        rc, _, err = sh(["docker", "run", "-d", "--name", tmp, "--network", "none", "-v", "%s:%s" % (vol, mount_at)]
                        + env + [target], timeout=120)
        if rc != 0:
            return {"ok": False, "detail": "restore container failed: %s" % err.strip()[-160:], "left": None}
        try:
            for _ in range(60):
                if sh(["docker", "exec", tmp, "pg_isready", "-U", user])[0] == 0:
                    break
                time.sleep(2)
            time.sleep(5)          # the entrypoint restarts postgres once after initdb
            with open(dump, "rb") as fh:
                rc, out, err = sh(["docker", "exec", "-i", tmp, "psql", "-U", user, "-d", "postgres", "-q",
                                   "-v", "ON_ERROR_STOP=0"], input=fh.read(), timeout=3600)
            after, why2 = _exact_counts(tmp, user)
        finally:
            sh(["docker", "stop", "-t", "30", tmp], timeout=90)
            sh(["docker", "rm", tmp], timeout=60)
        if not after or after != before:
            diff = sorted(set(before.splitlines()) ^ set(after.splitlines()))[:6]
            return {"ok": False, "detail": "row counts differ after restore, nothing switched: %s %s"
                    % ("; ".join(diff), why2), "left": None}
        # 3. switch the service to the Alpine image on the NEW volume; the old volume is untouched
        keep_rollback(c)
        patch = {"image": target, "volumes": ["critfix_pgdata:%s" % mount_at]}
        ok, detail = swap(c, patch, volumes={"critfix_pgdata": {"external": True, "name": vol}},
                          reason="Debian libxml2 CVE-2026-6653 (no-dsa) -> Alpine, dump+restore %s" % ts)
        if ok:
            ok2, _ = _exact_counts(c["name"], user)
            ok = bool(ok2) and ok2 == before
            if not ok:
                ov = read_ovr(c["project"])
                ov["services"].pop(c["service"], None)
                ov.get("volumes", {}).pop("critfix_pgdata", None)
                write_ovr(c["project"], ov)
                compose_up(c)
                detail = "counts changed after the switch - rolled back to the original volume"
        return {"ok": ok, "swapped": ok, "to": target, "detail": "%s (dump kept: %s)" % (detail, dump),
                "left": found if ok else None}
    finally:
        for p in peers:
            sh(["docker", "start", p["name"]], timeout=90)


# ------------------------------------------------------------------------------- orchestration

def classify(c):
    if c["project"] in PIPELINE_PROJECTS:
        return "pipeline"
    if (c["project"], c["service"]) in RETIRE_SERVICES:
        return "retire"
    special = SPECIAL_REPO.get(repo_of(c["ref"]))
    if special == "pgmigrate" and "alpine" in tag_of(c["ref"]):
        return "image"
    return special or "image"


DISK_FLOOR_GB = 8


def disk_free_gb(path="/var/lib/docker"):
    try:
        st = os.statvfs(path)
        return st.f_bavail * st.f_frsize / 1e9
    except OSError:
        return -1


def make_room():
    """22 Dec 2026, measured: the grafana pull died 'no space left on device'. Before any pull,
    reclaim what nothing uses: dangling images and build cache older than a day. Tagged images
    (including critfix/rollback:*) are never touched."""
    free = disk_free_gb()
    if free < 0 or free >= DISK_FLOOR_GB:
        log("   disk: %.1f GB free" % free)
        return
    sh(["docker", "image", "prune", "-f"], timeout=600)
    sh(["docker", "builder", "prune", "-af", "--filter", "until=24h"], timeout=900)
    log("   disk: %.1f GB free -> %.1f GB after removing dangling images and old build cache"
        % (free, disk_free_gb()))


def progress(i, n, start, what):
    pct = int(100 * i / n) if n else 100
    el = int(time.time() - start)
    bar = "#" * (pct // 5) + "." * (20 - pct // 5)
    log("[%s] %3d%%  %d/%d  %02d:%02d  %s" % (bar, pct, i, n, el // 60, el % 60, what))


def fix(only=None):
    os.makedirs(OVR_DIR, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    make_room()
    results = []
    seen_images = {}
    todo = [c for c in sorted(containers(), key=lambda x: (x["project"] == "videodead" and x["service"] == "caddy",
                                                           x["name"]))
            if (not only or only in (c["name"], c["project"])) and classify(c) != "pipeline"]
    start = time.time()
    for i, c in enumerate(todo):
        kind = classify(c)
        progress(i, len(todo), start, "measuring %s (%s)" % (c["name"], c["ref"]))
        if c["image_id"] in seen_images and kind == "image":
            cur = seen_images[c["image_id"]]
        else:
            cur, blind = current_criticals(c)
            if cur is None:
                results.append({"name": c["name"], "ref": c["ref"], "ok": False, "detail": "BLIND: " + blind})
                continue
            seen_images[c["image_id"]] = cur
        if not cur and kind != "retire":
            continue
        log("== %s (%s): %d CRITICAL/HIGH, remedy: %s" % (c["name"], c["ref"], len(cur), kind))
        if kind == "retire":
            r = remedy_retire(c, RETIRE_SERVICES[(c["project"], c["service"])])
        elif kind == "alloy":
            r = remedy_alloy(c)
        elif kind == "pgmigrate":
            r = remedy_pgmigrate(c, cur)
        else:
            r = remedy_image(c, cur)
        if r.get("left") is None:
            r["left"] = cur
        r.update(name=c["name"], ref=c["ref"], before=len(cur))
        results.append(r)
        log("   %s %s" % ("OK" if r["ok"] else "[!!]", r.get("detail", "")))
        for t in r.get("tried", []):
            log("      tried: %s" % t)
    progress(len(todo), len(todo), start, "done")
    st = load_json(STATE, {})
    st["last_fix"] = {"ts": int(time.time()), "results": [
        dict({k: v for k, v in r.items() if k in ("name", "ref", "ok", "to", "detail", "before")},
             left=["%s %s" % (f["id"], f["pkg"]) for f in (r.get("left") or [])]) for r in results]}
    save_json(STATE, st)
    return results


def reassert():
    """Put back what a stack's own deploy reverted. No scans, no pulls. -> number re-applied."""
    n = 0
    st = load_json(STATE, {})
    running = containers()
    for name, meta in (st.get("retired") or {}).items():
        if any(c["name"] == name for c in running):
            sh(["docker", "stop", "-t", "30", name], timeout=90)
            sh(["docker", "rm", name], timeout=60)
            log("re-retired %s (%s)" % (name, meta.get("why", "")))
            n += 1
    for c in running:
        if not c["project"] or not os.path.exists(ovr_path(c["project"])):
            continue
        want = (read_ovr(c["project"]).get("services") or {}).get(c["service"], {}).get("image")
        if want and image_id(want) and image_id(want) != c["image_id"]:
            rc, _, err = compose_up(c)
            log("re-applied %s -> %s: %s" % (c["name"], want, "ok" if rc == 0 else err.strip()[-160:]))
            n += 1
    return n


def main(argv):
    if "--reassert" in argv:
        n = reassert()
        print("CRITFIX_JSON " + json.dumps({"reasserted": n}))
        return 0
    if "--status" in argv:
        st = load_json(STATE, {})
        st["overrides"] = {f[:-4]: load_json(os.path.join(OVR_DIR, f), {}) for f in
                           (sorted(os.listdir(OVR_DIR)) if os.path.isdir(OVR_DIR) else []) if f.endswith(".yml")}
        print("CRITFIX_JSON " + json.dumps(st))
        return 0
    only = argv[argv.index("--only") + 1] if "--only" in argv and argv.index("--only") + 1 < len(argv) else None
    results = fix(only)
    left = sum(len(r.get("left") or []) for r in results)
    print("CRITFIX_JSON " + json.dumps({"results": [
        {"name": r["name"], "ref": r["ref"], "ok": r.get("ok", False), "to": r.get("to", ""),
         "detail": r.get("detail", ""), "before": r.get("before", 0),
         "left": [(f["id"], f["pkg"], f["status"], f.get("severity", "")) for f in (r.get("left") or [])],
         "tried": r.get("tried", [])} for r in results], "unresolved": left}, separators=(",", ":")))
    return 0 if left == 0 else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

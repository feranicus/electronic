"""deploy/critfix/agent.py - every CRITICAL and HIGH in a running container, fixed on the droplet.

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
image has fewer CRITICAL/HIGH findings, and the container is health-checked after the swap and rolled
back to the exact previous image (re-tagged before any pull) when it does not come up.

THE REMEDIES, in the order they are tried for one container:
  1. a newer image of the same thing (CANDIDATES; same major version only)
  2. a DERIVED image on top of the best candidate (or, for REBASE, the application moved to another base image): OS packages upgraded (apk / apt) and Node
     packages replaced in place with the fixed release from npm (same major), exactly the
     packages trivy named (each with its own dependencies) and nothing else, and every package that
     loaded before must still load. Two things are REMOVED instead of patched: the npm the
     node base image bundles (its tar needs a major jump and promzard has no fix, and these
     services start with `node`, never with npm) and gosu on Alpine (a Go binary built with an old
     Go; su-exec takes the same arguments and is 10 KB of C)
  3. the same RELEASE, REBUILT with a fixed Go (REBUILDS): a Go binary cannot be patched in place,
     and upstreams ship days or weeks after a Go security release. The binary is built on a GitHub
     runner from the pinned tag by .github/workflows/go-rebuild.yml (never on this box), downloaded
     with its checksum, and laid over the upstream image
  4. a REPLACEMENT the operator's rules allow: promtail (end of life, Go stdlib) -> Grafana Alloy
     with the config converted by Alloy's own converter; Debian postgres (libxml2 CVE-2026-6653,
     <no-dsa> in Debian) -> the same PostgreSQL major on Alpine, by dump and restore into a NEW
     volume (the old one is never written to)
  Before any of these goes live it is REHEARSED (rehearse): the project's database restored from a dump of this
  minute into a closed network, the image of today and the new one started there, page by page compared. A
  database is rehearsed by restoring its own dump into the new image and counting every table.
  Grafana's own plugins and two programs on the server (tailscale, trivy) are rebuilt the same way as in 3.
  5. RETIREMENT for a service the operator already retired (videodead-api: its domain is gone)

THE SERVER ITSELF comes first (host_remedies): the scanner's own binary, the packages of kernels that
are not running, kernel headers and tools nothing here compiles against, and two directories left behind
by a retired product and an old upload. It also frees the disk the image work needs.

HOW A SWAP IS MADE WITHOUT EDITING ANYBODY'S FILES. Every container here belongs to a compose
project. The swap is a compose OVERRIDE file (/opt/critfix/overrides/<project>.yml) applied with
the project's own files, so the original compose files are untouched and a revert is deleting one
service from one override. Our own agents (tasks, crm) include the override when it exists; for
stacks whose own deploys do not, critfix.timer re-applies it hourly.

colt-stack is NOT handled here, except its log shipper (an upstream image): colt-web, cassandra and colttechbot are built and scanned by the
pipeline (CRITICAL stops promotion), so their fix lives in their Dockerfiles, not on the box.
"""
import importlib.util
import calendar
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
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
# ... except the log shipper: an upstream image the pipeline never builds, so nobody fixed it (3 HIGH, 24 Dec 2026).
PIPELINE_UPSTREAM = {("colt-stack", "promtail")}

# Newer images of the same thing, best first. Keys match the image reference exactly, then the
# repository. SAME MAJOR ONLY: a major upgrade of a database or a log store is a migration, and
# the two that need one (Debian postgres, promtail) are named in SPECIAL instead.
CANDIDATES = {
    # The version ship.py --joplin installs, never a newer one by itself: a new minor changes the notes' database, and
    # that is done there, after a backup. The full tag: Docker Hub has no "3.8" (25 Dec 2026, "manifest unknown").
    "joplin/server": ["joplin/server:3.8.1"],
    "postgres:16-alpine": ["postgres:16.16-alpine3.25"],
    # 3.7.11 dropped docker/docker (3 HIGH with no fixed release), 3.6.24 has the newer x/net: both
    # are scanned and the one with fewer findings is used.
    "grafana/loki": ["grafana/loki:3.7.11", "grafana/loki:3.6.24"],
    "gcr.io/cadvisor/cadvisor": ["ghcr.io/google/cadvisor:latest", "gcr.io/cadvisor/cadvisor:latest"],
}
ALLOY_IMAGE = "grafana/alloy:v1.23.0"
PG_ALPINE = {"16": "postgres:16.16-alpine3.25"}
NPM_FETCH_IMAGE = "node:22-alpine"
BUNDLED_NPM = "usr/local/lib/node_modules/npm/"
NO_NPM = "the bundled npm"
RM = "rm:"                         # marker among the OS packages: a directory the image loses
GRAFANA_BUNDLED = "usr/share/grafana/data/plugins-bundled/"

# RELEASES REBUILT WITH A FIXED GO. ONE HOME: rebuild.py (on the runner) builds exactly this table
# and this agent downloads exactly it; the release name carries a hash of the entry, so changing a
# version here is what makes a new build. 22 Dec 2026: no upstream image had Go 1.27.5 / 1.26.12
# (CVE-2026-97044, -97048, -97049, -97050, -97053) or golang.org/x/net 0.64.0 yet.
#   image    the upstream image the binaries are laid over (same release)
#   files    path in the image -> Go package that produces it
#   get      modules raised before building; "try" is raised too when the build still passes with it
GO_VERSION = "1.27.5"
RELEASES = "https://github.com/feranicus/electronic/releases/download"
REBUILDS = {
    "caddy": {
        "match": ["caddy"], "image": "caddy:2.11.9-alpine",
        "repo": "caddyserver/caddy", "tag": "v2.11.9", "commit": "0d98caea58f794f88e709b1bef2880996a471bca",
        "dir": ".", "files": {"usr/bin/caddy": "./cmd/caddy"}, "tags": "",
        "ldflags": "-X github.com/caddyserver/caddy/v2.CustomVersion=v2.11.9", "check": ["version"],
        "get": ["golang.org/x/net@v0.64.0", "github.com/klauspost/compress@v1.20.5"],
        # drops go-jose/v3 (CVE-2026-116587, which has no fixed v3 release) for go-jose/v4
        "try": ["github.com/smallstep/certificates@v0.31.0", "github.com/smallstep/cli-utils@v0.13.0"]},
    "prometheus": {
        "match": ["prom/prometheus"], "image": "prom/prometheus:v3.17.0",
        "repo": "prometheus/prometheus", "tag": "v3.17.0", "commit": "09044a3c117f4690a75518ae0ef591a9c7181939",
        "dir": ".", "files": {"bin/prometheus": "./cmd/prometheus", "bin/promtool": "./cmd/promtool"},
        "tags": "netgo,builtinassets", "ldflags": "-X github.com/prometheus/common/version.Version=3.17.0",
        "check": ["--version"], "get": ["golang.org/x/net@v0.64.0"], "try": [],
        # the release's own compiled web UI, embedded the way its Makefile does it
        "ui": "https://github.com/prometheus/prometheus/releases/download/v3.17.0/prometheus-web-ui-3.17.0.tar.gz"},
    "node-exporter": {
        "match": ["prom/node-exporter"], "image": "prom/node-exporter:v1.13.1",
        "repo": "prometheus/node_exporter", "tag": "v1.13.1", "commit": "0192dd896337e6eeb5935024cd5d8aec431caf3a",
        "dir": ".", "files": {"bin/node_exporter": "."}, "tags": "netgo,osusergo",
        "ldflags": "-X github.com/prometheus/common/version.Version=1.13.1", "check": ["--version"],
        "get": ["golang.org/x/net@v0.64.0"], "try": []},
    "cadvisor": {
        "match": ["gcr.io/cadvisor/cadvisor", "ghcr.io/google/cadvisor"], "image": "ghcr.io/google/cadvisor:0.61.1",
        "repo": "google/cadvisor", "tag": "v0.61.1", "commit": "ddc2d54b368b1b68df8c40a675281480403bd5f1",
        "dir": "cmd", "files": {"usr/bin/cadvisor": "."}, "tags": "netgo",
        "ldflags": "-X github.com/google/cadvisor/lib/version.Version=v0.61.1", "check": ["--version"],
        "get": ["golang.org/x/net@v0.64.0", "github.com/klauspost/compress@v1.20.5",
                "google.golang.org/grpc@v1.83.2"], "try": []},
    "loki": {
        "match": ["grafana/loki"], "image": "grafana/loki:3.6.24",
        "repo": "grafana/loki", "tag": "v3.6.24", "commit": "e153165148f9dc49a288731d3b64d6cb5a9dd554",
        "dir": ".", "files": {"usr/bin/loki": "./cmd/loki"}, "tags": "netgo",
        "ldflags": "-X github.com/grafana/loki/v3/pkg/util/build.Version=3.6.24", "check": ["--version"],
        # its vendor/ directory already carries x/net 0.64.0: only the Go version changes
        "get": [], "try": []},
    # 24 Dec 2026: v1.23.0 is the newest release and has x/net 0.63.0; the fix is only on its main branch.
    # Without cgo: no journal reader and no embedded web page. No config of ours uses either.
    "alloy": {
        "match": ["grafana/alloy"], "image": "grafana/alloy:v1.23.0",
        "repo": "grafana/alloy", "tag": "v1.23.0", "commit": "79c9f9a8a312938a5652662fea82b92b7e69f752",
        "dir": "collector", "files": {"usr/bin/alloy": "."}, "tags": "netgo,gore2regex",
        "ldflags": "-X github.com/grafana/alloy/internal/build.Version=v1.23.0", "check": ["--version"],
        "get": ["golang.org/x/net@v0.64.0"], "try": [], "big": True},
    # The two data source plugins this Grafana uses, at the versions Grafana 13.4.1 bundles (overlay_plugins).
    "grafana-loki-plugin": {
        "match": [], "plugin": "loki", "version": "13.2.6",
        "repo": "grafana/grafana-loki-datasource", "tag": "v13.2.6", "commit": "1f717058817bc8f1e959135d08980ed31540fc77",
        "dir": ".", "files": {GRAFANA_BUNDLED + "loki/gpx_grafana-loki-datasource_linux_amd64": "./pkg"}, "tags": "",
        "ldflags": "", "check": [], "get": ["golang.org/x/net@v0.64.0"], "try": []},
    "grafana-prometheus-plugin": {
        "match": [], "plugin": "prometheus", "version": "13.3.2",
        "repo": "grafana/grafana-prometheus-datasource", "tag": "v13.3.2", "commit": "6448787d9fd564f5b8c7b257185d68b5a16bb846",
        "dir": ".", "files": {GRAFANA_BUNDLED + "prometheus/gpx_grafana-prometheus-datasource_linux_amd64": "./pkg"}, "tags": "",
        "ldflags": "", "check": [], "get": ["golang.org/x/net@v0.64.0"], "try": []},
    # Programs on the server itself (host_go). Both newest releases are built with Go 1.27.4.
    "tailscale": {
        "match": [], "version": "1.106.8",
        "repo": "tailscale/tailscale", "tag": "v1.106.8", "commit": "0b1472be1ee128b85c6214f3076941d7ac5f877e",
        "dir": ".", "files": {"usr/bin/tailscale": "./cmd/tailscale", "usr/sbin/tailscaled": "./cmd/tailscaled"}, "tags": "",
        "ldflags": "-X tailscale.com/version.longStamp=1.106.8-t0b1472be1 -X tailscale.com/version.shortStamp=1.106.8",
        "check": ["--version"], "get": ["golang.org/x/net@v0.64.0"], "try": []},
    "trivy": {
        "match": [], "version": "0.77.0",
        "repo": "aquasecurity/trivy", "tag": "v0.77.0", "commit": "4443afacf0ed5869ea54462418ba06d9aaecdc0d",
        "dir": ".", "files": {"usr/local/bin/trivy": "./cmd/trivy"}, "tags": "",
        "ldflags": "-X github.com/aquasecurity/trivy/pkg/version/app.ver=0.77.0", "check": ["--version"],
        "get": ["golang.org/x/net@v0.64.0"], "try": []},
}
# AN APPLICATION MOVED ONTO ANOTHER BASE IMAGE, when its own has CVEs its vendor will not fix. Joplin 3.8.1 is the newest
# release and stands on Debian 12: 14 findings there have no fixed package (zlib CVE-2023-45853 is CRITICAL and
# "will_not_fix"), and 199 of the 216 left after the first patch needed a new major or sat in tools that only install
# things. 26 Dec 2026: Joplin's own server-v3.8.1 source was built, this recipe run on it word for word, and the result
# compared with the original (docs/decisions/2026-12-critfix.md has what was compared).
#   keep    directories that move to the new base; everything else of the old one stays behind
#   drop    what the running server never loads: npm, pm2 (Docker restarts the container instead, dist/index.js passes
#           signals and the exit code on), the compile tools of sqlite3 (its binary is already built), pacote (only the
#           licence checker of Joplin's developers uses it), html-minifier (only the desktop's web clipper; CVE-2022-37620
#           has no fix) and image-size (only the desktop's HTML export)
#   majors  like MAJORS, but tried against this application only
#   prove   run as the application's own user on the new base; the rehearsal comes after it
_JOPLIN, _JSERVER = "home/joplin/node_modules/", "home/joplin/packages/server/node_modules/"
REBASE = {
    "joplin/server": {
        "base": "ubuntu:24.04", "apt": ["ca-certificates", "tzdata"], "keep": ["home/joplin", "opt", "usr/local"],
        "drop": ["usr/local/lib/node_modules/npm", "usr/local/lib/node_modules/pm2", "opt/pm2",
                 _JOPLIN + "@mapbox/node-pre-gyp/node_modules/tar", _JOPLIN + "html-minifier", _JOPLIN + "image-size",
                 _JOPLIN + "node-gyp", _JOPLIN + "pacote", _JOPLIN + "sqlite3/node_modules/tar",
                 _JSERVER + "node-gyp", _JSERVER + "tar"],
        "run": """sed -i 's#"start-prod": "[^"]*"#"start-prod": "exec node dist/index.js"#' /home/joplin/packages/server/package.json"""
               """ && grep -q '"start-prod": "exec node dist/index.js"' /home/joplin/packages/server/package.json""",
        "majors": {("nodemailer", "6"): "10.6.7", ("markdown-it", "13"): "14.3.4", ("linkify-it", "4"): "5.0.4",
                   ("tar", "7"): "8.1.9"},
        "prove": "node -e \"for (const m of ['sqlite3', 'pg', 'nodemailer', 'markdown-it', 'samlify', '@joplin/lib/shim-init-node', "
                 "'@joplin/renderer']) require(m)\" && yarn --version"},
}
# How long one --fix waits, in total, for a build that this same ship started on GitHub.
REBUILD_WAIT_S = int(os.environ.get("CRITFIX_REBUILD_WAIT_S", "900"))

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

def origins(st=None):
    """{container: the image it ran before critfix ever touched it}, kept across runs."""
    st = load_json(STATE, {}) if st is None else st
    out = dict(st.get("origins") or {})
    for r in (st.get("last_fix") or {}).get("results") or []:
        if r.get("name") and r.get("ref") and not r["ref"].startswith("critfix/"):
            out[r["name"]] = r["ref"]
    return out


_COMPOSE = {}


def project_image(c):
    """The image the stack's OWN compose files name for this service (our override left out), or ""."""
    key = (c["project"], tuple(c["files"]))
    if key not in _COMPOSE:
        args = ["docker", "compose", "-p", c["project"]]
        if c["workdir"]:
            args += ["--project-directory", c["workdir"]]
        for f in c["files"]:
            args += ["-f", f]
        rc, out, _ = sh(args + ["config", "--format", "json"], timeout=60)
        try:
            _COMPOSE[key] = {k: v.get("image", "") for k, v in json.loads(out)["services"].items()} if rc == 0 else {}
        except (ValueError, KeyError, AttributeError):
            _COMPOSE[key] = {}
    img = _COMPOSE[key].get(c["service"], "")
    return "" if img.endswith((":", ":unpinned")) else img      # a tag that came from an unset variable


def _first_origin(name, ref):
    """The upstream image behind a critfix/ image made before swaps were labelled (22 Dec 2026)."""
    return origins().get(name, ref) if ref.startswith("critfix/") else ref


def upstream_of(ref):
    """The upstream image behind a critfix/ name, read from the name itself: the last resort when neither the label,
    nor the record, nor the stack's own files know it. 23 Dec 2026: cadvisor's origin was "critfix/...", so its
    finished rebuild (16 HIGH -> 0) was never even considered."""
    if not ref.startswith("critfix/"):
        return ref
    name = repo_of(ref)[len("critfix/"):]
    while name.startswith("critfix_"):
        name = name[len("critfix_"):]
    if name.startswith("go-") and REBUILDS.get(name[3:], {}).get("image"):
        return REBUILDS[name[3:]]["image"]
    for spec in REBUILDS.values():
        if name in [slug(m).lower().replace(".", "-") for m in spec["match"]]:
            return spec["image"]
    return ref


def containers(include_stopped=False):
    # include_stopped: `docker ps -q` lists RUNNING containers only, so an exited database was
    # invisible to databases() - the one place that exists to look at it (23 Dec 2026, crm-postgres).
    rc, out, _ = sh(["docker", "ps", "-aq"] if include_stopped else ["docker", "ps", "-q"])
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
        ref = (c.get("Config") or {}).get("Image", "")
        res.append({
            "name": c.get("Name", "").lstrip("/"),
            "ref": ref,
            # What the service ran before critfix patched it. A derived image has no registry behind
            # it, so without this the next run would never see a newer upstream release.
            "origin": lab.get("critfix.base") or _first_origin(c.get("Name", "").lstrip("/"), ref),
            "image_id": c.get("Image", ""),
            "project": lab.get("com.docker.compose.project", ""),
            "service": lab.get("com.docker.compose.service", ""),
            "workdir": lab.get("com.docker.compose.project.working_dir", ""),
            # Our own override is listed here once a swap was made; compose_up adds it when it exists,
            # and a rollback deletes it, so it must never be repeated from the label.
            "files": [f for f in lab.get("com.docker.compose.project.config_files", "").split(",")
                      if f and not f.startswith(OVR_DIR + "/")],
            "has_health": bool(((c.get("Config") or {}).get("Healthcheck") or {}).get("Test")),
            "env": (c.get("Config") or {}).get("Env") or [],
            "cmd": (c.get("Config") or {}).get("Cmd") or [],
            "entrypoint": (c.get("Config") or {}).get("Entrypoint") or [],
            "mounts": c.get("Mounts") or [],
            "status": (c.get("State") or {}).get("Status", ""),
            "health": ((c.get("State") or {}).get("Health") or {}).get("Status", ""),
            "restarts": c.get("RestartCount") or 0,
            "bindings": (c.get("HostConfig") or {}).get("PortBindings") or {},
            "restart": ((c.get("HostConfig") or {}).get("RestartPolicy") or {}).get("Name") or "no",
            "error": (c.get("State") or {}).get("Error") or "",
            "user": (c.get("Config") or {}).get("User", ""),
        })
        if res[-1]["origin"].startswith("critfix/") and res[-1]["project"]:
            res[-1]["origin"] = project_image(res[-1]) or upstream_of(res[-1]["origin"])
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
        if not image_id(ref):
            _PULLED.add(ref)
        rc, out, err = sh(["docker", "pull", "--quiet", ref], timeout=1200, env=dict(os.environ, DOCKER_CONFIG=cfg))
        return rc == 0, (err or out).strip()[-200:]
    finally:
        shutil.rmtree(cfg, ignore_errors=True)


# ------------------------------------------------------------------------------- measurement

def criticals(report):
    """Trivy JSON -> list of CRITICAL/HIGH findings, every status (an unfixed one still counts)."""
    out = []
    for res in (report or {}).get("Results") or []:
        for v in res.get("Vulnerabilities") or []:
            if v.get("Severity") not in SEVERITIES:
                continue
            out.append({"id": v.get("VulnerabilityID"), "pkg": v.get("PkgName"), "severity": v.get("Severity"),
                        "installed": v.get("InstalledVersion", ""), "fixed": v.get("FixedVersion", ""),
                        "status": v.get("Status", ""), "class": res.get("Class", ""),
                        "type": res.get("Type", ""),
                        # trivy leaves PkgPath empty for a Go binary and names the file in Target
                        # (measured on every image here), so without this gosu is never recognised.
                        "path": v.get("PkgPath") or (res.get("Target") if res.get("Type") == "gobinary" else "") or ""})
    return out


_SCANNED = {}                      # image id -> findings, for this run (three CRM services share one)


def scan(ref):
    """-> (findings, blind). The image must exist locally."""
    iid = image_id(ref)
    if iid and iid in _SCANNED:
        return _SCANNED[iid], ""
    found, blind = _scan(ref)
    if iid and found is not None:
        _SCANNED[iid] = found
    return found, blind


def _scan(ref):
    mem = mem_available_mb()
    if 0 <= mem < MEM_FLOOR_MB:
        return None, "skipped: %d MB available, under %d" % (mem, MEM_FLOOR_MB)
    rc, out, err = sh(_nice(["trivy", "image", "--quiet", "--scanners", "vuln", "--severity", ",".join(SEVERITIES),
                             "--parallel", "1", "--format", "json", "--timeout", "%ds" % (SCAN_TIMEOUT_S - 60),
                             ref]), timeout=SCAN_TIMEOUT_S)
    if rc != 0:
        lines = (err or out).strip().splitlines()
        # The cause is at the END of trivy's one long line; its first 200 characters name only wrappers.
        return None, "trivy rc %d: %s" % (rc, lines[-1][-400:] if lines else "no output")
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

# A MAJOR IS TAKEN ONLY WHEN IT WAS TRIED AGAINST ITS USERS, and then with what they still need.
# domutils 3.2.2 (CVE-2026-145164, -145165) has no fixed 3.x. Version 4 no longer exports seven names, and cheerio,
# css-select and htmlparser2 call them: 443 of 463 operations threw. With these two lines appended all 463 gave the
# same bytes as version 3, on Node 22 and 26 (24 Dec 2026).
MAJORS = {("domutils", "3"): ("4.1.2", "dist/index.js", (
    "",        # the file ends in a comment without a line end: the first line would become part of it
    'export { isTag, isCDATA, isText, isComment, isDocument, hasChildren } from "domhandler";',
    'export function findOneChild(test, nodes) { return nodes.find(test); }'))}


def major_fix(pkg, installed, fixed, tried=None):
    """The tried major release that fixes this finding, or "". `tried`: {(package, major): version} of one application."""
    key = (pkg, (installed or "").split(".")[0])
    want = (tried or {}).get(key) or MAJORS.get(key, ("",))[0]
    opts = [x.strip() for x in (fixed or "").split(",") if x.strip()]
    return want if any(o.split(".")[0] == want.split(".")[0] and _ver(o) <= _ver(want) for o in opts) else ""


def pick_fixed(installed, fixed):
    """'7.1.0, 6.0.7' for installed 7.0.6 -> '7.1.0' (same major; never a major jump). Below 1.0 the minor is the major:
    @xmldom/xmldom 0.8.13 was given 0.9.11 instead of 0.8.15 and samlify no longer loaded (25 Dec 2026)."""
    opts = [x.strip() for x in (fixed or "").split(",") if x.strip()]
    major = (installed or "").split(".")[0]
    same = [o for o in opts if o.split(".")[0] == major]
    if major == "0":
        same = [o for o in same if o.split(".")[1:2] == installed.split(".")[1:2]] or same
    return same[0] if same else ""


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v.split("-")[0].split("+")[0]))


def derive_plan(crits, npm_unused=False, unused_dirs=(), majors=None):
    """-> (os_family, [os packages], [(name, version, dir)], [unpatchable findings]).
    "gosu", NO_NPM and "rm:<dir>" among the OS packages are not packages: they say what the image loses."""
    fam, os_pkgs, npm, rest = "", [], {}, []
    for f in crits:
        gone = next((d for d in unused_dirs if f["path"].lstrip("/").startswith(d + "/")), "")
        if gone:
            if RM + gone not in os_pkgs:
                os_pkgs.append(RM + gone)
        elif f["class"] == "os-pkgs" and f["fixed"] and f["type"] in ("alpine", "debian", "ubuntu"):
            fam = f["type"]
            if f["pkg"] not in os_pkgs:
                os_pkgs.append(f["pkg"])
        elif f["type"] == "node-pkg" and npm_unused and f["path"].lstrip("/").startswith(BUNDLED_NPM):
            if NO_NPM not in os_pkgs:
                os_pkgs.append(NO_NPM)
        elif f["type"] == "gobinary" and f["path"].rstrip("/").endswith("bin/gosu"):
            # gosu is a Go binary, so its stdlib CVEs only leave with the binary. The official
            # Postgres image itself ships su-exec as gosu's stand-in ("backwards compatibility");
            # same CLI (`gosu user cmd`), C, no Go runtime. Used only on Alpine images.
            if "gosu" not in os_pkgs:
                os_pkgs.append("gosu")
        elif f["type"] == "node-pkg" and f["path"].endswith("package.json"):
            ver = pick_fixed(f["installed"], f["fixed"]) or major_fix(f["pkg"], f["installed"], f["fixed"], majors)
            key = (f["pkg"], "/" + os.path.dirname(f["path"]).lstrip("/"))
            # ONE copy is installed per directory, so it must be the release that fixes EVERY finding.
            if ver and _ver(ver) > _ver(npm.get(key, "0")):
                npm[key] = ver
            elif not ver:
                rest.append(f)
        else:
            rest.append(f)
    return fam, os_pkgs, [(n, v, d) for (n, d), v in npm.items()], rest


# 23 Dec 2026, from crm-app's own log: parse5 8.0.1 was replaced by 8.1.1, which needs entities 9 where the image
# has 8. Every CRM page answered 500 for a day while /api/health said "healthy". Reproduced on the CRM's own
# dependency tree. So a package now arrives WITH its own dependencies nested inside it, and this program loads
# every replaced package and every package that uses it, before and after: what loaded before must still load.
PROVE = r'''// node prove.mjs before|after STATE dir...   Every replaced package, and every package that uses it, must still load.
import fs from "node:fs"; import path from "node:path"; import { spawnSync } from "node:child_process";
const [, , phase, state, ...dirs] = process.argv, NM = path.sep + "node_modules" + path.sep;
const real = (p) => { try { return fs.realpathSync(p); } catch { return ""; } };
const meta = (d) => { try { return JSON.parse(fs.readFileSync(path.join(d, "package.json"), "utf8")); } catch { return {}; } };
const seen = new Set();
function* packages(nm) {
  let names; try { names = fs.readdirSync(nm); } catch { return; }
  for (const n of names) {
    const p = path.join(nm, n);
    if (n === ".pnpm") { for (const s of fs.readdirSync(p)) yield* packages(path.join(p, s, "node_modules")); continue; }
    if (n.startsWith("@")) { yield* packages(p); continue; }
    if (n.startsWith(".")) continue;
    const r = real(p);
    if (r && !seen.has(r) && fs.existsSync(path.join(r, "package.json"))) { seen.add(r); yield r; yield* packages(path.join(r, "node_modules")); }
  }
}
function uses(dir, name, target) {
  const m = meta(dir);
  if (!{ ...m.dependencies, ...m.peerDependencies, ...m.optionalDependencies }[name]) return false;
  for (let p = dir; ; p = path.dirname(p)) {
    const r = real(path.join(p, "node_modules", name));
    if (r) return r === target;
    if (p === path.dirname(p)) return false;
  }
}
function load(dir) {
  const i = dir.lastIndexOf(NM); if (i < 0) return "not under node_modules";
  const r = spawnSync(process.execPath, ["--input-type=module", "-e", `await import(${JSON.stringify(dir.slice(i + NM.length))}); process.exit(0)`],
    { cwd: dir.slice(0, i) || "/", timeout: 30000, encoding: "utf8", env: { PATH: process.env.PATH, HOME: "/tmp" } });
  return r.status === 0 ? "" : ((r.stderr || "").split("\n").find((l) => /Error/.test(l)) || "exit " + r.status + " " + (r.signal || "")).trim().slice(0, 200);
}
if (phase === "before") {
  const out = {}, tops = new Set(dirs.map((d) => real(d).split(NM)[0] + NM.slice(0, -1))), all = [];
  for (const t of tops) all.push(...packages(t));
  for (const d of dirs) {
    const t = real(d), name = meta(t).name;
    out[d] = [t, ...all.filter((p) => p !== t && uses(p, name, t)).slice(0, 25)].filter((p) => load(p) === "");
  }
  fs.writeFileSync(state, JSON.stringify(out));
  console.log("CRITFIX_LOADS " + Object.values(out).flat().length);
} else {
  let bad = 0;
  for (const [d, list] of Object.entries(JSON.parse(fs.readFileSync(state, "utf8"))))
    for (const p of list) { const why = load(p); if (why) { bad++; console.log("CRITFIX_BAD " + d + " | " + p.split(NM).pop() + " no longer loads: " + why); } }
  process.exit(bad ? 1 : 0);
}
'''
OLD_PATCH = "tar xzf '/tmp/critfix-npm/"        # the layer the first method left behind


def old_npm_patch(ref):
    """True when a package in this image was replaced by the method that broke the CRM. Read from the layers, so an
    image built on top of such an image is recognised too."""
    if not ref.startswith("critfix/"):
        return False
    rc, out, _ = sh(["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", ref])
    return rc == 0 and OLD_PATCH in out


def rebase_stage(cfg, spec):
    """The second half of a REBASE image: the application on its new base, started exactly as before."""
    q = lambda v: '"%s"' % re.sub(r'([\\"$])', r"\\\1", v)       # noqa: E731 - Dockerfile quoting
    user = cfg.get("User") or "root"
    lines = ["FROM %s" % spec["base"],
             "RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends "
             + " ".join(spec["apt"]) + " && rm -rf /var/lib/apt/lists/*",
             # Same users, same numbers: the files keep their owner.
             "COPY --from=app /etc/passwd /etc/group /etc/"]
    for d in spec["keep"]:
        own = "--chown=%s " % user if d.startswith("home/") else ""
        lines.append("COPY --from=app %s/%s /%s" % (own, d, d))
    lines += ["ENV %s=%s" % (k, q(v)) for k, _, v in (e.partition("=") for e in cfg.get("Env") or [])]
    lines += ["EXPOSE %s" % p for p in sorted(cfg.get("ExposedPorts") or {})]
    lines += ["WORKDIR %s" % (cfg.get("WorkingDir") or "/"), "USER %s" % user, "RUN " + spec["prove"]]
    lines += ["%s %s" % (w, json.dumps(cfg[k])) for w, k in (("ENTRYPOINT", "Entrypoint"), ("CMD", "Cmd")) if cfg.get(k)]
    return lines


def dockerfile_for(base, fam, os_pkgs, npm, user, rebase=None):
    """`rebase`: (the image's own configuration, its REBASE entry)."""
    lines = []
    wanted = sorted({(n, v) for n, v, _ in npm})
    if npm:
        # Nested: every dependency lies inside the package itself, so nothing else in the image can change it.
        lines += ["FROM %s AS npmfetch" % NPM_FETCH_IMAGE]
        lines += ["RUN mkdir -p /p/%d && cd /p/%d && npm init -y >/dev/null && npm install --install-strategy=nested "
                  "--omit=dev --ignore-scripts --legacy-peer-deps --no-audit --no-fund %s@%s" % (i, i, n, v)
                  for i, (n, v) in enumerate(wanted)]
        lines += ["COPY prove.mjs /p/prove.mjs"]
    lines += ["FROM %s%s" % (base, " AS app" if rebase else ""), "USER root"]
    swap_gosu = "gosu" in os_pkgs
    drop_npm = NO_NPM in os_pkgs
    dirs = sorted(p[len(RM):] for p in os_pkgs if p.startswith(RM))
    os_pkgs = [p for p in os_pkgs if p not in ("gosu", NO_NPM) and not p.startswith(RM)]
    if swap_gosu:
        # THE REMOVAL IS A LAYER OF ITS OWN. 23 Dec 2026, reproduced with trivy 0.69.3 and 0.77.0: a file
        # replaced by a symlink inside ONE layer leaves no whiteout, so trivy keeps reporting the binary
        # underneath. Three databases read "30 left" the night gosu had in fact been replaced.
        lines.append("RUN apk add --no-cache su-exec && rm -f /usr/local/bin/gosu")
        lines.append("RUN ln -s /sbin/su-exec /usr/local/bin/gosu && gosu nobody true")
    if os_pkgs and fam == "alpine":
        lines.append("RUN apk upgrade --no-cache " + " ".join(sorted(os_pkgs)))
    elif os_pkgs:
        lines.append("RUN apt-get update && apt-get install -y --only-upgrade --no-install-recommends "
                     + " ".join(sorted(os_pkgs)) + " && rm -rf /var/lib/apt/lists/*")
    if drop_npm:
        lines.append("RUN rm -rf /%s /usr/local/bin/npm /usr/local/bin/npx" % BUNDLED_NPM.rstrip("/"))
    if dirs:
        lines.append("RUN rm -rf " + " ".join("'/%s'" % d for d in dirs))
    if npm:
        lines.append("COPY --from=npmfetch /p /tmp/critfix-npm")
        dirs_ = " ".join("'%s'" % d for _, _, d in npm)
        steps = ["node /tmp/critfix-npm/prove.mjs before /tmp/critfix-npm/state.json " + dirs_]
        steps += ["rm -rf '%s' && cp -a '/tmp/critfix-npm/%d/node_modules/%s' '%s'" % (d, wanted.index((n, v)), n, d)
                  for n, v, d in npm]
        steps += ["printf '%%s\\n' %s >> '%s/%s'" % (" ".join("'%s'" % ln for ln in code), d, path)
                  for n, v, d in npm for want, path, code in MAJORS.values() if (n, v) in {(k[0], want) for k in MAJORS}]
        steps += ["node /tmp/critfix-npm/prove.mjs after /tmp/critfix-npm/state.json"]
        lines.append("RUN set -e; " + "; ".join(steps) + "; rm -rf /tmp/critfix-npm")
    if rebase:
        lines += ["RUN " + rebase[1]["run"]] + rebase_stage(*rebase)
    else:
        lines.append("USER %s" % (user or "root"))
    return "\n".join(lines) + "\n"


_NPM_CALL = re.compile(r"(?:^|[^\w./@-])(?:npm|npx|pnpm|yarn|corepack)(?:$|[\s\"'])")


def npm_unused(ref, argv):
    """True when neither the start command nor a shell script it runs calls a package manager.
    Anything unreadable answers False: the bundled npm then stays and its findings are reported."""
    if any(_NPM_CALL.search(a) for a in argv):
        return False
    rc, out, _ = sh(["docker", "run", "--rm", "--network", "none", "--user", "0", "--entrypoint", "sh", ref, "-c",
                     'for a in "$@"; do p=$(command -v "$a" 2>/dev/null || echo "$a"); '
                     'if [ -f "$p" ] && head -n1 "$p" | grep -q "^#!.*sh"; then cat "$p"; fi; done; echo CRITFIX_READ',
                     "sh"] + list(argv), timeout=60)
    if rc != 0 or "CRITFIX_READ" not in out:
        return False
    code = "\n".join(ln for ln in out.splitlines() if not ln.lstrip().startswith("#"))
    return not _NPM_CALL.search(code)


# Grafana's own name for a data source type whose plugin directory is called something else.
GRAFANA_ALIAS = {"postgres": "grafana-postgresql-datasource"}


def grafana_types(c):
    """The data source types this Grafana has configured, or None when they cannot be read."""
    if _env(c, "GF_DATABASE_TYPE", "sqlite3") != "sqlite3" or _env(c, "GF_DATABASE_URL"):
        return None
    m = next((m for m in c["mounts"] if m.get("Destination", "").rstrip("/") == "/var/lib/grafana"), None)
    db = os.path.join(m.get("Source", ""), "grafana.db") if m else ""
    if not db or not os.path.isfile(db):
        return None
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=10)
        try:
            types = {r[0] for r in con.execute("SELECT DISTINCT type FROM data_source")}
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return {GRAFANA_ALIAS.get(t, t) for t in types}


def unused_plugins(c, found):
    """Bundled Grafana data source plugins that carry findings and that no configured data source uses.
    23 Dec 2026: every Go finding in Grafana sat in 14 bundled plugins, none in the server. Provisioned
    data sources are rows of the same table. No answer, or an empty one, removes nothing."""
    if repo_of(c.get("origin") or c["ref"]) != "grafana/grafana":
        return ()
    used = grafana_types(c)
    if not used:
        return ()
    names = {f["path"].lstrip("/")[len(GRAFANA_BUNDLED):].split("/")[0] for f in found
             if f["path"].lstrip("/").startswith(GRAFANA_BUNDLED)}
    return tuple(GRAFANA_BUNDLED + n for n in sorted(names)
                 if n not in used and re.fullmatch(r"[A-Za-z0-9_-]+", n))


def _build(tag, df):
    d = tempfile.mkdtemp(prefix="critfix-build-", dir=WORK if os.path.isdir(WORK) else None)
    try:
        for name, text in (("Dockerfile", df), ("prove.mjs", PROVE)):
            with open(os.path.join(d, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        rc, out, err = sh(_nice(["docker", "build", "--pull=false", "-t", tag, d]), timeout=1800)
        return rc, out + "\n" + err          # BuildKit talks on stderr, the older builder on stdout
    finally:
        shutil.rmtree(d, ignore_errors=True)


def derive(base, crits, user, argv=(), unused_dirs=()):
    """Build critfix/<repo>:<hash> on top of base. -> (ref, note) or ("", why)."""
    spec = REBASE.get(repo_of(base))
    cfg = (_inspect(base).get("Config") or {}) if spec else {}
    if spec and not cfg.get("Cmd"):
        return "", "its start command cannot be read, so it is not moved to another base"
    unused = (any(f["path"].lstrip("/").startswith(BUNDLED_NPM) for f in crits) and npm_unused(base, argv)) if not spec else False
    fam, os_pkgs, npm, _ = derive_plan(crits, unused, spec["drop"] if spec else unused_dirs, spec["majors"] if spec else None)
    if spec:                          # the old base stays behind, and what nothing uses goes with or without a finding
        os_pkgs = [RM + d for d in spec["drop"]]
    dropped, tag = [], ""
    while not tag:
        if not os_pkgs and not npm:
            return "", "; ".join(dropped) or "nothing patchable in place (Go binaries or unfixed packages)"
        df = dockerfile_for(base, fam, os_pkgs, npm, user, (cfg, spec) if spec else None)
        name = "critfix/%s:%s" % (slug(repo_of(base)).lower().replace(".", "-")[:60],
                                  hashlib.sha256((image_id(base) + df + (PROVE if npm else "")).encode()).hexdigest()[:12])
        if name in (load_json(STATE, {}).get("banned") or {}):
            return "", "%s broke its application before - not used again" % name
        if image_id(name):
            return name, "; ".join(["derived image already built"] + dropped)
        rc, out = _build(name, df)
        if rc == 0:
            tag = name
            continue
        bad = re.findall(r"CRITFIX_BAD (\S+) \| ([^\r\n]+)", out)
        lines = [ln for ln in out.splitlines() if ln.strip()]
        if not npm:
            return "", "derived build failed: %s" % (lines[-1][:200] if lines else "rc %d" % rc)
        # A patch that breaks something is left out, the rest is still made. No reason given: no npm patch at all.
        hit = {d for d, _ in bad} & {d for _, _, d in npm}
        dropped += ["%s left as it is: %s" % ("/".join(d.split("/node_modules/")[-1:]), next(w for x, w in bad if x == d)[:200])
                    for d in sorted(hit)] or ["npm packages left as they are: %s" % (lines[-1][:160] if lines else "rc %d" % rc)]
        npm = [x for x in npm if hit and x[2] not in hit]
    gone = [p for p in os_pkgs if p in ("gosu", NO_NPM) or p.startswith(RM)]
    return tag, ("moved to %s, " % spec["base"] if spec else "") + "derived: %d OS package(s), %d npm package(s)%s" % (
        len(os_pkgs) - len(gone), len(npm), "".join(", %s removed" % (os.path.basename(p) if p.startswith(RM) else p) for p in gone)
        + "".join("; " + d for d in dropped))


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


MAX_START_RESTARTS = 2


def healthy(name, has_health, wait=150):
    """Up, healthy where it declares a healthcheck, and STABLE: three looks in a row with the same
    restart count. One or two restarts while starting are allowed (22 Dec 2026: crm-worker came up
    right after its database was swapped, restarted once, was running, and was rolled back for it).
    A crash loop keeps counting, so it still fails."""
    end = time.time() + wait
    seen, last = 0, None
    while time.time() < end:
        rc, out, _ = sh(["docker", "inspect", "-f", "{{.State.Status}}|{{.RestartCount}}|"
                         "{{if .State.Health}}{{.State.Health.Status}}{{end}}", name])
        if rc == 0:
            status, restarts, health = (out.strip().split("|") + ["", "", ""])[:3]
            n = int(restarts) if restarts.isdigit() else 0
            if status in ("exited", "dead") or n > MAX_START_RESTARTS:
                return False, "status=%s restarts=%s" % (status, restarts)
            if status == "running" and (not has_health or health == "healthy"):
                seen = seen + 1 if n == last else 1
                if seen >= 3:
                    return True, "running" + (", healthy" if has_health else "")
            else:
                seen = 0
            last = n
        time.sleep(5)
    return False, "did not become %s within %ds" % ("healthy" if has_health else "stable", wait)


def last_words(name, n=4):
    """The container's own last log lines: "did not become healthy" names no cause (23 Dec 2026: four CRM
    and Kaneo swaps were rolled back with nothing in the ship log to say why)."""
    rc, out, err = sh(["docker", "logs", "--tail", str(n), name], timeout=30)
    lines = [ln.strip()[:200] for ln in (out + "\n" + err).splitlines() if ln.strip()][-n:]
    return "; its log: " + " | ".join(lines) if rc == 0 and lines else ""


def web_ports(cfg):
    """The TCP ports a service answers on. Joplin's image exposes none and names its port in the environment, so nothing
    looked at its page (25 Dec 2026)."""
    ports = [p[:-4] for p in cfg.get("ExposedPorts") or {} if p.endswith("/tcp")]
    return ports or [e.split("=", 1)[1] for e in cfg.get("Env") or [] if re.fullmatch(r"APP_PORT=\d+", e)]


def lost_address(bindings, listen=None):
    """The address a container publishes on that this server no longer has, or "". It runs until it is recreated, and
    then neither the new image nor the old one can start: joplin-server, 25 Dec 2026, on the address of the VPN that was
    removed five days before."""
    import socket

    def free(ip):
        s = socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind((ip, 0))
            return True
        except OSError:
            return False
        finally:
            s.close()
    ips = {b.get("HostIp") or "" for bs in (bindings or {}).values() for b in bs or []}
    return next((ip for ip in sorted(ips - {"", "0.0.0.0", "::"}) if not (listen or free)(ip)), "")


def pages(name):
    """{port: HTTP code of the front page}, asked from the server itself, past every login gate. A healthcheck
    route can answer while every page is broken: crm-app was "healthy" for a day and served only errors."""
    c = _inspect(name) or {}
    ips = [n.get("IPAddress") for n in ((c.get("NetworkSettings") or {}).get("Networks") or {}).values() if n.get("IPAddress")]
    res = {}
    for p in web_ports(c.get("Config") or {}) if ips else []:
        rc, code, _ = sh(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "15",
                          "http://%s:%s/" % (ips[0], p)], timeout=30)
        res[p] = int(code) if code.strip().isdigit() else 0
    return res


def broken_pages(name, was=None, looks=3):
    """[port=code] still broken after `looks` tries: a server error now, or no answer where `was` had one."""
    bad = []
    for i in range(looks):
        now = pages(name)
        bad = ["%s=%s" % (p, c or "none") for p, c in sorted(now.items()) if c >= 500 or (not c and 0 < (was or {}).get(p, 0) < 500)]
        if not bad:
            return []
        if i < looks - 1:
            time.sleep(10)
    return bad


def edge_ok():
    bad = []
    for h in EDGE_PROBE_HOSTS:
        rc, out, _ = sh(["curl", "-sk", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "15",
                         "--resolve", "%s:443:127.0.0.1" % h, "https://%s/" % h], timeout=30)
        code = out.strip()
        if not code or code == "000" or code.startswith("5"):
            bad.append("%s=%s" % (h, code or "none"))
    return not bad, ", ".join(bad)


def made_for(svc_override, c):
    """The image the stack's OWN files named when this service was first overridden, or ""."""
    lab = svc_override.get("labels") or {}
    if lab.get("critfix.for"):
        return lab["critfix.for"]
    return (project_image(c) or origins().get(c["name"], "")) if svc_override else ""


def _by_table(counts):
    """_exact_counts() text -> {"db schema.table": rows}. A line without a number is not a count."""
    got = {}
    for ln in counts.splitlines():
        k, _, n = ln.rpartition(" ")
        if k and n.isdigit():
            got[k] = int(n)
    return got


def backup_first(c, image=""):
    """NO DATABASE IS TOUCHED WITHOUT A BACKUP THAT WAS RESTORED (operator, 23 Dec 2026). The dump is
    loaded into a throwaway container with no network and every table counted. -> (ok, detail).
    `image` is the one about to go live: the real data is restored into THAT, so the same step proves the
    backup and rehearses the new database.
    Nothing is stopped, so a table may move while it is dumped: the restored count must lie between
    the count before and the count after."""
    user = _env(c, "POSTGRES_USER", "postgres")
    ts = time.strftime("%Y%m%d%H%M%S")
    os.makedirs(BACKUPS, exist_ok=True)
    stem = "%s-before-swap-" % slug(c["name"])
    dump = os.path.join(BACKUPS, stem + ts + ".sql")
    before = _by_table(_exact_counts(c["name"], user)[0])
    if not before:
        return False, "its tables could not be counted"
    rc, _, err = sh(["sh", "-c", "umask 077; docker exec %s pg_dumpall -U %s > %s" % (c["name"], user, dump)],
                    timeout=1800)
    data = open(dump, "rb").read() if os.path.exists(dump) else b""
    if rc != 0 or b"dump complete" not in data[-200:]:
        return False, "the dump is not complete: %s" % err.strip()[-160:]
    after = _by_table(_exact_counts(c["name"], user)[0])
    tmp = "critfix-proof-%s" % ts
    try:
        rc, _, err = sh(["docker", "run", "-d", "--name", tmp, "--network", "none", "--memory", "384m",
                         "-e", "POSTGRES_USER=%s" % user, "-e", "POSTGRES_PASSWORD=x",
                         "-e", "POSTGRES_DB=%s" % _env(c, "POSTGRES_DB", user), image or c["image_id"]], timeout=120)
        if rc != 0:
            return False, "the restore test could not start: %s" % err.strip()[-160:]
        for _ in range(60):
            if sh(["docker", "exec", tmp, "pg_isready", "-U", user])[0] == 0:
                break
            time.sleep(2)
        time.sleep(5)              # the entrypoint restarts postgres once after initdb
        sh(["docker", "exec", "-i", tmp, "psql", "-U", user, "-d", "postgres", "-q", "-v", "ON_ERROR_STOP=0"],
           input=data, timeout=3600)
        restored = _by_table(_exact_counts(tmp, user)[0])
    finally:
        sh(["docker", "rm", "-f", "-v", tmp], timeout=90)
    bad = [k for k in sorted(set(before) | set(restored))
           if k not in before or k not in restored
           or not min(before[k], after.get(k, before[k])) <= restored[k] <= max(before[k], after.get(k, before[k]))]
    if bad:
        return False, "the dump does not restore cleanly: %s" % ", ".join(bad[:5])
    for old in sorted(f for f in os.listdir(BACKUPS) if f.startswith(stem))[:-3]:
        os.remove(os.path.join(BACKUPS, old))
    return True, "backup restored and counted: %d tables, %d rows, %s" % (len(restored), sum(restored.values()), dump)


def swap(c, svc_patch, volumes=None, reason=""):
    """Apply an override for one service, verify, roll back on failure. -> (ok, detail)."""
    if not c["project"] or not c["service"]:
        return False, "not a compose container - nothing safe to swap"
    # A patch that carries volumes is remedy_pgmigrate's: it made and proved its own dump.
    gone = lost_address(c.get("bindings"))
    if gone:
        return False, "not touched: it publishes on %s, which this server no longer has, so it could not start again" % gone
    database = repo_of(c.get("origin") or c["ref"]) == "postgres" and not svc_patch.get("volumes")
    if database:
        ok, proof = backup_first(c, svc_patch.get("image", ""))
        log("   %s before touching %s: %s" % ("backup" if ok else "[!!] NO BACKUP", c["name"], proof))
        if not ok:
            return False, "not touched, no proven backup: " + proof
        tables = set(_by_table(_exact_counts(c["name"], _env(c, "POSTGRES_USER", "postgres"))[0]))
    was = {} if repo_of(c.get("origin") or c["ref"]) == "postgres" else pages(c["name"])
    ov = read_ovr(c["project"])
    before = json.loads(json.dumps(ov))
    # MERGED INTO what an earlier remedy set, never in place of it: joplin's database runs on the
    # volume its migration restored into, and an image-only override would put it back on the old one.
    prior = ov.get("services", {}).get(c["service"], {})
    labels = {"critfix.reason": reason[:200], "critfix.base": c.get("origin") or c["ref"],
              "critfix.for": made_for(prior, c) or c["ref"]}
    ov.setdefault("services", {})[c["service"]] = dict(prior, **svc_patch, labels=labels)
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
    if ok and any(0 < code < 500 for code in was.values()):
        bad = broken_pages(c["name"], was)
        if bad:
            ok, detail = False, "its page worked before and is broken now: " + ", ".join(bad)
    if ok and database:
        now = set(_by_table(_exact_counts(c["name"], _env(c, "POSTGRES_USER", "postgres"))[0]))
        if not tables <= now:
            ok, detail = False, "%d table(s) cannot be read after the swap" % len(tables - now)
    if not ok:
        detail += last_words(c["name"])
        # A pull over the same tag moved it: the way back is the image that WAS running, kept
        # under critfix/rollback before anything was pulled, never the tag name.
        if image_id(c["ref"]) != c["image_id"] and image_id(rollback_tag(c)):
            before.setdefault("services", {})[c["service"]] = dict(
                before.get("services", {}).get(c["service"], {}), image=rollback_tag(c), labels=labels)
        write_ovr(c["project"], before)
        rc2, _, err2 = compose_up(c)
        record(c, svc_patch, "rolled back: " + detail)
        return False, "rolled back (%s)%s" % (detail, "" if rc2 == 0 else "; ROLLBACK FAILED: " + err2.strip()[-160:])
    record(c, svc_patch, detail)
    return True, detail


def record(c, patch, outcome):
    """Every change to a live service, kept: what ran, what runs now, how it went. The first question of any RCA."""
    st = load_json(STATE, {})
    st["swaps"] = (st.get("swaps") or [])[-199:] + [{
        "utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "name": c["name"], "from": c["ref"], "from_id": c["image_id"][:19],
        "to": patch.get("image", ""), "outcome": outcome[:300]}]
    try:
        save_json(STATE, st)
    except OSError as e:                     # the change itself is done; losing its record is said, not fatal
        log("   [!] the change to %s is not in the record (%s)" % (c["name"], type(e).__name__))


# ------------------------------------------------------------- releases rebuilt with a fixed Go

def rebuild_key(name):
    return hashlib.sha256(json.dumps([GO_VERSION, REBUILDS[name]], sort_keys=True).encode()).hexdigest()[:12]


def rebuild_urls(name):
    base = "%s/go-rebuild-%s-%s/%s.tar.gz" % (RELEASES, name, rebuild_key(name), name)
    return base, base + ".sha256"


_WAIT = {"until": None}


def _curl(url, dest):
    """A public address as it is. With a key (private repository) the file of a release through GitHub's API: the address of the browser answers
    404 there. The key goes in on stdin, curl drops it when GitHub sends it on to the store of the file."""
    key = os.environ.get("HERKOS_GH_TOKEN") or ""
    m = re.match(r"https://github\.com/([^/]+/[^/]+)/releases/download/([^/]+)/([^/]+)$", url)
    if not (key and m):
        return sh(["curl", "-fsSL", "--max-time", "600", "-o", dest, url], timeout=630)
    head = ("Authorization: Bearer %s\n" % key).encode()
    rc, out, err = sh(["curl", "-fsSL", "--max-time", "60", "-H", "@-", "https://api.github.com/repos/%s/releases/tags/%s" % m.group(1, 2)], timeout=90, input=head)
    if rc:
        return rc, out, err
    try:
        asset = next((a["url"] for a in json.loads(out).get("assets") or [] if a.get("name") == m.group(3)), "")
    except ValueError:
        asset = ""
    if not asset:
        return 22, "", "%s is not in the release yet" % m.group(3)
    return sh(["curl", "-fsSL", "--max-time", "600", "-H", "@-", "-H", "Accept: application/octet-stream", "-o", dest, asset], timeout=630, input=head)


def _download(url, dest, wait):
    """curl to a file. A 404 while the runner is still building is polled until the run's deadline."""
    while True:
        rc, _, err = _curl(url, dest)
        if rc == 0:
            return ""
        if _WAIT["until"] is None:
            _WAIT["until"] = time.time() + REBUILD_WAIT_S
        if not wait or time.time() >= _WAIT["until"]:
            return err.strip()[-160:] or "curl rc %d" % rc
        time.sleep(30)


def rebuilt_files(name, d, wait=True):
    """The published binaries of one REBUILDS entry, checked, under d/root. -> "" or why not."""
    spec = REBUILDS[name]
    url, sha_url = rebuild_urls(name)
    tgz, sha = os.path.join(d, name + ".tar.gz"), os.path.join(d, name + ".sha")
    # The checksum is uploaded last, so its presence means the build is complete.
    why = _download(sha_url, sha, wait=wait) or _download(url, tgz, wait=False)
    if why:
        return "the rebuilt %s is not published (%s)" % (name, why)
    with open(sha) as fh:
        want = fh.read().strip()
    with open(tgz, "rb") as fh:
        got = hashlib.sha256(fh.read()).hexdigest()
    if got != want:
        return "checksum mismatch on the rebuilt %s - not used" % name
    with tarfile.open(tgz) as tf:
        members = {m.name: m for m in tf.getmembers()}
        if set(members) != set(spec["files"]) or not all(m.isfile() for m in members.values()):
            return "the rebuilt %s holds unexpected files - not used" % name
        for path, m in members.items():
            out = os.path.join(d, "root", path)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as fh:
                shutil.copyfileobj(tf.extractfile(m), fh)
            os.chmod(out, 0o755)
    os.remove(tgz)
    return ""


UNSIGNED = "GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS"


def overlay_plugins(c, base, found, tried):
    """Grafana's bundled data source plugins, the ones in use, with binaries rebuilt from the same release.
    Grafana refuses a plugin whose files differ from its signed MANIFEST, so the manifest goes and exactly these
    plugins are named as allowed without a signature; ours are checked by sha256 instead. -> (ref, findings)"""
    if repo_of(c.get("origin") or c["ref"]) != "grafana/grafana":
        return base, found
    hit = {f["path"].lstrip("/")[len(GRAFANA_BUNDLED):].split("/")[0] for f in found
           if f["path"].lstrip("/").startswith(GRAFANA_BUNDLED)}
    todo = sorted(n for n, x in REBUILDS.items() if x.get("plugin") in hit)
    if not todo:
        return base, found
    if _env(c, UNSIGNED):
        tried.append("%s: the stack sets %s itself, the rebuilt plugins would not load" % (base, UNSIGNED))
        return base, found
    d = tempfile.mkdtemp(prefix="critfix-plug-", dir=WORK if os.path.isdir(WORK) else None)
    try:
        good = []
        for n in todo:
            spec = REBUILDS[n]
            rc, out, _ = sh(["docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", base,
                             "/%s%s/plugin.json" % (GRAFANA_BUNDLED, spec["plugin"])], timeout=60)
            try:
                have = json.loads(out)["info"]["version"] if rc == 0 else "unreadable"
            except (ValueError, KeyError, TypeError):
                have = "unreadable"
            why = "" if have == spec["version"] else "the image has %s, the rebuild is %s" % (have, spec["version"])
            why = why or rebuilt_files(n, d)
            if why:
                tried.append("plugin %s: %s" % (spec["plugin"], why))
            else:
                good.append(n)
        if not good:
            return base, found
        ids = sorted(REBUILDS[n]["plugin"] for n in good)
        files = sorted(p for n in good for p in REBUILDS[n]["files"])
        ref = "critfix/grafana_grafana:%s" % hashlib.sha256(
            "|".join([image_id(base)] + [rebuild_key(n) for n in good]).encode()).hexdigest()[:12]
        with open(os.path.join(d, "Dockerfile"), "w") as fh:
            fh.write("FROM %s\nUSER root\nRUN rm -f %s\n" % (base, " ".join(
                ["'/%s%s/MANIFEST.txt'" % (GRAFANA_BUNDLED, i) for i in ids] + ["'/%s'" % p for p in files]))
                + "".join("COPY root/%s /%s\n" % (p, p) for p in files)
                + "ENV %s=%s\nUSER %s\n" % (UNSIGNED, ",".join(ids), c["user"] or "root"))
        rc, out, err = sh(_nice(["docker", "build", "--pull=false", "-t", ref, d]), timeout=600)
        if rc != 0:
            tried.append("plugins: build failed: %s" % (err or out).strip()[-160:])
            return base, found
        after, blind = scan(ref)
        tried.append("%s: plugins %s rebuilt with Go %s: %s" % (
            ref, ", ".join(ids), GO_VERSION, blind if after is None else "%d CRITICAL/HIGH" % len(after)))
        return (ref, after) if after is not None and len(after) < len(found) else (base, found)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def rebuilt_image(name):
    """-> (ref, "") of the upstream image carrying our rebuilt binaries, or ("", why)."""
    spec = REBUILDS[name]
    ref = "critfix/go-%s:%s" % (name, rebuild_key(name))
    if image_id(ref):
        return ref, ""
    base = ""
    for img in [spec["image"]] + CANDIDATES.get(spec["match"][0], []):
        ok, why = pull(img)
        if ok or image_id(img):
            base = img
            break
    if not base:
        return "", "pull %s failed (%s)" % (spec["image"], why)
    d = tempfile.mkdtemp(prefix="critfix-go-", dir=WORK if os.path.isdir(WORK) else None)
    try:
        why = rebuilt_files(name, d)
        if why:
            return "", why
        with open(os.path.join(d, "Dockerfile"), "w") as fh:
            fh.write("FROM %s\n" % base
                     + "".join("COPY root/%s /%s\n" % (p, p) for p in sorted(spec["files"])))
        rc, out, err = sh(_nice(["docker", "build", "--pull=false", "-t", ref, d]), timeout=600)
        if rc != 0:
            return "", "overlay build failed: %s" % (err or out).strip()[-160:]
        return ref, ""
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ----------------------------------------------------------------------------------- disk space

_PULLED = set()                    # images this run brought in; the ones nothing uses leave again


def tidy():
    """Free what this agent produced and nothing runs. 22 Dec 2026: the Grafana pull died on `no
    space left on device` after a run of pulls and builds. Never forced, so docker itself refuses to
    remove an image a container uses; rollback images and every other project's tags are kept."""
    used = {c["ref"] for c in containers()} | {c["image_id"] for c in containers()}
    keep = set()
    if os.path.isdir(OVR_DIR):
        for f in os.listdir(OVR_DIR):
            keep |= {s.get("image", "") for s in (load_json(os.path.join(OVR_DIR, f), {}).get("services") or {}).values()}
    rc, out, _ = sh(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}", "--filter", "reference=critfix/*"])
    mine = {r for r in out.split() if rc == 0 and not r.startswith("critfix/rollback:")}
    for ref in sorted(mine | _PULLED):
        if ref not in used and ref not in keep and image_id(ref) not in used:
            sh(["docker", "rmi", ref], timeout=120)
    _PULLED.clear()
    sh(["docker", "image", "prune", "-f"], timeout=300)            # untagged layers only
    sh(["docker", "builder", "prune", "-f"], timeout=300)          # build cache only


# ------------------------------------------------------------------------------- the rehearsal

LAB_MEM_MB = 900                   # below this much free memory nothing is rehearsed, so nothing is swapped
LAB_PATHS = ("/", "/login", "/api/health", "/ready", "/metrics")
BROKEN_CODE = re.compile(r"Cannot find module|ERR_MODULE_NOT_FOUND|does not provide an export|Failed to load external module"
                         r"|SyntaxError|ModuleNotFoundError|ImportError|undefined symbol|error while loading shared libraries"
                         r"|Segmentation fault|exec format error|panic: "
                         # Grafana starts without a plugin it cannot load, and every page still answers.
                         r"|Plugin validation failed|Skipping loading plugin due to|Could not (?:initialize|start|register) plugin", re.I)
STAMP = re.compile(r"\bt=\S+\s*|\b\d{4}-\d\d-\d\d[T ][\d:.]+Z?\s*")   # the same line must read the same twice


def _inspect(name):
    rc, out, _ = sh(["docker", "inspect", name])
    try:
        return json.loads(out)[0] if rc == 0 else {}
    except (ValueError, IndexError):
        return {}


def _lab_run(name, net, image, like, envfile, aliases=()):
    """`image` started the way the live container is, with nothing that can reach or change anything real: an
    internal network (no way out, so no mail and no sync), configuration mounted read only, no named volume."""
    cfg, host = like.get("Config") or {}, like.get("HostConfig") or {}
    args = ["docker", "run", "-d", "--name", name, "--network", net, "--env-file", envfile,
            "--memory", str(host.get("Memory") or 512 * 1024 * 1024), "--label", "critfix.lab=1"]
    for a in aliases:
        args += ["--network-alias", a]
    if cfg.get("User"):
        args += ["--user", cfg["User"]]
    if cfg.get("WorkingDir"):
        args += ["--workdir", cfg["WorkingDir"]]
    for m in like.get("Mounts") or []:
        if m.get("Type") == "bind" and not m.get("Source", "").endswith(".sock"):
            args += ["-v", "%s:%s:ro" % (m["Source"], m["Destination"])]
    entry = list(cfg.get("Entrypoint") or [])
    if entry:
        args += ["--entrypoint", entry[0]]
    rc, _, err = sh(args + [image] + entry[1:] + list(cfg.get("Cmd") or []), timeout=120)
    return rc == 0, err.strip()[-200:]


def _observe(name, wait=90):
    """{alive, pages: {"3000/": 307}, broken: [log lines]} once the answers stop changing, or at the end of `wait`."""
    end, last, same = time.time() + wait, None, 0
    seen = {"alive": False, "pages": {}, "broken": []}
    while True:
        d = _inspect(name)
        alive = (d.get("State") or {}).get("Status") == "running"
        ips = [n.get("IPAddress") for n in ((d.get("NetworkSettings") or {}).get("Networks") or {}).values() if n.get("IPAddress")]
        codes = {}
        for port in sorted(web_ports(d.get("Config") or {})) if alive and ips else []:
            for path in LAB_PATHS:
                rc, code, _ = sh(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "15",
                                  "http://%s:%s%s" % (ips[0], port, path)], timeout=30)
                codes[port + path] = int(code) if code.strip().isdigit() else 0
        rc, out, err = sh(["docker", "logs", "--tail", "400", name], timeout=30)
        seen = {"alive": alive, "pages": codes,
                "broken": sorted({STAMP.sub("", ln).strip()[:200] for ln in (out + "\n" + err).splitlines() if BROKEN_CODE.search(ln)})[:5]}
        same = same + 1 if (alive, codes) == last else 0
        last = (alive, codes)
        # Three equal looks 5 s apart. A page that does not answer yet gets the whole time.
        if not alive or (same >= 3 and (any(codes.values()) or not codes)) or time.time() >= end:
            return seen
        time.sleep(5)


def judge_lab(old, new):
    """-> (True | False | None, why). None: the running image cannot be judged in the lab either, so it says nothing."""
    worse = []
    if old["alive"] and not new["alive"]:
        worse.append("it does not stay up")
    worse += ["%s answers %s, today %d" % (p, new["pages"].get(p) or "nothing", c) for p, c in sorted(old["pages"].items())
              if 0 < c < 500 and not 0 < new["pages"].get(p, 0) < 500]
    worse += ["its log: " + ln for ln in new["broken"] if ln not in old["broken"]][:2]
    if worse:
        return False, "; ".join(worse)[:400]
    if not old["alive"]:
        return None, "the running image does not start alone, so the rehearsal says nothing"
    n = sum(0 < c < 500 for c in old["pages"].values())
    return True, "%d page(s) answer as today" % n if n else "stays up, no broken code in its log"


_TRIPPED = []                      # a live failure the rehearsal did not see: no more swaps in this run
_LAB_DUMPS = {}                    # project -> a dump made in this run


def _lab_database(net, name, db):
    """The project's own database, restored from a dump made in this run, under the names the application calls."""
    user = _env(db, "POSTGRES_USER", "postgres")
    if db["project"] not in _LAB_DUMPS:
        rc, out, err = sh(["docker", "exec", db["name"], "pg_dumpall", "-U", user], timeout=1800)
        if rc != 0 or "dump complete" not in out[-200:]:
            return "its database could not be dumped: %s" % err.strip()[-120:]
        _LAB_DUMPS[db["project"]] = out.encode("utf-8")
    envfile = _envfile(db["env"])
    try:
        rc, _, err = sh(["docker", "run", "-d", "--name", name, "--network", net, "--env-file", envfile, "--memory", "384m",
                         "--label", "critfix.lab=1", "--network-alias", db["service"], "--network-alias", db["name"], db["image_id"]],
                        timeout=120)
    finally:
        os.remove(envfile)
    if rc != 0:
        return "the lab database did not start: %s" % err.strip()[-120:]
    for _ in range(60):
        if sh(["docker", "exec", name, "pg_isready", "-U", user])[0] == 0:
            break
        time.sleep(2)
    time.sleep(5)
    rc, _, err = sh(["docker", "exec", "-i", name, "psql", "-U", user, "-d", "postgres", "-q", "-v", "ON_ERROR_STOP=0"],
                    input=_LAB_DUMPS[db["project"]], timeout=3600)
    return "" if rc == 0 else "the lab database could not be filled: %s" % err.strip()[-120:]


def _envfile(env):
    """The container's environment in a file only root can read: it holds passwords, and argv is visible to all."""
    fd, path = tempfile.mkstemp(prefix="critfix-lab-", dir=WORK if os.path.isdir(WORK) else None)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("".join(e + "\n" for e in env if "\n" not in e))
    return path


def lab_sweep():
    """What a killed run left behind."""
    rc, out, _ = sh(["docker", "ps", "-aq", "--filter", "label=critfix.lab=1"])
    if rc == 0 and out.split():
        sh(["docker", "rm", "-f", "-v"] + out.split(), timeout=120)
    rc, out, _ = sh(["docker", "network", "ls", "-q", "--filter", "label=critfix.lab=1"])
    for n in out.split() if rc == 0 else []:
        sh(["docker", "network", "rm", n], timeout=60)


def rehearse(c, image):
    """23 Dec 2026: a patched library went live unseen and every CRM page was an error for a day. Now the patched image
    first runs in a closed copy: the project's data restored, no way out, the live containers untouched. The image that
    runs today goes through the same, and the new one must not be worse. -> (True | False | None, why)"""
    free = mem_available_mb()
    if 0 <= free < LAB_MEM_MB:
        return False, "not rehearsed: %d MB of memory free, %d needed" % (free, LAB_MEM_MB)
    lab_sweep()
    like = _inspect(c["name"])
    if not like:
        return False, "not rehearsed: the running container cannot be read"
    net = "critfix-lab-%d" % int(time.time())
    rc, _, err = sh(["docker", "network", "create", "--internal", "--label", "critfix.lab=1", net], timeout=60)
    if rc != 0:
        return False, "not rehearsed: no closed network (%s)" % err.strip()[-120:]
    # No way out means no time server either, and Joplin does not start without one.
    envfile = _envfile((((like.get("Config") or {}).get("Env")) or []) + ["MAX_TIME_DRIFT=0"])
    try:
        for db in [x for x in containers() if x["project"] == c["project"] and repo_of(x.get("origin") or x["ref"]) == "postgres"]:
            why = _lab_database(net, "%s-db" % net, db)
            if why:
                return False, "not rehearsed: " + why
        seen = []
        for i, img in enumerate((c["image_id"], image)):
            name = "%s-%d" % (net, i)
            ok, err = _lab_run(name, net, img, like, envfile, (c["service"],))
            seen.append(_observe(name) if ok else {"alive": False, "pages": {}, "broken": [err]})
            sh(["docker", "rm", "-f", "-v", name], timeout=90)
        return judge_lab(*seen)
    finally:
        os.remove(envfile)
        sh(["docker", "rm", "-f", "-v", "%s-db" % net, "%s-0" % net, "%s-1" % net], timeout=120)
        sh(["docker", "network", "rm", net], timeout=60)


# ------------------------------------------------------------------------------ the remedies

def rollback_tag(c):
    return "critfix/rollback:%s" % slug(c["name"]).lower()


def keep_rollback(c):
    """Re-tag the running image so a pull over its tag cannot take the way back away."""
    tag = rollback_tag(c)
    sh(["docker", "tag", c["image_id"], tag])
    return tag


def argv_of(c):
    return [str(a) for a in list(c.get("entrypoint") or []) + list(c.get("cmd") or [])]


def best_of(c, base, found, tried):
    """An image and its derived patch, whichever has fewer findings. -> (ref, findings)."""
    if not found:
        return base, found
    dref, note = derive(base, found, c["user"], argv_of(c), unused_plugins(c, found))
    tried.append("%s: %s" % (base, note))
    if dref:
        after, blind = scan(dref)
        tried.append("%s: %s" % (dref, blind if after is None else "%d CRITICAL/HIGH" % len(after)))
        if after is not None and len(after) < len(found):
            base, found = dref, after
    return overlay_plugins(c, base, found, tried)


def remedy_image(c, cur):
    """Every candidate is measured WITH its patch, so a new release that fixes a Go module is not
    passed over because its OS packages are a week behind. The fewest findings win; when a swap does
    not come up, the next best is tried. -> result dict."""
    keep_rollback(c)
    origin = c.get("origin") or c["ref"]
    cands = CANDIDATES.get(origin) or CANDIDATES.get(repo_of(origin)) or [origin]
    tried = []
    old = old_npm_patch(c["ref"])
    if old:
        tried.append("%s: made by the method that broke the CRM, its replacement starts from %s" % (c["ref"], origin))
    options = [] if old else [best_of(c, c["ref"] if image_id(c["ref"]) == c["image_id"] else rollback_tag(c), cur, tried)]
    for cand in cands:
        ok, why = pull(cand)
        if not ok:
            tried.append("%s: pull failed (%s)" % (cand, why))
            if not image_id(cand):          # images built on this box exist only here
                continue
        if old_npm_patch(cand):
            tried.append("%s: made by the method that broke the CRM" % cand)
            continue
        if image_id(cand) == c["image_id"]:
            tried.append("%s: no newer build published" % cand)
            continue
        found, blind = scan(cand)
        if found is None:
            tried.append("%s: %s" % (cand, blind))
            continue
        tried.append("%s: %d CRITICAL/HIGH" % (cand, len(found)))
        options.append(best_of(c, cand, found, tried))
    # Only when a Go binary still has findings: nothing else is worth a download.
    for name in [n for n, spec in REBUILDS.items() if repo_of(origin) in spec["match"]]:
        if not options or any(not left for _, left in options):
            break
        ref, why = rebuilt_image(name)
        found, blind = scan(ref) if ref else (None, why)
        if found is None:
            tried.append("%s rebuilt with Go %s: %s" % (name, GO_VERSION, blind))
            continue
        tried.append("%s rebuilt with Go %s: %d CRITICAL/HIGH" % (name, GO_VERSION, len(found)))
        options.append(best_of(c, ref, found, tried))
    better = sorted((o for o in options if (old or len(o[1]) < len(cur)) and image_id(o[0]) != c["image_id"]),
                    key=lambda o: len(o[1]))
    detail = "no image with fewer findings exists"
    for ref, left in better:
        lab, why = (True, "restored into the new image before the swap") if repo_of(origin) == "postgres" else rehearse(c, ref)
        tried.append("%s: rehearsal %s: %s" % (ref, {True: "passed", False: "FAILED", None: "without a result"}[lab], why))
        if lab is False:
            detail = "not touched, " + why
            continue
        ok, detail = swap(c, {"image": ref}, reason="%s -> %s" % (origin, ref))
        if not ok and lab and detail.startswith("rolled back"):
            _TRIPPED.append("%s passed the rehearsal and failed live: %s" % (c["name"], detail[:200]))
        if ok:
            return {"ok": not left, "swapped": True, "to": ref, "detail": detail, "left": left, "tried": tried}
        tried.append("%s: %s" % (ref, detail))
    return {"ok": False, "swapped": False, "detail": detail, "left": cur, "tried": tried}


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


def remedy_alloy(c, cur):
    """promtail -> Grafana Alloy, config converted by Alloy itself. Same mounts, same env."""
    ok, why = pull(ALLOY_IMAGE)
    if not ok:
        return {"ok": False, "detail": "pull %s failed: %s" % (ALLOY_IMAGE, why), "left": None}
    found, blind = scan(ALLOY_IMAGE)
    if found is None:
        return {"ok": False, "detail": "%s: %s" % (ALLOY_IMAGE, blind), "left": None}
    tried = []
    image, found = best_of(dict(c, user="", entrypoint=[], cmd=[]), ALLOY_IMAGE, found, tried)
    if len(found) >= len(cur):
        return {"ok": False, "detail": "%s itself has %d CRITICAL/HIGH - not an improvement" % (image, len(found)),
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
        with open(src, "w", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as fh:
            fh.write(text)
    rc, out, err = sh(["docker", "run", "--rm", "--network", "none",
                       "--user", "0", "-v", "%s:/in/promtail.yml:ro" % src, "-v", "%s:/out" % outdir,
                       ALLOY_IMAGE, "convert", "--source-format=promtail", "--bypass-errors",
                       "--output=/out/config.alloy", "/in/promtail.yml"], timeout=120)
    conf = os.path.join(outdir, "config.alloy")
    if rc != 0 or not os.path.isfile(conf) or os.path.getsize(conf) < 50:
        return {"ok": False, "detail": "alloy convert failed: %s" % (err or out).strip()[-200:], "left": None}
    patch = {"image": image, "user": "0",
             "command": ["run", "--storage.path=/var/lib/alloy/data",
                         "--server.http.listen-addr=127.0.0.1:12345", "/etc/alloy/config.alloy"],
             "volumes": ["%s:/etc/alloy/config.alloy:ro" % conf]}
    keep_rollback(c)
    ok, detail = swap(dict(c, origin=ALLOY_IMAGE), patch, reason="promtail end of life -> alloy")
    return {"ok": ok and not found, "swapped": ok, "to": image, "detail": detail, "left": found if ok else None,
            "tried": tried}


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
    major = tag_of(c.get("origin") or c["ref"]).split(".")[0].split("-")[0]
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
    upstream = target
    if found is not None:
        target, found = best_of(dict(c, user="", entrypoint=[], cmd=[]), target, found, [])
    if found is None or (len(found) >= len(cur) and not lost_volume(c)):
        return {"ok": False, "detail": "%s is not better (%s)" % (target, blind or "%d CRITICAL/HIGH" % len(found)),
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
        if sh(["docker", "volume", "inspect", vol])[0] == 0:
            vol += "_" + ts          # an existing volume holds somebody's data: never restored over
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
        ok, detail = swap(dict(c, origin=upstream), patch, volumes={"critfix_pgdata": {"external": True, "name": vol}},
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
        return {"ok": ok and not found, "swapped": ok, "to": target, "detail": "%s (dump kept: %s)" % (detail, dump),
                "left": found if ok else None}
    finally:
        for p in peers:
            sh(["docker", "start", p["name"]], timeout=90)


# ------------------------------------------------------------------------------- the server itself

# THE SCANNER IS A SUPPLY-CHAIN DEPENDENCY (v0.69.4 was malicious, Mar 2026), so the exact file is pinned
# by sha256, not only the version. 0.77.0 is an immutable release of 1 Dec 2026; the digest is the one
# GitHub shows for the asset and was matched against a download on 23 Dec 2026. 0.69.3 itself carried
# CVE-2026-54448, CVE-2026-55092 and the CRITICAL grpc CVE-2026-33186.
TRIVY = {"version": "0.77.0", "sha256": "c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6",
         "url": "https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz"}
TRIVY_BIN = "/usr/local/bin/trivy"
HOST_ROOT = "/"                    # the tests put a scratch directory here

# (directory, a path inside it that must exist for it to be the thing described, why nothing needs it)
STALE_DIRS = (
    ("/opt/videodead/frontend/node_modules", "vite", "build tools of a product retired in Dec 2026"),
    ("/opt/colt-stack/venv", "Lib/site-packages", "a WINDOWS virtualenv an old upload carried here"),
)

_KVER = re.compile(r"^linux-(?:image|modules|modules-extra|headers|tools|cloud-tools)-(\d+\.\d+\.\d+-\d+)(?:-[a-z]+)?$")
# Nothing on this box compiles a kernel module or uses perf; these packages only add findings.
_KDEV = re.compile(r"^linux-(?:headers|tools|cloud-tools)-|^linux-(?:virtual|generic|libc-dev)$")
_KHWE = re.compile(r"^linux-image-(?:virtual|generic)-hwe-")
WAY_BACK_S = 2 * 86400
_KIMAGE_META = ("linux-image-virtual", "linux-image-generic")
# What may leave together with linux-libc-dev: compilers and -dev packages, never a running program.
_BUILD_ONLY = re.compile(r"^(?:build-essential|dpkg-dev|(?:gcc|g\+\+)(?:-[\w.-]+)?|[\w.+-]+-dev)$")


def host_trivy():
    rc, out, _ = sh(["trivy", "--version"], timeout=60)
    have = re.search(r"Version:\s*([\d.]+)", out)
    if rc != 0 or not have:
        return "trivy: not installed here - the web deploy installs it"
    if _ver(have.group(1)) >= _ver(TRIVY["version"]):
        return "trivy: %s already" % have.group(1)
    d = tempfile.mkdtemp(prefix="critfix-trivy-", dir=WORK if os.path.isdir(WORK) else None)
    try:
        tgz, new = os.path.join(d, "t.tgz"), os.path.join(d, "trivy")
        rc, _, err = sh(["curl", "-fsSL", "--max-time", "600", "-o", tgz, TRIVY["url"]], timeout=630)
        if rc != 0:
            return "trivy: [!!] download failed (%s) - %s kept" % (err.strip()[-120:], have.group(1))
        with open(tgz, "rb") as fh:
            if hashlib.sha256(fh.read()).hexdigest() != TRIVY["sha256"]:
                return "trivy: [!!] checksum mismatch - %s kept" % have.group(1)
        with tarfile.open(tgz) as tf, open(new, "wb") as fh:
            shutil.copyfileobj(tf.extractfile("trivy"), fh)
        os.chmod(new, 0o755)
        # It must SCAN before it replaces the scanner everything here is measured with.
        rc, out, err = sh([new, "rootfs", "--quiet", "--scanners", "vuln", "--format", "json", "--timeout", "10m", d],
                          timeout=660)
        try:
            ok = rc == 0 and json.loads(out).get("SchemaVersion") == 2
        except (ValueError, AttributeError):
            ok = False
        if not ok:
            return "trivy: [!!] %s does not scan here (%s) - %s kept" % (TRIVY["version"], err.strip()[-120:], have.group(1))
        shutil.copy2(new, TRIVY_BIN + ".new")
        os.replace(TRIVY_BIN + ".new", TRIVY_BIN)
        return "trivy: %s -> %s" % (have.group(1), TRIVY["version"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _tailscale_state():
    rc, out, _ = sh(["tailscale", "status", "--json"], timeout=30)
    try:
        return json.loads(out).get("BackendState", "") if out.strip() else ""
    except ValueError:
        return ""


def host_go(name):
    """A program on the server replaced by the same release built with a fixed Go. The old files are kept beside the
    new ones until the new ones have worked, and go back when they do not. A newer upstream release is left alone.
    tailscaled is asked for its own state before and after: the tunnel must come back as it was."""
    spec, dests = REBUILDS[name], {p: HOST_ROOT + p for p in REBUILDS[name]["files"]}
    if not all(os.path.isfile(x) for x in dests.values()):
        return "%s: not installed here" % name
    rc, out, _ = sh([sorted(dests.values())[0], "--version"], timeout=60)
    have = re.search(r"(\d+\.\d+\.\d+)", out)
    if rc != 0 or not have or _ver(have.group(1)) > _ver(spec["version"]):
        return "%s: %s here, the rebuild is %s - left alone" % (name, have.group(1) if have else "unreadable", spec["version"])

    def digest(path):
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    done = {"key": rebuild_key(name), "sha": {p: digest(x) for p, x in dests.items()}}
    if (load_json(STATE, {}).get("host_go") or {}).get(name) == done:
        return "%s: %s with Go %s already" % (name, spec["version"], GO_VERSION)
    d = tempfile.mkdtemp(prefix="critfix-host-", dir=WORK if os.path.isdir(WORK) else None)
    try:
        why = rebuilt_files(name, d, wait=False)
        if why:
            return "%s: [!!] %s" % (name, why)
        new = {p: os.path.join(d, "root", p) for p in dests}
        for p in dests:                         # it must run here before it replaces anything
            rc, out, err = sh([new[p], "--version"], timeout=60)
            if rc != 0 or spec["version"] not in out:
                return "%s: [!!] the rebuilt %s does not run here (%s)" % (name, p, (err or out).strip()[-120:])
        if name == "trivy":
            rc, out, err = sh([new["usr/local/bin/trivy"], "rootfs", "--quiet", "--scanners", "vuln", "--format", "json",
                               "--timeout", "10m", os.path.join(d, "root")], timeout=660)
            try:
                ok = rc == 0 and json.loads(out).get("SchemaVersion") == 2
            except (ValueError, AttributeError):
                ok = False
            if not ok:
                return "trivy: [!!] the rebuilt one does not scan here (%s) - kept" % err.strip()[-120:]
        daemon = name == "tailscale" and sh(["systemctl", "is-active", "tailscaled"], timeout=30)[0] == 0
        before = _tailscale_state() if daemon else ""

        def put(files):
            for p, src in files.items():
                shutil.copy2(src, dests[p] + ".critfix-new")
                os.chmod(dests[p] + ".critfix-new", 0o755)
                os.replace(dests[p] + ".critfix-new", dests[p])
            if daemon:
                sh(["systemctl", "restart", "tailscaled"], timeout=90)
        old = {p: os.path.join(d, "old-" + os.path.basename(p)) for p in dests}
        for p, x in dests.items():
            shutil.copy2(x, old[p])
        put(new)
        ok = True
        if daemon:
            for _ in range(12):
                time.sleep(5)
                ok = _tailscale_state() == before
                if ok:
                    break
        if not ok:
            put(old)
            return "%s: [!!] its state was %s and did not come back - the old version is running again" % (name, before or "unknown")
        st = load_json(STATE, {})
        st.setdefault("host_go", {})[name] = {"key": rebuild_key(name), "sha": {p: digest(x) for p, x in dests.items()}}
        save_json(STATE, st)
        return "%s: %s -> %s built with Go %s%s" % (name, have.group(1), spec["version"], GO_VERSION,
                                                     ", tunnel state %s as before" % (before or "unknown") if daemon else "")
    except OSError as e:
        return "%s: [!!] %s: %s" % (name, type(e).__name__, e)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def kernel_plan(installed, running, uptime=None):
    """(names to purge, names that must stay) for the installed linux-* packages and `uname -r`.
    A kernel NEWER than the running one is waiting for its reboot and is never touched."""
    m = re.match(r"\d+\.\d+\.\d+-\d+", running)
    if not m or not any(p.startswith("linux-image-" + m.group(0)) for p in installed):
        return [], []                           # cannot tell which kernel is live: nothing is removed
    now = _ver(m.group(0).replace("-", "."))
    drop = []
    for p in installed:
        v = _KVER.match(p)
        old = bool(v) and _ver(v.group(1).replace("-", ".")) < now
        if old and uptime is not None and uptime < WAY_BACK_S and v.group(1).split(".")[:2] != m.group(0).split(".")[:2]:
            continue                            # a new kernel line on its first two days: the old one is the way back
        if old or _KDEV.match(p):
            drop.append(p)
    # With the kernel line of the next LTS in charge, the package that brings the old line goes together with the last old kernel.
    if any(_KHWE.match(p) for p in installed) and any(d.startswith("linux-image-") for d in drop):
        rest = [p for p in installed if p.startswith("linux-image-") and _KVER.match(p) and p not in drop and not p.startswith("linux-image-" + m.group(0))]
        if not rest:
            drop += [p for p in installed if p in _KIMAGE_META]
    return sorted(drop), sorted(set(installed) - set(drop))


def _purge(names, keep):
    """apt-get purge, only when apt's own simulation removes nothing else. -> "" or why not."""
    rc, out, err = sh(["apt-get", "-s", "purge"] + names, timeout=120)
    if rc != 0:
        return "apt cannot plan it: %s" % err.strip()[-160:]
    gone = {ln.split()[1] for ln in out.splitlines() if ln.startswith(("Purg ", "Remv "))}
    extra = sorted(p for p in gone if p not in names and not _BUILD_ONLY.match(p))
    if extra or gone & set(keep) or any(ln.startswith("Inst ") for ln in out.splitlines()):
        return "apt would also change %s" % (", ".join(extra or sorted(gone & set(keep))) or "installed versions")
    metas = [p for p in keep if p in _KIMAGE_META or _KHWE.match(p)]
    if metas:
        sh(["apt-mark", "manual"] + metas, timeout=60)      # the package that brings kernel updates stays
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    rc, out, err = sh(["apt-get", "-y", "purge"] + names, timeout=900, env=env)
    return "" if rc == 0 else "apt purge rc %d: %s" % (rc, (err or out).strip()[-160:])


def host_kernels():
    rc, running, _ = sh(["uname", "-r"])
    rc2, out, _ = sh(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}|${Package}\n", "linux-*"])
    if rc != 0 or not out.strip():
        return "kernel packages: [!!] could not be listed - nothing removed"
    installed = sorted({ln.split("|", 1)[1].strip() for ln in out.splitlines() if ln.startswith("ii")})
    try:
        with open("/proc/uptime") as fh:
            up = float(fh.read().split()[0])
    except (OSError, ValueError, IndexError):
        up = 0.0                                # not known: keep the way back
    drop, keep = kernel_plan(installed, running.strip(), up)
    rc, dkms, _ = sh(["dkms", "status"])
    if rc == 0 and dkms.strip():
        drop = [p for p in drop if not p.startswith("linux-headers")]
    if not drop:
        return "kernel packages: nothing to remove (running %s)" % running.strip()
    why = _purge(drop, keep)
    if why and "linux-libc-dev" in drop:
        drop = [p for p in drop if p != "linux-libc-dev"]
        why = _purge(drop, keep + ["linux-libc-dev"]) if drop else why
    if why:
        return "kernel packages: [!!] %s - nothing removed" % why
    return "kernel packages: removed %s (running %s kept)" % (", ".join(drop), running.strip())


def host_dirs(running):
    lines = []
    for path, marker, why in STALE_DIRS:
        if os.path.islink(path) or not os.path.exists(os.path.join(path, marker)):
            continue
        # cadvisor and node-exporter mount "/" read-only to measure it: that is not a use of this directory.
        used = sorted({c["name"] for c in running for m in c["mounts"] if m.get("Source", "/") != "/"
                       and ((path + "/").startswith(m["Source"].rstrip("/") + "/")
                            or m["Source"].startswith(path + "/"))})
        if used:
            lines.append("%s: [!!] mounted by %s - kept" % (path, ", ".join(used)))
            continue
        shutil.rmtree(path, ignore_errors=True)
        lines.append("%s: %s" % (path, "[!!] not fully removed" if os.path.exists(path) else "removed, " + why))
    return lines


def host_remedies():
    lines = [host_kernels()] + host_dirs(containers()) + [host_trivy(), host_go("trivy"), host_go("tailscale")]
    for ln in lines:
        log("   host: %s" % ln)
    return lines


# ------------------------------------------------------------------------- databases that are down

PID_FILE_LOST = re.compile(r'lock file "postmaster\.pid" is empty|bogus data in lock file "postmaster\.pid"')


def _pgdata_on_host(c):
    pgdata = _env(c, "PGDATA", "/var/lib/postgresql/data")
    m = next((m for m in c["mounts"] if m.get("Destination")
              and (pgdata + "/").startswith(m["Destination"].rstrip("/") + "/")), None)
    return m["Source"].rstrip("/") + pgdata[len(m["Destination"].rstrip("/")):] if m else ""


def copy_as_is(c, src):
    """The stopped database's files, exactly as the crash left them: crash recovery rewrites them, and
    this copy is the way back. -> (ok, detail)"""
    os.makedirs(BACKUPS, exist_ok=True)
    stem = "%s-as-found-" % slug(c["name"])
    dest = os.path.join(BACKUPS, stem + time.strftime("%Y%m%d%H%M%S") + ".tar.gz")
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(src) for f in fs
               if os.path.isfile(os.path.join(d, f)))
    free = disk_free_gb(BACKUPS)
    if size <= 0:
        return False, "no files found at %s" % src
    if 0 <= free < size / 1e9 + 1:
        return False, "%.1f GB of files and only %.1f GB free" % (size / 1e9, free)
    try:
        with tarfile.open(dest, "w:gz") as tf:
            tf.add(src, arcname="data")
        with tarfile.open(dest) as tf:                       # read it back: an unreadable copy is no copy
            n = sum(1 for _ in tf)
    except (OSError, tarfile.TarError) as e:
        return False, "%s: %s" % (type(e).__name__, e)
    for old in sorted(f for f in os.listdir(BACKUPS) if f.startswith(stem))[:-2]:
        os.remove(os.path.join(BACKUPS, old))
    return True, "%s (%d entries, %.0f MB of files)" % (dest, n, size / 1e6)


def revive(c):
    """A Postgres that is not running, looked at BEFORE anything is swapped on top of it. PROVEN on 23 Dec
    2026 from crm-postgres' own log: 22 Dec 21:17:44 UTC "PANIC: could not write ... No space left on
    device", then its crash recovery failed for the same reason, it exited, and nothing ever started it
    again although there was room from 23:28 on. tasks-postgres died the same way, without a last word:
    docker could not write its log either. The first version of this only knew the empty lock file.

    So: an EXITED database, with room on the disk, is started again. Its files are copied first. Recovery
    is Postgres' own (WAL replay); nothing is deleted or reset here. A crash LOOP is not started over and
    over: only the empty lock file is repaired there, everything else is printed."""
    words = last_words(c["name"], 12)
    data = _pgdata_on_host(c)
    lock_lost = bool(PID_FILE_LOST.search(words))
    exited = c["status"] in ("exited", "created", "dead")
    if not lock_lost and not exited:
        return False, "status %s%s" % (c["status"], words)
    if disk_stop():
        return False, "not started, " + disk_stop()
    sh(["docker", "stop", "-t", "30", c["name"]], timeout=90)
    ok, copy = copy_as_is(c, data) if data else (False, "its data directory was not found")
    if not ok:
        return False, "not started, its files could not be copied first: %s%s" % (copy, words)
    log("   copied as found: %s" % copy)
    if lock_lost:
        pid = data + "/postmaster.pid"
        try:
            # Only a file without a process id in it, and only while its container is stopped.
            with open(pid, "rb") as fh:
                empty = not fh.readline().strip().isdigit()
            if empty:
                os.remove(pid)
        except OSError as e:
            words += "; lock file not removed (%s)" % type(e).__name__
    sh(["docker", "start", c["name"]], timeout=90)
    ok, detail = healthy(c["name"], c["has_health"])
    why = "empty postmaster.pid removed, " if lock_lost else "started again, "
    return ok, (why + detail) if ok else detail + last_words(c["name"], 12)


def db_down(c):
    """Exited, unhealthy, or in a crash loop: a loop is caught between two restarts too, where docker
    says "running" and the healthcheck still says "starting"."""
    return (c.get("status", "running") != "running" or c.get("health") == "unhealthy"
            or (c.get("restarts", 0) >= 3 and c.get("health") == "starting"))


def wanted_databases():
    """Every compose Postgres somebody still needs. One that is stopped together with its WHOLE project was
    stopped on purpose (a retired stack) and is neither reported nor started."""
    every = containers(include_stopped=True)
    alive = {c["project"] for c in every if c.get("status", "running") == "running"
             and repo_of(c.get("origin") or c["ref"]) != "postgres"}
    return [c for c in every if c["project"] and repo_of(c.get("origin") or c["ref"]) == "postgres"
            and (c.get("status", "running") == "running" or c["project"] in alive)]


TROUBLE = re.compile(r"PANIC|FATAL|No space left|could not (?:write|open|read|locate|fsync|extend)|invalid|corrupt|bogus"
                     r"|lock file|interrupted|not properly shut down|signal \d+|shut ?down", re.I)


def autopsy(c):
    """What an RCA needs, taken BEFORE any repair, because a repair destroys it. A looping database's
    last lines only repeat the refusal; the line that names the cause is the FIRST trouble after the
    last healthy one, so both ends are kept, with timestamps."""
    rc, out, _ = sh(["docker", "inspect", "-f", "status={{.State.Status}} exit={{.State.ExitCode}} "
                     "oom={{.State.OOMKilled}} restarts={{.RestartCount}} created={{.Created}} "
                     "started={{.State.StartedAt}} finished={{.State.FinishedAt}} image={{.Config.Image}}", c["name"]])
    ev = {"state": out.strip() if rc == 0 else "docker inspect failed", "disk_free_gb": round(disk_free_gb(), 1)}
    rc, o, e = sh(["docker", "logs", "--timestamps", c["name"]], timeout=120)
    lines = sorted(ln.rstrip()[:260] for ln in (o + "\n" + e).splitlines() if ln.strip())
    ready = max([i for i, ln in enumerate(lines) if "ready to accept connections" in ln] or [-1])
    bad = [ln for ln in lines[ready + 1:] if TROUBLE.search(ln)]
    ev.update(log_lines=len(lines), last_ready=lines[ready] if ready >= 0 else "never in this log",
              first_trouble=bad[:12], last_lines=lines[-15:])
    return ev


def databases():
    """-> {project: why} for every project whose Postgres is still down after revive()."""
    down = {}
    for c in wanted_databases():
        if db_down(c):
            ok, detail = revive(c)
            log("   database %s was %s: %s %s" % (c["name"], c["health"] or c["status"], "OK" if ok else "[!!]", detail))
            if not ok:
                down[c["project"]] = "its database %s is down: %s" % (c["name"], detail)
    return down


# ------------------------------------------------------------------------------- orchestration

def lost_volume(c):
    """True when a migration's volume is still declared for this Postgres but no longer mounted.
    22 Dec 2026, 09:44 UTC: an image-only patch replaced joplin-db's override instead of joining it, so
    the database went back to the volume from before the migration."""
    ov = read_ovr(c["project"]) if c["project"] else {}
    return ("critfix_pgdata" in (ov.get("volumes") or {})
            and c["service"] in (ov.get("services") or {}) and repo_of(c.get("origin") or c["ref"]) == "postgres"
            and not any("critfix_pgdata:" in str(v) for sv in ov["services"].values() for v in sv.get("volumes") or []))


def classify(c):
    if c["project"] in PIPELINE_PROJECTS and (c["project"], c["service"]) not in PIPELINE_UPSTREAM:
        return "pipeline"
    if (c["project"], c["service"]) in RETIRE_SERVICES:
        return "retire"
    if lost_volume(c):
        return "pgmigrate"       # what it serves NOW is dumped and restored into a new volume
    special = SPECIAL_REPO.get(repo_of(c["ref"]))
    if special == "pgmigrate" and "alpine" in tag_of(c["ref"]):
        return "image"
    return special or "image"


DISK_FLOOR_GB = 8                  # below this: clean up
DISK_STOP_GB = 4                   # still below this after cleaning: build, pull and scan NOTHING
HOST = []                          # what host_remedies() did in this run


def disk_free_gb(path="/var/lib/docker"):
    try:
        return shutil.disk_usage(path).free / 1e9     # not os.statvfs: the tests also run on Windows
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
    # What an interrupted trivy scan leaves: an exported image each (22 Dec 2026, 18:06 UTC).
    for d in glob.glob(os.path.join(tempfile.gettempdir(), "trivy-*")):
        try:
            if time.time() - os.path.getmtime(d) > 7200:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
    if 0 <= disk_free_gb() < DISK_FLOOR_GB:
        # 23 Dec 2026: 91% used in a quiet hour. Never forced, so docker refuses what is in use after all.
        for size, ref in unused_images():
            rc, _, _ = sh(["docker", "rmi", ref], timeout=300)
            log("   unused image %s: %s (%.1f GB)" % ("removed" if rc == 0 else "kept by docker", ref, size / 1e9))
        sh(["journalctl", "--vacuum-size=300M"], timeout=120)
        sh(["apt-get", "clean"], timeout=120)
    log("   disk: %.1f GB free -> %.1f GB after cleaning what nothing uses" % (free, disk_free_gb()))


KEEP_IMAGE = re.compile(r"rollback|backup|known-good|previous", re.I)


def unused_images(days=3):
    """Tagged images no container (running or not) uses, older than `days`, largest first. Everything in
    them can be pulled or built again from the repositories. Kept: rollback tags and what an override names."""
    rc, out, _ = sh(["docker", "ps", "-aq"])
    ids = out.split()
    rc2, out2, _ = sh(["docker", "inspect", "-f", "{{.Image}} {{.Config.Image}}"] + ids) if ids else (1, "", "")
    if rc != 0 or rc2 != 0:
        return []                                  # what is in use is unknown: nothing is unused
    used = set(out2.split())
    if os.path.isdir(OVR_DIR):
        for f in os.listdir(OVR_DIR):
            for x in (load_json(os.path.join(OVR_DIR, f), {}).get("services") or {}).values():
                used |= {x.get("image", "")} | set((x.get("labels") or {}).values())      # and its original
    rc, out, _ = sh(["docker", "images", "--no-trunc", "--format", "{{.Repository}}:{{.Tag}} {{.ID}}"])
    res = []
    for ln in out.splitlines():
        ref, _, iid = ln.partition(" ")
        if "<none>" in ref or ref in used or iid in used or KEEP_IMAGE.search(ref):
            continue
        rc, info, _ = sh(["docker", "image", "inspect", "-f", "{{.Size}} {{.Created}}", ref])
        size, _, made = info.strip().partition(" ")
        try:
            age = (time.time() - calendar.timegm(time.strptime(made[:19], "%Y-%m-%dT%H:%M:%S"))) / 86400
        except ValueError:
            continue
        if rc == 0 and size.isdigit() and age > days:
            res.append((int(size), ref))
    return sorted(res, reverse=True)


def disk_use():
    """[(GB, what)] - the answer to "what fills it", measured, largest first."""
    paths = [p for g in ("/var/lib/docker/*", "/var/lib/containerd", "/var/lib/docker/volumes/*", "/var/log", "/var/backups",
                         "/var/lib/critfix", "/opt/*", "/usr", "/home", "/root", "/tmp", "/var/cache", "/swap*")
             for p in glob.glob(g)]
    rc, out, _ = sh(["ionice", "-c3", "nice", "-n19", "du", "-xsk"] + paths, timeout=900) if paths else (1, "", "")
    rows = []
    for ln in out.splitlines():
        kb, _, p = ln.partition("\t")
        if kb.isdigit() and p != "/var/lib/docker/volumes":
            rows.append((round(int(kb) / 1e6, 2), p))
    return sorted(rows, reverse=True)


def disk_stop():
    """The CRM's database died on 22 Dec 2026 on a day our own builds and scans filled the disk three
    times. Cleaning was tried and the work went on regardless; now it stops. -> "" or the reason."""
    free = disk_free_gb()
    if 0 <= free < DISK_STOP_GB:
        make_room()
        free = disk_free_gb()
    return "disk: %.1f GB free, the floor is %d GB" % (free, DISK_STOP_GB) if 0 <= free < DISK_STOP_GB else ""


def progress(i, n, start, what):
    pct = int(100 * i / n) if n else 100
    el = int(time.time() - start)
    bar = "#" * (pct // 5) + "." * (20 - pct // 5)
    log("[%s] %3d%%  %d/%d  %02d:%02d  %s" % (bar, pct, i, n, el // 60, el % 60, what))


def _by_severity(found):
    return {"critical": sum(f.get("severity") == "CRITICAL" for f in found),
            "high": sum(f.get("severity") == "HIGH" for f in found)}


def fix(only=None):
    os.makedirs(OVR_DIR, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    if not only:
        HOST[:] = host_remedies()               # first: it also frees the disk the image work needs
    make_room()
    down = databases()
    results = []
    seen_images, cves = {}, {}
    # Databases first (an application cannot pass its health check without one), the shared proxy last.
    todo = [c for c in sorted(containers(), key=lambda x: (x["project"] == "videodead" and x["service"] == "caddy",
                                                           repo_of(x.get("origin") or x["ref"]) != "postgres",
                                                           x["name"]))
            if (not only or only in (c["name"], c["project"])) and classify(c) != "pipeline"]
    start = time.time()
    for i, c in enumerate(todo):
        kind = classify(c)
        full = disk_stop()
        if full:
            log("[X] STOPPED - %s. %d container(s) not measured." % (full, len(todo) - i))
            results += [{"name": x["name"], "ref": x["ref"], "ok": False, "detail": "not measured, " + full}
                        for x in todo[i:]]
            break
        if _TRIPPED:
            log("[X] STOPPED - %s. The rest is left as it is." % _TRIPPED[0])
            results += [{"name": x["name"], "ref": x["ref"], "ok": False, "detail": "not touched, stopped after " + _TRIPPED[0][:120]}
                        for x in todo[i:]]
            break
        progress(i, len(todo), start, "measuring %s (%s)" % (c["name"], c["ref"]))
        if c["image_id"] in seen_images and kind == "image":
            cur = seen_images[c["image_id"]]
        else:
            cur, blind = current_criticals(c)
            if cur is None:
                results.append({"name": c["name"], "ref": c["ref"], "ok": False, "detail": "BLIND: " + blind})
                continue
            seen_images[c["image_id"]] = cur
        cves[c["name"]] = _by_severity(cur)          # zero is a measurement too: Grafana shows it
        if not cur and kind != "retire" and not lost_volume(c) and not (kind == "image" and old_npm_patch(c["ref"])):
            continue
        log("== %s (%s): %d CRITICAL/HIGH, remedy: %s" % (c["name"], c["ref"], len(cur), kind))
        if c["project"] in down and repo_of(c.get("origin") or c["ref"]) != "postgres" and kind != "retire":
            # Every swap would be rolled back for a reason that has nothing to do with the image.
            log("   [!!] not swapped: %s" % down[c["project"]])
            results.append({"name": c["name"], "ref": c["ref"], "ok": False, "before": len(cur), "left": cur,
                            "detail": "not swapped, " + down[c["project"]]})
            continue
        if kind == "retire":
            r = remedy_retire(c, RETIRE_SERVICES[(c["project"], c["service"])])
        elif kind == "alloy":
            r = remedy_alloy(c, cur)
        elif kind == "pgmigrate":
            r = remedy_pgmigrate(c, cur)
        else:
            r = remedy_image(c, cur)
        if r.get("left") is None:
            r["left"] = cur
        if r.get("swapped") and repo_of(c.get("origin") or c["ref"]) == "postgres":
            down.pop(c["project"], None)        # it came up on the new image
        cves[c["name"]] = _by_severity(r["left"])
        r.update(name=c["name"], ref=c["ref"], before=len(cur))
        results.append(r)
        tidy()
        log("   %s %s" % ("OK" if r["ok"] else "[!!]", r.get("detail", "")))
        for t in r.get("tried", []):
            log("      tried: %s" % t)
    progress(len(todo), len(todo), start, "done")
    st = load_json(STATE, {})
    st["origins"] = origins(st)
    st["cves"] = dict(st.get("cves") or {}, **cves) if only else cves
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
        ov = read_ovr(c["project"])
        svc = (ov.get("services") or {}).get(c["service"], {})
        want, was = svc.get("image"), made_for(svc, c)
        if want and was and c["ref"] not in (want, was) and not c["ref"].startswith("critfix/"):
            # The stack now names ANOTHER image: this patch belongs to the previous release and putting
            # it back would undo the upgrade. An override that also moved the data stays (its volume is
            # where the data is) and is left for --fix to measure.
            if not svc.get("volumes"):
                ov["services"].pop(c["service"])
                write_ovr(c["project"], ov)
            log("%s now runs %s, not %s - the old patch is not put back" % (c["name"], c["ref"], was))
            continue
        if want and image_id(want) and image_id(want) != c["image_id"]:
            rc, _, err = compose_up(c)
            log("re-applied %s -> %s: %s" % (c["name"], want, "ok" if rc == 0 else err.strip()[-160:]))
            n += 1
    return n


def heal_databases():
    """`ship.py --databases`, the first phase of every ship, and the hourly timer. Every compose
    Postgres, RUNNING OR NOT. For one that is down: the evidence first (autopsy), then the one known
    repair, then the running containers of its project restarted so they reconnect. Nothing is swapped."""
    out = {}
    for c in wanted_databases():
        state = c["health"] or c["status"]
        if not db_down(c):
            log("   database %-16s %-9s OK" % (c["name"], state))
            out[c["name"]] = {"state": state, "ok": True}
            continue
        ev = autopsy(c)
        log("   database %-16s %-9s DOWN" % (c["name"], state))
        log("      %s   disk: %s GB free" % (ev["state"], ev["disk_free_gb"]))
        log("      last time it was ready: %s" % ev["last_ready"])
        log("      the first trouble after that:")
        for ln in ev["first_trouble"] or ["(none matched)"]:
            log("      | " + ln)
        log("      its last lines:")
        for ln in ev["last_lines"]:
            log("      | " + ln)
        ok, detail = revive(c)
        log("   database %s: %s %s" % (c["name"], "REVIVED" if ok else "[!!] still down", detail))
        rest = []
        if ok:
            for x in containers():
                if x["project"] == c["project"] and x["name"] != c["name"]:
                    sh(["docker", "restart", "-t", "30", x["name"]], timeout=120)
                    rest.append(x["name"])
            log("   restarted so they reconnect: %s" % (", ".join(rest) or "nothing else running"))
        out[c["name"]] = {"state": state, "ok": ok, "detail": detail, "restarted": rest, "evidence": ev}
    return out


def heal_stopped():
    """Services that should run and do not, while the rest of their project does. Started once; what does not come up is
    reported with Docker's own reason. Until 25 Dec 2026 only running containers were looked at, so "every service answers"
    was printed over a dead one. -> {name: {ok, detail}}"""
    res, all_ = {}, containers(include_stopped=True)
    alive = {c["project"] for c in all_ if c["status"] == "running"}
    for c in all_:
        if (not c["project"] or c["project"] not in alive or c["status"] in ("running", "restarting", "paused")
                or repo_of(c.get("origin") or c["ref"]) == "postgres" or (c["project"], c["service"]) in RETIRE_SERVICES):
            continue
        if c.get("restart", "no") == "no":
            continue
        rc, _, err = sh(["docker", "start", c["name"]], timeout=120)
        ok = rc == 0 and healthy(c["name"], c["has_health"])[0]
        why = "it was %s" % c["status"] if ok else "it is not running (%s): %s" % (
            c["status"], (err or c.get("error") or "").strip()[-220:] or last_words(c["name"])[2:] or "no reason given")
        log("   %s %s" % (c["name"], "STARTED, " + why if ok else "is DOWN: " + why))
        res[c["name"]] = {"ok": ok, "detail": ("started again, " if ok else "") + why}
    return res


def heal_pages(down=()):
    """Every running compose service whose front page answers with a server error. When the image is one of ours,
    the stack's own image is started instead; if that repairs the page, ours is banned and every service of the
    project that ran it goes back too. If it does not, the image was not the reason and is put back. `down`:
    projects without a database, whose pages cannot work. -> {name: {ok, detail}} of the broken ones."""
    res = heal_stopped()
    st = load_json(STATE, {})
    for c in containers():
        if not c["project"] or c["project"] in down or repo_of(c.get("origin") or c["ref"]) == "postgres":
            continue
        bad = broken_pages(c["name"])
        if not bad:
            continue
        what = "its page answers %s" % ", ".join(bad)
        log("   page of %s is BROKEN: %s, image %s%s" % (c["name"], ", ".join(bad), c["ref"], last_words(c["name"], 6)))
        res[c["name"]] = {"ok": False, "detail": what}
        ov = read_ovr(c["project"])
        mine = (ov.get("services") or {}).get(c["service"], {}).get("image", "")
        own = project_image(c)
        if not mine.startswith("critfix/") or not own or mine in (st.get("not_the_image") or {}):
            continue
        if not image_id(own) and not pull(own)[0]:
            log("   its own image %s is not here and cannot be pulled" % own)
            continue
        before = json.loads(json.dumps(ov))
        _back(ov, c["service"])
        write_ovr(c["project"], ov)
        rc, _, _ = compose_up(c)
        ok = rc == 0 and healthy(c["name"], c["has_health"])[0] and not broken_pages(c["name"])
        if not ok:
            write_ovr(c["project"], before)
            compose_up(c)
            st.setdefault("not_the_image", {})[mine] = what
            save_json(STATE, st)
            log("   %s is broken with its own image too - that was not the reason" % c["name"])
            continue
        for svc in [n for n, v in (ov.get("services") or {}).items() if v.get("image") == mine]:
            _back(ov, svc)
            write_ovr(c["project"], ov)
            compose_up(c, svc)
        st.setdefault("banned", {})[mine] = "%s: %s" % (c["name"], what)
        save_json(STATE, st)
        res[c["name"]] = {"ok": True, "detail": "%s with our patched image %s; repaired by its own image %s" % (what, mine, own)}
        log("   page of %s: REPAIRED, runs its own image %s again" % (c["name"], own))
    if not res:
        log("   pages: every service on this server answers without a server error")
    return res


def _back(ov, svc):
    """Take our image out of an override; a moved volume or anything else an earlier remedy set stays."""
    ov["services"][svc].pop("image", None)
    if not set(ov["services"][svc]) - {"labels"}:
        ov["services"].pop(svc)


def projects_down(dbs):
    names = {n for n, v in dbs.items() if not v["ok"]}
    return {c["project"] for c in containers(include_stopped=True) if c["name"] in names}


DEPLOY_LOCK = "/opt/colt-stack/.deploy.lock"


def tell(text):
    """Telegram through colt-web, by the one path that already exists (dbbackup.notify)."""
    try:
        spec = importlib.util.spec_from_file_location("dbbackup_agent", "/opt/dbbackup/agent.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.notify(text)
    except Exception as e:
        log("   [!] alert NOT sent (%s: %s): %s" % (type(e).__name__, e, text))
        return False


def watch():
    """Hourly. The CRM was down for 12+ hours and a person found it. Alerts on the CHANGE only."""
    if os.path.exists(DEPLOY_LOCK):
        log("   a deploy is running - databases not judged while it recreates them")
        return
    make_room()
    res = heal_databases()
    st = load_json(STATE, {})
    apps = heal_pages(projects_down(res))
    st = load_json(STATE, {})                        # heal_pages writes it too
    broken, knew = sorted(n for n, v in apps.items() if not v["ok"]), st.get("pages_down") or []
    for n, v in sorted(apps.items()):
        if v["ok"]:
            tell("%s was broken and is repaired: %s" % (n, v["detail"][:300]))
        elif n not in knew:
            tell("BROKEN PAGE: %s, %s. Run: python ship.py --databases" % (n, v["detail"][:300]))
    now, was = sorted(n for n, v in res.items() if not v["ok"]), st.get("db_down") or []
    for n, v in sorted(res.items()):
        if "evidence" in v and v["ok"]:
            tell("Database %s was down and is repaired: %s" % (n, v["detail"][:300]))
        elif n in now and n not in was:
            tell("DATABASE DOWN: %s, its project does not work. First trouble: %s. Run: python ship.py --databases"
                 % (n, (v["evidence"]["first_trouble"] or ["not named in its log"])[0][:300]))
    full = disk_stop()
    if full and not st.get("disk_low"):
        tell("Production %s. Databases stop when it reaches zero." % full)
    free = disk_free_gb()
    tight = 0 <= free < DISK_FLOOR_GB                # cleaning was already tried, above
    if tight and not full and not st.get("disk_tight"):
        tell("Production disk is getting full: %.1f GB free after cleaning. Largest: %s"
             % (free, ", ".join("%s %.1f GB" % (p, g) for g, p in disk_use()[:4])))
    if broken != knew or now != was or bool(full) != bool(st.get("disk_low")) or tight != bool(st.get("disk_tight")):
        st.update(pages_down=broken, db_down=now, disk_low=bool(full), disk_tight=tight)
        save_json(STATE, st)


def main(argv):
    if "--databases" in argv:
        make_room()
        log("   disk: %.1f GB free. What uses the most:" % disk_free_gb())
        for gb, what in disk_use()[:14]:
            log("      %6.1f GB  %s" % (gb, what))
        res = heal_databases()
        apps = heal_pages(projects_down(res))
        print("CRITFIX_JSON " + json.dumps({"databases": res, "pages": apps, "disk": disk_stop()}))
        return 0 if all(v["ok"] for v in list(res.values()) + list(apps.values())) else 3
    if "--reassert" in argv:
        n = reassert()
        watch()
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
    apps = heal_pages()                 # the last word of a ship: does every service still show a page
    print("CRITFIX_JSON " + json.dumps({"pages": apps, "results": [
        {"name": r["name"], "ref": r["ref"], "ok": r.get("ok", False), "to": r.get("to", ""),
         "detail": r.get("detail", ""), "before": r.get("before", 0),
         "left": [(f["id"], f["pkg"], f["status"], f.get("severity", "")) for f in (r.get("left") or [])],
         "tried": r.get("tried", [])} for r in results], "unresolved": left, "host": HOST}, separators=(",", ":")))
    return 0 if left == 0 else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

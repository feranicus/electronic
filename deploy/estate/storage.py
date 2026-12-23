#!/usr/bin/env python3
"""storage - what fills a droplet, what is needed, what is junk. Runs ON the droplet, production and staging alike.

    storage.py             measure and print one STORAGE_JSON line
    storage.py --clean     remove the junk first, then measure (every ship, under the deploy lock)
    storage.py --nightly   the same from the timer, but never while a deploy runs

Every ship ran `docker image prune -f`, and Docker's own manual says what that does: "Unused tagged images are
kept". Every image GitHub builds carries its commit as a tag, so every version ever pulled stayed on both
droplets (23 Dec 2026).

THE TOOLS are the ones Docker and Ubuntu ship for this, set up by housekeeping(): Docker's build cache limit and log
rotation (/etc/docker/daemon.json), journald's size limit, logrotate, systemd-tmpfiles, unattended-upgrades, apt's own
cleaning, trivy's own cleaning. This file only adds what none of them does: old TAGGED images.

THE POLICY, one home (KEEP_PREVIOUS, CACHE_GB, JOURNAL_MB below)
  needed      used by a container, running or stopped
  way back    the newest unused version of each image that still runs here, and every rollback tag
  junk        older versions, untagged layers, build cache above its limit, old journal, package cache, scan cache,
              images of programs that no longer run here. Everything in here can be pulled or built again.
  you decide  volumes nothing uses, folders of retired projects, very large logs, an image that was built on this
              server and belongs to nothing that runs. They can hold data that
              exists nowhere else, so nothing here is ever removed by a script.
Never forced: docker itself refuses to remove what is in use. When docker does not answer, nothing is junk.
"""
import calendar
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

KEEP_PREVIOUS = 1
MIN_AGE_H = 24                 # a build or pull that is not started yet is not an old version
CACHE_GB = 5                   # build cache: the most recently used 5 GB stay, the rest goes
STALE_DAYS = 14                # an image of a program that no longer runs here, pulled longer ago than this
JOURNAL_MB = 300
BIG_LOG_MB = 200
WAY_BACK = re.compile(r"rollback|backup|known-good|previous", re.I)
# Retired in estate.py. A folder or stack that carries one of these names belongs to no live site.
RETIRED = re.compile(r"klima|polara|jev|godeyes|videodead|amnezia", re.I)
# The shared proxy, Loki, Grafana and Prometheus still run from the VideoDead stack: named, not a candidate.
STILL_NEEDED = re.compile(r"videodead", re.I)


def sh(args, timeout=300):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)


def size(text):
    """docker's "1.23GB" -> bytes."""
    m = re.match(r"\s*([\d.]+)\s*([kKMGT]?)(i?)B", text or "")
    if not m:
        return 0
    return float(m.group(1)) * (1024 if m.group(3) else 1000) ** " KMGT".index(m.group(2).upper() or " ")


def when(text):
    try:
        return calendar.timegm(time.strptime((text or "")[:19].replace(" ", "T"), "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def du(paths, timeout=900):
    paths = [p for p in paths if os.path.exists(p)]
    if not paths:
        return {}
    rc, out, _ = sh(["ionice", "-c3", "nice", "-n19", "du", "-xsk"] + paths, timeout)
    return {p: int(kb) * 1024 for kb, _, p in (ln.partition("\t") for ln in out.splitlines()) if kb.isdigit()}


def images():
    """[{ref, id, bytes, created, used}] or None when docker did not answer completely."""
    rc, out, _ = sh(["docker", "ps", "-aq"])
    if rc != 0:
        return None
    used, behind = set(), set()
    if out.split():
        rc, ins, _ = sh(["docker", "inspect", "-f", "{{.Image}} {{.Config.Image}}"] + out.split())
        if rc != 0:
            return None
        used = set(ins.split())
    for f in glob.glob("/opt/critfix/overrides/*.yml"):          # patched images a stack is about to start
        try:
            with open(f, encoding="utf-8") as fh:
                svcs = (json.load(fh).get("services") or {}).values()
            used |= {s.get("image", "") for s in svcs}
            # The stack's own image is the way back when a patched one breaks its page (the CRM, 23 Dec 2026).
            behind |= {v for s in svcs for k, v in (s.get("labels") or {}).items() if k in ("critfix.for", "critfix.base")}
        except (OSError, ValueError):
            return None
    rc, out, _ = sh(["docker", "system", "df", "-v", "--format", "{{json .Images}}"])
    try:
        rows = json.loads(out)
        assert isinstance(rows, list)
    except (ValueError, AssertionError):
        return None
    ids, res, came = {}, [], {}
    rc, full, _ = sh(["docker", "images", "--no-trunc", "--format", "{{.ID}} {{.CreatedAt}}"])
    for ln in full.splitlines():
        iid, _, made = ln.partition(" ")
        ids[iid.split(":")[-1][:12]] = (iid, when(made))
    if ids:
        rc, meta, _ = sh(["docker", "image", "inspect", "-f", "{{.Id}}|{{json .Metadata.LastTagTime}}|{{len .RepoDigests}}"]
                         + sorted({i for i, _ in ids.values()}))
        for ln in meta.splitlines():
            iid, t, n = (ln.split("|") + ["", ""])[:3]
            came[iid] = (when(t.strip('"')), n.strip() not in ("", "0"))
    for r in rows:
        short = r.get("ID", "").split(":")[-1][:12]
        iid, made = ids.get(short, (r.get("ID", ""), None))
        ref = "%s:%s" % (r.get("Repository"), r.get("Tag"))
        res.append({"ref": ref, "repo": r.get("Repository"), "id": iid, "created": made,
                    "came": came.get(iid, (None, False))[0], "pullable": came.get(iid, (None, False))[1],
                    # UniqueSize: what really comes free. Size counts shared layers again for every version.
                    "bytes": size(r.get("UniqueSize") or r.get("Size")), "full": size(r.get("Size")),
                    "behind": ref in behind, "used": iid in used or ref in used or str(r.get("Containers", "0")) not in ("0", "N/A", "")})
    return res


def judge(rows, now=None):
    """Adds the verdict to every image."""
    now, seen = now or time.time(), {}
    # ghcr.io/x/web, x/web and web are one program: the name after the last slash decides whether it runs here.
    live = {r["repo"].rsplit("/", 1)[-1] for r in rows if r["used"]}
    for r in sorted(rows, key=lambda r: -(r["created"] or 0)):
        if r["used"]:
            r["verdict"], r["why"] = "needed", "a container uses it"
        elif r.get("behind"):
            r["verdict"], r["why"] = "way back", "the original of a patched image that runs"
        elif WAY_BACK.search(r["ref"]):
            r["verdict"], r["why"] = "way back", "rollback copy"
        elif r["created"] is None or now - r["created"] < MIN_AGE_H * 3600:
            r["verdict"], r["why"] = "way back", "less than a day old"
        elif "<none>" not in r["ref"] and r["repo"].rsplit("/", 1)[-1] not in live:
            came = r.get("came")
            if not came or came < 0 or now - came < STALE_DAYS * 86400:
                r["verdict"], r["why"] = "way back", "used within %d days, or a base image" % STALE_DAYS
            elif r.get("pullable"):
                r["verdict"], r["why"] = "junk", "nothing here runs this program, it can be pulled again"
            else:
                r["verdict"], r["why"] = "you decide", "built on this server, nothing here runs this program"
        elif "<none>" not in r["ref"] and seen.get(r["repo"], 0) < KEEP_PREVIOUS:
            seen[r["repo"]] = seen.get(r["repo"], 0) + 1
            r["verdict"], r["why"] = "way back", "the version before the running one"
        else:
            r["verdict"], r["why"] = "junk", "an older version nothing uses"
    return rows


def cache_bytes():
    rc, out, _ = sh(["docker", "system", "df", "--format", "{{.Type}}|{{.Size}}"])
    return next((size(ln.split("|")[1]) for ln in out.splitlines() if ln.startswith("Build Cache|")), None) if rc == 0 else None


def trim_cache():
    """23 Dec 2026: "older than 48 hours" removed nothing on the test platform, because its 27 GB were rebuilt every
    day. A SIZE limit works. -> what was measured, never what was intended."""
    was = cache_bytes()
    if was is None:
        return "build cache: docker did not say how large it is"
    if was <= CACHE_GB * 1e9:
        return "build cache: %.1f GB, limit %d GB" % (was / 1e9, CACHE_GB)
    err = ""
    for flag in ("--keep-storage", "--max-used-space"):            # the older and the newer name of one option
        rc, _, err = sh(["docker", "builder", "prune", "-af", flag, "%dGB" % CACHE_GB], 1800)
        if rc == 0:
            break
    now = cache_bytes()
    now = was if now is None else now
    return "build cache: %.1f GB -> %.1f GB, limit %d GB%s" % (was / 1e9, now / 1e9, CACHE_GB, "" if now <= CACHE_GB * 1.1e9 else
                                                                "  [!!] still above it: " + (err.strip()[-160:] or "docker says it is in use"))


DAEMON = "/etc/docker/daemon.json"
# Not apt-daily-upgrade.timer: patchwatch installs the updates here, and a second one could reboot at another time.
TIMERS = {"logrotate.timer": "log files rotated", "systemd-tmpfiles-clean.timer": "old temporary files removed",
          "fstrim.timer": "freed blocks returned to the disk"}
FILES = {
    "/etc/systemd/journald.conf.d/50-estate.conf": "# Managed by deploy/estate/storage.py\n[Journal]\nSystemMaxUse=%dM\n" % JOURNAL_MB,
    "/etc/apt/apt.conf.d/52-estate-cleanup": "// Managed by deploy/estate/storage.py\n"
        'APT::Periodic::AutocleanInterval "7";\nUnattended-Upgrade::Remove-Unused-Kernel-Packages "true";\n'
        'Unattended-Upgrade::Remove-New-Unused-Dependencies "true";\n',
}


def daemon_config(have):
    """Docker's own limits merged into what is there. Nothing somebody set is changed."""
    want = json.loads(json.dumps(have))
    gc = want.setdefault("builder", {}).setdefault("gc", {})
    if "policy" not in gc:
        gc.setdefault("enabled", True)
        gc.setdefault("defaultKeepStorage", "%dGB" % CACHE_GB)
    if want.get("log-driver", "json-file") == "json-file":
        want.setdefault("log-driver", "json-file")
        want["log-opts"] = dict({"max-size": "20m", "max-file": "3"}, **(want.get("log-opts") or {}))
    return want


def docker_limits(apply):
    """-> (state, line). Docker reads the file when it starts. It is never restarted here, because that stops every
    site: the test platform restarts in every ship, and production gets the file only after it worked there."""
    try:
        with open(DAEMON, encoding="utf-8") as fh:
            have = json.load(fh)
    except FileNotFoundError:
        have = {}
    except (OSError, ValueError) as e:
        return "unknown", "docker limits: [!!] %s cannot be read (%s), left alone" % (DAEMON, type(e).__name__)
    want = daemon_config(have)
    if want == have:
        rc, t, _ = sh(["systemctl", "show", "docker", "-p", "ActiveEnterTimestampMonotonic", "--value"])
        try:
            with open("/proc/uptime") as fh:
                started = time.time() - float(fh.read().split()[0]) + int(t) / 1e6
            live = rc == 0 and int(t) > 0 and started > os.path.getmtime(DAEMON)
        except (OSError, ValueError):
            live = False
        return ("active", "docker limits: active (build cache %d GB, 3 log files of 20 MB per new container)" % CACHE_GB) if live else \
            ("waiting", "docker limits: written, active after the next restart of docker")
    if not apply:
        return "not yet", "docker limits: written here once the test platform has restarted with them"
    tmp = DAEMON + ".new"
    os.makedirs(os.path.dirname(DAEMON), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(want, fh, indent=2)
    os.chmod(tmp, 0o644)
    rc, out, err = sh(["dockerd", "--validate", "--config-file=" + tmp])
    if rc != 0:
        os.remove(tmp)
        return "refused", "docker limits: [!!] docker refuses the new settings, nothing changed: %s" % (err or out).strip()[-160:]
    if have:
        shutil.copy2(DAEMON, DAEMON + ".before-estate")
    os.replace(tmp, DAEMON)
    return "waiting", "docker limits: written and checked by docker, active after its next restart"


def housekeeping(docker_ok):
    """The tools Ubuntu and Docker ship, switched on and read back. -> (docker state, [lines])"""
    lines = []
    for path, text in FILES.items():
        try:
            with open(path, encoding="utf-8") as fh:
                same = fh.read() == text
        except OSError:
            same = False
        if not same:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as fh:
                fh.write(text)
            os.chmod(path + ".tmp", 0o644)
            os.replace(path + ".tmp", path)
            if "journald" in path:
                sh(["systemctl", "restart", "systemd-journald"])
    lines.append("system journal: at most %d MB (journald)" % JOURNAL_MB)
    for unit, what in TIMERS.items():
        rc, _, _ = sh(["systemctl", "is-active", unit])
        if rc != 0:
            sh(["systemctl", "enable", "--now", unit])
            rc, _, _ = sh(["systemctl", "is-active", unit])
        lines.append("%s: %s (%s)" % (what, "on" if rc == 0 else "[!!] OFF", unit))
    if shutil.which("snap"):
        sh(["snap", "set", "system", "refresh.retain=2"])
        lines.append("snaps: 2 versions kept")
    state, line = docker_limits(docker_ok)
    return state, lines + [line]


def clean():
    """-> [what was done]"""
    done, before = [], shutil.disk_usage("/").free
    rows = images()
    if rows is None:
        return ["docker did not answer completely: no image was removed"]
    gone = kept = 0
    for r in judge(rows):
        if r["verdict"] == "junk":
            rc, _, _ = sh(["docker", "rmi", r["id"] if "<none>" in r["ref"] else r["ref"]])
            gone, kept = gone + (rc == 0), kept + (rc != 0)
    done.append("old image versions removed: %d%s" % (gone, ", kept because docker still needs them: %d" % kept if kept else ""))
    sh(["docker", "image", "prune", "-f"])
    done.append(trim_cache())
    if shutil.which("trivy") and du(["/root/.cache/trivy/fanal"]).get("/root/.cache/trivy/fanal", 0) > 1e9:
        rc, _, _ = sh(["trivy", "clean", "--scan-cache"])
        done.append("scan cache of trivy %s" % ("emptied" if rc == 0 else "NOT emptied (rc %d)" % rc))
    for d in glob.glob(os.path.join(tempfile.gettempdir(), "trivy-*")):
        if time.time() - os.path.getmtime(d) > 7200:
            shutil.rmtree(d, ignore_errors=True)
            done.append("leftover of a broken scan removed: " + d)
    sh(["journalctl", "--vacuum-size=%dM" % JOURNAL_MB])
    sh(["apt-get", "clean"])
    done.append("system journal cut to %d MB, package cache emptied" % JOURNAL_MB)
    done.append("freed: %.1f GB" % ((shutil.disk_usage("/").free - before) / 1e9))
    return done


def measure():
    rows = []

    def add(kind, what, b, verdict, why):
        if b >= 20e6:
            rows.append({"kind": kind, "what": what, "gb": round(b / 1e9, 2), "verdict": verdict, "why": why})
    imgs = images()
    for r in judge(imgs) if imgs is not None else []:
        add("image", r["ref"], r["bytes"], r["verdict"], r["why"])
    shared = du(["/var/lib/docker", "/var/lib/containerd"])
    rc, out, _ = sh(["docker", "system", "df", "--format", "{{.Type}}|{{.Size}}|{{.Reclaimable}}"])
    df = {ln.split("|")[0]: ln.split("|")[1:] for ln in out.splitlines() if ln.count("|") == 2}
    if "Images" in df:
        rest = size(df["Images"][0]) - sum(r["bytes"] for r in imgs or [])
        add("image", "layers shared by several images", max(0, rest), "needed", "stay as long as one image needs them")
    if "Build Cache" in df:
        b = size(df["Build Cache"][0])
        add("build cache", "pieces of earlier builds", min(b, CACHE_GB * 1e9), "needed", "makes builds fast, limit %d GB" % CACHE_GB)
        add("build cache", "pieces of earlier builds above the limit", b - CACHE_GB * 1e9, "junk", "removed by every ship and every night")
    rc, vols, _ = sh(["docker", "volume", "ls", "-q"])
    rc2, idle, _ = sh(["docker", "volume", "ls", "-q", "--filter", "dangling=true"])
    idle = set(idle.split()) if rc2 == 0 else set()
    for p, b in du(["/var/lib/docker/volumes/%s/_data" % v for v in vols.split()]).items():
        v = p.split("/")[-2]
        add("volume", v, b, "you decide" if v in idle else "needed",
            "no container uses it, it may hold old data" if v in idle else "data of a container")
    names = {}
    rc, out, _ = sh(["docker", "ps", "-a", "--no-trunc", "--format", "{{.ID}} {{.Names}}"])
    for ln in out.splitlines():
        cid, _, n = ln.partition(" ")
        names[cid] = n
    for f in glob.glob("/var/lib/docker/containers/*/*-json.log*"):
        b = os.path.getsize(f)
        big = b > BIG_LOG_MB * 1e6
        add("container log", names.get(f.split("/")[-2], f.split("/")[-2][:12]), b, "you decide" if big else "needed",
            "no size limit is set for this container" if big else "recent output")
    for p, b in du(sorted(glob.glob("/opt/*"))).items():
        old = RETIRED.search(p)
        add("folder", p, b, "you decide" if old and not STILL_NEEDED.search(p) else "needed",
            "a retired project" if old and not STILL_NEEDED.search(p) else
            "runs the shared proxy, Grafana and Loki" if old else "a live project")
    for p, why in (("/var/backups", "our backups, old ones are rotated"), ("/var/lib/critfix", "copies made before database changes"),
                   ("/var/log", "system logs"), ("/usr", "Ubuntu itself"), ("/var/lib/apt", "package lists"), ("/root", "our tools"),
                   ("/home", "home folders"), ("/snap", "Ubuntu snaps"), ("/var/lib/snapd", "Ubuntu snaps"), ("/tmp", "temporary files"),
                   ("/boot", "kernels"), ("/swapfile", "memory overflow")):
        b = du([p]).get(p, 0)
        if p == "/root":
            t = du(["/root/.cache/trivy"]).get("/root/.cache/trivy", 0)
            add("system", "/root/.cache/trivy", t, "needed", "list of known vulnerabilities, for our scans")
            b -= t
        add("system", p, b, "needed", why)
    d = shutil.disk_usage("/")
    return {"host": os.uname().nodename, "total_gb": round(d.total / 1e9, 1), "free_gb": round(d.free / 1e9, 1),
            "used_pct": round(100 * d.used / (d.used + d.free)), "docker_gb": round(sum(shared.values()) / 1e9, 1),
            "images_measured": imgs is not None, "rows": sorted(rows, key=lambda r: -r["gb"])}


if __name__ == "__main__":
    if "--nightly" in sys.argv and os.path.exists("/opt/colt-stack/.deploy.lock"):
        sys.exit("a deploy is running - nothing cleaned tonight")
    first = {"free_gb": round(shutil.disk_usage("/").free / 1e9, 1)}
    did, state, tools = [], "", []
    if {"--clean", "--nightly"} & set(sys.argv):
        did = clean()
        state, tools = housekeeping("--docker-limits" in sys.argv)
    res = dict(measure(), before_gb=first["free_gb"], done=did, tools=tools, docker_limits=state)
    print("STORAGE_JSON " + json.dumps(res, separators=(",", ":")))

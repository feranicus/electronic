#!/usr/bin/env python3
"""storage - what fills a droplet, what is needed, what is junk. Runs ON the droplet, production and staging alike.

    storage.py             measure and print one STORAGE_JSON line
    storage.py --clean     remove the junk first, then measure (every ship, under the deploy lock)
    storage.py --nightly   the same from the timer, but never while a deploy runs

Every ship ran `docker image prune -f`, and Docker's own manual says what that does: "Unused tagged images are
kept". Every image GitHub builds carries its commit as a tag, so every version ever pulled stayed on both
droplets (23 Dec 2026).

THE POLICY, one home (KEEP_PREVIOUS, CACHE_HOURS, JOURNAL_MB below)
  needed      used by a container, running or stopped
  way back    the newest unused version of each image, and every rollback tag
  junk        older versions, untagged layers, build cache not used for two days, old journal, package cache,
              leftovers of broken scans. Everything in here can be pulled or built again.
  you decide  volumes nothing uses, folders of retired projects, very large logs. They can hold data that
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
CACHE_HOURS = 48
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
    used = set()
    if out.split():
        rc, ins, _ = sh(["docker", "inspect", "-f", "{{.Image}} {{.Config.Image}}"] + out.split())
        if rc != 0:
            return None
        used = set(ins.split())
    for f in glob.glob("/opt/critfix/overrides/*.yml"):          # patched images a stack is about to start
        try:
            with open(f, encoding="utf-8") as fh:
                used |= {s.get("image", "") for s in (json.load(fh).get("services") or {}).values()}
        except (OSError, ValueError):
            return None
    rc, out, _ = sh(["docker", "system", "df", "-v", "--format", "{{json .Images}}"])
    try:
        rows = json.loads(out)
        assert isinstance(rows, list)
    except (ValueError, AssertionError):
        return None
    ids, res = {}, []
    rc, full, _ = sh(["docker", "images", "--no-trunc", "--format", "{{.ID}} {{.CreatedAt}}"])
    for ln in full.splitlines():
        iid, _, made = ln.partition(" ")
        ids[iid.split(":")[-1][:12]] = (iid, when(made))
    for r in rows:
        short = r.get("ID", "").split(":")[-1][:12]
        iid, made = ids.get(short, (r.get("ID", ""), None))
        ref = "%s:%s" % (r.get("Repository"), r.get("Tag"))
        res.append({"ref": ref, "repo": r.get("Repository"), "id": iid, "created": made,
                    # UniqueSize: what really comes free. Size counts shared layers again for every version.
                    "bytes": size(r.get("UniqueSize") or r.get("Size")), "full": size(r.get("Size")),
                    "used": iid in used or ref in used or str(r.get("Containers", "0")) not in ("0", "N/A", "")})
    return res


def judge(rows, now=None):
    """Adds the verdict to every image."""
    now, seen = now or time.time(), {}
    for r in sorted(rows, key=lambda r: -(r["created"] or 0)):
        if r["used"]:
            r["verdict"], r["why"] = "needed", "a container uses it"
        elif WAY_BACK.search(r["ref"]):
            r["verdict"], r["why"] = "way back", "rollback copy"
        elif r["created"] is None or now - r["created"] < MIN_AGE_H * 3600:
            r["verdict"], r["why"] = "way back", "less than a day old"
        elif "<none>" not in r["ref"] and seen.get(r["repo"], 0) < KEEP_PREVIOUS:
            seen[r["repo"]] = seen.get(r["repo"], 0) + 1
            r["verdict"], r["why"] = "way back", "the version before the running one"
        else:
            r["verdict"], r["why"] = "junk", "an older version nothing uses"
    return rows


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
    sh(["docker", "builder", "prune", "-af", "--filter", "until=%dh" % CACHE_HOURS], 900)
    done.append("untagged layers and build cache older than %d hours removed" % CACHE_HOURS)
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
        add("build cache", "pieces of earlier builds", size(df["Build Cache"][0]), "junk" if size(df["Build Cache"][1]) else "needed",
            "speeds up builds, removed when unused for %d hours" % CACHE_HOURS)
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
                   ("/var/log", "system logs"), ("/usr", "Ubuntu itself"), ("/var/lib/apt", "package lists"), ("/root", "tools and scan database"),
                   ("/home", "home folders"), ("/snap", "Ubuntu snaps"), ("/var/lib/snapd", "Ubuntu snaps"), ("/tmp", "temporary files"),
                   ("/boot", "kernels"), ("/swapfile", "memory overflow")):
        b = du([p]).get(p, 0)
        add("system", p, b, "needed", why)
    d = shutil.disk_usage("/")
    return {"host": os.uname().nodename, "total_gb": round(d.total / 1e9, 1), "free_gb": round(d.free / 1e9, 1),
            "used_pct": round(100 * d.used / (d.used + d.free)), "docker_gb": round(sum(shared.values()) / 1e9, 1),
            "images_measured": imgs is not None, "rows": sorted(rows, key=lambda r: -r["gb"])}


if __name__ == "__main__":
    if "--nightly" in sys.argv and os.path.exists("/opt/colt-stack/.deploy.lock"):
        sys.exit("a deploy is running - nothing cleaned tonight")
    first = {"free_gb": round(shutil.disk_usage("/").free / 1e9, 1)}
    did = clean() if {"--clean", "--nightly"} & set(sys.argv) else []
    res = dict(measure(), before_gb=first["free_gb"], done=did)
    print("STORAGE_JSON " + json.dumps(res, separators=(",", ":")))

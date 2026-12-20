"""cvewatch.py - every CRITICAL / HIGH / MEDIUM CVE in everything we run, and the update that fixes it.

Operator, 20 Dec 2026: "check all our estate for Critical, High, Medium CVEs and provide versions
with all necessary updates for us to install like today ... at least once per day with our regular
releases ... this should touch all our technologies."

A BUILDING BLOCK and a read-only verb. ship.py runs it after every release; `.github/workflows/
cve-daily.yml` runs it every morning off-box; the daily Cowork task reads its report and prepares
the fixes. It CHANGES NOTHING anywhere: it measures and writes a plan.

WHAT IT SEES (each part reports what it could NOT see, never a silent zero - class 1)
  1. CODE WE COMMIT - every pinned Python requirement (`name==version`) and every package in every
     package-lock.json, in every project repo present on this machine (roots DERIVED from
     perseus.ROLLOUT, never retyped). Looked up in OSV (osv.dev), which aggregates GitHub, PyPA and
     npm advisories, with the fixed version per advisory.
  2. WHAT IS ACTUALLY RUNNING - every image of every running container on the droplet, scanned by
     trivy ON the droplet (deploy/cvewatch/remote.py over ONE ssh session): OS packages, language
     packages and Go binaries inside our images, the third-party images our stacks run (postgres,
     kaneo, garage, promtail) and the other stacks on the box (report only, never touched).
  3. THE HOST - pending apt security updates (simulation; patchwatch is what applies them).

THE PLAN, per finding, is the smallest version that fixes EVERY advisory on that package, and the
action that installs it: a pin bump, an npm `overrides`, a rebuild with a fresh base image, or an
upstream image tag. Deciding to take a major-version jump stays with a human (principle 5).

OUTPUT
  security-reports/<stamp>_<VERDICT>.md + .json, and latest.md   (gitignored: the repo is PUBLIC and
                                                                  this is a map of our weaknesses)
  --send     the .md is mailed + Telegrammed through the droplet (app.ship_log, same channel as the
             ship log), so the details never pass through a public CI log
  --public   console prints COUNTS ONLY (used by the GitHub workflow, whose logs are public)

VERDICT / exit code:  CLEAN 0 · WATCH 0 (medium only, or no fix exists yet, or not ours to fix)
                      ACTION 3 (a CRITICAL/HIGH we can fix) · UNKNOWN 2 (a part could not see)
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT_DIR = os.path.join(HERE, "security-reports")
REMOTE = os.path.join(HERE, "deploy", "cvewatch", "remote.py")
OSV = "https://api.osv.dev/v1"
SEVS = ("CRITICAL", "HIGH", "MEDIUM")
LOUD = ("CRITICAL", "HIGH")
_MAP = {"MODERATE": "MEDIUM", "IMPORTANT": "HIGH"}

# Stacks on the shared droplet that are NOT ours to change (CLAUDE.md principle 4). Their findings
# are REPORTED so the owner can act; this tool never proposes touching them.
OTHER_STACKS = ("videodead", "joplin", "amnezia")
# Image namespaces we build ourselves. Everything else in our stacks is an upstream image.
OUR_REGISTRY = ("ghcr.io/feranicus/",)


# ------------------------------------------------------------------ versions

def vkey(v):
    """A sortable key good enough for semver-ish and PEP 440-ish release numbers."""
    out = []
    for part in re.split(r"[.\-+_~]", str(v or "")):
        m = re.match(r"(\d+)(.*)", part)
        out.append((0, int(m.group(1)), m.group(2)) if m else (-1, 0, part))
    return tuple(out)


def sev_rank(s):
    return {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}.get(s, 3)


# ------------------------------------------------------------------ part 1: code we commit

MISSING = []   # projects whose repo is not on this machine (CI has this repo only) - named in the report


def project_roots():
    """[(label, root)] for every project repo present here. DERIVED from perseus.ROLLOUT."""
    roots = []
    try:
        # BY PATH: `import perseus` finds the perseus/ PACKAGE (the hub), not perseus.py, and the
        # package has no ROLLOUT. Measured on the first run, which scanned one project of three.
        import importlib.util
        spec = importlib.util.spec_from_file_location("perseus_cli", os.path.join(HERE, "perseus.py"))
        perseus = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(perseus)
        for row in perseus.ROLLOUT:
            label, root = row[0], row[1]
            label = label.split(" (")[0]
            if os.path.isdir(root) and root not in [r for _, r in roots]:
                roots.append((label, root))
            elif not os.path.isdir(root):
                MISSING.append(label)
    except Exception as e:
        print("  [!] perseus.ROLLOUT unreadable (%s) - scanning this repo only" % e)
    if HERE not in [r for _, r in roots]:
        roots.append(("herkos.net", HERE))
    return roots


def _tracked(root):
    try:
        r = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, timeout=60)
        if r.returncode == 0:
            return [n for n in r.stdout.decode("utf-8", "replace").split("\0") if n]
    except (OSError, subprocess.SubprocessError):
        pass
    out = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ("node_modules", ".git", "dist", "venv", ".venv")]
        out += [os.path.relpath(os.path.join(d, f), root) for f in files]
    return out


def manifests(root):
    files = [f.replace("\\", "/") for f in _tracked(root)]
    reqs = [f for f in files if re.search(r"(^|/)requirements[^/]*\.txt$", f)]
    locks = [f for f in files if f.endswith("package-lock.json") and "node_modules/" not in f]
    return reqs, locks


_PIN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)(\[[^\]]*\])?\s*==\s*([A-Za-z0-9.+!\-_]+)")


def pip_pins(text):
    out = []
    for ln in text.splitlines():
        ln = ln.split("#", 1)[0].split(";", 1)[0].strip()
        m = _PIN.match(ln)
        if m:
            out.append((m.group(1).lower().replace("_", "-"), m.group(3)))
    return out


def npm_packages(lock):
    out = []
    for path, meta in (lock.get("packages") or {}).items():
        if not path or "node_modules/" not in path:
            continue
        name, ver = path.rsplit("node_modules/", 1)[-1], meta.get("version")
        if ver and not meta.get("link"):
            out.append((name, ver, bool(meta.get("dev"))))
    return out


def inventory(roots):
    """[{project, file, eco, name, version, dev}] - one row per package occurrence."""
    rows = []
    for label, root in roots:
        reqs, locks = manifests(root)
        for f in reqs:
            with open(os.path.join(root, f), "rb") as fh:
                for name, ver in pip_pins(fh.read().decode("utf-8", "replace")):
                    rows.append({"project": label, "file": f, "eco": "PyPI", "name": name,
                                 "version": ver, "dev": False})
        for f in locks:
            try:
                with open(os.path.join(root, f), "rb") as fh:
                    lock = json.loads(fh.read().decode("utf-8"))
            except (OSError, ValueError):
                continue
            for name, ver, dev in npm_packages(lock):
                rows.append({"project": label, "file": f, "eco": "npm", "name": name,
                             "version": ver, "dev": dev})
    return rows


def _http(url, body=None, timeout=25):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json",
                                                         "User-Agent": "cvewatch/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def severity_of(v, fetch):
    s = ((v.get("database_specific") or {}).get("severity") or "").upper()
    s = _MAP.get(s, s)
    if s in SEVS or s == "LOW":
        return s
    for a in v.get("aliases") or []:          # PYSEC entries carry no severity; their GHSA does
        if a.startswith("GHSA-"):
            try:
                s = ((fetch(a).get("database_specific") or {}).get("severity") or "").upper()
                s = _MAP.get(s, s)
                if s in SEVS or s == "LOW":
                    return s
            except Exception:
                pass
    return "UNKNOWN"


def fixed_for(v, eco, name, installed):
    """Smallest 'fixed' event above the installed version for this package, or ''."""
    cands = []
    for aff in v.get("affected") or []:
        pk = aff.get("package") or {}
        if pk.get("ecosystem") != eco or pk.get("name", "").lower().replace("_", "-") != name.lower():
            continue
        for rng in aff.get("ranges") or []:
            for ev in rng.get("events") or []:
                f = ev.get("fixed")
                if f and vkey(f) > vkey(installed):
                    cands.append(f)
    return min(cands, key=vkey) if cands else ""


def cve_id(v):
    for a in [v.get("id", "")] + list(v.get("aliases") or []):
        if a.startswith("CVE-"):
            return a
    return v.get("id", "?")


def scan_code(rows, http=None):
    """-> (findings, blind). Each finding: row + sev, id, fixed."""
    http = http or _http
    uniq = sorted({(r["eco"], r["name"], r["version"]) for r in rows})
    ids = {}
    try:
        for i in range(0, len(uniq), 500):
            chunk = uniq[i:i + 500]
            res = http(OSV + "/querybatch", {"queries": [
                {"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in chunk]})
            for key, r in zip(chunk, res.get("results") or []):
                if r.get("vulns"):
                    ids[key] = [x["id"] for x in r["vulns"]]
    except Exception as e:
        return [], "OSV unreachable (%s: %s) - committed code NOT checked" % (type(e).__name__, e)
    cache = {}

    def fetch(i):
        if i not in cache:
            cache[i] = http(OSV + "/vulns/" + i)
        return cache[i]
    want = sorted({i for v in ids.values() for i in v})
    with cf.ThreadPoolExecutor(12) as ex:
        list(ex.map(lambda i: cache.setdefault(i, _http_safe(http, OSV + "/vulns/" + i)), want))
    out = []
    for r in rows:
        for i in ids.get((r["eco"], r["name"], r["version"]), []):
            v = cache.get(i) or {}
            if not v:
                out.append(dict(r, sev="UNKNOWN", id=i, fixed="", note="advisory unreadable"))
                continue
            if v.get("withdrawn"):
                continue
            out.append(dict(r, sev=severity_of(v, fetch), id=cve_id(v),
                            fixed=fixed_for(v, r["eco"], r["name"], r["version"])))
    return out, ""


def _http_safe(http, url):
    try:
        return http(url)
    except Exception:
        return {}


# ------------------------------------------------------------------ part 2+3: the droplet

def scan_droplet(ssh_cmd, target, timeout=2700, runner=subprocess.run):
    try:
        with open(REMOTE, "rb") as fh:
            script = fh.read()
        r = runner(list(ssh_cmd) + [target, "python3 -"], input=script, capture_output=True,
                   timeout=timeout)
        out = (r.stdout or b"").decode("utf-8", "replace")
        for ln in out.splitlines():
            if ln.startswith("CVEWATCH_JSON "):
                return json.loads(ln[len("CVEWATCH_JSON "):]), ""
        err = ((r.stderr or b"").decode("utf-8", "replace").strip().splitlines() or ["no output"])[-1]
        return None, "droplet scan returned no result (rc %s: %s)" % (r.returncode, err[:200])
    except subprocess.TimeoutExpired:
        return None, "droplet scan timed out after %ss" % timeout
    except Exception as e:
        return None, "droplet scan failed: %s: %s" % (type(e).__name__, e)


def owner_of(ref, meta):
    names = " ".join(meta.get("containers", []) + meta.get("projects", [])).lower()
    if any(s in names for s in OTHER_STACKS):
        return "other"
    if ref.startswith(OUR_REGISTRY) or meta.get("local_build"):
        return "ours-build"
    return "ours-upstream"


_OS_TYPES = ("debian", "ubuntu", "alpine", "redhat", "centos", "amazon", "wolfi", "photon")


def image_findings(droplet):
    out, blind = [], []
    if droplet is not None:
        # An empty answer is not a clean one (class 1): production always runs ~30 containers.
        if not droplet.get("trivy"):
            blind.append("trivy is not installed on the droplet (the web deploy installs it)")
        if not droplet.get("images"):
            blind.append("the droplet reported NO running containers - docker unreadable?")
    for ref, meta in sorted((droplet or {}).get("images", {}).items()):
        if meta.get("blind"):
            blind.append("%s: %s" % (ref, meta["blind"]))
            continue
        own = owner_of(ref, meta)
        for sev, vid, pkg, inst, fixed, typ in meta.get("rows", []):
            out.append({"image": ref, "owner": own, "sev": sev, "id": vid, "name": pkg,
                        "version": inst, "fixed": fixed, "type": typ,
                        "containers": meta.get("containers", [])})
    return out, blind


# ------------------------------------------------------------------ plan + verdict

def plan_code(findings):
    """{(project, file): {name: {version, fixed, worst, ids, eco, dev}}} - one bump per package."""
    plan = {}
    for f in findings:
        p = plan.setdefault((f["project"], f["file"]), {}).setdefault(
            f["name"], {"version": f["version"], "fixed": "", "worst": "LOW", "ids": [],
                        "eco": f["eco"], "dev": f["dev"], "unfixed": []})
        if f["id"] not in p["ids"]:
            p["ids"].append(f["id"])
        if sev_rank(f["sev"]) < sev_rank(p["worst"]):
            p["worst"] = f["sev"]
        if f["fixed"]:
            if vkey(f["fixed"]) > vkey(p["fixed"] or "0"):
                p["fixed"] = f["fixed"]       # the version that fixes EVERY advisory on it
        else:
            p["unfixed"].append(f["id"])
    return plan


def action_code(eco, name, item, file):
    major = vkey(item["version"])[:1] != vkey(item["fixed"])[:1]
    if eco == "PyPI":
        how = "pin %s==%s in %s" % (name, item["fixed"], file)
    elif file.endswith("package-lock.json"):
        how = "npm: bump %s to %s (direct dep: exact pin in package.json; transitive: `overrides`)" \
              % (name, item["fixed"])
    else:
        how = "bump %s to %s" % (name, item["fixed"])
    return how + ("  MAJOR VERSION - check the API" if major else "")


def plan_images(findings):
    out = {}
    for f in findings:
        g = out.setdefault(f["image"], {"owner": f["owner"], "containers": f["containers"],
                                         "os": {}, "pkgs": {}, "counts": {}})
        k = "%s/%s" % (f["sev"], "fix" if f["fixed"] else "nofix")
        g["counts"][k] = g["counts"].get(k, 0) + 1
        bucket = "os" if f["type"].lower() in _OS_TYPES else "pkgs"
        it = g[bucket].setdefault(f["name"], {"version": f["version"], "fixed": f["fixed"],
                                               "worst": f["sev"], "ids": [], "type": f["type"]})
        it["ids"].append(f["id"])
        if sev_rank(f["sev"]) < sev_rank(it["worst"]):
            it["worst"] = f["sev"]
        if f["fixed"] and vkey(f["fixed"].split(",")[0].strip()) > vkey(it["fixed"].split(",")[0].strip() or "0"):
            it["fixed"] = f["fixed"]
    return out


def verdict(code_f, img_f, blind):
    def ours_fixable_loud(f):
        return f.get("sev") in LOUD and f.get("fixed") and f.get("owner", "ours") != "other"
    if any(ours_fixable_loud(f) for f in code_f + img_f):
        return "ACTION"
    if blind:
        return "UNKNOWN"
    if any(f.get("sev") in SEVS + ("UNKNOWN",) for f in code_f + img_f):
        return "WATCH"
    return "CLEAN"


EXIT = {"CLEAN": 0, "WATCH": 0, "ACTION": 3, "UNKNOWN": 2}


def counts(code_f, img_f):
    c = {}
    for area, rows in (("code", code_f), ("images", [f for f in img_f if f["owner"] != "other"]),
                       ("other stacks", [f for f in img_f if f["owner"] == "other"])):
        for f in rows:
            if f["sev"] in SEVS:
                k = (area, f["sev"], bool(f["fixed"]))
                c[k] = c.get(k, 0) + 1
    return c


def render(stamp, v, code_f, img_f, droplet, blind, roots):
    L = ["# CVE watch %s - %s" % (stamp, v), ""]
    c = counts(code_f, img_f)
    L.append("| area | CRITICAL | HIGH | MEDIUM |  (fixable / no fix yet)")
    L.append("|---|---|---|---|")
    for area in ("code", "images", "other stacks"):
        cells = ["%d / %d" % (c.get((area, s, True), 0), c.get((area, s, False), 0)) for s in SEVS]
        L.append("| %s | %s |" % (area, " | ".join(cells)))
    host = (droplet or {}).get("host", {})
    L += ["", "Projects whose committed code was checked: %s" % ", ".join(l for l, _ in roots),
          "Not on this machine, so their committed code was NOT checked here: %s"
          % (", ".join(MISSING) or "none"),
          "Scanner on the droplet: %s" % ((droplet or {}).get("trivy") or "none"), ""]

    L += ["## UPDATE PLAN - committed code", ""]
    plan = plan_code(code_f)
    if not plan:
        L.append("Nothing to update.")
    for (proj, file), pk in sorted(plan.items()):
        L.append("### %s - %s" % (proj, file))
        for name, it in sorted(pk.items(), key=lambda x: (sev_rank(x[1]["worst"]), x[0])):
            mark = "[!] " if it["worst"] in LOUD and it["fixed"] else ""
            if it["fixed"]:
                L.append("- %s%s %s %s -> %s  (%s)  %s" % (mark, it["worst"], name, it["version"],
                         it["fixed"], ", ".join(it["ids"][:6]), action_code(it["eco"], name, it, file)))
            else:
                L.append("- %s %s %s: NO FIXED VERSION YET (%s)%s" % (it["worst"], name, it["version"],
                         ", ".join(it["ids"][:6]), " [dev only]" if it["dev"] else ""))
        L.append("")

    imgs = plan_images(img_f)
    for title, own in (("UPDATE PLAN - images we build (rebuild picks up OS fixes: build with --pull)",
                        "ours-build"),
                       ("UPDATE PLAN - upstream images our stacks run (bump the tag)", "ours-upstream"),
                       ("OTHER STACKS - report only, never touched by us", "other")):
        L += ["## " + title, ""]
        sel = {k: g for k, g in imgs.items() if g["owner"] == own}
        if not sel:
            L.append("Nothing found.")
        for ref, g in sorted(sel.items()):
            L.append("### %s  (%s)" % (ref, ", ".join(g["containers"])))
            for bucket, label in (("os", "OS packages"), ("pkgs", "language packages / binaries")):
                items = sorted(g[bucket].items(), key=lambda x: (sev_rank(x[1]["worst"]), x[0]))
                fix = [(n, it) for n, it in items if it["fixed"]]
                nofix = [(n, it) for n, it in items if not it["fixed"]]
                for n, it in fix:
                    mark = "[!] " if it["worst"] in LOUD and own != "other" else ""
                    L.append("- %s%s %s %s -> %s  (%s) [%s]" % (mark, it["worst"], n, it["version"],
                             it["fixed"], ", ".join(sorted(set(it["ids"]))[:4]), label))
                if nofix:
                    L.append("- no fix yet: %s" % ", ".join("%s %s" % (it["worst"], n) for n, it in nofix[:15]))
            L.append("")

    L += ["## HOST (64.225.108.200)", ""]
    if host.get("blind"):
        L.append("BLIND: " + host["blind"])
    else:
        pk = host.get("packages", [])
        L.append("%d apt security update(s) pending%s" % (len(pk), ": " + ", ".join(pk[:40]) if pk else ""))
        if pk:
            L.append("patchwatch applies these on its own timer; secaudit.py shows the posture.")
    L += ["", "## COULD NOT SEE", ""]
    L += ["- " + b for b in blind] or ["Nothing - every part answered."]
    return "\n".join(L) + "\n"


def write(stamp, v, md, data):
    os.makedirs(REPORT_DIR, exist_ok=True)
    base = os.path.join(REPORT_DIR, "%s_%s" % (stamp, v))
    for path, payload in ((base + ".md", md.encode("utf-8")),
                          (base + ".json", json.dumps(data, indent=1).encode("utf-8")),
                          (os.path.join(REPORT_DIR, "latest.md"), md.encode("utf-8"))):
        with open(path + ".tmp", "wb") as fh:
            fh.write(payload)
        os.replace(path + ".tmp", path)
    return base + ".md"


def send(path, v, ssh_cmd, target, timeout=180):
    name = os.path.basename(path)
    remote = ("docker exec -i colt-web python3 -m app.ship_log --name %s --rc %d --title %s"
              % (name, EXIT[v], "cve-watch-%s" % v))
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        r = subprocess.run(list(ssh_cmd) + [target, remote], input=data, capture_output=True,
                           timeout=timeout)
        out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
        return r.returncode == 0 and "email=True" in out, out
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)


def default_ssh():
    host = os.environ.get("DROPLET_HOST", "64.225.108.200")
    user = os.environ.get("DROPLET_USER", "root")
    cmd = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
           "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
           "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=8"]
    try:
        import recover
        key, _ = recover.ssh_identity()
        if key:
            cmd += ["-i", key]
    except Exception:
        pass
    return cmd, "%s@%s" % (user, host)


def run(no_droplet=False, ssh_cmd=None, target=None, public=False, do_send=False):
    roots = project_roots()
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    blind = []
    rows = inventory(roots)
    code_f, b = scan_code(rows)
    if b:
        blind.append(b)
    droplet = None
    if not no_droplet:
        if ssh_cmd is None:
            ssh_cmd, target = default_ssh()
        droplet, b = scan_droplet(ssh_cmd, target)
        if b:
            blind.append(b)
    else:
        blind.append("droplet not scanned (--no-droplet): running images and host NOT checked")
    img_f, b2 = image_findings(droplet)
    blind += b2
    if droplet and droplet.get("host", {}).get("blind"):
        blind.append("host apt: " + droplet["host"]["blind"])
    v = verdict(code_f, img_f, blind)
    md = render(stamp, v, code_f, img_f, droplet, blind, roots)
    path = write(stamp, v, md, {"verdict": v, "code": code_f, "images": img_f,
                                "droplet": droplet, "blind": blind, "packages_checked": len(rows)})

    c = counts(code_f, img_f)
    print("  CVE WATCH: %s   (%d committed packages checked across %d project(s))"
          % (v, len(rows), len(roots)))
    for area in ("code", "images", "other stacks"):
        print("    %-13s CRITICAL %s  HIGH %s  MEDIUM %s   (fixable/no-fix)" % (area, *[
            "%d/%d" % (c.get((area, s, True), 0), c.get((area, s, False), 0)) for s in SEVS]))
    if blind:
        print("    [?] %d part(s) could not see - %s" % (len(blind), "see the report" if public
                                                         else "; ".join(blind)[:400]))
    if not public:
        for ln in md.splitlines():
            if ln.startswith("- [!]"):
                print("    " + ln[2:][:200])
        print("    report: %s" % path)
    if do_send:
        if ssh_cmd is None:
            ssh_cmd, target = default_ssh()
        ok, said = send(path, v, ssh_cmd, target)
        print("    report %s by email + Telegram%s" % ("sent" if ok else "NOT sent",
                                                       "" if ok or public else ": " + said[-200:]))
    return EXIT[v]


def main():
    ap = argparse.ArgumentParser(description="CVE watch: every CRITICAL/HIGH/MEDIUM in the estate.")
    ap.add_argument("--no-droplet", action="store_true", help="committed code only")
    ap.add_argument("--public", action="store_true", help="counts only on the console (CI logs)")
    ap.add_argument("--send", action="store_true", help="mail + Telegram the report via the droplet")
    a = ap.parse_args()
    return run(no_droplet=a.no_droplet, public=a.public, do_send=a.send)


if __name__ == "__main__":
    sys.exit(main())

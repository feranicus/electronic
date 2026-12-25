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

UNPARSED = []  # lockfiles in a format this sweep does not read (pnpm, yarn, shrinkwrap, bun)
UNPINNED = []  # (project, file, line) requirement lines that are a range, not an exact pin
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
    # Lockfile formats this sweep does not parse yet. None exists in the estate on 20 Dec 2026; if
    # one appears it is reported as BLIND, never skipped in silence.
    for f in files:
        if re.search(r"(^|/)(pnpm-lock\.yaml|yarn\.lock|npm-shrinkwrap\.json|bun\.lockb)$", f) \
                and "node_modules/" not in f and f not in UNPARSED:
            UNPARSED.append(f)
    return reqs, locks


_PIN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)(\[[^\]]*\])?\s*==\s*([A-Za-z0-9.+!\-_]+)\s*$")
_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)(\[[^\]]*\])?\s*(==|>=|~=|<=|>|<|!=)?\s*(\S*)")


def pip_pins(text):
    """EXACT pins only. `fastapi==0.141.*` is a RANGE: the 20 Dec run read it as version
    "0.141.", which sorts below every release ever made, so OSV's 2021 advisories were reported
    against it. A range cannot be checked exactly; pip_unpinned() names it instead."""
    out = []
    for ln in text.splitlines():
        ln = ln.split("#", 1)[0].split(";", 1)[0].strip()
        m = _PIN.match(ln)
        if m and "*" not in m.group(3):
            out.append((m.group(1).lower().replace("_", "-"), m.group(3)))
    return out


def pip_unpinned(text):
    """Requirement lines that are not an exact version: the image runs whatever pip chose."""
    out = []
    for ln in text.splitlines():
        ln = ln.split("#", 1)[0].split(";", 1)[0].strip()
        if not ln or ln.startswith("-"):
            continue
        m = _PIN.match(ln)
        if m and "*" not in m.group(3):
            continue
        r = _REQ.match(ln)
        if r:
            out.append(ln)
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
                text = fh.read().decode("utf-8", "replace")
                for ln in pip_unpinned(text):
                    if (label, f, ln) not in UNPINNED:
                        UNPINNED.append((label, f, ln))
                for name, ver in pip_pins(text):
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
            # GIT ranges carry COMMIT HASHES as "fixed" (the 20 Dec run proposed
            # `fastapi==9d34ad0e...`). Only version-number ranges can name a version to install.
            if rng.get("type") not in ("SEMVER", "ECOSYSTEM"):
                continue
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

def public_hosts():
    try:
        sys.path.insert(0, HERE)
        import estate
        return sorted(h for h in estate.LIVE if re.fullmatch(r"[a-z0-9.\-]+", h))
    except Exception:
        return []


def scan_droplet(ssh_cmd, target, timeout=2700, runner=subprocess.run):
    try:
        with open(REMOTE, "rb") as fh:
            script = fh.read()
        # The public hostnames ride along as argv for the EDGE check. DERIVED from estate.LIVE.
        import shlex
        try:
            import check_bot_gate           # ONE HOME for the browser user agent
            ua = check_bot_gate.BROWSER[1]
        except Exception:
            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"
        remote_cmd = " ".join(["python3", "-", "--ua", shlex.quote(ua)]
                              + public_hosts())
        r = runner(list(ssh_cmd) + [target, remote_cmd], input=script,
                   capture_output=True,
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
        for sev, vid, pkg, inst, fixed, typ, *rest in meta.get("rows", []):
            out.append({"image": ref, "owner": own, "sev": sev, "id": vid, "name": pkg,
                        "version": inst, "fixed": fixed, "type": typ,
                        "status": rest[0] if rest else "",
                        "containers": meta.get("containers", [])})
    # THE HOST ITSELF: Ubuntu's packages AND everything on disk outside Docker (pip/npm packages,
    # Go/Rust binaries in /usr/local/bin, /opt). Owner "host" - it is ours to patch.
    hs = (droplet or {}).get("host_scan")
    if droplet is not None and droplet.get("trivy") and hs is None:
        blind.append("host packages: this droplet agent predates the host scan")
    elif hs and hs.get("blind"):
        blind.append("host packages: " + hs["blind"])
    elif hs:
        name = "host %s (%s)" % (os.environ.get("DROPLET_HOST", "64.225.108.200"), hs.get("os") or "?")
        for sev, vid, pkg, inst, fixed, typ, *rest in hs.get("rows", []):
            out.append({"image": name, "owner": "host", "sev": sev, "id": vid, "name": pkg,
                        "version": inst, "fixed": fixed, "type": typ, "status": rest[0] if rest else "",
                        "containers": ["(the server itself)"]})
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
                                               "worst": f["sev"], "ids": [], "type": f["type"],
                                               "status": f.get("status", "")})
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
    for area, rows in (("code", code_f), ("images", [f for f in img_f if f["owner"] not in ("other", "host")]),
                       ("host", [f for f in img_f if f["owner"] == "host"]),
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
    for area in ("code", "images", "host", "other stacks"):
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
                       ("UPDATE PLAN - the server itself (Ubuntu packages + software on disk outside Docker)",
                        "host"),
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
                    L.append("- no fix yet (vendor status): %s" % ", ".join(
                        "%s %s%s" % (it["worst"], n, " (%s)" % it["status"] if it.get("status") else "")
                        for n, it in nofix[:15]))
            L.append("")

    h = (droplet or {}).get("html") or {}
    L += ["## HTML report (scan2html)", ""]
    if h.get("name"):
        L.append("%s: %d images, %d KB, scan2html %s, sha256 %s" % (h["name"], h.get("reports", 0),
                 h.get("bytes", 0) // 1024, h.get("scan2html"), (h.get("sha256") or "")[:16]))
        sl = h.get("slim") or {}
        L.append("CRITICAL + HIGH page (the Google Drive copy, uploaded by the daily Claude task): %s"
                 % ("%s, %d KB" % (sl["name"], sl.get("bytes", 0) // 1024) if sl.get("name")
                    else sl.get("blind", "not built")))
    else:
        L.append("Not built: %s" % (h.get("blind") or "droplet not scanned"))
    L.append("")
    L += ["## SBOM - the ingredients label", ""]
    imgs_s = {r: m for r, m in ((droplet or {}).get("images") or {}).items() if m.get("components") is not None}
    if imgs_s:
        L.append("%d running image(s) have a CycloneDX SBOM on the droplet (%s), %d components, "
                 "%d generated this run, %d stale SBOM(s) pruned. Every run re-scans the stored SBOMs "
                 "against the day's advisories." % (
                     len(imgs_s), "/var/lib/cvewatch/sbom", sum(len(m["components"]) for m in imgs_s.values()),
                     sum(1 for m in imgs_s.values() if m.get("sbom_new")), (droplet or {}).get("sbom_pruned", 0)))
    else:
        L.append("No image SBOMs this run (the droplet was not scanned).")
    L.append("Repo SBOMs (committed dependencies, purl + graph + hashes + licenses): security-reports/sbom/repo_*.cdx.json")
    if UNPARSED:
        L.append("Lockfiles NOT parsed (format not supported yet): " + ", ".join(UNPARSED))
    L.append("")
    edge = (droplet or {}).get("edge") or {}
    L += ["## EDGE - how the shared proxy answers an over-long URI", ""]
    if edge:
        L.append("| host | %s |" % " | ".join("%d chars" % n for n in (2048, 8192, 65536)))
        L.append("|---|---|---|---|")
        for h, codes in sorted(edge.items()):
            L.append("| %s | %s |" % (h, " | ".join(codes.get(str(n), "?") for n in (2048, 8192, 65536))))
        L.append("A 2xx at 65536 chars means no URI length cap in front of that site.")
    else:
        L.append("Not measured this run.")
    L.append("")
    L += ["## NOT PINNED - these lines are ranges, so the scan cannot say what version runs", ""]
    if UNPINNED:
        L += ["- %s %s: `%s`" % (p, f, ln) for p, f, ln in UNPINNED]
        L.append("Fix: pin every line exactly (`==X.Y.Z`). The image scan above shows what actually runs.")
    else:
        L.append("Every requirement line is an exact pin.")
    L += ["", "## HOST (64.225.108.200)", ""]
    if host.get("blind"):
        L.append("BLIND: " + host["blind"])
    else:
        pk = host.get("packages", [])
        L.append("%d apt security or kernel update(s) pending%s" % (len(pk), ": " + ", ".join(pk[:40]) if pk else ""))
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


# ------------------------------------------------------------------ the SBOMs

SBOM_LOCAL = os.path.join(REPORT_DIR, "sbom")


def _purl(eco, name, ver):
    if eco == "npm":
        n = name.replace("@", "%40", 1) if name.startswith("@") else name
        return "pkg:npm/%s@%s" % (n, ver)
    return "pkg:pypi/%s@%s" % (name, ver)


def _sri_hex(integrity):
    """npm `integrity` (sha512-<base64>) -> CycloneDX hash, so the artifact can be verified."""
    import base64
    try:
        alg, b64 = integrity.split(" ")[0].split("-", 1)
        return {"alg": {"sha512": "SHA-512", "sha384": "SHA-384", "sha256": "SHA-256",
                        "sha1": "SHA-1"}[alg], "content": base64.b64decode(b64).hex()}
    except Exception:
        return None


def _resolve(packages, from_path, dep):
    """npm's own lookup: the nearest node_modules/<dep> walking UP from the requiring package."""
    base = from_path
    while True:
        cand = (base + "/node_modules/" + dep) if base else ("node_modules/" + dep)
        if cand in packages:
            return cand
        if not base:
            return None
        i = base.rfind("/node_modules/")
        base = base[:i] if i >= 0 else ""


def repo_cyclonedx(label, root):
    """A CycloneDX 1.6 SBOM of one project's COMMITTED dependencies: identity (purl), the
    direct/transitive graph, integrity hashes and licenses from every lockfile, plus every exact
    Python pin. Deterministic: same commit, same bytes."""
    import hashlib
    reqs, locks = manifests(root)
    comps, deps, seen = [], [], set()
    for f in locks:
        try:
            with open(os.path.join(root, f), "rb") as fh:
                lock = json.loads(fh.read().decode("utf-8"))
        except (OSError, ValueError):
            continue
        pk = lock.get("packages") or {}
        top = pk.get("") or {}
        app_ref = "app:%s:%s" % (label, f)
        direct = list((top.get("dependencies") or {})) + list((top.get("devDependencies") or {}))
        deps.append({"ref": app_ref, "dependsOn": sorted({
            "%s:%s" % (f, r) for d in direct for r in [_resolve(pk, "", d)] if r})})
        comps.append({"type": "application", "bom-ref": app_ref, "name": top.get("name") or f,
                      "version": top.get("version", "")})
        for path, meta in sorted(pk.items()):
            if not path or "node_modules/" not in path or meta.get("link") or not meta.get("version"):
                continue
            name, ver = path.rsplit("node_modules/", 1)[-1], meta["version"]
            ref = "%s:%s" % (f, path)
            c = {"type": "library", "bom-ref": ref, "name": name, "version": ver,
                 "purl": _purl("npm", name, ver),
                 "scope": "optional" if meta.get("dev") else "required",
                 "properties": [{"name": "lockfile", "value": f},
                                {"name": "direct", "value": str(name in direct and path == "node_modules/" + name).lower()}]}
            h = _sri_hex(meta.get("integrity") or "")
            if h:
                c["hashes"] = [h]
            if meta.get("license"):
                c["licenses"] = [{"expression": str(meta["license"])}]
            if meta.get("resolved"):
                c["externalReferences"] = [{"type": "distribution", "url": meta["resolved"]}]
            comps.append(c)
            on = sorted({"%s:%s" % (f, r) for d in list(meta.get("dependencies") or {}) +
                         list(meta.get("optionalDependencies") or {}) for r in [_resolve(pk, path, d)] if r})
            deps.append({"ref": ref, "dependsOn": on})
    for f in reqs:
        with open(os.path.join(root, f), "rb") as fh:
            for name, ver in pip_pins(fh.read().decode("utf-8", "replace")):
                ref = "%s:pypi:%s" % (f, name)
                if ref in seen:
                    continue
                seen.add(ref)
                comps.append({"type": "library", "bom-ref": ref, "name": name, "version": ver,
                              "purl": _purl("PyPI", name, ver), "scope": "required",
                              "properties": [{"name": "requirements", "value": f}]})
    body = json.dumps(comps, sort_keys=True).encode()
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "serialNumber": "urn:uuid:" + str(__import__("uuid").uuid5(
                __import__("uuid").NAMESPACE_URL, "sbom:%s:%s" % (label, hashlib.sha256(body).hexdigest()))),
            "metadata": {"component": {"type": "application", "name": label},
                         "tools": {"components": [{"type": "application", "name": "cvewatch.py"}]}},
            "components": comps, "dependencies": deps}


def write_sboms(roots, droplet, stamp):
    """security-reports/sbom/: one CycloneDX per project repo, plus the component index of every
    running image (the full image SBOMs stay on the droplet in /var/lib/cvewatch/sbom)."""
    os.makedirs(SBOM_LOCAL, exist_ok=True)
    written = []
    for label, root in roots:
        doc = repo_cyclonedx(label, root)
        p = os.path.join(SBOM_LOCAL, "repo_%s.cdx.json" % re.sub(r"[^\w.-]", "_", label))
        with open(p + ".tmp", "wb") as fh:
            fh.write(json.dumps(doc, indent=1).encode("utf-8"))
        os.replace(p + ".tmp", p)
        written.append((label, p, len(doc["components"])))
    if droplet and droplet.get("images"):
        idx = {ref: {k: m.get(k) for k in ("containers", "projects", "image_id", "sbom", "components",
                                           "dependency_edges", "os")}
               for ref, m in droplet["images"].items() if m.get("components") is not None}
        for p in (os.path.join(SBOM_LOCAL, "images_%s.json" % stamp),
                  os.path.join(SBOM_LOCAL, "images_latest.json")):
            with open(p + ".tmp", "wb") as fh:
                fh.write(json.dumps(idx).encode("utf-8"))
            os.replace(p + ".tmp", p)
    return written


def who_has(name, roots=None):
    """Every place a component lives: committed lockfiles/pins in every repo, and every RUNNING
    image (from the last droplet scan). With the last report's findings, it says which are
    vulnerable. -> rows [(where, version, vulnerable_ids)]"""
    n = name.lower()
    roots = roots or project_roots()
    rows = [("repo %s: %s" % (r["project"], r["file"]), r["version"])
            for r in inventory(roots) if r["name"].lower() == n]
    try:
        with open(os.path.join(SBOM_LOCAL, "images_latest.json"), "rb") as fh:
            idx = json.loads(fh.read().decode("utf-8"))
    except (OSError, ValueError):
        idx = {}
    for ref, m in sorted(idx.items()):
        for c in m.get("components") or []:
            if (c[0] or "").lower() == n:
                rows.append(("running %s (%s)" % (ref, ", ".join(m.get("containers") or [])), c[1]))
    vuln = {}
    try:
        latest = sorted(f for f in os.listdir(REPORT_DIR) if f.endswith(".json"))[-1]
        with open(os.path.join(REPORT_DIR, latest), "rb") as fh:
            rep_ = json.loads(fh.read().decode("utf-8"))
        for f in (rep_.get("code") or []) + (rep_.get("images") or []):
            if (f.get("name") or "").lower() == n:
                vuln.setdefault(f.get("version"), set()).add(f.get("id"))
    except (OSError, ValueError, IndexError):
        pass
    return [(w, v, sorted(vuln.get(v, []))) for w, v in sorted(set(rows))], bool(idx)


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


# ---------------------------------------------------------------------- the daily HTML report
# Operator, 21 Dec 2026: "lets build scan2html ... every day update this report and send it to our
# google drive ... as well as on my personal pc". The page is BUILT on the droplet (where the Trivy
# reports are), uploaded to Drive by colt-web (where the Google credentials are), and PULLED to the
# PC by a Windows scheduled task that runs `python cvewatch.py --pull-html` (installed by ship.py).
DRIVE_FOLDER = "1LZ_T2EjJoX7250n5zmO_eEh7m_C5GKEf"        # My Drive > SBOM Herkos; the daily Claude task uploads
PC_DIR = os.environ.get("SBOM_PC_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "SBOM Herkos")
PC_KEEP_FULL, PC_KEEP_SLIM = 14, 120       # history: ~76 MB and ~7 MB a page, so about 2 GB at most
PC_TASK = "Herkos SBOM report"
PC_TASK_TIME = "08:15"          # local; the off-box daily scan runs 05:40 UTC and uploads ~06:00 UTC
REMOTE_HTML = "/var/lib/cvewatch/html/latest.html"
REMOTE_HTML_SLIM = "/var/lib/cvewatch/html/latest-critical-high.html"


def _pull_one(ssh_cmd, target, remote, dest, stem, runner, today):
    r = runner(list(ssh_cmd) + [target, "stat -c %%Y %s && cat %s" % (remote, remote)],
               capture_output=True, timeout=180)
    out = r.stdout or b""
    head, _, body = out.partition(b"\n")
    if r.returncode != 0 or not head.strip().isdigit() or len(body) < 1000:
        err = (r.stderr or b"").decode("utf-8", "replace").strip()[-200:]
        return False, "no report on the droplet yet (rc %s%s)" % (r.returncode, ": " + err if err else "")
    day = today or datetime.datetime.fromtimestamp(int(head), datetime.timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    os.makedirs(dest, exist_ok=True)
    name = stem % day
    latest = "latest.html" if "critical" not in stem else "latest-critical-high.html"
    for fn in (name, latest):
        p = os.path.join(dest, fn)
        with open(p + ".tmp", "wb") as fh:
            fh.write(body)
        os.replace(p + ".tmp", p)
    slim = "critical" in stem
    mine = sorted((f for f in os.listdir(dest) if f.startswith("herkos_sbom_") and f.endswith(".html")
                   and ("critical-high" in f) == slim), reverse=True)
    for f in mine[PC_KEEP_SLIM if slim else PC_KEEP_FULL:]:
        os.remove(os.path.join(dest, f))
    return True, "%s (%d KB)" % (os.path.join(dest, name), len(body) // 1024)


def pull_html(ssh_cmd=None, target=None, dest=None, runner=subprocess.run, today=None):
    """Copy the droplet's two pages to the PC: the full report and the CRITICAL+HIGH page that the
    daily Claude task uploads to Google Drive (Google's connector limit is ~7 MB; the full page is
    ~25 MB). -> (ok, message). The full page decides ok; the slim one is reported beside it."""
    dest = dest or PC_DIR
    if ssh_cmd is None:
        ssh_cmd, target = default_ssh()
    try:
        ok, msg = _pull_one(ssh_cmd, target, REMOTE_HTML, dest, "herkos_sbom_%s.html", runner, today)
        if ok:
            ok2, msg2 = _pull_one(ssh_cmd, target, REMOTE_HTML_SLIM, dest,
                                  "herkos_sbom_%s_critical-high.html", runner, today)
            msg += " + " + (msg2 if ok2 else "critical-high page: " + msg2)
        return ok, msg
    except Exception as e:
        return False, "pull failed: %s: %s" % (type(e).__name__, e)


def pc_task_xml(python, script, at=PC_TASK_TIME):
    """Task Scheduler XML: daily, and StartWhenAvailable so a PC that was off catches up."""
    import pctask
    return pctask.task_xml("Herkos: copy the daily CVE + SBOM HTML report (cvewatch.py --pull-html)",
                           python, script, "--pull-html", at)


def install_pc_task(runner=subprocess.run, is_windows=None):
    """Register (or refresh) the daily Windows task. Idempotent: /F replaces our own task by name."""
    import pctask
    # pythonw.exe when it exists: the same interpreter without a console window popping up at 08:15.
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    xml = pc_task_xml(w if os.path.exists(w) else exe, os.path.abspath(__file__))
    return pctask.install(PC_TASK, xml, runner=runner, is_windows=is_windows,
                          ok_line="'%s' daily at %s -> %s" % (PC_TASK, PC_TASK_TIME, PC_DIR))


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


def run(no_droplet=False, ssh_cmd=None, target=None, public=False, do_send=False, pc=None):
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
    if UNPARSED:
        blind.append("lockfile format not parsed: " + ", ".join(UNPARSED))
    v = verdict(code_f, img_f, blind)
    try:
        write_sboms(roots, droplet, stamp)
    except Exception as e:
        blind.append("SBOM write failed: %s: %s" % (type(e).__name__, e))
    md = render(stamp, v, code_f, img_f, droplet, blind, roots)
    path = write(stamp, v, md, {"verdict": v, "code": code_f, "images": img_f,
                                "droplet": droplet, "blind": blind, "packages_checked": len(rows)})

    c = counts(code_f, img_f)
    print("  CVE WATCH: %s   (%d committed packages checked across %d project(s))"
          % (v, len(rows), len(roots)))
    for area in ("code", "images", "host", "other stacks"):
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
    h = (droplet or {}).get("html") or {}
    if h.get("name"):
        sl = h.get("slim") or {}
        print("    html report: %s (%d KB, %d images, scan2html %s) | CRITICAL+HIGH page for Drive: %s"
              % (h["name"], h.get("bytes", 0) // 1024, h.get("reports", 0), h.get("scan2html"),
                 ("%s, %d KB" % (sl["name"], sl.get("bytes", 0) // 1024)) if sl.get("name")
                 else sl.get("blind", "not built")))
    elif droplet is not None:
        print("    [?] html report not built: %s" % h.get("blind", "no answer"))
    # The operator's PC gets its copy now (a ship) and every morning (the Windows task).
    if (os.name == "nt" if pc is None else pc) and not public and h.get("name"):
        ok_pull, msg = pull_html(ssh_cmd, target)
        print("    pc copy: %s" % msg)
        print("    " + install_pc_task())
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
    ap.add_argument("--pull-html", action="store_true",
                    help="only copy the droplet's latest HTML report to the PC folder (the daily task)")
    ap.add_argument("--send", action="store_true", help="mail + Telegram the report via the droplet")
    ap.add_argument("--who-has", metavar="NAME",
                    help="every repo and RUNNING image that contains NAME, with versions; no scan")
    a = ap.parse_args()
    if a.pull_html:
        ok, msg = pull_html()
        print("  SBOM report -> %s" % msg)
        return 0 if ok else 2
    if a.who_has:
        rows, have_images = who_has(a.who_has)
        print("  WHO HAS %s" % a.who_has)
        for where, ver, ids in rows:
            print("    %-14s %s%s" % (ver, where, ("   VULNERABLE: " + ", ".join(ids[:4])) if ids else ""))
        live_bad = sum(1 for w, v, ids in rows if w.startswith("running") and ids)
        print("  THE NUMBER: %d running place(s) with a known CVE in %s%s" % (
            live_bad, a.who_has, "" if have_images else "  (no image SBOM index yet: run a full scan)"))
        return 0
    return run(no_droplet=a.no_droplet, public=a.public, do_send=a.send)


if __name__ == "__main__":
    sys.exit(main())

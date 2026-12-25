"""deploy/cvewatch/remote.py - the half of cvewatch.py that runs ON the droplet.

cvewatch.py sends this file's bytes to `ssh <droplet> python3 -` (ONE session, nothing installed,
nothing left behind) and reads back one line: `CVEWATCH_JSON <json>`.

WHAT IT MEASURES
  * every image a RUNNING container uses, scanned with the trivy that the deploy already installs
    (deploy_web_direct.py pins its version): OS packages, Python/Node packages and Go binaries
    inside each image, CRITICAL/HIGH/MEDIUM only
  * the host's pending apt security updates (simulation only, `apt-get -s`)

IT IS GENTLE WITH A SHARED 4 GB BOX. Production runs VideoDead, Amnezia, joplin and the CRM beside
us, and swap was 1.7/2.0 GB used on 20 Dec. So: one image at a time, `--parallel 1`, under
`nice -n 19 ionice -c3`, and an image is SKIPPED (and said so) when MemAvailable is under
MEM_FLOOR_MB. It never starts, stops, pulls or rebuilds anything.

A skipped image or a failed scan is recorded as BLIND, never as clean (defect class 1).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

SEVERITIES = "CRITICAL,HIGH,MEDIUM"
MEM_FLOOR_MB = 600
SCAN_TIMEOUT_S = 600
# THE SBOM STORE. One CycloneDX file per IMAGE ID (content-addressed: a rebuilt image is a new
# file, an unchanged one is never re-generated). Every daily run re-scans the stored SBOMs against
# that day's advisory database, which is what "governance" means here: a CVE published tomorrow is
# found in an image built last month without touching the image.
BASE_DIR = os.environ.get("CVEWATCH_DIR", "/var/lib/cvewatch")
SBOM_DIR = os.path.join(BASE_DIR, "sbom")
# THE HUMAN-READABLE REPORT (operator, 21 Dec 2026: "lets build scan2html"). Each image's full
# Trivy JSON is kept (latest per image), and scan2html turns all of them into ONE interactive HTML
# page. The plugin is a third-party binary, so it is PINNED to a version and its SHA-256 (the
# GitHub release digest, read 21 Dec 2026) and never installed from a moving name. Trivy itself was
# hit by a supply-chain attack in March 2026 (CVE-2026-33634); a plugin is the same risk.
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
HTML_DIR = os.path.join(BASE_DIR, "html")
BIN_DIR = os.path.join(BASE_DIR, "bin")
SCAN2HTML_VERSION = "0.3.27"
SCAN2HTML_SHA256 = "860c72f01237abf8e64144cd09b0facb1ba3b514b2963ae9471f6a2aa1df0e6d"   # linux-amd64
SCAN2HTML_URL = ("https://github.com/fatihtokus/scan2html/releases/download/v%s/scan2html_%s_linux-amd64.tar.gz"
                 % (SCAN2HTML_VERSION, SCAN2HTML_VERSION))
HTML_KEEP_DAYS = 30
HTML_KEEP_FULL = 6                 # a full page is ~76 MB; the PC keeps the longer history
SBOM_KEEP_DAYS = 90
# THE EDGE CHECK: how the shared proxy answers an over-long URI, per public host.
EDGE_LENGTHS = (2048, 8192, 65536)


def sh(args, timeout=120):
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after %ss" % timeout
    except OSError as e:
        return 127, "", str(e)


def mem_available_mb():
    try:
        with open("/proc/meminfo") as fh:
            for ln in fh:
                if ln.startswith("MemAvailable:"):
                    return int(ln.split()[1]) // 1024
    except OSError:
        pass
    return -1


def containers():
    """[(name, image_ref, compose_project)] for every RUNNING container."""
    rc, out, _ = sh(["docker", "ps", "--format",
                     '{{.Names}}\t{{.Image}}\t{{.Label "com.docker.compose.project"}}'])
    rows = []
    for ln in out.splitlines():
        p = ln.split("\t")
        if len(p) >= 2 and p[0]:
            rows.append((p[0], p[1], p[2] if len(p) > 2 else ""))
    return rows


def summarize(report):
    """trivy JSON -> compact, de-duplicated finding rows [sev, id, pkg, installed, fixed, type]."""
    seen, rows = set(), []
    for res in (report or {}).get("Results") or []:
        typ = res.get("Type") or res.get("Class") or "?"
        for v in res.get("Vulnerabilities") or []:
            key = (v.get("VulnerabilityID"), v.get("PkgName"), v.get("InstalledVersion"))
            if key in seen:
                continue
            seen.add(key)
            # The 7th field is the DISTRO / VENDOR verdict (Debian, Ubuntu, Alpine, Red Hat
            # trackers): fixed, affected, will_not_fix, fix_deferred, end_of_life. "No fix yet"
            # and "the vendor will never fix this" need different decisions.
            rows.append([(v.get("Severity") or "UNKNOWN").upper(), v.get("VulnerabilityID") or "?",
                         v.get("PkgName") or "?", v.get("InstalledVersion") or "",
                         v.get("FixedVersion") or "", typ, v.get("Status") or ""])
    os_ = (report or {}).get("Metadata", {}).get("OS") or {}
    return rows, ("%s %s" % (os_.get("Family", ""), os_.get("Name", ""))).strip()


def _nice(args):
    return ["nice", "-n", "19", "ionice", "-c3"] + args


def _low_memory():
    m = mem_available_mb()
    if m != -1 and m < MEM_FLOOR_MB:
        return "skipped: only %d MB available (floor %d) - not risking the shared box" % (m, MEM_FLOOR_MB)
    return ""


def image_id(ref):
    rc, out, _ = sh(["docker", "image", "inspect", "--format", "{{.Id}}", ref])
    return out.strip() if rc == 0 else ""


def sbom_path(iid):
    return os.path.join(SBOM_DIR, iid.replace("sha256:", "")[:32] + ".cdx.json")


def make_sbom(ref, iid):
    """CycloneDX for this image, generated ONCE per image id. -> (path, generated_now, blind)."""
    path = sbom_path(iid)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path, False, ""
    low = _low_memory()
    if low:
        return "", False, low
    os.makedirs(SBOM_DIR, exist_ok=True)
    tmp = path + ".tmp"
    rc, out, err = sh(_nice(["trivy", "image", "--quiet", "--format", "cyclonedx", "--parallel", "1",
                             "--timeout", "%ds" % (SCAN_TIMEOUT_S - 30), "--output", tmp, ref]),
                      timeout=SCAN_TIMEOUT_S)
    if rc != 0 or not os.path.exists(tmp):
        lines = (err or out).strip().splitlines()
        return "", False, "SBOM generation rc %d: %s" % (rc, lines[-1][:200] if lines else "no output")
    os.replace(tmp, path)
    return path, True, ""


def components(path):
    """[name, version, type, purl, licenses] for every component, and the graph size."""
    try:
        with open(path) as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return [], 0
    out = []
    for c in doc.get("components") or []:
        lic = []
        for l in c.get("licenses") or []:
            x = l.get("license") or {}
            lic.append(x.get("id") or x.get("name") or l.get("expression") or "")
        out.append([c.get("name", ""), c.get("version", ""), c.get("type", ""), c.get("purl", ""),
                    ",".join(sorted(set(filter(None, lic))))])
    return out, len(doc.get("dependencies") or [])


def scan(image):
    """SBOM first, then the vulnerability scan OF THE SBOM: one artifact, two answers."""
    iid = image_id(image)
    if not iid:
        return {"blind": "docker cannot inspect the image"}
    path, fresh, blind = make_sbom(image, iid)
    if blind:
        return {"blind": blind, "image_id": iid}
    rc, out, err = sh(_nice(["trivy", "sbom", "--quiet", "--scanners", "vuln", "--severity", SEVERITIES,
                             "--format", "json", "--timeout", "%ds" % (SCAN_TIMEOUT_S - 30), path]),
                      timeout=SCAN_TIMEOUT_S)
    if rc != 0:
        lines = (err or out).strip().splitlines()
        return {"blind": "trivy rc %d: %s" % (rc, lines[-1][:200] if lines else "no output"), "image_id": iid}
    try:
        report = json.loads(out)
        rows, os_name = summarize(report)
    except ValueError as e:
        return {"blind": "unreadable trivy output: %s" % e, "image_id": iid}
    comps, edges = components(path)
    return {"rows": rows, "os": os_name, "image_id": iid, "sbom": path, "sbom_new": fresh,
            "components": comps, "dependency_edges": edges, "report": save_report(image, report)}


def _slug(s):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)[:120]


def save_report(image, report):
    """Keep the full Trivy JSON for this image (the HTML is built from it). The scan ran on the
    SBOM file, so the artifact is renamed to the IMAGE - a report must name what is running."""
    try:
        os.makedirs(REPORTS_DIR, exist_ok=True)
        report["ArtifactName"] = image
        p = os.path.join(REPORTS_DIR, _slug(image) + ".json")
        with open(p + ".tmp", "w") as fh:
            json.dump(report, fh)
        os.replace(p + ".tmp", p)
        return p
    except OSError:
        return ""


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# THE BINARY IS NOT THE TOOL (22 Dec 2026). scan2html reads `report_template.html` from the
# directory its OWN executable lives in (common.ReadPluginFile -> os.Executable()), and ignores the
# error when it is missing: it writes an EMPTY page and still logs "created successfully!". The
# first install took only the binary out of the archive, so every run produced 0 bytes and the
# report said "rc 0 ... created successfully" under "Not built". The release is installed WHOLE
# (every regular file, flat, by basename) into its own versioned directory, and the install is
# complete only when the template is there.
SCAN2HTML_NEEDS = ("scan2html", "report_template.html")
HTML_MIN_BYTES = 100_000             # the empty template alone is ~0.9 MB; anything far below is broken


def scan2html_dir():
    return os.path.join(BIN_DIR, "scan2html-v%s" % SCAN2HTML_VERSION)


def ensure_scan2html(fetch=None):
    """-> (path to the pinned scan2html binary, blind). Downloaded once, verified by SHA-256.
    No tar member path is trusted: each regular file is written by its BASENAME into the
    versioned directory, so a crafted ../ member cannot land anywhere else."""
    d = scan2html_dir()
    exe = os.path.join(d, "scan2html")
    if all(os.path.exists(os.path.join(d, n)) for n in SCAN2HTML_NEEDS):
        return exe, ""
    os.makedirs(BIN_DIR, exist_ok=True)
    tgz = os.path.join(BIN_DIR, "scan2html.tgz")
    rc, _, err = (fetch or sh)(["curl", "-sfL", "--max-time", "120", "-o", tgz, SCAN2HTML_URL], 150)
    if rc != 0 or not os.path.exists(tgz):
        return "", "scan2html download failed (curl rc %d) - no HTML report this run" % rc
    got = _sha256(tgz)
    if got != SCAN2HTML_SHA256:
        os.remove(tgz)
        return "", "scan2html checksum MISMATCH (got %s) - refused, no HTML report" % got[:16]
    files = {}
    try:
        with tarfile.open(tgz, "r:gz") as tf:
            for m in tf.getmembers():
                name = os.path.basename(m.name)
                if m.isreg() and name and not name.startswith(".") and name not in files:
                    files[name] = tf.extractfile(m).read()
    except (tarfile.TarError, OSError) as e:
        return "", "scan2html archive unreadable (%s)" % type(e).__name__
    finally:
        if os.path.exists(tgz):
            os.remove(tgz)
    missing = [n for n in SCAN2HTML_NEEDS if n not in files]
    if missing:
        return "", "scan2html archive lacks %s - refused" % ", ".join(missing)
    os.makedirs(d, exist_ok=True)
    for name, data in files.items():
        p = os.path.join(d, name)
        with open(p + ".tmp", "wb") as fh:
            fh.write(data)
        os.chmod(p + ".tmp", 0o755 if name == "scan2html" else 0o644)
        os.replace(p + ".tmp", p)
    return exe, ""


# THE DRIVE COPY IS THE CRITICAL + HIGH PAGE (22 Dec 2026). The full page (CRITICAL/HIGH/MEDIUM,
# every reference and CVSS vector, 20 images) measured 25.6 MB; Google's upload limit through the
# Drive connector the daily Claude task uses is about 7 MB. The same reports with only CRITICAL and
# HIGH and the bulky reference fields dropped measured 1.8 MB of JSON (~2.8 MB page). Both pages are
# built; the full one stays on the droplet and the PC.
SLIM_SEVERITIES = ("CRITICAL", "HIGH")
SLIM_DROP = ("References", "CVSS", "VendorSeverity", "Layer", "DataSource", "CweIDs",
             "PublishedDate", "LastModifiedDate", "PkgIdentifier")


def slim_report(report):
    """A copy with CRITICAL/HIGH only, descriptions cut, the bulk fields and package lists gone."""
    out = json.loads(json.dumps(report))
    for r in out.get("Results") or []:
        r.pop("Packages", None)
        vulns = [v for v in (r.get("Vulnerabilities") or []) if v.get("Severity") in SLIM_SEVERITIES]
        for v in vulns:
            for k in SLIM_DROP:
                v.pop(k, None)
            if v.get("Description"):
                v["Description"] = v["Description"][:300]
        r["Vulnerabilities"] = vulns
    return out


def build_slim(exe, paths, stamp):
    d = os.path.join(HTML_DIR, ".slim")
    os.makedirs(d, exist_ok=True)
    slim_paths = []
    for p in paths:
        try:
            with open(p) as fh:
                rep = slim_report(json.load(fh))
        except (OSError, ValueError):
            continue
        sp = os.path.join(d, os.path.basename(p))
        with open(sp, "w") as fh:
            json.dump(rep, fh, separators=(",", ":"))
        slim_paths.append(sp)
    name = "herkos_sbom_%s_critical-high.html" % stamp
    dest = os.path.join(HTML_DIR, name)
    tmp = dest + ".tmp.html"
    rc, out, err = sh(_nice([exe, "generate", "--scan2html-flags", "--report-title",
                             "Herkos estate - CRITICAL + HIGH %s (%d images)" % (stamp, len(slim_paths)),
                             "--output", tmp, "--from", ",".join(slim_paths)]), 300)
    shutil.rmtree(d, ignore_errors=True)
    size = os.path.getsize(tmp) if os.path.exists(tmp) else -1
    if rc != 0 or size < HTML_MIN_BYTES:
        if os.path.exists(tmp):
            os.remove(tmp)
        return {"blind": "critical-high page not built (rc %d, %d bytes)" % (rc, size)}
    os.replace(tmp, dest)
    shutil.copyfile(dest, os.path.join(HTML_DIR, "latest-critical-high.html.tmp"))
    os.replace(os.path.join(HTML_DIR, "latest-critical-high.html.tmp"),
               os.path.join(HTML_DIR, "latest-critical-high.html"))
    return {"name": name, "bytes": size, "sha256": _sha256(dest)}


def build_html(report_paths, stamp):
    """ONE interactive page from every image's report. -> dict for the JSON answer."""
    paths = [p for p in report_paths if p and os.path.exists(p)]
    if not paths:
        return {"blind": "no Trivy reports to render"}
    exe, blind = ensure_scan2html()
    if blind:
        return {"blind": blind}
    os.makedirs(HTML_DIR, exist_ok=True)
    name = "herkos_sbom_%s.html" % stamp
    dest = os.path.join(HTML_DIR, name)
    tmp = dest + ".tmp.html"
    title = "Herkos estate - CVE + SBOM report %s (%d images)" % (stamp, len(paths))
    rc, out, err = sh(_nice([exe, "generate", "--scan2html-flags", "--report-title", title,
                             "--output", tmp, "--from", ",".join(paths)]), 300)
    # SAY WHICH CHECK FAILED. "rc 0 ... created successfully" under "Not built" hid the empty page.
    size = os.path.getsize(tmp) if os.path.exists(tmp) else -1
    if rc != 0 or size < HTML_MIN_BYTES:
        lines = [ln for ln in (err or out).strip().splitlines() if "ERROR" in ln or "FATAL" in ln] or \
            (err or out).strip().splitlines()
        why = ("rc %d" % rc) if rc != 0 else ("no page written" if size < 0 else
                                              "page is %d bytes, under %d - template missing?" % (size, HTML_MIN_BYTES))
        if os.path.exists(tmp):
            os.remove(tmp)
        return {"blind": "scan2html %s: %s" % (why, lines[-1][:200] if lines else "no output")}
    os.replace(tmp, dest)
    shutil.copyfile(dest, os.path.join(HTML_DIR, "latest.html.tmp"))
    os.replace(os.path.join(HTML_DIR, "latest.html.tmp"), os.path.join(HTML_DIR, "latest.html"))
    cutoff = time.time() - HTML_KEEP_DAYS * 86400
    pages = sorted((f for f in os.listdir(HTML_DIR) if f.startswith("herkos_sbom_") and f.endswith(".html")), reverse=True)
    full = [f for f in pages if "critical-high" not in f]
    for f in pages:
        p = os.path.join(HTML_DIR, f)
        if f != name and (f in full[HTML_KEEP_FULL:] or os.path.getmtime(p) < cutoff):
            os.remove(p)
    return {"path": dest, "name": name, "bytes": os.path.getsize(dest), "reports": len(paths),
            "sha256": _sha256(dest), "scan2html": SCAN2HTML_VERSION, "slim": build_slim(exe, paths, stamp)}


def prune_sboms(keep_paths):
    """Drop SBOMs of images nobody runs any more, after SBOM_KEEP_DAYS."""
    cutoff, gone = time.time() - SBOM_KEEP_DAYS * 86400, 0
    try:
        for f in os.listdir(SBOM_DIR):
            p = os.path.join(SBOM_DIR, f)
            if p not in keep_paths and f.endswith(".cdx.json") and os.path.getmtime(p) < cutoff:
                os.remove(p)
                gone += 1
    except OSError:
        pass
    return gone


def edge_check(hosts, ua="Mozilla/5.0"):
    """How the shared proxy answers a long URI, asked over loopback with the real Host and SNI.
    Read-only GETs to OUR OWN proxy; nothing is sent anywhere else."""
    out = {}
    for h in hosts:
        codes = {}
        for n in EDGE_LENGTHS:
            # AS A BROWSER: the bot gate answers curl's own user agent with 404, which is what the
            # first run's "herkos.net 404" measured. err55 = the proxy closed the connection.
            rc, code, _ = sh(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "10",
                              "-A", ua, "--resolve", "%s:443:127.0.0.1" % h, "https://%s/%s" % (h, "a" * n)],
                             timeout=20)
            codes[str(n)] = code.strip() if rc == 0 else "err%d" % rc
        out[h] = codes
    return out


def apt_security():
    """Pending security upgrades and the pending kernel on the HOST, from a simulation. Never installs anything.
    25 Dec 2026: "0 pending" stood beside 313 kernel findings with a published fix. `upgrade` never lists a kernel (it is
    a NEW package), and Ubuntu had 6.8.0-163 in noble-updates while noble-security still held -155."""
    rc, out, err = sh(["apt-get", "-s", "-o", "Debug::NoLocking=1", "dist-upgrade"], timeout=120)
    if rc != 0:
        return {"blind": "apt-get -s rc %d: %s" % (rc, err.strip()[-160:])}
    pk = sorted({ln.split()[1] for ln in out.splitlines()
                 if ln.startswith("Inst ") and ("-security" in ln or ln.startswith("Inst linux-image-"))})
    return {"packages": pk}


# THE HOST ITSELF (operator, 22 Dec 2026: "does it take care only on containers? or also Ubuntu
# itself and all other packages that are not containers"). apt_security() only counts upgrades
# Ubuntu has ALREADY published; it cannot see an unfixed CVE, and it cannot see anything apt did
# not install (pip packages on the host, binaries in /usr/local/bin, node_modules under /opt).
# `trivy rootfs /` reads the dpkg database AND every language manifest and Go/Rust binary on disk.
# Docker's own storage and container mounts are skipped: those are the images, scanned above.
HOST_SKIP = ("/proc", "/sys", "/dev", "/run", "/var/lib/docker", "/var/lib/containerd",
             "/var/lib/cvewatch", "/var/lib/critfix", "/snap", "/tmp", "/var/tmp", "/root/.cache")
HOST_TIMEOUT_S = 1500


def host_scan():
    """-> {"rows", "os", "sbom", "report", "components"} or {"blind"}. SBOM first, then the scan of it."""
    if _low_memory():
        return {"blind": "skipped: %d MB available, under %d" % (mem_available_mb(), MEM_FLOOR_MB)}
    os.makedirs(SBOM_DIR, exist_ok=True)
    path = os.path.join(SBOM_DIR, "host-%s.cdx.json" % time.strftime("%Y-%m-%d"))
    skips = []
    for d in HOST_SKIP:
        skips += ["--skip-dirs", d]
    rc, _, err = sh(_nice(["trivy", "rootfs", "--quiet", "--parallel", "1", "--format", "cyclonedx",
                           "--output", path + ".tmp", "--timeout", "%ds" % (HOST_TIMEOUT_S - 60)] + skips + ["/"]),
                    timeout=HOST_TIMEOUT_S)
    if rc != 0 or not os.path.exists(path + ".tmp"):
        lines = err.strip().splitlines()
        return {"blind": "host SBOM rc %d: %s" % (rc, lines[-1][:200] if lines else "no output")}
    os.replace(path + ".tmp", path)
    for f in os.listdir(SBOM_DIR):                       # one host SBOM a day, 90 days kept
        fp = os.path.join(SBOM_DIR, f)
        if f.startswith("host-") and time.time() - os.path.getmtime(fp) > SBOM_KEEP_DAYS * 86400:
            os.remove(fp)
    rc, out, err = sh(_nice(["trivy", "sbom", "--quiet", "--scanners", "vuln", "--severity", SEVERITIES,
                             "--format", "json", "--timeout", "%ds" % (SCAN_TIMEOUT_S - 30), path]),
                      timeout=SCAN_TIMEOUT_S)
    if rc != 0:
        lines = (err or out).strip().splitlines()
        return {"blind": "host scan rc %d: %s" % (rc, lines[-1][:200] if lines else "no output"), "sbom": path}
    try:
        report = json.loads(out)
        rows, os_name = summarize(report)
    except ValueError as e:
        return {"blind": "unreadable host trivy output: %s" % e, "sbom": path}
    comps, _ = components(path)
    hostname = os.uname().nodename if hasattr(os, "uname") else "host"
    return {"rows": rows, "os": os_name, "sbom": path, "components": comps,
            "report": save_report("HOST %s (%s)" % (hostname, os_name), report)}


def main():
    out = {"trivy": "", "images": {}, "host": {}}
    rc, ver, _ = sh(["trivy", "--version"], timeout=30)
    out["trivy"] = ver.splitlines()[0] if rc == 0 and ver else ""
    by_image = {}
    for name, ref, proj in containers():
        by_image.setdefault(ref, {"containers": [], "projects": []})
        by_image[ref]["containers"].append(name)
        if proj and proj not in by_image[ref]["projects"]:
            by_image[ref]["projects"].append(proj)
    for ref, meta in sorted(by_image.items()):
        # BUILT HERE OR PULLED? A pulled image carries a registry digest; one built on this box
        # does not. Measured from docker, not guessed from the name (postgres:16 has no slash
        # either, and it is not ours to rebuild).
        rc_i, digests, _ = sh(["docker", "image", "inspect", "--format", "{{len .RepoDigests}}", ref])
        meta["local_build"] = rc_i == 0 and digests.strip() == "0"
        res = scan(ref) if out["trivy"] else {"blind": "trivy is not installed on this host"}
        res.update(meta)
        out["images"][ref] = res
    out["sbom_pruned"] = prune_sboms({m.get("sbom") for m in out["images"].values() if m.get("sbom")})
    keep = {_slug(r) + ".json" for r in out["images"]}
    try:
        for f in os.listdir(REPORTS_DIR):
            if f.endswith(".json") and f not in keep and not f.startswith("HOST"):
                os.remove(os.path.join(REPORTS_DIR, f))
    except OSError:
        pass
    args = sys.argv[1:]
    ua = "Mozilla/5.0"
    while args[:1] and args[0] in ("--ua", "--drive") and len(args) > 1:   # --drive: older callers
        if args[0] == "--ua":
            ua = args[1]
        args = args[2:]
    stamp = time.strftime("%Y-%m-%d_%H%M%S", time.gmtime())      # date AND time: every run is its own file
    out["host_scan"] = host_scan() if out["trivy"] else {"blind": "trivy is not installed on this host"}
    out["html"] = build_html([m.get("report") for m in out["images"].values()]
                             + [out["host_scan"].get("report")], stamp)
    out["edge"] = edge_check([h for h in args if h.replace(".", "").replace("-", "").isalnum()], ua)
    out["host"] = apt_security()
    out["mem_available_mb"] = mem_available_mb()
    print("CVEWATCH_JSON " + json.dumps(out, separators=(",", ":")))


if __name__ == "__main__":
    main()

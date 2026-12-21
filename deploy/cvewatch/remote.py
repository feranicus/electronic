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
import json
import os
import subprocess
import sys
import time

SEVERITIES = "CRITICAL,HIGH,MEDIUM"
MEM_FLOOR_MB = 600
SCAN_TIMEOUT_S = 600
# THE SBOM STORE. One CycloneDX file per IMAGE ID (content-addressed: a rebuilt image is a new
# file, an unchanged one is never re-generated). Every daily run re-scans the stored SBOMs against
# that day's advisory database, which is what "governance" means here: a CVE published tomorrow is
# found in an image built last month without touching the image.
SBOM_DIR = "/var/lib/cvewatch/sbom"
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
        rows, os_name = summarize(json.loads(out))
    except ValueError as e:
        return {"blind": "unreadable trivy output: %s" % e, "image_id": iid}
    comps, edges = components(path)
    return {"rows": rows, "os": os_name, "image_id": iid, "sbom": path, "sbom_new": fresh,
            "components": comps, "dependency_edges": edges}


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
    """Pending security upgrades on the HOST, from a simulation. Never installs anything."""
    rc, out, err = sh(["apt-get", "-s", "-o", "Debug::NoLocking=1", "upgrade"], timeout=120)
    if rc != 0:
        return {"blind": "apt-get -s rc %d: %s" % (rc, err.strip()[-160:])}
    pk = sorted({ln.split()[1] for ln in out.splitlines()
                 if ln.startswith("Inst ") and "-security" in ln})
    return {"packages": pk}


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
    args = sys.argv[1:]
    ua = "Mozilla/5.0"
    if args[:1] == ["--ua"] and len(args) > 1:
        ua, args = args[1], args[2:]
    out["edge"] = edge_check([h for h in args if h.replace(".", "").replace("-", "").isalnum()], ua)
    out["host"] = apt_security()
    out["mem_available_mb"] = mem_available_mb()
    print("CVEWATCH_JSON " + json.dumps(out, separators=(",", ":")))


if __name__ == "__main__":
    main()

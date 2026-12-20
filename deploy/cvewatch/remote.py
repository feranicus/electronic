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
import subprocess

SEVERITIES = "CRITICAL,HIGH,MEDIUM"
MEM_FLOOR_MB = 600
SCAN_TIMEOUT_S = 600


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
            rows.append([(v.get("Severity") or "UNKNOWN").upper(), v.get("VulnerabilityID") or "?",
                         v.get("PkgName") or "?", v.get("InstalledVersion") or "",
                         v.get("FixedVersion") or "", typ])
    os_ = (report or {}).get("Metadata", {}).get("OS") or {}
    return rows, ("%s %s" % (os_.get("Family", ""), os_.get("Name", ""))).strip()


def scan(image):
    if mem_available_mb() != -1 and mem_available_mb() < MEM_FLOOR_MB:
        return {"blind": "skipped: only %d MB available (floor %d) - not risking the shared box"
                         % (mem_available_mb(), MEM_FLOOR_MB)}
    rc, out, err = sh(["nice", "-n", "19", "ionice", "-c3", "trivy", "image", "--quiet",
                       "--scanners", "vuln", "--severity", SEVERITIES, "--format", "json",
                       "--parallel", "1", "--timeout", "%ds" % (SCAN_TIMEOUT_S - 30), image],
                      timeout=SCAN_TIMEOUT_S)
    if rc != 0:
        lines = (err or out).strip().splitlines()
        return {"blind": "trivy rc %d: %s" % (rc, lines[-1][:200] if lines else "no output")}
    try:
        rows, os_name = summarize(json.loads(out))
    except ValueError as e:
        return {"blind": "unreadable trivy output: %s" % e}
    return {"rows": rows, "os": os_name}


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
    out["host"] = apt_security()
    out["mem_available_mb"] = mem_available_mb()
    print("CVEWATCH_JSON " + json.dumps(out, separators=(",", ":")))


if __name__ == "__main__":
    main()

"""No committed lockfile may resolve a package below the version that fixes a HIGH we were told about.

20 Dec 2026: trivy in the colt-web deploy reported three HIGH denial-of-service CVEs. The scan only
REPORTS a HIGH (CRITICAL fails the deploy), so without this test the same versions could come back
with the next `npm install` and nobody would read the table.

  react-router 6.30.6   CVE-2026-139998  regex route matching DoS; no 6.x fix, fixed 7.18.3
                        -> react-router-dom pinned to 7.18.8 (webapp/frontend/package.json)
  image-size   1.2.1    CVE-2025-71329 / CVE-2025-71330, fixed 2.0.3. Pulled in by pptxgenjs 4.0.1
                        (the latest release), whose code never require()s it (it asks for
                        'sizeof'), so it was unreachable. Forced to 2.0.4 with an npm `overrides`.

Lockfiles are DERIVED from git, never listed here (class 35).
"""
import json
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FLOORS = {"react-router": (7, 18, 3), "react-router-dom": (7, 18, 3), "image-size": (2, 0, 3)}


def _ver(v):
    out = []
    for part in v.split("-")[0].split(".")[:3]:
        out.append(int("".join(ch for ch in part if ch.isdigit()) or 0))
    return tuple(out + [0] * (3 - len(out)))


def _lockfiles():
    try:
        r = subprocess.run(["git", "ls-files", "-z", "--", "*package-lock.json"], cwd=ROOT,
                           capture_output=True, timeout=30)
        names = [n for n in r.stdout.decode("utf-8", "replace").split("\0") if n]
    except (OSError, subprocess.SubprocessError):
        names = []
    if not names:   # not a git checkout: walk, skipping node_modules
        for d, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in ("node_modules", ".git", "jobhuntwow-app")]
            if "package-lock.json" in files:
                names.append(os.path.relpath(os.path.join(d, "package-lock.json"), ROOT))
    return [n for n in names if not n.startswith("jobhuntwow-app/")]


def test_the_lockfiles_were_found():
    got = _lockfiles()
    assert any(n.replace("\\", "/").endswith("webapp/frontend/package-lock.json") for n in got), got
    assert any("shodan-assessment" in n for n in got), got


@pytest.mark.parametrize("lock", _lockfiles())
def test_no_lockfile_resolves_a_known_vulnerable_version(lock):
    with open(os.path.join(ROOT, lock), "rb") as fh:
        pkgs = json.loads(fh.read().decode("utf-8")).get("packages", {})
    bad = []
    for path, meta in pkgs.items():
        name = path.rsplit("node_modules/", 1)[-1]
        if name in FLOORS and meta.get("version") and _ver(meta["version"]) < FLOORS[name]:
            bad.append("%s %s (needs >= %s)" % (name, meta["version"], ".".join(map(str, FLOORS[name]))))
    assert not bad, "%s: %s" % (lock, bad)


def test_the_floor_comparison_can_fail():
    assert _ver("6.30.6") < FLOORS["react-router"]
    assert _ver("1.2.1") < FLOORS["image-size"]
    assert not _ver("7.18.8") < FLOORS["react-router"]
    assert not _ver("2.0.4") < FLOORS["image-size"]

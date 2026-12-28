"""engine_fresh measures THIS release (28 Dec 2026).

The twin refused PR #31, the first release since "one road" that changed the engine: the container ran
exactly the new code, and the check compared it with sources left in /opt/colt-stack by an older deploy.
The check now compares with the commit itself. The segment is RUN here, with a docker that answers from
a folder, in all four situations."""
import hashlib
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import stagegate  # noqa: E402
from test_teamwork import shell_harness_allowed  # noqa: E402

START, END = "WANT=/opt/stagegate/engine.want", "# WHICH container, and which image?"


def _segment():
    h = stagegate.HEALTH
    return h[h.index(START):h.index(END)]


def _run(tmp_path, want, breaker=None):
    ok, why = shell_harness_allowed()
    if not ok:
        pytest.skip(why)
    if not shutil.which("sha256sum"):
        pytest.skip("no sha256sum here")
    eng = tmp_path / "engine"
    (eng / "scripts").mkdir(parents=True)
    names = ["scripts/f%02d.py" % i for i in range(25)]
    for n in names:
        (eng / n).write_bytes(n.encode())
    lines = "".join("%s  %s\n" % (hashlib.sha256(n.encode()).hexdigest(), n) for n in names)
    if want:
        (tmp_path / "engine.want").write_bytes(lines.encode())
    if breaker:
        breaker(eng)
    seg = _segment().replace("/opt/stagegate/engine.want", str(tmp_path / "engine.want"))
    script = ('C=colt-web\nchk() { echo "CHECK|$1|$2|$3"; }\n'
              'docker() { [ "$1 $2 $3 $4" = "exec -i colt-web sh" ] || return 9\n'
              '  shift 5; sh -c "$(printf %%s "$1" | sed "s#/opt/shodan-skill#%s#")"; }\n' % eng) + seg
    out = subprocess.run(["bash", "-s"], input=script.encode("utf-8"), capture_output=True, timeout=60)
    rows = [ln for ln in out.stdout.decode("utf-8").splitlines() if ln.startswith("CHECK|")]
    assert len(rows) == 1, (out.stdout, out.stderr)
    return rows[0].split("|", 3)[2:]


def test_the_commits_own_engine_passes(tmp_path):
    verdict, detail = _run(tmp_path, True)
    assert verdict == "yes" and "all 25" in detail


def test_one_old_file_fails_and_is_named(tmp_path):
    verdict, detail = _run(tmp_path, True, lambda e: (e / "scripts/f07.py").write_bytes(b"old"))
    assert verdict == "no" and "scripts/f07.py" in detail and "1 of 25" in detail


def test_a_missing_file_fails_and_is_named(tmp_path):
    verdict, detail = _run(tmp_path, True, lambda e: (e / "scripts/f08.py").unlink())
    assert verdict == "no" and "scripts/f08.py" in detail


def test_no_list_is_a_failure_and_never_a_pass(tmp_path):
    verdict, detail = _run(tmp_path, False)
    assert verdict == "no" and "nothing was measured" in detail


def test_the_list_is_the_commit_with_every_deck_builder_in_it():
    if subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True).returncode:
        pytest.skip("not a git checkout")
    rows = dict(reversed(ln.split("  ", 1)) for ln in stagegate.engine_manifest().splitlines())
    for must in ("scripts/run_assessment.py", "scripts/enrich.py", "scripts/shodan_recon.py", "scripts/brand.js",
                 "scripts/build_quantum_deck.js", "scripts/i18n/de.json", "package-lock.json"):
        assert must in rows, must
    blob = subprocess.run(["git", "cat-file", "blob", "HEAD:%s/scripts/brand.js" % stagegate.ENGINE_DIR],
                          cwd=ROOT, capture_output=True).stdout
    assert rows["scripts/brand.js"] == hashlib.sha256(blob).hexdigest()


def test_the_gate_never_compares_with_sources_left_on_the_box():
    assert "/opt/colt-stack/hermes-skills" not in stagegate.HEALTH
    src = open(os.path.join(ROOT, "stagegate.py"), encoding="utf-8").read()
    assert "engine.want <<'WANTEOF'" in src and "engine_manifest())" in src

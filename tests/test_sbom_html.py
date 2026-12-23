"""The daily scan2html report: built on the droplet from the real Trivy JSON, delivered to the
Drive folder by colt-web, and pulled to the operator's PC by a Windows task.

No network and no droplet: scan2html is a stub EXECUTABLE that writes a page (so the real
subprocess call is exercised), Google is a fake session that answers in Drive's own shapes.
"""
import ast
import hashlib
import importlib.util
import io
import json
import os
import stat
import sys
import tarfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))

import cvewatch as cw  # noqa: E402

REMOTE = os.path.join(ROOT, "deploy", "cvewatch", "remote.py")
POSIX = os.name == "posix"


def _remote(tmp_path, monkeypatch):
    monkeypatch.setenv("CVEWATCH_DIR", str(tmp_path / "cw"))
    spec = importlib.util.spec_from_file_location("cvewatch_remote_html", REMOTE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "_nice", lambda a: list(a))   # no nice/ionice on the test box
    return m


def _stub_scan2html(d, template=True):
    """A real executable that behaves like scan2html v0.3.27 (internal/report/generator.go): it
    reads report_template.html from ITS OWN directory, ignores the error when that is missing,
    writes whatever it got, and logs 'created successfully!' either way."""
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "scan2html")
    with open(path, "wb") as fh:
        fh.write(b'#!/usr/bin/env python3\nimport os,sys\na=sys.argv\nout=a[a.index("--output")+1]\n'
                 b'src=a[a.index("--from")+1]\n'
                 b't=os.path.join(os.path.dirname(os.path.realpath(__file__)),"report_template.html")\n'
                 b'body=open(t).read().replace("{TEMP_RESULTS:0}",src) if os.path.exists(t) else ""\n'
                 b'open(out,"w").write(body)\nprint("INFO %s has been created successfully!"%out)\n')
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    if template:
        with open(os.path.join(d, "report_template.html"), "w") as fh:
            fh.write("<html>" + "x" * 200_000 + "{TEMP_RESULTS:0}</html>")
    return path


# ------------------------------------------------------------------ droplet half

def test_the_report_names_the_image_not_the_sbom_file(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    p = m.save_report("ghcr.io/x/colt-web:abc", {"ArtifactName": "/var/lib/cvewatch/sbom/ab.cdx.json"})
    assert json.load(open(p))["ArtifactName"] == "ghcr.io/x/colt-web:abc"
    assert os.path.dirname(p) == m.REPORTS_DIR and "/" not in os.path.basename(p)


@pytest.mark.skipif(not POSIX, reason="the stub binary needs a POSIX exec bit")
def test_build_html_renders_every_report_and_keeps_latest(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    _stub_scan2html(m.scan2html_dir())
    paths = [m.save_report("img%d:1" % i, {"Results": []}) for i in range(3)]
    res = m.build_html(paths + ["/nope.json"], "2026-12-21")
    assert "blind" not in res, res
    assert res["reports"] == 3 and res["name"] == "herkos_sbom_2026-12-21.html"
    page = open(res["path"]).read()
    assert all(p in page for p in paths), "every image's report must reach the page"
    assert open(os.path.join(m.HTML_DIR, "latest.html")).read() == page
    assert res["sha256"] == hashlib.sha256(page.encode()).hexdigest()


@pytest.mark.skipif(not POSIX, reason="the stub binary needs a POSIX exec bit")
def test_an_empty_page_is_named_as_such_not_reported_built(tmp_path, monkeypatch):
    """21 Dec 18:17, production: rc 0, 'created successfully!', and an empty page, because only
    the binary had been installed. The report said 'Not built: rc 0 ... created successfully'."""
    m = _remote(tmp_path, monkeypatch)
    _stub_scan2html(m.scan2html_dir(), template=False)
    os.remove(os.path.join(m.scan2html_dir(), "scan2html"))       # force a reinstall attempt...
    _stub_scan2html(m.scan2html_dir(), template=False)            # ...that we pre-empt: binary only
    monkeypatch.setattr(m, "ensure_scan2html", lambda fetch=None: (os.path.join(m.scan2html_dir(), "scan2html"), ""))
    res = m.build_html([m.save_report("img:1", {"Results": []})], "2026-12-21")
    assert "blind" in res and "0 bytes" in res["blind"] and "template missing" in res["blind"]
    assert not os.path.exists(os.path.join(m.HTML_DIR, "latest.html"))


def test_a_binary_without_its_template_is_not_an_install(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    _stub_scan2html(m.scan2html_dir(), template=False)
    calls = []

    def fetch(cmd, timeout=0):
        calls.append(cmd)
        return 22, "", ""
    exe, blind = m.ensure_scan2html(fetch=fetch)
    assert calls, "a binary without report_template.html was accepted as installed"
    assert exe == "" and "download failed" in blind


def test_no_reports_is_blind_not_an_empty_page(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    assert "blind" in m.build_html(["", "/nope.json"], "2026-12-21")


def _fake_download(payload):
    def fetch(cmd, timeout=0):
        with open(cmd[cmd.index("-o") + 1], "wb") as fh:
            fh.write(payload)
        return 0, "", ""
    return fetch


def _tgz(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def test_a_tampered_download_is_refused(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    exe, blind = m.ensure_scan2html(fetch=_fake_download(_tgz([("scan2html", b"evil")])))
    assert exe == "" and "MISMATCH" in blind
    assert os.listdir(m.BIN_DIR) == [], "the refused archive must not stay on the box"


def _pinned(m, monkeypatch, members):
    payload = _tgz(members)
    monkeypatch.setattr(m, "SCAN2HTML_SHA256", hashlib.sha256(payload).hexdigest())
    return _fake_download(payload)


def test_the_whole_release_is_installed_flat_and_nothing_escapes(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    fetch = _pinned(m, monkeypatch, [("../../escape", b"x"), ("dir/scan2html", b"BIN"),
                                     ("report_template.html", b"<html/>"), ("LICENSE", b"Apache")])
    exe, blind = m.ensure_scan2html(fetch=fetch)
    assert blind == "" and open(exe, "rb").read() == b"BIN"
    assert sorted(os.listdir(m.scan2html_dir())) == ["LICENSE", "escape", "report_template.html", "scan2html"]
    assert os.listdir(m.BIN_DIR) == [os.path.basename(m.scan2html_dir())], "the archive stayed behind"
    assert not (tmp_path / "escape").exists() and not (tmp_path / "cw" / "escape").exists()


def test_an_archive_without_the_template_is_refused(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    exe, blind = m.ensure_scan2html(fetch=_pinned(m, monkeypatch, [("scan2html", b"BIN")]))
    assert exe == "" and "report_template.html" in blind


def test_the_pin_is_a_full_sha256_of_a_versioned_release():
    src = open(REMOTE, encoding="utf-8").read()
    tree = ast.parse(src)
    consts = {t.id: n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
              for t in n.targets if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant)}
    assert len(consts["SCAN2HTML_SHA256"]) == 64 and int(consts["SCAN2HTML_SHA256"], 16) >= 0
    assert consts["SCAN2HTML_VERSION"].count(".") == 2 and "rc" not in consts["SCAN2HTML_VERSION"]


def test_the_drive_page_is_critical_and_high_only_and_small():
    """Google's connector limit is ~7 MB; the full 22 Dec page was 25.6 MB."""
    rep = {"ArtifactName": "img:1", "Results": [{"Target": "t", "Packages": [{"Name": "x"}] * 50,
           "Vulnerabilities": [
               {"VulnerabilityID": "C", "Severity": "CRITICAL", "Description": "d" * 5000,
                "References": ["u"] * 40, "CVSS": {"nvd": {}}, "Title": "keep me"},
               {"VulnerabilityID": "H", "Severity": "HIGH"},
               {"VulnerabilityID": "M", "Severity": "MEDIUM"}]}]}
    import importlib.util
    spec = importlib.util.spec_from_file_location("r_slim", REMOTE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    out = m.slim_report(rep)
    v = out["Results"][0]["Vulnerabilities"]
    assert [x["VulnerabilityID"] for x in v] == ["C", "H"]
    assert "References" not in v[0] and "CVSS" not in v[0] and v[0]["Title"] == "keep me"
    assert len(v[0]["Description"]) == 300 and "Packages" not in out["Results"][0]
    assert len(rep["Results"][0]["Vulnerabilities"]) == 3, "the full report is not modified"


@pytest.mark.skipif(not POSIX, reason="the stub binary needs a POSIX exec bit")
def test_both_pages_are_built(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    _stub_scan2html(m.scan2html_dir())
    res = m.build_html([m.save_report("img:1", {"Results": []})], "2026-12-22")
    assert res["slim"]["name"] == "herkos_sbom_2026-12-22_critical-high.html", res
    assert os.path.exists(os.path.join(m.HTML_DIR, "latest-critical-high.html"))
    assert not os.path.exists(os.path.join(m.HTML_DIR, ".slim"))


def test_the_droplet_no_longer_needs_a_google_credential():
    src = open(REMOTE, encoding="utf-8").read()
    assert "drive_put" not in src and "docker\", \"exec" not in src.replace("'", '"')
    assert not os.path.exists(os.path.join(ROOT, "webapp", "backend", "app", "drive_put.py"))


# ------------------------------------------------------------------ the PC half

def test_pull_html_writes_both_pages_dated_and_latest(tmp_path):
    full = b"<html>" + b"y" * 3000 + b"</html>"
    slim = b"<html>" + b"s" * 2000 + b"</html>"
    asked = []

    class R:
        def __init__(self, body):
            self.returncode, self.stdout, self.stderr = 0, b"1766300000\n" + body, b""

    def runner(cmd, **kw):
        asked.append(cmd[-1])
        return R(slim if "critical-high" in cmd[-1] else full)
    ok, msg = cw.pull_html(["ssh"], "root@x", dest=str(tmp_path), runner=runner)
    assert ok, msg
    names = sorted(os.listdir(tmp_path))
    assert names == ["herkos_sbom_2025-12-21_065320.html", "herkos_sbom_2025-12-21_065320_critical-high.html",
                     "latest-critical-high.html", "latest.html"], names
    assert (tmp_path / "latest.html").read_bytes() == full
    assert (tmp_path / "latest-critical-high.html").read_bytes() == slim


def test_a_second_run_on_the_same_day_is_a_second_file_and_history_is_bounded(tmp_path, monkeypatch):
    """23 Dec 2026, operator: "it rewrites existing file? by that we don't have history"."""
    t = [1766300000]

    class R:
        def __init__(self):
            self.returncode, self.stderr = 0, b""
            self.stdout = b"%d\n" % t[0] + b"<html>" + b"y" * 3000

    def pull():
        assert cw.pull_html(["ssh"], "root@x", dest=str(tmp_path), runner=lambda *a, **k: R())[0]
        return [f for f in sorted(os.listdir(tmp_path)) if f.startswith("herkos_sbom_") and "critical" not in f]
    pull()
    t[0] += 3600
    assert len(pull()) == 2, "the first file of the day was overwritten"
    monkeypatch.setattr(cw, "PC_KEEP_FULL", 2)
    t[0] += 3600
    left = pull()
    assert len(left) == 2 and left[-1] == "herkos_sbom_2025-12-21_085320.html"
    assert len([f for f in os.listdir(tmp_path) if f.startswith("herkos_sbom_") and "critical" in f]) == 3
    assert '"%Y-%m-%d_%H%M%S"' in open(REMOTE, encoding="utf-8").read(), "the droplet names its files the same way"


def test_no_report_yet_is_said_not_written(tmp_path):
    class R:
        returncode, stdout, stderr = 1, b"", b"stat: cannot statx: No such file"
    ok, msg = cw.pull_html(["ssh"], "root@x", dest=str(tmp_path), runner=lambda *a, **k: R())
    assert not ok and "No such file" in msg and os.listdir(tmp_path) == []


def test_the_pc_task_catches_up_after_the_pc_was_off():
    xml = cw.pc_task_xml(r"C:\Py\pythonw.exe", r"C:\Python SW\Linkedin Scraper\cvewatch.py")
    assert "<StartWhenAvailable>true</StartWhenAvailable>" in xml
    assert '"C:\\Python SW\\Linkedin Scraper\\cvewatch.py" --pull-html' in xml
    assert "T%s:00" % cw.PC_TASK_TIME in xml


def test_the_pc_folder_has_no_username_in_the_repo():
    src = open(os.path.join(ROOT, "cvewatch.py"), encoding="utf-8").read()
    assert "C:\\Users" not in src and "\\Users\\" not in src and "SBOM Herkos" in src
    assert cw.PC_DIR.startswith(os.path.expanduser("~")) or os.environ.get("SBOM_PC_DIR")

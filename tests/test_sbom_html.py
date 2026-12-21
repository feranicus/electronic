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
from app import drive_put  # noqa: E402

REMOTE = os.path.join(ROOT, "deploy", "cvewatch", "remote.py")
POSIX = os.name == "posix"


def _remote(tmp_path, monkeypatch):
    monkeypatch.setenv("CVEWATCH_DIR", str(tmp_path / "cw"))
    spec = importlib.util.spec_from_file_location("cvewatch_remote_html", REMOTE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "_nice", lambda a: list(a))   # no nice/ionice on the test box
    return m


def _stub_scan2html(path):
    """A real executable with scan2html's CLI shape: writes --output, names every --from."""
    with open(path, "wb") as fh:
        fh.write(b'#!/usr/bin/env python3\nimport sys\na=sys.argv\nout=a[a.index("--output")+1]\n'
                 b'src=a[a.index("--from")+1]\nopen(out,"w").write("<html>"+"x"*2000+src+"</html>")\n')
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


# ------------------------------------------------------------------ droplet half

def test_the_report_names_the_image_not_the_sbom_file(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    p = m.save_report("ghcr.io/x/colt-web:abc", {"ArtifactName": "/var/lib/cvewatch/sbom/ab.cdx.json"})
    assert json.load(open(p))["ArtifactName"] == "ghcr.io/x/colt-web:abc"
    assert os.path.dirname(p) == m.REPORTS_DIR and "/" not in os.path.basename(p)


@pytest.mark.skipif(not POSIX, reason="the stub binary needs a POSIX exec bit")
def test_build_html_renders_every_report_and_keeps_latest(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    os.makedirs(m.BIN_DIR)
    _stub_scan2html(os.path.join(m.BIN_DIR, "scan2html-%s" % m.SCAN2HTML_VERSION))
    paths = [m.save_report("img%d:1" % i, {"Results": []}) for i in range(3)]
    res = m.build_html(paths + ["/nope.json"], "2026-12-21")
    assert "blind" not in res, res
    assert res["reports"] == 3 and res["name"] == "herkos_sbom_2026-12-21.html"
    page = open(res["path"]).read()
    assert all(p in page for p in paths), "every image's report must reach the page"
    assert open(os.path.join(m.HTML_DIR, "latest.html")).read() == page
    assert res["sha256"] == hashlib.sha256(page.encode()).hexdigest()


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


def test_only_the_binary_leaves_the_archive(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    payload = _tgz([("../../escape", b"x"), ("dir/scan2html", b"BIN")])
    monkeypatch.setattr(m, "SCAN2HTML_SHA256", hashlib.sha256(payload).hexdigest())
    exe, blind = m.ensure_scan2html(fetch=_fake_download(payload))
    assert blind == "" and open(exe, "rb").read() == b"BIN"
    assert sorted(os.listdir(m.BIN_DIR)) == [os.path.basename(exe)]
    assert not (tmp_path / "escape").exists() and not (tmp_path / "cw" / "escape").exists()


def test_the_pin_is_a_full_sha256_of_a_versioned_release():
    src = open(REMOTE, encoding="utf-8").read()
    tree = ast.parse(src)
    consts = {t.id: n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
              for t in n.targets if isinstance(t, ast.Name) and isinstance(n.value, ast.Constant)}
    assert len(consts["SCAN2HTML_SHA256"]) == 64 and int(consts["SCAN2HTML_SHA256"], 16) >= 0
    assert consts["SCAN2HTML_VERSION"].count(".") == 2 and "rc" not in consts["SCAN2HTML_VERSION"]


def test_drive_upload_reaches_only_colt_web_and_only_drive_put():
    tree = ast.parse(open(REMOTE, encoding="utf-8").read())
    execs = [[c.value for c in n.elts if isinstance(c, ast.Constant)] for n in ast.walk(tree)
             if isinstance(n, ast.List) and n.elts and getattr(n.elts[0], "value", None) == "docker"
             and len(n.elts) > 1 and getattr(n.elts[1], "value", None) == "exec"]
    assert execs and all(e[:7] == ["docker", "exec", "-i", "colt-web", "python3", "-m", "app.drive_put"]
                         for e in execs)


def test_drive_upload_is_ok_only_when_google_confirmed(tmp_path, monkeypatch):
    m = _remote(tmp_path, monkeypatch)
    f = tmp_path / "r.html"
    f.write_bytes(b"<html/>")

    class R:
        def __init__(self, rc, out):
            self.returncode, self.stdout, self.stderr = rc, out, b""
    for rc, out, want in ((0, b"drive_put: ok created r.html", True),
                          (0, b"something else", False),
                          (1, b"drive_put: FAILED unauthorized_client", False)):
        monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: R(rc, out))
        assert m.drive_upload({"path": str(f), "name": "r.html"}, "FOLDER")["ok"] is want
    assert m.drive_upload({"path": str(f), "name": "r.html"}, "")["ok"] is False


# ------------------------------------------------------------------ drive_put (colt-web)

class _Resp:
    def __init__(self, code, body):
        self.status_code, self._b, self.text = code, body, json.dumps(body)

    def json(self):
        return self._b


class _Session:
    def __init__(self, existing):
        self.existing, self.calls = existing, []

    def get(self, url, **k):
        self.calls.append(("get", url, k))
        return _Resp(200, {"files": self.existing})

    def post(self, url, **k):
        self.calls.append(("post", url, k))
        return _Resp(200, {"id": "new", "webViewLink": "https://drive/new"})

    def patch(self, url, **k):
        self.calls.append(("patch", url, k))
        return _Resp(200, {"id": "f1", "webViewLink": "https://drive/f1"})


class _Creds:
    token = "TOKEN"


def test_a_new_report_is_created_in_the_folder():
    s = _Session([])
    ok, msg = drive_put.put("r.html", "FOLDER", b"<html/>", session=s, creds=_Creds())
    assert ok and msg.startswith("created")
    verb, url, k = s.calls[-1]
    assert verb == "post" and b'"parents": ["FOLDER"]' in k["data"]
    assert "'FOLDER' in parents" in s.calls[0][2]["params"]["q"]


def test_the_same_name_is_updated_never_duplicated():
    s = _Session([{"id": "f1", "name": "r.html"}])
    ok, msg = drive_put.put("r.html", "FOLDER", b"<html/>", session=s, creds=_Creds())
    assert ok and msg.startswith("updated")
    assert [c[0] for c in s.calls] == ["get", "patch"] and s.calls[1][1].endswith("/f1")


def test_the_missing_scope_names_the_one_console_step(monkeypatch, capsys):
    monkeypatch.setenv("DRIVE_OWNER", "owner@example.org")
    monkeypatch.setenv("GMAIL_SA_B64", __import__("base64").b64encode(b'{"client_id": "1234"}').decode())

    def boom(subject):
        raise RuntimeError("('unauthorized_client: Client is unauthorized ...', {})")
    monkeypatch.setattr(drive_put, "credentials", boom)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"<html/>")))
    assert drive_put.main(["--name", "r.html", "--folder", "F"]) == 1
    out = capsys.readouterr().out
    assert "client id 1234" in out and drive_put.SCOPE in out and "TOKEN" not in out


def test_the_owner_is_derived_never_written_in_the_repo(monkeypatch):
    monkeypatch.delenv("DRIVE_OWNER", raising=False)
    import colt_auth
    assert drive_put.owner() == sorted(colt_auth.ADMIN_EMAILS)[0]
    src = open(drive_put.__file__, encoding="utf-8").read()
    assert "s4biz.io" not in src and "gmail.com" not in src


# ------------------------------------------------------------------ the PC half

def test_the_droplet_is_told_which_folder(monkeypatch):
    seen = {}

    class R:
        returncode, stdout, stderr = 0, b'CVEWATCH_JSON {"images": {}}', b""

    def runner(cmd, **kw):
        seen["cmd"] = cmd[-1]
        return R()
    cw.scan_droplet(["ssh"], "root@x", runner=runner)
    assert "--drive %s" % cw.DRIVE_FOLDER in seen["cmd"]


def test_pull_html_writes_dated_and_latest(tmp_path):
    page = b"<html>" + b"y" * 3000 + b"</html>"

    class R:
        returncode, stdout, stderr = 0, b"1766300000\n" + page, b""
    ok, msg = cw.pull_html(["ssh"], "root@x", dest=str(tmp_path), runner=lambda *a, **k: R())
    assert ok, msg
    names = sorted(os.listdir(tmp_path))
    assert names[0].startswith("herkos_sbom_20") and names[1] == "latest.html"
    assert all((tmp_path / n).read_bytes() == page for n in names)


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

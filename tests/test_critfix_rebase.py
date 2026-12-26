"""26 Dec 2026: 216 CRITICAL and HIGH were left in Joplin after its first patch, 4 of them CRITICAL. Its newest release
stands on Debian 12, where 14 have no fix, and most of the rest needed a new major or sat in tools the server never
loads. REBASE moves the application to Ubuntu 24.04. These tests hold the recipe; no docker is needed."""
import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location("critfix_agent_rebase", os.path.join(ROOT, "deploy", "critfix", "agent.py"))
agent = importlib.util.module_from_spec(_s)
_s.loader.exec_module(agent)

IMAGE = "joplin/server:3.8.1"
CFG = {"User": "joplin", "WorkingDir": "/home/joplin/packages/server", "Entrypoint": ["tini", "--"], "Cmd": ["yarn", "start-prod"],
       "Env": ["PATH=/usr/local/bin:/usr/bin", 'APP_NAME=Joplin "Server" $5 \\ x']}
NM, SRV = "home/joplin/node_modules/", "home/joplin/packages/server/node_modules/"


def _npm(path, installed, fixed, severity="HIGH"):
    return {"id": "CVE-1", "pkg": path.split("node_modules/")[-1], "severity": severity, "installed": installed, "fixed": fixed,
            "status": "fixed", "class": "lang-pkgs", "type": "node-pkg", "path": path + "/package.json"}


ZLIB = {"id": "CVE-2023-45853", "pkg": "zlib1g", "severity": "CRITICAL", "installed": "1:1.2.13.dfsg-1", "fixed": "",
        "status": "will_not_fix", "class": "os-pkgs", "type": "debian", "path": ""}
PAM = dict(ZLIB, id="CVE-2025-6020", pkg="libpam0g", severity="HIGH", fixed="1.5.2-6+deb12u3", status="fixed")
FOUND = [ZLIB, PAM, _npm(SRV + "tar", "6.1.11", "7.5.19", "CRITICAL"), _npm(NM + "tar", "7.5.22", "8.0.2"),
         _npm(SRV + "nodemailer", "6.10.1", "7.0.11"), _npm(SRV + "nodemailer", "6.10.1", "10.0.6"),
         _npm(SRV + "markdown-it", "13.0.2", "15.0.2, 14.3.2"), _npm(SRV + "linkify-it", "4.0.1", "5.0.2"),
         _npm(NM + "html-minifier", "4.0.0", ""), _npm("usr/local/lib/node_modules/npm/node_modules/promzard", "3.0.1", ""),
         _npm("usr/local/lib/node_modules/pm2/node_modules/basic-ftp", "5.3.1", "6.2.1"),
         _npm(SRV + "samlify/node_modules/@xmldom/xmldom", "0.8.13", "0.9.11, 0.8.14")]


@pytest.fixture
def built(monkeypatch, tmp_path):
    """derive() with a builder that records. -> the Dockerfiles it was asked to build."""
    out = []
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "s.json"))
    monkeypatch.setattr(agent, "image_id", lambda ref: "" if ref.startswith("critfix/") else "sha256:1")
    monkeypatch.setattr(agent, "_inspect", lambda ref: {"Config": CFG})
    monkeypatch.setattr(agent, "_build", lambda tag, df: (out.append(df), (0, ""))[1])
    return out


def test_joplin_leaves_its_old_base_and_starts_as_before(built):
    ref, note = agent.derive(IMAGE, FOUND, "joplin", ["tini", "--", "yarn", "start-prod"])
    assert ref.startswith("critfix/joplin_server:") and note.startswith("moved to ubuntu:24.04")
    app, new = built[0].split("\nFROM ubuntu:24.04\n")
    assert "FROM joplin/server:3.8.1 AS app\n" in app and "--only-upgrade" not in app, "the old system packages stay behind"
    assert "apt-get upgrade -y" in new and "COPY --from=app --chown=joplin /home/joplin /home/joplin" in new
    lines = new.splitlines()
    assert lines[-2:] == ['ENTRYPOINT ["tini", "--"]', 'CMD ["yarn", "start-prod"]']
    assert "USER joplin" in lines and "WORKDIR /home/joplin/packages/server" in lines
    assert r'ENV APP_NAME="Joplin \"Server\" \$5 \\ x"' in lines, "a value arrives exactly as it was"
    users, files = new.index("/etc/passwd"), new.index("--chown=joplin")
    assert users < files < new.index("USER joplin") < new.index("require(m)"), "proved as the user that will run it"


def test_every_finding_is_replaced_removed_or_left_behind(built):
    agent.derive(IMAGE, FOUND, "joplin")
    app = built[0].split("\nFROM ubuntu:24.04\n")[0]
    for spec in ("nodemailer@10.6.7", "markdown-it@14.3.4", "linkify-it@5.0.4", "tar@8.1.9", "@xmldom/xmldom@0.8.14"):
        assert spec in app, spec
    gone = next(ln for ln in app.splitlines() if ln.startswith("RUN rm -rf '"))
    for d in agent.REBASE["joplin/server"]["drop"]:
        assert "'/%s'" % d in gone, d
    assert app.index("RUN rm -rf '") < app.index("prove.mjs before"), "what is removed is not expected to load"


def test_a_removed_directory_is_never_also_replaced():
    spec = agent.REBASE["joplin/server"]
    _, _, npm, _ = agent.derive_plan(FOUND, False, spec["drop"], spec["majors"])
    assert npm and not [d for _, _, d in npm if any(d.lstrip("/").startswith(x) for x in spec["drop"])]


def test_what_only_joplin_was_tried_with_stays_with_joplin():
    assert agent.major_fix("tar", "7.5.22", "8.0.2", agent.REBASE["joplin/server"]["majors"]) == "8.1.9"
    assert agent.major_fix("tar", "7.5.22", "8.0.2") == "" and agent.derive_plan([FOUND[3]])[2] == []


def test_the_server_starts_without_pm2_and_keeps_its_start_command():
    """Docker restarts it now, so the way it is started must hand signals and the exit code on (exec)."""
    spec = agent.REBASE["joplin/server"]
    assert spec["run"].count('"exec node dist/index.js') == 2 and "grep -q" in spec["run"], "a changed upstream script stops the build"
    with open(os.path.join(ROOT, "deploy", "joplin", "agent.py"), encoding="utf-8") as fh:
        assert "restart: unless-stopped" in fh.read()


def test_an_image_that_cannot_be_read_is_not_moved(built, monkeypatch):
    monkeypatch.setattr(agent, "_inspect", lambda ref: {})
    ref, why = agent.derive(IMAGE, FOUND, "joplin")
    assert ref == "" and "cannot be read" in why and not built


def test_every_other_image_is_built_as_before(built):
    agent.derive("crm:1", [_npm("app/node_modules/a", "1.0.0", "1.0.1")], "node")
    assert " AS app" not in built[0] and built[0].endswith("USER node\n") and built[0].count("FROM ") == 2


def test_the_moved_image_is_measured_and_rehearsed_like_any_other(monkeypatch):
    """The running image is a critfix/ one, so its replacement starts from the release itself."""
    asked = []
    c = {"name": "joplin-server", "ref": "critfix/joplin_server:459f59018631", "origin": IMAGE, "image_id": "old", "user": "joplin",
         "entrypoint": ["tini", "--"], "cmd": ["yarn", "start-prod"], "env": [], "project": "joplin", "service": "app", "mounts": []}
    monkeypatch.setattr(agent, "keep_rollback", lambda c: "")
    monkeypatch.setattr(agent, "old_npm_patch", lambda r: False)
    monkeypatch.setattr(agent, "image_id", lambda r: {"critfix/joplin_server:459f59018631": "old"}.get(r, r))
    monkeypatch.setattr(agent, "pull", lambda r: (True, ""))
    monkeypatch.setattr(agent, "derive", lambda base, *a, **k: ("critfix/joplin_server:new", "moved") if base == IMAGE else ("", "nothing"))
    monkeypatch.setattr(agent, "scan", lambda r: ([] if r.endswith(":new") else FOUND, ""))
    monkeypatch.setattr(agent, "rehearse", lambda c, r: (asked.append(r), (True, "5 page(s) answer as today"))[1])
    monkeypatch.setattr(agent, "swap", lambda c, p, reason="": (True, "running"))
    r = agent.remedy_image(c, FOUND[:3])
    assert r["ok"] and r["to"] == "critfix/joplin_server:new" and asked == ["critfix/joplin_server:new"], json.dumps(r["tried"])

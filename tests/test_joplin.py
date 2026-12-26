"""The private notes server, and what its breakdown of 25 Dec 2026 taught the other tools. It published on an address of the
Amnezia VPN. The VPN was removed on 20 Dec; five days later a security fix recreated the container, and neither the new nor
the old version could start. No docker, no server and no Tailscale here: `sh` answers like them."""
import importlib.util
import io
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, *path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


jop, run, crit = _load("joplin_agent", "deploy", "joplin", "agent.py"), _load("joplin_run", "deploy", "joplin", "run.py"), \
    _load("critfix_for_joplin", "deploy", "critfix", "agent.py")
NAME = "herkos-server.tail1234.ts.net"
APP = {"name": "joplin-server", "ref": "critfix/rollback:joplin-server", "origin": "joplin/server:latest", "image_id": "old", "project": "joplin",
       "service": "app", "files": ["/opt/joplin/docker-compose.yml"], "workdir": "/opt/joplin", "status": "created", "health": "", "has_health": False, "restart": "unless-stopped", "env": []}
DB = dict(APP, name="joplin-db", ref="critfix/postgres:1", origin="postgres:16", service="db", status="running",
          env=["POSTGRES_USER=joplin", "POSTGRES_DB=joplin"])


class Box:
    """critfix's helpers and the server's commands."""
    WORK = OVR_DIR = "."
    repo_of, _env, _back = staticmethod(crit.repo_of), staticmethod(crit._env), staticmethod(crit._back)

    def __init__(self, tmp, tailnet="s4biz.io", backup=True, lab=True, up=True, notes="812", key_ok=False):
        self.notes, self.key_ok = notes, key_ok
        self.did, self.backup, self.lab, self.answers, self.tailnet = [], backup, lab, False, tailnet
        self.up, self.tmp, self.app = up, tmp, dict(APP)
        self.ovr = {"services": {"app": {"image": "critfix/rollback:joplin-server", "labels": {}},
                                 "db": {"image": "critfix/postgres:1", "volumes": ["critfix_pgdata:/d"]}}, "volumes": {"critfix_pgdata": {}}}

    def containers(self, include_stopped=False):
        return [self.app, dict(DB)] if include_stopped else [dict(DB)]

    db_down = staticmethod(lambda c: c["status"] != "running")
    disk_free_gb = staticmethod(lambda: 20.0)
    last_words = staticmethod(lambda n, k=4: "; its log: x")

    def backup_first(self, db, image=""):
        self.did.append("backup")
        return self.backup, "backup restored and counted: 23 tables, 5 rows, " + os.path.join(self.tmp, "d.sql")

    def pull(self, ref):
        self.did.append("pull " + ref)
        return True, ""

    def rehearse(self, c, image):
        self.did.append("rehearse")
        return self.lab, "1 page(s) answer as today"

    def read_ovr(self, p):
        return json.loads(json.dumps(self.ovr))

    def write_ovr(self, p, d):
        self.ovr = d

    def compose_up(self, c):
        self.did.append("up")
        self.files, self.answers = c["files"], self.up
        return 0, "", ""

    def sh(self, a, timeout=0, input=None, env=None):
        if a[:3] == ["tailscale", "status", "--json"]:
            return 0, json.dumps({"BackendState": "Running", "CurrentTailnet": {"Name": self.tailnet, "MagicDNSEnabled": True},
                                  "Self": {"DNSName": NAME + ".", "TailscaleIPs": ["100.64.0.9"], "KeyExpiry": "2027-06-23T10:00:00Z"}}), ""
        if a[:3] == ["tailscale", "switch", "--list"]:
            return 0, "ID    Tailnet   Account\nab12  old.net   x@old.net*\ncd34  s4biz.io  y\n", ""
        if a[:2] == ["tailscale", "switch"]:
            self.did.append("switch " + a[2])
            return 0, "", ""
        if a[:2] == ["tailscale", "serve"]:
            self.did.append("serve")
            return 0, '{"TCP":{"22300":{"TCPForward":"127.0.0.1:22300"}}}', ""
        if a[:2] == ["tailscale", "login"]:
            assert os.path.exists(jop.KEY_FILE) and "tskey" not in " ".join(a).replace(".tskey", ""), "a file, never the key itself"
            self.tailnet = "s4biz.io" if self.key_ok else self.tailnet
            return 0 if self.key_ok else 1, "", ""
        if a[:2] == ["docker", "stop"]:
            return 0, "", ""
        if a[:2] == ["docker", "exec"] and "-c" in a:
            self.did.append(a[-1].split()[0])
            return 0, "", ""
        if a[:3] == ["docker", "compose", "version"]:
            return 0, "2.40.1\n", ""
        if a[0] == "curl":
            assert "Host: %s:22300" % NAME in a, "Joplin refuses every address but its own"
            return 0, '{"status":"ok"}' if self.answers else "", ""
        if a[:2] == ["docker", "inspect"]:
            return 0, "running 0\n" if self.up else "exited 0\n", ""
        if "node" in a:
            d = json.loads(input)
            return 0, json.dumps(d["check"] == "$2a$10$default" if "check" in d else "$2a$10$new"), ""
        if "psql" in a:
            sql = input.decode()
            if "jop_type IN" in sql:
                return (0, self.notes + "\n", "") if self.notes else (1, "", "no such table")
            self.did.append(sql.split()[0])
            return 0, "u1|$2a$10$default\nu2|$2a$10$his\n" if "SELECT id, password" in sql else "u2|me@example.invalid|0|1|812\n", ""
        raise AssertionError(a)


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(jop, "OVERRIDE", str(tmp_path / "compose.herkos.yml"))
    monkeypatch.setattr(jop, "KEY_FILE", str(tmp_path / ".tskey"))
    monkeypatch.setattr(jop.time, "sleep", lambda s: None)
    return lambda **k: Box(str(tmp_path), **k)


def test_it_moves_to_an_address_that_cannot_disappear(box, capsys):
    b = box()
    assert jop.install(b) == 0
    text = open(jop.OVERRIDE, encoding="utf-8").read()
    assert '!override\n      - "127.0.0.1:22300:22300"' in text and "172." not in text and "0.0.0.0" not in text
    assert 'APP_BASE_URL: "http://%s:22300"' % NAME in text
    assert b.files == ["/opt/joplin/docker-compose.yml", jop.OVERRIDE], "the stack's own file first, ours after it"
    assert "app" not in b.ovr["services"] and b.ovr["services"]["db"]["volumes"], "the database stays on its volume"
    d = json.loads(capsys.readouterr().out.split("JOPLIN_JSON ")[1])
    assert d["url"] == "http://%s:22300" % NAME and d["users"][0]["notes"] == "812"
    assert b.did[:4] == ["backup", "pull " + jop.IMAGE, "rehearse", "up"] and "serve" in b.did


@pytest.mark.parametrize("k", [{"backup": False}, {"lab": False}, {"tailnet": "old.net"}])
def test_nothing_changes_without_a_backup_a_rehearsal_and_the_right_network(box, k):
    b = box(**k)
    assert jop.install(b) == 1 and "up" not in b.did and not os.path.exists(jop.OVERRIDE) and "app" in b.ovr["services"]


def test_without_a_note_it_starts_empty_and_only_then(box):
    b = box(notes="0")
    assert jop.install(b) == 0
    assert b.did[:5] == ["backup", "pull " + jop.IMAGE, "DROP", "CREATE", "up"] and "rehearse" not in b.did
    for n in ("1", ""):                        # one note, or a count that did not work
        b = box(notes=n)
        assert jop.install(b) in (0, 1) and "DROP" not in b.did


@pytest.mark.parametrize("ok", [True, False])
def test_the_key_he_already_gave_is_tried_first_and_deleted(box, capsys, ok):
    b = box(tailnet="old.net", key_ok=ok)
    with open(jop.KEY_FILE, "w", encoding="utf-8") as fh:
        fh.write("x")
    asked = []
    rc = jop.connect(b, popen=lambda a, **k: (asked.append(1), Login(b, True))[1])
    assert rc == 0 and bool(asked) != ok and not os.path.exists(jop.KEY_FILE)


def test_a_start_that_fails_says_why_and_is_not_shared(box, capsys):
    b = box(up=False)
    assert jop.install(b) == 1 and "serve" not in b.did
    assert "exited" in capsys.readouterr().out


def test_a_second_run_changes_nothing(box):
    b = box()
    jop.install(b)
    b.app["status"], b.did = "running", []
    assert jop.install(b) == 0 and "up" not in b.did and "backup" not in b.did


def test_the_default_password_never_stays(box, capsys):
    b = box()
    jop.lock_default_password(b, APP, DB)
    assert b.did == ["SELECT", "UPDATE"] and "replaced by a random one" in capsys.readouterr().out


class Login:
    def __init__(self, box, joins):
        self.stdout = io.BytesIO(b"\nTo authenticate, visit:\n\n\thttps://login.tailscale.com/a/abc123\n\n")
        self.box, self.joins = box, joins

    def wait(self):
        self.box.tailnet = "s4biz.io" if self.joins else self.box.tailnet


@pytest.mark.parametrize("joins", [True, False])
def test_joining_shows_the_page_and_a_login_nobody_finished_is_undone(box, capsys, joins):
    b = box(tailnet="old.net")
    rc = jop.connect(b, popen=lambda a, **k: Login(b, joins))
    assert "LOGIN_URL https://login.tailscale.com/a/abc123" in capsys.readouterr().out
    assert (rc, b.did) == ((0, []) if joins else (1, ["switch ab12"]))


def test_the_key_that_runs_out_is_announced():
    import datetime
    now = datetime.datetime(2027, 6, 10, tzinfo=datetime.timezone.utc)
    assert jop.key_days("2027-06-23T10:00:00.123456789Z", now) == 13 <= jop.KEY_WARN_DAYS
    assert jop.key_days("0001-01-01T00:00:00Z", now) is None and jop.key_days("", now) is None


# ------------------------------------------------------------------ the operator's side

class Lock:
    def __enter__(self):
        return True

    def __exit__(self, *e):
        self.gone = True


def _go(rcs=(0, 0, 0), pw=None, why=""):
    sent, opened, lock = [], [], Lock()

    def call(cmd, payload, line, limit):
        sent.append((cmd, payload))
        if len(sent) == 1:
            line("LOGIN_URL https://login.tailscale.com/a/abc")
            line("LOGIN_URL https://example.invalid/a/abc")
        if len(sent) == 2:
            line('JOPLIN_JSON {"url": "http://%s:22300", "users": [], "expires": ""}' % NAME)
        return rcs[len(sent) - 1]
    rc = run.go(["ssh"], "root@x", call=call, opener=opened.append, probe=lambda u: why, ask=lambda u: pw, lock=lock, key=lambda: "tskey-auth-geheim")
    assert lock.gone
    return rc, sent, opened


def test_the_password_travels_on_stdin_only_and_only_tailscales_page_opens():
    rc, sent, opened = _go(pw={"id": "u2", "password": "ein langes geheimnis"})
    assert rc == 0 and opened == ["https://login.tailscale.com/a/abc"] and len(sent) == 3
    assert b"geheimnis" in sent[2][1] and not any("geheim" in " ".join(c) for c, _ in sent)
    assert b".tskey" in sent[0][1] and b"tskey-auth" not in sent[0][1] and b".tskey" not in sent[1][1]


def test_it_is_not_ok_until_this_pc_can_open_it(capsys):
    assert _go(why="timed out")[0] == 1 and "this PC cannot open" in capsys.readouterr().out
    assert _go(rcs=(1,))[0] == 1


def test_the_scripts_are_valid_shell_and_keep_their_own_input():
    import shutil
    import subprocess
    for verb in ("connect", "install"):
        s = run.script(verb)
        assert "agent.py %s </dev/null; RC=$?" % verb in s and s.endswith("exit $RC\n") and "\r" not in s
        if os.name != "nt" and shutil.which("bash"):
            assert subprocess.run(["bash", "-n"], input=s.encode(), timeout=30).returncode == 0


def test_a_short_or_mistyped_password_is_asked_again():
    typed = iter(["short", "long enough 1234", "long enough 9999", "long enough 1234", "long enough 1234"])
    got = run.new_password([{"id": "u1", "email": "a", "notes": "3", "admin": "0"}], ask=lambda p: "1", hidden=lambda p: next(typed))
    assert got == {"id": "u1", "password": "long enough 1234"}
    assert run.new_password([{"id": "u1", "email": "a", "notes": "3", "admin": "0"}], ask=lambda p: "") is None


def test_the_first_account_becomes_his(tmp_path):
    typed = iter(["long enough 1234"] * 2)
    new = [{"id": "u1", "email": "admin@localhost", "notes": "0", "admin": "1"}]
    got = run.account(new, ask=lambda p: "", hidden=lambda p: next(typed), mail=lambda: "me@example.invalid")
    assert got == {"id": "u1", "email": "me@example.invalid", "password": "long enough 1234"}
    env = tmp_path / ".env"
    env.write_bytes(b"A=1\r\nTS_AUTHKEY=tskey-auth-abc-DEF\r\n")
    assert run.twin_key(str(env)) == "tskey-auth-abc-DEF" and run.twin_key(str(tmp_path / "none")) == ""


def test_no_personal_address_is_in_the_public_files():
    for p in (("deploy", "joplin", "agent.py"), ("deploy", "joplin", "run.py"), ("docs", "JOPLIN.md")):
        with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
            assert "@s4biz" not in fh.read(), p


def test_critfix_follows_the_same_version():
    v = jop.IMAGE.split(":")[1]
    assert crit.CANDIDATES["joplin/server"] == ["joplin/server:" + v], "the full tag: Docker Hub has no 3.8"
    assert "--joplin" in open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()


# ------------------------------------------------------------------ what the security repair learned

def test_a_container_on_an_address_the_server_lost_is_not_recreated(monkeypatch):
    ports = {"22300/tcp": [{"HostIp": "172.29.172.1", "HostPort": "22300"}]}
    assert crit.lost_address(ports, lambda ip: False) == "172.29.172.1" and crit.lost_address(ports, lambda ip: True) == ""
    for ip in ("", "0.0.0.0", "::", "127.0.0.1"):
        assert crit.lost_address({"80/tcp": [{"HostIp": ip}]}) == ""
    monkeypatch.setattr(crit, "lost_address", lambda b: "172.29.172.1" if b == ports else "")
    monkeypatch.setattr(crit, "compose_up", lambda *a, **k: pytest.fail("the running container would be gone for good"))
    ok, why = crit.swap(dict(APP, bindings=ports), {"image": "critfix/new:1"})
    assert not ok and "172.29.172.1" in why


def test_a_service_that_does_not_run_is_not_every_service_answers(monkeypatch, tmp_path):
    monkeypatch.setattr(crit, "STATE", str(tmp_path / "s.json"))
    monkeypatch.setattr(crit, "containers", lambda include_stopped=False: Box("").containers(include_stopped))
    monkeypatch.setattr(crit, "sh", lambda a, **k: (1, "", "cannot assign requested address"))
    monkeypatch.setattr(crit, "pages", lambda n: {})
    said = []
    monkeypatch.setattr(crit, "log", said.append)
    res = crit.heal_pages()
    assert not res["joplin-server"]["ok"] and "cannot assign" in res["joplin-server"]["detail"]
    assert not any("every service" in s for s in said)
    monkeypatch.setattr(crit, "sh", lambda a, **k: (0, "", ""))
    monkeypatch.setattr(crit, "healthy", lambda *a, **k: (True, "running"))
    assert crit.heal_pages()["joplin-server"]["ok"], "a service that only needed a start gets one"


def test_a_page_is_found_without_an_exposed_port():
    assert crit.web_ports({"Env": ["APP_PORT=22300"]}) == ["22300"]
    assert crit.web_ports({"ExposedPorts": {"3000/tcp": {}, "53/udp": {}}, "Env": ["APP_PORT=1"]}) == ["3000"]

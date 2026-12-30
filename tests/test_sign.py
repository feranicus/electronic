"""Document signing on the test platform (deploy/sign, 28 Dec 2026): on demand, out of the way of the release gate, and no document
without a proven backup. No docker, no server and no internet here: `sh` and a small Google answer like them."""
import base64
import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIGN = os.path.join(ROOT, "deploy", "sign")
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)


def _load(name, *path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


run = _load("sign_run_t", "deploy", "sign", "run.py")
with open(os.path.join(SIGN, "compose.yml"), encoding="utf-8") as _fh:
    STACK = yaml.safe_load(_fh)["services"]
LENT = {"issuer": "https://crm.herkos.net/api/crmgate/oidc", "client_secret": "c" * 64, "backup_key": "b" * 64,
        "mail": {"GMAIL_SENDER": "sender@example.invalid", "GMAIL_SA_B64": "e30="},
        "spaces": {"SPACES_KEY": "k", "SPACES_SECRET": "s", "SPACES_BUCKET": "b"}}


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGN_ROOT", str(tmp_path))
    m = _load("sign_agent_t", "deploy", "sign", "agent.py")
    for d in ("run", "logs", "backups"):
        os.makedirs(os.path.join(str(tmp_path), d))
    monkeypatch.setattr(m, "sh", lambda *a, **k: pytest.fail("not stubbed: %s" % (a[0],)))
    return m


# ---- out of the way of the release gate

def test_only_the_front_is_always_on_and_a_test_always_goes_first():
    assert {n for n, s in STACK.items() if s["restart"] != "no"} == {"web"}
    assert all(s["cpu_shares"] < 1024 for s in STACK.values())
    limits = sum(int(s["mem_limit"].rstrip("m")) for s in STACK.values())
    assert limits <= 1700, "the test droplet has 4 GB and the gate needs its share: %d MB" % limits


def test_the_gate_never_takes_our_front_for_its_own_proxy():
    """stagegate and caddyguard find the proxy with `docker ps --format {{.Names}} | grep -i caddy | head -1`."""
    with open(os.path.join(ROOT, "stagegate.py"), encoding="utf-8") as fh:
        assert "grep -i caddy | head -1" in fh.read()
    assert all("caddy" not in s["container_name"] for s in STACK.values())


def test_nothing_but_the_front_is_reachable_from_outside():
    assert {n for n, s in STACK.items() if s.get("ports")} == {"web"}
    assert STACK["db"]["networks"] == ["back"]


def test_images_are_pinned_and_mail_downloads_nothing_more():
    assert all(re.search(r":[\w.-]*\d+\.\d+", s["image"]) for s in STACK.values())
    assert STACK["mail"]["image"] == STACK["app"]["image"] and "@sha256:" in STACK["app"]["image"]


def test_what_a_container_reads_is_readable_for_its_user(tmp_path):
    """30 Dec 2026, first installation: mail.js came with umask 077, Documenso's user is uid 1001 and not root, so node ended with EACCES."""
    ours = {v.split(":")[0][2:] for s in STACK.values() for v in s.get("volumes", []) if v.startswith("./")} & set(run.FILES)
    assert ours == set(run.SHARED), "a mounted file nobody but root can read, or an open file nobody mounts: %s" % sorted(ours ^ set(run.SHARED))
    from test_teamwork import shell_harness_allowed
    if not shell_harness_allowed():
        pytest.skip("no POSIX shell here; the gate on GitHub runs it")
    here = str(tmp_path / "sign")
    script = run.put().replace(run.REMOTE + "/", here + "/").replace("mkdir -p " + run.REMOTE, "mkdir -p " + here).replace("/etc/systemd/system/", here + "/")
    p = subprocess.run(["bash", "-s"], input=script.encode(), capture_output=True)
    assert p.returncode == 0, p.stderr
    modes = {f: os.stat(os.path.join(here, f)).st_mode & 0o777 for f in run.FILES}
    assert modes == {f: 0o644 if f in run.SHARED else 0o600 for f in run.FILES}


def test_a_mail_container_that_ended_says_why(agent, monkeypatch, capsys):
    monkeypatch.setattr(agent, "ports_taken", lambda: "")
    monkeypatch.setattr(agent, "certificate", lambda p: None)
    monkeypatch.setattr(agent, "has_data", lambda: False)
    monkeypatch.setattr(agent, "wake", lambda *a, **k: "")
    monkeypatch.setattr(agent, "mem_mb", lambda: 1)
    monkeypatch.setattr(agent.shutil, "disk_usage", lambda p: type("D", (), {"free": 50e9}))

    def sh(cmd, **k):
        if "logs" in cmd:
            return 0, "", "Error: EACCES: permission denied, open '/mail/mail.js'"
        if "--check" in cmd:
            return 1, "", "container abc is not running"
        return 0, '{"isAvailable":true}', ""
    monkeypatch.setattr(agent, "sh", sh)
    assert agent.install(LENT) == 1
    assert "EACCES" in capsys.readouterr().out


# ---- who gets in

def test_the_sign_in_matches_the_provider_exactly():
    from app import crmgate
    env = STACK["app"]["environment"]
    assert env["NEXT_PRIVATE_OIDC_CLIENT_ID"] in crmgate.CLIENTS
    assert crmgate.CLIENTS["documenso"][0] == "https://%s/api/auth/callback/oidc" % run.HOST == "https://" + crmgate.SIGN_HOST + "/api/auth/callback/oidc"
    assert env["NEXT_PUBLIC_DISABLE_EMAIL_PASSWORD_SIGNIN"] == env["NEXT_PUBLIC_DISABLE_EMAIL_PASSWORD_SIGNUP"] == "true"
    assert set(env["NEXT_PRIVATE_ALLOWED_SIGNUP_DOMAINS"].split(",")) == crmgate.CRM_DOMAINS


def test_secrets_are_kept_and_what_production_lends_is_renewed(agent):
    first = agent.merge_env({}, LENT)
    again = agent.merge_env(first, dict(LENT, client_secret="d" * 64))
    assert again.pop("OIDC_CLIENT_SECRET") == "d" * 64 and first.pop("OIDC_CLIENT_SECRET") == "c" * 64
    assert first == again, "a new encryption key would lock every stored document"
    used = set(re.findall(r"\$\{(\w+)\}", json.dumps(STACK)))
    assert used <= set(first) | {"OIDC_CLIENT_SECRET"}, "compose asks for a value nobody writes"
    with pytest.raises(ValueError):
        agent.env_text({"A": "x\nB=y"})


def test_what_is_missing_on_production_is_named_and_never_shown():
    box = base64.b64encode(b"SPACES_KEY=k\nSPACES_BUCKET='b'\n").decode()
    lent, why = run.parse_lent("LENT %s\nSPACES %s" % (json.dumps({k: LENT[k] for k in ("issuer", "client_secret", "backup_key", "mail")}), box))
    assert lent is None and why == "missing on production: SPACES_SECRET"
    assert run.parse_lent("Traceback\nKeyError: 'documenso'")[0] is None


# ---- the waker

def test_a_signing_link_is_never_written_down():
    """Whoever has the address may sign. The regex is what the front's log uses (Go and Python agree on this syntax)."""
    with open(os.path.join(SIGN, "Caddyfile"), encoding="utf-8") as fh:
        rx, to = re.search(r'request>uri regexp "(.+)" "(.+)"', fh.read()).groups()
    for uri in ("/sign/tok3n", "/sign/tok3n/complete.data?x=1", "/d/tok3n", "/api/files/token/tok3n/a.pdf",
                "/api/trpc/recipient.sign?input=%7B%22token%22%3A%22tok3n%22%7D"):
        assert "tok3n" not in re.sub(rx, lambda m: (m.group(1) or "") + "-", uri), uri
    assert to == "$1-"


def _line(uri, status, ts):
    return json.dumps({"ts": ts, "status": status, "request": {"uri": uri}}) + "\n"


def test_people_keep_it_awake_and_scanners_do_not(agent, monkeypatch):
    clock, stopped, state = [100000.0], [], ["ready"]
    monkeypatch.setattr(agent, "app_state", lambda: state[0])
    monkeypatch.setattr(agent, "dc", lambda *a, **k: stopped.append(a) or (0, "", ""))
    w = agent.Waker(now=lambda: clock[0])
    day = datetime.datetime.fromtimestamp(clock[0], datetime.timezone.utc).date().isoformat()
    agent.remember(backup_day=day, tick_day=day)
    with open(agent.LOGF, "w") as fh:
        fh.write(_line("/sign/-", 200, 1))
    w.tick()
    clock[0] += agent.IDLE_S - 10
    with open(agent.LOGF, "a") as fh:
        fh.write(_line("/api/trpc/x", 200, clock[0]) + _line("/sign/-", 200, clock[0])[:20])      # and half a line
    clock[0] += agent.IDLE_S - 10
    w.tick()
    assert not stopped, "somebody worked in it within the hour"
    with open(agent.LOGF, "w") as fh:                                    # rotated: a new, shorter file
        fh.write(_line("/wp-login.php", 404, clock[0]) + _line("/", 200, clock[0]) + _line("/api/trpc/x", 401, clock[0]))
    clock[0] += 60
    w.tick()
    assert stopped == [("stop", "app", "mail", "db")]


def test_it_waits_while_a_release_test_has_the_memory(agent, monkeypatch):
    started = []
    monkeypatch.setattr(agent, "app_state", lambda: "asleep")
    monkeypatch.setattr(agent, "wake", lambda *a, **k: started.append(1) or "")
    w = agent.Waker()
    monkeypatch.setattr(agent, "mem_mb", lambda *a: 400)
    assert w.ask() == "busy" and not started
    monkeypatch.setattr(agent, "mem_mb", lambda *a: 2000)
    assert w.ask() == "starting"
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon:
            t.join(5)
    assert started == [1]


# ---- no document without a way back

COUNTS = "Envelope 3\nUser 2\n"


def _data(agent, monkeypatch, restored=COUNTS, outside=True):
    sent = {}
    monkeypatch.setattr(agent, "with_db", lambda fn: fn())
    monkeypatch.setattr(agent, "alert", lambda t: sent.setdefault("alert", t))
    monkeypatch.setattr(agent, "psql", lambda sql, ct="sign-db": (0, COUNTS, ""))
    monkeypatch.setattr(agent, "prove", lambda dump, image: (restored, ""))

    def sh(cmd, timeout=0, data=None, stdout=None):
        if "pg_dump" in cmd:
            stdout.write(b"DUMP")
        elif cmd[0] == "openssl":
            shutil.copyfile(cmd[cmd.index("-in") + 1], cmd[cmd.index("-out") + 1])
        return 0, "postgres:16\n", ""
    monkeypatch.setattr(agent, "sh", sh)

    def spaces(method, name, body=b""):
        if not outside:
            raise OSError("no way out")
        sent[name] = body
    monkeypatch.setattr(agent, "spaces", spaces)
    agent.write(".env", "A=1\n")
    agent.write("cert.p12", b"cert")
    return sent


def test_a_backup_counts_only_when_it_was_restored_and_is_outside(agent, monkeypatch):
    sent = _data(agent, monkeypatch)
    assert agent.backup() == 0 and "alert" not in sent
    assert {n.split("-")[0] for n in sent} == {"day", "month", "latest.enc"} and agent.state()["rows"] == 5


@pytest.mark.parametrize("broken", [{"restored": "Envelope 2\nUser 2\n"}, {"restored": None}, {"outside": False}])
def test_a_backup_that_proves_nothing_fails_and_tells_us(agent, monkeypatch, broken):
    sent = _data(agent, monkeypatch, **broken)
    assert agent.backup() == 1 and "alert" in sent and "backup" not in agent.state()


def test_off_needs_the_backup_first(agent, monkeypatch):
    did = []
    monkeypatch.setattr(agent, "sh", lambda *a, **k: (0, "", ""))
    monkeypatch.setattr(agent, "with_db", lambda fn: fn())
    monkeypatch.setattr(agent, "waiting", lambda: 2)
    monkeypatch.setattr(agent, "dc", lambda *a, **k: did.append(a) or (0, "", ""))
    monkeypatch.setattr(agent, "backup", lambda: 1)
    assert agent.off() == 1 and not did
    monkeypatch.setattr(agent, "backup", lambda: 0)
    assert agent.off() == 0 and did == [("stop",)], "stop, never down: the volumes stay"


def test_the_upload_signature_is_amazons_own(agent):
    """The value botocore 1.4x computes for the same request, 28 Dec 2026."""
    now = datetime.datetime(2026, 12, 28, 17, 0, 0, tzinfo=datetime.timezone.utc)
    h = agent.sigv4("PUT", "https://fra1.digitaloceanspaces.com/bucket/sign/day-mon.enc", b"hello", {"SPACES_KEY": "AK", "SPACES_SECRET": "SK"}, now)
    assert h["Authorization"].endswith("Signature=dd8de6a36cae5bbb46172f1a8360ee3d9728bb2a7019d1e02ba9ec101bc30df2")


# ---- mail

@pytest.mark.skipif(not shutil.which("node"), reason="no node here")
def test_a_message_reaches_gmail_byte_for_byte():
    import smtplib
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    got, status = [], [200]

    class Google(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/token":
                code, out = 200, b'{"access_token":"T"}'
            else:
                got.append((self.headers["Authorization"], body))
                code, out = status[0], b"{}"
            self.send_response(code)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass
    g = HTTPServer(("127.0.0.1", 0), Google)
    threading.Thread(target=g.serve_forever, daemon=True).start()
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = "http://127.0.0.1:%d" % g.server_port
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(PORT_SMTP=str(port), TOKEN_URL=base + "/token", SEND_URL=base + "/send", GMAIL_SENDER="sender@example.invalid",
               GMAIL_SA_B64=base64.b64encode(json.dumps({"client_email": "sa@example.invalid", "private_key": pem}).encode()).decode())
    p = subprocess.Popen(["node", os.path.join(SIGN, "mail.js")], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        assert b"ready" in p.stdout.readline()
        msg = b"To: Ann <ann@example.invalid>\r\nSubject: x\r\n\r\n.a line with a dot\r\n\xff\xfe\x00 bytes\r\n..two\r\n"
        with smtplib.SMTP("127.0.0.1", port, timeout=20) as c:
            c.sendmail("sender@example.invalid", ["ann@example.invalid"], msg)
            c.sendmail("sender@example.invalid", ["ann@example.invalid", "hidden@example.invalid"], msg)
            status[0] = 500                                       # Documenso must hear about it, then it tries again
            with pytest.raises(smtplib.SMTPDataError):
                c.sendmail("sender@example.invalid", ["ann@example.invalid"], msg)
        assert got[0] == ("Bearer T", msg)
        assert got[1][1] == b"Bcc: hidden@example.invalid\r\n" + msg
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
        g.shutdown()
        g.server_close()


# ---- the operator's side

def _go(monkeypatch, verb="on", rc=0, **kw):
    import teamlock
    did = []
    monkeypatch.setattr(teamlock, "wait_acquire", lambda **k: (did.append("lock " + k["lock"]) or True, {}))
    monkeypatch.setattr(teamlock, "release", lambda **k: did.append("unlock " + k["lock"]) or {})

    def call(cmd, data, line, limit):
        did.append(cmd[-2] + " " + cmd[-1].split("/")[-1])
        if data == run.LEND.encode():
            line("LENT " + json.dumps({k: v for k, v in LENT.items() if k != "spaces"}))
            line("SPACES " + base64.b64encode(b"SPACES_KEY=k\nSPACES_SECRET=s\nSPACES_BUCKET=b").decode())
        return rc if "agent.py" in cmd[-1] else 0
    a = dict(ssh_cmd=["ssh"], call=call, known=lambda: True, dns=lambda ip: did.append("dns") or True, probe=lambda ip: "", opened=lambda i, p: True)
    a.update(kw)
    return run.go(verb, **a), did, teamlock


def test_the_whole_way_takes_the_twins_lock_after_his_dns_record(monkeypatch, capsys):
    rc, did, t = _go(monkeypatch)
    lock = t.TWIN_LOCK
    assert rc == 0 and [d for d in did if "bash" not in d] == ["dns", "lock " + lock, "root@165.245.244.174 agent.py install",
                                                                "root@165.245.244.174 agent.py open", "unlock " + lock]
    out = capsys.readouterr().out
    assert not any(LENT[k] in out for k in ("client_secret", "backup_key")), "a secret on the console"


def test_every_way_it_can_fail_is_a_failure(monkeypatch):
    rc, did, t = _go(monkeypatch, rc=1)
    assert rc == 1 and did[-1] == "unlock " + t.TWIN_LOCK
    assert _go(monkeypatch, opened=lambda i, p: p != 443)[0] == 1
    assert _go(monkeypatch, probe=lambda ip: "no")[0] == 1
    assert _go(monkeypatch, dns=lambda ip: False)[:2] == (1, [])
    assert _go(monkeypatch, known=lambda: False)[:2] == (3, []), "production must learn the sign-in first"
    assert _go(monkeypatch, verb="restore", ask=lambda q: "yes")[:2] == (1, [])


def test_the_dns_wait_ends_by_itself():
    seen = iter([[], None, [], ["165.245.244.174"]])
    said, opened = [], []
    assert run.wait_dns("165.245.244.174", look=lambda: next(seen), opener=opened.append, sleep=lambda s: None, say=said.append)
    assert opened == [run.DNS_PAGE] and any("Name sign" in s for s in said)
    assert not run.wait_dns("165.245.244.174", look=lambda: ["1.2.3.4"], opener=lambda u: None, sleep=lambda s: None, minutes=1, say=said.append)


def test_ship_knows_it():
    with open(os.path.join(ROOT, "ship.py"), encoding="utf-8") as fh:
        src = fh.read()
    assert '"--sign"' in src and "do_sign(a.sign)" in src
    assert tuple(json.loads(re.search(r'"--sign".*?choices=(\[.*?\])', src, re.S).group(1))) == run.VERBS


def test_no_old_encryption_anywhere_we_open_a_connection_ourselves():
    """CodeQL, 28 Dec 2026. The default context leaves the lowest version to the machine it runs on."""
    for p in (("deploy", "sign", "run.py"), ("deploy", "estate", "agent.py")):
        with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
            src = fh.read()
        assert "create_default_context().wrap_socket" not in src and "minimum_version = ssl.TLSVersion.TLSv1_2" in src, p

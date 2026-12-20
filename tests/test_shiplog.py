"""The ship log: every `python ship.py` keeps its whole console output and sends it.

Operator, 20 Dec 2026: after each ship he scrolled cmd and pasted ~3,000 lines into a chat. These
tests prove the four things that make that unnecessary, and the one that makes it safe:
  1. a child's output (including ITS subprocesses) reaches the console AND the file, byte for byte
  2. the exit code is the child's, so ship.py's verdict is unchanged
  3. the same bytes reach the delivery command on stdin, over ONE invocation
  4. the summary flags [X] / [!] / NO-GO and not the thousand PASS lines
  5. release-logs/ is gitignored: ship.py runs `git add -A` while the log is being written and the
     repo is public
"""
import ast
import io
import os
import shutil
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))

import shiplog  # noqa: E402
from app import ship_log  # noqa: E402


# ------------------------------------------------------------------ when it runs

@pytest.mark.parametrize("env,want", [
    ({}, True),
    ({"SHIP_LOG_CHILD": "1"}, False),          # the child must not tee itself again
    ({"SHIP_LOG": "0"}, False),
    ({"SHIP_GATES_OFFLINE": "1"}, False),       # the CI gate container
    ({"GITHUB_ACTIONS": "true"}, False),
    ({"CI": "true"}, False),
])
def test_it_runs_on_the_operators_pc_and_never_in_ci(env, want):
    assert shiplog.enabled(env) is want


def test_ship_main_guard_tees_before_main_with_ships_own_ssh():
    """Wiring, not just behaviour (class 9): the guard calls tee() with ship.SSH (one home for the
    identity) and only falls through to main() when tee is off."""
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    guard = [n for n in tree.body if isinstance(n, ast.If) and "__main__" in ast.dump(n.test)][-1]
    calls = [ast.unparse(n) for n in ast.walk(guard) if isinstance(n, ast.Call)]
    tee = [c for c in calls if c.startswith("shiplog.tee(")]
    assert tee, "ship.py's __main__ guard does not call shiplog.tee"
    assert "SSH" in tee[0], "tee must be handed ship.SSH, not a second ssh command"
    assert any(c == "shiplog.enabled()" for c in calls)
    body = [ast.unparse(s) for s in guard.body]
    assert body[-1] == "main()", "main() must still run when the log is off (CI, the child)"


def test_release_logs_are_gitignored():
    gi = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read().splitlines()
    assert "release-logs/" in [ln.strip() for ln in gi]
    if shutil.which("git") and os.path.isdir(os.path.join(ROOT, ".git")):
        r = subprocess.run(["git", "check-ignore", "-q", "release-logs/2026-12-20_100832_abc_OK.log"],
                           cwd=ROOT, capture_output=True)
        assert r.returncode == 0, "git would commit a ship log into the public repo"


# ------------------------------------------------------------------ scrubbing

def test_secret_shapes_are_redacted_and_ordinary_text_is_not():
    tg = "123456789" + ":AA" + "x" * 33
    do = "dop_v1_" + "a" * 64
    gh = "ghp_" + "Q" * 36
    pem = ("-----BEGIN OPENSSH " + "PRIVATE KEY-----\nabc\n-----END OPENSSH " + "PRIVATE KEY-----")
    raw = ("ok line\n%s\n%s\n%s\n%s\n  KEY fingerprint b4bb02748df6, 71 chars\n\x1b[32mgreen\x1b[0m\n"
           % (tg, do, gh, pem)).encode()
    out = shiplog.scrub(raw)
    for secret in (tg, do, gh, "abc\n-----END"):
        assert secret.encode() not in out, secret[:12]
    assert b"ok line" in out and b"fingerprint b4bb02748df6" in out
    assert b"\x1b[" not in out and b"green" in out


# ------------------------------------------------------------------ the tee, end to end

def _w(path, text):
    with open(path, "wb") as fh:               # binary: class 21
        fh.write(textwrap.dedent(text).encode("utf-8"))


def test_tee_keeps_every_byte_returns_the_childs_rc_and_delivers_the_same_file(tmp_path, monkeypatch):
    child = tmp_path / "fake_ship.py"
    _w(child, """
        import os, subprocess, sys
        assert os.environ["SHIP_LOG_CHILD"] == "1"
        print("  1/5  TESTS ok")
        print("  [!] cost ledger: something to read")
        # a GRANDCHILD writing to stderr: the reason the tee is a pipe and not print() capture
        subprocess.run([sys.executable, "-c", "import sys; sys.stderr.write('grandchild stderr \\u2502\\n')"])
        print("  [X] FAILED: something real")
        print("leak " + "dop_v1_" + "b" * 64)
        sys.exit(3)
    """)
    got = tmp_path / "delivered.bin"
    fake_ssh = tmp_path / "fake_ssh.py"
    _w(fake_ssh, """
        import sys
        data = sys.stdin.buffer.read()
        open(sys.argv[1], "wb").write(data)
        print("ship_log: x.log | telegram=True | email=True")
    """)
    logdir = tmp_path / "release-logs"
    monkeypatch.setattr(shiplog, "LOG_DIR", str(logdir))
    monkeypatch.setattr(shiplog, "_commit", lambda: "abc1234")

    # deliver() appends [target, remote]; target is the path the fake writes to.
    rc = shiplog.tee(["--test"], str(child), [sys.executable, str(fake_ssh)], str(got))

    assert rc == 3
    logs = [f for f in os.listdir(logdir) if f.endswith(".log") and f != "latest.log"]
    assert len(logs) == 1 and logs[0].endswith("_abc1234_FAILED.log"), logs
    data = (logdir / logs[0]).read_bytes()
    for needle in (b"1/5  TESTS ok", b"[!] cost ledger", "grandchild stderr \u2502".encode(),
                   b"[X] FAILED: something real", b"# exit 3"):
        assert needle in data, needle
    assert b"dop_v1_bbbb" not in data and b"[do token redacted]" in data, "the tee does not scrub"
    assert (logdir / "latest.log").read_bytes() == data
    assert got.read_bytes() == data, "the delivered bytes are not the saved file"
    assert not [f for f in os.listdir(logdir) if "running" in f or f.endswith(".tmp")]


def test_an_unreachable_droplet_still_leaves_the_file(tmp_path, monkeypatch, capsys):
    child = tmp_path / "c.py"
    _w(child, "print('hello')\n")
    monkeypatch.setattr(shiplog, "LOG_DIR", str(tmp_path / "rl"))
    monkeypatch.setattr(shiplog, "_commit", lambda: "")
    rc = shiplog.tee([], str(child), [sys.executable, "-c", "import sys; sys.exit(255)"], "x")
    assert rc == 0
    files = os.listdir(tmp_path / "rl")
    assert any(f.endswith("_nocommit_OK.log") for f in files)
    assert "NOT mailed/sent" in capsys.readouterr().out


# ------------------------------------------------------------------ the droplet half

SAMPLE = """\
  PASS  'R12'                        refused
  PASS  a 404 is NOT retried (crt.sh 404 == no data, not a hiccup)
1830 passed, 50 skipped, 49 warnings in 98.66s (0:01:38)
  ALL TESTS PASSED
  [!] cost ledger: 352 re-inserted row(s) across 302 group(s)
    [auditor] mistral-3-14B      NO-GO
  STAGING GATE: GO
  [?] UNKNOWN grafana settings unreadable from inside the container (no wget?)
  DONE in 702s — everything is live.
"""


def test_summary_flags_what_needs_reading_and_not_the_passes():
    att = ship_log.attention_lines(SAMPLE)
    assert any("[!] cost ledger" in a for a in att)
    assert any("NO-GO" in a for a in att)
    assert any("[?] UNKNOWN grafana" in a for a in att)
    assert not any("PASS" in a or "STAGING GATE: GO" in a or "passed," in a for a in att), att
    s = ship_log.summary(SAMPLE, 0, 702, "cb18ad8")
    assert s.splitlines()[0].startswith("ship.py OK")
    assert "ended: DONE in 702s" in s


def test_a_clean_log_says_so():
    s = ship_log.summary("  ALL TESTS PASSED\n  DONE in 5s\n", 0, 5, "x")
    assert "Nothing flagged" in s


@pytest.mark.parametrize("rc,want", [(0, "OK"), (1, "FAILED (exit 1)"), (2, "FAILED (exit 2)"),
                                     (130, "INTERRUPTED")])
def test_verdict(rc, want):
    assert ship_log.verdict(rc) == want


def test_a_huge_log_goes_gzipped():
    small = ship_log.attachment("a.log", b"x" * 10)
    big = ship_log.attachment("a.log", b"x" * (ship_log.GZIP_OVER + 1))
    assert small[0] == "a.log" and small[2:] == ("text", "plain")
    assert big[0] == "a.log.gz" and big[2:] == ("application", "gzip")
    import gzip
    assert gzip.decompress(big[1]) == b"x" * (ship_log.GZIP_OVER + 1)


def test_main_sends_the_file_on_both_channels(monkeypatch, capsys):
    from app import notify
    sent = {}
    monkeypatch.setattr(notify, "telegram_document",
                        lambda fn, data, cap: sent.setdefault("tg", (fn, data, cap)) and True)
    monkeypatch.setattr(notify, "email",
                        lambda subj, body, attachments=None: sent.setdefault("mail", (subj, body, attachments)) and True)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(SAMPLE.encode("utf-8"))))
    assert ship_log.main(["--name", "2026-12-20_x_OK.log", "--rc", "0", "--commit", "cb18ad8"]) == 0
    fn, data, cap = sent["tg"]
    assert fn == "2026-12-20_x_OK.log" and data == SAMPLE.encode("utf-8") and len(cap) <= 1024
    subj, body, att = sent["mail"]
    assert "cb18ad8" in subj and "OK" in subj
    assert att == [("2026-12-20_x_OK.log", SAMPLE.encode("utf-8"), "text", "plain")]
    assert "telegram=True | email=True" in capsys.readouterr().out


def test_telegram_document_is_a_real_multipart_upload(monkeypatch):
    from app import notify
    monkeypatch.setattr(notify, "TG_TOKEN", "t")
    monkeypatch.setattr(notify, "_tg_chats", lambda: ["42"])
    seen = {}

    class R:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake(req, timeout=0):
        seen["url"], seen["body"], seen["ct"] = req.full_url, req.data, req.headers.get("Content-type")
        return R()
    monkeypatch.setattr(notify.urllib.request, "urlopen", fake)
    assert notify.telegram_document("a.log", b"LOGBYTES\x00\xff", "cap_with *markdown*") is True
    assert seen["url"].endswith("/sendDocument")
    b = seen["ct"].split("boundary=")[1]
    assert seen["body"].startswith(("--" + b).encode()) and seen["body"].endswith(("--%s--\r\n" % b).encode())
    assert b'filename="a.log"' in seen["body"] and b"LOGBYTES\x00\xff" in seen["body"]
    assert b'name="chat_id"\r\n\r\n42' in seen["body"]
    assert b"parse_mode" not in seen["body"]


def test_email_actually_attaches():
    """notify.email needs Google credentials to run, so assert the property on its source:
    every attachment it is given is added to the message (class 9: the parameter is USED)."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "notify.py"), encoding="utf-8").read()
    fn = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "email"][0]
    assert "attachments" in [a.arg for a in fn.args.args]
    code = ast.unparse(fn)
    assert "msg.add_attachment(" in code and "in attachments or []" in code

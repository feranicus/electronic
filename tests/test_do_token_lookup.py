"""test_do_token_lookup.py — a DEPLOYED credential is not a MISSING credential.

THE RUN THAT ASKED FOR THIS (6 Dec 2026). Chasing $5 auto-reloads, `python cost_report.py` printed:

    SKIPPED - no DO_API_TOKEN.
    Mint a READ-scoped token at https://cloud.digitalocean.com/account/api/tokens
    ...
    This is the one thing no script can do for you: only the account owner can mint it.
    RECONCILIATION: not possible without DO_API_TOKEN.

The operator's reply: *"The token is already in place in all the needed .env files and other places
on the DO you should reuse that from there."* He was right. `_do_token()` searched this process's
environment and three files **on the operator's PC** and nowhere else — so a token that had been
deployed on the droplet for months read as absent, the DigitalOcean half of the report never ran,
and the reconciliation that would have settled where the money was going was never attempted.

Three separate defects in eight lines:

  1. **Class 1** — the check could not see its subject and reported its own blindness as a finding
     about the account ("no DO_API_TOKEN"), then as a to-do for the user.
  2. **Class 26** — it never named where it looked, so "not found" was unfalsifiable.
  3. The remedy it prescribed (mint a token) was the one thing that was already done.

It now searches the droplet too, over the ssh this script already opens, reading the files DERIVED
from `deploy.BOTS_SECRETS` + `deploy.REMOTE` — the same files compose feeds colt-web through
`env_file:` (class 32: not retyped here).

And it answers a second question in the SAME session (class 43), because it turned out to matter
more than the first: whether the RUNNING colt-web carries the token. `spend_watch` lives in that
process, and a container's environment is baked at CREATION, so a token added to `assess-bot/.env`
after the last recreate is on the droplet and invisible to the watchdog — which is why the
unattributed-spend alarm (>$1.00/day) never fired while the balance drained.
"""
import importlib.util
import re
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture()
def cr(monkeypatch):
    """A module with NO local token in reach, on every machine.

    CLASS 19, measured the hard way: this fixture originally left the local-file search alone. In
    a Linux sandbox no `assess-bot/.env` exists, so every test fell through to the remote stub and
    passed. On the operator's Windows box that file DOES exist, the local branch returned first,
    and eight tests failed with the remote stub never called. A fixture that reproduces a
    different condition on each machine is a test of the machine (class 12), so the local
    candidates are emptied here and exercised explicitly by the test that is about them.
    """
    monkeypatch.delenv("DO_API_TOKEN", raising=False)
    spec = importlib.util.spec_from_file_location("cost_report_under_test",
                                                  os.path.join(ROOT, "cost_report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._TOKEN_SOURCE[0] = ""
    mod._CONTAINER_TOKEN[0] = ""
    monkeypatch.setattr(mod, "_local_env_candidates", lambda: [])
    return mod


def _stub_ssh(monkeypatch, out, rc=0, assert_script=None):
    """recover.ssh_script returns a 3-TUPLE (stdout, stderr, rc) — read, not assumed (class 36)."""
    fake = types.ModuleType("recover")

    def ssh_script(script, timeout=240):
        if assert_script:
            assert_script(script)
        return (out, "", rc)
    fake.ssh_script = ssh_script
    monkeypatch.setitem(sys.modules, "recover", fake)


# ------------------------------------------------------------------ the incident

def test_a_token_on_the_droplet_is_found(cr, monkeypatch):
    """THE DEFECT, VERBATIM. This is the state the operator was actually in."""
    _stub_ssh(monkeypatch, "SRC=/opt/colt-stack/assess-bot/.env\nTOK=dop_v1_abc\nCTR=yes\n"
                           "CTRSTART=2026-12-06T01:00:00Z\n")
    tok, src = cr._do_token()
    assert tok == "dop_v1_abc", "the deployed token still reads as missing"
    assert "droplet" in src and "assess-bot/.env" in src, (
        "it found the token but cannot say which home answered (class 26): %s" % src)


def test_the_remote_paths_are_derived_not_retyped(cr):
    """CLASS 32. deploy.BOTS_SECRETS already decides which env files exist on the droplet; a second
    list here is how cassandra-bot/.env went missing from set_secret.py in the first place."""
    paths = cr._remote_env_files()
    assert paths, "the derivation returned nothing and said nothing (class 37)"
    import deploy
    root = deploy.REMOTE.rstrip("/")
    for rel in deploy.BOTS_SECRETS:
        assert "%s/%s" % (root, rel) in paths, "%s is not searched" % rel
    # compose also feeds colt-web the stack-level .env
    assert "%s/.env" % root in paths
    assert all(p.startswith(root + "/") for p in paths)


def test_the_local_environment_still_wins_and_costs_no_ssh(cr, monkeypatch):
    """A token in the shell must not pay for a round trip to the droplet."""
    def explode(script, timeout=240):
        raise AssertionError("went to the droplet despite a local token")
    fake = types.ModuleType("recover")
    fake.ssh_script = explode
    monkeypatch.setitem(sys.modules, "recover", fake)
    monkeypatch.setenv("DO_API_TOKEN", "local-one")
    tok, src = cr._do_token()
    assert tok == "local-one" and "environment" in src


# ------------------------------------------------------------------ never a false "missing"

def test_absent_everywhere_names_every_home_it_read(cr, monkeypatch):
    """The whole point. 'Not found' is only useful if it says where it looked."""
    _stub_ssh(monkeypatch, "CTR=yes\nCTRSTART=x\n")
    tok, why = cr._do_token()
    assert tok == ""
    for p in cr._remote_env_files():
        assert p in why, "the failure does not name %s" % p


def test_an_unreachable_droplet_is_unknown_not_absent(cr, monkeypatch):
    """CLASS 1 AGAIN, one level up: 'I could not look' and 'it is not there' must not render the
    same. Neither may crash the ledger half, which stands on its own."""
    fake = types.ModuleType("recover")

    def boom(script, timeout=240):
        raise OSError("ssh not found")
    fake.ssh_script = boom
    monkeypatch.setitem(sys.modules, "recover", fake)
    tok, why = cr._do_token()
    assert tok == ""
    assert "ssh" in why.lower() and "failed" in why.lower(), why
    assert "not in any of" not in why, "a transport failure is being reported as absence"


def test_a_nonzero_ssh_exit_is_not_read_as_absence(cr, monkeypatch):
    _stub_ssh(monkeypatch, "", rc=255)
    tok, why = cr._do_token()
    assert tok == "" and "255" in why, why


# ------------------------------------------------- why the alarm never fired

def test_a_container_without_the_token_is_called_out(cr, monkeypatch):
    """THE FINDING THAT MATTERED MORE THAN THE TOKEN. spend_watch runs inside colt-web and a
    container's env is baked at creation."""
    _stub_ssh(monkeypatch, "SRC=/opt/colt-stack/.env\nTOK=t\nCTR=no\n"
                           "CTRSTART=2026-10-02T04:31:11.1Z\n")
    cr._do_token()
    msg = cr._CONTAINER_TOKEN[0]
    assert "does NOT carry" in msg, msg
    assert "never been able to fire" in msg, "it does not say the ALARM is the casualty"
    assert "RECREATE" in msg, "it does not name the repair (class 26)"
    assert "2026-10-02" in msg, "it does not say how long the container has been running"


def test_a_container_with_the_token_reports_armed(cr, monkeypatch):
    _stub_ssh(monkeypatch, "SRC=/opt/colt-stack/.env\nTOK=t\nCTR=yes\nCTRSTART=2026-12-06T01:00:00Z\n")
    cr._do_token()
    assert "carries DO_API_TOKEN" in cr._CONTAINER_TOKEN[0]
    assert "never been able to fire" not in cr._CONTAINER_TOKEN[0]


def test_both_questions_ride_one_ssh_session(cr, monkeypatch):
    """CLASS 43. SSH session count is the only lever on Windows; the container question must be a
    section of the existing script, not a second connection."""
    seen = []
    _stub_ssh(monkeypatch, "SRC=/x\nTOK=t\nCTR=yes\nCTRSTART=z\n",
              assert_script=lambda s: seen.append(s))
    cr._do_token()
    assert len(seen) == 1, "took %d ssh sessions" % len(seen)
    assert "DO_API_TOKEN" in seen[0] and "colt-web" in seen[0], (
        "one of the two questions is not in the script")

    # THE SCRIPT MUST BE VALID SHELL, and all three container outcomes must be reachable.
    # A mutation that deleted the `if docker inspect ...; then` guard left its `else`/`fi`
    # orphaned — broken bash that a Python-level stub cannot see, because the stub never runs it.
    # This is the PARSE-is-not-RUN problem (class 48) inside a test: assert the structure the
    # remote shell actually depends on.
    script = seen[0]
    # WORD BOUNDARIES, not substrings. Counting a bare "fi" matches the "fi" inside
    # `.Config.Env`, so the first version of this assertion read 3 ifs against 4 fis and failed on
    # correct code — class 4, in the test written to catch a class-48 bug. Shell keywords are
    # tokens; match them as tokens.
    opens = len(re.findall(r"(?<![\w.])if(?![\w.])", script))
    closes = len(re.findall(r"(?<![\w.])fi(?![\w.])", script))
    assert opens == closes, (
        "unbalanced if/fi (%d vs %d) — a syntax error on the droplet:\n%s"
        % (opens, closes, script))
    for outcome in ("CTR=yes", "CTR=no", "CTR=absent"):
        assert outcome in script, "the script can never report %s" % outcome
    assert ".Config.Env" in script, (
        "it no longer asks the CONTAINER for its environment, which is the whole question — the "
        "file on disk and the env baked into the running process are different things")


# ------------------------------------------------- the value is never printed

def test_the_token_value_never_reaches_the_console(cr, monkeypatch):
    """This repo is PUBLIC and this output gets pasted into chats. The source string and the
    container note are both printed; neither may carry the secret."""
    _stub_ssh(monkeypatch, "SRC=/opt/colt-stack/.env\nTOK=dop_v1_SUPERSECRET\nCTR=no\nCTRSTART=z\n")
    tok, src = cr._do_token()
    assert tok == "dop_v1_SUPERSECRET"
    assert "SUPERSECRET" not in src
    assert "SUPERSECRET" not in cr._CONTAINER_TOKEN[0]
    assert "SUPERSECRET" not in (cr._TOKEN_SOURCE[0] or "")


def test_the_skipped_message_no_longer_prescribes_minting_as_the_only_cause(cr):
    """It told the operator to do the one thing he had already done."""
    src = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index('print("  SKIPPED - %s"')
    seg = code[i:i + 700]
    assert "Looked in" in seg, "the skip still does not say where it searched"
    assert "_remote_env_files()" in seg, "the skip does not name the droplet homes it read"
    assert "only the account owner can mint it" not in seg, (
        "it still asserts the token cannot exist yet")


# ================================================== what the 6 Dec ship broke, pinned

def test_a_local_file_is_still_searched_and_wins(cr, monkeypatch, tmp_path):
    """The branch the fixture above disables must still WORK — emptying it in the fixture must not
    mean nobody tests it (class 3: a check that cannot fail)."""
    f = tmp_path / "golive.secrets.env"
    f.write_text("OTHER=1\nDO_API_TOKEN=dop_v1_fromfile\n", encoding="utf-8")
    monkeypatch.setattr(cr, "_local_env_candidates",
                        lambda: [("golive.secrets.env", str(f))])

    def explode(script, timeout=240):
        raise AssertionError("went to the droplet despite a local file holding the token")
    fake = types.ModuleType("recover")
    fake.ssh_script = explode
    monkeypatch.setitem(sys.modules, "recover", fake)
    tok, src = cr._do_token()
    assert tok == "dop_v1_fromfile"
    assert "golive.secrets.env" in src


def test_allow_remote_false_never_opens_an_ssh(cr, monkeypatch):
    """SHIP.PY DEPENDS ON THIS. `do_tests()` runs in CI with --network none and is asserted by AST
    to make zero ssh calls; the droplet fallback added on 6 Dec would have put one inside the gate
    phase. The flag is the guard, so it gets a test rather than a comment."""
    def explode(script, timeout=240):
        raise AssertionError("the gate phase opened an ssh session")
    fake = types.ModuleType("recover")
    fake.ssh_script = explode
    monkeypatch.setitem(sys.modules, "recover", fake)
    tok, why = cr._do_token(allow_remote=False)
    assert tok == ""
    assert "remote lookup disabled" in why, why


def test_ship_py_unpacks_the_tuple_and_stays_offline(cr):
    """THE DEFECT THAT CORRUPTED A REAL FILE (class 36 + class 35).

    `_do_token()` became a 2-tuple and ship.py's call site was not updated. A tuple is TRUTHY, so
    it flowed into `set_secret.run()` and the string "('', 'not in any of ...')" was written into
    assess-bot/.env as the operator's DO_API_TOKEN — the file deploy.py ships to the droplet. I
    derived the call sites from one file instead of the repo.
    """
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    assert "_cr._do_token()" not in code, (
        "ship.py takes the return value whole again — that is the tuple that got written to .env")
    i = code.index("_cr._do_token(")
    call = code[i:i + 120]
    assert "allow_remote=False" in call, (
        "the gate phase can reach the droplet: do_tests() must make ZERO ssh calls")
    assert "_tok, " in code[max(0, i - 40):i + 10], "the 2-tuple is not unpacked"


def test_set_secret_refuses_a_value_that_is_not_a_credential_shape():
    """DEFENCE IN DEPTH. The caller bug is fixed; this is what stops the NEXT one from reaching
    disk. 'A credential nobody can read back must be proven before it is written.'"""
    import importlib.util as _iu
    spec = _iu.spec_from_file_location("set_secret_under_test",
                                       os.path.join(ROOT, "set_secret.py"))
    ss = _iu.module_from_spec(spec)
    spec.loader.exec_module(ss)

    # The exact value that was written on 6 Dec.
    bad = "('', 'not in any of /opt/colt-stack/assess-bot/.env on the droplet')"
    ok, why = ss.credential_shape(bad)
    assert ok is False and "repr" in why, why
    write, lines = ss.prove("DO_API_TOKEN", bad)
    assert write is False, "the tuple repr would still be written to assess-bot/.env"
    assert any("BUG IN THE CALLER" in l for l in lines), (
        "it blames the credential instead of the caller: %s" % lines)

    # ...and a real token must sail through untouched, or this guard costs more than it saves.
    for good in ("dop_v1_" + "a" * 64, "shodan_" + "Z" * 24, "ghp_" + "x" * 36):
        assert ss.credential_shape(good)[0] is True, good
        assert ss.prove("DO_API_TOKEN", good)[0] is True


@pytest.mark.parametrize("bad,label", [
    (("", "why"), "a tuple"), (None, "None"), (123, "an int"),
    ("has space", "a line"), ("", "empty"),
    ("x,y", "a comma"), ("it's", "a quote"),
])
def test_every_non_credential_shape_is_refused(bad, label):
    import importlib.util as _iu
    spec = _iu.spec_from_file_location("set_secret_shape", os.path.join(ROOT, "set_secret.py"))
    ss = _iu.module_from_spec(spec)
    spec.loader.exec_module(ss)
    assert ss.credential_shape(bad)[0] is False, "%s was accepted as a credential" % label

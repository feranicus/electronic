"""Admin -> CRM: warpdrive's roster (who is an administrator, who is locked out of crm.herkos.net)
and the snapshot of what they do there (18 Dec 2026). The same doctrine as Admin -> Kaneo
(test_taskboard.py), plus the CRM's own rule: @s4biz.io only, so the roster can never ADD an
outsider.

Pinned: the domain rule, the committed admin floor, a lock-out reaching the gate, the admin routes
being admin-only, and the droplet sync being wired end to end (class 9) without ever applying an
empty roster or deleting a warpdrive user.
"""
import ast
import importlib.util
import json
import os
import sys
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)

from app import crmboard as CB   # noqa: E402
from app import crmgate as G     # noqa: E402


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.setattr(CB, "DIR", str(tmp_path))
    monkeypatch.setattr(CB, "ROSTER", str(tmp_path / "roster.json"))
    monkeypatch.setattr(CB, "SNAPSHOT", str(tmp_path / "snapshot.json"))
    monkeypatch.setattr(CB, "_floor", lambda: {"boss@s4biz.io"})
    return tmp_path


def _row(email):
    return [r for r in CB.load_roster() if r["email"] == email][0]


# ---------------------------------------------------------------- roster
def test_the_seed_is_domain_only_and_the_floor_is_admin(board):
    emails = [r["email"] for r in CB.load_roster()]
    assert emails and all(e.endswith("@s4biz.io") for e in emails)
    assert _row("boss@s4biz.io")["admin"]


def test_the_roster_refuses_anyone_outside_s4biz(board):
    for bad in ("ud@partner.example", "someone@s4biz.io.evil.example", "not-an-address"):
        with pytest.raises(ValueError):
            CB.upsert(bad)
    with pytest.raises(KeyError):
        CB.set_disabled("ud@partner.example", True)
    # A hand-edited file cannot smuggle one in either.
    CB._save([{"email": "ud@partner.example", "admin": True}])
    assert "ud@partner.example" not in [r["email"] for r in CB.load_roster()]


def test_the_floor_cannot_be_demoted_or_locked_out(board):
    CB._save([{"email": "boss@s4biz.io", "admin": False, "disabled": True}])
    assert _row("boss@s4biz.io")["admin"] and not _row("boss@s4biz.io")["disabled"]
    with pytest.raises(ValueError):
        CB.set_disabled("boss@s4biz.io", True)


def test_add_promote_lock_round_trip(board):
    CB.upsert("New.Person@S4biz.io", name="New", by="boss@s4biz.io")
    assert not _row("new.person@s4biz.io")["admin"]
    CB.upsert("new.person@s4biz.io", admin=True)
    assert _row("new.person@s4biz.io")["admin"]
    CB.set_disabled("new.person@s4biz.io", True)
    assert CB.is_disabled("new.person@s4biz.io")
    # Locking someone who signed in through the domain rule (no roster line) still works.
    CB.set_disabled("walkin@s4biz.io", True)
    assert CB.is_disabled("walkin@s4biz.io")


# ---------------------------------------------------------------- the gate obeys it
def _gate(monkeypatch):
    monkeypatch.setitem(sys.modules, "colt_auth", types.SimpleNamespace(
        email_allowed=lambda e: True, ADMIN_EMAILS={"boss@s4biz.io"}))


def test_a_lock_out_reaches_the_gate(board, monkeypatch):
    _gate(monkeypatch)
    CB.upsert("anna@s4biz.io")
    assert G.allowed("anna@s4biz.io")
    CB.set_disabled("anna@s4biz.io", True)
    assert not G.allowed("anna@s4biz.io"), "locking in Admin -> CRM did not lock them out"
    CB.set_disabled("anna@s4biz.io", False)
    assert G.allowed("anna@s4biz.io")


def test_a_broken_roster_closes_the_gate(board, monkeypatch):
    _gate(monkeypatch)
    (board / "roster.json").write_bytes(b"{torn")
    assert not G.allowed("anna@s4biz.io")


# ---------------------------------------------------------------- the snapshot
def test_view_merges_roster_and_warpdrive_and_never_hides_a_domain_user(board):
    CB.upsert("anna@s4biz.io")
    CB.upsert("ben@s4biz.io")
    CB.write_snapshot(json.dumps({"generated_ts": int(time.time()), "users": [
        {"email": "Anna@s4biz.io", "name": "Anna", "is_admin": False, "open_deals": 2},
        {"email": "walkin@s4biz.io", "name": "Walk In", "is_admin": False}],
        "activity": [{"ts": 1, "email": "anna@s4biz.io", "entity_type": "deal"}],
        "totals": {"deals_open": 2}}).encode())
    v = CB.view()
    state = {p["email"]: p["state"] for p in v["people"]}
    assert state["anna@s4biz.io"] == "active"
    assert state["ben@s4biz.io"] == "invited"
    assert state["walkin@s4biz.io"] == "domain", "a CRM user with no roster line vanished"
    assert v["totals"] == {"deals_open": 2} and v["activity"] and v["warning"] == ""


def test_a_missing_or_stale_snapshot_is_said(board):
    assert "no snapshot yet" in CB.view()["warning"]
    CB.write_snapshot(json.dumps({"users": []}).encode())
    doc = json.loads((board / "snapshot.json").read_bytes())
    doc["received_ts"] = int(time.time()) - CB.SNAPSHOT_STALE_S - 60
    (board / "snapshot.json").write_bytes(json.dumps(doc).encode())
    assert "crm-sync.timer" in CB.view()["warning"]
    with pytest.raises(ValueError):
        CB.write_snapshot(b'{"something": "else"}')


# ---------------------------------------------------------------- routes
def test_every_crm_admin_route_requires_an_administrator():
    with open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), "rb") as fh:
        tree = ast.parse(fh.read().decode("utf-8"))
    found = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for d in fn.decorator_list:
            if (isinstance(d, ast.Call) and d.args and isinstance(d.args[0], ast.Constant)
                    and str(d.args[0].value).startswith("/api/admin/crm")):
                calls = [c for c in ast.walk(fn) if isinstance(c, ast.Call)
                         and isinstance(c.func, ast.Name) and c.func.id == "_require_admin"]
                found[(d.func.attr, d.args[0].value)] = bool(calls)
    assert set(found) == {("get", "/api/admin/crm"), ("post", "/api/admin/crm"),
                          ("post", "/api/admin/crm/disable")}, found
    assert all(found.values()), "a CRM admin route does not call _require_admin: %s" % found


# ---------------------------------------------------------------- the droplet sync
_spec = importlib.util.spec_from_file_location(
    "crm_agent_cb", os.path.join(ROOT, "deploy", "crm", "agent.py"))
agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent)


def _fake(calls, roster_out):
    def fake_sh(cmd, timeout=120, stdin=None, env=None):
        calls.append((cmd, stdin))
        if "inspect" in cmd:
            return 0, "true", ""
        if cmd[:4] == ["docker", "exec", agent.COLT, "python3"]:
            return 0, roster_out, ""
        if "psql" in cmd:
            return 0, '{"users": []}', ""
        return 0, "0", ""
    return fake_sh


def test_sync_never_applies_an_empty_roster_but_still_reports(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "sh", _fake(calls, "[]"))
    assert agent.cmd_sync() == 1
    assert not [c for c, _ in calls if any(a.startswith("roster=") for a in c)], \
        "an empty roster was applied - it would demote every administrator"
    assert [s for c, s in calls if c[:4] == ["docker", "exec", "-i", agent.COLT]], \
        "the snapshot was not delivered"


def test_sync_applies_then_delivers(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "sh", _fake(
        calls, json.dumps([{"email": "boss@s4biz.io", "admin": True, "disabled": False}])))
    assert agent.cmd_sync() == 0
    roster_arg = [a for c, _ in calls for a in c if a.startswith("roster=")]
    assert roster_arg and json.loads(roster_arg[0][7:])[0]["admin"] is True
    delivered = [s for c, s in calls if c[:4] == ["docker", "exec", "-i", agent.COLT]]
    assert delivered == [b'{"users": []}']


def test_the_apply_sql_locks_out_and_never_deletes_a_user():
    sql = agent.SQL_APPLY.lower()
    assert "revoked_at" in sql, "a lock-out must end the person's open CRM sessions"
    assert "is_active" in sql and "permission_sets" in sql
    assert "delete from users" not in sql
    assert "drop table" not in sql and "truncate" not in sql   # the temp table drops itself on commit


def test_ship_installs_the_sync_and_its_timer():
    with open(os.path.join(ROOT, "crm.py"), "rb") as fh:
        src = fh.read().decode("utf-8")
    assert "agent.py sync" in src and "crm-sync.timer" in src
    assert "OnUnitActiveSec=5min" in src


# ---------------------------------------------------------------- Gmail (19 Dec 2026)
GOOD = "1234567890-abc.apps.googleusercontent.com:GOCSPX-secretvalue"


def test_the_google_client_parses_only_in_the_shape_google_issues():
    assert agent.parse_google(GOOD) == ("1234567890-abc.apps.googleusercontent.com",
                                        "GOCSPX-secretvalue")
    for bad in ("", "GOCSPX-only", "someid:secret", GOOD.replace(":", " "),
                "x.apps.googleusercontent.com:", "x.apps.googleusercontent.com:a b"):
        assert agent.parse_google(bad) is None, bad


def test_gmail_turns_on_as_a_set_and_never_opens_google_sign_in():
    env, changed = agent.converge({}, "s" * 64, "172.19.0.2", "v2.31.1", "boss@s4biz.io",
                                  agent.parse_google(GOOD))
    assert env["GOOGLE_OAUTH_CLIENT_ID"].endswith(".apps.googleusercontent.com")
    assert env["GOOGLE_OAUTH_CLIENT_SECRET"] == "GOCSPX-secretvalue"
    assert env["GOOGLE_WORKSPACE_DOMAIN"] == "s4biz.io"
    assert env["GOOGLE_SIGNIN_ENABLED"] == "false", \
        "a Google client id would switch Google sign-in ON by default - a door around the code"
    # A run where colt-web cannot answer KEEPS the client rather than turning Gmail off.
    again, _ = agent.converge(env, None, None, None, None, None)
    assert again["GOOGLE_OAUTH_CLIENT_ID"] == env["GOOGLE_OAUTH_CLIENT_ID"]
    # Without a client none of the three is written (warpdrive validates them as a set).
    off, _ = agent.converge({}, "s" * 64, "ip", "t", "boss@s4biz.io", None)
    assert not any(k in off for k in ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET",
                                      "GOOGLE_WORKSPACE_DOMAIN"))
    assert "OFF" in agent.gmail_line(off, None) and "ON" in agent.gmail_line(env, ("x", "y"))
    assert "GOCSPX" not in agent.gmail_line(env, ("x", "y")), "the secret reached a log line"


def test_install_reads_the_client_and_says_whether_gmail_is_on():
    src = open(os.path.join(ROOT, "deploy", "crm", "agent.py"), "rb").read().decode("utf-8")
    body = src[src.index("def cmd_install"):]
    body = body[:body.index("\ndef ", 10)]
    assert "colt_google()" in body and "gmail_line(" in body
    assert body.index("colt_google()") < body.index("converge(")


def test_the_snapshot_reports_mailboxes_and_mail_on_deals():
    sql = agent.SQL_SNAPSHOT
    for needle in ("email_accounts", "AS mailbox", "mailbox_sync_ts", "'threads_on_deals'",
                   "'mailboxes'"):
        assert needle in sql, needle


def test_set_secret_proves_the_shape_and_hands_the_value_to_the_crm_in_one_command():
    sys.modules.pop("set_secret", None)
    import set_secret as S
    ok, lines = S.prove("CRM_GOOGLE_OAUTH", GOOD)
    assert ok and not any("GOCSPX" in ln for ln in lines)
    ok, lines = S.prove("CRM_GOOGLE_OAUTH", "only-a-secret")
    assert not ok
    assert "agent.py install" in S.AFTER_WRITE["CRM_GOOGLE_OAUTH"]


# ---------------------------------------------------------------- mail sync watch (26 Dec 2026)
def _mail_doc(ts, state="connected"):
    return {"users": [{"email": "Ann@s4biz.io", "is_active": True, "mailbox": state,
                       "mailbox_sync_ts": ts}]}


def test_a_stopped_mail_sync_is_told_once_and_so_is_the_recovery(board):
    sent, now = [], 1_800_000_000

    def go(ts, state="connected", at=now):
        CB.watch_mail(_mail_doc(ts, state), send=lambda s, b: sent.append((s, b)), now=at)
    go(now - 60)
    assert sent == []
    go(now - 3 * 3600)
    go(now - 3 * 3600, "error", now + 300)
    assert len(sent) == 1 and "stopped" in sent[0][0] and "ann@s4biz.io" in sent[0][1]
    go(now + 500, at=now + 600)
    go(now + 800, at=now + 900)
    assert len(sent) == 2 and "working again" in sent[1][0]


def test_a_disconnected_mailbox_is_a_choice_not_an_alarm(board):
    sent = []
    for state in (None, "disconnected"):
        CB.watch_mail(_mail_doc(0, state), send=lambda *a: sent.append(a), now=1_800_000_000)
    assert sent == []


def test_a_failing_alert_never_costs_the_snapshot(board, monkeypatch):
    def boom(doc):
        raise OSError("no network")
    monkeypatch.setattr(CB, "watch_mail", boom)
    assert CB.write_snapshot(json.dumps(_mail_doc(1)).encode()) == 1
    assert os.path.exists(CB.SNAPSHOT)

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

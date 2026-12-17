"""Admin -> Kaneo: the board's roster (who may use tasks.herkos.net, who administers it) and the
snapshot of what they do there (17 Dec 2026).

Pinned: the seed and the committed admin floor, the gate obeying the roster on every request,
the admin routes being admin-only and saying why they refuse, and the droplet sync being wired
the whole way (class 9) without ever applying an empty or unreadable roster.
"""
import ast
import importlib.util
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)

from app import taskboard as TB   # noqa: E402
from app import taskgate as G     # noqa: E402


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.setattr(TB, "DIR", str(tmp_path))
    monkeypatch.setattr(TB, "ROSTER", str(tmp_path / "roster.json"))
    monkeypatch.setattr(TB, "SNAPSHOT", str(tmp_path / "snapshot.json"))
    monkeypatch.setattr(TB, "_floor", lambda: {"boss@s4biz.io"})
    return tmp_path


def _emails(rows):
    return [r["email"] for r in rows]


# ---------------------------------------------------------------- roster
def test_the_seed_is_the_team_the_operator_named_and_the_owner_is_admin():
    seed = {r["email"]: r for r in TB.SEED}
    assert set(seed) == {"feranicus@s4biz.io", "assad@s4biz.io", "dima@s4biz.io",
                         "evgeny@s4biz.io", "nick@s4biz.io", "valeryl@s4biz.io"}
    assert [e for e, r in seed.items() if r["admin"]] == ["feranicus@s4biz.io"]


def test_the_committed_admin_floor_is_admin_whatever_the_file_says(board):
    TB._save([{"email": "boss@s4biz.io", "admin": False, "disabled": True}])
    row = [r for r in TB.load_roster() if r["email"] == "boss@s4biz.io"][0]
    assert row["admin"] and not row["disabled"]
    with pytest.raises(ValueError):
        TB.set_disabled("boss@s4biz.io", True)


def test_add_edit_and_disable_round_trip(board):
    TB.upsert("New.Person@S4biz.io", name="New Person", admin=False, by="boss@s4biz.io")
    assert "new.person@s4biz.io" in _emails(TB.load_roster())
    assert TB.roster_state("new.person@s4biz.io") == "member"
    TB.upsert("new.person@s4biz.io", admin=True)
    assert [r for r in TB.load_roster() if r["email"] == "new.person@s4biz.io"][0]["admin"]
    TB.set_disabled("new.person@s4biz.io", True)
    assert TB.roster_state("new.person@s4biz.io") == "disabled"
    with pytest.raises(ValueError):
        TB.upsert("not-an-address")


def test_an_unreadable_roster_raises_rather_than_becoming_the_seed(board):
    (board / "roster.json").write_bytes(b"{torn")
    with pytest.raises(Exception):
        TB.load_roster()


# ---------------------------------------------------------------- the gate obeys it
def _gate(monkeypatch, admitted=lambda e: True):
    import types
    monkeypatch.setitem(sys.modules, "colt_auth", types.SimpleNamespace(
        email_allowed=admitted, ADMIN_EMAILS={"boss@s4biz.io"}))


def test_a_disabled_person_is_refused_even_on_the_domain(board, monkeypatch):
    _gate(monkeypatch)
    TB.upsert("anna@s4biz.io")
    assert G.allowed("anna@s4biz.io")
    TB.set_disabled("anna@s4biz.io", True)
    assert not G.allowed("anna@s4biz.io"), "disabling in Admin -> Kaneo did not lock them out"


def test_the_roster_admits_a_partner_only_if_the_shared_gate_does(board, monkeypatch):
    _gate(monkeypatch, admitted=lambda e: e == "ud@partner.example")
    assert not G.allowed("ud@partner.example"), "off-domain admitted without a roster line"
    TB.upsert("ud@partner.example")
    assert G.allowed("ud@partner.example")
    TB.upsert("someone@elsewhere.example")
    assert not G.allowed("someone@elsewhere.example"), "the roster overrode colt_auth"


def test_a_broken_roster_closes_the_gate(board, monkeypatch):
    _gate(monkeypatch)
    (board / "roster.json").write_bytes(b"{torn")
    assert not G.allowed("anna@s4biz.io")


# ---------------------------------------------------------------- the snapshot
def test_view_merges_roster_and_kaneo_and_never_hides_a_domain_user(board):
    TB.upsert("anna@s4biz.io")
    TB.upsert("ben@s4biz.io")
    TB.write_snapshot(json.dumps({"generated_ts": int(time.time()), "users": [
        {"email": "anna@s4biz.io", "name": "Anna", "role": "user", "open_tasks": 2},
        {"email": "walkin@s4biz.io", "name": "Walk In", "role": "admin"}],
        "activity": [{"ts": 1, "email": "anna@s4biz.io", "type": "created"}]}).encode())
    v = TB.view()
    state = {p["email"]: p["state"] for p in v["people"]}
    assert state["anna@s4biz.io"] == "active"
    assert state["ben@s4biz.io"] == "invited"
    assert state["walkin@s4biz.io"] == "domain", "a Kaneo user with no roster line vanished"
    assert v["activity"] and v["warning"] == ""


def test_a_missing_or_stale_snapshot_is_said_not_rendered_as_an_empty_team(board, monkeypatch):
    assert "no snapshot yet" in TB.view()["warning"]
    TB.write_snapshot(json.dumps({"users": []}).encode())
    doc = json.loads((board / "snapshot.json").read_bytes())
    doc["received_ts"] = int(time.time()) - TB.SNAPSHOT_STALE_S - 60
    (board / "snapshot.json").write_bytes(json.dumps(doc).encode())
    assert "tasks-sync.timer" in TB.view()["warning"]


def test_a_snapshot_that_is_not_one_is_refused(board):
    with pytest.raises(ValueError):
        TB.write_snapshot(b'{"something": "else"}')
    assert not (board / "snapshot.json").exists()


# ---------------------------------------------------------------- routes
def _main_src():
    with open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), "rb") as fh:
        return fh.read().decode("utf-8")


def test_every_tasks_admin_route_requires_an_administrator():
    tree = ast.parse(_main_src())
    found = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for d in fn.decorator_list:
            if (isinstance(d, ast.Call) and d.args and isinstance(d.args[0], ast.Constant)
                    and str(d.args[0].value).startswith("/api/admin/tasks")):
                first = [c for c in ast.walk(fn) if isinstance(c, ast.Call)
                         and isinstance(c.func, ast.Name) and c.func.id == "_require_admin"]
                found[d.args[0].value] = bool(first)
    assert set(found) == {"/api/admin/tasks", "/api/admin/tasks/disable"}, found
    assert all(found.values()), "a tasks admin route does not call _require_admin: %s" % found


# ---------------------------------------------------------------- the droplet sync
_spec = importlib.util.spec_from_file_location(
    "tasks_agent_tb", os.path.join(ROOT, "deploy", "tasks", "agent.py"))
agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent)


def test_sync_never_applies_an_unreadable_or_empty_roster(monkeypatch):
    calls = []

    def fake_sh(cmd, timeout=120, stdin=None, env=None):
        calls.append(cmd)
        if "inspect" in cmd:
            return 0, "true", ""
        if cmd[:3] == ["docker", "exec", agent.COLT] and "-c" in cmd:
            return 0, "[]", ""                               # an EMPTY roster
        if "psql" in cmd:
            return 0, '{"users": []}', ""
        return 0, "0", ""

    monkeypatch.setattr(agent, "sh", fake_sh)
    assert agent.cmd_sync() == 1
    applied = [c for c in calls if "psql" in c and any("roster=" in a for a in c)]
    assert not applied, "an empty roster was applied - it would demote every administrator"
    assert any("-i" in c and agent.COLT in c for c in calls), "the snapshot was still not delivered"


def test_sync_applies_then_delivers(monkeypatch):
    calls = []

    def fake_sh(cmd, timeout=120, stdin=None, env=None):
        calls.append((cmd, stdin))
        if "inspect" in cmd:
            return 0, "true", ""
        if cmd[:4] == ["docker", "exec", agent.COLT, "python3"]:
            return 0, json.dumps([{"email": "boss@s4biz.io", "admin": True}]), ""
        if "psql" in cmd:
            return 0, '{"users": []}', ""
        return 0, "0", ""

    monkeypatch.setattr(agent, "sh", fake_sh)
    assert agent.cmd_sync() == 0
    roster_arg = [a for c, _ in calls for a in c if a.startswith("roster=")]
    assert roster_arg and json.loads(roster_arg[0][7:])[0]["admin"] is True
    delivered = [s for c, s in calls if c[:4] == ["docker", "exec", "-i", agent.COLT]]
    assert delivered and delivered[0] == b'{"users": []}'


def test_the_sql_is_kaneos_schema_and_keeps_the_owner():
    apply_sql, snap = agent.SQL_APPLY, agent.SQL_SNAPSHOT
    assert ":'roster'" in apply_sql, "the roster must reach psql as a QUOTED variable"
    assert "ON_ERROR_STOP" in apply_sql and "BEGIN;" in apply_sql and "COMMIT;" in apply_sql
    assert "NOT EXISTS" in apply_sql, "membership insert is not idempotent"
    assert "DELETE FROM session" in apply_sql, "disabling does not end live sessions"
    assert "DELETE FROM \"user\"" not in apply_sql, "the sync must never delete a Kaneo account"
    assert "UPDATE workspace_member" not in apply_sql, "the sync must never demote an owner"
    for col in ("assignee_id", "is_anonymous", "expires_at", "archived_at"):
        assert col in snap or col in apply_sql, col


def test_tasks_py_ships_the_sync_and_its_timer():
    import tasks
    script = tasks.build_script()
    assert "/etc/systemd/system/tasks-sync.timer" in script
    assert "agent.py sync" in script and "sync=$RC_SYNC" in script
    assert "OnUnitActiveSec=5min" in tasks.SYNC_TIMER
    code, lines = tasks.verdict({"install": 0, "route": 0, "backup": 0, "restore": 0, "sync": 1},
                                ((302, "/api/gate/login?next=/", ""), (401, "", "")), True)
    assert code == tasks.OK and any("sync failed" in ln for ln in lines), (
        "a failed sync must be SAID, and must not fail the board it only reports on")

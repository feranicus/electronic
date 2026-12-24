"""Grafana: the collector, the eight boards, and the proof that every panel sees real data."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import importlib.util  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location("estate_" + name, os.path.join(ROOT, "deploy", "estate", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


agent, boards = _load("agent"), _load("boards")
ALL = boards.build("LOKI")
QUERIES = [(d["title"], t, e, m) for d in ALL for t, e, m in boards.queries(d)]


def test_every_live_site_has_its_own_board_and_no_retired_one_is_named():
    import estate
    apex = {h[4:] if h.startswith("www.") else h for h in estate.LIVE}
    assert apex == set(boards.SITES), "a site went live or was retired: its board follows estate.py"
    text = json.dumps(ALL).lower()
    for old in list(estate.RETIRED) + ["cybergod.ai", "jobhuntwow", "videodead", "klima", "polara"]:
        assert old.lower() not in text, "%s is an old project" % old


def test_every_query_on_site_events_reads_one_site_and_one_writer():
    """The defect of the old boards: "Visits" on two of them counted every site together. And on 23 Dec 2026 the
    events-file copy held 4.2 million re-sent lines, and each visit was written twice, by the app and by the shield."""
    seen = 0
    for board, title, q, _ in QUERIES:
        if board.startswith("8 "):
            continue
        assert 'job="coltbots"' not in q, (board, title)
        if '"(http)"' in q:
            seen += 1
            assert ('|= `"browser": `' in q or '!= `"hvs": `' in q) and "127.0.0.1" in q, (board, title, q)
    assert seen > 30
    for site, s in boards.SITES.items():
        d = next(x for x in ALL if x["uid"] == s["uid"])
        others = [o["container"] for k, o in boards.SITES.items() if k != site]
        assert not any(o in e for _, e, _ in boards.queries(d) for o in others), "%s shows a neighbour's data" % site
        assert any(t == "Log lines received" and must for t, _, must in boards.queries(d)), "a dead log must not look quiet"


def test_the_shipper_never_sends_its_history_as_now():
    """22 Dec 2026, 23:00 UTC: 1,447 MB in one hour."""
    src = open(os.path.join(ROOT, "obs", "alloy-reuse.alloy"), encoding="utf-8").read()
    code = "\n".join(ln.split("//")[0] for ln in src.splitlines())
    assert re.search(r"tail_from_end\s*=\s*true", code) and re.search(r'stage\.timestamp\s*{\s*source\s*=\s*"ts"\s*format\s*=\s*"Unix"', code)


def test_a_measured_value_is_one_series_per_subject():
    """`| json | unwrap x` turns every log line into a series of its own."""
    for board, title, q, _ in QUERIES:
        if "unwrap" in q:
            assert not re.search(r"\| json *\|", q), (board, title, q)
        assert "| json |" not in q or q.startswith("{") is False or "unwrap" not in q


def test_no_panel_makes_a_series_of_what_a_visitor_typed():
    """24 Dec 2026: over 500 invented addresses in one day, Loki refused the query and the aftercare went red."""
    typed = {"path", "browser", "ua", "ref", "email"}
    for board, title, q, _ in QUERIES:
        by = {x.strip() for g in re.findall(r"by \(([^)]*)\)", q) for x in g.split(",")}
        if 'job="estate"' not in q:
            assert not by & typed, (board, title)
        assert not by & {"ip"} or q.startswith("count(sum by (ip)"), (board, title, "addresses are counted, never listed")
        assert "${" not in q, (board, title, "Grafana reads it as a variable")
    asked = [q for _, t, q, _ in QUERIES if t.startswith("Pages not found (404)")]
    assert len(asked) == 3 and all(q.count("else if") == 5 and "{{ else }}other addresses{{ end }}" in q for q in asked)
    visited = [q for _, t, q, _ in QUERIES if t.startswith("Most visited")]
    assert len(visited) == 3 and all(boards.PAGES in q for q in visited)


def test_no_measurement_pretends_to_be_zero():
    for d in ALL:
        for p in d["panels"]:
            if p.get("estate", {}).get("must"):
                assert p["fieldConfig"]["defaults"].get("noValue") != "0", p["title"]


def test_panels_do_not_overlap_and_titles_are_unique():
    assert len({d["uid"] for d in ALL}) == len(ALL) and len({d["title"] for d in ALL}) == len(ALL)
    for d in ALL:
        cells = set()
        for p in d["panels"]:
            g = p["gridPos"]
            assert g["x"] + g["w"] <= 24
            mine = {(x, y) for x in range(g["x"], g["x"] + g["w"]) for y in range(g["y"], g["y"] + g["h"])}
            assert not mine & cells, (d["title"], p["title"])
            cells |= mine
        assert all("estate" not in p for p in boards.for_grafana(d)["panels"])


def test_every_field_a_board_reads_is_one_the_collector_writes():
    src = open(os.path.join(ROOT, "deploy", "estate", "agent.py"), encoding="utf-8").read()
    for board, title, q, _ in QUERIES:
        for f in re.findall(r'job="estate"[^|]*\| json v="(\w+)"', q):
            assert re.search(r'"%s"|\b%s=' % (f, f), src), "%s / %s reads %s, nobody writes it" % (board, title, f)


def _docker(monkeypatch, state, stats=""):
    def sh(args, timeout=60):
        if args[:2] == ["docker", "ps"]:
            return 0, "\n".join(str(i) for i in range(len(state))), ""
        if args[:2] == ["docker", "inspect"]:
            return 0, json.dumps(state), ""
        return 0, stats, ""
    monkeypatch.setattr(agent, "sh", sh)


def _c(name, project, running, policy="unless-stopped", code=0, health=None):
    s = {"Running": running, "Status": "running" if running else "exited", "ExitCode": code, "StartedAt": "2026-12-23T10:00:00.1Z"}
    if health:
        s["Health"] = {"Status": health}
    return {"Name": "/" + name, "State": s, "HostConfig": {"RestartPolicy": {"Name": policy}}, "RestartCount": 2,
            "Config": {"Image": "i:1", "Labels": {"com.docker.compose.project": project}}}


def test_a_dead_database_is_a_down_tile_and_a_finished_job_is_not(monkeypatch, tmp_path):
    """23 Dec 2026: crm-postgres had exited; `docker ps` does not list it, so nothing showed it."""
    monkeypatch.setattr(agent, "CRITFIX_STATE", str(tmp_path / "s.json"))
    (tmp_path / "s.json").write_bytes(b'{"cves": {"crm-app": {"critical": 0, "high": 22}}}')
    _docker(monkeypatch, [_c("crm-postgres", "crm", False, code=1), _c("crm-app", "crm", True, health="unhealthy"),
                          _c("crm-garage", "crm", True), _c("crm-migrate", "crm", False, policy="no"),
                          _c("old-web", "old", False)], "crm-garage|1.50%|20MiB / 256MiB|7.81%")
    rows = {r["name"]: r for r in agent.containers()}
    assert set(rows) == {"crm-postgres", "crm-app", "crm-garage"}, "a finished job and a stopped stack are not outages"
    assert [rows[n]["up"] for n in ("crm-postgres", "crm-app", "crm-garage")] == [0, 0, 1]
    assert rows["crm-garage"]["mem_mb"] == 20.0 and rows["crm-garage"]["cpu_pct"] == 1.5
    assert "mem_mb" not in rows["crm-postgres"], "not measured is left out, never 0"
    assert rows["crm-app"]["cve_high"] == 22 and "cve_high" not in rows["crm-garage"]


def test_one_blind_sensor_says_so_and_does_not_blind_the_others(monkeypatch):
    sent = []
    for f in ("containers", "sites", "backups", "security", "droplets", "disk_use"):
        monkeypatch.setattr(agent, f, lambda *a: [])
    monkeypatch.setattr(agent, "host", lambda: 1 / 0)
    monkeypatch.setattr(agent, "backups", lambda: [{"what": "crm", "age_h": 1}])
    monkeypatch.setattr(agent, "do_token", lambda: "")
    monkeypatch.setattr(agent, "HOURLY", os.path.join(ROOT, "tests", "conftest.py") if os.path.exists(
        os.path.join(ROOT, "tests", "conftest.py")) else __file__)
    monkeypatch.setattr(agent.os.path, "getmtime", lambda p: agent.time.time())
    monkeypatch.setattr(agent, "container_url", lambda s, p: ("loki", "http://l"))
    monkeypatch.setattr(agent, "push", lambda u, rows: sent.extend(rows) or "")
    assert agent.collect() == 0
    assert ("backup", {"what": "crm", "age_h": 1}) in sent
    assert [r["sensor"] for e, r in sent if e == "blind"] == ["host"]


class FakeGrafana:
    name, error, base = "g", "", "http://g"

    def __init__(self):
        self.calls, self.boards = [], {"old-klima": {"title": "Klima"}, "estate-overview": {"title": "x"}}
        FakeGrafana.last = self

    def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/api/datasources":
            return 200, [{"type": "prometheus", "uid": "P"}, {"type": "loki", "uid": "L"}]
        if path.startswith("/api/search"):
            return 200, [{"uid": u, "title": b["title"], "folderUid": ""} for u, b in self.boards.items()]
        if path.startswith("/api/dashboards/uid/"):
            return 200, {"dashboard": {"uid": path.split("/")[-1], "title": "Klima"}, "meta": {}}
        return 200, {}


def _install(monkeypatch, tmp_path, answer):
    monkeypatch.setitem(sys.modules, "boards", boards)
    monkeypatch.setattr(agent, "Grafana", FakeGrafana)
    monkeypatch.setattr(agent, "ARCHIVE", str(tmp_path))
    monkeypatch.setattr(agent, "container_url", lambda s, p: ("x", "http://x"))
    monkeypatch.setattr(agent, "query", answer)
    return agent.grafana()


def test_old_boards_are_exported_then_archived_and_never_deleted(monkeypatch, tmp_path):
    assert _install(monkeypatch, tmp_path, lambda *a, **k: ("", 1)) == 0
    calls = FakeGrafana.last.calls
    assert not any(m == "DELETE" for m, _, _ in calls)
    saved = [b for m, p, b in calls if p == "/api/dashboards/db"]
    assert sum(b["folderUid"] == boards.FOLDER for b in saved) == len(ALL) == 8
    old = [b for b in saved if b["folderUid"] == boards.OLD_FOLDER]
    assert [b["dashboard"]["title"] for b in old] == ["Klima"]
    assert [f for _, _, fs in os.walk(tmp_path) for f in fs] == ["old-klima.json"], "exported before it was moved"


def test_a_blind_or_broken_panel_fails_the_ship(monkeypatch, tmp_path, capsys):
    blind = 'v="disk_free_gb"'
    assert _install(monkeypatch, tmp_path, lambda u, q, **k: ("", 0 if blind in q else 1)) == 1
    assert "Disk free: NO DATA" in capsys.readouterr().out
    assert _install(monkeypatch, tmp_path, lambda u, q, **k: ("400 parse error", 0) if "quantile" in q else ("", 1)) == 1
    assert "the query fails" in capsys.readouterr().out
    # a quiet day is not a fault
    assert _install(monkeypatch, tmp_path, lambda u, q, **k: ("", 0 if '(security_alert)' in q else 1)) == 0


def test_it_is_wired_into_the_ship_after_the_vulnerability_fix(monkeypatch):
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    body = src[src.index("def aftercare("):]
    assert body.index('"critfix.py")], timeout') < body.index("do_grafana()")
    import import_dashboard as i
    s = i.script()
    assert s.index("--collect") < s.index("--grafana") and "OnCalendar=*:0/5" in i.TIMER
    import ship                       # a panel is repaired; a service that is down stops the release
    monkeypatch.setattr(ship, "TO_REPAIR", [])
    monkeypatch.setattr(ship, "VERIFY_FAILURES", [])
    monkeypatch.setattr(ship.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 1}))
    assert ship.do_grafana() == 1 and len(ship.TO_REPAIR) == 1 and ship.VERIFY_FAILURES == []
    names = {x["name"] for x in i.config()["sites"]}
    assert {"herkos.net", "jobhw.org", "s4biz.io", "crm.herkos.net"} <= names


@pytest.mark.parametrize("text,want", [("20MiB", 20971520), ("1.5GiB", 1610612736), ("512kB", 512000), ("0B", 0), ("--", None)])
def test_docker_sizes(text, want):
    assert agent._bytes(text) == want

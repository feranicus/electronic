"""Leak watch and the stop for a company under attack. All names are invented."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import test_campaign as TC  # noqa: E402

C, ME, NOW, ORG = TC.C, TC.ME, TC.NOW, TC.ORG          # C is its fixture


@pytest.fixture()
def L(C, monkeypatch):
    from app import leaks, notify
    monkeypatch.setattr(notify, "both", lambda *a: None)
    monkeypatch.setattr(leaks, "_t", {"at": 0.0, "t": None})
    return leaks


@pytest.mark.parametrize("post,names,domains,want", [
    ("acme-werke.example", ["Acme Werke"], ["acme-werke.example"], "domain"),
    ("data of mail.acme-werke.example, 40 GB", ["Acme Werke"], ["acme-werke.example"], "domain"),
    ("notacme-werke.example", ["Zeta"], ["acme-werke.example"], None),
    ("acme-werke.example.org", ["Zeta"], ["acme-werke.example"], None),
    ("ACME Werke GmbH", ["Acme Werke AG"], ["x.example"], "name"),
    ("Müller Maschinen", ["Muller Maschinen"], ["x.example"], "name"),
    ("Łódź Stal S.A.", ["Lodz Stal"], ["x.example"], "name"),
    ("Acme Foods", ["Acme Werke"], ["x.example"], None),
    ("The ABC Company", ["ABC"], ["x.example"], None),
    ("", ["Acme Werke"], ["x.example"], None),
])
def test_the_match(L, post, names, domains, want):
    assert L.match(post, names, domains) == want


@pytest.mark.parametrize("host,want", [("acmebank-login.shop", True), ("acmebank.random7.cfd", True), ("acme-bank.shop", True), ("login-acme-bank.shop", True),
                                       ("www.acmebank.example", False), ("acmebankers.shop", False), ("bank-acme.shop", False)])
def test_fake_sites(L, host, want):
    assert L.fake(host, ["Acme Bank"], ["acmebank.example"]) is want, host


FAKES = '[\n {\n "RegisterPositionId": 1,\n "DomainAddress": "acmebank.random7.cfd",\n "InsertDate": "2027-01-10T10:23:51+00:00",\n "DeleteDate": null\n },\n' \
        ' {\n "DomainAddress": "acmebank.gone.cfd",\n "InsertDate": "2027-01-09T10:23:51+00:00",\n "DeleteDate": "2027-01-10T00:00:00+00:00"\n }\n]'


def world(L, asked, down=()):
    def get(url, stream=False):
        asked.append(url)
        if url in down:
            raise OSError("down")
        return {L.POSTS: {"posts": [{"group_name": "somegroup", "post_title": "Acme Bank SA", "discovered": "2027-01-11T20:14:29Z", "description": "names and addresses of people"},
                                    {"group_name": "somegroup", "post_title": "Other Firm", "discovered": "2027-01-11T20:14:29Z"}]},
                L.BREACHES: [{"Name": "SupplySoft", "Title": "SupplySoft", "Domain": "supplysoft.example", "AddedDate": "2026-12-01T00:00:00Z"}],
                L.FAKES: FAKES.splitlines()}[url]
    return get


def client(C, L):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(L.build_router(lambda: ME, lambda: ME))
    return TestClient(app)


def test_one_day(C, L):
    c, asked = client(C, L), []
    assert c.post("/api/leaks/watch", json={"company": "Acme Bank", "domains": ""}).status_code == 400
    assert c.post("/api/leaks/watch", json={"company": "Acme Bank", "domains": "https://www.acmebank.example"}).json()["ok"]
    assert c.post("/api/leaks/watch", json={"company": "SupplySoft", "domains": "supplysoft.example", "supplier_of": "Acme Bank"}).json()["ok"]
    assert L.run(world(L, asked), NOW) == 3
    assert not any("acme" in u.lower() or "supplysoft" in u.lower() for u in asked), "no source learns who our customers are"
    assert L.run(world(L, asked), NOW + 86400) == 0, "the same claim is told once"
    b = c.get("/api/leaks").json()
    assert {(h["company"], h["kind"], h["how"], h["supplier_of"]) for h in b["hits"]} == {
        ("Acme Bank", "claim", "name", ""), ("Acme Bank", "fake", "name", ""), ("SupplySoft", "breach", "domain", "Acme Bank")}
    raw = json.dumps(C.store.rows("SELECT * FROM lw_hits"))
    assert "names and addresses" not in raw, "the text of a post holds other people's data and is not kept"
    assert L.stop_reason("acmebank.example") == "", "a claim nobody looked at marks nobody"
    i = next(h["id"] for h in b["hits"] if h["kind"] == "claim")
    c.post("/api/leaks/hits/" + i, json={"action": "yes"})
    assert "under attack" in L.stop_reason("www.acmebank.example") and "under attack" in L.stop_reason("Acme Bank SA")
    assert L.stop_reason("other.example") == "" and L.stop_reason("Acme Foods") == ""
    k = c.get("/api/leaks").json()["incidents"][0]["id"]
    c.post("/api/leaks/incident/%s/close" % k)
    assert L.stop_reason("acmebank.example") == ""


def test_a_silent_source_is_not_checked_never_clean(C, L):
    c = client(C, L)
    c.post("/api/leaks/watch", json={"company": "Acme Bank", "domains": "acmebank.example"})
    L.run(world(L, [], down=(L.POSTS,)), NOW)
    src = {s["name"]: s for s in c.get("/api/leaks").json()["sources"]}
    assert src["RansomLook"]["ok"] is False and src["Have I Been Pwned"]["ok"] is True


def test_nobody_watched_nothing_asked(C, L):
    assert L.daily(NOW) is False


def test_the_question_is_asked_before_every_run():
    import ast
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    fn = {n.name: ast.get_source_segment(src, n) for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for f in ("_start_assessment", "assess_refine", "deep_start", "compliance", "compliance_refine"):
        assert "_no_incident(" in fn[f], f
        if f in ("_start_assessment", "compliance"):
            assert fn[f].index("_no_incident(") < fn[f].index("create_job("), f
    assert "_no_incident(company, req.incident)" in fn["_start_assessment"]
    assert "_start_assessment(" in fn["assess"] and "_start_assessment(" in fn["_start_by_key"], "the page and a key start through the same door"
    assert "stop_reason" in open(os.path.join(ROOT, "webapp", "backend", "app", "deep", "runner.py"), encoding="utf-8").read()


def test_the_doors_of_an_incident(C, L, monkeypatch, tmp_path):
    monkeypatch.setenv("INCIDENT_DIR", str(tmp_path))
    c = client(C, L)
    c.post("/api/leaks/incident", json={"company": "Acme Bank", "domains": "acmebank.example"})
    i = c.get("/api/leaks").json()["incidents"][0]["id"]
    u, ran = "/api/leaks/incident/%s/doors" % i, []
    assert c.get(u).json() == {"state": "none", "known": []}
    for bad in ({"at": "", "scope": "8.8.8.8"}, {"at": "2026-12-17T08:00:00Z", "scope": ""}, {"at": "2026-12-17T08:00:00Z", "scope": "10.0.0.0/8"}):
        assert c.post(u, json=bad).status_code == 400, bad
    monkeypatch.setattr(L.subprocess, "run", lambda cmd, **k: ran.append(cmd) or type("R", (), {"returncode": 0}))
    assert L.doors(i, "2026-12-17T08:00:00Z", ["8.8.8.8"], start=lambda f: f()) == ""
    assert ran[0][1].endswith("entry_point.py") and ran[0][2:4] == ["--incident-at", "2026-12-17T08:00:00Z"]
    assert c.get("/api/leaks/incident/li-000000000000/doors").status_code == 404
    with pytest.raises(ValueError):
        L._dir("../../etc")


def test_said_yes_stops_at_once(L):
    assert "stored data" in L.stop_reason("anything.example", True)

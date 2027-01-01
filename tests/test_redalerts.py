"""Red alerts: the news of the day, the report about a big incident and the post. Every company here is invented, nothing asks the internet."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import test_campaign as TC  # noqa: E402

C, NOW, DAY = TC.C, TC.NOW, 86400
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>%s</channel></rss>"""
ITEM = "<item><title>%s</title><link>%s</link><description>%s</description><pubDate>Tue, 12 Jan 2027 0%d:00:00 GMT</pubDate></item>"
PAGE = ("Voltaflow notice. An unknown person used the account of an employee to read customer records between 30 March and 27 July 2026. API keys typed into flow steps are exposed. "
        "Voltaflow recommends to rotate every key that was typed into a step. Run the cleanup tool to find them. It is not known how the account was taken.")


@pytest.fixture()
def A(C, monkeypatch):
    from app import notify, redalerts
    for f in ("both", "telegram", "email"):
        monkeypatch.setattr(notify, f, lambda *a, **k: True)
    monkeypatch.setattr(redalerts, "_get", lambda *a, **k: pytest.fail("the internet was asked"))
    monkeypatch.setattr(redalerts, "seed", lambda: None)
    redalerts._db()
    return redalerts


def feeds(A, n=3, extra=()):
    it = ["Voltaflow breach exposes customer records and API keys", "Voltaflow says hackers stole customer API keys", "Hackers stole Voltaflow customer records and keys", "Voltaflow breach: customer records stolen"]
    by = {u: RSS % ((ITEM % (it[i], "https://news%d.example/voltaflow" % i, "Customer records and API keys of Voltaflow were stolen.", i + 1) if i < n else ITEM % ("Webinar: why passwords fail %d" % i, "https://news%d.example/w" % i, "Join us", 1)) + "".join(extra if i == 0 else ()))
          for i, u in enumerate(A.FEEDS.values())}
    return lambda u: by[u].encode()


def search(req):
    q = lambda t, s: {"text": t, "url": "https://voltaflow.example/notice", "quote": s}                                   # noqa: E731
    d = {"name": "Voltaflow", "what": [q("An unknown person read customer records through an employee account.", "used the account of an employee to read customer records"), q("Typed API keys are exposed.", "API keys typed into flow steps are exposed"),
                                       q("The attack hit 9000 customers.", "used the account of an employee to read customer records"), q("This sentence is invented by the model.", "nobody ever wrote this sentence")],
         "when": [dict(q("The reading of customer records starts.", "between 30 March and 27 July 2026"), day="2026-03-30")], "data": [q("API keys in flow steps.", "API keys typed into flow steps are exposed")], "who": [], "safe": []}
    w = {"why": [], "unknown": [q("How the account was taken.", "It is not known how the account was taken")]}
    a = {"check": [q("Run the cleanup tool.", "Run the cleanup tool to find them")], "fix": [dict(q("Rotate every typed key.", "recommends to rotate every key"), url="https://other.example/x")], "work": [], "traces": "nonsense"}
    return {"ok": True, "data": d if "What happened" in req["prompt"] else w if "get in" in req["prompt"] else a,
            "seen": [{"url": "https://voltaflow.example/notice", "title": "Notice", "text": PAGE}, {"url": "https://second.example/a", "title": "News", "text": "Voltaflow recommends to rotate every key and check the logs, says the paper."}]}


def test_one_incident_in_three_papers_becomes_one_red_case_with_report_and_post(A):
    told = []
    out = A.work(now=NOW, get=feeds(A), yes=lambda s, q: {"q": 0.95}, ask=search, write=lambda p: "", send=lambda s, b: told.append(b), tell=lambda c: told.append(c["title"]))
    cs = A._db().rows("SELECT * FROM ra_case")
    assert len(cs) == 1 and out == [cs[0]["id"]] and cs[0]["state"] == "ready" and cs[0]["name"] == "Voltaflow" and not cs[0]["public"], "ready is not public"
    rep = cs[0]["report"]
    assert "unknown person read customer records" in rep and "9000" not in rep and "invented by the model" not in rep, "a number or a sentence without proof stays out"
    assert "Our advice for this kind of incident" in rep and "GDPR" in rep and "https://voltaflow.example/notice" in rep and "How the account was taken" in rep
    assert A.SITE + "/alerts/" + cs[0]["slug"] in cs[0]["post"] and "1. Run the cleanup tool." in cs[0]["post"] and "\u2014" not in cs[0]["post"]
    assert '"seen"' not in cs[0]["work"], "foreign pages are not kept"
    assert any("NEWS" in t for t in told) and "Webinar" not in "".join(told)


@pytest.mark.parametrize("judge,papers,red", [(0.95, 3, 1), (0.1, 4, 0), (None, 4, 1), (None, 1, 0), (0.95, 1, 0)])
def test_who_makes_it_red(A, judge, papers, red):
    A.collect(feeds(A, papers), NOW)
    A.weigh(NOW, lambda s, q: {} if judge is None else {"q": judge})
    assert A._db().one("SELECT COALESCE(MAX(red),0) r FROM ra_case")["r"] == red


def test_two_different_incidents_stay_two(A):
    rows = [{"title": t, "about": "Customer data was stolen.", "url": u, "source": u, "day": NOW} for t, u in
            (("Voltaflow breach exposes customer data", "a"), ("Kettelbank breach exposes customer data", "b"), ("Hackers stole customer data from Voltaflow", "c"))]
    assert sorted(len(g) for g in A.group(rows)) == [1, 2]


def test_a_feed_with_own_entities_or_a_script_link_is_refused(A):
    with pytest.raises(ValueError):
        A.read_feed(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss><channel></channel></rss>', NOW)
    got = A.read_feed((RSS % (ITEM % ("A", "javascript:alert(1)", "x", 1) + ITEM % ("B &lt;img src=x onerror=alert(1)&gt;", "https://ok.example/1", "y", 1))).encode(), NOW)
    assert [r["url"] for r in got] == ["https://ok.example/1"] and "<" not in got[0]["title"]
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link rel="alternate" href="https://ok.example/2"/><updated>2099-01-01T10:00:00Z</updated></entry></feed>'
    assert A.read_feed(atom, NOW)[0]["day"] == NOW, "a date in the future would stand on top for ever"


def test_a_silent_source_is_named_and_stops_no_other(A):
    good = feeds(A)

    def get(u):
        if "krebs" in u:
            raise OSError("down")
        return good(u)
    assert A.collect(get, NOW) >= 3
    src = {s["name"]: s["ok"] for s in A.board(NOW)["sources"]}
    assert src["Krebs on Security"] is False and src["SecurityWeek"] is True


def test_no_money_waits_and_pays_for_no_answer_twice(A):
    A.collect(feeds(A), NOW)
    i = A.weigh(NOW, lambda s, q: {"q": 0.95})[0]
    asked = []

    def ask(req):
        asked.append(req["prompt"])
        return search(req) if len(asked) != 2 else {"ok": False, "why": "no money"}
    assert A.deep(i, ask, lambda p: "", NOW) == "waits"
    assert A.deep(i, ask, lambda p: "", NOW) == "ready" and len(asked) == 4, "the first answer was paid for once"


def test_thin_facts_are_not_ready(A):
    A.collect(feeds(A), NOW)
    i = A.weigh(NOW, lambda s, q: {"q": 0.95})[0]
    assert A.deep(i, lambda r: {"ok": True, "data": {}, "seen": []}, lambda p: "", NOW) == "thin"


def test_the_model_may_write_the_first_lines_but_no_new_number(A):
    f = dict({k: [] for k in A.PARTS + ("when",)}, what=[{"text": "A stranger read customer records of Voltaflow for months.", "url": "https://v.example"}])
    bad = A.post_text("Voltaflow", "Voltaflow breach", f, "supplier", "https://x", lambda p: "A stranger read customer records of 4000 Voltaflow customers for months. Please look at it now.")
    good = A.post_text("Voltaflow", "Voltaflow breach", f, "supplier", "https://x", lambda p: "A stranger read customer records of Voltaflow. It went on for months before it was seen.")
    assert "4000" not in bad and good.startswith("A stranger read customer records of Voltaflow. It went on")


@pytest.fixture()
def web(A, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    who = {"u": "eva@s4biz.io"}
    app = FastAPI()
    app.include_router(A.build_router(view=lambda: who["u"], work_=lambda: who["u"]))
    started = []
    monkeypatch.setattr(A, "_start", lambda fn, *a: started.append(a))
    return TestClient(app), who, started


def test_public_only_after_the_click_and_back_again(A, web):
    c, who, _s = web
    A.work(now=NOW, get=feeds(A), yes=lambda s, q: {"q": 0.95}, ask=search, write=lambda p: "", send=lambda s, b: None, tell=lambda c: None)
    r = A._db().one("SELECT * FROM ra_case")
    assert c.get("/alerts/" + r["slug"]).status_code == 404 and r["title"] not in c.get("/alerts").text
    d = c.post("/api/alerts/%s/post" % r["id"], json={"text": "My words"}).json()
    assert d["text"] == "My words" and d["linkedin"].startswith("https://www.linkedin.com/feed/?shareActive=true&text=My%20words")
    assert c.get("/alerts/" + r["slug"]).status_code == 200 and r["title"] in c.get("/alerts").text
    c.post("/api/alerts/%s/hide" % r["id"])
    assert c.get("/alerts/" + r["slug"]).status_code == 404


def test_another_house_sees_nothing(A, web):
    c, who, _s = web
    who["u"] = "rival@reseller.example"
    for m, u in (("get", "/api/alerts"), ("post", "/api/alerts"), ("get", "/api/alerts/x/report"), ("post", "/api/alerts/x/post"), ("post", "/api/alerts/x/hide"), ("get", "/api/alerts/x/ours")):
        assert getattr(c, m)(u, **({"json": {"what": "https://a.example/b-c-d-e"}} if m == "post" else {})).status_code == 404, u


def test_a_pasted_link_starts_a_report_and_is_never_opened(A, web):
    c, _w, started = web
    r = c.post("/api/alerts", json={"what": "https://news.example/2027/01/voltaflow-breach-exposes-records.html?m=1"}).json()
    assert r["ok"] and started == [(r["id"],)]
    assert A._db().one("SELECT title FROM ra_case")["title"] == "Voltaflow breach exposes records"
    assert c.post("/api/alerts", json={"what": "https://news.example/2027/01/voltaflow-breach-exposes-records.html"}).json()["id"] == r["id"], "the same link is the same case"


def test_the_page_escapes_everything(A):
    evil = "<script>alert(1)</script>"
    f = dict({k: [] for k in A.PARTS + ("when",)}, what=[{"text": evil, "url": "https://x.example/'onmouseover='1"}])
    h = A.page({"kind": "flaw", "slug": "a", "name": evil, "title": evil, "done": NOW}, f, [])
    assert "<script" not in h and "'onmouseover='" not in h


def test_which_of_my_companies_use_it(A, tmp_path):
    for j, d in (("1", {"online": {"rows": [{"name": "Voltaflow"}]}}), ("2", {"online": {"rows": [{"name": "Voltaflowers"}]}})):
        os.makedirs(tmp_path / j)
        (tmp_path / j / "findings.json").write_text(json.dumps(d), encoding="utf-8")
    runs = [{"job_id": "1", "company": "Acme"}, {"job_id": "2", "company": "Florist"}, {"job_id": "3", "company": "Gone"}]
    assert A.uses("Voltaflow", runs, lambda j: tmp_path / j["job_id"]) == [("Acme", "1")]


def test_the_report_written_by_hand(C, monkeypatch):
    """Zapier, 31 Dec 2026: every fact names the company's own bulletin or a newspaper, and it waits for a person."""
    from app import redalerts as A
    A._ready.clear()
    A._db()
    r = A._db().one("SELECT * FROM ra_case WHERE name='Zapier'")
    f = json.loads(r["work"])["facts"]
    assert r["state"] == "ready" and not r["public"] and len(f["what"]) >= 3
    assert {A.host(x["url"]) for k in f for x in f[k]} == {"help.zapier.com", "thehackernews.com"}
    assert not A.BANNED.search(r["post"] + r["report"]) and "{url}" not in r["post"] and len(r["post"]) < 2900


def test_advice_for_every_kind(A):
    from app.alert_ways import WAYS
    assert {k for k, _rx in A.TYPE} == set(WAYS)
    for w in WAYS.values():
        assert all(len(w[k]) >= 1 for k in ("prevent", "affected", "check", "forensics", "fix", "work"))
        assert not re.search("\u2014|\u2013", json.dumps(w, ensure_ascii=False))


def test_the_loop_calls_it():
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "campaign", "worker.py"), encoding="utf-8").read()
    assert re.search(r"_safe\(\"red alerts\", redalerts\.tick\)", src)
    assert "redalerts.build_router(" in open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()

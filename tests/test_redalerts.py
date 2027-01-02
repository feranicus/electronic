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
    assert A.deep(i, ask, lambda p: "", NOW) == "ready" and len(asked) == 6, "the first answer was paid for once"


def test_thin_facts_are_not_ready(A):
    A.collect(feeds(A), NOW)
    i = A.weigh(NOW, lambda s, q: {"q": 0.95})[0]
    assert A.deep(i, lambda r: {"ok": True, "data": {}, "seen": []}, lambda p: "", NOW) == "thin"


def test_the_model_may_write_the_first_lines_but_no_new_number(A):
    f = dict({k: [] for k in A.PARTS + ("when",)}, what=[{"text": "A stranger read customer records of Voltaflow for months.", "url": "https://v.example"}])
    bad = A.post_text({"name": "Voltaflow", "title": "Voltaflow breach", "kind": "supplier"}, f, "https://x", lambda p: "A stranger read customer records of 4000 Voltaflow customers for months. Please look at it now.")
    good = A.post_text({"name": "Voltaflow", "title": "Voltaflow breach", "kind": "supplier"}, f, "https://x", lambda p: "A stranger read customer records of Voltaflow. It went on for months before it was seen.")
    assert "4000" not in bad and good.startswith("A stranger read customer records of Voltaflow. It went on")


@pytest.fixture()
def web(A, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    who = {"u": "eva@s4biz.io"}
    app = FastAPI()
    app.include_router(A.build_router(view=lambda: who["u"], work_=lambda: who["u"]))
    started = []
    monkeypatch.setattr(A, "_start", lambda fn, *a, **k: started.append(a))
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
    assert {k for k, _rx in A.TYPE} == set(WAYS) - {"sector", "service"}, "these two come from the judge or from alert_mind.rules"
    for w in WAYS.values():
        assert all(len(w[k]) >= 1 for k in ("prevent", "affected", "check", "forensics", "fix", "work"))
        assert not re.search("\u2014|\u2013", json.dumps(w, ensure_ascii=False))


def test_the_loop_calls_it():
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "campaign", "worker.py"), encoding="utf-8").read()
    assert re.search(r"_safe\(\"red alerts\", redalerts\.tick\)", src)
    assert "redalerts.build_router(" in open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()


# Headlines of 29 to 31 December 2026 as the papers wrote them. On 1 Jan 2027 common words with a capital ("Hacker", "Stole", "Customers") glued nine incidents
# into one, so Zoho had no report and the page said "is being written" although nothing was started.
REAL = [("Intruder Breached Mistral AI's Vibe Sandboxes, Exposure of Customer Code and Secrets Unresolved", "An attacker got into Mistral sandboxes. The company has not said whether customer code was taken."),
        ("Hackers Breached Ansible Galaxy and Planted Code Targeting Users\u2019 GitHub OAuth Tokens", "The hackers planted code in Ansible Galaxy collections that steals tokens of users."),
        ("Citrix Says Hacker Stole Customer Data in Endpoint Management Cloud Breach, Urges Credential Rotation", "A hacker stole customer data from Citrix. It urges a rotation of every credential."),
        ("Google Confirms Hackers Stole Gemini 4 AI Model Code in Christmas Cyberattack", "Attackers took the code of Gemini 4 models."),
        ("Google Working to Identify Hacker Who Stole Gemini AI Code", "A hacker broke into a Google cloud testing environment and took code from two widely available Gemini 4 models."),
        ("Zoho Confirms Hackers Stole Customer Data After Compromising Two Employee Accounts", "The maker of business software Zoho says customer data was copied after two employee accounts were compromised."),
        ("Zoho Customer Data Exfiltrated in Social Engineering Attack", "Hackers compromised two employee accounts and used them to copy customer information from Zoho\u2019s systems."),
        ("Zoho confirms data breach after hackers compromise employee accounts", ""),
        ("Zapier Breach Exposes Customer Records and May Have Compromised API Keys and Access Tokens", "Customer records of Zapier were exposed, and keys may be compromised."),
        ("CISA Flags 8 Actively Exploited Flaws in Trellix HX, VMware vCenter, and PaperCut", "The flaws are exploited. Trellix, VMware and PaperCut have patches."),
        ("PaperCut patches seven flaws exploited in zero-day attacks", "")]


def real(A, source=lambda n: "Paper %d" % (n % 3)):
    return [{"id": "n%d" % n, "title": t, "about": a, "url": "https://paper.example/%d" % n, "day": NOW - DAY + n * 60, "source": source(n), "case_id": ""} for n, (t, a) in enumerate(REAL)]


def test_nine_incidents_stay_nine_incidents(A):
    gs = A.group(real(A))
    who = [sorted({next(w for w in ("Mistral", "Ansible", "Citrix", "Gemini", "Zoho", "Zapier", "CISA", "PaperCut") if w in r["title"]) for r in g}) for g in gs]
    assert all(len(w) == 1 for w in who) and sorted(len(g) for g in gs) == [1, 1, 1, 1, 1, 1, 2, 3], who


def put(A, rows):
    for r in rows:
        A._db().run("INSERT INTO ra_news(id, title, about, url, source, day, found, case_id) VALUES (?,?,?,?,?,?,?,?)", r["id"], r["title"], r["about"], r["url"], r["source"], r["day"], NOW, r["case_id"])


def test_a_case_that_swallowed_strangers_lets_them_go_and_writes_its_report_again(A):
    s, rows = A._db(), real(A)
    s.run("INSERT INTO ra_case(id, slug, name, title, kind, red, state, ts, report) VALUES ('ra-old','old','x',?,'supplier',1,'ready',?,'mixed')", rows[0]["title"], rows[0]["day"])
    put(A, [dict(r, case_id="ra-old") for r in rows])
    red = A.weigh(NOW, yes=lambda s, q: {"q": 0.95})
    z = s.one("SELECT case_id FROM ra_news WHERE id='n5'")["case_id"]
    assert z != "ra-old" and z in red and {r["case_id"] for r in s.rows("SELECT case_id FROM ra_news WHERE id IN ('n5','n6','n7')")} == {z}
    assert [r["id"] for r in s.rows("SELECT id FROM ra_news WHERE case_id='ra-old'")] == ["n0"] and s.one("SELECT state FROM ra_case WHERE id='ra-old'")["state"] == "news"


def test_a_link_from_the_digest_starts_the_report_about_exactly_that_company_with_a_live_log(A, monkeypatch):
    from app import joblog
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import time as T
    rows = [dict(r, day=T.time() - 3600 + n, case_id="ra-old") for n, r in enumerate(real(A))]
    A._db().run("INSERT INTO ra_case(id, slug, name, title, kind, red, state, ts, report) VALUES ('ra-old','old','x',?,'supplier',1,'ready',?,'mixed')", rows[0]["title"], T.time())
    put(A, rows)
    started = []
    monkeypatch.setattr(A, "_start", lambda fn, *a, **k: started.append((fn, a)))
    app = FastAPI(); app.include_router(A.build_router(lambda: "x@s4biz.io", lambda: "x@s4biz.io")); c = TestClient(app)
    d = c.post("/api/alerts", json={"what": "https://paper.example/7?utm=1"}).json()
    assert d["started"] and d["title"] == rows[7]["title"] and d["id"] != "ra-old" and started == [(A.deep, (d["id"],))], "not the case of a stranger"
    assert joblog.view(d["id"])["state"] == "running"
    e = c.post("/api/alerts", json={"what": "https://paper.example/0"}).json()
    assert not e["started"] and e["title"] == rows[0]["title"] and len(started) == 1, "a finished report is said, not promised again"
    assert A.deep(d["id"], ask=search, write=lambda p: "") in ("ready", "thin")
    v = joblog.view(d["id"])
    t = " ".join(x["text"] for x in v["lines"])
    assert v["state"] == "done" and "Question: what happened" in t and "thrown away" in t and [s["state"] for s in v["steps"]] == ["done"] * 9


def test_a_fault_and_a_waiting_search_are_said_in_the_log(A):
    from app import joblog
    s = A._db()
    for i in ("ra-aaaa", "ra-bbbb"):
        s.run("INSERT INTO ra_case(id, slug, name, title, kind, red, state, ts) VALUES (?,?,?,?,'supplier',1,'news',?)", i, i, "Volta", "Volta breach", NOW)
    assert A.deep("ra-aaaa", ask=lambda q: {"ok": False, "why": "today's money for the campaign is used ($1.00 of $1.00)"}) == "waits"
    v = joblog.view("ra-aaaa")
    assert v["state"] == "waits" and "1.00" not in v["why"]
    with pytest.raises(ZeroDivisionError):
        A.deep("ra-bbbb", ask=lambda q: 1 / 0)
    assert joblog.view("ra-bbbb")["state"] == "failed" and s.one("SELECT state FROM ra_case WHERE id='ra-bbbb'")["state"] == "waits" and not A._busy


def test_a_word_that_is_written_small_somewhere_is_no_name_and_a_chain_does_not_grow(A):
    n = lambda i, t, a="": {"id": str(i), "title": t, "about": a, "url": str(i), "day": NOW + i, "source": "p", "case_id": ""}                            # noqa: E731
    rows = [n(1, "Voltix Breach Exposes Shipment Ledgers", "The Shipment of Voltix was read."), n(2, "Nordkap Breach Exposes Shipment Ledgers", "Hackers read a shipment of Nordkap.")]
    assert len(A.group(rows)) == 2, "shipment is a word"
    chain = [n(1, "Alfanet breach exposes customers"), n(2, "Alfanet and Betasoft breached by hackers"), n(3, "Betasoft breached again, customers exposed")]
    assert [len(g) for g in A.group(chain)] == [2, 1]


# 2 Jan 2027: 18 banks in six countries. The post carried the brackets of a model, "no action is needed" stood as an advice, and bank customers were told to make new keys.
NEWS = ("At least 18 banks in six countries switched off online services. Nordhafen Bank confirmed a security incident. Talbank limited payments as a precaution and said it had no incident. Nordhafen says no action is needed from customers to restore access. "
        "Customers of Nordhafen can check balances at 94 cash machines. A supplier named Ketten IT was blamed by the newspaper, without a confirmation. The supervisor said it is not clear if the cases are connected. Nordhafen plans to open its portal again on 4 January.")


def banks(req):
    q = lambda t, s: {"text": t, "url": "https://paper.example/banks", "quote": s}                                         # noqa: E731
    p = req["prompt"]
    if "List every organisation" in p:
        v = lambda c, s, t, k: {"company": c, "country": "Examplia", "status": s, "text": t, "url": "https://paper.example/banks", "quote": k}                          # noqa: E731
        d = {"victims": [v("Talbank", "precaution", "Limited payments as a precaution.", "limited payments as a precaution"), v("Nordhafen Bank", "attacked", "Confirmed a security incident.", "confirmed a security incident"), v("Ghostbank", "attacked", "Was attacked too.", "nobody wrote this")]}
    elif "only CLAIMED" in p:
        d = {"claims": [q("A newspaper blames the supplier Ketten IT, without a confirmation.", "was blamed by the newspaper, without a confirmation")], "authority": [q("The supervisor said it is not clear if the cases are connected.", "not clear if the cases are connected")], "next": [q("Nordhafen plans to open its portal again on 4 January.", "open its portal again on 4 January")]}
    elif "What happened" in p:
        d = {"name": "Nordhafen Bank", "what": [q("At least 18 banks in six countries switched off online services.", "switched off online services"), dict(q("Nordhafen Bank confirmed a security incident.", "told its customers about it"), url="https://second.example/b")], "data": [], "who": [], "safe": [], "when": []}
    elif "get in" in p:
        d = {"why": [], "unknown": []}
    else:
        d = {"check": [q("Customers of Nordhafen can check balances at 94 cash machines.", "can check balances at 94 cash machines")], "fix": [q("Nordhafen says no action is needed from customers to restore access.", "no action is needed from customers")], "work": [], "traces": []}
    return {"ok": True, "data": d, "seen": [{"url": "https://paper.example/banks", "title": "Banks", "text": NEWS}, {"url": "https://second.example/b", "title": "x", "text": "Nordhafen Bank confirmed a security incident and told its customers about it."}], "model": "searcher-1", "ms": 9100, "queries": ["banks offline"]}


def judge(state, q):
    out = {}
    for k, text in q.items():
        out[k] = 0.95 if k == "sector" else 0.1 if k in ("supplier", "flaw", "service", "package", "extortion", "login") else 0.9
        if "no action is needed" in text or ("private customers" in text and "cash machines" in text):
            out[k] = 0.1
        if k.startswith("a") and "Restore" in text:
            out[k] = 0.05                                                      # only the bank can do that
    return out


def writer(p):
    if p.startswith("You advise readers"):
        return json.dumps({"steps": {"1": ["Move the salaries you pay through Nordhafen Bank to another bank before 4 January.", "Restore the online portal of Nordhafen Bank from a clean backup today.", "Pay 5000 invoices in cash while the portal of the bank is closed."], "2": ["Ask your supplier Ketten IT in writing if he is affected and close his access until he answers."]}})
    return json.dumps({"sentences": ["At least 18 banks in six countries switched off online services.", "Nordhafen Bank confirmed a security incident."]})


def bank_case(A, **k):
    A._db().run("INSERT INTO ra_case(id, slug, name, title, kind, red, state, ts) VALUES ('ra-bank','bank','x','European banks shut off online services as cyberattacks surge','supplier',1,'news',?)", NOW)
    assert A.deep("ra-bank", ask=banks, write=k.get("write", writer), now=NOW, yes=k.get("yes", judge)) == "ready"
    return A._db().one("SELECT * FROM ra_case WHERE id='ra-bank'")


def test_the_bank_report_says_what_each_reader_can_do_himself(A):
    c = bank_case(A)
    post, rep, f = c["post"], c["report"], json.loads(c["work"])["facts"]
    assert post.startswith("At least 18 banks in six countries switched off online services. Nordhafen Bank confirmed") and not A.BROKEN.search(post), post
    assert c["kind"] == "sector" and "#banking" in post and "#Nordhafen" not in post and "You cannot repair their systems" in post
    assert "1. Move the salaries you pay through Nordhafen Bank to another bank before 4 January." in post
    for bad in ("no action is needed", "cash machines", "clean backup", "5000"):
        assert bad not in post, bad
    assert [s[0] for s in f["steps"]] == [0, 1] and "clean backup" not in rep and "5000" not in rep, "the critic and the numbers"
    assert [(v["company"], v["status"]) for v in f["victims"]] == [("Nordhafen Bank", "attacked"), ("Talbank", "precaution")] and "Ghostbank" not in rep
    assert "Make a new key, put it in" not in rep and "Your company is a customer" in rep and "You cannot:" in rep and "Claimed, not confirmed" in rep and "within 4 hours after it is classified" in rep
    private = rep[rep.index("You are a private customer"):rep.index("Check yourself now")]
    assert "94 cash machines" in private and rep.count("94 cash machines") == 1 and "What the companies say" in rep[rep.index("What comes next"):]


def test_without_the_judge_rules_and_a_second_model_decide_and_without_both_no_step_of_a_model_is_printed(A):
    asked = []

    def write(p):
        asked.append(p)
        return json.dumps({"keep": [2]}) if p.startswith("You are the critic") else writer(p)
    f = json.loads(bank_case(A, yes=None, write=write)["work"])["facts"]
    assert len(f["steps"]) == 1 and [r["text"][:9] for r in f["sorted"]["person"]] == ["Customers"] and len(f["sorted"]["news"]) == 1
    A._db().run("DELETE FROM ra_case")
    c = bank_case(A, yes=None, write=lambda p: "" if p.startswith("You are the critic") else writer(p))
    assert json.loads(c["work"])["facts"]["steps"] == [] and c["kind"] == "sector" and "1. List what goes through them" in c["post"]


def test_the_log_names_the_engine_the_models_and_the_judge(A):
    from app import joblog
    bank_case(A)
    t = joblog.text("ra-bank")
    for want in ("Engine: ", "9 steps in a row", "AI web search (Exa through DigitalOcean): searcher-1, 9.1 s, searched for: banks offline", "AI judge (Jev): several companies of one industry are attacked at the same time 95 %", "Critic (AI judge Jev)", "AI writer (", "Code: "):
        assert want in t, want
    assert "$" not in t


def test_the_words_of_a_model_come_without_its_wrapping():
    from app.campaign.door import plain
    assert plain('{ "sentences": [ "One.", "Two." ] }') == "One. Two." and plain("```json\n{\"text\": \"A \\\"b\\\" c.\"}\n```") == 'A "b" c.' and plain('"Hello there."') == "Hello there."
    assert plain('{"sentences": ["One.", "Tw') == "One." and plain(None) == "" and plain("No JSON here.") == "No JSON here."


def test_a_broken_text_of_before_is_written_again_and_a_ready_one_on_request(A, web):
    c, who, started = web
    s = A._db()
    for i, post, pub in (("ra-old1", '{ "sentences": [ "x" ] }', 0), ("ra-old2", '{ "sentences": [ "x" ] }', 5), ("ra-old3", "Fine.", 0)):
        s.run("INSERT INTO ra_case(id, slug, name, title, kind, red, state, ts, post, public) VALUES (?,?,?,?,'flaw',1,?,?,?,?)", i, i, i, i, "ready", NOW, post, pub)
    A._ready.clear(); A._db()
    assert [s.one("SELECT state FROM ra_case WHERE id=?", i)["state"] for i in ("ra-old1", "ra-old2", "ra-old3")] == ["news", "ready", "ready"]
    assert c.post("/api/alerts/ra-old3/again").json()["started"] and started == [("ra-old3",)] and c.post("/api/alerts/ra-old2/again").status_code == 409


def test_flaws_of_the_news_go_to_the_radar(A):
    put(A, [{"id": "a", "title": "Third VMware vCenter Flaw Flagged as Exploited in Two Months", "about": "CVE-2026-149566 is an authenticated command injection.", "url": "https://p.example/1", "day": NOW - DAY, "source": "P", "case_id": ""},
            {"id": "b", "title": "Researchers explain cve-2026-1111", "about": "", "url": "https://p.example/2", "day": NOW - 20 * DAY, "source": "P", "case_id": ""}])
    d = A.cves(NOW)
    assert list(d) == ["CVE-2026-149566"] and d["CVE-2026-149566"]["used"] and d["CVE-2026-149566"]["url"] == "https://p.example/1"


def test_small_guards_of_the_mind(A):
    from app import alert_mind as X
    f = dict({k: [] for k in A.PARTS + ("when",)}, what=[{"text": "A stranger read customer records of Voltaflow for months.", "url": "https://v.example"}])
    p = A.post_text({"name": "Voltaflow", "title": "Voltaflow breach", "kind": "supplier"}, f, "https://x", lambda p: "A stranger read [customer records] of Voltaflow. It went on for months before it was seen.")
    assert "[" not in p and p.startswith("Voltaflow breach.")
    assert X.weigh_kind("Banks shut off services as attacks surge", f, lambda s, q: {"supplier": 0.9, "sector": 0.2})[0] == "supplier" and X.weigh_kind("Banks shut off services as attacks surge", f, lambda s, q: {"supplier": 0.4})[::2] == ("sector", "rules")
    page = [{"url": "https://p.example/1", "text": "Talbank limited payments as a precaution."}]
    row = {"company": "Ghostbank", "country": "", "status": "attacked", "text": "Limited payments as a precaution.", "url": "https://p.example/1", "quote": "limited payments as a precaution"}
    from app.deep.research import source
    assert X.victims([row], page, source, A.fits) == ([], 1) and len(X.victims([dict(row, company="Talbank")], page, source, A.fits)[0]) == 1
    for title, kind in (("Hospitals hit by cyberattacks in three states", "sector"), ("Airport check-in offline after attack", "service"), ("CVE-2026-1 in Volta gateway", "flaw"), ("Poisoned npm package steals keys", "package"), ("Ransomware gang extorts Volta", "extortion"), ("Volta breach exposes customer data", "supplier")):
        assert X.rules(title) == kind, title

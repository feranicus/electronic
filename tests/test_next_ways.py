"""The ten next ways of 31 December 2026: methods and more groups, the country in the news, the cost with the customer's own answers, duties and
insurance, the weekly letter, Shadowserver's table and the bait. Companies, names and addresses are invented."""
import datetime
import json
import os
import re
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (SCRIPTS, os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import attackcheck  # noqa: E402
import countrynews  # noqa: E402
import duties  # noqa: E402
import groupfacts  # noqa: E402
import losses  # noqa: E402
import threats  # noqa: E402
from test_tailored import VPN_NG, fj, geo, names, quiet  # noqa: E402,F401

DAY = datetime.date(2026, 12, 31)


# ---------------------------------------------------------------- groups: how they work, and more of them
def tiny():
    ap = {"values": [{"uuid": "a", "meta": {"external_id": "T1133"}}, {"uuid": "b", "meta": {"external_id": "T1566.001"}}, {"uuid": "c", "meta": {"external_id": "T1082"}}, {"uuid": "d", "meta": {"external_id": "T1486"}}]}
    uses = lambda *u: [{"dest-uuid": x, "type": "uses"} for x in u]                                    # noqa: E731
    sets = {"values": [{"value": "Example Group - G9999", "meta": {"synonyms": ["Second Name"]}, "related": uses("a", "b", "c")}, {"value": "No Relations - G9998"}]}
    mal = {"values": [{"value": "Lockall - S9999", "meta": {}, "related": uses("d", "a")}, {"value": "Spytool - S9997", "related": uses("a")}]}
    act = {"values": [{"value": "Example Group", "meta": {"cfr-suspected-victims": ["Angola"], "cfr-target-category": ["Finance"], "country": "xx"}}, {"value": "Empty"}]}
    return act, sets, mal, ap


def test_only_methods_a_manager_can_act_on_are_kept():
    d = groupfacts.distil(*tiny())
    assert d["methods"]["examplegroup"] == ["T1133", "T1566"] == d["methods"]["secondname"], "the way in first, a sub-method counts as its method, the rest is left out"
    assert "lockall" in d["methods"] and "spytool" not in d["methods"], "a blackmail program gives its group the name, a tool does not"
    assert [t["name"] for t in d["targets"]] == ["Example Group"]


def test_a_half_answer_never_replaces_a_good_copy():
    files = dict(zip(groupfacts.FILES, tiny()))
    assert groupfacts.renew(get=lambda u: files[u.rsplit("/", 1)[1]]) is False and len(groupfacts.load()["methods"]) > 400, "three groups instead of five hundred is a fault, not news"
    assert groupfacts.renew(get=lambda u: 1 / 0) is False


def test_the_committed_copy_knows_real_groups_and_says_nothing_about_others():
    assert "T1133" in [m["id"] for m in groupfacts.methods("Akira")] and groupfacts.methods("TERMINAL, Linha de Comando") == [] and "MITRE" in groupfacts.NOTICE
    assert set(i for ids in groupfacts.load()["methods"].values() for i in ids) <= set(groupfacts.PLAIN)


def test_a_group_from_the_public_list_never_gets_more_than_medium():
    g = geo(fj("DE", ("H1", "HIGH", "vpn_appliance", [("192.0.2.1", "DE")])))
    got = [a for a in g["actors"] if a["src"] == "MISP galaxy"]
    assert got and all(a["tier"] == "MEDIUM" and a["points"]["sum"] <= 5 and "no case of the last year" in a["does"] for a in got)
    assert not [n for n in names(geo(fj("AO", VPN_NG))) if n in {a["name"] for a in got}], "no victim in Angola stands on that list, so nobody is added"


# ---------------------------------------------------------------- the country in the news
LINE = {"timeline": [{"series": "Article Count", "data": [{"date": "20261230T000000Z", "value": 4, "norm": 900}, {"date": "20261229T000000Z", "value": 3}, {"date": "20261005T000000Z", "value": 2}, {"date": "20250101T000000Z", "value": 99}]}]}
ARTS = {"articles": [{"title": "Banco sofre ataque informatico em Luanda", "url": "https://a.example/1", "domain": "a.example", "seendate": "20261229T101500Z"}, {"title": "Banco sofre ataque informatico em Luanda", "url": "https://b.example/1", "domain": "b.example", "seendate": "20261229T111500Z"},
                     {"title": "short", "url": "https://c.example", "domain": "c.example", "seendate": "20261229T111500Z"}, {"title": "A long enough headline without a real link", "url": "javascript:alert(1)", "domain": "d.example", "seendate": "20261229T111500Z"}]}


def test_weeks_and_headlines():
    w = countrynews.weeks(LINE, DAY)
    assert len(w) == 13 and w[12] == 7 and w[0] == 2 and sum(w) == 9
    assert [h["url"] for h in countrynews.heads(ARTS)] == ["https://a.example/1"]


def test_a_theme_that_did_not_answer_is_missing_and_the_company_is_never_named():
    asked, slept = [], []

    def get(u):
        asked.append(u)
        if "blackout" in u:
            raise RuntimeError("HTTP 429")
        return LINE if "timelinevolraw" in u else ARTS
    d = countrynews.nearby("AO", get=get, sleep=slept.append, today=DAY)
    assert [t["key"] for t in d["themes"]] == ["attacks", "unrest"], "silent is not zero"
    assert all("sourcecountry%3Aangola" in u for u in asked) and min(slept) >= 5
    n = len(asked)
    assert countrynews.nearby("AO", get=get, sleep=slept.append, today=DAY) == d and len(asked) == n, "asked once in three days"
    p = next(x for x in os.listdir(os.environ["LEAK_LISTS"]) if x.startswith("country_AO"))
    os.utime(os.path.join(os.environ["LEAK_LISTS"], p), (time.time() - 7200,) * 2)
    again = []
    full = countrynews.nearby("AO", get=lambda u: again.append(u) or (LINE if "timelinevolraw" in u else ARTS), sleep=lambda s: None, today=DAY)
    assert [t["key"] for t in full["themes"]] == ["attacks", "outages", "unrest"] and len(again) == 2 and all("blackout" in u for u in again), "only the silent theme is asked again"
    assert countrynews.collect("", get=get) == {} == countrynews.collect("AO", get=lambda u: 1 / 0, sleep=lambda s: None)
    assert geo(fj("AO"), ctx={"country": d})["news"] == d


# ---------------------------------------------------------------- the cost with the customer's own answers
BANK = {"money": {"total_assets": 2e8, "own_funds": 5e7, "currency": "USD"}}


def bank(**a):
    return losses.build(fj("AO"), "finance", ctx=BANK, runs=4000, answers=losses.clean(a))


def test_answers_replace_our_assumptions():
    base, big = bank(), bank(day_income=1e6)
    assert big["incomeHow"] == "your answer" and big["incomeUsed"] == 365e6 and big["year"]["mean"] > base["year"]["mean"]
    th = lambda d: next(s for s in d["scenarios"] if s["id"] == "theft")["cost"]                       # noqa: E731
    assert th(bank(max_payment=1000)) == [100, 1000, 5000]
    st = lambda d: next(s for s in d["scenarios"] if s["id"] == "stop")["cost"][1]                     # noqa: E731
    assert st(bank(hours=48)) < st(base) < st(bank(pay_days=15)), "hours that do not hurt make it cheaper, pay days make it dearer"
    assert bank(customers=1e7)["year"]["mean"] > base["year"]["mean"]


def test_the_insurance_pays_what_it_covers_and_nothing_else():
    assert losses.left_over(100, "theft", {}) == 100 and losses.left_over(100, "theft", {"cover": 60, "own_part": 10}) == 40 and losses.left_over(5, "stop", {"cover": 60, "own_part": 10}) == 5
    assert losses.left_over(100, "theft", {"cover": 60, "excluded": ["theft"]}) == 100
    d = bank(cover=1e9)
    assert d["insured"]["mean"] == 0 and d["year"]["mean"] > 0, "a full cover leaves nothing; the loss itself stays as it is"
    assert bank(cover=1e9, excluded=["theft", "stop", "supplier", "data"])["insured"]["mean"] == pytest.approx(d["year"]["mean"]) and bank()["insured"] is None


def test_without_an_income_no_amount_of_money_enters():
    d = losses.build(fj("AO"), "retail", ctx={}, runs=500, answers=losses.clean({"customers": 5e6, "cover": 1e6, "max_payment": 1e6}))
    assert not d["known"] and d["insured"] is None and d["worst"]["cost"] < 1


@pytest.mark.parametrize("bad", [{"hours": -1}, {"hours": "x"}, {"cover": float("nan")}, {"day_income": 1e30}, {"pay_days": 32}])
def test_nonsense_is_refused_with_a_sentence(bad):
    with pytest.raises(ValueError):
        losses.clean(bad)


def test_duties_only_from_a_law_somebody_read():
    ao = duties.rows("AO", "finance")
    assert any("4 hours" in r["when"] and "Aviso 8/20" in r["law"] for r in ao) and any("27 March 2027" in r["when"] for r in ao)
    assert not any("Banco Nacional" in r["who"] for r in duties.rows("AO", "retail")) and any("DORA" in r["law"] for r in duties.rows("DE", "finance")) and duties.rows("NG", "finance") == []
    assert all(r["url"].startswith("https://") and re.match(r"2\d{3}-\d\d-\d\d$", r["checked"]) for v in list(duties.TABLE.values()) + [duties.EU_ROWS] for r in v)


# ---------------------------------------------------------------- Shadowserver's table
def test_a_table_of_shadowserver_is_read():
    t = ('"timestamp","severity","ip","protocol","port","hostname","tag","asn"\n' + '"2026-12-30 01:00:00","high","192.0.2.5","tcp",443,"x","ivanti-connect-secure;compromised",64500\n' * 2
         + '"2026-12-30 02:00:00","info","192.0.2.6","tcp",80,"y","http",64500\n')
    d = attackcheck.check(t)
    assert d["verdict"] == "sensor" and d["lines"] == 3 and [(k["name"], k["count"], k["bad"]) for k in d["kinds"]] == [("ivanti-connect-secure;compromised", 2, True), ("http", 1, False)] and d["kinds"][0]["hosts"] == ["192.0.2.5:443"]
    assert attackcheck.check("timestamp,name\n" + "1,a\n" * 9)["verdict"] == "unread", "another table is not one of theirs"


# ---------------------------------------------------------------- the web side
@pytest.fixture()
def X(tmp_path, monkeypatch):
    from app import extras
    monkeypatch.setattr(extras, "DATA_DIR", tmp_path)
    return extras


def client(X, tmp_path, user=("a@example.org",)):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    job = {"job_id": "j1", "email": "a@example.org", "company": "Example Bank", "lang": "en", "status": "done"}
    folder = tmp_path / "j1"
    folder.mkdir(exist_ok=True)
    (folder / "findings.json").write_text(json.dumps(dict(fj("AO"), identity={"seed_country": "AO", "domains": ["example.org"]})), encoding="utf-8")
    (folder / "geopol.json").write_text(json.dumps({"sector": "finance", "cases": [{"day": "2026-07-28", "who": "Old Case"}]}), encoding="utf-8")

    def ready(request):
        if not user[0]:
            raise HTTPException(status_code=401)
        return user[0]

    def own(request, j):
        if ready(request) != job["email"] or j != "j1":
            raise HTTPException(status_code=404)
        return job
    app = FastAPI()
    app.include_router(X.build_router(ready=ready, own_job=own, job_dir=lambda e, j: folder, client_ip=lambda r: "198.51.100.7", log=lambda **k: None))
    return TestClient(app), folder


def test_the_cost_page(X, tmp_path):
    c, folder = client(X, tmp_path)
    a = c.get("/api/assess/j1/cost").json()
    b = c.post("/api/assess/j1/cost", json={"answers": {"day_income": 1000}}).json()
    assert not a["known"] and b["known"] and b["year"]["mean"] > 0 and "money" not in b
    assert c.post("/api/assess/j1/cost", json={"answers": {"hours": "many"}}).status_code == 422 and c.get("/api/assess/j2/cost").status_code == 404
    seen = {}

    def run(cmd, **k):
        seen.update(cmd=cmd, env=k["env"])
        open(cmd[3], "wb").write(b"x")
        return type("R", (), {"returncode": 0, "stderr": b""})
    name = X.cost_deck(folder, {"customer": "Example Bank; rm"}, "pt", "a@example.org", run=run)
    assert name == "Answers_Example-Bank-rm_C-BIQ.pptx" and seen["env"]["DECK_LANG"] == "pt" and seen["cmd"][0] == "node"


def test_the_first_touch_is_the_alarm_and_nobody_learns_which_baits_exist(X, tmp_path, monkeypatch):
    c, _f = client(X, tmp_path)
    mails = []
    monkeypatch.setattr("app.notify.fire_and_forget", lambda fn, *a: mails.append(a))
    i = c.post("/api/bait", json={"kind": "key", "name": "file server"}).json()["id"]
    url = c.get("/api/bait").json()["baits"][0]["url"]
    text = c.get("/api/bait/%s/file" % i).text
    assert url in text
    real, fake = c.get(url.replace(X.SITE, "")), c.get("/t/" + "A" * 32)
    assert (real.status_code, real.text) == (fake.status_code, fake.text) == (403, "access denied")
    c.post(url.replace(X.SITE, ""))
    assert len(mails) == 1 and mails[0][2] == ["a@example.org"] and "198.51.100.7" in mails[0][1], "one mail an hour, both touches on the page"
    assert len(c.get("/api/bait").json()["baits"][0]["touches"]) == 2
    assert c.delete("/api/bait/" + i).json()["ok"] and c.get("/api/bait").json()["baits"] == [] and c.post("/api/bait", json={"kind": "virus"}).status_code == 422


def test_the_false_login_page_sends_no_password(X):
    _n, _k, page = X.bait_file({"kind": "page", "token": "T" * 32})
    assert "type=\"password\"" in page and " name=" not in page.replace("<meta name=", ""), "a field without a name is never sent"


def test_a_bait_belongs_to_one_person(X, tmp_path):
    who = ["a@example.org"]
    c, _f = client(X, tmp_path, who)
    i = c.post("/api/bait", json={"kind": "page"}).json()["id"]
    who[0] = "b@example.org"
    assert c.get("/api/bait").json()["baits"] == [] and c.get("/api/bait/%s/file" % i).status_code == 404 and c.delete("/api/bait/" + i).status_code == 404
    who[0] = ""
    assert c.get("/api/bait").status_code == 401 and c.post("/api/bait", json={"kind": "key"}).status_code == 401


def test_the_weekly_letter_says_only_what_is_new_and_proven(X, tmp_path, monkeypatch):
    import radar
    c, folder = client(X, tmp_path)
    monkeypatch.setattr(radar, "top", lambda: [])
    monkeypatch.setattr("app.leaks.stop_reason", lambda *a: "")
    assert c.post("/api/assess/j1/weekly", json={"on": True}).json() == {"on": True} and c.get("/api/assess/j1/weekly").json()["on"]
    now = time.time() + 8 * 86400
    day = time.strftime("%Y-%m-%d", time.gmtime(now - 86400))
    page = "On %s hackers attacked Newcase Bank and moved money away from accounts." % day
    row = {"day": day, "country": "AO", "who": "Newcase Bank", "what": "Hackers moved money away", "url": "https://news.example/1", "quote": "hackers attacked Newcase Bank and moved money away"}
    ans = {"data": {"cases": [row, dict(row, who="Invented Bank", quote="nobody wrote this sentence")]}, "seen": [{"url": "https://news.example/1", "title": "x", "text": page}]}
    sent = []
    go = lambda yes: X.tick(lambda e, j: folder, ask=lambda q: ans, yes=yes, send=lambda *a: sent.append(a), now=now)      # noqa: E731
    assert X.tick(lambda e, j: folder, ask=lambda q: 1 / 0) == "", "not before a week is over"
    assert go(lambda *a: {"c0": 0.95}) == "sent" and "Newcase Bank" in sent[0][2] and "Invented" not in sent[0][2] and "https://news.example/1" in sent[0][2]
    X._q("UPDATE weekly SET last=0")
    assert go(lambda *a: {"c0": 0.95}) == "nothing new" and len(sent) == 1, "the same case is told once, and nothing new means no letter"
    X._q("UPDATE weekly SET last=0, seen='[]'")
    assert go(lambda *a: {"c0": 0.1}) == "nothing new", "the judge says it does not concern them"
    monkeypatch.setattr("app.leaks.stop_reason", lambda *a: "under attack")
    X._q("UPDATE weekly SET last=0, seen='[]'")
    assert go(lambda *a: {}) == "stopped"


def test_everything_is_wired():
    src = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()                             # noqa: E731
    run, main, ship = src("webapp", "backend", "app", "deep", "runner.py"), src("webapp", "backend", "app", "main.py"), src("ship.py")
    assert "extras.tick(dir_of)" in run and "groupfacts.renew()" in run and "countrynews.nearby)(s[\"country\"])" in run and "extras.build_router(ready=_require_ready" in main
    assert all('"scripts/%s"' % f in ship for f in ("groupfacts.py", "group_facts.json", "countrynews.py", "duties.py"))


# ---------------------------------------------------------------- a customer's language and a customer's law (1 January 2027)
NAMES_OK = re.compile(r"^(S4BIZ|RSA-\d+|API|SSH|Web|IPsec.*|Trojan Empire|Example Issuing CA|[\w.-]+:\d+|(NIST|CA/B|PCI|BSI|DORA).*)$")


@pytest.mark.parametrize("lang", ["pt", "de", "ru"])
def test_no_english_sentence_is_left_in_the_quantum_deck(tmp_path, lang):
    """The bank in Angola got this deck with Portuguese severities and English sentences: the builder cut the text before it looked into the dictionary."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not here")
    miss, src = tmp_path / "miss.json", tmp_path / "q.json"
    d = json.load(open(os.path.join(SCRIPTS, "..", "sample", "quantum.sample.json"), encoding="utf-8"))
    from report5 import rules
    d["top10"][0]["fix"] = max((c["fix"] for c in rules.CHECKS.values()), key=len)          # the longest one has to be shortened: translated first, or never
    src.write_text(json.dumps(d), encoding="utf-8")
    env = dict(os.environ, DECK_LANG=lang, DECK_I18N_AUDIT="1", DECK_I18N_AUDIT_OUT=str(miss))
    r = subprocess.run(["node", os.path.join(SCRIPTS, "build_quantum_deck.js"), str(src), str(tmp_path / "q.pptx")], capture_output=True, env=env, timeout=90)
    if b"Cannot find module" in r.stderr:
        pytest.skip("pptxgenjs not resolvable here (the gate image sets NODE_PATH)")
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[:300]
    pack = json.load(open(os.path.join(SCRIPTS, "i18n", lang + ".json"), encoding="utf-8"))
    done = set(pack["strings"].values())
    left = [x["s"] for x in json.load(open(miss, encoding="utf-8"))] if miss.exists() else []
    cutoff = [s for s in left if s.endswith("\u2026") and any(k.startswith(s[:-1]) for k in pack["strings"])]
    assert cutoff == [], "shortened before it was translated"
    english = [s for s in left if s not in done and not NAMES_OK.match(s) and re.search(r"\b(the|and|with|without|from|longer|still|uses|offers|days|key)\b", s)]
    assert english == [], "these sentences have no translation in %s" % lang


def test_a_law_stands_only_where_it_applies():
    from report5 import build
    src = json.load(open(os.path.join(SCRIPTS, "..", "sample", "quantum_input.sample.json"), encoding="utf-8"))
    q = lambda cc: build.build(dict(src, target={"company": "x", "country": cc}, identity={}), now=datetime.date(2027, 1, 1))      # noqa: E731
    ao, de, ng = q("AO"), q("DE"), q("NG")
    txt = lambda d: " | ".join([r["regulation"] for r in d["compliance"]] + [c["label"] for c in d["clock"]] + [x for f in d["findings"] for x in f["regulation"]])      # noqa: E731
    assert "Aviso 8/20" in txt(ao) and "9/26" in txt(ao) and not re.search(r"NIS2|DORA|GDPR|BSI|EU ", txt(ao))
    assert "NIS2" in txt(de) and "BSI" in txt(de) and "Aviso" not in txt(de) and not ao["law_unknown"] and not de["law_unknown"]
    assert ng["law_unknown"] and not re.search(r"NIS2|GDPR|Aviso", txt(ng))
    assert duties.fits("GDPR Art. 32", ["AO", "NL"]) and not duties.fits("GDPR Art. 32", ["AO"]) and duties.fits("NIS2 Art. 21", []) and not duties.fits("BSI TR-02102", ["FR"])


def test_portuguese_says_servidor():
    for f in (("i18n", "pt.json"), ("geopol_html", "i18n", "pt.json")):
        assert not re.search("anfitri", open(os.path.join(SCRIPTS, *f), encoding="utf-8").read(), re.I)
    sys.path.insert(0, os.path.join(SCRIPTS, "i18n"))
    import i18n
    assert i18n.t("Expired TLS certificate (7 hosts)", "pt") == "Certificado TLS expirado (7 servidores)"
    assert i18n.t("Names of internal admin consoles are published in certificates (6 names)", "pt").endswith("(6 nomes)")


def test_two_languages_of_one_company_use_the_same_research(tmp_path):
    from app.deep import runner
    real = {"data": {"numbers": [{"key": "profit"}]}, "seen": [{"url": "https://a.example"}]}
    empty = {"data": {"taken": []}, "seen": [{"url": "https://a.example"}]}

    def run(name, age=60, **state):
        d = tmp_path / name / "deep"
        d.mkdir(parents=True)
        p = d / "state.json"
        p.write_text(json.dumps(dict({"domain": "bank.example", "country": "AO", "lang": "pt", "web": {"money": real, "taken": empty, "cases": real}}, **state)), encoding="utf-8")
        os.utime(p, (time.time() - age,) * 2)
    run("pt")
    run("other", domain="other.example")
    run("old", age=40 * 86400, country="NG")
    me = tmp_path / "en"
    me.mkdir()
    get = lambda *a: set(runner.same_research(me, *a))                                                 # noqa: E731
    assert get("bank.example", "AO", "en") == {"money"}, "the empty answer is asked again, and a case is a sentence in Portuguese"
    assert get("bank.example", "AO", "pt") == {"money", "cases"}
    assert get("bank.example", "NG", "en") == get("", "AO", "en") == set() and runner.same_research(tmp_path / "pt", "bank.example", "AO", "pt") == {}


def test_the_export_holds_sentences_and_no_program_text():
    import findings_export
    d = findings_export.document({"findings": [{"id": "C1", "sev": "HIGH", "title": "x", "rem": [{"tag": "COLT", "title": "Take it off", "body": "Use ZTNA."}, "Look at the log"]}]})
    assert d["findings"][0]["fix"] == ["Take it off: Use ZTNA.", "Look at the log"] and "COLT" not in json.dumps(d)

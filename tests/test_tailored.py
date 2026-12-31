"""GEOPOL and C-BIQ have to be about THIS company in THIS country, and the attack check has to know a machine from a person.

31 Dec 2026: a bank in Angola got the same four groups, points and sentences as a factory in Germany, prices for servers in Nigeria, and
"10,000 Monte-Carlo runs" that nobody had made. All companies, names and addresses here are invented; the cases are public news."""
import datetime
import json
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
sys.path.insert(0, SCRIPTS)
import attackcheck as K  # noqa: E402
import attacked  # noqa: E402
import losses  # noqa: E402
import threats  # noqa: E402

DAY = datetime.date(2026, 12, 31)


@pytest.fixture(autouse=True)
def quiet(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAK_LISTS", str(tmp_path / "lists"))
    monkeypatch.setenv("SHIP_GATES_OFFLINE", "1")
    monkeypatch.delenv("THREAT_CONTEXT", raising=False)


def fj(country="AO", *findings, ask=()):
    out = [{"id": i, "sev": sev, "ft": ft, "title": ft, "observed": [{"address": a, "port": 443, "cc": cc} for a, cc in hosts]} for i, sev, ft, hosts in findings]
    cards = [{"id": i, "sev": sev, "ft": ft, "country": cc, "title": ft, "evidence": [h + ":443"]} for i, sev, ft, cc, h in ask]
    return {"target": {"company": "Example Bank", "country": country, "owned": {"owner_cards": cards}}, "identity": {"seed_country": country}, "findings": out}


def geo(d, sector="finance", **k):
    return threats.build(d, sector, today=DAY, ctx=k.pop("ctx", {}), acts=k.pop("acts", {}), **k)


def names(g):
    return [a["name"] for a in g["actors"]]


VPN_NG = ("H1", "HIGH", "vpn_appliance", [("192.0.2.1", "NG")])


# ---------------------------------------------------------------- GEOPOL
def test_a_bank_in_angola_and_a_factory_in_germany_get_different_groups():
    ao, de = geo(fj("AO", VPN_NG)), geo(fj("DE", ("H1", "HIGH", "vpn_appliance", [("192.0.2.1", "DE")])), "manufacturing")
    assert "TERMINAL, Linha de Comando" in names(ao) and "CL-CRI-1014" in names(ao)
    assert not {"APT28", "NoName057(16)", "Akira", "APT41", "Sandworm"} & set(names(ao))
    assert {"Akira", "NoName057(16)"} <= set(names(de)) and not {"TERMINAL, Linha de Comando", "CL-CRI-1014"} & set(names(de))
    assert next(x["why"] for x in ao["left"] if x["name"] == "NoName057(16)").startswith("It works in other parts of the world")
    assert all(x["why"] for x in ao["left"]) and {"APT28", "Akira"} <= {x["name"] for x in ao["left"]}


def test_every_point_has_a_reason():
    g = geo(fj("AO", VPN_NG, ask=[("Q1", "CRITICAL", "control_plane", "AO", "192.0.2.9")]), acts={"qilin": 7})
    q = next(a for a in g["actors"] if a["name"] == "Qilin")
    assert q["points"] == {"place": 1, "trade": 1, "door": 2, "fresh": 1, "sum": 5} and q["tier"] == "MEDIUM" and q["hosts"] == ["192.0.2.9:443"] and q["posts"] == 7
    open_here = geo(fj("AO", ("H1", "HIGH", "vpn_appliance", [("192.0.2.1", "AO")])))
    assert next(a for a in open_here["actors"] if a["name"] == "Qilin")["points"]["door"] == 3
    assert threats.score({"id": "x", "countries": [], "regions": [], "sectors": [], "ways": [], "last": ""}, "AO", "finance", {}, [], DAY)["fresh"] == 0, "no list of posts = we do not know that it is active"
    assert next(a for a in geo(fj("AO", VPN_NG))["actors"] if a["name"] == "Qilin")["points"]["door"] == 1, "a server in another country is one point, not three"
    broken = next(a for a in g["actors"] if a["name"] == "OPERA1ER")
    assert broken["points"]["sum"] == broken["points"]["place"] + broken["points"]["trade"] + broken["points"]["door"] - 2


def test_the_countries_stand_apart():
    g = geo(fj("AO", ("C1", "CRITICAL", "vuln_tagged", [("192.0.2.1", "NG"), ("192.0.2.2", "ZA")]), ("M1", "MEDIUM", "expired_tls", [("192.0.2.3", "AO")])))
    assert [f["id"] for f in g["here"]["findings"]] == ["M1"], "what stands in Nigeria is not a finding of Angola"
    assert [(o["cc"], o["critical"], o["hosts"]) for o in g["others"]] == [("NG", 1, ["192.0.2.1:443"]), ("ZA", 1, ["192.0.2.2:443"])]
    one = geo(fj("", ("C1", "CRITICAL", "vuln_tagged", [("192.0.2.1", "NG"), ("192.0.2.2", "ZA")])))
    assert one["others"] == [] and one["here"]["findings"][0]["hosts"] == ["192.0.2.1:443", "192.0.2.2:443"], "without a country the whole company is one view"


def test_the_nearest_case_comes_first_and_a_claim_is_marked():
    ctx = {"cases": [{"day": "2026-08-12", "cc": "NG", "sector": "finance", "who": "Example Bank Nigeria", "what": "x", "src": "court", "own": True}]}
    c = geo(fj("AO"), ctx=ctx)["cases"]
    assert c[0]["own"] and c[1]["cc"] in ("PT", "AO") and any(x["claim"] for x in c)
    assert all(x["cc"] in ("AO", "PT", "NG") for x in c[:6])


def test_the_library_is_public_and_complete():
    lib = threats.library()
    ids = {g["id"] for g in lib["groups"]}
    for c in lib["cases"]:
        assert c["url"].startswith("https://") and c["src"] and threats._age(c["day"], DAY) < 5000, c
    for g in lib["groups"]:
        assert len(g["stops"]) == 3 and g["does"].endswith(".") and set(g["ways"]) <= set(threats.WAY_NAME), g["id"]
        assert g["url"].startswith("https://") and "\u2014" not in json.dumps(g, ensure_ascii=False)
    assert {c["group"] for c in lib["cases"] if c.get("group")} - ids == {"alphv"}, "a group that no longer works keeps its cases only"
    assert not any("ransomware.live" in x["url"] or "privtools" in x["url"] for x in lib["cases"] + lib["groups"]), "their terms forbid commercial use without a written yes"


def test_what_one_research_found_helps_the_next_company_but_never_shows_the_customer():
    threats.remember([{"day": "2026-11-02", "who": "Other Bank", "cc": "AO", "sector": "finance", "what": "w", "src": "s"}, {"day": "2026-11-03", "who": "Example Bank", "cc": "AO", "sector": "finance", "own": True}], "AO", "finance")
    assert [c["who"] for c in threats.recall("AO", "finance")] == ["Other Bank"] and threats.recall("DE", "finance") == []


# ---------------------------------------------------------------- C-BIQ
MONEY = {"money": {"currency": "USD", "total_assets": 2e8, "own_funds": 5e7, "cash": 6e7}}


def test_the_years_are_really_rolled(monkeypatch):
    c = losses.build(fj("AO", VPN_NG), "finance", MONEY)
    assert c == losses.build(fj("AO", VPN_NG), "finance", MONEY), "same input, same report"
    n = []
    real = losses.roll
    monkeypatch.setattr(losses, "roll", lambda *a, **k: n.append(a[2] if len(a) > 2 else losses.RUNS) or real(*a, **k))
    losses.build(fj("AO", VPN_NG), "finance", MONEY)
    assert len(n) >= 6 and set(n) == {losses.RUNS} and losses.RUNS == 10000
    v = losses.roll({"theft": (0.1, (100.0, 200.0, 900.0))}, "x", 10000)
    assert len(v) == 10000 and abs(losses.mean(v) - 0.1 * (100 + 800 + 900) / 6) < 4 and 0.89 < sum(x == 0 for x in v) / 10000 < 0.92
    assert c["curve"]["before"] == sorted(c["curve"]["before"], reverse=True) and c["year"]["after"] < c["year"]["mean"] < c["year"]["p95"] < c["year"]["p99"]


def test_a_small_bank_is_not_told_the_price_of_a_big_one():
    c = losses.build(fj("AO", VPN_NG), "finance", MONEY)
    assert c["known"] and c["worst"]["cost"] <= 0.2 * 6e7 and c["worst"]["ofFunds"] < 25 and c["year"]["mean"] < 1e6
    poor = losses.build(fj("AO", VPN_NG), "finance", {"money": dict(MONEY["money"], cash=1e7)})
    assert poor["worst"]["cost"] == 2e6, "nobody can steal more than is there"
    big = losses.build(fj("AO", VPN_NG), "finance", {"money": dict(MONEY["money"], total_assets=2e11)})
    assert big["year"]["mean"] > 50 * c["year"]["mean"]


def test_servers_of_other_countries_have_no_price():
    a, b = losses.build(fj("AO"), "finance", MONEY), losses.build(fj("AO", VPN_NG, ("C1", "CRITICAL", "vuln_tagged", [("192.0.2.1", "NG")])), "finance", MONEY)
    assert a["year"] == b["year"] and b["priced"]["findings"] == [] and b["others"][0]["cc"] == "NG"
    here = losses.build(fj("AO", ("C1", "CRITICAL", "vuln_tagged", [("192.0.2.1", "AO")])), "finance", MONEY)
    ask = losses.build(fj("AO", ask=[("Q1", "CRITICAL", "vuln_tagged", "AO", "192.0.2.1")]), "finance", MONEY)
    assert a["year"]["mean"] < ask["year"]["mean"] < here["year"]["mean"], "an open question counts less than a finding"


def test_no_published_number_no_money():
    c = losses.build(fj("AO", VPN_NG), "finance", {})
    assert not c["known"] and c["worst"]["cost"] <= 0.1 and c["worst"]["ofFunds"] is None


def test_the_decks_say_nothing_that_was_not_done():
    src = ""
    for f in ("build_cbiq_deck.js", "build_geopol_deck.js", "run_assessment.py"):
        with open(os.path.join(SCRIPTS, f), encoding="utf-8") as fh:
            src += fh.read()
    for old in ("[3, 9, 17, 22, 19, 13", "[97,66,44,25,11]", "REAL_INCIDENTS", "CBIQ_DEF", "DACH", "Qilin"):
        assert old not in src, old


# ---------------------------------------------------------------- under attack: from outside
def test_nothing_found_is_not_the_same_as_not_looked(tmp_path):
    d = fj("AO", VPN_NG)
    assert {r["key"]: r["state"] for r in attacked.signs(d)["rows"]}["attacks"] == "open"
    text = "\n".join("203.0.113.%d" % (i % 250) for i in range(1500)) + "\n192.0.2.1\n"
    r = {x["key"]: x for x in attacked.signs(d, get=lambda u: text)["rows"]}
    assert r["attacks"]["state"] == "look" and r["attacks"]["found"] == ["192.0.2.1"]
    os.remove(attacked._file())
    assert attacked.on_list(["192.0.2.1"], get=lambda u: "<html>error</html>") == ([], ""), "an error page is not a list"
    d["outlook"] = {"history": {"checked": 3, "rows": [{"host": "192.0.2.1:443", "kind": "maintenance", "day": "2026-12-01"}]}, "panels": ["192.0.2.1:8443 ARTEX"], "lookalikes": {"asked": 9, "rows": [{"name": "examp1ebank.example", "mail": True, "parked": False}]}}
    r = {x["key"]: x["state"] for x in attacked.signs(d)["rows"]}
    assert (r["gone"], r["panel"], r["names"]) == ("look", "look", "look")
    assert attacked.panels({"192.0.2.1": [{"port": 8443, "http": {"title": "ARTEX login"}}, {"port": 443, "http": {"title": "Vertex Bank"}}]}) == ["192.0.2.1:8443 ARTEX"]


# ---------------------------------------------------------------- under attack: the own log
def clf(t, ip, path, st=404, ua="Mozilla/5.0", m="GET"):
    d = datetime.datetime(2026, 9, 18, 23, 0, 0) + datetime.timedelta(seconds=t)
    return '%s - - [%s +0000] "%s %s HTTP/1.1" %d 12 "-" "%s"' % (ip, d.strftime("%d/%b/%Y:%H:%M:%S"), m, path, st, ua)


def people(n=400):
    rnd = random.Random(1)
    return [clf(rnd.random() * 3600, "192.0.2.%d" % rnd.randint(1, 60), rnd.choice(["/", "/about", "/login", "/news/%d" % rnd.randint(1, 9), "/style.css", "/favicon.ico"]), rnd.choice([200] * 9 + [404])) for _ in range(n)]


def verdict(rows):
    r = K.check("\n".join(rows))
    return r["verdict"], {s["key"] for s in r["signs"]}


def test_a_normal_day_is_clean():
    assert verdict(people()) == ("clean", set())
    busy = [clf(i * 0.5, "192.0.2.7", "/shop/item-%d" % i, 200) for i in range(120)]
    assert verdict(people() + busy)[0] == "clean", "a fast reader or a search engine that finds its pages is no attack"


def test_the_night_we_saw_ourselves_one_sender_behind_many_addresses():
    keys = ["/.env", "/.git/config", "/.aws/credentials", "/api/.env", "/backup.sql", "/config.json"]
    night = [clf(i * 2.8, "203.0.%d.%d" % (i % 200, i % 250), keys[i % 6] + ("" if i < 6 else "?%d" % i) if i % 2 else "/old/%d.php" % i, 404, "curl/8.5") for i in range(800)]
    v, s = verdict(people() + night)
    assert v == "attack" and {"mask", "keys"} <= s


def test_an_ai_agent_is_known_by_its_behaviour_and_by_its_name():
    wide = [clf(i, "203.0.113.5", "/api/v%d/x%d" % (i % 3, i), 404) for i in range(50)]
    ladder = [clf(70 + i * 3, "203.0.113.5", "/search?q=1'+union+select+%d" % i, 500) for i in range(12)]
    v, s = verdict(people() + wide + ladder)
    assert v == "agent" and {"variety", "ladder"} <= s
    assert verdict(people() + wide)[0] == "attack", "many pages alone can be any scanner"
    assert verdict(people() + [clf(5, "203.0.113.6", "/", 200, "artex-enrich/1.2")])[0] == "agent"


def test_password_guessing_and_a_file_that_was_handed_out():
    v, s = verdict(people() + [clf(i * 1.0, "203.0.113.%d" % (i % 9), "/auth/login", 401, "python-requests/2", "POST") for i in range(90)])
    assert v == "attack" and "guess" in s
    r = K.check("\n".join(people() + [clf(i, "203.0.113.9", p, 200 if p == "/.env" else 404) for i, p in enumerate(["/.env", "/.git/config", "/.npmrc"])]))
    assert r["verdict"] == "scan" and r["answered"] == ["/.env"]


def test_other_forms_of_logs_and_what_can_not_be_read():
    js = [json.dumps({"ts": 1797000000 + i, "ip": "203.0.113.5", "path": "/p%d" % i, "status": 404, "ua": "x"}) for i in range(40)]
    assert verdict(js)[0] == "attack"
    iis = ["#Fields: date time c-ip cs-method cs-uri-stem cs-uri-query sc-status cs(User-Agent)"] + ["2026-12-30 10:00:%02d 203.0.113.5 GET /p%d - 404 Mozilla/5.0" % (i, i) for i in range(40)]
    assert verdict(iis)[0] == "attack"
    for junk in ("", "hello\nworld\n" * 50, "\x00\x01" * 500, '{"a": 1}\n' * 9, "[" * 5000):
        assert K.check(junk)["verdict"] == "unread"


def test_the_check_only_reads():
    with open(os.path.join(SCRIPTS, "attackcheck.py"), encoding="utf-8") as fh:
        src = fh.read()
    assert not any(w in src for w in ("import requests", "urllib", "socket", "open(", "subprocess")), "it stores nothing, sends nothing, asks nobody"


# ---------------------------------------------------------------- the deep research
def test_only_a_case_and_a_number_with_a_sentence_count(monkeypatch):
    monkeypatch.syspath_prepend(os.path.join(ROOT, "webapp", "backend"))
    from app.deep import research as Q
    page = {"url": "https://news.example/a", "text": "On 12 August 2026 Example Bank Nigeria lost 1.3 billion naira through its business app, court papers say. Its total assets are US$ 214,17 million."}
    case = {"day": "2026-08-12", "country": "NG", "who": "Example Bank Nigeria", "what": "Money left through the app", "quote": "Example Bank Nigeria lost 1.3 billion naira through its business app", "loss_usd": 0}
    a = {"cases": {"data": {"cases": [case, dict(case, quote="this sentence stands nowhere at all"), dict(case, day="2031-01-01", who="Example Bank"), dict(case, who="Ghost Bank", day="2026-08-13")]}, "seen": [page]},
         "money": {"data": {"currency": "USD", "unit": "Example Bank Angola", "asof": "2026-06-30", "numbers": [{"key": "total_assets", "value": 214170000, "quote": "total assets are US$ 214,17 million"}, {"key": "profit", "value": 99, "quote": "total assets are US$ 214,17 million"}]}, "seen": [page]}}
    r = Q.threat_context(a, "Example Bank", "examplebank.com", "finance", "2026-12-31", lambda n: "Example" in n)
    assert [c["who"] for c in r["cases"]] == ["Example Bank Nigeria"] and r["cases"][0]["own"] and r["thrown"] == 4
    assert r["money"]["total_assets"] == 214170000 and "profit" not in r["money"] and r["money"]["source"] == "news.example"
    assert Q.threat_context({}, "x", "", "", "2026-12-31") == {"cases": [], "money": {}, "thrown": 0}


# ---------------------------------------------------------------- the page
def test_the_door_of_the_check_needs_a_login_and_forgets_the_file(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    monkeypatch.syspath_prepend(os.path.join(ROOT, "webapp", "backend"))
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app, base_url="https://herkos.net")
    assert c.post("/api/attack-check", content=b"x").status_code == 401
    monkeypatch.setattr(main, "_require_ready", lambda r: "a@example.invalid")
    logged = []
    monkeypatch.setattr(main, "_log", lambda **k: logged.append(k))
    import gzip
    body = "\n".join(people() + [clf(5, "203.0.113.6", "/", 200, "artex-enrich/1.2")]).encode()
    for b in (body, gzip.compress(body)):
        r = c.post("/api/attack-check", content=b)
        assert r.status_code == 200 and r.json()["verdict"] == "agent"
    assert "203.0.113.6" not in json.dumps(logged) and logged[-1]["evt"] == "attack_check"
    assert c.post("/api/attack-check", content=b"").status_code == 422 and c.post("/api/attack-check", content=b"\x1f\x8bbroken").status_code == 422

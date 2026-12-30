"""The alarm watch over big companies. All companies here are invented, nothing asks the internet."""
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


def iso(t, f="%Y-%m-%dT%H:%M:%SZ"):
    import time
    return time.strftime(f, time.gmtime(t))


@pytest.fixture()
def S(C, monkeypatch):
    from app import leaks, notify, sentinel
    for f in ("both", "telegram", "email", "telegram_document"):
        monkeypatch.setattr(notify, f, lambda *a, **k: True)
    monkeypatch.setattr(leaks, "_get", lambda *a, **k: pytest.fail("the internet was asked"))
    monkeypatch.setattr(sentinel, "_get", lambda *a, **k: pytest.fail("the internet was asked"))
    monkeypatch.setattr(sentinel, "exposures", lambda *a: 0)
    db = sentinel._db()
    for r in (("Q1", "Volta Strom S.A.", "voltastrom.example", "PL", 9000), ("Q2", "VSE", "vse-energie.example", "PL", 7000), ("Q3", "Acme Banco", "acmebanco.example", "AO", 0),
              ("Q4", "Kiosk", "kiosk.example", "DE", 500)):
        db.run("INSERT INTO sn_company VALUES (?,?,?,?,?,?)", *r, NOW)
    for cc in sentinel.LANDS:
        sentinel.meta("land:" + cc, NOW)
    return sentinel


def world(S, news=(), posts=(), breaches=(), fakes=(), phish=None, down=(), born=None, asked=None):
    from app import leaks
    born = born or {}

    def get(url, stream=False, timeout=0):
        if url in down:
            raise OSError("down")
        if asked is not None:
            asked.append(url)
        if url.startswith(S.NEWBORN):
            if url.endswith("manifest.json"):
                return {"days": [{"date": iso(NOW - i * DAY, "%Y-%m-%d")} for i in range(91)]}
            return ["name%d.example.net" % i for i in range(1000)] + born.get(url[-14:-4], [])
        return {S.GDELT: {"articles": [{"title": t, "url": "https://%s/x" % who, "domain": who, "seendate": iso(NOW - 3600, "%Y%m%dT%H%M%SZ")} for t, who in news]},
                leaks.POSTS: {"posts": [{"group_name": "somegroup", "post_title": t, "discovered": iso(NOW - DAY)} for t in posts]},
                leaks.BREACHES: [{"Name": n, "Title": n, "Domain": d, "AddedDate": iso(NOW - 2 * DAY)} for n, d in breaches],
                leaks.FAKES: [ln for h, t in fakes for ln in ('"DomainAddress": "%s",' % h, '"InsertDate": "%s",' % iso(t), '"DeleteDate": null')],
                S.PHISH: ["name%d.example.org" % i for i in range(1200)] + list(phish or [])}[url]
    return get


def go(S, yes=0.99, now=NOW, told=(True, True), **kw):
    red = []

    def send(c, why, page, now, tg=True, mail=True):
        red.append((c["name"], why, page, tg, mail))
        return told
    S.work(now=now, get=world(S, **kw), yes=lambda st, q: {} if yes is None else {"q": yes(st) if callable(yes) else yes}, send=send, tell=lambda b: None, resolve=lambda h: False, make=lambda d: [])
    return red


def wave(n, name="voltastrom", start=NOW - 5 * DAY):
    return [("%s-pay%d.shop" % (name, i), start + i * 600) for i in range(n)]


# ------------------------------------------------- whose name is it
@pytest.mark.parametrize("host,want", [("voltastrom-pay.shop", "Q1"), ("volta-strom.cfd", "Q1"), ("login.voltastrom.top", "Q1"), ("vse-faktury.shop", "Q2"), ("vsenergy.shop", None),
                                       ("www.voltastrom.example", None), ("voltastromer.shop", None), ("acme-banco.site", "Q3"), ("", None)])
def test_a_fake_site_carries_the_name_as_a_word(S, host, want):
    assert S.index().of_host(host) == want


@pytest.mark.parametrize("title,want", [("Volta Strom hit by ransomware", ["Q1"]), ("VSE confirms cyberattack", ["Q2"]), ("We vse know hackers", []), ("Strom Volta attack", []), ("Attack on Acme Banco and VSE", ["Q2", "Q3"])])
def test_a_headline_names_a_company(S, title, want):
    assert sorted(S.index().of_title(title)) == want


def test_no_question_to_a_source_holds_a_company(S):
    from app import leaks
    asked = []
    get = world(S)
    S.work(now=NOW, get=lambda u, *a, **k: (asked.append(u), get(u))[1], yes=lambda s, q: {}, send=None, tell=lambda b: None, resolve=lambda h: False, make=lambda d: [])
    assert {u for u in asked if not u.startswith(S.NEWBORN)} == {S.GDELT, leaks.POSTS, leaks.BREACHES, leaks.FAKES, S.PHISH}
    assert not re.search("volta|vse|acme", " ".join(asked), re.I)


# ------------------------------------------------- red or not
def test_a_big_wave_of_fake_sites_is_red(S):
    red = go(S, fakes=wave(31) + [("voltastrom-old.shop", NOW - 20 * DAY)])
    assert [r[0] for r in red] == ["Volta Strom S.A."] and "wave of fake sites" in red[0][1][0]
    assert "31 new fake sites in 7 days, usually 0 a week" in red[0][2] and "does not show that its servers are open" in red[0][2]


@pytest.mark.parametrize("week,median,want", [(9, 0, False), (10, 0, True), (31, 0.5, True), (30, 8, False), (32, 8, True), (120, 110, False)])
def test_what_a_wave_is(S, week, median, want):
    assert S.is_wave(week, median) is want


def test_a_small_wave_is_a_warning(S):
    assert go(S, fakes=wave(12)) == []
    assert [(a["name"], a["level"]) for a in S.board()["alerts"]] == [("Volta Strom S.A.", "WARNING")]


def test_a_brand_with_fakes_every_week_is_no_news(S):
    assert go(S, fakes=[x for w in range(9) for x in wave(30, start=NOW - (7 * w + 6) * DAY)]) == [] and S.board()["alerts"] == []


PAPERS = [("Volta Strom hit by cyberattack", "a.example"), ("Hackers attack Volta Strom", "b.example"), ("Ransomware at Volta Strom", "c.example")]


def test_three_newspapers_are_red_two_are_a_warning(S):
    assert go(S, news=PAPERS[:2]) == [] and S.board()["alerts"][0]["level"] == "WARNING"
    red = go(S, news=PAPERS, now=NOW + 3700)
    assert len(red) == 1 and "3 newspapers" in red[0][1][0]


def test_one_paper_with_three_articles_is_one_paper(S):
    assert go(S, news=[(t, "a.example") for t, _ in PAPERS]) == []


def test_a_company_that_only_warns_is_not_attacked(S):
    assert go(S, yes=0.02, news=PAPERS) == [] and S.board()["alerts"] == []


def test_without_the_judge_three_headlines_are_not_enough(S):
    assert go(S, yes=None, news=PAPERS) == [] and S.board()["alerts"] == []
    assert go(S, yes=None, now=NOW + 3700, news=PAPERS + [("Cyberattack on Volta Strom %d" % i, "p%d.example" % i) for i in range(3)])


def test_a_claim_with_the_domain_is_red_and_stops_assessments(S):
    from app import leaks
    red = go(S, yes=None, posts=["data of mail.voltastrom.example"])
    assert len(red) == 1 and "criminal group" in red[0][1][0] and "can be a lie" in red[0][2]
    assert "under attack" in leaks.stop_reason("voltastrom.example")


def test_a_claim_with_a_similar_name_waits_for_the_judge(S):
    assert go(S, yes=None, posts=["Acme Banco"]) == []
    assert len(go(S, yes=0.95, now=NOW + 700)) == 1


def test_a_doubt_is_no_proof_and_is_asked_once(S):
    asked = []
    assert go(S, yes=lambda st: (asked.append(1), 0.5)[1], posts=["Acme Banco"]) == []
    assert go(S, yes=lambda st: (asked.append(1), 0.99)[1], now=NOW + 700) == [] and len(asked) == 1


def test_two_proven_signs_are_red_but_visible_products_and_names_are_not(S):
    def h(kind, who="", ok=1, age=1):
        return {"kind": kind, "who": who, "ok": ok, "day": NOW - age * DAY, "title": "x"}
    w = lambda *a: S.weigh(list(a), NOW)[0]          # noqa: E731
    assert w(h("exposure", "tested"), h("lookalike")) == "RED" and w(h("breach"), h("exposure", "product")) == "RED"
    assert w(h("exposure", "product"), h("lookalike")) == "WARNING" and w(h("exposure", "tested")) == "WARNING"
    assert w(h("breach"), h("lookalike", ok=0)) == "WARNING" and w(h("breach"), h("lookalike", age=20)) == "WARNING"
    assert w(h("news", "a", ok=-1)) == "" and w() == ""
    assert w(*[h("news", str(i), ok=0) for i in range(9)]) == "" and w(*[h("news", str(i), ok=-1) for i in range(6)]) == "RED"


# ------------------------------------------------- how it is told
def test_the_same_alarm_comes_once_and_a_new_sign_comes_again(S):
    assert len(go(S, fakes=wave(31))) == 1
    assert go(S, now=NOW + 700) == [] and go(S, now=NOW + DAY + 700, fakes=wave(31)) == []
    assert len(go(S, now=NOW + 3 * DAY, posts=["voltastrom.example"])) == 1


def test_a_channel_that_failed_is_tried_again_the_other_is_not(S):
    a = go(S, fakes=wave(31), told=(True, False))
    b = go(S, now=NOW + 700, told=(True, True))
    assert a[0][3:] == (True, True) and b[0][3:] == (False, True) and go(S, now=NOW + 1400) == []


def test_red_goes_to_telegram_and_email_as_red_alert(S, monkeypatch):
    from app import notify
    out = []
    monkeypatch.setattr(notify, "telegram", lambda text, reply_markup=None: (out.append(("tg", text, reply_markup)), True)[1])
    monkeypatch.setattr(notify, "telegram_document", lambda name, data, cap="": out.append(("doc", name, cap)))
    monkeypatch.setattr(notify, "email", lambda s, b, attachments=None: (out.append(("mail", s, attachments)), True)[1])
    S.work(now=NOW, get=world(S, fakes=wave(31)), yes=lambda s, q: {"q": 0.99}, tell=lambda b: None, resolve=lambda h: False, make=lambda d: [])
    kinds = {x[0]: x for x in out}
    assert "RED ALERT WARNING: Volta Strom S.A. (PL)" in kinds["tg"][1] and kinds["tg"][2], "without a button Telegram reads markdown and refuses names with _"
    assert "RED ALERT WARNING" in kinds["mail"][1] and kinds["mail"][2][0][0].endswith(".html") and kinds["doc"][1].endswith(".html")


def test_a_day_with_many_reds_ends_in_one_line(S, monkeypatch):
    db = S._db()
    for i in range(12):
        db.run("INSERT INTO sn_company VALUES (?,?,?,?,?,?)", "Z%d" % i, "Firma Nr%d" % i, "firma%d.example" % i, "DE", 1, NOW)
    assert len(go(S, yes=None, posts=["firma%d.example" % i for i in range(12)])) == S.RED_A_DAY
    assert go(S, now=NOW + 700) == [] and sum(a["level"] == "RED" for a in S.board()["alerts"]) == 12


def test_a_false_alarm_is_quiet_and_takes_the_mark_away(S):
    from app import leaks
    go(S, yes=None, posts=["voltastrom.example"])
    a = S.board()["alerts"][0]
    assert S.false_alarm(a["id"], "me") and leaks.stop_reason("voltastrom.example") == ""
    assert go(S, now=NOW + 15 * DAY, posts=["voltastrom.example again"]) == []


def test_the_digest_names_warnings_and_silent_sources(S):
    go(S, fakes=wave(12))
    S.meta("src:claim", {"ok": False, "at": NOW, "last": NOW - 5 * DAY})
    d = S.digest(NOW + 10, lambda b: None)
    assert "Volta Strom" in d and "wave of fake sites" in d and "NOT CHECKED for more than 3 days: claim" in d


def test_a_silent_source_stops_no_other_and_is_named(S):
    from app import leaks
    red = go(S, yes=None, down=(S.GDELT, leaks.FAKES), posts=["voltastrom.example"])
    assert len(red) == 1 and "not checked" in red[0][2]
    st = {s["name"]: s.get("ok") for s in S.board()["sources"]}
    assert st["news"] is False and st["fakes"] is False and st["claim"] is True


def test_the_text_for_the_company_holds_only_what_is_proven(S):
    h = [{"kind": k, "ok": ok, "who": "", "title": t, "url": "", "day": NOW} for k, ok, t in (("breach", 1, "PROVEN"), ("news", -1, "RUMOUR"))]
    page = S.report({"name": "V", "country": "PL", "domain": "v.example"}, "RED", [], h, NOW)
    letter = page[page.index("<pre>"):]
    assert "RUMOUR" in page and "PROVEN" in letter and "RUMOUR" not in letter


def test_the_report_escapes_what_strangers_wrote(S):
    red = go(S, yes=None, posts=["<script>alert(1)</script> voltastrom.example"])
    assert "<script>" not in red[0][2] and "&lt;script&gt;" in red[0][2]


# ------------------------------------------------- the lists without dates
def test_the_first_look_at_an_undated_list_is_no_alarm(S):
    old, new = ["voltastrom-a%d.top" % i for i in range(40)], ["voltastrom-b%d.top" % i for i in range(25)]
    assert go(S, phish=old) == [] and S.board()["alerts"] == []
    red = go(S, now=NOW + DAY + 10, phish=old + new)
    assert len(red) == 1 and "25 new fake sites" in red[0][2]


def born(week, usual=0):
    d = {iso(NOW - i * DAY, "%Y-%m-%d"): ["voltastrom-login%d-%d.shop" % (i, k) for k in range(usual)] + ["voltastrom-fans%d.club" % i] for i in range(1, 64)}
    for i in range(1, 8):
        d[iso(NOW - i * DAY, "%Y-%m-%d")] += ["voltastrom-pay%d-%d.top" % (i, k) for k in range(week)]
    return d


def loaded(S, **kw):
    ix, asked, n = S.index(), [], 0
    for _ in range(9):
        n = S.newborn(ix, world(S, asked=asked, **kw), NOW, 0)
    return n, asked


def test_a_wave_of_new_names_anywhere_in_the_world_is_seen(S):
    n, asked = loaded(S, born=born(4))
    assert n == 1 and "28 new names like a login or payment page registered in 7 days, usually 0 a week" in S._db().one("SELECT title FROM sn_hit")["title"]
    days = [u for u in asked if "/daily/" in u]
    assert len(days) == len(set(days)) == 63, "a closed day is loaded once"
    assert iso(NOW, "%Y-%m-%d") not in " ".join(days), "the open day is still growing"
    red = go(S, down=(S.PHISH,))
    assert len(red) == 1 and "smet.cz" in red[0][2]


def test_two_baits_in_a_quiet_week_are_a_warning_days_before_the_wave(S):
    d = born(0)
    d[iso(NOW - 2 * DAY, "%Y-%m-%d")] += ["voltastrom-ebok971071.cloud", "voltastrom-login.shop"]
    assert loaded(S, born=d)[0] == 1 and go(S, down=(S.PHISH,)) == []
    a = S.board()["alerts"][0]
    assert a["level"] == "WARNING" and a["kinds"] == ["lookalike"]
    assert S._db().one("SELECT COUNT(*) n FROM sn_name WHERE name LIKE '%fans%'")["n"] == 0


@pytest.mark.parametrize("host,want", [("volta-loginuser.help", 1), ("volta-ebok971071.cloud", 1), ("volta-lokalni382773818.click", 1), ("volta-paczki.pics", 1), ("bpost-colis.com", 1),
                                       ("volta-berlin.de", 0), ("voltafans.club", 0), ("volta2027.com", 1), ("payton-volta.com", 0)])
def test_what_a_bait_is(S, host, want):
    assert bool(S.TRAP.search(host)) is bool(want)


def test_new_names_every_week_are_no_wave_and_nothing_is_said_before_all_weeks_are_there(S):
    assert loaded(S, born=born(3, usual=2))[0] == 0 and not S._db().one("SELECT 1 x FROM sn_hit")
    S.meta("nb:done", [])
    assert S.newborn(S.index(), world(S, born=born(9)), NOW, 0) == 0


def test_new_lookalike_names_count_from_the_second_look(S):
    S._db().run("INSERT INTO lw_watch(id, org, company, names, domains, by, created) VALUES ('w','o','V','[]','[\"voltastrom.example\"]','me',1)")
    ix, alive = S.index(), {"v0ltastrom.example"}
    make = lambda d: ["v0ltastrom.example", "voltastrorn.example", "volta-strom.example", "voltastrom.example.net"]          # noqa: E731
    assert S.lookalikes(ix, NOW, lambda h: h in alive, make) == 0
    alive |= set(make(""))
    assert S.lookalikes(ix, NOW + DAY, lambda h: h in alive, make) == 1
    assert "3 new names that look like voltastrom.example" in S._db().one("SELECT title FROM sn_hit WHERE kind='lookalike'")["title"]


def test_the_name_maker_is_really_there():
    import dnstwist
    f = dnstwist.Fuzzer("voltastrom.example")
    f.generate()
    assert len(f.domains) > 500 and {"fuzzer", "domain"} <= set(next(iter(f.domains)))


# ------------------------------------------------- who is watched
def test_the_companies_come_from_wikidata_without_platforms(S):
    b = [{"c": {"value": "http://www.wikidata.org/entity/Q%d" % i}, "cLabel": {"value": n}, "web": {"value": w}, "emp": {"value": "5"}}
         for i, (n, w) in enumerate([("Nova Mina", "https://www.novamina.co.ao/en"), ("Shop", "https://facebook.com/shop"), ("Q99", "http://terra-gas.co.ao")], 70)]
    assert S.companies("AO", lambda u: {"results": {"bindings": b}}, NOW) == 2
    got = {r["name"]: r["domain"] for r in S._db().rows("SELECT * FROM sn_company WHERE seen=? AND id LIKE 'Q7%'", NOW)}
    assert got == {"Nova Mina": "novamina.co.ao", "Terra-Gas": "terra-gas.co.ao"}
    assert "AO" in S.LANDS and len(S.LANDS) == 33 and all(re.fullmatch(r"Q\d+", q) for q in S.LANDS.values())


def test_an_empty_answer_deletes_nobody(S):
    with pytest.raises(RuntimeError):
        S.companies("PL", lambda u: {"results": {"bindings": []}}, NOW + 99 * DAY)
    assert S._db().one("SELECT COUNT(*) n FROM sn_company WHERE country='PL'")["n"] == 2


def test_devices_are_asked_in_groups_and_only_the_own_name_counts(C, monkeypatch):
    from app import sentinel as S
    from app.campaign import notice
    radar, products = notice.engine()
    key = next(p.key for p in products.BY_KEY.values() if p.find and p.group in S.SERIOUS)
    monkeypatch.setattr(radar, "top", lambda: [{"cve": "CVE-2026-1", "key": key, "name": "Thing", "since": iso(NOW - 5 * DAY, "%Y-%m-%d"), "link": "https://v.example"}])
    monkeypatch.setattr(notice, "hit", lambda m, r, now: {"level": "product"})
    for i in range(60):
        S._db().run("INSERT INTO sn_company VALUES (?,?,?,?,?,?)", "Q%d" % i, "N%d" % i, "n%02d.example" % i, "DE", 100 - i, NOW)
    asked = []

    def get(path, q):
        asked.append(q["query"])
        return 200, {"matches": [{"hostnames": ["vpn.n01.example"]}, {"hostnames": ["evil-n02.example"]}]}
    S.exposures(S.index(), get, NOW)
    n = len(products.BY_KEY[key].find)
    assert len(asked) == 2 * n and asked[0].count(",") == 49
    assert [r["company"] for r in S._db().rows("SELECT DISTINCT company FROM sn_hit")] == ["Q1"]
    S.exposures(S.index(), get, NOW + 60)
    assert len(asked) == 2 * n, "the same question is not paid twice"


# ------------------------------------------------- wiring
def test_the_loop_starts_it_and_the_test_server_does_not(S, monkeypatch):
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "campaign", "worker.py"), encoding="utf-8").read()
    assert re.search(r'if _due\("sentinel", 600, now\):\n\s+_safe\("the alarm watch", sentinel_now\)', src) and re.search(r"def sentinel_now\(\):.*?sentinel\.tick\(\)", src, re.S)
    ran = []
    monkeypatch.setattr(S, "work", lambda: ran.append(1))
    monkeypatch.setenv("SENTINEL", "0")
    assert S.tick() is False and not ran
    monkeypatch.setenv("SENTINEL", "1")
    assert S.tick() is True
    S._t["t"].join(30)
    assert ran == [1]
    gate = open(os.path.join(ROOT, "stagegate.py"), encoding="utf-8").read()
    assert "SENTINEL=0" in gate and gate.index("base64 -d > /opt/colt-stack/assess-bot/.env") < gate.index("SENTINEL=0")


def test_only_our_house_sees_the_alarms(S):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import leaks
    go(S, yes=None, posts=["voltastrom.example"])
    who = {"u": "a@s4biz.io"}
    app = FastAPI()
    app.include_router(leaks.build_router(view=lambda: who["u"], work=lambda: who["u"]))
    c = TestClient(app)
    d = c.get("/api/leaks/red").json()
    assert d["companies"] == 4 and json.dumps(d).count("Volta") == 1
    i = d["alerts"][0]["id"]
    r = c.get("/api/leaks/red/" + i)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and "RED ALERT" in r.text
    who["u"] = "b@other.example"
    assert c.get("/api/leaks/red").json()["alerts"] == [] and c.get("/api/leaks/red/" + i).status_code == 404 and c.post("/api/leaks/red/%s/false" % i).status_code == 404

"""Mail reputation. No list and no name server is asked here: the name system is a dictionary, every company is invented."""
import json
import os
import re
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests"), os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
NOW = 1798800000.0
OWN, OLD, WEB, HOSTER = "9.9.1.10", "9.9.1.11", "9.9.2.20", "9.9.7.70"


class Fake:
    """A small name system. dead = lists that are silent, refuse = lists that refuse, yes = a list that says yes to everything."""

    def __init__(self, rec=None, listed=None, dead=(), refuse=(), yes=()):
        from app import mail_lists
        self.L, self.rec, self.listed, self.dead, self.refuse, self.yes, self.asked = mail_lists.LISTS, rec or {}, listed or {}, dead, refuse, yes, []

    def get(self, name, kind="A"):
        return self.rec.get((name, kind), [])

    def ptr(self, ip):
        return self.rec.get((ip, "PTR"), [])

    def at(self, name, zone, kind="A"):
        k = next(k for k, v in self.L.items() if v["zone"] == zone)
        self.asked.append((k, name))
        if k in self.dead:
            return None
        if k in self.refuse:
            return ["127.255.255.254"]
        if k in self.yes or name in ("2.0.0.127", "dbltest.com", "test.surbl.org", "test.uribl.com"):
            return ["127.0.1.2"] if k == "dbl" else ["127.0.0.14"] if k == "uribl" else ["127.0.0.2"] if "bits" not in self.L[k] else ["127.0.0.64"]
        return self.listed.get((k, name), [])


def company(**more):
    r = {("acme-bau.example", "MX"): ["mail.acme-bau.example"], ("mail.acme-bau.example", "A"): [OWN], (OWN, "PTR"): ["mail.acme-bau.example"],
         ("acme-bau.example", "TXT"): ["v=spf1 mx ip4:%s include:_spf.google.com include:smallhost.example ip4:9.8.0.0/16 -all" % OLD], ("acme-bau.example", "A"): [WEB],
         (OLD, "PTR"): ["old.acme-bau.example"], ("old.acme-bau.example", "A"): [OLD], ("smallhost.example", "TXT"): ["v=spf1 ip4:%s -all" % HOSTER], (HOSTER, "PTR"): ["relay.smallhost.example"], ("relay.smallhost.example", "A"): [HOSTER],
         ("_dmarc.acme-bau.example", "TXT"): ["v=DMARC1; p=reject; rua=mailto:d@acme-bau.example"]}
    r.update(more.get("rec") or {})
    return r


def rev(ip):
    return ".".join(reversed(ip.split(".")))


@pytest.fixture()
def M(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPAIGN_DB", str(tmp_path / "c.sqlite"))
    monkeypatch.delenv("SPAMHAUS_DQS_KEY", raising=False)
    monkeypatch.delenv("MAIL_LISTS_OFF", raising=False)
    from app import mailrep
    mailrep._db()
    return mailrep


def run(M, q, what="acme-bau.example", job="mr-0001", now=NOW, **k):
    return M.look(job, what, "a@x.example", q=q, now=now, **k)


def test_what_a_person_may_type(M):
    assert M.target(" Info@Acme-Bau.Example ") == ("domain", "acme-bau.example") and M.target("https://www.acme-bau.example/x?y=1") == ("domain", "acme-bau.example")
    assert M.target(OWN) == ("ip", OWN) and M.target("b\u00fccher.example") == ("domain", "xn--bcher-kva.example")
    for bad in ("10.0.0.1", "hello", "", "a b.example", "x.example;rm", "-.example", "127.0.0.1"):
        with pytest.raises(M.No):
            M.target(bad)


def test_who_sends_is_read_from_public_records_and_large_services_are_named_not_asked(M):
    q = Fake(company())
    d = M.senders("acme-bau.example", q)
    s = d["servers"]
    assert s[OWN]["role"] == "sends" and not s[OWN]["shared"] and s[WEB]["role"] == "web" and s[HOSTER]["shared"] and s[HOSTER]["via"] == "smallhost.example"
    assert d["services"] == {"Google Workspace": "sends"} and d["nets"] == [{"net": "9.8.0.0/16", "via": ""}] and d["lookups"] == 3
    r = run(M, q)
    assert not any("google" in n for _k, n in q.asked) and len(r["servers"]) == 4


def test_a_clean_company_is_green_and_every_list_was_tested_first(M):
    q = Fake(company())
    r = run(M, q)
    assert r["light"] == "green" and r["points"] == 100 and not r["hits"] and not r["setup"], (r["setup"], r["points"])
    for k in q.L:
        mine = [n for a, n in q.asked if a == k]
        assert mine[0] in ("2.0.0.127", "dbltest.com", "test.surbl.org", "test.uribl.com") and mine[1] in ("1.0.0.127", "example.com"), k


def test_a_list_that_refuses_is_silent_or_says_yes_to_everything_is_never_a_finding_and_never_clean(M):
    r = run(M, Fake(company(), refuse=("spamhaus",), dead=("spamcop",), yes=("psbl",)))
    st = {x["key"]: x for x in r["lists"]}
    assert not r["hits"] and st["spamhaus"]["state"] == st["spamcop"]["state"] == st["psbl"]["state"] == "off" and "cloud" in st["spamhaus"]["why"] and "yes to everything" in st["psbl"]["why"]
    assert r["light"] == "open", "without Spamhaus nobody may say clean"
    assert "Not asked: Spamhaus ZEN" in r["said"] and "not asked" in M.page(r)


def test_codes_are_read_as_each_list_means_them(M):
    R = M.read_codes
    assert R("spamhaus", ["127.0.0.4", "127.0.0.3"])[1][0][0] == "bot" and R("spamhaus", ["127.0.0.10"])[1][0][0] == "policy"
    assert R("dbl", ["127.0.1.104"])[1][0][0] == "hacked" and R("surbl", ["127.0.0.72"])[1] and len(R("surbl", ["127.0.0.72"])[1]) == 2
    assert R("uribl", ["127.0.0.1"])[0] == "refused" == R("spamhaus", ["127.255.255.255"])[0] and R("spamcop", ["93.184.1.1"])[0] == "silent" and R("spamcop", [])[0] == "clean" and R("spamcop", None)[0] == "silent"
    assert R("blocklistde", ["127.0.0.17"])[1][0][0] == "attack"


def test_an_infected_mail_server_is_red_with_cause_way_out_and_letter(M):
    r = run(M, Fake(company(), {("spamhaus", rev(OWN)): ["127.0.0.4"], ("spamcop", rev(OWN)): ["127.0.0.2"]}))
    assert r["light"] == "red" and {h["list"] for h in r["hits"]} == {"spamhaus", "spamcop"}
    p = M.page(r)
    for want in ("An infected machine sends", "Close port 25 outbound", "https://check.spamhaus.org/", "Always free", "24 hours after the last report", "Removal request for " + OWN, "[what it was, and since when]", "Gmail", "Mail is being refused"):
        assert want in p, want
    assert [x["to"] for x in r["letters"]] == ["Spamhaus ZEN"], "SpamCop takes no requests"
    assert "\u2014" not in p and not re.search(r"\$\s?\d|USD|our cost", p)


def test_the_provider_is_not_the_company(M):
    r = run(M, Fake(company(), {("uce2", rev(OWN)): ["127.0.0.2"], ("spamhaus", rev(HOSTER)): ["127.0.0.3"]}))
    assert r["light"] == "yellow" and r["said"].startswith("Nothing of acme-bau.example itself is listed")
    assert [x["to"] for x in r["letters"]][:1] and all(x["to"].startswith("Your provider") for x in r["letters"])
    own = run(M, Fake(company(), {("spamcop", rev(OWN)): ["127.0.0.2"]}), job="mr-0003")["points"]
    assert (own, run(M, Fake(company(), {("spamcop", rev(HOSTER)): ["127.0.0.2"]}), job="mr-0004")["points"]) == (80, 90), "the provider counts half"
    r = run(M, Fake(company(), {("spamhaus", rev(WEB)): ["127.0.0.10"]}), job="mr-0002")
    assert not r["hits"], "a website in the PBL is normal"


def test_the_domain_itself(M):
    r = run(M, Fake(company(), {("dbl", "acme-bau.example"): ["127.0.1.104"]}))
    assert r["light"] == "red" and "Criminals misuse your website" in M.page(r) and r["hits"][0]["role"] == "domain"


def test_faults_of_the_setup(M):
    rec = company(rec={(OWN, "PTR"): [], (OLD, "PTR"): ["x.elsewhere.example"], ("_dmarc.acme-bau.example", "TXT"): [], ("acme-bau.example", "TXT"): ["v=spf1 mx ip4:%s +all" % OLD]})
    r = run(M, Fake(rec))
    assert {i["key"] for i in r["setup"]} == {"no_ptr", "wrong_ptr", "spf_permissive", "dmarc_missing"} and r["light"] == "yellow"
    assert "v=DMARC1; p=none; rua=mailto:dmarc@acme-bau.example" in M.page(r)


def test_no_answer_of_the_name_system_is_said_and_not_read_as_clean(M):
    class Dead(Fake):
        def get(self, name, kind="A"):
            return None
    with pytest.raises(M.No):
        run(M, Dead())
    assert M._db().one("SELECT state FROM mr_run WHERE id='mr-0001'")["state"] == "failed"


def test_new_and_gone_only_for_lists_that_answered_both_times(M):
    hit = {("spamcop", rev(OWN)): ["127.0.0.2"], ("psbl", rev(OWN)): ["127.0.0.2"]}
    run(M, Fake(company(), hit))
    r = run(M, Fake(company(), {("spamhaus", rev(OWN)): ["127.0.0.3"]}, dead=("psbl",)), job="mr-0002", now=NOW + 86400)
    assert [tuple(x) for x in r["new"]] == [("spamhaus", OWN)] and [tuple(x) for x in r["gone"]] == [("spamcop", OWN)], "a silent list has not delisted anybody"
    assert "Since the last look" in M.page(r)


def test_public_reports_need_a_page_that_names_the_domain(M):
    page = "Warning: mails from acme-bau.example ask for a password. Reported in December."
    row = lambda u, t="Mails from this domain ask for a password.": {"text": t, "day": "2026-12", "url": u, "quote": "ask for a password"}                                    # noqa: E731
    ans = {"ok": True, "data": {"reports": [row("https://warn.example/1"), dict(row("https://other.example/2", "Another firm asks for a password."), quote="mails from another firm"), row("https://acme-bau.example/self"), row("https://warn.example/1", "It hit 9000 people.")]},
           "seen": [{"url": "https://warn.example/1", "title": "w", "text": page}, {"url": "https://other.example/2", "title": "o", "text": "mails from another firm ask for a password"}, {"url": "https://acme-bau.example/self", "title": "s", "text": page}]}
    r = run(M, Fake(company()), ask=lambda q: ans)
    assert [x["url"] for x in r["reports"]] == ["https://warn.example/1"]
    r = run(M, Fake(company()), job="mr-0002", ask=lambda q: {"ok": False, "why": "x"})
    assert r["reports"] is None and "web search did not answer" in M.page(r)


def test_the_text_of_a_refused_mail(M):
    who = lambda t: [h["who"] for h in M.bounce(t)["hits"]]                                                                                              # noqa: E731
    assert who("550 5.7.1 Service unavailable, Client host [9.9.1.10] blocked using zen.spamhaus.org") == ["Spamhaus list"]
    assert who("550 5.7.606 Access denied, banned sending IP [9.9.1.10]") == ["Microsoft 365"] and who("550-5.7.26 This mail is unauthenticated")[0] == "Gmail"
    assert who("554 IP=9.9.1.10 - A problem occurred. (Ask your postmaster for help or to contact tosa@rx.t-online.de)") == ["t-online.de"]
    assert who("550 5.1.1 user unknown") == ["Wrong address"] and who("hello") == [] and who("550 rejected as spam") == ["Filter of the other side"]
    b = M.bounce("550 5.7.1 [9.9.1.10] version 1.2.3.4.5 from 10.0.0.1 blocked")
    assert b["ips"] == [OWN] and b["final"] and not M.bounce("451 4.7.1 try again later")["final"]


def test_the_key_of_spamhaus_opens_its_own_door_and_stays_secret(M, monkeypatch):
    k = "abcdefghij" * 2 + "klmnop"
    monkeypatch.setenv("SPAMHAUS_DQS_KEY", k)
    assert M.zone_of("spamhaus") == k + ".zen.dq.spamhaus.net" and M.zone_of("dbl") == k + ".dbl.dq.spamhaus.net" and M.zone_of("spamcop") == "bl.spamcop.net"
    monkeypatch.setenv("SPAMHAUS_DQS_KEY", "bad key; x")
    assert M.zone_of("spamhaus") == "zen.spamhaus.org"
    monkeypatch.delenv("SPAMHAUS_DQS_KEY")
    monkeypatch.setenv("MAIL_LISTS_OFF", "surbl, uribl")
    r = run(M, Fake(company()))
    assert {x["key"] for x in r["lists"] if x["why"] == "switched off"} == {"surbl", "uribl"}


def test_the_live_log_tells_every_step_and_ends(M):
    from app import joblog
    M.go("mr-0009", "acme-bau.example", "a@x.example", lambda d: [], hands=lambda: (None, None), q=Fake(company(), {("spamcop", rev(OWN)): ["127.0.0.2"]}, dead=("s5h",)))
    v = joblog.view("mr-0009")
    t = " ".join(x["text"] for x in v["lines"])
    assert v["state"] == "done" and v["percent"] == 100 and all(s["state"] == "done" for s in v["steps"]) and len(v["steps"]) == 7
    assert "FOUND: 9.9.1.10 on SpamCop" in t and "s5h.net: not asked, no answer" in t and "questions asked" in t
    M.go("mr-0010", "acme-bau.example", "a@x.example", lambda d: 1 / 0, hands=lambda: (None, None), q=Fake(company()))
    assert joblog.view("mr-0010")["state"] == "failed" and "ZeroDivisionError" in joblog.view("mr-0010")["why"]


def test_the_daily_watch_writes_only_when_something_has_changed(M):
    sent, q = [], [Fake(company()), Fake(company(), {("spamhaus", rev(OWN)): ["127.0.0.3"]}), Fake(company(), {("spamhaus", rev(OWN)): ["127.0.0.3"]})]
    M._db().run("INSERT INTO mr_watch VALUES ('a@x.example','acme-bau.example',1,0)")
    go = lambda job, what, user, known, by, hands: M.go(job, what, user, known, by, hands, q=q.pop(0))                                                   # noqa: E731
    t = time.time()
    for n in range(3):
        M.daily(now=t + n * 86400, send=lambda s, b, to: sent.append((s, b, to)), run=go)
        M._db().run("UPDATE mr_run SET ts=? WHERE ts>?", t - 100 + n, t - 50)
    assert len(sent) == 1 and sent[0][2] == "a@x.example" and "NEW on Spamhaus ZEN: " + OWN in sent[0][1]
    assert M.daily(now=t + 2 * 86400 + 60, send=None, run=go) == 0, "once a day"


def test_the_page_of_one_person_is_not_the_page_of_another(M, monkeypatch):
    from fastapi import FastAPI, Header, HTTPException
    from fastapi.testclient import TestClient

    def who(x_user: str = Header("")):
        return x_user

    def stop(t):
        if t == "attacked.example":
            raise HTTPException(status_code=409, detail="under attack")
    started = []
    monkeypatch.setattr(M, "go", lambda *a: started.append(a[:3]))
    app = FastAPI(); app.include_router(M.build_router(who, stop=stop)); c = TestClient(app)
    H = {"x-user": "a@x.example"}
    i = c.post("/api/mail", json={"what": "Chef@Acme-Bau.example"}, headers=H).json()
    assert i["started"] and c.post("/api/mail", json={"what": "acme-bau.example"}, headers=H).json() == {"id": i["id"], "started": False}, "the same domain does not run twice"
    assert "chef" not in json.dumps(M._db().rows("SELECT * FROM mr_run")).lower(), "the person before the @ is not stored"
    assert c.post("/api/mail", json={"what": "attacked.example"}, headers=H).status_code == 409 and c.post("/api/mail", json={"what": "x"}, headers=H).status_code == 400
    run(M, Fake(company()), job=i["id"])
    assert c.get("/api/mail/%s/report" % i["id"], headers=H).status_code == 200 and c.get("/api/mail/%s/data" % i["id"], headers=H).json()["points"] == 100
    for p in ("report", "data"):
        assert c.get("/api/mail/%s/%s" % (i["id"], p), headers={"x-user": "b@x.example"}).status_code == 404
    assert c.post("/api/mail/%s/delete" % i["id"], headers={"x-user": "b@x.example"}).status_code == 404 and c.get("/api/mail", headers={"x-user": "b@x.example"}).json()["runs"] == []
    for n in range(M.A_DAY):
        M._db().run("INSERT INTO mr_run(id,user,domain,ts,state) VALUES (?,?,?,?,'ready')", "q%d" % n, "a@x.example", "z%d.example" % n, time.time())
    assert c.post("/api/mail", json={"what": "new.example"}, headers=H).status_code == 429


def test_the_walk_to_the_servers_of_a_list(M, monkeypatch):
    """dnsq.at: straight to the servers of the zone, a referral is followed, a refusal is no answer."""
    import dns.flags
    import dns.message
    import dns.query
    import dns.rcode
    import dns.rrset
    from app import dnsq
    d = dnsq.Dns.__new__(dnsq.Dns)
    import threading
    d.wait, d._zones, d._lock = 1, {}, threading.Lock()
    monkeypatch.setattr(d, "get", lambda n, k="A": {("list.example", "NS"): ["ns1.list.example"], ("ns1.list.example", "A"): ["192.0.2.1"], ("ns2.deep.example", "A"): ["192.0.2.2"]}.get((n, k), []), raising=False)
    seen = []

    def udp(q, ip, **k):
        seen.append(ip)
        assert not q.flags & dns.flags.RD
        r = dns.message.make_response(q)
        n = q.question[0].name
        if ip == "192.0.2.1":
            r.authority.append(dns.rrset.from_text("bl.list.example.", 60, "IN", "NS", "ns2.deep.example."))
        elif str(n).startswith("2.0.0.127."):
            r.answer.append(dns.rrset.from_text(n, 60, "IN", "A", "127.0.0.2"))
        elif str(n).startswith("9."):
            r.set_rcode(dns.rcode.REFUSED)
        else:
            r.set_rcode(dns.rcode.NXDOMAIN)
        return r
    monkeypatch.setattr(dns.query, "udp", udp)
    assert d.at("2.0.0.127", "bl.list.example") == ["127.0.0.2"] and seen == ["192.0.2.1", "192.0.2.2"]
    assert d.at("1.0.0.127", "bl.list.example") == [] and d.at("9.0.0.127", "bl.list.example") is None

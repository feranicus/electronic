"""The sales campaign, from an empty database to a card in the pipeline.

Google, the web search and the models are injected; every company and person here is invented and
lives under .example / .test. The real functions run, in the real order. What these tests hold:

  * nothing leaves before a person started the campaign, approved the text and opened his mailbox;
  * the country decides the way, and a country nobody checked is closed;
  * a no is a no: for the address, for the company, for every letter that waits;
  * a letter leaves once, and an unknown outcome is never sent again;
  * a returned mail is counted by the SAME pass that reads answers (jobhw.org counted 0 of 16);
  * a model's word is not a fact: the sentence must stand on the company's own page.
"""
import ast
import base64
import calendar
import hashlib
import importlib
import json
import os
import re
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "webapp", "backend"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)
PKG = os.path.join(ROOT, "webapp", "backend", "app", "campaign")
ME, ORG = "eva@s4biz.io", "s4biz.io"
ADDR = "S4Biz Example, Street 1, 12345 Town, Country"
NOW = calendar.timegm((2027, 1, 12, 10, 0, 0))            # a Tuesday morning


@pytest.fixture()
def C(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPAIGN_DB", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("PIPELINE_DB", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("DEALREG_DB", str(tmp_path / "r.sqlite"))
    monkeypatch.setenv("CAMPAIGN_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("LLM_METER_DB", str(tmp_path / "m.sqlite"))
    monkeypatch.delenv("EVENTS_LOG", raising=False)
    monkeypatch.delenv("BRAVE_SEARCH_KEY", raising=False)
    monkeypatch.setenv("PIPELINE_MAILBOXES", ME)
    monkeypatch.setenv("PIPELINE_MAIL_READ", "1")
    from app import gmail_read, pipeline
    from app.campaign import api, door, finder, mailer, people, public, rules, store, worker, writer
    monkeypatch.setattr(worker, "radar_now", lambda: None)            # tests never ask the internet
    monkeypatch.setattr(worker, "sentinel_now", lambda: None)
    monkeypatch.setattr(gmail_read, "SA_B64", "x")
    monkeypatch.setattr(gmail_read, "SENDER", "codes@s4biz.io")

    class K:
        pass
    k = K()
    k.__dict__.update(api=api, door=door, finder=finder, mailer=mailer, people=people, public=public, rules=rules, store=store,
                      worker=worker, writer=writer, pipeline=pipeline, gmail=gmail_read)
    return k


def ready(C, door_country="GB", state="running"):
    """A campaign whose person said yes to everything."""
    C.store.run("INSERT INTO sc_senders(email, org, name, ok, ts) VALUES (?,?,?,1,?)", ME, ORG, "Eva Example", NOW)
    assert C.store.set_setting(ORG, "address", ADDR) == ""
    C.store.run("INSERT INTO sc_campaigns(id, org, name, sender, state, countries, types, sources, max_companies, created, by) "
                "VALUES ('k1',?,?,?,?,?,'[]','[\"web\"]',100,?,?)", ORG, "Pilot", ME, state, json.dumps([door_country]), NOW, ME)
    return C.store.one("SELECT * FROM sc_campaigns WHERE id='k1'")


PAGE = ("Acme Networks. We are a managed service provider in Leeds since 2004, with 80 employees. Our customers are small and "
        "medium-sized companies in the north. We offer managed firewall services and an own security operations centre. New: our "
        "NIS2 check. Partners: Fortress, Bluewall. Write to partners@acme-networks.example")


def answer(**over):
    d = {"website": "https://www.acme-networks.example/", "country": "United Kingdom", "type": "msp",
         "mid": "Our customers are small and medium-sized companies in the north", "security": "We offer managed firewall services",
         "strong": "We are a managed service provider in Leeds since 2004", "fresh": "New: our NIS2 check",
         "employees": "with 80 employees", "vendors": ["Fortress", "Bluewall", "Notthere"], "service": "managed firewall services"}
    d.update(over)
    return {"ok": True, "data": d, "seen": [{"url": "https://www.acme-networks.example/about", "title": "About", "text": PAGE}]}


def company(C, country="GB", name="Acme Networks"):
    i, why = C.store.add_company(ORG, "k1", name, "", country)
    assert i, why
    return C.store.one("SELECT * FROM sc_companies WHERE id=?", i)


def found(*slots):
    ps = {"OWNER": ("Ina Sample", "Managing Director"), "SALES": ("Tom Test", "Head of Sales"), "PARTNER": ("Ole Muster", "Head of Partnerships")}
    return {"people": [{"slot": s, "name": ps[s][0], "role": ps[s][1], "url": "https://www.linkedin.com/in/" + ps[s][0].split()[0].lower(),
                        "how": "test", "addrs": ["%s@acme-networks.example" % x for x in (ps[s][0].lower().replace(" ", "."), ps[s][0].lower()[0] + ps[s][0].split()[1].lower())]}
                       for s in slots], "why": {}, "shape": "first.last", "off": ""}


def written(C, country="GB", **kw):
    camp = ready(C, country, **kw)
    co = company(C, country)
    assert C.finder.check(co, camp, lambda q: answer(country=C.rules.NAMES[country])) == "good", C.store.one("SELECT why FROM sc_companies")
    C.worker.search_people(C.store.one("SELECT * FROM sc_companies"), camp, NOW, lambda c: found("OWNER", "SALES", "PARTNER"))
    return camp


def mails(C, state=None):
    return C.store.rows("SELECT * FROM sc_msgs WHERE channel='email' AND (? IS NULL OR state=?) ORDER BY step, person", state, state)


class Google:
    """Sends and searches of one invented mailbox."""

    def __init__(self, sent_before=0):
        self.out, self.box, self.before = [], [], sent_before

    def send(self, m, raw, thread=""):
        self.out.append((m["rcpt"], raw.decode(), thread))
        return "g%d" % len(self.out), thread or "t%d" % len(self.out)

    def fetch(self, url, headers=None, params=None, timeout=0):
        if url.endswith("/messages"):
            if "in:sent" in params["q"]:
                return 200, {"messages": [{"id": "old%d" % i} for i in range(self.before)]}
            return 200, {"messages": [{"id": m["id"]} for m in self.box]}
        return 200, next(m for m in self.box if m["id"] == url.rsplit("/", 1)[1])

    def comes(self, frm, subject, body, thread="none", i=None):
        self.box.insert(0, {"id": i or "in%d" % (len(self.box) + 1), "threadId": thread, "internalDate": str(NOW * 1000), "snippet": "",
                            "payload": {"mimeType": "text/plain", "headers": [{"name": "From", "value": frm}, {"name": "Subject", "value": subject}],
                                        "body": {"data": base64.urlsafe_b64encode(body.encode()).decode()}}})


# ---------------------------------------------------------------- the check of a company
def test_only_sentences_from_the_own_page_give_points(C):
    camp = ready(C)
    co = company(C)
    assert C.finder.check(co, camp, lambda q: answer()) == "good"
    r = C.store.one("SELECT * FROM sc_companies")
    f = json.loads(r["facts"])
    assert (r["score"], r["grade"], r["domain"]) == (100, "A", "acme-networks.example"), r
    assert f["vendors"] == 2 and f["employees"] == 80 and f["service"] == "managed firewall services"
    assert f["emails"] == ["partners@acme-networks.example"]


def test_a_sentence_the_model_made_up_gives_nothing(C):
    f, _dom, _cc, _k, no = C.finder.read({"name": "Acme Networks", "domain": "", "country": "GB"}, answer(
        mid="We love small and medium-sized companies everywhere", security="We are the best cyber security company", service="quantum shield",
        employees="with 300 employees", vendors=["Notthere"]))
    assert not no
    assert not {"mid", "security", "service", "employees", "vendors"} & set(f), f


def test_a_page_of_somebody_else_proves_nothing(C):
    a = answer()
    a["seen"][0]["url"] = "https://directory.example.org/acme"
    f, dom, _cc, _k, no = C.finder.read({"name": "Acme Networks", "domain": "", "country": "GB"}, a)
    assert not f and "not found" in no


@pytest.mark.parametrize("over,word", [({"country": "France"}, "another country"),
                                       ({"mid": "", "security": "", "strong": "", "fresh": "", "employees": "", "vendors": []}, "points of 100")])
def test_who_is_not_for_us_says_why(C, over, word):
    camp = ready(C)
    assert C.finder.check(company(C), camp, lambda q: answer(**over)) == "notforus"
    assert word in C.store.one("SELECT why FROM sc_companies")["why"]


def test_a_partner_we_have_is_left_alone(C):
    camp = ready(C)
    C.pipeline.create("Acme Networks Ltd", owner=ME)
    assert C.finder.check(company(C), camp, lambda q: answer()) == "notforus"
    assert "pipeline" in C.store.one("SELECT why FROM sc_companies")["why"]


def test_a_search_that_does_not_answer_is_no_verdict(C):
    camp = ready(C)
    co = company(C)
    off = {"ok": False, "why": "today's searches are used", "off": True, "seen": [], "data": {}}
    for _ in range(5):
        assert C.finder.check(C.store.one("SELECT * FROM sc_companies"), camp, lambda q: off) == ""
    r = C.store.one("SELECT state, tries FROM sc_companies WHERE id=?", co["id"])
    assert r == {"state": "found", "tries": 0}


# ---------------------------------------------------------------- the country decides
def test_angola_is_open_because_somebody_read_the_law(C):
    """The map said "only after a yes" for Angola and named no source. The owner doubted it, and he was right: Lei 22/11, article 19 no. 2 a)
    lets a company write to people in their role at a company, without consent and without a notice to the authority."""
    assert C.rules.door_of("AO") == "open" and "artigo 19" in C.rules.SOURCE["AO"] and "https://" in C.rules.SOURCE["AO"]


def test_no_country_is_open_that_nobody_wrote_down(C):
    assert C.rules.door_of("GB") == "open" and C.rules.door_of("Germany") == "yes"
    for cc in ("CV", "XX", "", "JP"):
        assert C.rules.door_of(cc) == "yes", cc
    assert C.rules.door_of("RU") == "never" and C.store.add_company(ORG, "k", "Romashka", "", "RU")[0] == ""
    assert C.store.set_door("DE", "open", ME) != "", "a country can be opened without a word about who checked it"
    assert C.store.set_door("DE", "open", ME, "lawyer, 12 January") == ""
    assert C.rules.door_of("DE", C.store.doors()) == "open"


@pytest.mark.parametrize("country,to,note", [
    ("GB", {"ina.sample", "tom.test", "ole.muster", "partners"}, "customer report in minutes"),
    ("BE", {"partners"}, "customer report in minutes"),
    ("ZA", {"partners"}, "glad to connect"),
    ("DE", set(), "gern vernetzen")])
def test_the_letters_of_each_door(C, country, to, note):
    written(C, country)
    assert {m["rcpt"].split("@")[0] for m in mails(C)} == to
    notes = [m["body"] for m in C.store.rows("SELECT body FROM sc_msgs WHERE channel='linkedin'")]
    assert len(notes) == 3 and all(note in n and len(n) <= 200 for n in notes), notes
    if country == "ZA":
        assert [m["step"] for m in mails(C)] == [0] and "Without a yes I will not write again" in mails(C)[0]["body"]


def test_every_text_passes_its_own_check(C):
    for lang in C.writer.LANGS:
        for tpl, p, step in [("person", 1, 0), ("person", 1, 1), ("person", 1, 2), ("general", 0, 0), ("ask", 0, 0), ("yes", 1, 0)]:
            for slot in ("OWNER", "SALES", "PARTNER"):
                m = C.writer.mail(tpl, step, "Example Networks", {"name": "Maria Example", "slot": slot} if p else None, {"service": "managed firewall services"},
                                  lang, "Eva Example", "https://example.org/team", "https://herkos.net/partner-news/stop/abc", ADDR, NOW)
                assert C.writer.check(m, "Eva Example", "https://herkos.net/partner-news/stop/abc", ADDR) == [], (lang, tpl, step)
                assert "\u2014" not in m["body"] + m["subject"]


@pytest.mark.parametrize("change,word", [
    (lambda b: b.replace("https://herkos.net/partner-news/stop/abc", ""), "say no"), (lambda b: b.replace("Eva Example", "Your friend"), "signs"),
    (lambda b: b.replace("Kind regards", "We found holes in your network.\n\nKind regards"), "weaknesses"),
    (lambda b: b.replace(ADDR, ""), "postal"), (lambda b: b.replace("Maria", "{first}"), "placeholder"),
    (lambda b: b.replace("Kind regards", "word " * 90 + "\n\nKind regards"), "words")])
def test_a_changed_text_is_held_to_the_same_rules(C, change, word):
    m = C.writer.mail("person", 0, "Example", {"name": "Maria Example", "slot": "OWNER"}, {}, "en", "Eva Example", "https://e.org",
                      "https://herkos.net/partner-news/stop/abc", ADDR, NOW)
    m["body"] = change(m["body"])
    assert word in " ".join(C.writer.check(m, "Eva Example", "https://herkos.net/partner-news/stop/abc", ADDR))


# ---------------------------------------------------------------- sending
def go(C, g, now=NOW):
    return C.mailer.send_next(ME, now, g.send, g.fetch)


def test_nothing_leaves_without_the_three_yes(C):
    g = Google()
    written(C)
    assert go(C, g) == "" and not g.out, "a draft left"
    C.mailer.approve([m["id"] for m in mails(C, "draft")], ME, ORG)
    C.store.run("UPDATE sc_campaigns SET state='paused'")
    assert go(C, g) == "", "a paused campaign sent"
    C.store.run("UPDATE sc_campaigns SET state='running'")
    C.store.run("UPDATE sc_senders SET ok=0")
    assert go(C, g) == "", "a mailbox sent that never said yes"
    C.store.run("UPDATE sc_senders SET ok=1")
    C.store.set_setting(ORG, "on", False)
    assert go(C, g) == "", "the stop button did not stop"
    C.store.set_setting(ORG, "on", True)
    assert go(C, g) and len(g.out) == 1
    raw = g.out[0][1]
    assert "List-Unsubscribe-Post: List-Unsubscribe=One-Click" in raw and "From: Eva Example <eva@s4biz.io>" in raw


def test_a_text_somebody_spoiled_is_refused_twice(C):
    """Once when it is approved, once more directly before it leaves."""
    g = Google()
    written(C)
    m = mails(C, "draft")[0]
    n, bad = C.mailer.approve([m["id"]], ME, ORG, {"subject": m["subject"], "body": "We found holes in your network. Call me."})
    assert n == 0 and "weaknesses" in bad[0]
    C.store.run("UPDATE sc_msgs SET state='approved', approved=? WHERE id=?", ME, m["id"])
    assert go(C, g) == "" and not g.out and mails(C, "cancelled")


def test_answers_must_be_readable_before_anything_is_sent(C, monkeypatch):
    monkeypatch.setenv("PIPELINE_MAILBOXES", "other@s4biz.io")
    ready(C)
    assert "answers can not be read" in C.mailer.sender_no(ORG, ME)


def test_the_brakes(C):
    g = Google()
    written(C)
    C.mailer.approve([m["id"] for m in mails(C, "draft")], ME, ORG)
    assert go(C, g, NOW - 4 * 86400) == "" and go(C, g, NOW + 10 * 3600) == "", "on a Friday evening or in the night"
    assert go(C, g) and go(C, g, NOW + 60) == "", "no pause between two mails"
    assert C.rules.ramp(0, NOW) == 5 and C.rules.ramp(NOW - 8 * 86400, NOW) == 10 and C.rules.ramp(NOW - 90 * 86400, NOW) == 25
    C.store.run("UPDATE sc_msgs SET state='sent', sent=? WHERE state='approved' AND step=0", NOW + 600)
    assert not C.rules.tired(100, 5) and C.rules.tired(50, 3)


def test_one_question_without_an_answer_and_it_waits(C, monkeypatch):
    g = Google()
    written(C)
    C.mailer.approve([m["id"] for m in mails(C, "draft")], ME, ORG)
    monkeypatch.setattr(C.mailer, "other_mail", lambda *a: None)
    assert go(C, g) == "" and not g.out
    m = [x for x in mails(C, "approved") if x["why"]]
    assert m and m[0]["due"] > NOW and "waits" in m[0]["why"], "a mailbox that could not be asked is not a no and not a yes"


def test_somebody_of_us_already_writes_with_them(C):
    g = Google(sent_before=2)                 # for example two letters of jobhw.org from the same mailbox
    written(C)
    C.mailer.approve([m["id"] for m in mails(C, "draft")], ME, ORG)
    assert go(C, g) == "" and not g.out and len(mails(C, "cancelled")) >= 1


@pytest.mark.parametrize("fault,state", [("refused", "refused"), ("timeout", "unknown")])
def test_an_unknown_outcome_is_never_sent_again(C, fault, state):
    g, n = Google(), []

    def bad(m, raw, thread=""):
        n.append(m["rcpt"])
        raise C.mailer.Refused("no") if fault == "refused" else TimeoutError()
    written(C)
    first = mails(C, "draft")[0]
    C.mailer.approve([first["id"]], ME, ORG)
    C.mailer.send_next(ME, NOW, bad, g.fetch)
    C.mailer.send_next(ME, NOW + 3600, bad, g.fetch)
    assert len(n) == 1 and C.store.one("SELECT state FROM sc_msgs WHERE id=?", first["id"])["state"] == state


def test_a_restart_in_the_middle_of_a_send(C):
    written(C)
    C.store.run("UPDATE sc_msgs SET state='sending' WHERE step=0 AND channel='email'")
    assert C.store.on_start() == 4 and not mails(C, "sending")


def test_the_rhythm_day_0_5_12(C):
    g = Google()
    written(C)
    one = next(m for m in mails(C, "draft") if m["rcpt"].startswith("ina"))
    C.mailer.approve([one["id"]], ME, ORG)
    assert [m["step"] for m in mails(C, "approved")] == [0, 1, 2], "the yes to the first letter is the yes to its follow-ups"
    go(C, g)
    due = [round((m["due"] - NOW) / 86400) for m in C.store.rows("SELECT due FROM sc_msgs WHERE person=? AND channel='email' ORDER BY step", one["person"])]
    assert due == [0, 5, 12]
    li = C.store.one("SELECT due FROM sc_msgs WHERE person=? AND channel='linkedin'", one["person"])
    assert round((li["due"] - NOW) / 86400) == 2
    assert go(C, g, NOW + 86400) == "" and go(C, g, NOW + 6 * 86400), "the second letter on day 5, not before"
    assert g.out[1][2] == "t1", "a follow-up belongs to the same conversation"


# ---------------------------------------------------------------- what comes back
def sent(C, g):
    written(C)
    C.mailer.approve([m["id"] for m in mails(C, "draft")], ME, ORG)
    for i in range(4):
        assert go(C, g, NOW + i * 600)
    return {m["rcpt"].split("@")[0]: m for m in mails(C, "sent")}


def test_a_returned_mail_is_counted_and_the_next_spelling_tried(C):
    g = Google()
    sent(C, g)
    g.comes("postmaster@acme-networks.example", "Undeliverable: Partners for 2027", "Your message to ina.sample@acme-networks.example couldn't be delivered.")
    g.comes("MAILER-DAEMON@mx.example", "Returned mail", "tom.test@acme-networks.example: mailbox is full")
    r = C.mailer.read(ME, NOW + 3000, g.fetch)
    assert (r["back"], r["answers"]) == (2, 0), r
    assert C.api.numbers(ORG)["back"] == 1, "a full mailbox is no wrong address"
    ina = C.store.one("SELECT m.* FROM sc_msgs m JOIN sc_people p ON p.id=m.person WHERE p.name='Ina Sample' AND m.step=0 AND m.channel='email'")
    assert ina["rcpt"] == "isample@acme-networks.example" and ina["state"] == "approved"
    tom = C.store.rows("SELECT m.state FROM sc_msgs m JOIN sc_people p ON p.id=m.person WHERE p.name='Tom Test' AND m.channel='email' ORDER BY m.step")
    assert [t["state"] for t in tom] == ["back", "cancelled", "cancelled"]
    assert C.mailer.read(ME, NOW + 3100, g.fetch)["read"] == 0, "the same mail was counted twice"


def test_an_answer_stops_every_letter_to_the_company(C):
    g = Google()
    s = sent(C, g)
    assert mails(C, "approved")
    g.comes("Tom Test <tom.test@acme-networks.example>", "Re: Partners", "Sounds good, let's talk.\n> We help IT companies. Not interested? say no", s["tom.test"]["thread"])
    assert C.mailer.read(ME, NOW + 5000, g.fetch)["answers"] == 1
    assert not mails(C, "approved") and C.store.one("SELECT state FROM sc_companies")["state"] == "talks"
    r = C.store.one("SELECT * FROM sc_replies")
    assert r["kind"] == "yes" and "We help IT" not in r["body"] and r["draft"] and r["state"] == "open"


def test_out_of_office_stops_nothing(C):
    g = Google()
    s = sent(C, g)
    g.comes("tom.test@acme-networks.example", "Automatic reply: Partners", "I am out of office until Monday.", s["tom.test"]["thread"])
    C.mailer.read(ME, NOW + 5000, g.fetch)
    assert mails(C, "approved")


@pytest.mark.parametrize("text,whole", [("No thanks.", False), ("Nobody here wants this, do not contact our company again", True)])
def test_a_no_is_a_no(C, text, whole):
    g = Google()
    s = sent(C, g)
    g.comes("ole.muster@acme-networks.example", "Re: x", text, s["ole.muster"]["thread"])
    C.mailer.read(ME, NOW + 5000, g.fetch)
    assert C.store.stopped("ole.muster@acme-networks.example") is True and not mails(C, "approved")
    assert C.store.stopped("new.person@acme-networks.example") is whole
    assert C.store.one("SELECT state FROM sc_companies")["state"] == "stop"
    assert "muster" not in json.dumps(C.store.rows("SELECT * FROM sc_stop")), "the stop list holds an address"


def test_a_complaint_stops_the_mailbox_and_the_country(C):
    g = Google()
    s = sent(C, g)
    g.comes("ina.sample@acme-networks.example", "Re: x", "Our lawyer will write to you.", s["ina.sample"]["thread"])
    C.mailer.read(ME, NOW + 5000, g.fetch)
    assert C.rules.door_of("GB", C.store.doors()) == "yes" and "paused" in C.mailer.sender_no(ORG, ME)


def test_private_mail_is_not_kept(C):
    g = Google()
    sent(C, g)
    g.comes("friend@private.example", "Birthday", "Are you coming on Sunday?")
    C.mailer.read(ME, NOW + 5000, g.fetch)
    with C.store.con() as c:
        dump = "\n".join(c.iterdump())
    assert "Birthday" not in dump and "private.example" not in dump


def test_a_broken_stop_list_is_no_permission(C, monkeypatch):
    import sqlite3
    monkeypatch.setattr(C.store, "rows", lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("x")))
    assert C.store.stopped("a@b.example") is None
    f = dict(door="open", step=0, stopped=None, ours=False, other_mail=0, person_free=True, proven=True, text_ok=True, approved=True, room=True, healthy=True)
    assert [q["q"] for q in C.rules.last_questions(f) if not q["ok"]] == ["no_said"]


def test_a_meeting_makes_one_card(C):
    written(C)
    co = C.store.one("SELECT * FROM sc_companies")
    a = C.mailer.meeting(co, ME)
    assert a == C.mailer.meeting(C.store.one("SELECT * FROM sc_companies"), ME)
    ds = C.pipeline.rows()
    assert len(ds) == 1 and ds[0]["track"] == "partner" and ds[0]["stage"] == "intro"


# ---------------------------------------------------------------- "yes, write to me", "never again"
def test_the_yes_page_needs_two_clicks(C):
    out = []
    C.public.ask("ina@acme-networks.example", "Acme Networks", "de", "203.0.113.5", NOW, lambda *a: out.append(a))
    assert len(out) == 1 and not C.store.opted_in("ina@acme-networks.example"), "a typed address is not yet a yes"
    C.public.ask("ina@acme-networks.example", "Acme Networks", "de", "203.0.113.5", NOW, lambda *a: out.append(a))
    assert len(out) == 1, "somebody can use us to flood a mailbox"
    token = re.search(r"/yes/([^?]+)", out[0][2]).group(1)
    assert C.public.said_yes(token, "203.0.113.6", NOW) and C.store.opted_in("ina@acme-networks.example")
    r = C.store.one("SELECT * FROM sc_optin")
    assert r["text"] and r["yes"] and r["yes_ip"] and r["asked_ip"], "the proof of the yes is not complete"


def test_one_address_can_not_fill_our_mail(C):
    out = []
    for i in range(20):
        C.public.ask("p%d@acme.example" % i, "", "en", "203.0.113.5", NOW, lambda *a: out.append(a))
    assert len(out) == C.public.PER_IP


def _http(C, method, path, body=b""):
    import asyncio

    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(C.public.build_router(lambda r: "203.0.113.9"))
    out = {"status": 0, "body": b""}
    path, _, q = path.partition("?")
    sent_ = [False]

    async def receive():
        if sent_[0]:
            return {"type": "http.disconnect"}
        sent_[0] = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            out["status"] = m["status"]
        out["body"] += m.get("body", b"")
    asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": path,
                     "raw_path": path.encode(), "query_string": q.encode(), "headers": [(b"content-type", b"application/x-www-form-urlencoded")],
                     "client": ("203.0.113.9", 1), "server": ("herkos.net", 443)}, receive, send))
    return out["status"], out["body"].decode()


def test_opening_the_stop_link_decides_nothing_the_button_does(C):
    written(C)
    m = next(x for x in mails(C) if x["rcpt"].startswith("ina"))
    code, page = _http(C, "GET", "/partner-news/stop/" + m["stop"])
    assert code == 200 and "<form" in page and C.store.stopped(m["rcpt"]) is False, "a mail scanner said no for a person"
    code, _page = _http(C, "POST", "/partner-news/stop/" + m["stop"], b"List-Unsubscribe=One-Click")
    assert code == 200 and C.store.stopped(m["rcpt"]) is True and not mails(C, "draft")
    assert _http(C, "POST", "/partner-news/stop/nothing")[0] == 404
    code, page = _http(C, "POST", "/partner-news?l=en", b"email=%3Cscript%3E&yes=1")
    assert code == 400 and "<script" not in page


# ---------------------------------------------------------------- people: the code of jobhw.org, with our roles
def test_the_graph_of_jobhw_finds_our_three_people(C):
    camp = ready(C)
    C.finder.check(company(C), camp, lambda q: answer())
    co, asked = C.store.one("SELECT * FROM sc_companies"), []

    def card(n, name, role, firm="Acme Networks"):
        return {"url": "https://www.linkedin.com/in/%s" % n, "title": name, "name": name, "place": "Leeds, United Kingdom (GB)", "now": [{"company": firm, "role": role}]}
    who = {"VP": [card("ina", "Ina Sample", "Managing Director"), card("bob", "Bob Other", "CEO", "Other Corp")], "HR": [card("tom", "Tom Test", "Sales Director")],
           "MANAGER": [card("max", "Max Low", "Software Engineer"), card("ole", "Ole Muster", "Head of Partnerships")]}

    def api(path, body):
        if path.endswith("people-search"):
            asked.append(body["prompt"])
            return {"ok": True, "data": {"people": []}, "seen": who[body["slot"]], "urls": [], "model": "m1"}
        return {}
    r = C.people.find(co, api)
    assert [(p["slot"], p["name"]) for p in r["people"]] == [("OWNER", "Ina Sample"), ("SALES", "Tom Test"), ("PARTNER", "Ole Muster")], r
    assert r["people"][0]["addrs"][0].endswith("@acme-networks.example")
    assert not [q for q in asked if re.search(r"application|\bHR\b|recruit", q)], "it still asks for the people of a job"


def test_this_server_opens_no_page_of_a_company(C):
    """This server opens no page of a company. The only addresses in this package are Google, the model gateway and the list of networks."""
    for f in sorted(os.listdir(PKG)):
        if f.endswith(".py"):
            s = open(os.path.join(PKG, f), encoding="utf-8").read()
            for n in ast.walk(ast.parse(s)):
                if isinstance(n, ast.Attribute) and n.attr in ("urlopen", "safe_fetch", "build_opener"):
                    raise AssertionError("%s opens a page" % f)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "requests":
                    assert f in ("door.py", "mailer.py", "finder.py", "notice.py"), f          # notice.py asks api.shodan.io
    with pytest.raises(PermissionError):
        C.people._no_page("https://acme-networks.example")


COPIES = ["network.py", "people_search.py", "flows/people_graph.py", "flows/people_mail.py", "flows/employer_mail.py"]


@pytest.mark.parametrize("name", COPIES)
def test_a_copy_has_its_passport_and_was_not_changed_here(name):
    b = open(os.path.join(PKG, "jobhw", *name.split("/")), "rb").read().replace(b"\r\n", b"\n")
    head, body = b.split(b"\n", 1)
    m = re.fullmatch(r"# from jobhw\.org/(\S+) @ [0-9a-f]{7,40}\+? sha256:([0-9a-f]{64})", head.decode())
    assert m, "no passport"
    assert hashlib.sha256(body).hexdigest() == m.group(2), "%s was changed here. Change it at jobhw.org and copy it again" % name
    src = os.path.join(ROOT, "jobhuntwow-app", *m.group(1).split("/"))
    if os.path.exists(src) and hashlib.sha256(open(src, "rb").read().replace(b"\r\n", b"\n")).hexdigest() != m.group(2):
        print("NOTE: %s is newer at jobhw.org. Look if the change is needed here." % name)


def test_our_roles(C):
    for role, slot in (("CEO", "OWNER"), ("Vice President Sales", "SALES"), ("Head of Channel Sales", "PARTNER"), ("Product Owner", ""), ("Vertriebsleiter", "SALES"),
                       ("Head of Cyber Security", "PARTNER"), ("Software Engineer", ""), ("Account Manager", ""), ("Assistant to the CEO", "")):
        assert C.rules.slot_of(role) == slot, role


@pytest.mark.parametrize("text,kind", [("We are not really interested", "no"), ("Kein Interesse", "no"), ("Yes please", "yes"), ("Ja, gerne", "yes"), ("maybe next year", "notnow"),
                                       ("I am not responsible, please contact Bob", "wrong"), ("What does it cost?", "question"), ("Pas intéressé", "no"), ("Não tenho interesse", "no")])
def test_what_an_answer_means(C, text, kind):
    assert C.rules.kind_of("Re: x", text) == kind


# ---------------------------------------------------------------- the purse and the rights
def test_no_search_when_the_money_of_the_day_is_used(C, monkeypatch):
    C.store.spend(ORG, 0, 99)
    called = []

    async def post(p):
        called.append(p)
        return 200, "{}"
    r = C.door.ask({"kind": "site", "prompt": "x", "uses": 1}, post)
    assert not r["ok"] and not called and "money" in r["why"]
    assert C.store.set_setting(ORG, "day_usd", 1000) != "", "the page can lift the limit above the one in the code"


def test_a_search_is_paid_from_both_purses(C):
    async def post(p):
        assert p["tools"][0]["type"] == "web_search"
        return 200, json.dumps({"choices": [{"message": {"content": json.dumps({"website": "https://a.example"}), "annotations": [
            {"type": "tool_use", "tool_use": {"name": "web_search", "output": json.dumps({"query": "q", "results": [{"url": "https://a.example", "title": "A", "text": "hello"}]})}}]}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 100}})
    r = C.door.ask({"kind": "site", "prompt": "x", "uses": 1, "item": "i"}, post)
    assert r["ok"] and r["seen"][0]["text"] == "hello", r
    n, usd = C.store.spent(ORG)
    assert n == 1 and usd > 0.01
    assert r["model"] in C.door.engine().MODELS


def test_who_may_do_what():
    import roles
    assert roles.can("campaign.view", "user", "anna@s4biz.io") and roles.can("campaign.work", "user", "anna@s4biz.io")
    assert not roles.can("campaign.start", "user", "anna@s4biz.io")
    for role in roles.ROLES:
        if role not in ("admin", "s4biz_power"):
            assert not roles.can("campaign.view", role, "rep@partner.example"), role
    assert roles.can("campaign.start", "s4biz_power", "anna@s4biz.io")


def test_every_route_asks_for_a_verb(C):
    marks = {}

    def need(name):
        def dep():
            return ME
        marks[dep] = name
        return dep
    r = C.api.build_router(need("view"), need("work"), need("start"), need("rule"))
    for x in r.routes:
        got = [marks[d.call] for d in x.dependant.dependencies if d.call in marks]
        assert len(got) == 1, "%s asks %s" % (x.path, got)
        if x.path.endswith(("/state", "/approve")) or x.path == "/api/campaign/messages/{i}":
            assert got == ["start"], x.path
        if x.path in ("/api/campaign/rules/country", "/api/campaign/rules/resume"):
            assert got == ["rule"], x.path


def test_the_server_really_mounts_it_and_starts_the_loop():
    s = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    calls = [ast.unparse(n) for n in ast.walk(ast.parse(s)) if isinstance(n, ast.Call)]
    assert any("_campaign.build_router(" in c and "include_router" in c for c in calls)
    assert any("_campaign_public.build_router(" in c and "include_router" in c for c in calls)
    assert "_campaign_worker.start()" in calls


def test_the_loop_survives_a_fault_and_says_it(C, monkeypatch):
    ready(C)
    monkeypatch.setattr(C.finder, "hunt", lambda c: 1 / 0)
    C.worker._next.clear()
    C.worker.tick(NOW)
    assert "ZeroDivisionError" in C.worker.state()["fault"]


def test_contacts_zip_and_pasted_lists(C):
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("x/Connections.csv", "Notes:\n\nFirst Name,Last Name,URL,Email Address,Company,Position,Connected On\nIna,Sample,https://www.linkedin.com/in/ina,ina@x.example,Acme Networks Ltd,CEO,1 Jan 2020\n")
    from app.campaign.jobhw import network
    ps = network.parse(C.api.contacts_text("a.zip", b.getvalue()))
    assert len(ps) == 1 and "x.example" not in json.dumps(ps), "the address of a contact was kept"
    network.save(ME, ps)
    ready(C)
    co = company(C)
    assert C.people.known(co)[0]["owner"] == ME
    assert C.api.many("Name;Website;Country\nAcme;https://www.acme.example/x;Kenya\nfoo.example\n") == [("Acme", "acme.example", "Kenya"), ("foo.example", "foo.example", "")]


def test_the_list_of_networks(C):
    camp = ready(C)
    text = "asn,name,class,cc\nAS1,Example Fibre,Eyeball,GB\nAS2,Example Paris,Eyeball,FR\nAS3,Big Carrier,Tier1,GB\n"
    assert C.finder.from_networks(camp, get=lambda u: text) == 1
    assert C.store.one("SELECT name, ctype FROM sc_companies") == {"name": "Example Fibre", "ctype": "isp"}


def test_after_twenty_read_texts_the_next_go_alone(C):
    written(C)
    assert len(mails(C, "draft")) == 12 and not mails(C, "approved")
    for i in range(C.rules.APPROVE_FIRST):
        C.store.run("INSERT INTO sc_msgs(id, org, campaign, company, person, channel, step, state, approved) VALUES (?,?, 'k1', ?, 'x', 'email', 0, 'sent', ?)", "h%d" % i, ORG, "c%d" % i, ME)
    assert C.mailer.auto(C.store.one("SELECT * FROM sc_campaigns")) > 0 and not mails(C, "draft")
    assert {m["approved"] for m in mails(C, "approved")} == {"auto"}


def test_the_panel_of_the_deal_registration_asks_the_question_not_the_name_of_a_model(monkeypatch):
    """Found while copying its call (29 Dec 2026): the arguments were the wrong way round, so the model got its own name as the question."""
    from app import dealreg_panel
    importlib.reload(dealreg_panel)
    _chain, en = dealreg_panel._chain()
    seen = []
    monkeypatch.setattr(en, "_call", lambda text, model=None, **k: seen.append((text, model)) or ('{"same": true, "confidence": "high", "why": "x"}', {}))
    monkeypatch.setattr(en, "MODELS", ["m1"])
    r = dealreg_panel.ask({"company": "A"}, {"company": "B"})
    assert "REGISTRATION A" in seen[0][0] and seen[0][1] == "m1" and r[0]["same"] is True, r


def test_people_are_forgotten_after_a_year_and_a_no_is_not(C):
    written(C)
    m = mails(C)[0]
    C.public.said_no(m["stop"])
    assert C.worker.forget_old(NOW) == 0
    C.store.run("UPDATE sc_companies SET updated=?", NOW - 366 * 86400)
    assert C.worker.forget_old(NOW) == 1
    assert not mails(C) and not C.store.rows("SELECT 1 FROM sc_people") and C.store.stopped(m["rcpt"]) is True


def test_the_clock_of_these_tests():
    assert time.gmtime(NOW).tm_wday == 1

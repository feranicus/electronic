"""api.py - the routes of the page "Sales campaign". Four verbs from roles.py:

    campaign.view   read everything of the own organisation
    campaign.work   lists, companies, texts, own mailbox, LinkedIn desk, answers
    campaign.start  start and pause a campaign, approve what leaves
    campaign.rules  countries, limits, stop list, stop button

A person can only ever switch on HIS OWN mailbox. Nobody switches on the mailbox of a colleague.
"""
import csv
import io
import json
import re
import time
import zipfile

from . import mailer, notice, rules, store, worker, writer

UPLOAD_MAX = 12 * 1024 * 1024


def _co(c):
    c = dict(c)
    c["parts"], c["facts"] = json.loads(c["parts"] or "[]"), json.loads(c["facts"] or "{}")
    c["country_name"] = rules.NAMES.get(c["country"], c["country"])
    c["door"] = rules.door_of(c["country"], store.doors())
    return c


def _camp(c):
    c = dict(c)
    for k in ("countries", "types", "sources"):
        c[k] = json.loads(c[k] or "[]")
    c["flaw"] = {k: v for k, v in json.loads(c["flaw"] or "{}").items() if k in ("cve", "key", "name", "link", "since")}
    c["counts"] = {r["state"]: r["n"] for r in store.rows("SELECT state, COUNT(*) n FROM sc_companies WHERE campaign=? GROUP BY state", c["id"])}
    c["approved"] = mailer.seen_by_person(c["id"])
    c["approve_first"] = rules.APPROVE_FIRST
    c["mailbox"] = mailer.sender_no(c["org"], c["sender"])
    return c


def numbers(org):
    q = store.rows("SELECT channel, state, COUNT(*) n FROM sc_msgs WHERE org=? GROUP BY channel, state", org)
    n = {(r["channel"], r["state"]): r["n"] for r in q}
    kinds = {r["kind"]: r["n"] for r in store.rows("SELECT kind, COUNT(*) n FROM sc_replies WHERE org=? GROUP BY kind", org)}
    searches, usd = store.spent(org)
    total = store.one("SELECT SUM(usd) u, SUM(searches) s FROM sc_spend WHERE org=?", org)
    mails = sum(v for (ch, st), v in n.items() if ch == "email" and st in ("sent", "back", "unknown"))
    return {"companies": store.one("SELECT COUNT(*) n FROM sc_companies WHERE org=?", org)["n"],
            "good": store.one("SELECT COUNT(*) n FROM sc_companies WHERE org=? AND grade IN ('A','B')", org)["n"],
            "people": store.one("SELECT COUNT(*) n FROM sc_people WHERE org=? AND slot<>'FRIEND'", org)["n"],
            "mails": mails, "back": kinds.get("bounced", 0), "linkedin": n.get(("linkedin", "sent"), 0),
            "answers": sum(v for k, v in kinds.items() if k not in ("bounced", "full", "ooo")), "yes": kinds.get("yes", 0),
            "no": sum(kinds.get(k, 0) for k in ("no", "never", "angry")),
            "meetings": store.one("SELECT COUNT(*) n FROM sc_companies WHERE org=? AND state='meeting'", org)["n"],
            "to_approve": store.one("SELECT COUNT(*) n FROM sc_msgs WHERE org=? AND state='draft' AND channel='email' AND step=0", org)["n"],
            "searches_today": searches, "usd_today": round(usd, 3), "usd_total": round(total["u"] or 0, 2)}


def contacts_text(name, data):
    """The Connections.csv, alone or inside LinkedIn's ZIP."""
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            f = next((i for i in z.infolist() if re.search(r"(^|/)connections\.csv$", i.filename, re.I)), None)
            if f is None or f.file_size > 40 * 1024 * 1024:
                return ""
            data = z.read(f)
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def many(text):
    """Companies typed or pasted by a person, one in a line: name; website; country."""
    out = []
    for row in csv.reader(io.StringIO(text[:200000]), delimiter=";" if text.count(";") >= text.count(",") else ","):
        row = [" ".join(x.split()) for x in row] + ["", "", ""]
        if not row[0] or re.fullmatch(r"(name|company|firma)", row[0], re.I):
            continue
        dom = store.clean_domain(row[0]) or store.clean_domain(row[1])
        out.append((row[0], dom, row[2]))
    return out[:500]


def build_router(view, work, start, rule):
    from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
    from pydantic import BaseModel
    r = APIRouter(prefix="/api/campaign", tags=["campaign"])

    def no(detail, code=400):
        raise HTTPException(status_code=code, detail=detail)

    class CampReq(BaseModel):
        name: str = ""
        countries: list = []
        types: list = []
        sources: list = []
        max_companies: int = 100
        cve: str = ""
        key: str = ""

    class StateReq(BaseModel):
        state: str = ""

    class AddReq(BaseModel):
        text: str = ""

    class DoReq(BaseModel):
        action: str = ""
        subject: str = ""
        body: str = ""

    class ManyReq(BaseModel):
        ids: list = []

    class MeReq(BaseModel):
        ok: bool = False
        name: str = ""

    class RuleReq(BaseModel):
        key: str = ""
        value: object = None

    class DoorReq(BaseModel):
        code: str = ""
        door: str = ""
        note: str = ""

    class StopReq(BaseModel):
        who: str = ""

    def mine(table, i, org):
        x = store.one("SELECT * FROM %s WHERE id=? AND org=?" % {"c": "sc_campaigns", "co": "sc_companies", "m": "sc_msgs", "r": "sc_replies"}[table], i, org)
        return x or no("not found", 404)

    @r.get("")
    def board(user=Depends(view)):
        org = store.org_of(user)
        me = store.one("SELECT ok, name, paused FROM sc_senders WHERE email=?", user) or {"ok": 0, "name": "", "paused": ""}
        from .. import gmail_read
        from .jobhw import network, people_search
        camps = [_camp(c) for c in store.rows("SELECT * FROM sc_campaigns WHERE org=? ORDER BY created DESC", org)]
        now = time.time()
        return {"me": {"email": user, "ok": bool(me["ok"]), "name": me["name"], "paused": me["paused"], "why": mailer.sender_no(org, user),
                       "readable": user in gmail_read.mailboxes(),
                       "contacts": len(network.load(user).get("people") or [])},
                "campaigns": camps, "numbers": numbers(org), "settings": store.settings(org), "worker": worker.state(),
                "search_off": people_search.off(),
                "today": {"answers": store.rows("SELECT id, sender, subject, kind, ts FROM sc_replies WHERE org=? AND state='open' ORDER BY ts DESC LIMIT 20", org),
                          "linkedin": store.one("SELECT COUNT(*) n FROM sc_msgs WHERE org=? AND sender=? AND channel='linkedin' AND state='approved' AND due>0 AND due<=?", org, user, now)["n"],
                          "calls": store.rows("SELECT m.id, m.body, c.name company FROM sc_msgs m JOIN sc_companies c ON c.id=m.company WHERE m.org=? AND m.sender=? AND m.channel='call' AND m.state='approved' AND m.due>0 AND m.due<=? ORDER BY m.due LIMIT 20", org, user, now)},
                "log": store.rows("SELECT ts, line FROM sc_log WHERE org=? ORDER BY ts DESC LIMIT 40", org),
                "countries": [{"code": c, "name": n, "door": rules.door_of(c, store.doors())} for c, n in sorted(rules.NAMES.items(), key=lambda x: x[1])],
                "types": [{"key": k, "label": lb} for k, lb, _w in rules.TYPES]}

    # ------------------------------------------------ campaigns
    @r.post("/campaigns")
    def new(q: CampReq, user=Depends(work)):
        org, ccs = store.org_of(user), []
        for c in q.countries[:40]:
            cc = rules.country_code(c)
            if cc in rules.NEVER:
                no("no business in this country")
            if cc in rules.NAMES and cc not in ccs:
                ccs.append(cc)
        if not q.name.strip() or not ccs:
            no("a campaign needs a name and at least one country")
        src = [s for s in ("contacts", "web", "networks") if s in q.sources] or ["contacts", "web"]
        row = notice.chosen(q.cve, q.key) if q.cve else None
        if q.cve and not row:
            no("this flaw is not on the radar any more, or it can not be seen from outside")
        i = store.nid("k")
        store.run("INSERT INTO sc_campaigns(id, org, name, sender, state, countries, types, sources, max_companies, created, by, kind, flaw) VALUES (?,?,?,?,'draft',?,?,?,?,?,?,?,?)",
                  i, org, q.name.strip()[:80], user, json.dumps(ccs), json.dumps([t for t in q.types if t in rules.TYPE_KEYS]), json.dumps(src),
                  max(5, min(2000, q.max_companies)), time.time(), user, "notice" if row else "", json.dumps(row) if row else "")
        store.say(org, "%s made the campaign %s" % (user, q.name.strip()[:80]), i)
        return _camp(mine("c", i, org))

    # ------------------------------------------------ the CVE Radar
    @r.get("/radar")
    def radar_rows(user=Depends(view)):
        return notice.problems()

    @r.post("/radar/count")
    def radar_count(q: CampReq, user=Depends(work)):
        """How many servers would it be? Counting is free at Shodan and touches nobody."""
        row = notice.chosen(q.cve, q.key)
        ccs = [c for c in (rules.country_code(x) for x in q.countries[:10]) if c in rules.NAMES and c not in rules.NEVER]
        if not row or not ccs:
            no("choose a flaw and a country")
        try:
            return {"count": notice.count(row, ccs)}
        except notice.Refused as e:
            return no(str(e))
        except Exception as e:
            return no("Shodan did not answer (%s)" % type(e).__name__, 502)

    @r.post("/campaigns/{cid}/state")
    def camp_state(cid: str, q: StateReq, user=Depends(start)):
        org = store.org_of(user)
        c = mine("c", cid, org)
        if q.state not in ("running", "paused", "ended"):
            no("unknown state")
        if q.state == "running":
            why = mailer.sender_no(org, c["sender"])
            if why:
                no(why)
        store.run("UPDATE sc_campaigns SET state=?, started=CASE WHEN started=0 THEN ? ELSE started END WHERE id=?", q.state, time.time(), cid)
        if q.state == "ended":
            store.run("UPDATE sc_msgs SET state='cancelled', why='the campaign ended' WHERE campaign=? AND state IN ('draft','approved')", cid)
        store.say(org, "%s: %s by %s" % (c["name"], q.state, user), cid)
        return _camp(mine("c", cid, org))

    # ------------------------------------------------ companies and people
    @r.get("/companies")
    def companies(campaign: str = "", state: str = "", user=Depends(view)):
        org = store.org_of(user)
        return {"companies": [_co(c) for c in store.rows("SELECT * FROM sc_companies WHERE org=? AND (?='' OR campaign=?) AND (?='' OR state=?) ORDER BY score DESC, updated DESC LIMIT 400",
                                                         org, campaign, campaign, state, state)]}

    @r.post("/campaigns/{cid}/companies")
    def add(cid: str, q: AddReq, user=Depends(work)):
        org, n, bad = store.org_of(user), 0, []
        mine("c", cid, org)
        for name, dom, cc in many(q.text):
            i, why = store.add_company(org, cid, name, dom, cc, source="by hand")
            n += bool(i)
            if why:
                bad.append("%s: %s" % (name[:60], why))
        return {"added": n, "not": bad[:50]}

    @r.post("/companies/{i}")
    def company(i: str, q: DoReq, user=Depends(work)):
        org = store.org_of(user)
        c = mine("co", i, org)
        if q.action == "again":
            store.set_company(i, state="found", why="", tries=0)
        elif q.action == "notforus":
            store.drop_waiting(i, "not for us")
            store.set_company(i, state="notforus", why="decided by " + user)
        elif q.action == "stop":
            store.stop(c["domain"], "never") if c["domain"] else None
            store.drop_waiting(i, "never again")
            store.set_company(i, state="stop", why="decided by " + user)
        elif q.action == "meeting":
            mailer.meeting(c, user)
        elif q.action == "good":
            store.set_company(i, state="good", why="", tries=0)       # a person knows better than the points
        else:
            no("unknown action")
        return _co(mine("co", i, org))

    @r.get("/people")
    def persons(user=Depends(view)):
        return {"people": store.rows("SELECT p.*, c.name company_name, c.country FROM sc_people p JOIN sc_companies c ON c.id=p.company WHERE p.org=? ORDER BY p.proven DESC LIMIT 500",
                                     store.org_of(user)), "slots": [{"key": k, "label": v} for k, v in rules.SLOTS]}

    @r.post("/contacts")
    async def contacts(file: UploadFile = File(...), user=Depends(work)):
        from .jobhw import network
        data = await file.read(UPLOAD_MAX + 1)
        if len(data) > UPLOAD_MAX:
            no("the file is too big")
        try:
            ps = network.parse(contacts_text(file.filename, data))
        except (zipfile.BadZipFile, csv.Error, OSError):
            ps = []
        if not ps:
            no("this is not the list of contacts from LinkedIn (Connections.csv or the ZIP)")
        n = network.save(user, ps)
        store.run("INSERT OR IGNORE INTO sc_senders(email, org, name, ok, ts) VALUES (?,?,?,0,?)", user, store.org_of(user), user.split("@")[0].title(), time.time())
        return {"contacts": n}

    @r.delete("/contacts")
    def forget(user=Depends(work)):
        from .jobhw import network
        return {"deleted": network.forget(user)}

    # ------------------------------------------------ texts
    @r.get("/messages")
    def messages(state: str = "draft", user=Depends(view)):
        org = store.org_of(user)
        ms = store.rows("SELECT m.*, c.name company_name, c.country, c.score, p.name person_name, p.role person_role FROM sc_msgs m JOIN sc_companies c ON c.id=m.company "
                        "LEFT JOIN sc_people p ON p.id=m.person WHERE m.org=? AND m.channel='email' AND m.state=? ORDER BY m.step, m.created DESC LIMIT 200", org, state)
        for m in ms:
            m["stop"] = ""
        return {"messages": ms}

    @r.post("/messages/approve")
    def approve(q: ManyReq, user=Depends(start)):
        n, bad = mailer.approve([str(x) for x in q.ids[:200]], user, store.org_of(user))
        return {"approved": n, "not": bad[:20]}

    @r.post("/messages/{i}")
    def message(i: str, q: DoReq, user=Depends(start)):
        org = store.org_of(user)
        m = mine("m", i, org)
        if q.action == "approve":
            n, bad = mailer.approve([i], user, org, {"subject": q.subject, "body": q.body} if q.body else None)
            if bad:
                no("; ".join(bad))
            return {"approved": n}
        if q.action == "drop":
            return {"dropped": store.run("UPDATE sc_msgs SET state='cancelled', why=? WHERE company=? AND person=? AND channel='email' AND state IN ('draft','approved')",
                                         "not wanted by " + user, m["company"], m["person"])}
        return no("unknown action")

    # ------------------------------------------------ the LinkedIn desk: a person sends, always
    @r.get("/linkedin")
    def desk(user=Depends(view)):
        org, now = store.org_of(user), time.time()
        top = int(store.settings(org)["linkedin_day"])
        done = store.one("SELECT COUNT(*) n FROM sc_msgs WHERE org=? AND sender=? AND channel='linkedin' AND state='sent' AND sent>=?", org, user, now - now % 86400)["n"]
        ms = store.rows("SELECT m.id, m.template, m.rcpt url, m.body, c.name company_name, c.country, p.name person_name, p.role person_role FROM sc_msgs m JOIN sc_companies c ON c.id=m.company "
                        "JOIN sc_people p ON p.id=m.person JOIN sc_campaigns k ON k.id=m.campaign WHERE m.org=? AND m.sender=? AND m.channel='linkedin' AND m.state='approved' AND m.due>0 AND m.due<=? AND k.state='running' "
                        "ORDER BY m.template='friend' DESC, c.score DESC LIMIT ?", org, user, now, max(0, top - done))
        return {"messages": ms, "done": done, "of": top}

    @r.post("/linkedin/{i}")
    def linkedin(i: str, q: DoReq, user=Depends(work)):
        m = mine("m", i, store.org_of(user))
        if m["sender"] != user or m["channel"] not in ("linkedin", "call"):
            no("not yours", 403)
        if q.action not in ("sent", "skip"):
            no("unknown action")
        store.run("UPDATE sc_msgs SET state=?, sent=? WHERE id=?", "sent" if q.action == "sent" else "cancelled", time.time() if q.action == "sent" else 0, i)
        if q.action == "sent":
            store.run("UPDATE sc_companies SET state='contacted' WHERE id=? AND state IN ('good','people','text')", m["company"])
        return {"ok": True}

    # ------------------------------------------------ answers
    @r.get("/replies")
    def replies(user=Depends(view)):
        return {"replies": store.rows("SELECT r.*, c.name company_name, c.state company_state, c.deal FROM sc_replies r JOIN sc_companies c ON c.id=r.company WHERE r.org=? AND r.kind NOT IN ('bounced','full') "
                                      "ORDER BY r.state='open' DESC, r.ts DESC LIMIT 200", store.org_of(user))}

    @r.post("/replies/{i}")
    def reply(i: str, q: DoReq, user=Depends(work)):
        org = store.org_of(user)
        x = mine("r", i, org)
        co = mine("co", x["company"], org)
        if q.action == "meeting":
            mailer.meeting(co, user)
        elif q.action == "no":
            frm = (rules.ADDR.findall(x["sender"]) or [""])[-1]
            store.stop(frm, "no")
            store.drop_waiting(co["id"], "said no")
            store.set_company(co["id"], state="stop", why="answer: no")
        elif q.action == "later":
            store.set_company(co["id"], state="later", rest=time.time() + 90 * 86400)
        elif q.action != "done":
            no("unknown action")
        store.run("UPDATE sc_replies SET state='done' WHERE id=?", i)
        return {"ok": True}

    # ------------------------------------------------ my mailbox, rules
    @r.post("/me")
    def me(q: MeReq, user=Depends(work)):
        name = " ".join(q.name.split())[:60]
        if q.ok and len(name.split()) < 2:
            no("write your first and last name, it stands below your mails")
        store.run("INSERT INTO sc_senders(email, org, name, ok, ts) VALUES (?,?,?,?,?) ON CONFLICT(email) DO UPDATE SET ok=excluded.ok, ts=excluded.ts, "
                  "name=CASE WHEN excluded.name='' THEN name ELSE excluded.name END", user, store.org_of(user), name, int(q.ok), time.time())
        return {"ok": q.ok, "why": mailer.sender_no(store.org_of(user), user)}

    @r.get("/rules")
    def rules_page(user=Depends(view)):
        org = store.org_of(user)
        ch = {x["code"]: x for x in store.rows("SELECT * FROM sc_countries")}
        return {"countries": [dict({"code": c, "name": n, "door": rules.door_of(c, store.doors())}, by=(ch.get(c) or {}).get("by", ""), note=(ch.get(c) or {}).get("note", "") or rules.SOURCE.get(c, ""), ts=(ch.get(c) or {}).get("ts", 0))
                              for c, n in sorted(rules.NAMES.items(), key=lambda x: x[1])],
                "doors": list(rules.DOORS), "settings": store.settings(org), "score": [{"key": k, "points": n, "why": w} for k, n, w in rules.SCORE],
                "senders": [dict(s, health=mailer.health(s["email"]), today=rules.ramp(s["first_ts"], time.time())) for s in store.rows("SELECT * FROM sc_senders WHERE org=? ORDER BY email", org)],
                "stopped": store.one("SELECT COUNT(*) n FROM sc_stop")["n"],
                "yes": store.one("SELECT COUNT(*) n FROM sc_optin WHERE yes>0")["n"], "optin_page": writer.SITE + "/partner-news"}

    @r.post("/rules")
    def set_rule(q: RuleReq, user=Depends(rule)):
        why = store.set_setting(store.org_of(user), q.key, q.value, user)
        if why:
            no(why)
        return {"settings": store.settings(store.org_of(user))}

    @r.post("/rules/country")
    def set_country(q: DoorReq, user=Depends(rule)):
        why = store.set_door(q.code, q.door, user, q.note)
        if why:
            no(why)
        store.say(store.org_of(user), "%s: %s is now '%s' (%s)" % (user, rules.country_code(q.code), q.door, q.note[:120]))
        return {"ok": True}

    @r.post("/rules/stop")
    def add_stop(q: StopReq, user=Depends(work)):
        """Everybody of the team may add a no. Nobody can take one away here."""
        if not store.stop(q.who, "by hand"):
            no("an address or a website, please")
        return {"ok": True}

    @r.post("/rules/resume")
    def resume(q: StopReq, user=Depends(rule)):
        n = store.run("UPDATE sc_senders SET paused='' WHERE email=? AND org=?", q.who.strip().lower(), store.org_of(user))
        store.say(store.org_of(user), "%s looked at the complaint and opened the mailbox %s again" % (user, q.who.strip().lower()))
        return {"ok": bool(n)}

    @r.post("/test-search")
    async def test_search(user=Depends(start)):
        """One real question for one cent: does the web search work with our key?"""
        import asyncio

        from . import door

        def go():
            door.use(store.org_of(user))
            return door.ask({"kind": "site", "item": "check", "uses": 1, "prompt": "Search the web: what is the official website of DigitalOcean? Reply with ONLY {\"website\": \"\"}"})
        a = await asyncio.get_running_loop().run_in_executor(None, go)
        return {"ok": bool(a.get("ok") and a.get("urls")), "why": str(a.get("why") or "")[:300], "model": a.get("model", "")}

    return r

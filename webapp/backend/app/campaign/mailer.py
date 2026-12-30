"""mailer.py - the letters of a company, sending one, and reading what comes back.

Lessons carried over from jobhw.org (mailapply.py, mailrun.py, mailwatch.py):
  * a mail is written into the table BEFORE it leaves, and claimed by one UPDATE, so it can not
    leave twice; when the outcome is not known it stays "unknown" and is never sent again;
  * a mail that came back is looked for in the same pass that reads the answers, before anything
    else can stop that pass (29 Dec 2026: sixteen of them were never counted);
  * a full mailbox is no wrong address;
  * too many returned mails end the guessing of addresses.
"""
import base64
import json
import time
from email.message import EmailMessage
from email.utils import formataddr

from . import finder, notice, people, rules, store, writer

STOP_URL = writer.SITE + "/partner-news/stop/"
SEND = "https://gmail.googleapis.com/gmail/v1/users/%s/messages/send"
SENT_STATES = "('sent','back','unknown')"


class Refused(Exception):
    """Google said no: this mail did not leave."""


# ---------------------------------------------------------------- may this person's mailbox be used?
def sender_no(org, email):
    """'' or why this mailbox can not send. Two people said yes: the owner of the mailbox, and an
    administrator who allows its answers to be read. Without reading, a "no" would not be heard."""
    from .. import gmail_read
    s = store.one("SELECT * FROM sc_senders WHERE email=? AND org=?", email, org)
    if not s or not s["ok"]:
        return "%s has not said yes to sending from this mailbox" % email
    if s["paused"]:
        return "the mailbox is paused: %s" % s["paused"]
    if not gmail_read.SA_B64:
        return "the mail connection is not set up on this server"
    if not gmail_read.readable_domain(email):
        return "%s is not a mailbox of our own domain" % email
    if email not in gmail_read.mailboxes() or not gmail_read.enabled():
        return "answers can not be read: allow it for %s on the page Admin" % email
    if not store.settings(org)["address"]:
        return "the postal address for the mails is missing (Rules)"
    return ""


def health(email, now=None):
    now = now or time.time()
    sent = store.one("SELECT COUNT(*) n FROM sc_msgs WHERE sender=? AND channel='email' AND sent>? AND state IN "
                     + SENT_STATES, email, now - 7 * 86400)["n"]
    back = store.one("SELECT COUNT(*) n FROM sc_replies r JOIN sc_msgs m ON m.id=r.msg WHERE m.sender=? AND "
                     "r.kind='bounced' AND r.ts>?", email, now - 7 * 86400)["n"]
    return {"sent": sent, "back": back, "tired": rules.tired(sent, back)}


def room(org, email, step, now=None):
    """Is there room for one more mail of this mailbox now? -> (bool, why)"""
    now = now or time.time()
    s = store.one("SELECT first_ts FROM sc_senders WHERE email=?", email) or {"first_ts": 0}
    last = store.one("SELECT MAX(sent) t FROM sc_msgs WHERE sender=? AND channel='email'", email)["t"] or 0
    if not rules.working_time(now):
        return False, "outside of working hours"
    if now - last < rules.MIN_GAP_S:
        return False, "a pause between two mails"
    day = now - now % 86400
    top = rules.ramp(s["first_ts"], now)
    new = store.one("SELECT COUNT(*) n FROM sc_msgs WHERE sender=? AND channel='email' AND step=0 AND sent>=? AND "
                    "state IN " + SENT_STATES, email, day)["n"]
    if step == 0:
        if new >= top:
            return False, "%d new people today, that is the limit" % top
        booked = store.one("SELECT COUNT(*) n FROM sc_companies WHERE org=? AND state='meeting' AND updated>?",
                           org, now - 7 * 86400)["n"]
        if booked >= int(store.settings(org)["demo_places"]):
            return False, "all places for demos of this week are taken"
    n = store.one("SELECT COUNT(*) n FROM sc_msgs WHERE sender=? AND channel='email' AND sent>=?", email, day)["n"]
    return (n < top * 4), "%d mails today" % n


# ---------------------------------------------------------------- write the letters of one company
def plan(co, camp, now=None):
    """All letters of one company as drafts. The country decides which door is used."""
    now = now or time.time()
    door = rules.door_of(co["country"], store.doors())
    lang, facts = rules.lang_of(co["country"]), json.loads(co["facts"] or "{}")
    me = store.one("SELECT name FROM sc_senders WHERE email=?", camp["sender"])
    me, addr = (me or {}).get("name") or "", store.settings(co["org"])["address"]
    ps = store.rows("SELECT * FROM sc_people WHERE company=? AND state='proven'", co["id"])
    order = [k for k, _l in rules.SLOTS] + ["FRIEND"]
    ps.sort(key=lambda p: order.index(p["slot"]) if p["slot"] in order else 9)
    out = notice.letters(co, camp, me, addr, STOP_URL, now) if camp["kind"] == "notice" else []
    if camp["kind"] == "notice":
        _keep(out)
        auto(camp)
        return len(out)

    def add(channel, step, template, person, rcpt, sender, due, subject="", body="", token=""):
        out.append((store.nid("m"), co["org"], camp["id"], co["id"], person["id"] if person else "general", channel, step,
                    template, rcpt, sender, subject, body, "draft", due, token, now))

    def letters(person, rcpt, template, source, steps):
        token = store.nid("s") + store.nid("")[1:]
        for i in range(steps):
            m = writer.mail(template, i, co["name"], person, facts, lang, me, source, STOP_URL + token, addr, now)
            add("email", i, template, person, rcpt, camp["sender"], now if i == 0 else 0, m["subject"], m["body"], token)

    asked = store.one("SELECT email FROM sc_optin WHERE yes>0 AND email LIKE ? ORDER BY yes DESC", "%@" + co["domain"]) if co["domain"] else None
    gen = asked["email"] if asked else people.general(co)[0]
    page = facts.get("service_url") or (facts.get("pages") or [writer.SITE])[0]
    if asked:
        page = writer.SITE + "/partner-news"            # he gave us the address himself, there
    if gen and (door in ("open", "company", "ask") or store.opted_in(gen)):
        t = "yes" if store.opted_in(gen) else "ask" if door == "ask" else "general"
        letters(None, gen, t, page, 1 if t in ("ask", "yes") else len(rules.STEP_DAYS))
    called = False
    for p in ps:
        friend = p["slot"] == "FRIEND"
        ad = json.loads(p["addrs"] or "[]")
        if not friend and ad and (door == "open" or store.opted_in(ad[p["idx"]])):
            letters(p, ad[p["idx"]], "yes" if store.opted_in(ad[p["idx"]]) else "person", p["url"] or page, len(rules.STEP_DAYS)
                    if door == "open" else 1)
            if not called:
                add("call", 0, "call", p, "", camp["sender"], 0, "", "%s, %s, %s" % (p["name"], p["role"], co["name"]))
                called = True
        if friend:
            add("linkedin", 0, "friend", p, p["url"], p["known_by"] or camp["sender"], now, "",
                writer.friend(p, co["name"], me if p["known_by"] in ("", camp["sender"]) else _name(p["known_by"]), lang, now))
        elif p["url"] and "/in/" in p["url"]:
            add("linkedin", 0, "note", p, p["url"], camp["sender"], now if door != "open" or not ad else 0, "",
                writer.note(p, me, door in ("yes", "ask"), lang))
    _keep(out)
    auto(camp)
    return len(out)


def _keep(out):
    with store.con() as c:
        c.executemany("INSERT OR IGNORE INTO sc_msgs(id, org, campaign, company, person, channel, step, template, rcpt, "
                      "sender, subject, body, state, due, stop, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", out)


def _name(email):
    return (store.one("SELECT name FROM sc_senders WHERE email=?", email) or {}).get("name") or email.split("@")[0].title()


def approve(ids, by, org, edit=None):
    """A person says yes to a letter; the follow-ups to the same person go with it. -> (n, [why not])"""
    n, bad = 0, []
    addr = store.settings(org)["address"]
    for i in ids:
        m = store.one("SELECT * FROM sc_msgs WHERE id=? AND org=? AND state='draft'", i, org)
        if not m:
            continue
        if edit is not None:
            m.update({k: str(edit[k]) for k in ("subject", "body") if edit.get(k)})
            store.run("UPDATE sc_msgs SET subject=?, body=? WHERE id=?", m["subject"][:200], m["body"][:4000], i)
        why = _wrong(m, addr)
        if why:
            bad.append("; ".join(why))
            continue
        n += store.run("UPDATE sc_msgs SET state='approved', approved=? WHERE id=? AND state='draft'", by, i)
        if m["channel"] == "email" and m["step"] == 0:
            for f in store.rows("SELECT * FROM sc_msgs WHERE company=? AND person=? AND channel='email' AND step>0 AND "
                                "state='draft'", m["company"], m["person"]):
                if not _wrong(f, addr):
                    store.run("UPDATE sc_msgs SET state='approved', approved=? WHERE id=?", by, f["id"])
    return n, bad


def _wrong(m, addr):
    if m["channel"] == "email":
        return writer.check(m, _name(m["sender"]), STOP_URL + m["stop"], addr)
    if m["channel"] == "linkedin" and m["template"] == "note" and len(m["body"]) > rules_note():
        return ["at most %d letters" % rules_note()]
    return []


def rules_note():
    return writer.NOTE_MAX


def seen_by_person(camp_id):
    return store.one("SELECT COUNT(*) n FROM sc_msgs WHERE campaign=? AND channel='email' AND step=0 AND approved NOT IN "
                     "('','auto')", camp_id)["n"]


def auto(camp):
    """After APPROVE_FIRST letters a person has read, the next ones need no yes. The check stays."""
    if seen_by_person(camp["id"]) < rules.APPROVE_FIRST:
        ids = [r["id"] for r in store.rows("SELECT id FROM sc_msgs WHERE campaign=? AND state='draft' AND channel<>'email'", camp["id"])]
    else:
        ids = [r["id"] for r in store.rows("SELECT id FROM sc_msgs WHERE campaign=? AND state='draft' ORDER BY step", camp["id"])]
    # LinkedIn texts and calls are always done by a person's own hand, so there is nothing to approve.
    return approve(ids, "auto", camp["org"])[0] if ids else 0


# ---------------------------------------------------------------- Google
def _token(mailbox, scope):
    from google.auth.transport.requests import Request as GRequest
    from google.oauth2 import service_account

    from .. import gmail_read
    info = json.loads(base64.b64decode(gmail_read.SA_B64))
    c = service_account.Credentials.from_service_account_info(info, scopes=[scope], subject=mailbox)
    c.refresh(GRequest())
    return c.token


def mime(m, name):
    e = EmailMessage()
    e["Subject"], e["To"] = m["subject"][:200], m["rcpt"]
    e["From"] = formataddr((name, m["sender"]))
    url = STOP_URL + m["stop"]
    e["List-Unsubscribe"] = "<%s>, <mailto:%s?subject=stop>" % (url, m["sender"])
    e["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    e.set_content(m["body"])
    return e.as_bytes()


def gmail_send(m, raw, thread=""):
    """-> (id, thread id). Refused = it did not leave; any other fault = nobody knows."""
    import requests
    try:
        tok = _token(m["sender"], "https://www.googleapis.com/auth/gmail.send")
    except Exception as e:
        raise Refused("no permission for this mailbox (%s)" % type(e).__name__)
    body = {"raw": base64.urlsafe_b64encode(raw).decode()}
    if thread:
        body["threadId"] = thread
    r = requests.post(SEND % m["sender"], json=body, headers={"Authorization": "Bearer " + tok}, timeout=30)
    if 400 <= r.status_code < 500:
        raise Refused("Gmail said HTTP %d" % r.status_code)
    if not r.ok:
        raise RuntimeError("Gmail said HTTP %d" % r.status_code)
    d = r.json()
    return str(d["id"]), str(d.get("threadId") or "")


def other_mail(mailbox, domain, fetch=None):
    """How many mails left this mailbox for that company lately that are NOT ours. This also sees the letters
    of jobhw.org and everything written by hand. None = the mailbox could not be asked."""
    from .. import gmail_read as G
    try:
        tok = "test" if fetch else _token(mailbox, G.SCOPE)
        code, d = G._http(fetch)(G.API % mailbox + "/messages", headers={"Authorization": "Bearer " + tok},
                                 params={"q": "in:sent to:%s newer_than:%dd" % (domain, rules.SAME_COMPANY_DAYS), "maxResults": 50})
        if code != 200:
            return None
        ids = {x["id"] for x in d.get("messages") or [] if x.get("id")}
    except Exception:
        return None
    return len(ids - {r["gmail"] for r in store.rows("SELECT gmail FROM sc_msgs WHERE sender=? AND gmail<>''", mailbox)})


# ---------------------------------------------------------------- send one
def facts_for(m, co, now, fetch=None, look=None):
    p = store.one("SELECT * FROM sc_people WHERE id=?", m["person"]) if m["person"] != "general" else None
    ok, _why = room(m["org"], m["sender"], m["step"], now)
    box = p is None or p["slot"] == "SECURITY"
    camp = store.one("SELECT * FROM sc_campaigns WHERE id=?", m["campaign"])
    more = {"still": notice.still(co, camp, look, now)} if m["template"] == "notice" else {}
    earlier = store.one("SELECT COUNT(*) n FROM sc_msgs WHERE LOWER(rcpt)=? AND id<>? AND NOT (company=? AND person=?) AND "
                        "channel='email' AND sent>? AND state IN " + SENT_STATES, m["rcpt"].lower(), m["id"], m["company"],
                        m["person"], now - rules.SAME_COMPANY_DAYS * 86400)["n"]
    return {
        "door": rules.door_of(co["country"], store.doors()), "step": m["step"], "general": box, **more,
        "template": m["template"], "opted_in": store.opted_in(m["rcpt"]),
        "stopped": store.stopped(m["rcpt"], co["domain"]), "ours": finder.ours(co),
        "other_mail": other_mail(m["sender"], co["domain"], fetch), "person_free": earlier == 0,
        "proven": p is None or (p["state"] == "proven" and (p["proven"] or 0) > now - rules.PROOF_DAYS * 86400),
        "text_ok": not _wrong(m, store.settings(m["org"])["address"]), "approved": bool(m["approved"]),
        "room": ok, "healthy": not health(m["sender"], now)["tired"],
    }


# What a "no" to one of the eight questions means for the letter: wait, or never.
_FINAL = {"no_said", "known", "other", "person_rest", "country", "proof", "text"}


def send_next(email, now=None, send=None, fetch=None, look=None):
    """The next letter of one mailbox, when one is due and there is room. -> its id or ''."""
    now = now or time.time()
    org = store.org_of(email)
    if not store.settings(org)["on"] or sender_no(org, email):
        return ""
    for m in store.rows("SELECT m.* FROM sc_msgs m JOIN sc_campaigns k ON k.id=m.campaign WHERE m.sender=? AND m.channel='email' "
                        "AND m.state='approved' AND m.due>0 AND m.due<=? AND k.state='running' ORDER BY m.step DESC, m.due LIMIT 20",
                        email, now):
        if not room(org, email, m["step"], now)[0]:
            continue
        co = store.one("SELECT * FROM sc_companies WHERE id=?", m["company"])
        f = facts_for(m, co, now, fetch, look)
        no = [x for x in rules.last_questions(f) if not x["ok"]]
        if no:
            unread = [k for k in ("stopped", "ours", "other_mail", "still") if f.get(k, 0) is None]
            if no[0]["q"] in _FINAL and not unread:
                store.run("UPDATE sc_msgs SET state='cancelled', why=? WHERE id=? AND state='approved'",
                          "not sent. Asked: " + no[0]["why"], m["id"])
                store.say(org, "%s: not sent. Asked: %s" % (co["name"], no[0]["why"]), m["campaign"])
            else:
                store.run("UPDATE sc_msgs SET why=?, due=? WHERE id=?", "waits. Asked: " + no[0]["why"], now + 1800, m["id"])
            continue
        if store.run("UPDATE sc_msgs SET state='sending', sent=?, why='' WHERE id=? AND state='approved'", now, m["id"]) != 1:
            continue
        th = store.one("SELECT thread FROM sc_msgs WHERE company=? AND person=? AND channel='email' AND thread<>'' ORDER BY step LIMIT 1",
                       m["company"], m["person"])
        try:
            gid, tid = (send or gmail_send)(m, mime(m, _name(email)), th["thread"] if th else "")
        except Refused as e:
            store.run("UPDATE sc_msgs SET state='refused', sent=0, why=? WHERE id=?", str(e)[:200], m["id"])
            store.say(org, "%s: the mail did not leave, %s" % (co["name"], str(e)[:120]), m["campaign"])
            return ""
        except Exception as e:
            store.run("UPDATE sc_msgs SET state='unknown', why=? WHERE id=?",
                      "nobody knows if it left (%s). It is not sent again" % type(e).__name__, m["id"])
            return ""
        store.run("UPDATE sc_msgs SET state='sent', gmail=?, thread=? WHERE id=?", gid, tid, m["id"])
        after(m, co, now)
        store.event(evt="campaign_mail", campaign=m["campaign"], msg=m["id"], step=m["step"], ok=True)
        return m["id"]
    return ""


def after(m, co, now):
    store.run("UPDATE sc_senders SET first_ts=? WHERE email=? AND first_ts=0", now, m["sender"])
    if co["state"] in ("good", "people", "text"):
        store.set_company(co["id"], state="contacted")
    if m["template"] == "notice":
        notice.told(m, now)
    if m["step"] == 0:
        for i, d in enumerate(rules.STEP_DAYS):
            store.run("UPDATE sc_msgs SET due=? WHERE company=? AND person=? AND channel='email' AND step=? AND due=0",
                      now + d * 86400, m["company"], m["person"], i)
        for ch, d in (("linkedin", rules.LINKEDIN_DAY), ("call", rules.CALL_DAY)):
            store.run("UPDATE sc_msgs SET due=? WHERE company=? AND person=? AND channel=? AND due=0",
                      now + d * 86400, m["company"], m["person"], ch)


# ---------------------------------------------------------------- what comes back
def inbox(email, fetch=None, most=60):
    """New mails of one mailbox, each looked at once. Only an id is remembered of a mail that is not ours."""
    from .. import gmail_read as G
    http = G._http(fetch)
    hdr = {"Authorization": "Bearer " + ("test" if fetch else _token(email, G.SCOPE))}
    base = G.API % email
    code, d = http(base + "/messages", headers=hdr,
                   params={"q": "newer_than:10d -from:me -in:chats -in:drafts", "maxResults": 300})
    if code != 200:
        raise RuntimeError("Gmail said HTTP %s" % code)
    seen = {r["id"] for r in store.rows("SELECT id FROM sc_seen WHERE box=?", email)}
    ids = [x["id"] for x in d.get("messages") or [] if x.get("id") and x["id"] not in seen]
    for i in ids[:most]:
        code, one = http("%s/messages/%s" % (base, i), headers=hdr, params={"format": "full"})
        if code == 200:
            yield G.parse_message(one)


def read(email, now=None, fetch=None):
    """One pass over one mailbox. -> {read, answers, back}"""
    now, out = now or time.time(), {"read": 0, "answers": 0, "back": 0}
    if not store.one("SELECT 1 x FROM sc_msgs WHERE sender=? AND channel='email' AND sent>0 LIMIT 1", email):
        return out
    for msg in inbox(email, fetch):
        out["read"] += 1
        b = rules.came_back(msg)
        if b:
            out["back"] += returned(email, msg, b, now)
        elif taken(email, msg, now):
            out["answers"] += 1
        # Remembered AFTER the work: a fault in between means the mail is looked at again.
        store.run("INSERT OR IGNORE INTO sc_seen VALUES (?,?,?)", email, msg["id"], now)
    return out


def returned(email, msg, b, now):
    n = 0
    for m in store.rows("SELECT * FROM sc_msgs WHERE sender=? AND channel='email' AND state='sent' AND sent>?", email, now - 14 * 86400):
        if m["rcpt"].lower() not in b["to"]:
            continue
        n += 1
        why = "the mailbox is full" if b["full"] else "%s does not exist" % m["rcpt"]
        store.run("INSERT OR IGNORE INTO sc_replies VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", msg["id"] + "-" + m["id"], m["org"],
                  m["campaign"], m["company"], m["person"], m["id"], "", "", "", "full" if b["full"] else "bounced", now, "done", "", "")
        store.run("UPDATE sc_msgs SET state='back', why=? WHERE id=?", why, m["id"])
        p = store.one("SELECT * FROM sc_people WHERE id=?", m["person"])
        addrs = json.loads(p["addrs"]) if p else []
        if not b["full"] and p and p["idx"] + 1 < len(addrs) and m["step"] == 0 and not health(email, now)["tired"]:
            new = addrs[p["idx"] + 1]
            store.run("UPDATE sc_people SET idx=idx+1 WHERE id=?", p["id"])
            store.run("UPDATE sc_msgs SET rcpt=? WHERE company=? AND person=? AND channel='email'", new, m["company"], m["person"])
            store.run("UPDATE sc_msgs SET state='approved', due=?, sent=0, gmail='', thread='', why='second spelling' WHERE id=?",
                      now + 3600, m["id"])
        else:
            store.run("UPDATE sc_msgs SET state='cancelled', why=? WHERE company=? AND person=? AND channel='email' AND state IN "
                      "('draft','approved')", why, m["company"], m["person"])
    if n and health(email, now)["tired"]:
        store.say(store.org_of(email), "too many mails came back, no address is guessed any more this week")
    return n


def taken(email, msg, now):
    """Is this mail an answer to one of ours? -> True when it was filed."""
    frm = (rules.ADDR.findall(str(msg.get("from") or "")) or [""])[-1].lower()
    m = store.one("SELECT * FROM sc_msgs WHERE sender=? AND thread=? AND thread<>'' ORDER BY step LIMIT 1", email, msg["thread_id"])
    if not m and frm:
        dom = frm.split("@")[1]
        m = store.one("SELECT m.* FROM sc_msgs m JOIN sc_companies c ON c.id=m.company WHERE m.sender=? AND m.channel='email' AND "
                      "m.sent>? AND (LOWER(m.rcpt)=? OR c.domain=? OR ? LIKE '%.' || c.domain) AND c.domain<>'' ORDER BY m.sent DESC LIMIT 1",
                      email, now - 120 * 86400, frm, dom, dom)
    if not m or frm == email:
        return False
    k = rules.kind_of(msg["subject"], msg["body"] or msg["snippet"])
    p = store.one("SELECT * FROM sc_people WHERE id=?", m["person"])
    co = store.one("SELECT * FROM sc_companies WHERE id=?", m["company"])
    link = "https://mail.google.com/mail/?authuser=%s#all/%s" % (email, msg["thread_id"])
    n = store.run("INSERT OR IGNORE INTO sc_replies VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", msg["id"], m["org"], m["campaign"], m["company"],
                  m["person"], m["id"], msg["from"][:200], msg["subject"][:300], rules.quoted_off(msg["body"] or msg["snippet"])[:2500],
                  k, msg["ts"] or now, "done" if k == "ooo" else "open", link,
                  writer.answer(k, (p or {}).get("name") or "", rules.lang_of(co["country"]), _name(email)))
    if n and k != "ooo":
        settle(co, m, frm, k, now, email)
    return True


def settle(co, m, frm, k, now, email):
    """What an answer changes at once, without a person: only ever LESS mail, never more."""
    store.drop_waiting(co["id"], "they answered")
    state, rest = "talks", 0
    if k in ("no", "never", "angry"):
        store.stop(frm, k)
        store.stop(m["rcpt"], k)
        state = "stop"
        if k != "no" and co["domain"]:
            store.stop(co["domain"], k)
    elif k == "notnow":
        state, rest = "later", now + 90 * 86400
    if k == "angry":
        store.set_door(co["country"], "yes", "the machine", "a complaint came in, look at it first")
        store.run("UPDATE sc_senders SET paused='a complaint came in, a person has to look first' WHERE email=?", email)
        try:
            from .. import notify
            notify.fire_and_forget(notify.email, "Sales campaign stopped: a complaint", "A complaint came to %s. The mailbox is paused and "
                                   "the country is closed. Please read it: %s/app/campaign" % (email, writer.SITE))
        except Exception as e:
            print(json.dumps({"evt": "campaign_notify", "err": type(e).__name__}), flush=True)
    if m["template"] == "ask" and k == "yes":
        said_yes(m["rcpt"], co["name"], rules.lang_of(co["country"]), m["body"], "answered by mail to " + email, now)
    store.set_company(co["id"], state=state, rest=rest, why="answer: " + k)
    store.say(m["org"], "%s answered: %s" % (co["name"], k), m["campaign"])


def said_yes(address, company, lang, text, where, now):
    """The proof of a yes: which text, when, from where."""
    store.run("INSERT OR REPLACE INTO sc_optin VALUES (?,?,?,?,?,?,?,?,?,?)", store._h(address), address, company, lang, text[:4000], "",
              now, where[:200], now, where[:200])


def meeting(co, by):
    """A date is agreed: ONE card in the partner pipeline, first stage. The campaign never moves a card."""
    from .. import pipeline
    if co["deal"]:
        return co["deal"]
    p = store.one("SELECT p.name, p.role FROM sc_replies r JOIN sc_people p ON p.id=r.person WHERE r.company=? ORDER BY r.ts DESC", co["id"])
    d = pipeline.create(co["name"], owner=by, track="partner", country=rules.NAMES.get(co["country"], co["country"]), domain=co["domain"],
                        contact=p["name"] if p else "", title="Sales campaign", note="%d points, %s" % (co["score"], co["ctype"]))
    store.drop_waiting(co["id"], "a meeting is booked")
    store.set_company(co["id"], state="meeting", deal=d["deal_id"], why="")
    store.say(co["org"], "%s: meeting booked, card in the pipeline" % co["name"], co["campaign"])
    return d["deal_id"]

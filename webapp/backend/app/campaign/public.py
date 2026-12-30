"""public.py - the two pages a stranger may open: "yes, write to me" and "never again".

Plain HTML from the server, without a script. A link in a mail is opened by mail scanners too, so
opening a page NEVER decides anything: the button does. The one exception is the POST that mail
programs send for their own "unsubscribe" button (RFC 8058), and that is a POST as well.
"""
import html
import json
import os
import re
import time

from . import finder, rules, store, writer

TEXT = {
 "en": {"h": "Information for IT partners", "p": "We help IT companies sell more cybersecurity. Leave your address and we send you a short mail about our partner offer. You can stop it at any time.",
        "mail": "Your work email", "co": "Your company", "yes": "Yes, S4Biz Group may write to me by email about its partner offer. I can say no at any time.",
        "send": "Send", "sent": "Thank you. If the address is right, a mail is on its way. Please confirm it there.",
        "confirm": "One click and you get our information.", "ok": "Thank you. You will hear from us soon.",
        "stop": "Shall we never write to you again?", "stopb": "Yes, never again", "stopped": "Done. We will not write to you again.",
        "bad": "Please check the address and tick the box.", "gone": "This link is not valid any more.",
        "subj": "Please confirm: information for IT partners", "body": "Hello,\n\nyou asked us for information for IT partners. Please confirm it here:\n{url}\n\nIf this was not you, do nothing. Then you will not hear from us.\n\nS4Biz Group\n" + writer.SITE + "/privacy"},
 "de": {"h": "Informationen für IT-Partner", "p": "Wir helfen IT-Unternehmen, mehr Cybersicherheit zu verkaufen. Hinterlassen Sie Ihre Adresse, dann schicken wir Ihnen eine kurze Mail über unser Partnerangebot. Sie können das jederzeit beenden.",
        "mail": "Ihre geschäftliche E-Mail", "co": "Ihr Unternehmen", "yes": "Ja, die S4Biz Group darf mir per E-Mail über ihr Partnerangebot schreiben. Ich kann das jederzeit widerrufen.",
        "send": "Absenden", "sent": "Vielen Dank. Wenn die Adresse stimmt, ist eine Mail unterwegs. Bitte bestätigen Sie dort.",
        "confirm": "Noch ein Klick, dann bekommen Sie unsere Informationen.", "ok": "Vielen Dank. Sie hören bald von uns.",
        "stop": "Sollen wir Ihnen nie wieder schreiben?", "stopb": "Ja, nie wieder", "stopped": "Erledigt. Wir schreiben Ihnen nicht mehr.",
        "bad": "Bitte prüfen Sie die Adresse und setzen Sie das Häkchen.", "gone": "Dieser Link ist nicht mehr gültig.",
        "subj": "Bitte bestätigen: Informationen für IT-Partner", "body": "Guten Tag,\n\nSie haben Informationen für IT-Partner angefordert. Bitte bestätigen Sie das hier:\n{url}\n\nWenn Sie das nicht waren, müssen Sie nichts tun. Dann hören Sie nichts von uns.\n\nS4Biz Group\n" + writer.SITE + "/privacy"},
}
PATH = "/partner-news"
PER_IP, PER_DAY = 5, 60
_FREE = re.compile(r"^(gmail|googlemail|outlook|hotmail|live|yahoo|gmx|web|icloud|proton|protonmail|aol|t-online|mail|yandex)\.")


def page(lang, inner):
    t = TEXT[lang]
    other = "de" if lang == "en" else "en"
    return """<!doctype html><html lang="%s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>%s | Herkos</title><style>
body{margin:0;font:16px/1.55 system-ui,sans-serif;color:#16213e;background:#f5f7fb}main{max-width:560px;margin:8vh auto;padding:28px;background:#fff;border:1px solid #dbe2ee;border-radius:16px}
h1{font-size:24px;margin:0 0 12px}label{display:block;margin:14px 0 4px;font-weight:600}input[type=email],input[type=text]{width:100%%;box-sizing:border-box;padding:11px;border:1px solid #c4cede;border-radius:10px;font:inherit}
.tick{display:flex;gap:10px;font-weight:400;align-items:flex-start}button{margin-top:18px;padding:12px 22px;border:0;border-radius:999px;background:#4338ca;color:#fff;font:inherit;font-weight:700;cursor:pointer}
footer{margin-top:24px;font-size:13px}a{color:#4338ca}</style></head><body><main><h1>%s</h1>%s
<footer><a href="%s?l=%s">%s</a> &middot; <a href="/privacy">Privacy</a> &middot; <a href="/impressum">Impressum</a></footer></main></body></html>""" % (
        lang, html.escape(t["h"]), html.escape(t["h"]), inner, PATH, other, "Deutsch" if other == "de" else "English")


def _p(x):
    return "<p>%s</p>" % html.escape(x)


def form(lang, note=""):
    t = TEXT[lang]
    return (_p(t["p"]) + (("<p role=\"alert\"><b>%s</b></p>" % html.escape(note)) if note else "") +
            '<form method="post" action="%s?l=%s"><label for="m">%s</label><input id="m" type="email" name="email" required maxlength="190">'
            '<label for="c">%s</label><input id="c" type="text" name="company" maxlength="120">'
            '<label class="tick"><input type="checkbox" name="yes" value="1" required><span>%s</span></label><button>%s</button></form>'
            % (PATH, lang, html.escape(t["mail"]), html.escape(t["co"]), html.escape(t["yes"]), html.escape(t["send"])))


def ask(email, company, lang, ip, now=None, send=None):
    """Double opt-in, step 1. The page answers the same whether the address is known or not."""
    now = now or time.time()
    e = str(email or "").strip().lower()
    if not rules.ADDR.fullmatch(e) or len(e) > 190:
        return False
    day = now - 86400
    if store.one("SELECT COUNT(*) n FROM sc_optin WHERE asked_ip=? AND asked>?", ip, day)["n"] >= PER_IP or \
            store.one("SELECT COUNT(*) n FROM sc_optin WHERE asked>?", day)["n"] >= PER_DAY:
        store.event(evt="campaign_optin_limit")
        return True
    old = store.one("SELECT * FROM sc_optin WHERE h=?", store._h(e))
    if old and (old["yes"] or old["asked"] > day):
        return True
    token = store.nid("y") + store.nid("")[1:]
    store.run("INSERT OR REPLACE INTO sc_optin VALUES (?,?,?,?,?,?,?,?,0,'')", store._h(e), e, " ".join(str(company or "").split())[:120],
              lang, TEXT[lang]["yes"], token, now, ip)
    if send is None:
        from .. import notify

        def send(to, subject, body):
            notify.fire_and_forget(notify.email, subject, body, to)
    send(e, TEXT[lang]["subj"], TEXT[lang]["body"].replace("{url}", "%s%s/yes/%s?l=%s" % (writer.SITE, PATH, token, lang)))
    return True


def said_yes(token, ip, now=None):
    r = store.one("SELECT * FROM sc_optin WHERE token=? AND token<>''", token)
    if not r:
        return False
    if not r["yes"]:
        store.run("UPDATE sc_optin SET yes=?, yes_ip=? WHERE token=?", now or time.time(), ip, token)
        # He asked for it himself: an older "no" of the same address ends here, and only here.
        store.run("DELETE FROM sc_stop WHERE h=?", r["h"])
        org = "s4biz.io"
        camp = store.one("SELECT id FROM sc_campaigns WHERE org=? AND state='running' ORDER BY created LIMIT 1", org)
        dom = r["email"].split("@")[1]
        if not _FREE.search(dom):
            store.add_company(org, camp["id"] if camp else "", r["company"], dom, "", "", finder.ASKED)
        store.say(org, "somebody asked for information on the page: %s" % (r["company"] or r["email"].split("@")[1]))
    return True


def said_no(token):
    m = store.one("SELECT * FROM sc_msgs WHERE stop=? AND stop<>'' LIMIT 1", token)
    if not m:
        return False
    store.stop(m["rcpt"], "no")
    co = store.one("SELECT * FROM sc_companies WHERE id=?", m["company"])
    if co and co["state"] != "stop":
        store.drop_waiting(co["id"], "said no")
        store.set_company(co["id"], state="stop", why="answer: no")
        store.say(m["org"], "%s: no more mails, by the link" % co["name"], m["campaign"])
    return True


def build_router(client_ip):
    from fastapi import APIRouter, Form, Request
    from fastapi.responses import HTMLResponse
    r = APIRouter(tags=["partner-news"])

    def show(lang, inner, code=200):
        return HTMLResponse(page(lang, inner), status_code=code, headers={"Cache-Control": "no-store"})

    def lang_(q):
        return "de" if q == "de" else "en"

    def button(lang, action, text, label):
        return _p(text) + '<form method="post" action="%s?l=%s"><button>%s</button></form>' % (html.escape(action, True), lang, html.escape(label))

    @r.get(PATH)
    def optin(l: str = "en"):  # noqa: E741
        return show(lang_(l), form(lang_(l)))

    @r.post(PATH)
    def optin_send(request: Request, l: str = "en", email: str = Form(""), company: str = Form(""), yes: str = Form("")):  # noqa: E741
        g = lang_(l)
        if yes != "1" or not ask(email, company, g, client_ip(request)):
            return show(g, form(g, TEXT[g]["bad"]), 400)
        return show(g, _p(TEXT[g]["sent"]))

    @r.get(PATH + "/yes/{token}")
    def yes_page(token: str, l: str = "en"):  # noqa: E741
        g = lang_(l)
        if not store.one("SELECT 1 x FROM sc_optin WHERE token=? AND token<>''", token):
            return show(g, _p(TEXT[g]["gone"]), 404)
        return show(g, button(g, "%s/yes/%s" % (PATH, token), TEXT[g]["confirm"], TEXT[g]["yes"].split(",")[0]))

    @r.post(PATH + "/yes/{token}")
    def yes_done(token: str, request: Request, l: str = "en"):  # noqa: E741
        g = lang_(l)
        ok = said_yes(token, client_ip(request))
        return show(g, _p(TEXT[g]["ok" if ok else "gone"]), 200 if ok else 404)

    @r.get(PATH + "/stop/{token}")
    def stop_page(token: str, l: str = ""):  # noqa: E741
        m = store.one("SELECT company FROM sc_msgs WHERE stop=? AND stop<>'' LIMIT 1", token)
        co = store.one("SELECT country FROM sc_companies WHERE id=?", m["company"]) if m else None
        g = lang_(l or (rules.lang_of(co["country"]) if co else "en"))
        if not m:
            return show(g, _p(TEXT[g]["gone"]), 404)
        return show(g, button(g, "%s/stop/%s" % (PATH, token), TEXT[g]["stop"], TEXT[g]["stopb"]))

    @r.post(PATH + "/stop/{token}")
    def stop_done(token: str, l: str = "en"):  # noqa: E741
        g = lang_(l)
        ok = said_no(token)
        return show(g, _p(TEXT[g]["stopped" if ok else "gone"]), 200 if ok else 404)

    return r


if __name__ == "__main__":
    print(json.dumps({"path": PATH, "db": os.path.basename(store.path())}))

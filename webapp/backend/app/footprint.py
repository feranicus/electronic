"""footprint.py - the digital footprint: everything strangers can find about a company without touching it, in one report.

What other vendors sell as digital risk protection. Herkos had the parts since December, each on another page: names that look like the company, claims of
blackmailers, open storage and keys in pages, the mail reputation, open doors, flaws in use, public reports. This file puts them on one page, with one word
for each part: LOOK (somebody has to act), CLEAR (asked, nothing found), OPEN (asked, no answer) and NOT COVERED (we have no source yet, and we say so).

build() is pure: findings.json, the mail report and what the web said go in, a page comes out. begin() and finish() are the two calls of an assessment.
"""
import html
import json
import os
import re
import threading
import time
import urllib.parse

from . import mailrep

STATE = {"look": ("LOOK", "#b91c1c"), "clear": ("CLEAR", "#15803d"), "open": ("NO ANSWER", "#475569"), "later": ("IN VERSION 2", "#4f46e5"), "none": ("NOT COVERED", "#94a3b8")}
STORE_FT = {"bucket_open", "key_in_page", "open_listing", "db_exposed", "nas_exposed", "backup_console"}
DOOR_FT = {"vpn_appliance", "edge_appliance", "remote_admin", "rdp", "ike_v1", "exposed_panel", "exchange_onprem", "snmp_exposed", "control_plane", "ops_console", "nonprod_exposed"}
# what a full digital risk service also has and we do not. Named, so that nobody believes it was looked at.
MISSING = (("Stolen passwords of employees and customers", "Needs a service that collects such lists lawfully. None is connected yet."), ("Closed forums and criminal markets", "Needs a provider with people inside. None is connected yet."),
           ("False apps in the app stores and false profiles in social networks", "Needs access that the stores and networks give only to the owner of the brand or to a paid service."))


def _rows(fj, kinds):
    out = []
    for f in fj.get("findings") or []:
        if f.get("ft") in kinds and not f.get("ask"):
            hosts = ["%s%s" % (o.get("address"), ":%s" % o["port"] if o.get("port") else "") for o in f.get("observed") or [] if o.get("address")] or [str(h) for h in f.get("hosts") or []]
            out.append(("%s  %s" % (f.get("id") or "", f.get("title") or ""), ", ".join(hosts[:4]) + (" +%d" % (len(hosts) - 4) if len(hosts) > 4 else ""), ""))
    return out


def parts(fj, mail=None, ctx=None, deep=False):
    """PURE. [{key, name, state, rows: [(what, where, link)], src, todo}] in the order of the page."""
    look, leaks, ctx, out = fj.get("outlook") or {}, fj.get("leaks") or {}, ctx or {}, []

    def add(key, name, rows, asked, src, todo, later=False):
        out.append({"key": key, "name": name, "state": "look" if rows else "clear" if asked else "later" if later and not deep else "open", "rows": rows[:12], "more": max(0, len(rows) - 12), "src": src, "todo": todo})
    asof = any(s.get("asof") for s in leaks.get("sources") or [])
    hits = leaks.get("hits") or []
    names = look.get("lookalikes") or {}
    add("names", "Names that look like yours", [(r.get("name"), "can send mail" if r.get("mail") else "has a website", "") for r in names.get("rows") or [] if not r.get("parked")] + [(h.get("title"), h.get("day"), h.get("url") or "") for h in hits if h.get("kind") == "fake"],
        "asked" in names or asof, "DNS, lists of false websites", "Ask first whether a name is your own. A false one: report it to its registrar, warn customers, block it in your mail filter.", later=True)
    add("claims", "Blackmailers who name you", [(h.get("title"), h.get("day"), h.get("url") or "") for h in hits if h.get("kind") == "claim"], asof, "RansomLook", "A claim is no proof. Look into the logs of that day before you answer anybody. Do not pay before you have spoken to the police and a lawyer.")
    own = [c for c in ctx.get("cases") or [] if c.get("own")]
    add("press", "What the press writes about attacks on you", [("%s  %s" % (c.get("day"), c.get("what")), c.get("src"), c.get("url") or "") for c in own], "thrown" in ctx, "web search, each sentence proven in its page", "Have one true answer ready for customers and journalists.")
    add("store", "Open storage, lists and keys", _rows(fj, STORE_FT), bool(fj.get("findings") is not None), "Shodan, your own public pages", "Close it today. A key that stood in a page is burnt: make a new one, then look who used the old one.")
    if mail:
        rows = [("%s on the list %s" % (h["what"], mailrep.LISTS[h["list"]]["name"]), "shared server of " + h["via"] if h.get("shared") and h.get("via") else "", mailrep.LISTS[h["list"]]["url"]) for h in mail.get("hits") or []]
        rows += [(mailrep.SETUP[i["key"]][1], ", ".join(i.get("where") or [])[:80], "") for i in mail.get("setup") or []]
        n = sum(x["state"] == "ok" for x in mail.get("lists") or [])
        add("mail", "Your mail: spam lists and setup", rows, n > 0, "%d lists asked, %d of 100 points" % (n, mail.get("points") or 0), "The report Mail reputation has the cause, the way out of each list and the letters, ready to send.")
    else:
        add("mail", "Your mail: spam lists and setup", [], False, "spam lists", "Start the report on the page Mail reputation.")
    mine = [("Is it yours? %s  %s" % (q.get("id") or "", q.get("title") or ""), ", ".join(str(x).split()[0] for x in (q.get("evidence") or [])[:4] if str(x).split()), "") for q in ((fj.get("target") or {}).get("owned") or {}).get("owner_cards") or [] if q.get("ft") in DOOR_FT]
    add("doors", "Doors that stand open", _rows(fj, DOOR_FT) + mine, True, "Shodan", "Put them behind a VPN with a second factor. The findings report has each one with its repair.")
    radar = fj.get("radar") or {}
    add("flaws", "Flaws that attackers use now, in products you run", [("%s  %s" % (r.get("cve") or "", r.get("name") or ""), ", ".join((r.get("hosts") or [])[:4]), r.get("link") or "") for r in radar.get("rows") or []], bool(radar.get("checked")), "CVE Radar: CISA, ENISA, press", "Install the update, then look for traces from the days before it.")
    act = {r.get("key"): r for r in (fj.get("attacked") or {}).get("rows") or []}
    add("act", "Your servers on lists of attackers", [(x, act["attacks"].get("source"), "") for x in (act.get("attacks") or {}).get("found") or []], (act.get("attacks") or {}).get("state") in ("look", "clear"), "blocklist.de", "A server that attacks others is usually broken into. Take it off the net and keep its disk for the search.")
    gone = act.get("gone") or {}
    add("gone", "Pages that went away", [(x, "", "") for x in gone.get("found") or []], gone.get("state") in ("look", "clear"), "stored history of Shodan", "Ask who switched it off and why. Nobody knows? Then look at that server.", later=True)
    return out


def build(fj, mail=None, ctx=None, deep=False, now=None):
    """-> the page. Each text from outside is escaped, each link must be https."""
    e = lambda x: html.escape(str(x if x is not None else ""), quote=True)                              # noqa: E731
    link = lambda u: " <a href='%s' rel='noopener noreferrer' target='_blank'>source</a>" % e(u) if str(u).startswith("https://") and urllib.parse.urlsplit(u).hostname else ""     # noqa: E731
    t, ps = fj.get("target") or {}, parts(fj, mail, ctx, deep)
    n = {k: sum(p["state"] == k for p in ps) for k in STATE}
    tag = lambda s: "<span class='s' style='background:%s'>%s</span>" % (STATE[s][1], STATE[s][0])       # noqa: E731
    top = "".join("<tr><td><a href='#%s'>%s</a><td>%s<td>%s<td class='m'>%s</tr>" % (p["key"], e(p["name"]), tag(p["state"]), e(len(p["rows"]) + p["more"] or ""), e(p["src"])) for p in ps)
    top += "".join("<tr><td>%s<td>%s<td><td class='m'>%s</tr>" % (e(a), tag("none"), e(b)) for a, b in MISSING)
    sec = ""
    for p in sorted(ps, key=lambda p: ("look", "open", "later", "clear").index(p["state"])):
        body = "<table>%s</table>" % "".join("<tr><td>%s%s<td class='m'>%s</tr>" % (e(a), link(u), e(b)) for a, b, u in p["rows"]) if p["rows"] else "<p>%s</p>" % {"clear": "Asked, nothing found.", "open": "Asked, the source gave no answer. This is not the same as clean.", "later": "This takes longer. It comes with version 2 of this run."}[p["state"]]
        sec += "<section id='%s'><h2>%s %s</h2>%s%s<p class='m'>Source: %s</p></section>" % (p["key"], e(p["name"]), tag(p["state"]), body + ("<p class='m'>and %d more in the findings report</p>" % p["more"] if p["more"] else ""), "<p><b>What to do:</b> %s</p>" % e(p["todo"]) if p["state"] in ("look", "open") else "", e(p["src"]))
    first = [p for p in ps if p["state"] == "look"][:3]
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'><title>Digital footprint: %s</title><style>*{box-sizing:border-box}body{margin:0;background:#f3f4fb;"
            "color:#1b2340;font:15px/1.55 Calibri,'Segoe UI',Arial,sans-serif}header{background:#17153b;color:#fff;padding:34px 20px}header>div,main{max-width:940px;margin:auto}h1{margin:0 0 6px;font-size:28px;overflow-wrap:anywhere}header p{margin:4px 0;color:#cfd0ea}main{padding:18px 20px 50px}"
            "section{background:#fff;border-radius:12px;padding:16px 20px;margin:14px 0;box-shadow:0 1px 3px rgba(20,20,60,.08)}h2{font-size:18px;margin:0 0 10px;color:#3730a3}table{border-collapse:collapse;width:100%%}td,th{text-align:left;padding:7px 8px;border-top:1px solid #e7e9f4;vertical-align:top;overflow-wrap:anywhere}"
            "th{white-space:nowrap}.s{color:#fff;border-radius:6px;padding:2px 9px;font-size:12px;font-weight:700;white-space:nowrap}.m{color:#5b6280;font-size:13px}a{color:#4338ca}@media print{section{break-inside:avoid;box-shadow:none}}</style></head><body><header><div><h1>Digital footprint: %s</h1>"
            "<p>What strangers can find about you without touching you. %s%s</p><p><b>%d</b> parts need somebody, <b>%d</b> are clear, <b>%d</b> gave no answer or come later, <b>%d</b> we do not cover yet.</p></div></header><main><section><h2>In short</h2>%s<table><tr><th>Part<th>Result<th>Found<th>Source</tr>%s</table></section>%s"
            "<section><h2>How this was made</h2><p>From stored data of others, public lists, public DNS and a few public pages. Nobody logged in, scanned or attacked anything. \"Clear\" means: this source was asked today and had nothing. It never means that nothing exists.</p></section></main></body></html>") % (
        e(t.get("company")), e(t.get("company")), time.strftime("%d %b %Y", time.gmtime(now)), ", version 2" if deep else "", n["look"], n["clear"], n["open"] + n["later"], len(MISSING),
        "<p><b>Start here:</b> %s.</p>" % e("; ".join(p["name"] for p in first)) if first else "<p>Nothing needs you today.</p>", top, sec)


# ---------------------------------------------------------------- the two calls of an assessment
def safe(company):
    """The name of the files. Only these signs, so that a company name never becomes a path."""
    return re.sub(r"[^A-Za-z0-9.-]", "_", str(company or "company"))[:80].strip(".") or "company"


def write(place, company, fj, mail, ctx, deep=False):
    (place / (safe(company) + "_Digital_Footprint.html")).write_text(build(fj, mail, ctx, deep), encoding="utf-8")


def load(p):
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def on():
    """Off in the gates and where no key is: then the run is what it was before, without these parts."""
    from .campaign import door
    return os.environ.get("SHIP_GATES_OFFLINE") != "1" and os.environ.get("OUTSIDE", "1") != "0" and bool(door.engine().KEY)


def begin(job_id, email, seed, flags, lang, place, say):
    """Beside the engine: the numbers of the company and its mail reputation. -> the environment for the engine, and what finish() waits for."""
    from . import outside
    from .campaign import door
    door.path()
    import shodan_recon as R
    flags = list(flags or [])
    of = lambda k: next((flags[i + 1] for i, x in enumerate(flags[:-1]) if x == k), "")                  # noqa: E731
    dom = next((d for d in [seed] + [flags[i + 1] for i, x in enumerate(flags[:-1]) if x == "--domain"] if mailrep.is_domain(str(d).strip().lower())), "").strip().lower()
    dom = R._apex(dom) if dom else ""
    ctx, got = place / "threat_context.json", {}
    outside.start(seed, dom, (of("--country") or "").upper()[:2], lang, ctx, lambda t: say(t if t.startswith("CONTACT:") else "[company] " + t))
    t = None
    if dom:
        def mail():
            try:
                say("[mail] the mail reputation of %s is being checked beside this run" % dom)
                r = mailrep.go("mr-" + job_id[:24], dom, email, mailrep._t["known"], by="assess")
                if r:
                    got["mail"] = r
                    (place / "mailrep.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
                    (place / (safe(seed) + "_Mail_Reputation.html")).write_text(mailrep.page(r), encoding="utf-8")
                    say("[mail] %d of 100 points, %d entries on spam lists, %d faults in the setup" % (r["points"], len(r["hits"]), len(r["setup"])))
            except Exception as e:
                say("[mail] the mail report was not made: %s" % type(e).__name__)
        t = threading.Thread(target=mail, name="assess-mail", daemon=True)
        t.start()
    return {"THREAT_CONTEXT": str(ctx), "THREAT_WAIT_S": "75"}, (t, got)


def finish(place, company, wait, say):
    """After the engine: wait a little for the mail report, then one page from everything."""
    t, got = wait
    if t is not None:
        t.join(60)
    if got.get("mail"):
        say("OK " + safe(company) + "_Mail_Reputation.html")
    fj = load(place / "findings.json")
    if fj:
        say("OK " + safe(company) + "_Digital_Footprint.html")
        write(place, company, fj, got.get("mail"), load(place / "threat_context.json"))
        ps = parts(fj, got.get("mail"), load(place / "threat_context.json"))
        say("[footprint] %d parts need somebody, %d are clear, %d without an answer yet" % (sum(p["state"] == "look" for p in ps), sum(p["state"] == "clear" for p in ps), sum(p["state"] in ("open", "later") for p in ps)))

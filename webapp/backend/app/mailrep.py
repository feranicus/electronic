"""mailrep.py - does the mail of this company arrive? Is a mail server or the domain on a spam or abuse list, why, and how does it come off again.

    SETUP    who sends mail for the domain: MX, SPF with all its parts, names of the servers, DMARC, DKIM, MTA-STS. Read from the public name system only
    TEST     each list must first know its test address and must not know a clean one. A list that fails is "not asked", never "clean"
    ASK      own servers, servers of a small provider, the website and known servers of the company, at the lists for addresses; the domain at the lists for names
    WEB      has somebody reported the domain publicly as spam or phishing? A row counts only when its sentence stands in the page
    JUDGE    points and a colour, by code. Green needs an answer of Spamhaus
    WAY OUT  per listing: what it means, how to find the cause, how to repair it, where to ask, how long, a letter ready to send
    WATCH    a domain can be looked at every day. A letter goes out only when something has changed

No connection to any server of the company, no mail is sent for the test. The lists hold servers and domains, not single mail addresses, so an address that somebody
types is cut down to its domain and not stored. Facts about the lists: mail_lists.py. Live log: joblog.py.
"""
import html
import ipaddress
import json
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from . import joblog, steps
from .campaign import store as db
from .mail_lists import BOUNCES, BOXES, CAUSES, IP, LISTS, NAME, SERVICES

ORG, DAY = "herkos-mail", 86400
MOST_IPS, A_DAY, ALL_DAY, WATCH = 40, 12, 120, 25
SCHEMA = """
CREATE TABLE IF NOT EXISTS mr_run(id TEXT PRIMARY KEY, user TEXT, org TEXT, domain TEXT, ts REAL, state TEXT, by TEXT NOT NULL DEFAULT 'person', light TEXT NOT NULL DEFAULT '', points INTEGER, result TEXT NOT NULL DEFAULT '', report TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_mr_run ON mr_run(user, ts);
CREATE TABLE IF NOT EXISTS mr_watch(user TEXT, domain TEXT, ts REAL, last REAL NOT NULL DEFAULT 0, PRIMARY KEY(user, domain));
"""
STEPS = [("setup", "Read who sends the mail", 15), ("names", "Check the names of the servers", 10), ("test", "Test the lists before we trust them", 15), ("ask", "Ask the lists", 45), ("web", "Look for public reports", 40), ("judge", "Judge and compare with the last time", 1), ("write", "Write the report and the letters", 15)]
# The process in words, for the architecture picture and the white paper (archflow.flows). One entry for each step above.
FLOW = {"title": "MAIL REPUTATION IN DETAIL - does the mail of a company arrive?", "about": "started by a person with a domain or a mail address, or every day for a watched domain. About two minutes, every step stands in the live log",
        "before": [["ASK", ["a domain, a mail address or a server address; of a mail address only the part after the @ is used", "a company under attack is not asked about"], "no AI", "the person who starts it"]],
        "who": {"setup": [["who may send: MX, SPF with all its parts, large services by name"], "no AI", "code"], "names": [["does each server have a name that leads back? SPF, DMARC, DKIM"], "no AI", "code"],
                "test": [["each of the 15 lists must know its test entry and must not know a clean one"], "no AI", "code: a list that fails is not asked, never clean"], "ask": [["servers and domain at the lists, straight at their own name servers"], "no AI", "code"],
                "web": [["has somebody reported the domain publicly as spam or phishing?"], "a searching model with Exa", "code: the sentence must stand in the page"], "judge": [["points, colour, new and gone since the last time"], "no AI", "code: green needs an answer of Spamhaus"],
                "write": [["cause, way out, letters ready to send"], "a model may write the summary", "code refuses new numbers; people wrote causes and ways out"]},
        "after": [["REPAIR", ["the customer repairs the cause and sends the letters"], "no AI", "the customer"], ["WATCH", ["every day once more; an email only when something is new or gone"], "no AI", "code"]]}
_ready = set()


def _db():
    if db.path() not in _ready:
        with db.con() as c:
            c.executescript(SCHEMA)
        _ready.add(db.path())
    return db


class No(Exception):
    """A sentence for the person."""


# ---------------------------------------------------------------- what is asked
LABEL = set("abcdefghijklmnopqrstuvwxyz0123456789-_")


def is_domain(x):
    """Part for part, without a pattern: a long text from outside must not cost time. PURE"""
    parts = x.split(".") if len(x) <= 200 else []
    return len(parts) > 1 and all(0 < len(p) < 64 and set(p) <= LABEL and p[0] != "-" for p in parts) and 1 < len(parts[-1]) < 42 and "a" <= parts[-1][0] <= "z" and "_" not in parts[-1]


def target(x):
    """A domain, a mail address, a web address or a server address -> ('domain' | 'ip', value). PURE"""
    x = " ".join(str(x or "").split()).strip().strip("<>,;\"'").lower()[:300]
    if x.startswith(("http://", "https://")):
        x = urllib.parse.urlsplit(x).hostname or ""
    x = x.rsplit("@", 1)[-1].strip(".")
    try:
        ip = ipaddress.ip_address(x)
    except ValueError:
        pass
    else:
        if not ip.is_global:
            raise No("This is a private address. The lists know only public ones.")
        return "ip", str(ip)
    x = x[4:] if x.startswith("www.") and x.count(".") > 1 else x
    try:
        x = x.encode("idna").decode("ascii")
    except UnicodeError:
        x = ""
    if not is_domain(x):
        raise No("Type a domain like company.com, a mail address, or the address of a mail server.")
    return "domain", x


def _apex(h):
    from .campaign import door
    door.path()
    import psl
    try:
        return psl.registrable(h) or h
    except Exception:
        return h


def service(host):
    """(name people know, is it a large service) for a mail host or an SPF include."""
    a = _apex(host)
    return SERVICES.get(a, a), a in SERVICES


# ---------------------------------------------------------------- who sends
def spf_of(txt):
    return [r for r in txt or [] if r.lower().startswith("v=spf1")]


def senders(domain, q):
    """Every server that may send for this domain, from public records. -> dict"""
    own, out = _apex(domain), {"servers": {}, "services": {}, "nets": [], "lookups": 0, "spf": None, "mx": None, "blind": []}

    def server(ip, role, host="", shared=False, via=""):
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            return
        if a.is_global:
            s = out["servers"].setdefault(str(a), {"ip": str(a), "role": role, "host": host, "shared": shared, "via": via})
            if role == "sends" and s["role"] != "sends":
                s.update(role=role, shared=shared, via=via or s["via"])

    def addresses(host):
        a = q.get(host, "A")
        if a is None:
            out["blind"].append("address of " + host)
        return (a or []) + (q.get(host, "AAAA") or [])

    def mail_host(host, role):
        name, large = service(host)
        mine = _apex(host) == own
        if large:
            out["services"].setdefault(name, "receives" if role == "receives" else "sends")
            return
        for ip in addresses(host)[:4]:
            server(ip, role, host, shared=not mine, via="" if mine else name)

    mx = q.get(domain, "MX")
    out["mx"] = mx
    if mx is None:
        out["blind"].append("mail servers (MX)")
    for h in [h for h in mx or [] if h][:6]:
        mail_host(h, "receives")

    def walk(d, depth, via=""):
        txt = q.get(d, "TXT")
        if txt is None:
            out["blind"].append("SPF of " + d)
            return
        rec = spf_of(txt)
        if depth == 0:
            out["spf"] = rec
        for tok in (rec[0].split()[1:] if rec else []):
            t = tok.lstrip("+-~?").lower()
            if tok[:1] == "-" and not t.startswith("all"):
                continue
            k, _, v = t.replace("redirect=", "redirect:").partition(":")
            k, _, cidr = k.partition("/")
            if k in ("ip4", "ip6"):
                try:
                    net = ipaddress.ip_network(v, strict=False)
                except ValueError:
                    continue
                if net.num_addresses <= 16:
                    for a in ([net.network_address] if net.num_addresses == 1 else list(net.hosts()) or [net.network_address]):
                        server(str(a), "sends", "", shared=bool(via), via=via)
                else:
                    out["nets"].append({"net": str(net), "via": via})
            elif k in ("a", "mx"):
                out["lookups"] += 1
                v = (v.split("/")[0] or d)
                for h in ([v] if k == "a" else (q.get(v, "MX") or [])[:6]):
                    if service(h)[1]:
                        out["services"][service(h)[0]] = "sends"
                    else:
                        for ip in addresses(h)[:4]:
                            server(ip, "sends", h, shared=bool(via) or _apex(h) != own, via=via or ("" if _apex(h) == own else service(h)[0]))
            elif k in ("include", "redirect") and v:
                out["lookups"] += 1
                name, large = service(v)
                if large:
                    out["services"][name] = "sends"
                elif depth < 5 and "%" not in v:
                    walk(v, depth + 1, via or ("" if _apex(v) == own else name))
            elif k in ("ptr", "exists"):
                out["lookups"] += 1
    walk(domain, 0)
    for ip in (q.get(domain, "A") or [])[:2]:
        server(ip, "web", domain)
    return out


GENERIC = re.compile(r"(?i)(?:\d{1,3}[.-]){3}\d{1,3}|dyn|dial|pool|dsl|cable|static\.|client|customer|unassigned|ip-?\d")


def name_check(ip, q):
    """The reverse name of a sending server, and does it lead back? -> (state, name)"""
    p = q.ptr(ip)
    if p is None:
        return "unknown", ""
    if not p:
        return "none", ""
    back = (q.get(p[0], "A") or []) + (q.get(p[0], "AAAA") or [])
    if ip not in back and str(ipaddress.ip_address(ip)) not in {str(ipaddress.ip_address(b)) for b in back}:
        return "wrong", p[0]
    return ("generic" if GENERIC.search(p[0]) else "good"), p[0]


# ---------------------------------------------------------------- the lists
def back_to_front(ip):
    a = ipaddress.ip_address(ip)
    return ".".join(reversed(str(a).split("."))) if a.version == 4 else ".".join(reversed(a.exploded.replace(":", "")))


def zone_of(key, env=None):
    """With the free key of Spamhaus the questions go to its own door, which also answers clouds."""
    k = ((os.environ if env is None else env).get("SPAMHAUS_DQS_KEY") or "").strip()
    if key in ("spamhaus", "dbl") and re.fullmatch(r"[a-z0-9]{20,40}", k):
        return "%s.%s.dq.spamhaus.net" % (k, "zen" if key == "spamhaus" else "dbl")
    return LISTS[key]["zone"]


def read_codes(key, answer):
    """The answer of a list. -> ('listed', [(cause, text)]) | ('clean', []) | ('refused', why) | ('silent', why). PURE"""
    if answer is None:
        return "silent", "no answer"
    if not answer:
        return "clean", []
    L, got = LISTS[key], []
    for a in answer:
        p = a.split(".")
        if len(p) != 4 or p[0] != "127":
            return "silent", "an answer that no list gives"
        if p[1:3] == ["255", "255"]:
            return "refused", {"254": "the list does not answer servers in a cloud without an own key", "255": "too many questions"}.get(p[3], "refused")
        if "bits" in L:
            n = int(p[3])
            if n & 1:
                return "refused", "the list has blocked our questions"
            got += [v for b, v in L["bits"].items() if n & b]
        elif p[3] in L["codes"] or "*" in L["codes"]:
            got.append(L["codes"].get(p[3]) or L["codes"]["*"])
        elif key == "dronebl" or p[3] == "255":
            got.append(("bot" if key == "dronebl" else "spam", "Listed, without a known reason"))
    return ("listed", list(dict.fromkeys(got))) if got else ("clean", [])


def trust(key, q):
    """RFC 5782: the list must know its test entry and must not know the clean one. -> '' or why we do not trust it"""
    L, z = LISTS[key], zone_of(key)
    if key in {x.strip() for x in os.environ.get("MAIL_LISTS_OFF", "").split(",")}:
        return "switched off"
    if L["about"] == IP:
        tests, clean = ("2.0.0.127",), "1.0.0.127"
    else:
        tests, clean = L["test"], "example.com"
    why = "no answer"
    for t in tests:
        raw = q.at(t, z)
        st, x = read_codes(key, raw)
        if st == "listed" or (raw and st == "clean"):                         # some test entries use a code of their own
            s2, y = read_codes(key, q.at(clean, z))
            return "" if s2 == "clean" else ("it says yes to everything" if s2 == "listed" else str(y))
        why = str(x) if st in ("refused", "silent") else "it does not know its own test entry"
        if st == "refused":
            return why
    return why


def test_lists(q, say=lambda t, level="info": None):
    """{list: '' or why it is not asked}"""
    with ThreadPoolExecutor(max_workers=8) as ex:
        why = dict(zip(LISTS, ex.map(lambda k: trust(k, q), LISTS)))
    for k in LISTS:
        say("%s: %s" % (LISTS[k]["name"], "answers and passes the test" if not why[k] else "not asked, " + why[k]), "info" if not why[k] else "warn")
    return why


def ask_lists(servers, names, q, why, say=lambda t, level="info": None):
    """-> lists [{key, state, why}], hits [{list, what, role, shared, via, causes}], number of questions"""
    good = [k for k in LISTS if not why[k]]
    jobs = [(k, s["ip"], s) for k in good if LISTS[k]["about"] == IP for s in servers if ":" not in s["ip"] or k == "spamhaus"] + [(k, n, {"role": "domain", "shared": False, "via": ""}) for k in good if LISTS[k]["about"] == NAME for n in names]

    def one(j):
        k, what, s = j
        return j, read_codes(k, q.at(back_to_front(what) if s["role"] != "domain" else what, zone_of(k)))
    hits, bad = [], {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        for n, ((k, what, s), (st, x)) in enumerate(ex.map(one, jobs), 1):
            if st == "listed":
                # A PBL entry is normal for everything that is no mail server.
                x = [c for c in x if not (c[0] == "policy" and s["role"] in ("web", "other"))]
                if x:
                    hits.append({"list": k, "what": what, "role": s["role"], "shared": s["shared"], "via": s["via"], "causes": [list(c) for c in x]})
                    say("FOUND: %s on %s. %s" % (what, LISTS[k]["name"], x[0][1]), "bad")
            elif st != "clean":
                bad[k] = bad.get(k, 0) + 1
            if n % 50 == 0:
                say("%d of %d questions asked" % (n, len(jobs)))
    lists = [{"key": k, "state": "off" if why[k] else ("part" if bad.get(k) else "ok"), "why": why[k] or ("%d questions without an answer" % bad[k] if bad.get(k) else "")} for k in LISTS]
    return lists, hits, len(jobs)


# ---------------------------------------------------------------- public reports
def public_reports(domain, ask, say):
    """Has somebody written publicly that this domain sends spam or phishing? Only rows whose sentence stands in a page that names the domain."""
    from .deep import research
    from .redalerts import fits
    a = ask({"kind": "site", "uses": 2, "item": "mail", "prompt": "Has anybody publicly reported that mail from the domain %s is spam, phishing or harmful, or that the website of this domain was broken into? Only reports about exactly this domain.\n" % domain + research.RULE +
             '{"reports": [{"text": "one short sentence in your own words", "day": "YYYY-MM or empty", "url": "", "quote": "the words that prove it"}]}'})
    if not a.get("ok"):
        say("The web search gives no answer now, this part is left open.", "warn")
        return None
    pages, d, out = research.pages_of(a), a.get("data") if isinstance(a.get("data"), dict) else {}, []
    for r in [x for x in d.get("reports") or [] if isinstance(x, dict)][:6] if isinstance(d.get("reports"), list) else []:
        url, text = research.source(r, pages), " ".join(str(r.get("text") or "").replace("\u2014", ",").split())[:300]
        page = next((p["text"] for p in pages if p["url"] == url), "")
        if url and url.startswith("https://") and len(text) > 11 and domain in page.lower() and fits(text, page) and _apex(urllib.parse.urlsplit(url).hostname or "") != _apex(domain) and text not in [x["text"] for x in out]:
            out.append({"text": text, "url": url, "day": str(r.get("day") or "")[:7]})
    say("%d pages read, %d public reports with proof" % (len(pages), len(out)))
    return out


# ---------------------------------------------------------------- the judgement
SETUP = {     # key -> (points, title, why it hurts, what to do)
    "no_ptr": (12, "A mail server has no name", "Gmail, t-online.de and many others refuse mail from a server without a name.", "Ask the provider of the server to set the reverse entry (PTR) to the name of the mail server."),
    "wrong_ptr": (10, "The name of a mail server does not lead back to it", "The other side checks both directions. If they do not fit, the mail looks forged.", "Make the A record of this name lead to the address of the server."),
    "generic_ptr": (4, "A mail server has the name of a home connection", "Names with numbers in them look like a home computer, filters give minus points.", "Ask the provider for a real name like mail.yourcompany.com."),
    "spf_missing": (12, "No SPF record", "Nobody can see which servers may send for you. Gmail needs SPF or DKIM from every sender.", "Write down all services that send mail for you, then make one SPF record with all of them."),
    "spf_duplicate": (10, "Two SPF records", "Two records count as none.", "Put both into one record."),
    "spf_permissive": (12, "SPF allows everybody", "+all means: every server in the world may send as you. Spammers look for such domains.", "Replace +all with -all after all your services are in the record."),
    "spf_no_enforcement": (4, "SPF without an end", "The record does not say what happens with other servers.", "End the record with -all, or ~all while you test."),
    "spf_lookups": (8, "SPF needs more than 10 look-ups", "The other side stops reading at 10. Services behind that count as not allowed.", "Delete services you no longer use, or send them over a subdomain."),
    "dmarc_missing": (8, "No DMARC record", "You do not learn who sends in your name, and large senders are refused by Gmail and Outlook.com.", "Start with a record that only watches: it changes nothing for your mail and sends you reports."),
    "dmarc_monitor_only": (2, "DMARC only watches", "Forged mail in your name is still delivered, and people complain about you.", "When all services pass for some weeks, go to quarantine, then to reject."),
    "dmarc_no_reporting": (1, "DMARC without reports", "Nobody tells you who sends in your name.", "Add rua=mailto: with a mailbox that somebody reads."),
}
WEIGHT = {3: 45, 2: 20, 1: 6, 0: 0}


def judge(r):
    """Points 0 to 100 and a colour. Listings count once per list; what belongs to a provider counts half, a website or another server a third. PURE"""
    lost, heavy = {}, False
    for h in r["hits"]:
        w = WEIGHT[LISTS[h["list"]]["weight"]] * (0.5 if h["shared"] else 1) * (0.35 if h["role"] in ("web", "other", "receives") else 1)
        lost[h["list"]] = max(lost.get(h["list"], 0), w)
        heavy |= LISTS[h["list"]]["weight"] == 3 and h["role"] in ("sends", "domain", "asked") and not h["shared"]
    points = max(0, 100 - int(round(sum(lost.values()) + sum(SETUP[i["key"]][0] for i in r["setup"]))))
    sure = all(x["state"] == "ok" for x in r["lists"] if x["key"] in ("spamhaus", "dbl") and (x["key"] == "spamhaus" or r["kind"] == "domain"))
    light = "red" if heavy or points < 50 else "yellow" if r["hits"] and any(lost.values()) or points < 85 else "green" if sure else "open"
    return points, light


def setup_issues(r, auth, named):
    """Faults of the setup, each once with its places. PURE"""
    out = {}

    def add(k, where=""):
        out.setdefault(k, []).append(where)
    for s in r["servers"]:
        st = named.get(s["ip"])
        if st and s["role"] in ("sends", "asked") and not s["shared"]:
            if st[0] in ("none", "wrong", "generic"):
                add({"none": "no_ptr", "wrong": "wrong_ptr", "generic": "generic_ptr"}[st[0]], "%s %s" % (s["ip"], st[1]))
    known = {"dmarc_partial": "dmarc_monitor_only"}
    for i in (auth or {}).get("issues", []):
        k = known.get(i["id"], i["id"])
        if k in SETUP:
            add(k)
    if r["lookups"] > 10:
        add("spf_lookups", "%d look-ups" % r["lookups"])
    return [{"key": k, "where": [w.strip() for w in v if w.strip()][:8]} for k, v in sorted(out.items(), key=lambda x: -SETUP[x[0]][0])]


def compare(old, new):
    """(new listings, listings that are gone), only for lists that were asked both times. PURE"""
    if not old:
        return [], []
    both = {x["key"] for x in old["lists"] if x["state"] == "ok"} & {x["key"] for x in new["lists"] if x["state"] == "ok"}
    a, b = ({(h["list"], h["what"]) for h in r["hits"] if h["list"] in both} for r in (old, new))
    return sorted(b - a), sorted(a - b)


def letters(r):
    """Ready to send. What only the company knows stands in brackets, we never claim a repair for it. PURE"""
    out, seen = [], set()
    for h in r["hits"]:
        L = LISTS[h["list"]]
        if h["shared"] or h["causes"][0][0] in ("neighbours", "network"):
            key = ("provider", h["via"] or h["what"])
            if key in seen:
                continue
            seen.add(key)
            hs = [x for x in r["hits"] if (x["via"] or x["what"]) == key[1]]
            out.append({"to": "Your provider" + (": " + h["via"] if h["via"] else ""), "subject": "Mail server on a blocklist: " + h["what"], "text":
                        "Hello,\n\nwe send and receive mail for %s through your servers. On %s these addresses stood on blocklists:\n\n%s\n\nPlease tell us until when you will have repaired the cause and removed the entries, or move our mail to a clean address.\n\nKind regards\n[name, company, telephone]" % (
                            r["target"], _day(r["ts"]), "\n".join("- %s: %s (%s)" % (x["what"], LISTS[x["list"]]["name"], x["causes"][0][1].split(". ")[0]) for x in hs[:12]))})
        elif h["list"] not in ("spamcop", "uce1", "gbudb"):                                                    # these do not take requests
            if (h["list"], h["what"]) in seen or len(out) >= 12:
                continue
            seen.add((h["list"], h["what"]))
            out.append({"to": L["name"], "subject": "Removal request for " + h["what"], "text":
                        "Hello,\n\nwe run %s%s. On %s it was listed by you: %s.\n\nCause we found: [what it was, and since when]\nWhat we have done: [for example: password changed, infected computer removed, form protected]\nSince [date and time] no more such mail has left our system. We watch the log every day.\n\nPlease remove the entry.\n\n[name, role]\n[mail address at %s]\n[telephone]" % (
                            h["what"], "" if h["role"] == "domain" else ", a server of " + r["target"], _day(r["ts"]), h["causes"][0][1], r["target"])})
    return out


def _day(t):
    return time.strftime("%d %b %Y", time.gmtime(t))


def records(r):
    """DNS lines to copy. PURE"""
    k = {i["key"] for i in r["setup"]}
    return [("_dmarc." + r["target"], "TXT", "v=DMARC1; p=none; rua=mailto:dmarc@" + r["target"], "Watches only, changes nothing for your mail. Make the mailbox first.")] if r["kind"] == "domain" and "dmarc_missing" in k else []


def bounce(text):
    """What a refused mail really says. -> [{who, means, todo, url}] and the server address in it. PURE"""
    t = " ".join(str(text or "").split())[:8000]
    hit = [b for b in BOUNCES if re.search(b[0], t, re.I)]
    if len(hit) > 1:
        hit = [b for b in hit if b[1] != "Filter of the other side"]
    ips = [i for i in dict.fromkeys(re.findall(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", t)) if all(int(p) < 256 for p in i.split(".")) and ipaddress.ip_address(i).is_global]
    return {"hits": [{"who": b[1], "means": b[2], "todo": b[3], "url": b[4]} for b in hit[:4]], "ips": ips[:3], "final": bool(re.search(r"(?<!\d)5\d\d[ -]|\b5\.\d\.\d", t))}


# ---------------------------------------------------------------- one run
def look(job, what, user, log=None, q=None, ask=None, write=None, known=lambda d: [], now=None, by="person"):
    """-> the result, stored"""
    now, log = now or time.time(), log or joblog.Silent()
    kind, t = target(what)
    if q is None:
        from .dnsq import Dns
        q = Dns()
    s = {"r": {"id": job, "kind": kind, "target": t, "ts": now, "servers": [], "services": {}, "nets": [], "lookups": 0, "spf": [], "mx": [], "blind": []}}
    r = s["r"]

    def setup(_s):
        if kind == "ip":
            r["servers"] = [{"ip": t, "role": "asked", "host": "", "shared": False, "via": ""}]
            log.say("One server address: " + t)
            return
        d = senders(t, q)
        if d["mx"] is None and d["spf"] is None:
            raise No("The name system gives no answer for %s. Is the domain written correctly? Try again in some minutes." % t)
        sv = list(d["servers"].values())
        for ip in known(t):
            if ip not in d["servers"]:
                sv.append({"ip": ip, "role": "other", "host": "", "shared": False, "via": ""})
        order = {"sends": 0, "receives": 1, "web": 2, "other": 3}
        sv.sort(key=lambda x: (order[x["role"]], x["shared"]))
        r.update(servers=sv[:MOST_IPS], cut=max(0, len(sv) - MOST_IPS), services=d["services"], nets=d["nets"], lookups=d["lookups"], spf=d["spf"], mx=d["mx"], blind=d["blind"])
        log.say("%d mail entries (MX), %d servers to check, services: %s" % (len(d["mx"] or []), len(r["servers"]), ", ".join(d["services"]) or "none of the large ones"))
        if d["nets"]:
            log.say("%d large networks in SPF are named in the report, not asked address by address." % len(d["nets"]))

    def names(_s):
        todo = [x["ip"] for x in r["servers"] if x["role"] in ("sends", "receives", "asked")]
        with ThreadPoolExecutor(max_workers=8) as ex:
            s["named"] = dict(zip(todo, ex.map(lambda ip: name_check(ip, q), todo)))
        for x in r["servers"]:
            if x["ip"] in s["named"]:
                x["name"], x["named"] = s["named"][x["ip"]][1], s["named"][x["ip"]][0]
        s["auth"] = None
        if kind == "domain":
            from .campaign import door
            door.path()
            import email_auth
            s["auth"] = email_auth.assess(t, txt_of=lambda n: q.get(n, "TXT"))
            r["dkim"] = s["auth"]["dkim_selectors"]
            r["dmarc"] = s["auth"]["dmarc"] if isinstance(s["auth"]["dmarc"], dict) else None
        r["setup"] = setup_issues(r, s["auth"], s["named"])
        log.say("%d faults in the mail setup: %s" % (len(r["setup"]), "; ".join(SETUP[i["key"]][1] for i in r["setup"][:5]) or "none"))

    def test(_s):
        log.say("Each list must know its test entry and must not know a clean one. %d lists." % len(LISTS))
        s["why"] = test_lists(q, log.say)

    def ask_(_s):
        ns = [] if kind == "ip" else list(dict.fromkeys([t, _apex(t)]))
        r["lists"], r["hits"], r["asked"] = ask_lists(r["servers"], ns, q, s["why"], log.say)
        log.say("%d questions asked, %d entries found" % (r["asked"], len(r["hits"])), "bad" if r["hits"] else "ok")

    def web(_s):
        r["reports"] = public_reports(t, ask, log.say) if kind == "domain" and ask else None

    def judge_(_s):
        o = _db().one("SELECT result FROM mr_run WHERE user=? AND domain=? AND state='ready' AND id<>? ORDER BY ts DESC LIMIT 1", user, t, job)
        old = json.loads(o["result"]) if o else None
        r["points"], r["light"] = judge(r)
        r["new"], r["gone"] = compare(old, r)
        r["before"] = {"ts": old["ts"], "points": old["points"]} if old else None
        log.say("%d of 100 points, colour: %s" % (r["points"], r["light"]))

    def write_(_s):
        r["letters"], r["said"] = letters(r), summary(r, write)
        rep = page(r)
        _db().run("UPDATE mr_run SET state='ready', light=?, points=?, result=?, report=? WHERE id=?", r["light"], r["points"], json.dumps(r, ensure_ascii=False), rep, job)
        log.say("%d letters are ready" % len(r["letters"]))
    _db().run("INSERT OR REPLACE INTO mr_run(id, user, org, domain, ts, state, by) VALUES (?,?,?,?,?,'working',?)", job, user, db.org_of(user) if "@" in user else "", t, now, by)
    try:
        steps.run([("setup", setup), ("names", names), ("test", test), ("ask", ask_), ("web", web), ("judge", judge_), ("write", write_)], {}, log=log)
    except Exception:
        _db().run("UPDATE mr_run SET state='failed' WHERE id=?", job)
        raise
    db.event(evt="mail_report", light=r["light"], points=r["points"], hits=len(r["hits"]), lists=sum(x["state"] == "ok" for x in r["lists"]), by=by)
    return r


def summary(r, write=None):
    """Our own sentences; a model may say them nicer, code checks that nothing is added."""
    off = [LISTS[x["key"]]["name"] for x in r["lists"] if x["state"] != "ok"]
    own = [h for h in r["hits"] if not h["shared"] and LISTS[h["list"]]["weight"]]
    s = []
    if own:
        s.append("%s stands on %d list%s: %s." % (r["target"], len({h["list"] for h in own}), "" if len({h["list"] for h in own}) == 1 else "s", ", ".join(dict.fromkeys(LISTS[h["list"]]["name"] for h in own))))
        s.append(CAUSES[max(own, key=lambda h: LISTS[h["list"]]["weight"])["causes"][0][0]]["name"] + ".")
    elif r["hits"]:
        s.append("Nothing of %s itself is listed. Entries exist for servers or networks of a provider." % r["target"])
    else:
        s.append("No entry on the %d lists that answered." % sum(x["state"] == "ok" for x in r["lists"]))
    if off:
        s.append("Not asked: %s." % ", ".join(off))
    if r["setup"]:
        s.append("The mail setup has %d fault%s, first: %s." % (len(r["setup"]), "" if len(r["setup"]) == 1 else "s", SETUP[r["setup"][0]["key"]][1]))
    plain = " ".join(s)
    if write and (own or r["setup"]):
        from .campaign import door
        from .redalerts import BANNED, fits
        t = " ".join(door.plain(write("Write 3 short sentences for the manager of a company: does its mail arrive, what is the most important problem, what comes first. Plain words, only from these facts, no other number, no dash.\n" + plain)).split())
        if 60 < len(t) < 700 and not BANNED.search(t) and fits(t, plain):
            return t
    return plain


# ---------------------------------------------------------------- the report
LIGHT = {"red": ("#b91c1c", "Mail is being refused or will be"), "yellow": ("#a16207", "Something is wrong, mail can land in spam"), "green": ("#15803d", "Clean"), "open": ("#475569", "Nothing found, but not every important list could be asked")}
ROLE = {"sends": "sends mail", "receives": "receives mail", "web": "website", "other": "other server of the company", "domain": "domain", "asked": "asked address"}
STATE = {"good": "name fits", "none": "no name", "wrong": "name leads elsewhere", "generic": "name of a home connection", "unknown": "not answered"}


def page(r):
    """The report as one page, ready to print. PURE"""
    e = lambda x: html.escape(str(x if x is not None else ""), quote=True)                                                                                # noqa: E731
    link = lambda u, t="": "<a href='%s' rel='noopener' target='_blank'>%s</a>" % (e(u), e(t or u)) if u else ""                                          # noqa: E731
    ul = lambda xs: "<ul>%s</ul>" % "".join("<li>%s</li>" % x for x in xs) if xs else ""                                                                  # noqa: E731
    col, word = LIGHT[r["light"]]
    by = {}
    for h in r["hits"]:
        by.setdefault(h["list"], []).append(h)
    sec = []
    first = []
    causes = list(dict.fromkeys(c[0] for h in sorted(r["hits"], key=lambda h: (-LISTS[h["list"]]["weight"], h["shared"])) for c in h["causes"]))
    for c in causes[:2]:
        first.append("<b>%s.</b> %s" % (e(CAUSES[c]["name"]), e(CAUSES[c]["fix"][0])))
    if r["hits"]:
        first.append("Only then ask for the removal. A removal without a repair lasts hours, and the next one takes longer.")
    first += ["<b>%s.</b> %s" % (e(SETUP[i["key"]][1]), e(SETUP[i["key"]][3])) for i in r["setup"][:3]]
    sec.append(("What comes first", ul(first[:5]) or "<p>Nothing to repair. Let the domain be watched, so that a new entry is seen the same day.</p>"))
    if r["before"]:
        sec.append(("Since the last look", "<p>%s: %d points. Today: %d points.</p>" % (_day(r["before"]["ts"]), r["before"]["points"], r["points"]) + ul(["New: %s on %s" % (e(w), e(LISTS[k]["name"])) for k, w in r["new"]] + ["Gone: %s from %s" % (e(w), e(LISTS[k]["name"])) for k, w in r["gone"]])))
    rows = "".join("<tr><td>%s<td>%s<td>%s<td>%s</tr>" % (e(x["ip"]), e(ROLE[x["role"]]) + (", shared, of " + e(x["via"]) if x["shared"] and x["via"] else ""), e(x.get("name") or x.get("host") or ""), e(STATE.get(x.get("named"), ""))) for x in r["servers"])
    sec.append(("Who sends your mail", ("<table><tr><th>Server<th>Task<th>Name<th>Check</tr>%s</table>" % rows if rows else "<p>No own server found.</p>")
                + ("<p><b>Large services:</b> %s. Thousands of companies share their servers, so an entry there is their work. What you can do: keep SPF and DKIM for them right.</p>" % e(", ".join(r["services"])) if r["services"] else "")
                + ("<p><b>Large networks in your SPF record:</b> %s. Every computer in them may send as you. Keep this as small as you can.</p>" % e(", ".join(n["net"] + (" (" + n["via"] + ")" if n["via"] else "") for n in r["nets"][:12])) if r["nets"] else "")
                + ("<p class='m'>%d more servers were not checked.</p>" % r["cut"] if r.get("cut") else "")))
    st = {"ok": "asked", "part": "asked in part", "off": "not asked"}
    rows = "".join("<tr><td><b>%s</b><td>%s<td>%s<td class='m'>%s</tr>" % (e(LISTS[x["key"]]["name"]), ("<span class='s' style='background:%s'>%s</span>" % (("#b91c1c" if LISTS[x["key"]]["weight"] > 1 else "#a16207"), "%d found" % len(by[x["key"]]))) if x["key"] in by else ("clean" if x["state"] == "ok" else e(st[x["state"]])),
                   {3: "high", 2: "middle", 1: "low", 0: "very low"}[LISTS[x["key"]]["weight"]], e(x["why"] or LISTS[x["key"]]["who"])) for x in r["lists"])
    sec.append(("The lists", "<table><tr><th>List<th>Result<th style='white-space:nowrap'>Weight<th>Who uses it</tr>%s</table><p class='m'>%d questions. Each list was tested first: it had to know its test entry and not to know a clean one. \"Not asked\" does not mean clean.</p>" % (rows, r.get("asked", 0))))
    for k in sorted(by, key=lambda k: -LISTS[k]["weight"]):
        L, hs = LISTS[k], by[k]
        sec.append(("Entry: " + L["name"], ul(["<b>%s</b> (%s%s): %s" % (e(h["what"]), e(ROLE[h["role"]]), ", of " + e(h["via"]) if h["via"] else "", e("; ".join(c[1] for c in h["causes"]))) for h in hs[:12]]) + "<p>%s</p><h3>How to come off this list</h3><ol>%s</ol><p><b>Where:</b> %s<br><b>How long:</b> %s<br><b>Cost:</b> %s</p>" % (
            e(L["who"]), "".join("<li>%s</li>" % e(x) for x in L["how"]), link(L["url"]), e(L["time"]), e(L["cost"]))))
    for c in causes:
        C = CAUSES[c]
        sec.append(("Cause: " + C["name"], "<p>%s</p><h3>Find it</h3>%s<h3>Repair it</h3>%s" % (e(C["why"]), ul(map(e, C["find"])), ul(map(e, C["fix"])))))
    if r["letters"]:
        sec.append(("Letters, ready to send", "<p>Fill in the brackets with the truth. The people at the lists read hundreds of these, a clear cause helps.</p>" + "".join("<details open><summary>%s</summary><p><b>Subject:</b> %s</p><pre>%s</pre></details>" % (e(x["to"]), e(x["subject"]), e(x["text"])) for x in r["letters"])))
    if r["kind"] == "domain":
        sec.append(("Your mail setup", ("".join("<div class='i'><b>%s</b>%s<br>%s<br><b>Repair:</b> %s</div>" % (e(SETUP[i["key"]][1]), " <span class='m'>%s</span>" % e(", ".join(i["where"])) if i["where"] else "", e(SETUP[i["key"]][2]), e(SETUP[i["key"]][3])) for i in r["setup"]) or "<p>SPF, DMARC and the names of the servers are in order.</p>")
                    + ("<p class='m'>SPF: %s</p>" % e(r["spf"][0]) if r["spf"] else "") + ("<p class='m'>DMARC: %s</p>" % e(r["dmarc"]["record"]) if r.get("dmarc") else "")
                    + "<p class='m'>DKIM: %s</p>" % (e("key found: " + ", ".join(r["dkim"])) if r.get("dkim") else "no key under the usual names. This is no proof that it is missing, its name can be anything.")
                    + "".join("<h3>Record to copy</h3><pre>%s  %s  \"%s\"</pre><p class='m'>%s</p>" % tuple(map(e, x)) for x in records(r))))
    elif r["setup"]:
        sec.append(("The name of the server", "".join("<div class='i'><b>%s</b><br>%s<br><b>Repair:</b> %s</div>" % tuple(map(e, SETUP[i["key"]][1:])) for i in r["setup"])))
    if r.get("reports"):
        sec.append(("Public reports about this domain", ul("%s %s" % (e(x["text"]), link(x["url"], urllib.parse.urlsplit(x["url"]).hostname)) for x in r["reports"])))
    sec.append(("The large mailboxes", "<p>Gmail, Microsoft, Yahoo and others keep own lists that nobody outside can ask. You see them only through your own account there.</p>" + "".join("<div class='i'><b>%s</b><br>%s<br>%s %s</div>" % (e(n), e(t), link(u), link(v)) for n, t, u, v in BOXES)))
    if r["hits"]:
        sec.append(("Plan", "<table><tr><td><b>Today</b><td>Find the cause in the log of the mail server, stop it, empty the queue. Tell important customers by telephone.</tr><tr><td><b>Tomorrow</b><td>Repair the setup, send the removal requests, one for each list.</tr><tr><td><b>After 3 days</b><td>Make this report again. Most entries have ended by then if the cause is gone.</tr><tr><td><b>After 4 weeks</b><td>DMARC from watching to quarantine. Two-step sign-in for all mailboxes. Limit of mails for each mailbox.</tr></table>"))
    blind = r["blind"] + (["public reports: the web search did not answer"] if r["kind"] == "domain" and r.get("reports") is None else [])
    sec.append(("How this was made", "<p>Only public records were read. We did not connect to a server of the company and sent no mail. The lists hold servers and domains, not single mail addresses. An entry can appear or go at any hour: this is the picture of %s UTC.</p>%s" % (time.strftime("%d %b %Y %H:%M", time.gmtime(r["ts"])), "<p><b>Not answered:</b> %s</p>" % e(", ".join(blind)) if blind else "")))
    body = "".join("<section><h2>%d. %s</h2>%s</section>" % (n, e(h), b) for n, (h, b) in enumerate(sec, 1))
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'><title>Mail reputation: %s</title><style>*{box-sizing:border-box}body{margin:0;font:15px/1.6 system-ui,Segoe UI,Arial,sans-serif;color:#1b2340;background:#f4f5fb}"
            "header{background:#17153b;color:#fff;padding:36px 20px}header>div,main{max-width:940px;margin:auto}h1{margin:0 0 6px;font-size:28px;overflow-wrap:anywhere}header p{margin:4px 0;color:#cfd0ea}main{padding:18px 20px 50px}section{background:#fff;border:1px solid #dfe2f0;border-radius:12px;padding:14px 22px;margin:14px 0}h2{margin:4px 0 8px;font-size:20px}h3{margin:12px 0 2px;font-size:15px}"
            ".v{display:flex;gap:18px;align-items:center;margin-top:16px;background:#fff;color:#1b2340;border-radius:12px;padding:14px 20px}.v b{font-size:38px;line-height:1}.v p{color:#1b2340}.s{color:#fff;border-radius:6px;padding:2px 9px;font-size:12px;white-space:nowrap}.m{color:#5a6280;font-size:13px}table{border-collapse:collapse;width:100%%}td,th{border-top:1px solid #e7e9f4;padding:7px 8px;text-align:left;vertical-align:top;overflow-wrap:anywhere}"
            ".i{border-top:1px solid #e7e9f4;padding:10px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f5fb;border-radius:8px;padding:12px;font:13px/1.5 Consolas,monospace}summary{font-weight:600;cursor:pointer;margin:8px 0}li{margin:5px 0}a{color:#4338ca;overflow-wrap:anywhere}@media print{body{background:#fff}section{break-inside:avoid}}@media(max-width:600px){.v{align-items:flex-start}td,th{padding:6px 4px;font-size:13px}}</style></head>"
            "<body><header><div><h1>Mail reputation: %s</h1><p>Does your mail arrive? %s UTC</p><div class='v'><b style='color:%s'>%d</b><div><span class='s' style='background:%s'>%s</span><p>%s</p></div></div></div></header><main>%s</main></body></html>") % (
        e(r["target"]), e(r["target"]), time.strftime("%d %b %Y %H:%M", time.gmtime(r["ts"])), col, r["points"], col, e(word), e(r["said"]), body)


# ---------------------------------------------------------------- start, watch
_lock, _t = threading.Lock(), {"t": None, "known": lambda u, d: []}


def _hands():
    from .campaign import door

    def ask(req):
        door.use(ORG)
        return door.ask(req)

    def write(p):
        door.use(ORG)
        return door.write(p, caller="mail-report")
    return ask, write


def go(job, what, user, known, by="person", hands=_hands, q=None):
    """One run with its live log. Two at the same time at most wait for each other: the lists ask for few questions."""
    log = joblog.start(job, user, "Mail reputation: " + what, STEPS, kind="mail")
    if _lock.locked():
        log.say("Another report is being made. This one starts when it is finished.")
    with _lock:
        ask, write = hands()
        try:
            r = look(job, what, user, log, q, ask, write, known, by=by)
        except No as e:
            log.fail(str(e))
            return None
        except Exception as e:
            log.fail("A fault stopped the report: %s: %s" % (type(e).__name__, str(e)[:160]))
            return None
        log.done("The report is ready: %d of 100 points." % r["points"])
        return r


def daily(now=None, send=None, known=lambda u, d: [], run=go):
    """Every watched domain once a day. A letter only when something is new or gone. -> how many letters"""
    now, n = now or time.time(), 0
    for w in _db().rows("SELECT * FROM mr_watch WHERE last<? ORDER BY last LIMIT 5", now - 20 * 3600):
        _db().run("UPDATE mr_watch SET last=? WHERE user=? AND domain=?", now, w["user"], w["domain"])
        r = run(db.nid("mr"), w["domain"], w["user"], lambda d, u=w["user"]: known(u, d), by="watch", hands=lambda: (None, None))
        if not r or not (r["new"] or r["gone"]):
            continue
        n += 1
        body = "Mail reputation of %s: %d of 100 points.\n\n%s\n\nThe report with the way out: https://herkos.net/app/mail\n\nYou get this letter because you let Herkos watch this domain. Switch it off on the same page." % (
            w["domain"], r["points"], "\n".join(["NEW on %s: %s" % (LISTS[k]["name"], x) for k, x in r["new"]] + ["GONE from %s: %s" % (LISTS[k]["name"], x) for k, x in r["gone"]]))
        if send is None:
            from . import notify
            send = lambda subj, text, to: notify.email(subj, text, to=to)                                                                             # noqa: E731
        send(("Blocklist: new entry for " if r["new"] else "Blocklist: entry gone for ") + w["domain"], body, w["user"])
    _db().run("DELETE FROM mr_run WHERE by='watch' AND ts<?", now - 30 * DAY)
    return n


def tick():
    """Off on the test server, like the alarm watch: one letter is enough."""
    if os.environ.get("SENTINEL", "1") == "0" or (_t["t"] is not None and _t["t"].is_alive()):
        return False
    _t["t"] = threading.Thread(target=lambda: daily(known=_t["known"]), name="mailwatch", daemon=True)
    _t["t"].start()
    return True


def build_router(may, known=lambda u, d: [], stop=lambda what: None, log=lambda **k: None):
    from fastapi import APIRouter, Depends, HTTPException
    from fastapi.responses import HTMLResponse, JSONResponse
    from pydantic import BaseModel
    r = APIRouter(prefix="/api/mail", tags=["mail"])
    _t["known"] = known

    class Ask(BaseModel):
        what: str = ""
        on: bool = True

    def clean(x):
        try:
            return target(x)
        except No as e:
            raise HTTPException(status_code=400, detail=str(e))

    def mine(i, user):
        return _db().one("SELECT * FROM mr_run WHERE id=? AND user=?", i, user) or _gone()

    def _gone():
        raise HTTPException(status_code=404, detail="not found")

    @r.get("")
    def board(user=Depends(may)):
        s = _db()
        rows = s.rows("SELECT id, domain, ts, state, by, light, points FROM mr_run WHERE user=? ORDER BY ts DESC LIMIT 40", user)
        for x in rows:
            if x["state"] == "working":
                v = joblog.view(x["id"])
                if not v or v["state"] in ("stopped", "failed"):
                    x["state"] = "failed"
        return {"runs": rows, "watch": [w["domain"] for w in s.rows("SELECT domain FROM mr_watch WHERE user=? ORDER BY domain", user)], "lists": [{"name": L["name"], "about": L["about"]} for L in LISTS.values()]}

    @r.post("")
    def start(a: Ask, user=Depends(may)):
        _k, t = clean(a.what)
        stop(t)
        s, day = _db(), time.time() - DAY
        run = s.one("SELECT id FROM mr_run WHERE user=? AND domain=? AND state='working' AND ts>?", user, t, time.time() - 1800)
        if run:
            return {"id": run["id"], "started": False}
        if s.one("SELECT COUNT(*) n FROM mr_run WHERE user=? AND ts>? AND by='person'", user, day)["n"] >= A_DAY or s.one("SELECT COUNT(*) n FROM mr_run WHERE ts>?", day)["n"] >= ALL_DAY:
            raise HTTPException(status_code=429, detail="Enough for today. The lists ask for few questions, try again tomorrow.")
        i = db.nid("mr")
        joblog.start(i, user, "Mail reputation: " + t, STEPS, kind="mail")
        s.run("INSERT INTO mr_run(id, user, org, domain, ts, state) VALUES (?,?,?,?,?,'working')", i, user, db.org_of(user), t, time.time())
        threading.Thread(target=go, args=(i, t, user, lambda d: known(user, d)), name="mailrep", daemon=True).start()
        log(evt="mail_report_start", user=user)
        return {"id": i, "started": True}

    @r.post("/bounce")
    def read_bounce(a: Ask, user=Depends(may)):
        """The text of a refused mail. It is read and forgotten: names of people stand in it."""
        return bounce(a.what)

    @r.post("/watch")
    def watch(a: Ask, user=Depends(may)):
        _k, t = clean(a.what)
        s = _db()
        if not a.on:
            s.run("DELETE FROM mr_watch WHERE user=? AND domain=?", user, t)
        elif s.one("SELECT COUNT(*) n FROM mr_watch WHERE user=?", user)["n"] >= WATCH:
            raise HTTPException(status_code=409, detail="%d domains can be watched." % WATCH)
        else:
            s.run("INSERT OR IGNORE INTO mr_watch(user, domain, ts, last) VALUES (?,?,?,?)", user, t, time.time(), time.time())
        return {"ok": True}

    @r.get("/{i}/report")
    def report(i: str, user=Depends(may)):
        return HTMLResponse(mine(i, user)["report"] or _gone(), headers={"Cache-Control": "no-store"})

    @r.get("/{i}/data")
    def data(i: str, user=Depends(may)):
        """For other programs."""
        x = mine(i, user)
        return JSONResponse(json.loads(x["result"]) if x["result"] else _gone(), headers={"Content-Disposition": 'attachment; filename="mail-reputation.json"'})

    @r.post("/{i}/delete")
    def drop(i: str, user=Depends(may)):
        _db().run("DELETE FROM mr_run WHERE id=?", mine(i, user)["id"])
        return {"ok": True}
    return r

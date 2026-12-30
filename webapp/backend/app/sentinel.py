"""sentinel.py - watches the big companies of Europe and Angola by itself and raises the alarm.

Nobody types a list. The companies come from Wikidata (CC0): the biggest of each country with their own website. What happens
to them is read from open sources, WHOLE LISTS that are compared here, so no source learns whom we watch:

    news        headlines about attacks from newspapers in 65 languages     GDELT, free, name the source     every hour
    claim       posts of ransomware groups                                  RansomLook, CC BY 4.0            every day
    fakes       new fake sites with the company's name, by week             CERT Polska; Phishing.Database (MIT)
    newborn     every name registered that day, about 380,000, all countries smet.cz, CC BY 4.0, name and link the source     every day
    breach      the company's own service on the list of known breaches     Have I Been Pwned, CC BY 4.0
    exposure    a device under fresh attack that answers at the company     Shodan's store, by CVE Radar
    lookalike   newly registered names that look like the company's         dnstwist (Apache 2.0) + public DNS

CODE FINDS, JEV READS, CODE DECIDES. A headline "X warns of attacks" is no attack on X: the judge says yes or no with a
probability, the thresholds are here. Without the judge a single headline is never a red alarm.

    RED      a group names the company, several papers report an attack on it, or its name is on a big wave of fake sites,
             or two different signs within 14 days                             -> Telegram and email at once, with a report
    WARNING  one sign alone                                                   -> one list a day

It is told to US. Nothing is written to a company: a person does that. A sign is never "hacked": the report says who claims what
and what is not known. The rule for a wave was measured on 129,410 real entries (docs/CVE_RADAR.md).
"""
import html
import json
import os
import re
import socket
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait

from . import leaks
from .campaign import store as db

ORG = "s4biz.io"
LANDS = {"AO": "Q916", "AT": "Q40", "BE": "Q31", "BG": "Q219", "CH": "Q39", "CY": "Q229", "CZ": "Q213", "DE": "Q183", "DK": "Q35", "EE": "Q191", "ES": "Q29", "FI": "Q33",
         "FR": "Q142", "GB": "Q145", "GR": "Q41", "HR": "Q224", "HU": "Q28", "IE": "Q27", "IS": "Q189", "IT": "Q38", "LT": "Q37", "LU": "Q32", "LV": "Q211", "MT": "Q233",
         "NL": "Q55", "NO": "Q20", "PL": "Q36", "PT": "Q45", "RO": "Q218", "SE": "Q34", "SI": "Q215", "SK": "Q214", "UA": "Q212"}
KINDS = "Q4830453 Q6881511 Q783794 Q891723 Q22687 Q270791 Q161726 Q46970 Q18388277 Q210167 Q1616075 Q134161 Q1589009 Q219577 Q658255"
WIKIDATA = "https://query.wikidata.org/sparql"
GDELT = ("https://api.gdeltproject.org/api/v2/doc/doc?mode=artlist&format=json&maxrecords=250&sort=datedesc&timespan=3h&query="
         + urllib.parse.quote('(ransomware OR cyberattack OR "cyber attack" OR "hacker attack")'))
PHISH = "https://phish.co.za/latest/phishing-domains-ACTIVE.txt"
UA = {"User-Agent": "Herkos-Sentinel/1.0 (+https://herkos.net)"}
NEWBORN, NB_DAYS = "https://smet.cz/nrd/data/", 63       # nine weeks: this one and eight to compare with
PER_LAND, WINDOW, DAY = 100, 14 * 86400, 86400
WAVE_RED, WAVE_MIN, WAVE_X = 20, 10, 4
PAPERS_RED, SURE, RED_A_DAY, QUIET = 3, 0.8, 8, 14 * 86400
CREDITS = int(os.environ.get("SENTINEL_CREDITS", "100"))          # Shodan pages a day for this job
ATTACK = re.compile(r"cyber|ransom|hack|malware|data (breach|leak|theft)|breach|leak|atak|w[łl]am|wyciek|angriff|datenleck|erpress|attaqu|pirat|fuite|ataque|ciber|filtra|attacc|violazion|"
                    r"[úu]tok|napad|r[ûu]nnak|t[aá]mad|aanval|datalek|angrep|angreb|attack|h[yy]+kk[äa]y|κυβερν|кибер|атак|хакер", re.I)
SCHEMA = """
CREATE TABLE IF NOT EXISTS sn_company(id TEXT PRIMARY KEY, name TEXT, domain TEXT, country TEXT, size INTEGER, seen REAL);
CREATE TABLE IF NOT EXISTS sn_hit(company TEXT, kind TEXT, title TEXT, url TEXT, who TEXT, day REAL, found REAL, ok INTEGER NOT NULL DEFAULT -1,
    PRIMARY KEY(company, kind, title));
CREATE INDEX IF NOT EXISTS ix_sn_hit ON sn_hit(day);
CREATE TABLE IF NOT EXISTS sn_alert(id TEXT PRIMARY KEY, company TEXT, name TEXT, country TEXT, level TEXT, kinds TEXT, why TEXT, ts REAL, state TEXT NOT NULL DEFAULT 'open',
    by TEXT NOT NULL DEFAULT '', report TEXT NOT NULL DEFAULT '', tg INTEGER NOT NULL DEFAULT 0, mail INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sn_mute(company TEXT, kind TEXT, until REAL, PRIMARY KEY(company, kind));
CREATE TABLE IF NOT EXISTS sn_name(domain TEXT, name TEXT, first REAL, PRIMARY KEY(domain, name));
CREATE TABLE IF NOT EXISTS sn_meta(k TEXT PRIMARY KEY, v TEXT);
"""
_ready = set()


def _db():
    if db.path() not in _ready:
        with db.con() as c:
            c.executescript(SCHEMA)
        _ready.add(db.path())
    leaks._db()
    return db


def meta(k, v=None, default=""):
    s = _db()
    if v is not None:
        s.run("INSERT OR REPLACE INTO sn_meta VALUES (?,?)", k, json.dumps(v))
        return v
    r = s.one("SELECT v FROM sn_meta WHERE k=?", k)
    return json.loads(r["v"]) if r else default


def on():
    """Off on the test server: it runs the same image, and one alarm is enough."""
    return os.environ.get("SENTINEL", "1") != "0"


def _get(url, stream=False, timeout=90):
    import requests
    r = requests.get(url, headers=UA, timeout=timeout, stream=stream)
    if r.status_code != 200:
        raise RuntimeError("HTTP %d" % r.status_code)
    return r.iter_lines(decode_unicode=True) if stream else r.json()


def _asked(name, fn, now):
    """Run one source. A silent one is remembered as "not checked", with the day it last answered."""
    try:
        n = fn()
        meta("src:" + name, {"ok": True, "at": now, "last": now})
        return n
    except Exception as e:
        old = meta("src:" + name, default={})
        meta("src:" + name, {"ok": False, "at": now, "last": old.get("last", 0), "why": type(e).__name__})
        print(json.dumps({"evt": "sentinel_source", "source": name, "err": type(e).__name__}), flush=True)
        return 0


# ---------------------------------------------------------------- who is watched
def query(cc):
    """Our own order of steps (optimizer "None"): size first, then country. Wikidata's own order gave up after a minute for Poland, this one
    took 8 seconds. The names are looked up last, for the chosen ones only."""
    ao = cc == "AO"                                              # Wikidata knows no number of employees for most Angolan companies: there all are taken
    return ("SELECT ?c ?cLabel ?web %s WHERE { { SELECT ?c (SAMPLE(?w) AS ?web) %s WHERE { hint:Query hint:optimizer \"None\". %s ?c wdt:P17 wd:%s. ?c wdt:P856 ?w. "
            "?c wdt:P31 ?t. VALUES ?t {%s} FILTER NOT EXISTS{?c wdt:P576 ?x} } GROUP BY ?c %s } "
            "SERVICE wikibase:label { bd:serviceParam wikibase:language \"en,pt,de,fr,es,it,pl,nl,mul\". } }") % (
        "" if ao else "?emp", "" if ao else "(MAX(?e) AS ?emp)", "" if ao else "?c wdt:P1128 ?e. FILTER(?e>=50)", LANDS[cc], " ".join("wd:" + q for q in KINDS.split()),
        "LIMIT 200" if ao else "ORDER BY DESC(?emp) LIMIT %d" % PER_LAND)


SHARED = re.compile(r"(^|\.)(negocio\.site|facebook\.com|linkedin\.com|instagram\.com|twitter\.com|x\.com|google\.com|wordpress\.com|blogspot\.com|wixsite\.com|sapo\.ao|iol\.pt|youtube\.com)$")


def companies(cc, get=None, now=None):
    """One country, new from Wikidata. A company that is gone there stays for 60 days."""
    now, s, n = now or time.time(), _db(), 0
    d = (get or (lambda u: _get(u, timeout=120)))(WIKIDATA + "?format=json&query=" + urllib.parse.quote(query(cc)))
    rows = d["results"]["bindings"]
    if not rows:
        raise RuntimeError("empty")
    for r in rows:
        i, name = r["c"]["value"].rsplit("/", 1)[-1], " ".join(str((r.get("cLabel") or {}).get("value") or "").split())[:100]
        host = db.clean_domain((r.get("web") or {}).get("value") or "")
        dom = _apex(host)
        if not dom or SHARED.search(dom) or SHARED.search(host):
            continue
        if re.fullmatch(r"Q\d+", name) or not name:
            name = dom.split(".")[0].title()
        s.run("INSERT INTO sn_company VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, domain=excluded.domain, country=excluded.country, size=excluded.size, "
              "seen=excluded.seen", i, name, dom, cc, int(float((r.get("emp") or {}).get("value") or 0)), now)
        n += 1
    s.run("DELETE FROM sn_company WHERE country=? AND seen<?", cc, now - 60 * DAY)
    meta("land:" + cc, now)
    return n


def _apex(host):
    from .campaign import door
    door.engine()
    import psl
    return psl.registrable(host) if host else ""


class Index:
    """All names at once: one pass over a list of 130,000 sites is a matter of seconds, not of 2,000 passes."""

    def __init__(self, rows):
        self.by, self.host, self.word, self.acro = {r["id"]: r for r in rows}, {}, {}, {}
        for r in sorted(rows, key=lambda r: -(r["size"] or 0)):         # one name, two companies: the bigger one
            w = [x for x in leaks._words(r["name"]) if x not in leaks.LEGAL]
            lab = re.sub(r"[^a-z0-9]", "", r["domain"].split(".")[0])
            for k in {"".join(w), lab}:
                if len(k) >= 5:
                    self.host.setdefault(k, r["id"])
            if w and len("".join(w)) >= 4:
                self.word.setdefault(tuple(w), r["id"])
            first = (re.findall(r"[A-Za-z0-9&]+", r["name"]) or [""])[0]
            if 3 <= len(first) <= 5 and first.isupper() and first.isalpha():
                self.acro.setdefault(first, r["id"])
        self.longest = max((len(k) for k in self.word), default=0)

    def of_host(self, host):
        """The company whose brand is a word of its own in this foreign name, or None."""
        parts = re.split(r"[.-]", str(host).lower())
        for n in (3, 2, 1):
            for i in range(len(parts) - n + 1):
                k = "".join(parts[i:i + n])
                c = self.host.get(k) or (self.acro.get(k.upper()) if n == 1 else None)
                if c:
                    d = self.by[c]["domain"]
                    return None if host == d or host.endswith("." + d) else c
        return None

    def of_title(self, title):
        """[ids] of the companies a headline names. A short name counts only in capitals."""
        w, out = leaks._words(title), []
        for n in range(min(self.longest, len(w)), 0, -1):
            for i in range(len(w) - n + 1):
                c = self.word.get(tuple(w[i:i + n]))
                if c and c not in out:
                    out.append(c)
        for a in set(re.findall(r"\b[A-Z]{3,5}\b", str(title))):
            c = self.acro.get(a)
            if c and c not in out:
                out.append(c)
        return out[:4]


def index():
    return Index(_db().rows("SELECT * FROM sn_company"))


def _hit(company, kind, title, url, who, day, now):
    return _db().run("INSERT OR IGNORE INTO sn_hit(company, kind, title, url, who, day, found) VALUES (?,?,?,?,?,?,?)", company, kind, str(title)[:220], str(url)[:400], str(who)[:80], day, now)


# ---------------------------------------------------------------- what happens to them
def news(ix, get, now):
    d = get(GDELT)
    n = 0
    for a in d.get("articles") or []:
        t = " ".join(str(a.get("title") or "").split())
        if not ATTACK.search(t) or not re.match(r"https?://", str(a.get("url") or "")):
            continue
        z = re.match(r"(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)", str(a.get("seendate") or ""))
        day = leaks._ts("%s-%s-%sT%s:%s" % z.groups()) if z else now
        for c in ix.of_title(t):
            n += _hit(c, "news", t, a["url"], a.get("domain") or "", day, now)
    return n


def claims(ix, get, now):
    n, doms = 0, {r["domain"]: r["id"] for r in ix.by.values()}
    for p in leaks.posts(get):
        c = next((doms[d] for h in re.findall(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", p["title"].lower()) for d in [".".join(h.split(".")[i:]) for i in range(h.count(".") + 1)] if d in doms), None)
        if c:
            n += _hit(c, "claim", p["title"], p["url"], p["by"], p["seen"], now)
            _db().run("UPDATE sn_hit SET ok=1 WHERE company=? AND kind='claim' AND title=?", c, p["title"])        # its own domain: no doubt
        else:
            for c in ix.of_title(p["title"])[:1]:
                n += _hit(c, "claim", p["title"], p["url"], p["by"], p["seen"], now)
    return n


def breaches(ix, get, now):
    doms, n = {r["domain"]: r["id"] for r in ix.by.values()}, 0
    for b in leaks.breaches(get):
        if b["domain"] in doms and b["seen"] > now - 30 * DAY:
            n += _hit(doms[b["domain"]], "breach", b["title"], b["url"], "Have I Been Pwned", b["seen"], now)
            _db().run("UPDATE sn_hit SET ok=1 WHERE company=? AND kind='breach'", doms[b["domain"]])
    return n


def is_wave(week, median):
    return week >= WAVE_MIN and week >= WAVE_X * max(median, 1)


def fakes(ix, get, now):
    """Fake sites of one company, by week. A brand with hundreds every week is no news; ten times the usual is."""
    per = {}
    for x in leaks.fakes(get):
        c = ix.of_host(x["title"])
        if c:
            per.setdefault(c, []).append((x["seen"], x["title"]))
    n = 0
    for c, xs in per.items():
        w = [sum(1 for t, _h in xs if now - (i + 1) * 7 * DAY < t <= now - i * 7 * DAY) for i in range(9)]
        med = sorted(w[1:9])
        med = (med[3] + med[4]) / 2.0
        if is_wave(w[0], med):
            new = sorted((h for t, h in xs if t > now - 7 * DAY))
            title = "%d new fake sites in 7 days, usually %g a week: %s" % (w[0], med, ", ".join(new[:4]))
            _db().run("DELETE FROM sn_hit WHERE company=? AND kind='wave' AND url=?", c, leaks.SOURCES["CERT Polska"])
            n += _hit(c, "wave", title, leaks.SOURCES["CERT Polska"], str(w[0]), now, now)
    return n


# A name that wants something from a customer: a login, a payment, a parcel, or a long number that makes the next one cheap.
TRAP = re.compile(r"\d{4,}|(^|[.-])(log-?[io]n\w*|sign-?in\w*|pay\d*|payments?\d*|platnosc\w*|faktur\w*|invoice\w*|billing|rechnung\w*|konto\w*|account\w*|verif\w*|bestatigung\w*|"
                  r"secur\w*|support|update\w*|ebok\w*|refund\w*|zwrot\w*|track\w*|parcel\w*|pa[ck]ket\w*|paczk\w*|delivery|dostaw?v?a\w*|colis|sms|help|service|kunden\w*|"
                  r"client\w*|bonus|voucher|invest\w*|inwest\w*)([.-]|$)")


def newborn(ix, get, now, pause=2.0):
    """Every name registered in the world, day by day. Kept are the names with a watched company's name AND a bait in it, with their
    day, so there are eight real weeks to compare with. Measured on 25 million real names of nine weeks and 41 big brands: 1,936
    names carried a brand, 160 of them a bait, and the baits were nearly all fraud. Two such names in a week that is usually quiet
    are a warning, ten are a wave. A few old days in each pass until all nine weeks are there."""
    s, n = _db(), 0
    days = [d["date"] for d in get(NEWBORN + "manifest.json")["days"][1:NB_DAYS + 1] if re.fullmatch(r"\d{4}-\d\d-\d\d", str(d.get("date")))]       # the first one is still growing
    if not days:
        raise RuntimeError("empty")
    done = [d for d in meta("nb:done", default=[]) if d in days]
    for d in [d for d in days if d not in done][:7]:
        t, lines = leaks._ts(d), 0
        for ln in get(NEWBORN + "daily/%s.txt" % d, True):
            lines += 1
            h = str(ln or "").strip().lower()
            c = ix.of_host(h) if TRAP.search(h) else None
            if c:
                s.run("INSERT OR IGNORE INTO sn_name VALUES (?,?,?)", "nrd:" + c, h, t)
        if lines < 1000:
            raise RuntimeError("short")
        done.append(d)
        meta("nb:done", done)
        time.sleep(pause)
    s.run("DELETE FROM sn_name WHERE domain LIKE 'nrd:%' AND first<?", now - (NB_DAYS + 7) * DAY)
    if len(done) < len(days):
        return 0
    end = leaks._ts(max(days)) + DAY
    for r in s.rows("SELECT domain, COUNT(*) n FROM sn_name WHERE domain LIKE 'nrd:%' AND first>=? GROUP BY domain HAVING n>=?", end - 7 * DAY, 2):
        c, xs = r["domain"][4:], s.rows("SELECT name, first FROM sn_name WHERE domain=?", r["domain"])
        w = [sum(1 for x in xs if end - (i + 1) * 7 * DAY <= x["first"] < end - i * 7 * DAY) for i in range(9)]
        med = sorted(w[1:])
        med = (med[3] + med[4]) / 2.0
        kind = "wave" if is_wave(w[0], med) else "lookalike"
        if c in ix.by and w[0] >= 3 * max(med, 0.5) and not s.one("SELECT 1 x FROM sn_hit WHERE company=? AND kind=? AND ok<>0 AND day>?", c, kind, now - 7 * DAY):
            new = sorted(x["name"] for x in xs if x["first"] >= end - 7 * DAY)
            n += _hit(c, kind, "%d new names like a login or payment page registered in 7 days, usually %g a week: %s" % (w[0], med, ", ".join(new[::max(1, len(new) // 6)][:6])),
                      "https://smet.cz/nrd/", str(w[0]), now, now)
    return n


def phish(ix, get, now):
    """Phishing.Database has no dates. Names that fit are remembered; the first look is the state of today and no alarm."""
    s, first = _db(), not meta("phish:first")
    seen = {(r["domain"], r["name"]) for r in s.rows("SELECT domain, name FROM sn_name WHERE domain LIKE 'phish:%'")}
    n, lines = 0, 0
    for ln in get(PHISH, True):
        h = str(ln or "").strip().lower()
        lines += 1
        c = ix.of_host(h) if "." in h and not h.startswith("#") else None
        if c and ("phish:" + c, h) not in seen:
            s.run("INSERT OR IGNORE INTO sn_name VALUES (?,?,?)", "phish:" + c, h, 0 if first else now)
            n += not first
    if lines < 1000:
        raise RuntimeError("short")
    meta("phish:first", now) if first else None
    for r in s.rows("SELECT domain, COUNT(*) n, GROUP_CONCAT(name, ', ') names FROM sn_name WHERE domain LIKE 'phish:%' AND first>? GROUP BY domain HAVING n>=?", now - 7 * DAY, WAVE_MIN):
        c = r["domain"][6:]
        if not s.one("SELECT 1 x FROM sn_hit WHERE company=? AND kind='wave' AND day>?", c, now - 7 * DAY):
            _hit(c, "wave", "%d new fake sites in 7 days: %s" % (r["n"], r["names"][:140]), "https://github.com/Phishing-Database/Phishing.Database", str(r["n"]), now, now)
    return n


SERIOUS = ("Firewall and VPN", "Virtualisation", "Mail and office")


def exposures(ix, get, now):
    """Devices under fresh attack that answer at a watched company, 50 companies in one question. `get` = notice's Shodan door."""
    from .campaign import notice
    radar, products = notice.engine()
    fresh = {}
    for r in radar.top():
        p = products.BY_KEY.get(r["key"])
        if p and p.find and p.group in SERIOUS and leaks._ts(r["since"]) > now - 45 * DAY:
            fresh.setdefault(r["key"], []).append(r)
    rows = sorted(ix.by.values(), key=lambda r: (r["country"] != "AO", -(r["size"] or 0)))
    jobs = [(k, f, i) for k in sorted(fresh) for f in products.BY_KEY[k].find for i in range(0, len(rows), 50)]
    def key(j):                                     # asked again for a new flaw, and every two weeks
        return "%d|%s|%s|%d|%s" % (now // WINDOW, j[0], max(r["cve"] for r in fresh[j[0]]), j[2], j[1])
    done, n = meta("exp:done", default=[]), 0
    todo = [j for j in jobs if key(j) not in set(done)][:CREDITS]
    for k, f, i in todo:
        batch = {r["domain"]: r["id"] for r in rows[i:i + 50]}
        d = notice.shodan("/shodan/host/search", get, query="hostname:%s %s" % (",".join(batch), f))
        for m in d.get("matches") or []:
            names = [str(x).lower() for x in m.get("hostnames") or []]
            c = next((batch[a] for a in batch for x in names if x == a or x.endswith("." + a)), None)
            for r in fresh[k] if c else []:
                h = notice.hit(m, r, now)
                if h:
                    n += _hit(c, "exposure", "%s, %s, attacked since %s: %s" % (r["name"], r["cve"], r["since"], notice.engine()[0].WORDS[h["level"]]), r["link"], h["level"], now, now)
                    _db().run("UPDATE sn_hit SET ok=1 WHERE company=? AND kind='exposure'", c)
                    break
        done.append(key((k, f, i)))
        meta("exp:done", done[-4000:])
    return n


def lookalikes(ix, now, resolve=None, make=None):
    """New names that look like a company's own. For companies with another sign and for those a person watches: 15 a day."""
    s = _db()
    doms = {json.loads(w["domains"])[0]: None for w in s.rows("SELECT domains FROM lw_watch") if json.loads(w["domains"])}
    for r in s.rows("SELECT DISTINCT company FROM sn_hit WHERE found>? AND ok<>0", now - WINDOW):
        if r["company"] in ix.by:
            doms[ix.by[r["company"]]["domain"]] = r["company"]
    by_dom, n = {r["domain"]: r["id"] for r in ix.by.values()}, 0

    def generate(d):
        import dnstwist
        f = dnstwist.Fuzzer(d)
        f.generate()
        soft = [x["domain"] for x in f.domains if x["fuzzer"] not in ("*original", "homoglyph", "bitsquatting", "subdomain")]
        return soft + [x["domain"] for x in f.domains if x["fuzzer"] == "homoglyph"][:300]

    def lives(x):
        try:
            socket.getaddrinfo(x, 443, proto=socket.IPPROTO_TCP)
            return True
        except (OSError, UnicodeError):
            return False
    for d in sorted(doms, key=lambda d: float(meta("twist:" + d, default=0) or 0))[:15]:
        if leaks.stop_reason(d):
            continue                                    # under attack: nobody looks up names around them
        cand, first = sorted(set((make or generate)(d)))[:600], not meta("twist:" + d, default=0)
        have = {r["name"] for r in s.rows("SELECT name FROM sn_name WHERE domain=?", d)}
        with ThreadPoolExecutor(24) as ex:
            fs = {ex.submit(resolve or lives, x): x for x in cand if x not in have}
            ok, _late = wait(fs, timeout=120)
            for x in sorted(fs[f] for f in ok if f.result()):
                s.run("INSERT OR IGNORE INTO sn_name VALUES (?,?,?)", d, x, 0 if first else now)
            ex.shutdown(wait=False, cancel_futures=True)
        meta("twist:" + d, now)
        new = s.rows("SELECT name FROM sn_name WHERE domain=? AND first>? ORDER BY name", d, now - 7 * DAY)
        c = doms[d] or by_dom.get(d)
        if c and len(new) >= 3:
            n += _hit(c, "lookalike", "%d new names that look like %s: %s" % (len(new), d, ", ".join(x["name"] for x in new[:5])), "https://github.com/elceef/dnstwist", str(len(new)), now, now)
            s.run("UPDATE sn_hit SET ok=1 WHERE company=? AND kind='lookalike'", c)
    return n


# ---------------------------------------------------------------- is it really about them?
ASK = {"news": "The headline says that the company {name} itself was attacked, hacked, shut down by an attack or had its data stolen. It is false when {name} only warns, comments, "
               "sells protection, is a customer of the attacked company, or when the word means something else.",
       "claim": "The text names the company {name} from {country} (website {domain}) as a victim, not another company with a similar name.",
       "wave": "These web addresses pretend to belong to the company {name} (website {domain}), for example to its payments, invoices or customer login. "
               "It is false when they look like names of other people or firms, or like names the company registered itself."}
ASK["lookalike"] = ASK["wave"]


def judge(ix, now, yes=None):
    """Jev reads what code can not. Unknown stays -1. At most 60 questions in one pass."""
    from .campaign import door
    if yes is None:
        door.engine()
        import jev
        yes = lambda state, q: jev.yes(state, q, caller="sentinel")          # noqa: E731
    n = 0
    for h in _db().rows("SELECT * FROM sn_hit WHERE ok=-1 AND kind IN ('news','claim','wave','lookalike') AND day>? ORDER BY found DESC LIMIT 60", now - WINDOW):
        c = ix.by.get(h["company"])
        if not c:
            continue
        p = yes({"text": h["title"], "from": h["who"]}, {"q": ASK[h["kind"]].format(name=c["name"], country=c["country"], domain=c["domain"])}).get("q")
        if p is None:
            return n                                   # the judge is off or tired: later
        # yes 1, no 0, a doubt -2: it proves nothing, and the same question is not paid again every ten minutes
        _db().run("UPDATE sn_hit SET ok=? WHERE company=? AND kind=? AND title=?", 1 if p >= SURE else 0 if p <= 1 - SURE else -2, h["company"], h["kind"], h["title"])
        n += 1
    return n


# ---------------------------------------------------------------- red, warning or nothing
def weigh(hits, now):
    """PURE. (level, [kinds], [why]) of one company. Only signs that are proven, or not contradicted, count."""
    hits = [h for h in hits if h["ok"] != 0 and h["day"] > now - WINDOW]
    k = {}
    for h in hits:
        k.setdefault(h["kind"], []).append(h)
    red, why = False, []
    if any(h["ok"] == 1 for h in k.get("claim", [])):
        red = True
        why.append("a criminal group names it as a victim")
    sure = [h for h in k.get("news", []) if h["ok"] == 1 and h["day"] > now - 2 * DAY]
    papers, all_ = {h["who"] for h in sure}, {h["who"] for h in k.get("news", []) if h["day"] > now - 2 * DAY}
    if len(papers) >= PAPERS_RED or len(all_) >= 2 * PAPERS_RED:
        red = True
        why.append("%d newspapers report an attack on it" % max(len(papers), len(all_)))
    big = [h for h in k.get("wave", []) if int(h["who"] or 0) >= WAVE_RED and h["ok"] == 1]
    if big:
        red = True
        why.append("a big wave of fake sites uses its name")
    # An unread headline or a short name alone is no second sign: only proven ones add up.
    # A product that is merely visible plus some registered names is the normal day of every big company.
    proven = sorted({h["kind"] for h in hits if h["ok"] == 1})
    strong = {h["kind"] for h in hits if h["ok"] == 1 and (h["kind"] in ("claim", "news", "wave", "breach") or (h["kind"] == "exposure" and h["who"] in ("tested", "version")))}
    if len(proven) >= 2 and strong and not red:
        red = True
        why.append("%d different signs in 14 days: %s" % (len(proven), ", ".join(NAMES[x] for x in proven)))
    kinds = sorted(k)
    return ("RED" if red else "WARNING" if proven else ""), kinds, why


NAMES = {"news": "press reports", "claim": "claim of a criminal group", "wave": "wave of fake sites", "breach": "known data breach", "exposure": "device under fresh attack, visible from outside",
         "lookalike": "new lookalike names"}
SIGNS = (("exposure", "A firewall, VPN, mail or management server of a kind that attackers use right now answers on the internet"), ("wave", "Many new fake sites with the company's name"),
         ("lookalike", "Newly registered names that look like the company's"), ("breach", "Accounts of the company's own service in a known breach"),
         ("claim", "A ransomware group names the company"), ("news", "Newspapers report an attack"))
DO = {"exposure": "Compare the version of the named device with the maker's page today, install the update, and look for a break-in since the date of the first attacks.",
      "wave": "Warn customers and staff about the fake sites, report them for take-down, and check whether customer logins were used from new places.",
      "lookalike": "Check who registered the names, block them in the mail gateway, and warn the finance team about false invoices.",
      "breach": "Reset the passwords of the named service and check whether staff used the same password elsewhere.",
      "claim": "Do not contact the group. Keep logs and disk images, check for large uploads in the last 30 days, and prepare the legal notices.",
      "news": "Keep evidence, separate the affected part, and look for the way in before anything is rebuilt."}


def report(c, level, why, hits, now):
    """The warning report as one HTML file. What we see, what it may mean, what nobody knows, what to do, and a text for the company."""
    e = lambda x: html.escape(str(x or ""), quote=True)          # noqa: E731
    day = lambda t: time.strftime("%d %b %Y %H:%M UTC", time.gmtime(t)) if t else ""          # noqa: E731
    hits = [h for h in hits if h["ok"] != 0 and h["day"] > now - WINDOW]
    kinds = {h["kind"] for h in hits}
    rows = "".join("<tr><td><b>%s</b></td><td>%s%s</td><td>%s</td><td>%s</td></tr>" % (
        e(NAMES[h["kind"]]), e(h["title"]), "" if h["ok"] == 1 else " <i>(not confirmed)</i>", e(h["who"] if h["kind"] in ("news", "claim") else ""),
        "<a href='%s'>source</a>, %s" % (e(h["url"]), e(day(h["day"]))) if h["url"].startswith("https://") or h["url"].startswith("http://") else e(day(h["day"]))) for h in hits[:40])
    src = {n: meta("src:" + n, default={}) for n in ("news", "claim", "fakes", "newborn", "breach", "exposure", "lookalike")}
    of = {"wave": "newborn" if (meta("src:newborn", default={}) or {}).get("ok") else "fakes"}
    pattern = "".join("<tr><td>%s</td><td>%s</td></tr>" % (e(t), "<b class='y'>seen</b>" if k in kinds else "not seen" if src.get(of.get(k, k), {}).get("ok") else "not checked") for k, t in SIGNS)
    todo = "".join("<li>%s</li>" % e(DO[k]) for k, _t in SIGNS if k in kinds)
    sure = [h for h in hits if h["ok"] == 1] or hits                  # a stranger is told only what is proven
    text = ("Hello,\n\nwe are S4Biz, a cyber security and research company. In open sources we saw signs that concern %s:\n\n%s\n\nWe did not access any of your systems, and we do not know whether "
            "something happened inside. Please let your security team look at it today.\n\n%s\n\nOur help with this is free. If you have a question, just answer.\n\nKind regards"
            % (c["name"], "\n".join("- " + h["title"] + ("  " + h["url"] if h["url"] else "") for h in sure[:6]), "\n".join("- " + DO[k] for k, _t in SIGNS if k in {h["kind"] for h in sure})))
    color = "#b91c1c" if level == "RED" else "#b45309"
    return ("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>%s: %s</title><style>"
            "body{font:15px/1.5 Arial,sans-serif;color:#1f2937;max-width:900px;margin:0 auto;padding:24px}h1{background:%s;color:#fff;padding:18px 20px;border-radius:10px;font-size:22px}"
            "h2{font-size:17px;margin:26px 0 8px}table{border-collapse:collapse;width:100%%}td,th{border:1px solid #d1d5db;padding:7px 9px;text-align:left;vertical-align:top;overflow-wrap:anywhere}"
            ".y{color:#b91c1c}pre{white-space:pre-wrap;background:#f3f4f6;padding:14px;border-radius:8px;font:14px/1.5 Arial,sans-serif}</style>"
            "<h1>%s: %s (%s)</h1><p>%s. Website: %s. Made by code on %s.</p>"
            "<h2>Why</h2><ul>%s</ul><h2>What we see</h2><table><tr><th>Sign</th><th>What</th><th>Who says it</th><th>Source, day</th></tr>%s</table>"
            "<h2>The pattern before and during big attacks</h2><table><tr><th>Sign</th><th>Here</th></tr>%s</table>"
            "<h2>What nobody knows from outside</h2><p>Whether somebody is inside, how he came in, and whether data left. A claim of a criminal group can be a lie. A fake site attacks the customers "
            "of a company and does not show that its servers are open.</p>"
            "<h2>What the company should do today</h2><ol>%s</ol><h2>Text for the company, a person sends it</h2><pre>%s</pre>"
            "<p>Sources: GDELT Project, RansomLook (CC BY 4.0), Have I Been Pwned (CC BY 4.0), CERT Polska, Phishing.Database, new names by <a href='https://smet.cz/'>smet.cz</a> (CC BY 4.0), Shodan, CISA, Wikidata.</p></html>") % (
        "RED ALERT" if level == "RED" else "Warning", e(c["name"]), color, "RED ALERT WARNING" if level == "RED" else "Warning", e(c["name"]), e(c["country"]),
        "Several signs from open sources", e(c["domain"]), e(day(now)), "".join("<li>%s</li>" % e(w) for w in why) or "<li>one sign alone</li>", rows, pattern, todo, e(text))


def _send_red(c, why, page, now, tg=True, mail=True):
    """Telegram and email, each on its own: one that fails does not silence the other."""
    from . import notify
    head = "RED ALERT WARNING: %s (%s)" % (c["name"], c["country"])
    body = "%s\n\n%s\n\nWebsite: %s\nThe report is attached. Nobody at the company was written to.\nhttps://herkos.net/app/campaign" % (head, "\n".join("- " + w for w in why), c["domain"])
    name = "RED_ALERT_%s_%s.html" % (re.sub(r"[^A-Za-z0-9]+", "_", c["name"])[:40].strip("_"), time.strftime("%Y-%m-%d", time.gmtime(now)))
    # With a button notify.telegram sends plain text: one "_" in a company's name made Telegram refuse a whole alarm once.
    t = m = False
    if tg:
        t = notify.telegram("\U0001F6A8\U0001F6A8\U0001F6A8 " + body, reply_markup={"inline_keyboard": [[{"text": "Open Leak watch", "url": "https://herkos.net/app/campaign"}]]})
        notify.telegram_document(name, page.encode("utf-8"), head)
    if mail:
        m = notify.email("\U0001F6A8 " + head, body, attachments=[(name, page.encode("utf-8"), "text", "html")])
    db.event(evt="sentinel_red", telegram=bool(t), email=bool(m))
    return bool(t), bool(m)


def decide(ix, now, send=None):
    """Weigh every company with a fresh sign. One red alarm for a company until a NEW kind of sign comes. -> [names in red]"""
    s, out = _db(), []
    muted = {(r["company"], r["kind"]) for r in s.rows("SELECT company, kind FROM sn_mute WHERE until>?", now)}
    today = s.one("SELECT COUNT(*) n FROM sn_alert WHERE level='RED' AND ts>?", now - DAY)["n"]
    for r in s.rows("SELECT DISTINCT company FROM sn_hit WHERE day>? AND ok<>0", now - WINDOW):
        c = ix.by.get(r["company"])
        if not c:
            continue
        hits = [h for h in s.rows("SELECT * FROM sn_hit WHERE company=? AND day>? ORDER BY kind, day DESC", c["id"], now - WINDOW) if (c["id"], h["kind"]) not in muted]
        level, _all, why = weigh(hits, now)
        kinds = sorted({h["kind"] for h in hits if h["ok"] == 1} | ({"news"} if any("newspapers" in w for w in why) else set()))
        old = s.one("SELECT * FROM sn_alert WHERE company=? AND ts>? ORDER BY ts DESC", c["id"], now - QUIET)
        if not level or (old and (level != "RED" or old["level"] == "RED") and set(kinds) <= set(json.loads(old["kinds"]))):
            continue
        page = report(c, level, why, hits, now)
        i = db.nid("sa")
        s.run("INSERT INTO sn_alert(id, company, name, country, level, kinds, why, ts, report) VALUES (?,?,?,?,?,?,?,?,?)", i, c["id"], c["name"], c["country"], level, json.dumps(kinds), json.dumps(why), now, page)
        if level != "RED":
            continue
        out.append(c["name"])
        if {"claim", "news"} & set(kinds) and not leaks.stop_reason(c["domain"]):
            leaks.mark(ORG, c["name"], [c["domain"]], "red alert: " + "; ".join(why), "sentinel")
        today += 1
        if today > RED_A_DAY:
            s.run("UPDATE sn_alert SET tg=2, mail=2 WHERE id=?", i)
        if today == RED_A_DAY + 1:
            from . import notify
            notify.fire_and_forget(notify.both, "More red alerts today", "More than %d companies are in red today. The rest stands on the page Leak watch." % RED_A_DAY)
    # Told only when Telegram AND Gmail said yes. A channel that failed is tried again in every pass for a day.
    for a in s.rows("SELECT * FROM sn_alert WHERE level='RED' AND state='open' AND ts>? AND (tg=0 OR mail=0)", now - DAY):
        if a["company"] in ix.by:
            t, m = (send or _send_red)(ix.by[a["company"]], json.loads(a["why"]), a["report"], now, not a["tg"], not a["mail"])
            s.run("UPDATE sn_alert SET tg=MAX(tg,?), mail=MAX(mail,?) WHERE id=?", int(bool(t)), int(bool(m)), a["id"])
    return out


def digest(now, send=None):
    """The warnings of the last day in ONE message, and the sources that are silent. Nothing new, no message."""
    s = _db()
    rows = s.rows("SELECT name, country, kinds FROM sn_alert WHERE level='WARNING' AND ts>? ORDER BY country, name", now - DAY)
    quiet = [k for k in ("news", "claim", "fakes", "newborn", "breach", "exposure") if (lambda m: m and not m.get("ok") and now - (m.get("last") or 0) > 3 * DAY)(meta("src:" + k, default={}))]
    if not rows and not quiet:
        return ""
    body = "\n".join("%s  %s: %s" % (r["country"], r["name"], ", ".join(NAMES[k] for k in json.loads(r["kinds"]))) for r in rows[:60]) or "No new warning."
    if quiet:
        body += "\n\nNOT CHECKED for more than 3 days: " + ", ".join(quiet)
    if send is None:
        from . import notify
        notify.telegram("Warning report, %d companies\n\n%s" % (len(rows), body), reply_markup={"inline_keyboard": [[{"text": "Open Leak watch", "url": "https://herkos.net/app/campaign"}]]})
        notify.email("Warning report: %d companies with one sign" % len(rows), body + "\n\nOne sign alone is no alarm. https://herkos.net/app/campaign")
    else:
        send(body)
    return body


# ---------------------------------------------------------------- the clock
def _due(k, every, now):
    if now - float(meta("at:" + k, default=0) or 0) < every:
        return False
    meta("at:" + k, now)
    return True


def work(now=None, get=None, shodan=None, yes=None, send=None, tell=None, resolve=None, make=None):
    """One pass. Every source has its own clock; a fault in one stops none of the others. -> [names in red]"""
    now, g = now or time.time(), get or _get
    cc = min(LANDS, key=lambda c: (float(meta("land:" + c, default=0) or 0), c != "AO"))
    if now - float(meta("land:" + cc, default=0) or 0) > 7 * DAY:
        _asked("companies", lambda: companies(cc, get, now), now)              # one country in one pass, the first round takes some hours
        if meta("src:companies", default={}).get("ok") is False:
            meta("land:" + cc, now - 7 * DAY + 3 * 3600)                       # this one again in three hours, the next country now
    ix = index()
    if not ix.by:
        return []
    if _due("news", 3600, now):
        _asked("news", lambda: news(ix, g, now), now)
    # Every three hours: until the nine weeks are loaded, and later the new day comes when it is closed. Loaded days are not asked again.
    if _due("newborn", 3 * 3600, now):
        _asked("newborn", lambda: newborn(ix, g, now, 0 if get else 2.0), now)
    if _due("daily", DAY, now):
        _asked("claim", lambda: claims(ix, g, now), now)
        _asked("breach", lambda: breaches(ix, g, now), now)
        _asked("fakes", lambda: fakes(ix, g, now), now)
        _asked("phishing", lambda: phish(ix, g, now), now)
        _asked("exposure", lambda: exposures(ix, shodan, now), now)
        _asked("lookalike", lambda: lookalikes(ix, now, resolve, make), now)
        _db().run("DELETE FROM sn_hit WHERE found<?", now - 180 * DAY)
        _db().run("UPDATE sn_alert SET report='' WHERE ts<?", now - 365 * DAY)
    judge(ix, now, yes)
    red = decide(ix, now, send)
    if time.gmtime(now).tm_hour >= 7 and _due("digest", 20 * 3600, now):
        digest(now, tell)
    return red


_t = {"t": None}


def tick():
    """Called by the campaign's loop every ten minutes. Its own thread: a slow list never holds up a letter."""
    if not on() or (_t["t"] is not None and _t["t"].is_alive()):
        return False

    def go():
        try:
            work()
        except Exception as e:
            print(json.dumps({"evt": "sentinel_fault", "err": "%s: %s" % (type(e).__name__, str(e)[:160])}), flush=True)
    _t["t"] = threading.Thread(target=go, name="sentinel", daemon=True)
    _t["t"].start()
    return True


# ---------------------------------------------------------------- the page
def board():
    s, now = _db(), time.time()
    al = s.rows("SELECT id, name, country, level, kinds, why, ts, state FROM sn_alert WHERE ts>? ORDER BY level='RED' DESC, ts DESC LIMIT 80", now - 30 * DAY)
    for a in al:
        a["kinds"], a["why"] = json.loads(a["kinds"]), json.loads(a["why"])
    return {"on": on(), "companies": s.one("SELECT COUNT(*) n FROM sn_company")["n"], "countries": s.one("SELECT COUNT(DISTINCT country) n FROM sn_company")["n"], "alerts": al,
            "sources": [dict(name=k, **{x: v for x, v in meta("src:" + k, default={}).items() if x in ("ok", "last")}) for k in ("companies", "news", "claim", "fakes", "newborn", "phishing", "breach", "exposure", "lookalike")]}


def page_of(i):
    r = _db().one("SELECT name, level, report FROM sn_alert WHERE id=?", i)
    return r if r and r["report"] else None


def false_alarm(i, by):
    """"This is not them": the signs of this alarm say nothing for 60 days, and the mark "under attack" goes away."""
    s = _db()
    a = s.one("SELECT * FROM sn_alert WHERE id=?", i)
    if not a:
        return False
    for k in json.loads(a["kinds"]):
        s.run("INSERT OR REPLACE INTO sn_mute VALUES (?,?,?)", a["company"], k, time.time() + 60 * DAY)
    s.run("UPDATE sn_alert SET state='false', by=? WHERE id=?", by, i)
    s.run("UPDATE lw_incident SET closed=? WHERE company=? AND by='sentinel' AND closed=0", time.time(), a["name"])
    return True

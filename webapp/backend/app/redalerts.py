"""redalerts.py - the security news of the day, and for the big incidents a full report that answers: what do I do now?

    COLLECT  the headlines of the large security sources, every hour. Kept are title, link, day and source. No text of an article is shown
    WEIGH    the same incident in several sources is one case. Code counts, Jev says whether many companies must act, code decides: RED or news
    DEEP     a LangGraph graph: search -> prove -> write -> check -> ready. The web search (Exa, behind DigitalOcean's key) answers three questions. A row is kept only
             when its sentence stands word for word in a page of the search and every number in it stands there too
    REPORT   the proven facts with their links, and what to do by kind of incident (alert_ways.py, written by people)
    POST     one click by a person: the report gets its public address and the text for LinkedIn is ready. The person presses Post at LinkedIn

Nothing is public before that click. No system of anybody is touched: public pages only. What nobody knows is said as "not known".
It belongs to one house: only accounts of S4Biz see it. Purse of its own (ORG), at most DEEP_A_DAY reports a day by itself.
"""
import hashlib
import html
import json
import os
import re
import threading
import time
import urllib.parse
from email.utils import parsedate_to_datetime

from . import alert_mind, joblog, steps
from .alert_ways import POST, READERS, WAYS
from .campaign import store as db

ORG, HOUSE, DAY = "herkos-alerts", "s4biz.io", 86400
SITE = "https://herkos.net"
DEEP_A_DAY, RED_SCORE, SURE, KEEP = 3, 5, 0.8, 30 * DAY
# Each address answered with a feed on 1 Jan 2027, but for Microsoft and Unit 42, which are tried and named as silent when they are.
FEEDS = {
    "The Hacker News": "https://feeds.feedburner.com/TheHackersNews", "BleepingComputer": "https://www.bleepingcomputer.com/feed/", "SecurityWeek": "https://www.securityweek.com/feed/",
    "The Record": "https://therecord.media/feed", "Dark Reading": "https://www.darkreading.com/rss.xml", "Krebs on Security": "https://krebsonsecurity.com/feed/",
    "The Register": "https://www.theregister.com/security/headlines.atom", "Help Net Security": "https://www.helpnetsecurity.com/feed/", "Cisco Talos": "https://blog.talosintelligence.com/rss/",
    "SANS Internet Storm Center": "https://isc.sans.edu/rssfeed.xml", "CERT-EU": "https://cert.europa.eu/publications/security-advisories-rss",
    "Microsoft Security": "https://www.microsoft.com/en-us/security/blog/feed/", "Palo Alto Unit 42": "https://unit42.paloaltonetworks.com/feed/",
}
OFFICIAL = {"CERT-EU"}
BAD = re.compile(r"(?i)\b(breach\w*|hack(ed|ers?|s|ing)?|stole\w*|steal\w*|theft|leak\w*|expos\w+|exploit\w*|zero[- ]day|0-day|ransom\w*|extort\w*|compromis\w*|backdoor\w*|hijack\w*|malicious|poisoned|infostealer|supply[- ]chain|critical|attack\w*|vulnerab\w*|flaws?|rce)\b")
HARD = re.compile(r"(?i)\b(breach\w*|stole\w*|theft|exploited|exploit (?!pric)|zero[- ]day|0-day|ransom\w*|hijack\w*|backdoor\w*|poisoned|compromis\w*|actively|in the wild|data leak)\b")
MANY = re.compile(r"(?i)\b(customers?|credentials?|api keys?|tokens?|passwords?|all versions|millions?|servers?|packages?|npm|pypi|cloud|vpn|firewall)\b")
NOISE = re.compile(r"(?i)\b(webinar|podcast|stormcast|product showcase|sponsored|interview|how to|why |predictions?|hottest|in other news|recap|threatsday|weekly|newsletter|survey|report finds|course|deals?)\b")
TYPE = (("package", r"(?i)\b(npm|pypi|package\w*|extension|plugin|github action|supply[- ]chain|typosquat\w*|rubygems|crate)\b"), ("extortion", r"(?i)\b(ransom\w*|extort\w*|demand)\b"),
        ("flaw", r"(?i)(\bCVE-\d{4}-\d+|\b(flaws?|vulnerabilit\w+|zero[- ]day|0-day|rce|patch\w*|exploit\w*)\b)"), ("login", r"(?i)\b(phish\w*|social engineering|password spray\w*|mfa|help ?desk|sim swap\w*)\b"),
        ("supplier", r"(?i)\b(breach\w*|stole\w*|customers?|data)\b"))
COMMON = set("""the a an and or of in on to for from with by after as at new over via into how why what who when its his her their this that these are is was were be been has have had not no
critical flaw flaws bug bugs hackers hacker attack attacks attackers data breach breaches says said hit hits exploit exploits exploited zero day warns warning urges patch patches patched users customers security cyber
cyberattack cyberattacks malware ransomware group groups using used use via stolen steal steals million millions people systems system software servers server linux windows google microsoft apple cloud agent agents
code open source ai us u.s uk eu chinese russian north korean iran korea china russia company companies confirms confirmed discloses disclosed exposes exposed could allow lets let may multiple active actively
execution cisa fbi nsa ncsc bsi enisa cert federal agencies github android chrome firefox macos ios pypi php vpn apk oauth admin console endpoint cvss cvvs cvv email emails execution remote rce root access privilege escalation vulnerability vulnerabilities days week month year top first two three four five six seven eight credentials keys api tokens records more than million""".split())
SCHEMA = """
CREATE TABLE IF NOT EXISTS ra_news(id TEXT PRIMARY KEY, title TEXT, about TEXT, url TEXT, source TEXT, day REAL, found REAL, line TEXT NOT NULL DEFAULT '', case_id TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_ra_news ON ra_news(day);
CREATE TABLE IF NOT EXISTS ra_case(id TEXT PRIMARY KEY, slug TEXT UNIQUE, name TEXT, title TEXT, kind TEXT, red INTEGER NOT NULL DEFAULT 0, judged REAL NOT NULL DEFAULT -1, score INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'news', step TEXT NOT NULL DEFAULT '', work TEXT NOT NULL DEFAULT '{}', report TEXT NOT NULL DEFAULT '', post TEXT NOT NULL DEFAULT '', why TEXT NOT NULL DEFAULT '',
    by TEXT NOT NULL DEFAULT '', ts REAL, done REAL NOT NULL DEFAULT 0, public REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ra_meta(k TEXT PRIMARY KEY, v TEXT);
"""
_ready, _lock = set(), threading.Lock()


def _db():
    if db.path() not in _ready:
        with db.con() as c:
            c.executescript(SCHEMA)
        _ready.add(db.path())
        seed()
        # Texts of before 2 Jan 2027 with the brackets of a model in them: written again, when nobody has posted them yet.
        db.run("UPDATE ra_case SET state='news', work='{}' WHERE state='ready' AND public=0 AND post LIKE '{%'")
    return db


def meta(k, v=None, default=None):
    if v is not None:
        _db().run("INSERT OR REPLACE INTO ra_meta VALUES (?,?)", k, json.dumps(v))
        return v
    r = _db().one("SELECT v FROM ra_meta WHERE k=?", k)
    return json.loads(r["v"]) if r else default


def on():
    """Off on the test server, like the alarm watch: one letter a day is enough."""
    return os.environ.get("SENTINEL", "1") != "0"


# ---------------------------------------------------------------- the feeds
def _plain(x, n):
    return " ".join(html.unescape(re.sub(r"<[^>]{0,2000}>", " ", html.unescape(str(x or "")))).split())[:n]


def _when(x, now):
    try:
        t = parsedate_to_datetime(x).timestamp()
    except (TypeError, ValueError, IndexError):
        m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)", str(x or "").strip())
        if not m:
            return now
        import calendar
        t = calendar.timegm(tuple(int(g) for g in m.groups()) + (0,))
    return min(t, now)                                       # a date in the future would stand on top for ever


def _link(s):
    """One web address and nothing else. No pattern: a long text from outside must not cost time."""
    return s.startswith(("http://", "https://")) and not any(c.isspace() or c in "\"'<>" for c in s)


def read_feed(raw, now):
    """RSS or Atom -> [{title, about, url, day}]. A file that brings its own entities is refused. PURE"""
    import xml.etree.ElementTree as ET
    head = raw[:4000].lower()
    if b"<!doctype" in head or b"<!entity" in raw[:200000].lower():
        raise ValueError("entities")
    out, root = [], ET.fromstring(raw)
    for it in root.iter():
        if it.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        d = {}
        for c in it:
            k = c.tag.rsplit("}", 1)[-1]
            if k == "link" and c.get("href") and c.get("rel", "alternate") == "alternate":
                d.setdefault("link", c.get("href"))
            elif k not in d and c.text:
                d[k] = c.text
        url = str(d.get("link") or "").strip().split("?utm")[0]
        title = _plain(d.get("title"), 220)
        if title and _link(url):
            out.append({"title": title, "about": _plain(d.get("description") or d.get("summary"), 500), "url": url, "day": _when(d.get("pubDate") or d.get("published") or d.get("updated"), now)})
    return out


def _get(url):
    import requests
    r = requests.get(url, headers={"User-Agent": "Herkos-News/1.0 (+https://herkos.net)"}, timeout=30, stream=True)
    if r.status_code != 200:
        raise RuntimeError("HTTP %d" % r.status_code)
    return r.raw.read(4_000_000, decode_content=True)


def collect(get=None, now=None):
    """Every source for itself. A silent one is remembered as "not checked". -> how many new headlines"""
    now, n, s = now or time.time(), 0, _db()
    src = meta("sources", default={}) or {}
    for name, url in FEEDS.items():
        try:
            rows = read_feed((get or _get)(url), now)
            if not rows:
                raise ValueError("empty")
            for r in rows:
                if now - r["day"] < 7 * DAY:
                    n += s.run("INSERT OR IGNORE INTO ra_news(id, title, about, url, source, day, found) VALUES (?,?,?,?,?,?,?)", hashlib.sha256(r["url"].encode()).hexdigest()[:16], r["title"], r["about"], r["url"], name, r["day"], now)
            src[name] = {"ok": True, "last": now}
        except Exception as e:
            src[name] = {"ok": False, "last": (src.get(name) or {}).get("last", 0), "why": type(e).__name__}
    meta("sources", src)
    s.run("DELETE FROM ra_news WHERE day<?", now - KEEP)
    return n


# ---------------------------------------------------------------- one incident, many headlines
def names(title):
    """The proper names of a headline: words with a capital or a digit that are no common words of this trade. PURE"""
    out = []
    for w in re.findall(r"[A-Za-z0-9][\w.&+-]*", re.sub(r"['\u2019]s\b", "", title)):
        k = w.strip(".-+").lower()
        if len(k) > 2 and k not in COMMON and (any(c.isupper() for c in w) or re.match(r"cve-\d", k)) and not k.isdigit():
            out.append(k)
    return out


def is_case(r):
    t = r["title"] + " " + r.get("about", "")
    return bool(BAD.search(r["title"]) and HARD.search(t)) and not NOISE.search(r["title"])


LIST = re.compile(r"[A-Z0-9][\w.-]*, (?:and )?[A-Z0-9][\w.-]*(?: [\w.-]+){0,3},? and ")


def subjects(rows):
    """{number of the row: the companies and products its headline is about}. In Most Headlines Every Word Has A Capital, so a capital proves nothing there ("Hacker" and
    "Customers" glued nine incidents into one on 1 Jan 2027, and Zoho got no report). The news itself is the dictionary: a word that is written small somewhere is a word.
    A word is a name when it has a capital inside a sentence somewhere, a capital or a digit in its middle, or a headline in normal writing gives it a capital. PURE"""
    small, name = set(), set()
    for r in rows:
        for part in re.split(r"(?<=[.!?:])\s+", str(r.get("about") or "").replace("\u2019", "'")):
            ws = [w.strip(".-+&").removesuffix("'s") for w in re.findall(r"[A-Za-z0-9][\w.&+'-]*", part)]
            small |= {w for w in ws if w.islower()}
            name |= {w.lower() for w in ws[1:] if w[:1].isupper()}
    out = {}
    for n, r in enumerate(rows):
        ws = re.findall(r"[A-Za-z][\w.&+-]*", r["title"])
        plain = sum(w[0].islower() for w in ws[1:]) * 2 > len(ws)                      # a headline in normal writing
        raw = {w.strip(".-+").lower(): w for w in re.findall(r"[A-Za-z0-9][\w.&+-]*", re.sub(r"['\u2019]s\b", "", r["title"]))}
        out[n] = {k for k in names(r["title"]) if not ({k, k.rstrip("s")} & small) and (k in name or plain or re.search(r"\d|.[A-Z]", raw.get(k, "")))}
    return out


def group(rows):
    """[[headline, ...], ...] of one incident. Two headlines belong together when they are about the same company or product. Each one is compared with the FIRST of the
    group, never with the last that came in: a chain would glue strangers together. A round-up of several products stays alone. PURE"""
    rows = sorted((r for r in rows if is_case(r)), key=lambda r: r["day"])
    subs, out = subjects(rows), []
    for n, r in enumerate(rows):
        r = dict(r, names=subs[n], many=len(subs[n]) > 2 and bool(LIST.search(r["title"])))
        for g in out:
            x = g[0]
            if not r["many"] and not x["many"] and abs(r["day"] - x["day"]) < 6 * DAY and r["names"] & x["names"]:
                g.append(r)
                break
        else:
            out.append([r])
    return out


def score(g):
    """Points of one incident. PURE"""
    t = " ".join(r["title"] + " " + r.get("about", "") for r in g)
    return 2 * len({r["source"] for r in g}) + 2 * bool(re.search(r"(?i)exploited|in the wild|zero[- ]day|0-day", t)) + 2 * bool({r["source"] for r in g} & OFFICIAL) + bool(MANY.search(t)) + bool(re.search(r"(?i)credential|api key|token|password", t))


def kind_of(t):
    return next((k for k, rx in TYPE if re.search(rx, t)), None) or alert_mind.rules(t)


def _slug(t, day):
    s = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
    return ((s if len(s) <= 60 else s[:61].rsplit("-", 1)[0]) or "alert") + time.strftime("-%Y-%m-%d", time.gmtime(day))


ASK = ("The text reports a security incident or an actively exploited flaw at a product or service that many companies use, and companies that use it have to do something now "
       "(change keys, install an update, check logs). It is false for arrests, opinions, studies, advertising, and for an incident that concerns only the victim itself.")


def _case_of(g, cases):
    """The stored case of this group: one of its headlines, or a case about the same company. PURE"""
    titles, urls = {r["title"] for r in g}, {r["url"] for r in g}
    return next((c for c in cases if c["title"] in titles or (c["why"] and c["why"] in urls)), None) or next(
        (c for c in cases if not g[0]["many"] and not LIST.search(c["title"]) and g[0]["names"] & set(names(c["title"]))), None)


def weigh(now=None, yes=None):
    """New headlines into cases, and which of them is RED. -> [ids that became red]"""
    now, s, red = now or time.time(), _db(), []
    if yes is None:
        yes = _judge
    asked, cases = 0, s.rows("SELECT * FROM ra_case WHERE ts>? ORDER BY ts DESC", now - 12 * DAY)
    for g in group(s.rows("SELECT * FROM ra_news WHERE day>?", now - 7 * DAY)):
        n, text = score(g), " ".join(r["title"] + " " + r["about"] for r in g)
        have = _case_of(g, cases)
        if not have and n < 3:
            continue
        if not have:
            first = min(g, key=lambda r: (r["source"] not in OFFICIAL, r["day"]))
            i = db.nid("ra")
            s.run("INSERT OR IGNORE INTO ra_case(id, slug, name, title, kind, score, ts) VALUES (?,?,?,?,?,?,?)", i, _slug(first["title"], first["day"]), first["title"][:80], first["title"], kind_of(text), n, first["day"])
            have = s.one("SELECT * FROM ra_case WHERE id=?", i) or s.one("SELECT * FROM ra_case WHERE slug=?", _slug(first["title"], first["day"]))
            cases.append(have)
        for r in g:
            if r["case_id"] != have["id"]:
                s.run("UPDATE ra_news SET case_id=? WHERE id=?", have["id"], r["id"])
                # A report that was written from the headlines of strangers is written again, when nobody has posted it yet.
                s.run("UPDATE ra_case SET state='news', work='{}' WHERE id=? AND state='ready' AND public=0", r["case_id"])
        s.run("UPDATE ra_case SET score=MAX(score,?) WHERE id=?", n, have["id"])
        p = have["judged"]
        if p < 0 and n >= RED_SCORE - 2 and asked < 30:
            asked += 1
            p = (yes({"text": text[:3000]}, {"q": ASK}) or {}).get("q", -1)
            if p >= 0:
                s.run("UPDATE ra_case SET judged=? WHERE id=?", p, have["id"])
        # Without the judge three sources must report it; with a clear no it is never red.
        if not have["red"] and ((p >= SURE and n >= RED_SCORE) or (p < 0 and len({r["source"] for r in g}) >= 3 and n >= RED_SCORE + 2)):
            s.run("UPDATE ra_case SET red=1 WHERE id=?", have["id"])
            red.append(have["id"])
    return red


# ---------------------------------------------------------------- the deep report
ROW = '{"text": "one short sentence in your own words", "url": "", "quote": "the words that prove it"}'


def questions(title, hint=""):
    from .deep.research import RULE
    who = "Incident: %s\n%s" % (title[:220], ("Known pages: %s\n" % hint[:600]) if hint else "")
    return [
        ("facts", "What happened, when, and what data or systems are concerned? Prefer the notice of the company itself or of an authority to newspapers.\n" + who + RULE +
         '{"name": "the company or product", "when": [{"day": "YYYY-MM-DD or YYYY-MM", "text": "", "url": "", "quote": ""}], "what": [%s], "data": [%s], "who": [%s], "safe": [%s]}\n"who" = which customers, versions or countries are affected. '
         '"safe" = what is not affected according to the company.' % (ROW, ROW, ROW, ROW)),
        ("why", "How did the attackers get in, why was it possible, and what is still not known?\n" + who + RULE + '{"why": [%s], "unknown": [%s]}' % (ROW, ROW)),
        ("act", "What do the company, the maker or an authority tell customers to do now: how to check, what to change or update, which workaround, which traces to look for?\n" + who + RULE + '{"check": [%s], "fix": [%s], "work": [%s], "traces": [%s]}' % (ROW, ROW, ROW, ROW))]


def questions2(title, kind, known):
    """The second round, after the kind is known."""
    from .deep.research import RULE
    who = "Incident: %s\nKnown already: %s\n" % (title[:220], " ".join(known)[:900])
    q = [("more", "1. Which explanations or accusations are only CLAIMED and by whom, without a confirmation? 2. What do authorities, regulators or a national cyber security centre say about it? 3. Which dates are announced: when services return, deadlines, next news?\n" + who + RULE +
          '{"claims": [%s], "authority": [%s], "next": [%s]}' % (ROW, ROW, ROW))]
    if kind in ("sector", "service", "extortion", "supplier"):
        q.insert(0, ("victims", "List every organisation that is named in connection with this incident, one row each. status = \"attacked\" only when the organisation or an authority has confirmed it, \"precaution\" when it switched something off without an attack, "
                     "\"not affected\" when it says so, otherwise \"unclear\".\n" + who + RULE + '{"victims": [{"company": "", "country": "", "status": "", "text": "one short sentence: what is known", "url": "", "quote": "the words that prove it"}]}'))
    return q


PARTS = ("what", "data", "who", "safe", "why", "unknown", "check", "fix", "work", "traces", "claims", "authority", "next")
NUM = re.compile(r"CVE-\d{4}-\d{4,}|\d[\d.,]*\d|\d")
DASH = str.maketrans({"\u2014": ",", "\u2013": "-"})


def _sig(x):
    return re.sub(r"[.,]", "", x).lower()


def fits(text, page):
    """Every number of our sentence stands in the page, and at least half of its long words do. PURE"""
    there = {_sig(n) for n in NUM.findall(page)}
    low = page.lower()
    long = [w for w in re.findall(r"[a-z]{6,}", text.lower())]
    return all(_sig(n) in there for n in NUM.findall(text)) and (not long or sum(w[:6] in low for w in long) * 2 >= len(long))


def prove(answers):
    """{part: [{text, url, day?}]}, how many rows were thrown away. PURE"""
    from .deep import research
    out, thrown = {k: [] for k in PARTS + ("when",)}, 0
    for k, a in answers.items():
        pages, d = research.pages_of(a), a.get("data") if isinstance(a.get("data"), dict) else {}
        for part in out:
            for r in [x for x in d.get(part) or [] if isinstance(x, dict)][:10] if isinstance(d.get(part), list) else []:
                url, text = research.source(r, pages), " ".join(str(r.get("text") or "").translate(DASH).split())[:320]
                page = next((p["text"] for p in pages if p["url"] == url), "")
                day = str(r.get("day") or "")
                if not url or not url.startswith(("https://", "http://")) or len(text) < 12 or not fits(text, page) or (part == "when" and not re.match(r"^20\d\d-\d\d(-\d\d)?$", day)):
                    thrown += 1
                    continue
                if text.lower() not in {x["text"].lower() for x in out[part]}:
                    out[part].append({"text": text, "url": url, **({"day": day} if part == "when" else {})})
    out["when"].sort(key=lambda r: r["day"])
    return out, thrown


def host(url):
    h = (urllib.parse.urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def own_word(url, name):
    """Does the company itself say so? Its name is the label of its own domain. PURE"""
    lab = re.sub(r"[^a-z0-9]", "", (host(url).split(".")[-2:] or [""])[0])
    return len(lab) > 2 and lab in {re.sub(r"[^a-z0-9]", "", w.lower()) for w in str(name).split()} | {re.sub(r"[^a-z0-9]", "", str(name).lower())}


BANNED = re.compile(r"(?i)\b(delve|leverag\w+|robust|seamless\w*|landscape|testament|underscore\w*|pivotal|game.?changer|in today's|not just)\b|\u2014|here's the thing")


BROKEN = re.compile(r"[{}\[\]]|\\n|\\\"|\"\s*:|```")


def todo_of(c, f):
    """Up to four steps for a company, best first: written for this incident, from a source, from people. Never a step for private persons. PURE"""
    first = [x for n, x in f.get("steps") or [] if n == 0]
    own = first[:3] + [r["text"] for r in (f.get("sorted") or {}).get("company") or [] if len(r["text"]) < 200][:2]
    if c["kind"] not in ("sector", "service"):
        own = [r["text"] for r in (f.get("sorted") or {}).get("company") or []][:2] + first[:2]
    return list(dict.fromkeys(own + READERS[c["kind"]][0][3]))[:4]


def post_text(c, f, url, write=None):
    """The LinkedIn text. A model may write the first lines, code checks them: words only, known numbers only, no advertising. Otherwise our own sentences."""
    from .campaign import door
    name, title, kind = c["name"], c["title"], c["kind"]
    know = [r["text"] for k in ("what", "data", "who") for r in f[k][:3]]
    lead = ""
    if write and know:
        ask = ("Write the first 3 short sentences of a LinkedIn post about this incident for managers of companies that could be affected. Plain words. Use ONLY these facts, no other number, no emoji, no hashtag, no dash, no question, "
               "no blame, no advertising. Answer with the sentences only.\nIncident: %s\nFacts:\n%s" % (title, "\n".join("- " + x for x in know)))
        t = " ".join(door.plain(write(ask)).split())
        if 60 <= len(t) <= 600 and not BANNED.search(t) and not BROKEN.search(t) and fits(t, title + " " + " ".join(know)) and "http" not in t:
            lead = t
    lead = lead or " ".join([title.rstrip(".") + "."] + know[:2])
    short = re.sub(r"[^A-Za-z0-9]", "", name.split(" ")[0] if len(name.split()) > 3 else name)
    mark = alert_mind.tag(title) if kind in ("sector", "service") else "#" + short if 2 < len(short) < 30 else ""
    return "%s\n\n%s\n%s\n\nThe full report, free and without a sign-in: what happened, who is hit, what is only claimed, and what you can do yourself.\n%s\n\n#cybersecurity%s" % (
        lead, POST[kind], "\n".join("%d. %s" % (i + 1, x) for i, x in enumerate(todo_of(c, f))), url, " " + mark if mark else "")


def page(c, f, news, public=True):
    """The report as one page. Facts with their link, our advice marked as ours. PURE"""
    e = lambda x: html.escape(str(x or ""), quote=True)                                           # noqa: E731
    way, url = WAYS[c["kind"]], "%s/alerts/%s" % (SITE, c["slug"])

    def facts(k, none):
        return "<ul>%s</ul>" % "".join("<li>%s <a href='%s' rel='nofollow noopener' target='_blank'>%s</a></li>" % (e(r["text"]), e(r["url"]), e(("the company itself, " if own_word(r["url"], c["name"]) else "") + host(r["url"]))) for r in f.get(k) or []) if f.get(k) else "<p class='m'>%s</p>" % none

    def ours(k):
        return "<ul>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in way[k])
    about = " ".join([r["text"] for r in f["what"][:2]]) or c["title"]
    when = "<table>%s</table>" % "".join("<tr><td><b>%s</b><td>%s <a href='%s' rel='nofollow noopener' target='_blank'>%s</a>" % (e(r["day"]), e(r["text"]), e(r["url"]), e(host(r["url"]))) for r in f["when"]) if f["when"] else ""
    src = list(dict.fromkeys([r["url"] for k in PARTS + ("when", "victims") for r in f.get(k) or []] + [n["url"] for n in news]))[:30]
    srt = f.get("sorted") or {"company": f["check"] + f["fix"] + f["work"], "person": [], "news": []}
    row = lambda r: "<li>%s <a href='%s' rel='nofollow noopener' target='_blank'>%s</a></li>" % (e(r["text"]), e(r["url"]), e(host(r["url"])))                       # noqa: E731
    vic = f.get("victims") or []
    hit = ("<table class='w'><tr><th>Organisation<th>Country<th>What is known<th>Source</tr>%s</table>" % "".join("<tr><td><b>%s</b><td>%s<td><span class='st %s'>%s</span><br>%s<td><a href='%s' rel='nofollow noopener' target='_blank'>%s</a></tr>" % (
        e(v["company"]), e(v["country"]), {"attacked": "x", "precaution": "y", "not affected": "z"}.get(v["status"], "u"), e(alert_mind.STATUS[v["status"]]), e(v["text"]), e(v["url"]), e(host(v["url"]))) for v in vic)) if vic else ""
    readers = []
    for n, (who, can, cannot, now_, week) in enumerate(READERS[c["kind"]]):
        mine = [x for k, x in f.get("steps") or [] if k == n]
        src_ = srt["person"] if who.startswith("You are a private") else srt["company"] if n == 0 else []
        readers.append("<div class='rd'><h3>%s</h3><p class='can'><b>You can influence:</b> %s.</p><p class='no'><b>You cannot:</b> %s.</p><h4>Today</h4><ul>%s%s</ul>%s<h4>This week</h4><ul>%s</ul></div>" % (
            e(who), e(can), e(cannot), "".join("<li>%s</li>" % e(x) for x in mine), "".join("<li>%s</li>" % e(x) for x in now_), "<h4>What the companies and authorities advise</h4><ul>%s</ul>" % "".join(map(row, src_)) if src_ else "", "".join("<li>%s</li>" % e(x) for x in week)))
    todo = todo_of(c, f)
    sec = [("In short", "<p>%s</p><p><b>What kind of incident:</b> %s.</p><p><b>Your first step:</b> %s</p>" % (e(" ".join(r["text"] for r in f["what"][:3]) or c["title"]), e(way["name"]), e(todo[0] if todo else ""))),
           ("What happened", facts("what", "The first reports are young. We add facts when they are published.") + when),
           ("Who is hit", hit + ("<h3>Who can be affected</h3>" if hit else "") + facts("who", "No list of customers is published.") + ours("affected") + ("<h3>Not affected, as far as the company says</h3>" + facts("safe", "") if f["safe"] else "")),
           ("Which data and systems", facts("data", "Not published yet.")), ("How they came in, and why it was possible", facts("why", "Not published yet. Nobody outside knows it today.")),
           ("What is not known, and what is only claimed", facts("unknown", "See the points above without an answer.") + ("<h3>Claimed, not confirmed</h3>" + facts("claims", "") if f.get("claims") else "") + ("<h3>What authorities say</h3>" + facts("authority", "") if f.get("authority") else "")),
           ("What it means for you", "".join(readers)),
           ("Check yourself now", ours("check")), ("What to do", "<h3>Repair</h3>" + ours("fix") + "<h3>If you cannot repair today</h3>" + ours("work")),
           ("Traces to save and read", ours("forensics")),
           ("How this could have been prevented", "<p class='m'>Our advice for this kind of incident: %s.</p>" % e(way["name"].lower()) + ours("prevent"))]
    if f.get("next") or srt["news"] or f["traces"]:
        sec.append(("What comes next", (("<h3>Announced</h3>" + facts("next", "")) if f.get("next") else "") + ("<h3>What the companies say</h3><ul>%s</ul>" % "".join(map(row, srt["news"] + f["traces"])) if srt["news"] or f["traces"] else "")))
    body = "".join("<section><h2>%d. %s</h2>%s</section>" % (i + 1, e(h), b.replace("<p class='m'></p>", "")) for i, (h, b) in enumerate(sec))
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>%(t)s | Herkos</title><meta name='description' content='%(d)s'>%(robots)s"
            "<link rel='canonical' href='%(u)s'><meta property='og:type' content='article'><meta property='og:title' content='%(t)s'><meta property='og:description' content='%(d)s'><meta property='og:url' content='%(u)s'><meta property='og:site_name' content='Herkos by S4Biz'>"
            "<style>*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,Segoe UI,Arial,sans-serif;color:#1b2340;background:#f4f5fb}header{background:#17153b;color:#fff;padding:44px 20px}header div,main,footer{max-width:860px;margin:auto}"
            ".r{display:inline-block;background:#dc2626;color:#fff;font-weight:700;border-radius:6px;padding:3px 10px;font-size:13px;letter-spacing:.06em}h1{font-size:30px;line-height:1.25;margin:14px 0 8px}header p{color:#cfd0ea;margin:0}main{padding:20px}"
            "section,.box{background:#fff;border:1px solid #dfe2f0;border-radius:14px;padding:18px 24px;margin:16px 0}h2{font-size:20px;margin:0 0 8px}h3{font-size:16px;margin:14px 0 4px}li{margin:7px 0}a{color:#4338ca;overflow-wrap:anywhere}li a,td a{font-size:13px}"
            ".m{color:#5a6280}.rd{border:1px solid #dfe2f0;border-radius:12px;padding:12px 18px;margin:12px 0}.rd h3{margin-top:0;font-size:17px}.rd h4{margin:10px 0 0;font-size:14px}.can{color:#166534;margin:4px 0}.no{color:#9f1239;margin:4px 0}.st{display:inline-block;border-radius:6px;padding:1px 8px;font-size:12px;color:#fff;background:#64748b}.st.x{background:#b91c1c}.st.y{background:#a16207}.st.z{background:#15803d}th{text-align:left;padding:8px;font-size:13px;color:#5a6280}.w td:first-child{white-space:normal}table{border-collapse:collapse;width:100%%}td{border-top:1px solid #e7e9f4;padding:8px;vertical-align:top}td:first-child{white-space:nowrap}.cta{background:#eef0ff}.cta a{display:inline-block;background:#4f46e5;color:#fff;text-decoration:none;border-radius:99px;padding:10px 20px;margin-top:8px}footer{padding:10px 20px 50px;color:#5a6280;font-size:13px}</style></head>"
            "<body><header><div><span class='r'>RED ALERT</span><h1>%(t)s</h1><p>%(d)s</p><p style='margin-top:10px;font-size:13px'>Status of the facts: %(day)s UTC. %(n)d sources. By S4Biz.</p></div></header><main>%(body)s"
            "<div class='box cta'><h2>What does your company show to the internet?</h2><p>Herkos shows it in minutes, from public sources, without touching your systems.</p><a href='%(s)s/contact'>Ask for a check</a></div>"
            "<section><h2>Sources</h2><ul>%(src)s</ul></section></main><footer>Made from public sources with the help of AI and checked by rules: a fact stands here only when its sentence stands in the source. We did not touch any system. "
            "This page is information and no legal advice. Something wrong? <a href='%(s)s/contact'>Tell us</a>, we correct it. <a href='%(s)s/alerts'>All alerts</a> &middot; <a href='%(s)s/impressum'>Impressum</a> &middot; <a href='%(s)s/privacy'>Privacy</a></footer></body></html>") % {
        "t": e(c["title"]), "d": e(about[:280]), "u": e(url), "s": SITE, "day": time.strftime("%d %b %Y %H:%M", time.gmtime(c["done"] or time.time())), "n": len(src), "body": body, "robots": "" if public else "<meta name='robots' content='noindex'>",
        "src": "".join("<li><a href='%s' rel='nofollow noopener' target='_blank'>%s</a></li>" % (e(u), e(u)) for u in src)}


STEPS = [("search", "Ask the web: what happened, why, what to do", 30), ("prove", "Keep only what stands in a source", 1), ("kind", "What kind of incident is it?", 3), ("dig", "Ask deeper: who is hit, what is only claimed, what comes next", 25),
         ("advise", "Write steps for each kind of reader", 15), ("critic", "Can this reader really do it himself?", 6), ("write", "Write the text for LinkedIn", 6), ("check", "Is enough proven?", 1), ("ready", "Build the report", 1)]
# The business process around and inside the graph. The architecture picture and the white paper read it from here (archflow.flows), at every release.
FLOW = {"title": "RED ALERTS IN DETAIL - from a headline to a post", "about": "13 security sources every hour, or a link that a colleague pastes. One report takes one to two minutes, every step stands in the live log. LangGraph runs the steps and saves the state after each",
        "before": [["COLLECT", ["13 security papers and authorities, every hour: title, link, day", "or a colleague presses a button in the news or pastes a link; flaws (CVE) go to the radar too"], "no AI", "code"],
                   ["ONE INCIDENT", ["headlines about the same company become one case; the news itself is the dictionary"], "no AI", "code"],
                   ["RED OR NEWS", ["must many companies act now? At most 3 reports a day by itself"], "Jev (judge): a probability", "code: 80 percent and enough points"]],
        "who": {"search": [["three questions to the live web: what happened, why, what to do", "no page is opened by us"], "a searching model with Exa behind DigitalOcean", "code"],
                "prove": [["a sentence stays only when its words and numbers stand in the page", "the rest is counted and thrown away"], "no AI", "code"],
                "kind": [["seven kinds: a whole industry, one service, a supplier, a flaw, a package, extortion, stolen logins"], "Jev weighs each kind", "code takes the highest; rules by words when Jev is silent"],
                "dig": [["each organisation: country, attacked, precaution or not affected", "claims, authorities, announced dates"], "a searching model with Exa", "code proves every row"],
                "advise": [["for each reader: what he can and cannot influence", "steps for exactly this incident"], "DeepSeek writes", "people wrote who can do what"],
                "critic": [["each step: can this reader do it himself? Everything else goes out", "advice of the sources is sorted: company, private person, only news"], "Jev; if silent a model of another vendor", "code: 70 percent"],
                "write": [["first lines by a model, steps from the critic, link to the report"], "DeepSeek writes", "code refuses brackets, new numbers and advertising"],
                "check": [["two facts and two different sites, or the company itself"], "no AI", "code"],
                "ready": [["report and text wait on the page; foreign pages are not kept"], "no AI", "code"]},
        "after": [["A PERSON DECIDES", ["reads the report, changes the text, presses Create post"], "no AI", "a person of S4Biz"],
                  ["PUBLIC", ["herkos.net/alerts/... is open for everybody, LinkedIn opens with the text"], "no AI", "the person presses Post"],
                  ["DAILY LETTER", ["the incidents and the news of the day to us"], "a model says each news in one line", "code checks numbers"]]}
TOPIC = {"facts": "what happened, when, which data", "why": "how they came in, what is not known", "act": "what to check and repair now", "victims": "which organisations are hit, one by one", "more": "what is only claimed, what authorities say, what comes next"}
_busy = set()


def _judge(state, q):
    from .campaign import door
    door.engine()
    import jev
    return jev.yes(state, q, caller="red-alerts")


def deep(i, ask=None, write=None, now=None, yes=None):
    """One case at a time, with a log that the page shows live. A fault is said in the log and never leaves the case "working"."""
    if i in _busy:
        return "working"
    _busy.add(i)
    c = _db().one("SELECT title FROM ra_case WHERE id=?", i)
    log = joblog.start(i, "", "Red alert report: " + c["title"], STEPS, kind="alert", org=HOUSE)
    try:
        r = _deep(i, log, ask, write, now, yes)
        if r == "ready":
            log.done("The report and the text for LinkedIn are ready.")
        elif r == "thin":
            log.done("Not enough is proven yet for a post. Read the report, or try again when more is published.")
        return r
    except Exception as e:
        log.fail("A fault stopped the report: %s: %s. It is tried again later." % (type(e).__name__, str(e)[:160]))
        _db().run("UPDATE ra_case SET state='waits' WHERE id=?", i)
        raise
    finally:
        _busy.discard(i)


def _models(a):
    return "%s, %.1f s, searched for: %s" % (a.get("model") or "model unknown", float(a.get("ms") or 0) / 1000, " | ".join(str(q) for q in (a.get("queries") or [])[:3]) or "not told")


def _deep(i, log, ask=None, write=None, now=None, yes=None):
    """The graph for one case. -> 'ready' | 'thin' (not enough is proven) | 'waits' (no money or no search today)"""
    from .campaign import door
    now, s, real = now or time.time(), _db(), ask is None
    c = s.one("SELECT * FROM ra_case WHERE id=?", i)
    st = json.loads(c["work"] or "{}")
    door.use(ORG)
    if yes is None and real:
        yes = _judge
    author = write or door.write

    def by():
        x = door.last() if write is None else {"model": "", "s": 0, "failed": []}
        return "%s, %s s%s" % (x["model"] or "no model answered", x["s"], ", before it: " + ", ".join(x["failed"]) if x["failed"] else "")

    def save(st):
        s.run("UPDATE ra_case SET work=?, step=? WHERE id=?", json.dumps(st), st.get("step", ""), i)

    def questioned(st, qs):
        have = st.setdefault("answers", {})
        for k, q in qs:
            if k not in have:
                log.say("Question: %s" % TOPIC[k])
                a = (ask or door.ask)({"kind": "site", "prompt": q, "uses": 3, "item": "alert"})
                if not a.get("ok"):
                    raise Waits(str(a.get("why") or "the search is silent")[:160])
                have[k] = {"data": a.get("data"), "seen": a.get("seen")}
                log.say("AI web search (Exa through DigitalOcean): %s" % _models(a))
                log.say("Answer from %d pages: %s" % (len(a.get("seen") or []), ", ".join(dict.fromkeys(host(str(p.get("url"))) for p in (a.get("seen") or [])[:12] if isinstance(p, dict))) or "none"))
                if k == "facts" and isinstance(a.get("data"), dict) and a["data"].get("name"):
                    st["name"] = " ".join(str(a["data"]["name"]).split())[:60]
                save(st)
        return have

    def search(st):
        news = s.rows("SELECT url, about FROM ra_news WHERE case_id=? ORDER BY day", i)
        questioned(st, questions(c["title"], " ".join([c["why"]] + [n["url"] for n in news[:4]]).strip()))

    def proof(st):
        st["facts"], st["thrown"] = prove(st["answers"])
        log.say("Code: %d statements kept, %d thrown away: their words or numbers do not stand in the source." % (sum(len(v) for v in st["facts"].values()), st["thrown"]))

    def kind(st):
        st["kind"], p, how = alert_mind.weigh_kind(c["title"], st["facts"], yes)
        if p:
            log.say("AI judge (Jev): " + ", ".join("%s %d %%" % (WAYS[k]["name"].lower(), round(100 * v)) for k, v in sorted(p.items(), key=lambda x: -x[1])[:3]))
        log.say("Kind: %s (decided by %s)" % (WAYS[st["kind"]]["name"], "the judge" if how == "judge" else "rules by words, the judge was silent or not sure"))

    def dig(st):
        have = questioned(st, questions2(c["title"], st["kind"], [r["text"] for r in st["facts"]["what"][:4]]))
        more, thrown = prove({"more": have["more"]}) if have.get("more") else ({}, 0)
        for k in ("claims", "authority", "next"):
            st["facts"][k] = more.get(k) or []
        v, gone = [], 0
        if have.get("victims"):
            from .deep import research
            a = have["victims"]
            v, gone = alert_mind.victims((a.get("data") or {}).get("victims") if isinstance(a.get("data"), dict) else [], research.pages_of(a), research.source, fits)
        st["facts"]["victims"], st["thrown"] = v, st["thrown"] + thrown + gone
        log.say("Code: %d organisations with proof (%s), %d claims, %d words of authorities, %d dates; %d rows thrown away." % (
            len(v), ", ".join("%d %s" % (sum(x["status"] == k for x in v), k) for k in alert_mind.STATUS if any(x["status"] == k for x in v)) or "none", len(st["facts"]["claims"]), len(st["facts"]["authority"]), len(st["facts"]["next"]), thrown + gone))

    def advise(st):
        st["draft"] = alert_mind.advise(c["title"], st["kind"], st["facts"], author, lambda x, known: not BANNED.search(x) and not BROKEN.search(x) and all(_sig(n) in {_sig(m) for m in NUM.findall(known)} for n in NUM.findall(x)))
        log.say("AI writer (%s): %d steps for %d kinds of readers" % (by(), len(st["draft"]), len(READERS[st["kind"]])))

    def critic(st):
        who = door.last()["model"] if write is None else ""
        keep, judge = alert_mind.critic(c["title"], st["kind"], st["facts"], [tuple(x) for x in st.pop("draft", [])], yes, write or (lambda p: door.write(p, other_than=who)))
        st["facts"]["steps"] = [list(x) for x in keep]
        log.say("Critic (%s): %d steps stay, the others the reader could not do himself or they did not fit." % ({"judge": "AI judge Jev", "second model": "AI " + by(), "nobody": "no critic answered, so no step of a model is printed"}[judge], len(keep)))
        st["facts"]["sorted"] = alert_mind.sort_advice(st["facts"]["check"] + st["facts"]["fix"] + st["facts"]["work"], yes)
        log.say("Advice found in the sources: %d for companies, %d for private persons, %d are only news." % tuple(len(st["facts"]["sorted"][k]) for k in ("company", "person", "news")))

    def text(st):
        st["post"] = post_text(_now(st), st["facts"], "%s/alerts/%s" % (SITE, c["slug"]), author)
        log.say("AI writer (%s): the text for LinkedIn has %d characters" % (by(), len(st["post"])))

    def _now(st):
        name = st.get("name") or c["name"]
        return dict(c, kind=st["kind"], name=c["title"][:80] if st["kind"] == "sector" else name, done=now)

    def check(st):
        urls = {r["url"] for k in PARTS for r in st["facts"].get(k) or []}                  # the word of the company itself, or two different houses
        st["enough"] = len(st["facts"]["what"]) >= 2 and (len({host(u) for u in urls}) >= 2 or any(own_word(u, st.get("name") or c["name"]) for u in urls))
        log.say("Code: %d facts about what happened, from %d different sites. %s" % (len(st["facts"]["what"]), len({host(u) for u in urls}), "Enough." if st["enough"] else "Not enough for a post."))

    def ready(st):
        st.pop("answers", None)                               # foreign pages are not kept
    s.run("UPDATE ra_case SET state='working', red=1 WHERE id=?", i)
    try:
        steps.run([("search", search), ("prove", proof), ("kind", kind), ("dig", dig), ("advise", advise), ("critic", critic), ("write", text), ("check", check), ("ready", ready)], st, save, log)
    except Waits as e:
        s.run("UPDATE ra_case SET state='waits' WHERE id=?", i)
        log.wait("It waits: %s. It goes on by itself, what is found is kept." % e)
        return "waits"
    c = _now(st)
    state = "ready" if st["enough"] else "thin"
    s.run("UPDATE ra_case SET state=?, name=?, kind=?, work=?, post=?, report=?, done=? WHERE id=?", state, c["name"], c["kind"], json.dumps({"facts": st["facts"], "thrown": st["thrown"], "did": st["did"]}), st["post"],
          page(c, st["facts"], s.rows("SELECT url FROM ra_news WHERE case_id=?", i)), now, i)
    db.event(evt="red_alert_report", state=state, kind=c["kind"], thrown=st["thrown"])
    return state


class Waits(Exception):
    """Today's money is used or the search does not answer. Later again, what is paid for is kept."""


def seed():
    """Reports that were written and checked by hand, in the code (alerts_seed.json). Each once, private until somebody posts it."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "alerts_seed.json"), encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return
    for r in rows:
        c = {"id": "ra-" + r["slug"][:40], "slug": r["slug"], "name": r["name"], "title": r["title"], "kind": r["kind"], "done": r["done"]}
        f = dict({k: [] for k in PARTS + ("when",)}, **r["facts"])
        url = "%s/alerts/%s" % (SITE, r["slug"])
        db.run("INSERT OR IGNORE INTO ra_case(id, slug, name, title, kind, red, judged, score, state, work, report, post, why, ts, done) VALUES (?,?,?,?,?,1,1,9,'ready',?,?,?,?,?,?)", c["id"], c["slug"], c["name"], c["title"], c["kind"],
               json.dumps({"facts": f, "did": ["by hand"]}), page(c, f, []), r["post"].replace("{url}", url), r["news"], r["done"], r["done"])


# ---------------------------------------------------------------- the letter of the day
def digest(now=None, write=None, send=None):
    """Once a day: the incidents first, then the other news, one own line for each of the first twelve. Stored for the page, one letter to us."""
    now, s = now or time.time(), _db()
    rows = s.rows("SELECT * FROM ra_news WHERE found>? AND day>? ORDER BY day DESC", now - DAY, now - 2 * DAY)
    rows = [r for r in rows if not NOISE.search(r["title"])]
    gs = sorted(group(rows), key=score, reverse=True)
    top = [max(g, key=lambda r: len(r["about"])) for g in gs][:12]
    top += [r for r in rows if r["id"] not in {x["id"] for g in gs for x in g} and BAD.search(r["title"])][:12 - len(top)]
    if not top:
        return None
    if write is None:
        from .campaign import door
        door.use(ORG)
        write = door.write
    said = write("For each news item write ONE sentence of at most 22 words in your own words: what happened and why it matters to a company. Only what stands in the text, no other number, no dash, no advice.\n"
                 "Reply with ONLY a JSON list of strings in the same order.\n" + "\n".join("%d. %s | %s" % (n + 1, r["title"], r["about"]) for n, r in enumerate(top)))
    try:
        lines = json.loads(re.search(r"\[.*\]", str(said or ""), re.S).group(0))
    except (AttributeError, ValueError):
        lines = []
    for n, r in enumerate(top):
        t = " ".join(str(lines[n]).translate(DASH).split())[:260] if isinstance(lines, list) and len(lines) == len(top) else ""
        if t and fits(t, r["title"] + " " + r["about"]) and not BANNED.search(t):
            r["line"] = t
            s.run("UPDATE ra_news SET line=? WHERE id=?", t, r["id"])
    red = s.rows("SELECT title, state FROM ra_case WHERE red=1 AND ts>? ORDER BY ts DESC LIMIT 6", now - 2 * DAY)
    body = ("RED ALERTS\n" + "\n".join("- %s (%s)" % (c["title"], {"ready": "report and post are ready", "public": "posted"}.get(c["state"], c["state"])) for c in red) + "\n\n" if red else "") + \
        "NEWS\n" + "\n".join("- %s\n  %s%s" % (r["title"], (r.get("line") or "") + ("\n  " if r.get("line") else ""), r["url"]) for r in top) + "\n\n%s/app/alerts" % SITE
    quiet = [k for k, v in (meta("sources", default={}) or {}).items() if not v.get("ok") and now - (v.get("last") or 0) > 3 * DAY]
    body += "\n\nNot checked for more than 3 days: " + ", ".join(quiet) if quiet else ""
    if send is None:
        from . import notify
        send = notify.both
    send("Security news, %s" % time.strftime("%d %b %Y", time.gmtime(now)), body)
    return body


def _tell(c):
    from . import notify
    notify.fire_and_forget(notify.both, "RED ALERT: " + c["title"][:120], "The report and the LinkedIn text are ready. One click on Create post: %s/app/alerts" % SITE)


def work(now=None, get=None, yes=None, ask=None, write=None, send=None, tell=_tell):
    """One pass. -> ids of reports that became ready"""
    now, s, out = now or time.time(), _db(), []
    if now - float(meta("at:collect", default=0)) >= 3600:
        meta("at:collect", now)
        collect(get, now)
        weigh(now, yes)
    done = s.one("SELECT COUNT(*) n FROM ra_case WHERE done>? AND by<>'person'", now - DAY)["n"]
    for c in s.rows("SELECT * FROM ra_case WHERE red=1 AND (state='news' OR (state='waits' AND ts>?)) AND ts>? ORDER BY score DESC, ts DESC LIMIT 1", now - 3 * DAY, now - 4 * DAY):
        if done < DEEP_A_DAY and now - float(meta("at:deep", default=0)) >= 900:
            meta("at:deep", now)
            if deep(c["id"], ask, write, now, yes) == "ready":
                out.append(c["id"])
                tell(c)
    if time.gmtime(now).tm_hour >= 6 and now - float(meta("at:digest", default=0)) >= 20 * 3600:
        meta("at:digest", now)
        digest(now, write, send)
    return out


_t, _hand = {"t": None}, threading.Lock()


def _start(fn, *a, by_hand=False):
    """The hourly work and a click of a person do not wait for each other; two clicks do."""
    def go():
        with _hand if by_hand else _lock:
            try:
                fn(*a)
            except Exception as e:
                print(json.dumps({"evt": "red_alerts_fault", "err": "%s: %s" % (type(e).__name__, str(e)[:160])}), flush=True)
    t = threading.Thread(target=go, name="redalerts", daemon=True)
    if not by_hand:
        _t["t"] = t
    t.start()


def _queue(c):
    log = joblog.start(c["id"], "", "Red alert report: " + c["title"], STEPS, kind="alert", org=HOUSE)
    if _hand.locked():
        log.say("Another report is being written. This one starts when it is finished.")


def tick():
    if not on() or (_t["t"] is not None and _t["t"].is_alive()):
        return False
    for c in _db().rows("SELECT id FROM ra_case WHERE state='working'"):        # nobody works on it now: a restart has stopped it
        if c["id"] not in _busy:
            _db().run("UPDATE ra_case SET state='waits' WHERE id=?", c["id"])
    _start(work)
    return True


# ---------------------------------------------------------------- the page in the cabinet, and the public one
def uses(name, runs, folder):
    """Companies in the own reports of this person where the name stands among the services. [(company, job)]"""
    names_ = [n.lower() for n in ([name] if isinstance(name, str) else name) if 2 < len(n) < 60]
    rx, out = re.compile(r"(?<![a-z0-9])(?:" + "|".join(map(re.escape, names_ or ["\\0"])) + r")(?![a-z0-9])"), []
    for j in runs[:60]:
        try:
            with open(os.path.join(str(folder(j)), "findings.json"), encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if rx.search(json.dumps([d.get(k) for k in ("cloud", "online", "products", "suppliers", "findings")]).lower()) and j["company"] not in [c for c, _ in out]:
            out.append((j["company"], j["job_id"]))
    return out


def cves(now=None):
    """Flaws the press and our own reports name, for the CVE Radar. {cve: {title, url, source, day, n, used}}, the newest headline speaks for the flaw."""
    now, out = now or time.time(), {}

    def add(text, title, url, source, day):
        for c in sorted(set(re.findall(r"CVE-\d{4}-\d{4,7}", text.upper()))):
            x = out.setdefault(c, {"title": title, "url": url, "source": source, "day": time.strftime("%Y-%m-%d", time.gmtime(day)), "n": 0, "used": False})
            x["n"] += 1
            x["used"] |= bool(re.search(r"(?i)exploit(?:ed|ation|ing)\b|in the wild|zero[- ]day|actively", text))
    for r in _db().rows("SELECT title, about, url, source, day FROM ra_news WHERE day>? ORDER BY day DESC", now - 14 * DAY):
        add(r["title"] + " " + r["about"], r["title"], r["url"], r["source"], r["day"])
    for c in _db().rows("SELECT title, work, ts FROM ra_case WHERE red=1 AND ts>?", now - 14 * DAY):
        for k, rows in ((json.loads(c["work"] or "{}").get("facts") or {}).items()):
            for x in rows if k in PARTS else []:
                add(x["text"], c["title"], x["url"], host(x["url"]), c["ts"])
    return out


def board(now=None):
    now, s = now or time.time(), _db()
    cs = s.rows("SELECT id, slug, name, title, kind, score, state, step, post, ts, done, public FROM ra_case WHERE red=1 AND ts>? ORDER BY ts DESC LIMIT 60", now - KEEP)
    for c in cs:
        c["sources"] = s.rows("SELECT source, url, title FROM ra_news WHERE case_id=? ORDER BY day LIMIT 8", c["id"])
        c["kind"] = WAYS[c["kind"]]["name"]
        c["url"] = "%s/alerts/%s" % (SITE, c["slug"]) if c["public"] else ""
        c["log"] = joblog.has(c["id"])
    return {"on": on(), "alerts": cs, "news": s.rows("SELECT id, title, line, url, source, day, case_id FROM ra_news WHERE day>? ORDER BY day DESC LIMIT 150", now - 7 * DAY),
            "sources": [dict(name=k, ok=bool(v.get("ok")), last=v.get("last") or 0) for k, v in (meta("sources", default={}) or {}).items()]}


def build_router(view, work_, runs=lambda u: [], folder=lambda u, j: ""):
    from fastapi import APIRouter, Depends, HTTPException
    from fastapi.responses import HTMLResponse
    from pydantic import BaseModel
    r = APIRouter(tags=["red-alerts"])

    class PostReq(BaseModel):
        text: str = ""

    class AddReq(BaseModel):
        what: str = ""

    def house(user):
        if db.org_of(user) != HOUSE:
            raise HTTPException(status_code=404, detail="not found")

    def case(i, user):
        house(user)
        return _db().one("SELECT * FROM ra_case WHERE id=?", i) or _gone()

    def _gone():
        raise HTTPException(status_code=404, detail="not found")

    @r.get("/api/alerts")
    def all_(user=Depends(view)):
        house(user)
        return board()

    @r.get("/api/alerts/{i}/report")
    def report(i: str, user=Depends(view)):
        c = case(i, user)
        return HTMLResponse(c["report"] or _gone(), headers={"Cache-Control": "no-store"})

    @r.get("/api/alerts/{i}/ours")
    def ours(i: str, user=Depends(view)):
        c = case(i, user)
        return {"rows": [{"company": a, "job": b} for a, b in uses([c["name"]] + [v["company"] for v in (json.loads(c["work"] or "{}").get("facts") or {}).get("victims") or []], [j for j in runs(user) if j.get("status") == "done"], lambda j: folder(user, j["job_id"]))]}

    @r.post("/api/alerts")
    def add(q: AddReq, user=Depends(work_)):
        """A link or a headline from anywhere. The link is never opened by us: it goes to the web search as a hint."""
        house(user)
        what, s = " ".join(q.what.split())[:400], _db()
        m = _link(what)
        if len(what) < 8:
            raise HTTPException(status_code=400, detail="Paste a link or a headline.")
        link = what.split("?")[0] if m else ""
        if link:
            n = s.one("SELECT * FROM ra_news WHERE url=? OR url=?", link, what)
            old = s.one("SELECT * FROM ra_case WHERE why=?", link)
            if n and not old:                                  # the case of this headline, but only when it is about the same company
                g = next((g for g in group(s.rows("SELECT * FROM ra_news WHERE day>?", time.time() - 7 * DAY)) if n["id"] in {r["id"] for r in g}), None)
                old = _case_of(g, s.rows("SELECT * FROM ra_case WHERE ts>? ORDER BY ts DESC", time.time() - 12 * DAY)) if g else s.one("SELECT * FROM ra_case WHERE title=?", n["title"])
            title = n["title"] if n else re.sub(r"\.\w+$", "", urllib.parse.unquote(link.rstrip("/").rsplit("/", 1)[-1])).replace("-", " ").replace("_", " ").strip().capitalize()
        else:
            old, title = None, what[:200]
        if not old:
            if len(title) < 8:
                raise HTTPException(status_code=400, detail="The link does not say what happened. Paste the headline.")
            i, now = db.nid("ra"), time.time()
            old = s.one("SELECT * FROM ra_case WHERE slug=?", _slug(title, now))
            if not old:
                s.run("INSERT INTO ra_case(id, slug, name, title, kind, red, state, why, by, ts) VALUES (?,?,?,?,?,1,'news',?,'person',?)", i, _slug(title, now), title[:80], title, kind_of(title), link, now)
                old = s.one("SELECT * FROM ra_case WHERE id=?", i)
        if link and n:
            s.run("UPDATE ra_news SET case_id=? WHERE id=?", old["id"], n["id"])
        s.run("UPDATE ra_case SET red=1 WHERE id=?", old["id"])
        go = old["state"] in ("news", "waits", "thin", "no")
        if go:
            s.run("UPDATE ra_case SET state='news', work='{}' WHERE id=?", old["id"])
            _queue(old)
            _start(deep, old["id"], by_hand=True)
        return {"ok": True, "id": old["id"], "state": "working" if go else old["state"], "started": go, "title": old["title"]}

    @r.post("/api/alerts/{i}/again")
    def again(i: str, user=Depends(work_)):
        """Write the report once more, with what is published now. A public page is taken back first: nothing new goes public without the click."""
        c = case(i, user)
        if c["public"] or c["state"] not in ("ready", "thin", "waits", "news"):
            raise HTTPException(status_code=409, detail="Take the public page back first." if c["public"] else "The report is being written.")
        _db().run("UPDATE ra_case SET state='news', work='{}' WHERE id=?", c["id"])
        _queue(c)
        _start(deep, c["id"], by_hand=True)
        return {"ok": True, "started": True, "title": c["title"]}

    @r.post("/api/alerts/{i}/post")
    def post(i: str, q: PostReq, user=Depends(work_)):
        """THE click of a person: the report becomes public, and the text goes to LinkedIn's own window, where the person presses Post."""
        c = case(i, user)
        if c["state"] not in ("ready", "public"):
            raise HTTPException(status_code=409, detail="The report is not ready yet.")
        text = q.text.strip()[:2900] or c["post"]
        _db().run("UPDATE ra_case SET state='public', public=CASE WHEN public=0 THEN ? ELSE public END, post=?, by=? WHERE id=?", time.time(), text, user, i)
        db.event(evt="red_alert_public", user=user, slug=c["slug"])
        return {"ok": True, "url": "%s/alerts/%s" % (SITE, c["slug"]), "text": text, "linkedin": "https://www.linkedin.com/feed/?" + urllib.parse.urlencode({"shareActive": "true", "text": text}, quote_via=urllib.parse.quote)}

    @r.post("/api/alerts/{i}/hide")
    def hide(i: str, user=Depends(work_)):
        """Take the public page back, or put the case away."""
        c = case(i, user)
        _db().run("UPDATE ra_case SET state=?, public=0, red=?, by=? WHERE id=?", "ready" if c["public"] else "no", 1 if c["public"] else 0, user, i)
        return {"ok": True}

    @r.get("/alerts")
    def public_list():
        e = html.escape
        rows = _db().rows("SELECT slug, title, public FROM ra_case WHERE public>0 ORDER BY public DESC LIMIT 100")
        return HTMLResponse("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Red alerts | Herkos</title><style>body{font:16px/1.6 system-ui,Arial,sans-serif;max-width:860px;margin:auto;padding:30px 20px;color:#1b2340}"
                            "a{color:#4338ca}li{margin:12px 0}</style><h1>Red alerts</h1><p>Large security incidents: what happened, why, who can be affected, and what to do now.</p><ul>%s</ul><p><a href='%s'>Herkos</a> &middot; <a href='/impressum'>Impressum</a> &middot; <a href='/privacy'>Privacy</a></p></html>"
                            % ("".join("<li><a href='/alerts/%s'>%s</a><br><small>%s</small></li>" % (e(r["slug"], True), e(r["title"]), time.strftime("%d %b %Y", time.gmtime(r["public"]))) for r in rows) or "<li>No report yet.</li>", SITE))

    @r.get("/alerts/{slug}")
    def public_page(slug: str):
        c = _db().one("SELECT report FROM ra_case WHERE slug=? AND public>0", slug)
        return HTMLResponse(c["report"], headers={"Cache-Control": "public, max-age=300"}) if c else HTMLResponse("<!doctype html><title>Not found</title><p>This report is not public. <a href='/alerts'>All alerts</a></p>", status_code=404)
    return r

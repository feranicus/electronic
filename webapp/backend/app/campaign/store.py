"""store.py - what the campaign remembers. One database file with the pipeline (dbbackup carries it).

Every row carries `org`, the company that owns the campaign. Today that is always s4biz.io; when a
partner gets an own campaign, the data is separate from the first day.

THE STOP LIST HOLDS NO ADDRESSES. It holds the sha256 of an address or of a domain, a kind and a
date: enough to answer "may we write?", not enough to be a list of people. It is not divided by
org: a person who said no to one of us said no to all.
"""
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import uuid

from . import rules

_LOCK = threading.RLock()
_READY = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS sc_settings(org TEXT, k TEXT, v TEXT, PRIMARY KEY(org, k));
CREATE TABLE IF NOT EXISTS sc_countries(code TEXT PRIMARY KEY, door TEXT, by TEXT, ts REAL, note TEXT);
CREATE TABLE IF NOT EXISTS sc_senders(email TEXT PRIMARY KEY, org TEXT, name TEXT, ok INTEGER, ts REAL,
    paused TEXT NOT NULL DEFAULT '', first_ts REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sc_campaigns(id TEXT PRIMARY KEY, org TEXT, name TEXT, sender TEXT, state TEXT,
    countries TEXT, types TEXT, sources TEXT, max_companies INTEGER, created REAL, by TEXT,
    started REAL NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', hunted REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sc_companies(id TEXT PRIMARY KEY, org TEXT, campaign TEXT, name TEXT, domain TEXT,
    country TEXT, ctype TEXT, source TEXT, source_url TEXT, state TEXT, score INTEGER NOT NULL DEFAULT 0,
    grade TEXT NOT NULL DEFAULT '', parts TEXT NOT NULL DEFAULT '[]', facts TEXT NOT NULL DEFAULT '{}',
    shape TEXT NOT NULL DEFAULT '', why TEXT NOT NULL DEFAULT '', tries INTEGER NOT NULL DEFAULT 0,
    deal TEXT NOT NULL DEFAULT '', created REAL, updated REAL, rest REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_sc_co ON sc_companies(org, campaign, state);
CREATE TABLE IF NOT EXISTS sc_people(id TEXT PRIMARY KEY, org TEXT, company TEXT, slot TEXT, name TEXT,
    role TEXT, url TEXT, how TEXT, addrs TEXT NOT NULL DEFAULT '[]', idx INTEGER NOT NULL DEFAULT 0,
    known_by TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'proven', why TEXT NOT NULL DEFAULT '',
    proven REAL, UNIQUE(company, slot, name));
CREATE TABLE IF NOT EXISTS sc_msgs(id TEXT PRIMARY KEY, org TEXT, campaign TEXT, company TEXT, person TEXT,
    channel TEXT, step INTEGER, template TEXT, rcpt TEXT, sender TEXT, subject TEXT, body TEXT, state TEXT,
    due REAL, sent REAL NOT NULL DEFAULT 0, gmail TEXT NOT NULL DEFAULT '', thread TEXT NOT NULL DEFAULT '',
    why TEXT NOT NULL DEFAULT '', approved TEXT NOT NULL DEFAULT '', stop TEXT NOT NULL DEFAULT '',
    created REAL, UNIQUE(company, person, channel, step));
CREATE INDEX IF NOT EXISTS ix_sc_msg ON sc_msgs(org, state, due);
CREATE INDEX IF NOT EXISTS ix_sc_thread ON sc_msgs(thread);
CREATE TABLE IF NOT EXISTS sc_replies(id TEXT PRIMARY KEY, org TEXT, campaign TEXT, company TEXT, person TEXT,
    msg TEXT, sender TEXT, subject TEXT, body TEXT, kind TEXT, ts REAL, state TEXT, link TEXT, draft TEXT);
CREATE TABLE IF NOT EXISTS sc_stop(h TEXT PRIMARY KEY, kind TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS sc_optin(h TEXT PRIMARY KEY, email TEXT, company TEXT, lang TEXT, text TEXT,
    token TEXT, asked REAL, asked_ip TEXT, yes REAL NOT NULL DEFAULT 0, yes_ip TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS sc_seen(box TEXT, id TEXT, ts REAL, PRIMARY KEY(box, id));
CREATE TABLE IF NOT EXISTS sc_spend(day TEXT, org TEXT, searches INTEGER, usd REAL, PRIMARY KEY(day, org));
CREATE TABLE IF NOT EXISTS sc_log(ts REAL, org TEXT, campaign TEXT, line TEXT);
"""


def path():
    p = os.environ.get("CAMPAIGN_DB") or os.environ.get("PIPELINE_DB")
    if not p:
        from ..settings import DATA_DIR
        p = os.path.join(str(DATA_DIR), "colt.sqlite")
    return p


class _Con(sqlite3.Connection):
    """`with con() as c:` commits AND closes. sqlite3 alone only commits, and a loop that never
    closes ends with "too many open files"."""

    def __exit__(self, *a):
        try:
            return super().__exit__(*a)
        finally:
            self.close()


def con():
    p = path()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    c = sqlite3.connect(p, timeout=30, factory=_Con, check_same_thread=False)
    c.row_factory = sqlite3.Row
    with _LOCK:
        if p not in _READY or not c.execute(
                "SELECT 1 FROM sqlite_master WHERE name='sc_log'").fetchone():
            c.executescript(SCHEMA)
            have = {r["name"] for r in c.execute("PRAGMA table_info(sc_campaigns)")}
            for col in ("kind", "flaw"):            # added 30 Dec 2026: a campaign for partners, or a notice about one flaw
                if col not in have:
                    c.execute("ALTER TABLE sc_campaigns ADD COLUMN %s TEXT NOT NULL DEFAULT ''" % col)
            _READY.add(p)
    return c


def nid(prefix):
    return "%s-%s" % (prefix, uuid.uuid4().hex[:12])


def org_of(email):
    e = str(email or "").lower()
    return e.split("@", 1)[1] if "@" in e else ""


def rows(sql, *a):
    with con() as c:
        return [dict(r) for r in c.execute(sql, a)]


def one(sql, *a):
    r = rows(sql, *a)
    return r[0] if r else None


def run(sql, *a):
    with con() as c:
        return c.execute(sql, a).rowcount


def say(org, line, campaign=""):
    """The diary of the machine, shown on the page. Newest 3000 lines are kept."""
    with con() as c:
        c.execute("INSERT INTO sc_log VALUES (?,?,?,?)", (time.time(), org, campaign, str(line)[:400]))
        c.execute("DELETE FROM sc_log WHERE rowid < (SELECT MAX(rowid) FROM sc_log) - 3000")
    # The event log is shipped and Actions logs are public: counts and ids only, never a name.
    event(evt="campaign_line", campaign=campaign)


def event(**k):
    try:
        from ..notify import _log
        _log(**k)
    except Exception as e:
        print(json.dumps({"evt": "campaign_event_fallback", "what": k.get("evt"),
                          "err": type(e).__name__}), flush=True)


# ---------------------------------------------------------------- settings and countries
def settings(org):
    out = dict(rules.DEFAULTS)
    for r in rows("SELECT k, v FROM sc_settings WHERE org=?", org):
        if r["k"] in out:
            try:
                out[r["k"]] = json.loads(r["v"])
            except ValueError:
                continue
    return out


LIMITS = {"day_searches": (0, 1000), "day_usd": (0.0, 20.0), "demo_places": (0, 50),
          "linkedin_day": (0, rules.LINKEDIN_DAY_MAX)}
# `address` is the postal address below every mail. No campaign starts without it.


def set_setting(org, k, v, by=""):
    """-> '' or why not. The highest values are fixed in the code: a page can only go below them."""
    if k == "on":
        v = bool(v)
    elif k == "address":
        v = " ".join(str(v or "").split())
        if not 15 <= len(v) <= 200 or not re.search(r"\d", v):
            return "company, street, postal code, town and country"
    elif k in LIMITS:
        lo, hi = LIMITS[k]
        try:
            v = type(lo)(v)
        except (TypeError, ValueError):
            return "this must be a number"
        if not lo <= v <= hi:
            return "between %s and %s" % (lo, hi)
    else:
        return "unknown setting"
    run("INSERT OR REPLACE INTO sc_settings VALUES (?,?,?)", org, k, json.dumps(v))
    say(org, "%s set %s to %s" % (by, k, v))
    return ""


def doors():
    return {r["code"]: r["door"] for r in rows("SELECT code, door FROM sc_countries")}


def set_door(code, door, by, note=""):
    cc = rules.country_code(code)
    if len(cc) != 2 or cc in rules.NEVER:
        return "this country is not possible"
    if door not in rules.DOORS:
        return "unknown way"
    if not str(note or "").strip():
        return "write who checked it and when, for example: lawyer, 12 January"
    run("INSERT OR REPLACE INTO sc_countries VALUES (?,?,?,?,?)", cc, door, by, time.time(), str(note)[:300])
    return ""


# ---------------------------------------------------------------- never again
def _h(x):
    return hashlib.sha256(str(x or "").strip().lower().encode()).hexdigest()


def stop(who, kind="no"):
    """Address, or a whole domain. Everything that waits for them is cancelled in the same breath."""
    who = str(who or "").strip().lower().lstrip("@")
    if "." not in who:
        return False
    run("INSERT OR IGNORE INTO sc_stop VALUES (?,?,?)", _h(who), kind, time.time())
    if "@" in who:
        run("UPDATE sc_msgs SET state='cancelled', why='said no' WHERE LOWER(rcpt)=? AND state IN "
            "('draft','approved')", who)
    else:
        run("UPDATE sc_msgs SET state='cancelled', why='the company said no' WHERE state IN "
            "('draft','approved') AND company IN (SELECT id FROM sc_companies WHERE domain=?)", who)
        run("UPDATE sc_companies SET state='stop', why='said no', updated=? WHERE domain=?",
            time.time(), who)
    return True


def stopped(address="", domain=""):
    """True / False, or None when the list cannot be read. None is never permission."""
    a, d = str(address or "").strip().lower(), str(domain or "").strip().lower()
    want = {_h(a)} if "@" in a else set()
    for x in {d, a.split("@")[-1] if "@" in a else ""} - {""}:
        ps = x.split(".")
        want |= {_h(".".join(ps[i:])) for i in range(max(1, len(ps) - 1))}
    if not want:
        return False
    try:
        return bool(rows("SELECT 1 FROM sc_stop WHERE h IN (%s) LIMIT 1" % ",".join("?" * len(want)), *want))
    except sqlite3.Error:
        return None


def opted_in(address):
    r = one("SELECT yes FROM sc_optin WHERE h=?", _h(address))
    return bool(r and r["yes"])


# ---------------------------------------------------------------- companies
LIVE = ("found", "good", "people", "text", "contacted", "talks", "meeting")
STATES = LIVE + ("notforus", "nobody", "silent", "later", "stop")
_DOMAIN = re.compile(r"(?=.{4,190}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.){1,5}[a-z]{2,24}")


def clean_domain(x):
    d = re.sub(r"^https?://", "", str(x or "").strip().lower()).split("/")[0].split("?")[0].split(":")[0]
    d = d[4:] if d.startswith("www.") else d
    return d if _DOMAIN.fullmatch(d) else ""


def add_company(org, campaign, name, domain="", country="", ctype="", source="by hand", url=""):
    """-> (id, '') or ('', why not). One company is in one campaign only, whoever finds it again."""
    from .jobhw import network
    name, domain = " ".join(str(name or "").split())[:120], clean_domain(domain)
    cc = rules.country_code(country)
    if not name and not domain:
        return "", "no name"
    if cc in rules.NEVER:
        return "", "no business in this country"
    if domain and stopped(domain=domain) is not False:
        return "", "on the stop list"
    with _LOCK, con() as c:
        if domain and c.execute("SELECT 1 FROM sc_companies WHERE org=? AND domain=?", (org, domain)).fetchone():
            return "", "already there"
        first = (network._toks(name) or [""])[0]
        for r in c.execute("SELECT name FROM sc_companies WHERE org=? AND LOWER(name) LIKE ?",
                           (org, "%" + first.replace("%", "") + "%")):
            if network.same_company(r["name"], name):
                return "", "already there"
        i = nid("co")
        c.execute("INSERT INTO sc_companies(id, org, campaign, name, domain, country, ctype, source, "
                  "source_url, state, created, updated) VALUES (?,?,?,?,?,?,?,?,?,'found',?,?)",
                  (i, org, campaign, name or domain, domain, cc, ctype if ctype in rules.TYPE_KEYS else "",
                   source, str(url or "")[:300], time.time(), time.time()))
    return i, ""


def set_company(i, **k):
    k["updated"] = time.time()
    for x in ("facts", "parts"):
        if x in k and not isinstance(k[x], str):
            k[x] = json.dumps(k[x], ensure_ascii=False)
    allowed = {"name", "domain", "country", "ctype", "state", "score", "grade", "parts", "facts",
               "shape", "why", "tries", "deal", "updated", "rest"}
    k = {a: b for a, b in k.items() if a in allowed}
    return run("UPDATE sc_companies SET %s WHERE id=?" % ", ".join(a + "=?" for a in k), *k.values(), i)


def drop_waiting(company, why):
    """An answer, a no, a meeting: nobody of this company gets the next message."""
    return run("UPDATE sc_msgs SET state='cancelled', why=? WHERE company=? AND state IN "
               "('draft','approved')", why, company)


def spend(org, searches=0, usd=0.0):
    day = time.strftime("%Y-%m-%d", time.gmtime())
    with con() as c:
        c.execute("INSERT OR IGNORE INTO sc_spend VALUES (?,?,0,0)", (day, org))
        c.execute("UPDATE sc_spend SET searches=searches+?, usd=usd+? WHERE day=? AND org=?",
                  (int(searches), float(usd), day, org))


def spent(org):
    r = one("SELECT searches, usd FROM sc_spend WHERE day=? AND org=?",
            time.strftime("%Y-%m-%d", time.gmtime()), org)
    return (r["searches"], r["usd"]) if r else (0, 0.0)


def on_start():
    """After a restart nobody knows whether a mail that was just leaving did leave. It is never sent
    a second time: better one letter too few than the same letter twice."""
    return run("UPDATE sc_msgs SET state='unknown', why='the server restarted while it was sent' "
               "WHERE state='sending'")

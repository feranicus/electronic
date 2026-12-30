"""leaks.py - leak watch: did a criminal group name one of our customers or its suppliers, is one of its services on the list of
known breaches, and are fake sites using its name?

    RansomLook          posts of ransomware groups                      CC BY 4.0, name and link the source
    Have I Been Pwned   the public list of breached services            CC BY 4.0, name and link the source
    CERT Polska         warning list of fake sites (Polish users)       free, also for commercial use

COLLECT ONCE, COMPARE HERE. The lists are loaded whole, once a day. The name of a customer is never sent to a source: a search
there would tell a stranger who our customers are. No criminal page is opened, no stolen file is loaded, and of a post only
the title, the group and the date are kept: the text of a post is full of other people's data.

A PERSON CONFIRMS. A hit waits until somebody looked at it. "Claimed by", never "hacked by": criminals lie. A confirmed claim
marks the company as under attack, and then a normal assessment of it is refused (stop_reason).

What it can not see: closed forums, private channels. So "no claim found in these sources", never "not leaked".
"""
import json
import os
import re
import subprocess
import sys
import threading
import time

from .campaign import door, store as db

door.path()
from leakwatch import (  # noqa: E402,F401  the match and the lists live in the engine: the report uses them too
    BREACHES, FAKES, LEGAL, POSTS, SOURCES, UA, _get, _ts, _words, breaches, fake, fakes, match, posts)

EVERY_S, OLD_S, INCIDENT_DAYS = 86400, 3 * 86400, 90
SCHEMA = """
CREATE TABLE IF NOT EXISTS lw_watch(id TEXT PRIMARY KEY, org TEXT, company TEXT, names TEXT, domains TEXT, supplier_of TEXT NOT NULL DEFAULT '',
    by TEXT, created REAL);
CREATE TABLE IF NOT EXISTS lw_hits(id TEXT PRIMARY KEY, org TEXT, watch TEXT, kind TEXT, how TEXT, title TEXT, claimed_by TEXT, seen REAL, url TEXT,
    state TEXT, by TEXT NOT NULL DEFAULT '', ts REAL, UNIQUE(watch, kind, title, claimed_by));
CREATE TABLE IF NOT EXISTS lw_sources(name TEXT PRIMARY KEY, ok INTEGER, asked REAL, newest REAL, n INTEGER, why TEXT);
CREATE TABLE IF NOT EXISTS lw_incident(id TEXT PRIMARY KEY, org TEXT, company TEXT, domains TEXT, why TEXT, by TEXT, since REAL, closed REAL NOT NULL DEFAULT 0);
"""
_ready = set()


def _db():
    if db.path() not in _ready:
        with db.con() as c:
            c.executescript(SCHEMA)
        _ready.add(db.path())
    return db


# ---------------------------------------------------------------- once a day
def run(get=None, now=None):
    """Load each list, compare with everybody we watch. -> how many new hits. A silent source is "not checked"."""
    get, now, s, new = get or _get, now or time.time(), _db(), []
    ws = [dict(w, names=json.loads(w["names"]), domains=json.loads(w["domains"])) for w in s.rows("SELECT * FROM lw_watch")]
    for name, kind, fn in (("RansomLook", "claim", posts), ("Have I Been Pwned", "breach", breaches), ("CERT Polska", "fake", fakes)):
        n, newest = 0, 0.0
        try:
            for x in fn(get):
                n, newest = n + 1, max(newest, x["seen"])
                for w in ws:
                    how = match(x["title"], w["names"], w["domains"]) if kind == "claim" else \
                        ("domain" if x["domain"] and x["domain"] in w["domains"] else None) if kind == "breach" else \
                        ("name" if fake(x["title"], w["names"], w["domains"]) else None)
                    if how:
                        new.append((s.nid("lh"), w["org"], w["id"], kind, how, x["title"], x.get("by", ""), x["seen"], x["url"], "new", now))
            if not n:
                raise RuntimeError("empty")
            s.run("INSERT OR REPLACE INTO lw_sources VALUES (?,1,?,?,?,'')", name, now, newest, n)
        except Exception as e:
            s.run("INSERT INTO lw_sources VALUES (?,0,?,0,0,?) ON CONFLICT(name) DO UPDATE SET ok=0, asked=excluded.asked, why=excluded.why", name, now, type(e).__name__)
    got = 0
    for h in new:
        got += s.run("INSERT OR IGNORE INTO lw_hits(id, org, watch, kind, how, title, claimed_by, seen, url, state, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)", *h)
    s.event(evt="leak_watch", watched=len(ws), new=got)
    if got:
        try:
            from . import notify
            notify.fire_and_forget(notify.both, "Leak watch", "%d new hits wait for a look: https://herkos.net/app/campaign" % got)
        except Exception as e:
            print(json.dumps({"evt": "leak_notify", "err": type(e).__name__}), flush=True)
    return got


_t = {"at": 0.0, "t": None}


def daily(now=None):
    """Called by the campaign's loop every half hour; works once a day, in its own thread, only when somebody is watched."""
    now = now or time.time()
    last = _db().one("SELECT MAX(asked) a FROM lw_sources")["a"] or 0
    if now - max(last, _t["at"]) < EVERY_S or not db.one("SELECT 1 x FROM lw_watch LIMIT 1") or (_t["t"] and _t["t"].is_alive()):
        return False
    _t.update(at=now, t=threading.Thread(target=run, name="leaks", daemon=True))
    _t["t"].start()
    return True


# ---------------------------------------------------------------- a company under attack
def _squash(x):
    return "".join(w for w in _words(x) if w not in LEGAL)


def mark(org, company, domains, why, by):
    _db().run("INSERT INTO lw_incident(id, org, company, domains, why, by, since) VALUES (?,?,?,?,?,?,?)", db.nid("li"), org, company[:120], json.dumps(domains), why[:200], by, time.time())


def stop_reason(company, said=False):
    """'' or why no normal assessment may start. A normal run opens a few pages of the company and looks up its names; a
    company under attack reads its logs right now. An unreadable list is no reason to stop somebody who said "no incident"."""
    if said:
        return ("This company is under attack right now, so a normal assessment does not start: it would open their website and leave our traces in "
                "logs their team is reading. Work from stored data only, by hand, until the incident is closed.")
    try:
        x = str(company or "").strip().lower()
        d = db.clean_domain(x)
        for r in _db().rows("SELECT * FROM lw_incident WHERE closed=0 AND since>?", time.time() - INCIDENT_DAYS * 86400):
            ds = json.loads(r["domains"])
            if (d and any(d == y or d.endswith("." + y) for y in ds)) or (not d and _squash(x) and _squash(x) == _squash(r["company"])):
                return "%s is marked as under attack. A normal assessment starts again when somebody closes the mark (Sales campaign, Leak watch)." % r["company"]
    except Exception as e:
        print(json.dumps({"evt": "incident_list_unreadable", "err": type(e).__name__}), flush=True)
    return ""


# ---------------------------------------------------------------- which doors were open? Stored data only.
def _dir(i):
    """The folder of one incident. The number comes from our own table, and is checked all the same."""
    from .settings import DATA_DIR
    base = os.path.realpath(os.path.join(os.environ.get("INCIDENT_DIR") or str(DATA_DIR), "incidents"))
    full = os.path.normpath(os.path.join(base, str(i)))
    if not re.fullmatch(r"li-[0-9a-f]{12}", str(i)) or not full.startswith(base + os.sep):
        raise ValueError("no such incident")
    return full


def doors(i, at, scope, start=None):
    """Start entry_point.py as its OWN process: it closes its network before the first line of work. -> '' or why not."""
    d = _dir(i)
    os.makedirs(d, exist_ok=True)
    if os.path.exists(os.path.join(d, "running")) and time.time() - os.path.getmtime(os.path.join(d, "running")) < 1800:
        return "it is already running"
    for name, v in (("scope.json", json.dumps(scope)), ("running", "1")):
        with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
            fh.write(v)
    from .campaign import door
    door.engine()
    import kev
    cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(kev.__file__)), "entry_point.py"), "--incident-at", at, "--scope", os.path.join(d, "scope.json"), "--out", d]

    def go():
        try:
            r = subprocess.run(cmd, timeout=1500, capture_output=True)
            db.event(evt="incident_run", ok=r.returncode == 0)
        except Exception as e:
            print(json.dumps({"evt": "incident_run", "err": type(e).__name__}), flush=True)
        finally:
            os.remove(os.path.join(d, "running"))
    (start or (lambda f: threading.Thread(target=f, name="doors", daemon=True).start()))(go)
    return ""


def result(i):
    d = _dir(i)
    if os.path.exists(os.path.join(d, "running")):
        return {"state": "running"}
    try:
        with open(os.path.join(d, "entry_points.json"), encoding="utf-8") as fh:
            return dict(json.load(fh), state="done")
    except (OSError, ValueError):
        return {"state": "none"}


# ---------------------------------------------------------------- the routes
def build_router(view, work, boss=None, hosts_of=lambda user, company: []):
    from fastapi import APIRouter, Depends, HTTPException
    from pydantic import BaseModel
    r = APIRouter(prefix="/api/leaks", tags=["leaks"])

    def no(detail, code=400):
        raise HTTPException(status_code=code, detail=detail)

    class WatchReq(BaseModel):
        company: str = ""
        domains: str = ""
        supplier_of: str = ""

    class DoReq(BaseModel):
        action: str = ""

    class DoorsReq(BaseModel):
        at: str = ""
        scope: str = ""

    @r.get("")
    def board(user=Depends(view)):
        org, s, now = db.org_of(user), _db(), time.time()
        src = {x["name"]: x for x in s.rows("SELECT * FROM lw_sources")}
        return {"watch": [dict(w, domains=json.loads(w["domains"])) for w in s.rows("SELECT * FROM lw_watch WHERE org=? ORDER BY company", org)],
                "hits": s.rows("SELECT h.*, w.company, w.supplier_of FROM lw_hits h JOIN lw_watch w ON w.id=h.watch WHERE h.org=? AND h.state<>'no' ORDER BY h.state='new' DESC, h.seen DESC LIMIT 200", org),
                "incidents": s.rows("SELECT id, company, why, by, since FROM lw_incident WHERE org=? AND closed=0 ORDER BY since DESC", org),
                "sources": [{"name": n, "url": u, "asked": (src.get(n) or {}).get("asked") or 0, "ok": bool((src.get(n) or {}).get("ok")), "n": (src.get(n) or {}).get("n") or 0,
                             "old": n == "RansomLook" and bool((src.get(n) or {}).get("newest")) and now - src[n]["newest"] > OLD_S} for n, u in SOURCES.items()]}

    @r.get("/red")
    def red(user=Depends(view)):
        """The alarm watch belongs to one house: other organisations on the platform do not see whom it found."""
        from . import sentinel
        return sentinel.board() if db.org_of(user) == sentinel.ORG else {"on": False, "alerts": [], "sources": [], "companies": 0, "countries": 0}

    @r.get("/red/{i}")
    def red_report(i: str, user=Depends(view)):
        from fastapi.responses import Response
        from . import sentinel
        p = (sentinel.page_of(i) if db.org_of(user) == sentinel.ORG else None) or no("not found", 404)
        name = "Warning_%s.html" % (re.sub(r"[^A-Za-z0-9]+", "_", p["name"])[:40].strip("_") or "report")
        return Response(p["report"], media_type="text/html; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="%s"' % name})

    @r.post("/red/{i}/false")
    def red_false(i: str, user=Depends(work)):
        from . import sentinel
        if db.org_of(user) != sentinel.ORG or not sentinel.false_alarm(i, user):
            no("not found", 404)
        return {"ok": True}

    @r.post("/watch")
    def add(q: WatchReq, user=Depends(work)):
        name = " ".join(q.company.split())[:120]
        doms = [d for d in (db.clean_domain(x) for x in re.split(r"[\s,;]+", q.domains)) if d][:20]
        if not name or not doms:
            no("a company needs a name and at least one domain")
        org = db.org_of(user)
        if _db().one("SELECT 1 x FROM lw_watch WHERE org=? AND company=? AND supplier_of=?", org, name, q.supplier_of.strip()[:120]):
            no("already on the list")
        db.run("INSERT INTO lw_watch(id, org, company, names, domains, supplier_of, by, created) VALUES (?,?,?,?,?,?,?,?)", db.nid("lw"), org, name, json.dumps([name]), json.dumps(doms),
               " ".join(q.supplier_of.split())[:120], user, time.time())
        db.run("UPDATE lw_sources SET asked=0")                 # the next pass looks for the new one at once
        _t["at"] = 0.0
        return {"ok": True}

    @r.delete("/watch/{i}")
    def drop(i: str, user=Depends(work)):
        n = _db().run("DELETE FROM lw_watch WHERE id=? AND org=?", i, db.org_of(user))
        if n:
            db.run("DELETE FROM lw_hits WHERE watch=?", i)
        return {"ok": bool(n)}

    @r.post("/hits/{i}")
    def hit(i: str, q: DoReq, user=Depends(work)):
        org = db.org_of(user)
        h = _db().one("SELECT h.*, w.company, w.domains, w.supplier_of FROM lw_hits h JOIN lw_watch w ON w.id=h.watch WHERE h.id=? AND h.org=?", i, org) or no("not found", 404)
        if q.action not in ("yes", "no"):
            no("unknown action")
        db.run("UPDATE lw_hits SET state=?, by=? WHERE id=?", "confirmed" if q.action == "yes" else "no", user, i)
        if q.action == "yes" and h["kind"] == "claim" and not db.one("SELECT 1 x FROM lw_incident WHERE org=? AND company=? AND closed=0", org, h["company"]):
            mark(org, h["company"], json.loads(h["domains"]), "claimed by %s" % h["claimed_by"], user)
        return {"ok": True}

    @r.post("/incident")
    def incident(q: WatchReq, user=Depends(work)):
        doms = [d for d in (db.clean_domain(x) for x in re.split(r"[\s,;]+", q.domains)) if d][:20]
        if not q.company.strip() or not doms:
            no("a company needs a name and at least one domain")
        mark(db.org_of(user), " ".join(q.company.split()), doms, "marked by a person", user)
        return {"ok": True}

    @r.post("/incident/{i}/close")
    def close(i: str, user=Depends(work)):
        return {"ok": bool(_db().run("UPDATE lw_incident SET closed=? WHERE id=? AND org=? AND closed=0", time.time(), i, db.org_of(user)))}

    @r.get("/incident/{i}/doors")
    def read_doors(i: str, user=Depends(boss or work)):
        x = _db().one("SELECT * FROM lw_incident WHERE id=? AND org=?", i, db.org_of(user)) or no("not found", 404)
        return dict(result(i), known=hosts_of(user, x["company"])[:300])

    @r.post("/incident/{i}/doors")
    def start_doors(i: str, q: DoorsReq, user=Depends(boss or work)):
        """Only for the administrator: which doors were open that day, from stored scans. Nothing is sent to the company."""
        _db().one("SELECT 1 x FROM lw_incident WHERE id=? AND org=?", i, db.org_of(user)) or no("not found", 404)
        door_scope = [x for x in re.split(r"[\s,;]+", q.scope) if x][:400]
        door_when = q.at.strip()
        from .campaign import door
        door.engine()
        import entry_point
        try:
            entry_point.when(door_when)
            entry_point.expand(door_scope)
        except ValueError as e:
            no(str(e)[:200])
        why = doors(i, door_when, door_scope)
        if why:
            no(why, 409)
        return {"ok": True}

    return r

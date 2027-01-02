"""worker.py - the loop that runs day and night. One small step at a time, so a stop is a stop.

    every minute   one letter per mailbox, when the eight questions allow it
    every 5 min    answers and returned mails
    every minute   one company further: check it, or find its people, or write its letters
    every 10 min   new names, when few are left
    every day      leak watch (leaks.py), when somebody is watched
    every 10 min   the alarm watch (sentinel.py): news every hour, the other lists every day
    every 6 hours  the CVE Radar (radar.py), also when no campaign runs: the reports read the same file

It starts with the web server and stops with it. CAMPAIGN_WORKER=0 keeps it off. On the staging
twin it finds an empty database and no mailbox that said yes, so it has nothing to do there.
"""
import json
import os
import threading
import time

from . import door, finder, mailer, notice, people, rules, store

_state = {"beat": 0.0, "last": "", "fault": ""}
_next = {}


def _due(k, every, now):
    if now < _next.get(k, 0):
        return False
    _next[k] = now + every
    return True


def prepare(camp, now=None, ask=None, find=None):
    """One company one step further. -> what was done, '' = nothing to do."""
    now = now or time.time()
    if store.one("SELECT COUNT(*) n FROM sc_msgs WHERE campaign=? AND step=0 AND channel='email' AND state IN ('draft','approved')",
                 camp["id"])["n"] >= 60:
        return ""                                   # enough is written; money is spent when it is needed
    co = store.one("SELECT * FROM sc_companies WHERE campaign=? AND state='found' ORDER BY tries, (source='own contact') DESC, created LIMIT 1",
                   camp["id"])
    ready = store.one("SELECT * FROM sc_companies WHERE campaign=? AND state='good' ORDER BY tries, score DESC LIMIT 1", camp["id"])
    if ready:
        return search_people(ready, camp, now, find)
    if co:
        return "checked: " + ((notice if camp["kind"] == "notice" else finder).check(co, camp, ask) or "no answer")
    return ""


def search_people(co, camp, now, find=None):
    for k in [] if camp["kind"] == "notice" else people.known(co)[:3]:
        store.run("INSERT OR IGNORE INTO sc_people(id, org, company, slot, name, role, url, how, known_by, proven) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  store.nid("p"), co["org"], co["id"], "FRIEND", k["name"], k["position"], k["url"], "own contact on LinkedIn", k["owner"], now)
    r = (find or people.find)(co)
    if r["off"] and not r["people"]:
        store.set_company(co["id"], why="people: " + str(r["off"])[:200])
        return ""
    n = people.keep(co, r, now)
    if not n and co["tries"] < 1 and any("not answer" in str(v) or "failed" in str(v) for v in r["why"].values()):
        store.set_company(co["id"], tries=co["tries"] + 1, why="people: the search did not answer, one more try")
        return ""
    store.set_company(co["id"], shape=r["shape"], why="" if n else "no person could be proven")
    m = mailer.plan(store.one("SELECT * FROM sc_companies WHERE id=?", co["id"]), camp, now)
    store.set_company(co["id"], state="text" if m else "nobody")
    store.say(co["org"], "%s: %d of 3 people proven, %d texts written" % (co["name"], n, m), camp["id"])
    return "people"


def tidy(now):
    """Silence after the last letter, and the end of a rest."""
    for c in store.rows("SELECT c.id, MAX(m.sent) t FROM sc_companies c JOIN sc_msgs m ON m.company=c.id WHERE c.state='contacted' "
                        "GROUP BY c.id HAVING SUM(m.state IN ('draft','approved','sending') AND m.channel='email')=0"):
        if c["t"] and c["t"] < now - 14 * 86400:
            store.set_company(c["id"], state="silent", rest=now + rules.REST_DAYS * 86400)
    store.run("DELETE FROM sc_seen WHERE ts<?", now - 30 * 86400)
    # A question for a yes that nobody confirmed is no data we may keep.
    store.run("DELETE FROM sc_optin WHERE yes=0 AND asked<?", now - 14 * 86400)
    # People we never wrote to are not kept for ever.
    store.run("DELETE FROM sc_people WHERE proven<? AND id NOT IN (SELECT person FROM sc_msgs WHERE sent>0)", now - 180 * 86400)


def forget_old(now):
    """What /privacy promises: a year after the last contact the people, the letters and the answers are
    deleted. The company's name stays, so that it is not looked for again, and so does the stop list."""
    old = store.rows("SELECT id FROM sc_companies WHERE state IN ('silent','stop','notforus','nobody') AND updated<?", now - 365 * 86400)
    for c in old:
        for t in ("sc_people", "sc_msgs", "sc_replies"):
            store.run("DELETE FROM %s WHERE company=?" % t, c["id"])
    return len(old)


_radar = {"t": None}


def radar_now():
    """The 30 flaws of the CVE Radar, fresh every 6 hours. NIST wants pauses between questions, so it has its own thread."""
    if _radar["t"] is not None and _radar["t"].is_alive():
        return
    def go():
        door.engine()
        import radar
        _safe("the CVE radar", radar.refresh)
        from .. import redalerts
        _safe("flaws in the news", lambda: radar.news_update(redalerts.cves()))
    _radar["t"] = threading.Thread(target=go, name="radar", daemon=True)
    _radar["t"].start()


def sentinel_now():
    """The big companies of Europe and Angola, watched by itself (sentinel.py). It has its own thread and its own clocks."""
    from .. import sentinel
    sentinel.tick()


def tick(now=None):
    now = now or time.time()
    _state["beat"] = now
    if _due("radar", 1800, now):
        _safe("the CVE radar", radar_now)
        from .. import leaks
        _safe("leak watch", leaks.daily)
    if _due("sentinel", 600, now):
        _safe("the alarm watch", sentinel_now)
        from .. import redalerts
        _safe("red alerts", redalerts.tick)
        from .. import mailrep
        _safe("mail watch", mailrep.tick)
    running = store.rows("SELECT * FROM sc_campaigns WHERE state='running' ORDER BY created")
    boxes = sorted({r["sender"] for r in store.rows("SELECT DISTINCT sender FROM sc_msgs WHERE channel='email' AND sent>?", now - 120 * 86400)})
    for b in boxes:
        if _due("read " + b, 300, now):
            _safe("reading %s" % b, mailer.read, b)
    if _due("tidy", 3600, now):
        _safe("tidy", tidy, now)
        _safe("forgetting", forget_old, now)
    for b in sorted({c["sender"] for c in running}):
        _safe("sending", mailer.send_next, b)
    for c in running:
        if not store.settings(c["org"])["on"]:
            continue
        if _due("hunt " + c["id"], 600, now):
            _safe("looking for companies", finder.hunt, c)
        if _due("prepare " + c["id"], 45, now):
            _safe("preparing", prepare, c)


def _safe(what, fn, *a):
    """One fault never ends the loop, and it is never silent."""
    try:
        r = fn(*a)
        _state["last"] = what
        return r
    except Exception as e:
        _state["fault"] = "%s: %s (%s)" % (what, type(e).__name__, time.strftime("%d %b %H:%M", time.gmtime()))
        print(json.dumps({"evt": "campaign_fault", "what": what.split(" ")[0], "err": "%s: %s" % (type(e).__name__, str(e)[:160])}), flush=True)
        return None


def state():
    return {"alive": time.time() - _state["beat"] < 1200, "beat": _state["beat"], "fault": _state["fault"]}


def start():
    if os.environ.get("CAMPAIGN_WORKER", "1") == "0":
        print('{"evt":"campaign_worker","state":"off by CAMPAIGN_WORKER=0"}', flush=True)
        return None

    def loop():
        n = _safe("start", store.on_start)
        print(json.dumps({"evt": "campaign_worker", "state": "on", "unknown_after_restart": n}), flush=True)
        while True:
            _safe("tick", tick)
            time.sleep(60)
    t = threading.Thread(target=loop, name="campaign", daemon=True)
    t.start()
    return t

"""joblog.py - one live log for every job that takes longer than a few seconds. His rule of 1 Jan 2027: always a full log, live and to download, a progress
bar, every step, and how long it still takes.

    j = joblog.start("mr-1a2b", owner, "Mail reputation", [("dns", "Read the mail setup", 10), ("lists", "Ask the lists", 60)])
    j.step("dns"); j.say("3 mail servers found"); ... ; j.done("The report is ready")        or j.fail("why"), j.wait("why")

Two small files for each job, on the disk: a reload, another device and a restart still see it. The share that is done is made of measured times: each step is
remembered with its seconds, the next job of the same kind uses the median. A job that a restart has killed says so, it never "runs" for ever.
The page part is components/JobLog.jsx. A log never stops the job it describes, and it never says what something costs us.
"""
import json
import os
import re
import threading
import time
import uuid

from .campaign import store as db

MOST_LINES, MOST_JOBS, KEEP = 3000, 500, 90 * 86400
BOOT = uuid.uuid4().hex
ID = re.compile(r"[a-z0-9][a-z0-9-]{3,80}")
MONEY = re.compile(r"\s*\((?:\$|USD|EUR|\u20ac)\s?[\d.,]+[^)]*\)|(?:\$|\u20ac)\s?\d[\d.,]*(?! ?(?:million|billion|m\b|bn))|\b\d[\d.,]*\s?(?:USD|EUR)\b(?! ?(?:million|billion))")
_lock = threading.RLock()


def _home():
    p = os.path.join(os.path.dirname(db.path()), "joblog")
    os.makedirs(p, exist_ok=True)
    return p


def _place(job, end):
    """The file of a job. The name comes from our own list of files, never from the address the browser asked for."""
    return next((os.path.join(_home(), n) for n in os.listdir(_home()) if n == "%s%s" % (job, end)), None)


def _read(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, TypeError):
        return None


def _write(name, v):
    p = os.path.join(_home(), name)
    t = "%s.%s.tmp" % (p, uuid.uuid4().hex[:8])
    with open(t, "w", encoding="utf-8") as fh:
        json.dump(v, fh, ensure_ascii=False)
    os.replace(t, p)


def _times():
    return _read(os.path.join(_home(), "_times.json")) or {}


def _tidy(now):
    fs = sorted((os.path.getmtime(os.path.join(_home(), n)), n) for n in os.listdir(_home()) if n.endswith(".json") and n[0] != "_")
    for at, n in fs[:max(0, len(fs) - MOST_JOBS)] + [x for x in fs if now - x[0] > KEEP]:
        for e in (".json", ".log"):
            try:
                os.remove(os.path.join(_home(), n[:-5] + e))
            except OSError:
                pass


class Job:
    """All methods are safe: a full disk costs the log, not the job."""

    def __init__(self, job, now=time.time):
        self.id, self.now = job, now

    def _safe(self, fn):
        try:
            with _lock:
                fn()
        except Exception as e:
            print(json.dumps({"evt": "joblog_fault", "job": self.id, "err": "%s: %s" % (type(e).__name__, str(e)[:120])}), flush=True)

    def _meta(self, **k):
        m = _read(os.path.join(_home(), self.id + ".json")) or {}
        m.update(k)
        _write(self.id + ".json", m)
        return m

    def say(self, text, level="info"):
        def go():
            p = os.path.join(_home(), self.id + ".log")
            m = _read(os.path.join(_home(), self.id + ".json")) or {}
            if m.get("n", 0) >= MOST_LINES:
                return
            s = MONEY.sub("", " ".join(str(text).split()))[:600] if m.get("n", 0) < MOST_LINES - 1 else "The log is full. The job goes on."
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": self.now(), "level": level, "step": m.get("step", ""), "text": s}, ensure_ascii=False) + "\n")
            self._meta(n=m.get("n", 0) + 1)
        self._safe(go)

    def step(self, key):
        def go():
            m = _read(os.path.join(_home(), self.id + ".json")) or {}
            self._end_step(m)
            m.update(step=key, since=self.now(), state="running", boot=BOOT)
            _write(self.id + ".json", m)
            self.say("== " + next((s["label"] for s in m.get("steps", []) if s["key"] == key), key))
        self._safe(go)

    def _end_step(self, m):
        k = m.get("step")
        if k and m.get("since"):
            took = max(0.0, self.now() - m["since"])
            m.setdefault("took", {})[k] = round(took, 1)
            t = _times()
            key = "%s/%s" % (m.get("kind"), k)
            t[key] = ([round(took, 1)] + t.get(key, []))[:15]
            _write("_times.json", t)
        m["since"] = 0

    def _stop(self, state, why, level):
        def go():
            if why:
                self.say(why, level)
            m = _read(os.path.join(_home(), self.id + ".json")) or {}
            if state == "done":
                self._end_step(m)
            m.update(state=state, why=MONEY.sub("", str(why))[:300], ended=self.now(), since=0)
            _write(self.id + ".json", m)
        self._safe(go)

    def done(self, why=""):
        self._stop("done", why, "ok")

    def wait(self, why):
        self._stop("waits", why, "warn")

    def fail(self, why):
        self._stop("failed", why, "bad")


class Silent(Job):
    """For a job that nobody watches: the same words, no file."""

    def __init__(self):
        pass

    def say(self, *a, **k):
        pass

    step = done = wait = fail = say


def start(job, owner, title, steps, kind="", org="", now=time.time):
    """steps = [(key, label, seconds)], the seconds are a first guess. A second start of the same job goes on in the same log. -> Job"""
    if not ID.fullmatch(job):
        raise ValueError("a job number has small letters, digits and hyphens")
    j = Job(job, now)

    def go():
        _tidy(now())
        old = _read(os.path.join(_home(), job + ".json")) or {}
        _write(job + ".json", {"id": job, "owner": str(owner or "").lower(), "org": org, "kind": kind or job.split("-")[0], "title": str(title)[:200], "steps": [{"key": k, "label": lab, "guess": g} for k, lab, g in steps],
                               "state": "running", "boot": BOOT, "started": now(), "ended": 0, "step": "", "since": 0, "took": {}, "why": "", "n": old.get("n", 0)})
        j.say("Start: %s" % title)
    j._safe(go)
    return j


def _share(m, now):
    """(percent, seconds left, longer than usual). PURE but for the remembered times"""
    t = _times()

    def usual(s):
        seen = sorted(t.get("%s/%s" % (m.get("kind"), s["key"])) or [])
        return max(0.5, float(seen[len(seen) // 2] if seen else s["guess"]))
    total = sum(map(usual, m["steps"])) or 1.0
    gone, late = 0.0, False
    for s in m["steps"]:
        u = usual(s)
        if s["key"] in (m.get("took") or {}):
            gone += u
        elif s["key"] == m.get("step") and m.get("since"):
            here = now - m["since"]
            late = here > 2 * u + 10
            gone += min(here, 0.95 * u)
    return min(99, int(100 * gone / total)), int(round(total - gone)), late


def view(job, after=0, now=None):
    """What the page shows, or None. Lines with a number above `after`."""
    now = now or time.time()
    p = _place(job, ".json")
    m = _read(p) if p else None
    if not m or "steps" not in m:
        return None
    state, why = m["state"], m.get("why", "")
    if state == "running" and m.get("boot") != BOOT:
        state, why = "stopped", "The server was restarted while this ran. Start it again."
    pct, left, late = _share(m, now) if state == "running" else (100 if state == "done" else _share(m, now)[0], 0, False)
    lines, lp = [], _place(job, ".log")
    if lp:
        with open(lp, encoding="utf-8") as fh:
            for n, x in enumerate(fh, 1):
                if n > after:
                    try:
                        lines.append(dict(json.loads(x), n=n))
                    except ValueError:
                        continue
    did = m.get("took") or {}
    return {"id": m["id"], "title": m["title"], "state": state, "why": why, "percent": pct, "left": left, "late": late, "started": m["started"], "ended": m.get("ended") or 0, "seconds": int((m.get("ended") or now) - m["started"]),
            "steps": [{"key": s["key"], "label": s["label"], "state": "done" if s["key"] in did else ("now" if s["key"] == m.get("step") and state == "running" else "open"), "seconds": did.get(s["key"])} for s in m["steps"]],
            "lines": lines[-1500:], "last": m.get("n", 0)}


def has(job):
    return os.path.exists(os.path.join(_home(), os.path.basename(str(job)) + ".json"))


def text(job):
    """The whole log as a plain file."""
    v = view(job)
    if not v:
        return None
    day = lambda ts: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts))                                                                     # noqa: E731
    head = ["Herkos, full log", v["title"], "Job %s, state: %s%s" % (v["id"], v["state"], (", " + v["why"]) if v["why"] else ""), "Started %s UTC, %d seconds" % (day(v["started"]), v["seconds"]), ""]
    return "\n".join(head + ["%s  %-5s %s" % (day(x["ts"]), x["level"].upper(), x["text"]) for x in v["lines"]]) + "\n"


def build_router(who, org_of):
    from fastapi import APIRouter, Depends, HTTPException
    from fastapi.responses import PlainTextResponse
    r = APIRouter(prefix="/api/joblog", tags=["joblog"])

    def mine(job, user):
        p = _place(job, ".json")
        m = _read(p) if p else None
        if not m or not (m.get("owner") == user.lower() or (m.get("org") and m["org"] == org_of(user))):
            raise HTTPException(status_code=404, detail="not found")
        return m["id"]

    @r.get("/{job}")
    def live(job: str, after: int = 0, user=Depends(who)):
        return view(mine(job, user), max(0, after))

    @r.get("/{job}/file")
    def whole(job: str, user=Depends(who)):
        i = mine(job, user)
        return PlainTextResponse(text(i), headers={"Content-Disposition": 'attachment; filename="herkos-log-%s.txt"' % i, "Cache-Control": "no-store"})
    return r

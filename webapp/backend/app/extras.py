"""extras.py - three doors that belong to a finished report: the cost with the customer's own answers, the weekly letter, and the bait.

    COST     GET/POST /api/assess/{id}/cost     losses.py rolls the years again with the answers of the person. A slide deck on request.
    WEEKLY   GET/POST /api/assess/{id}/weekly   once a week: what is new around THIS company. Nothing new = no letter
    BAIT     GET/POST/DELETE /api/bait          a file with false keys or a false login page. Nobody has a reason to touch it
             ANY  /t/{token}                    the touch. Open to everybody by design: the thief has no account here

WHAT THE BAIT DOES NOT DO. It attacks nobody, it opens nothing on the machine of the one who touches it, and the false login page sends no
password to us: its fields have no name, so the browser leaves them out. We see what every web server sees: time, address, program. Kept 30 days.
The answer to a touch is always the same, for a real token and for an invented one, so nobody can find out which tokens exist.
"""
import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time

from .settings import DATA_DIR

SITE = "https://herkos.net"
WEEK_S, KEEP_S, QUIET_S, MAX_BAITS, MAX_HITS = 7 * 86400, 30 * 86400, 3600, 10, 200
_lock = threading.Lock()


def _q(sql, *a):
    with _lock:
        c = sqlite3.connect(os.path.join(str(DATA_DIR), "extras.sqlite"), timeout=10)
        try:
            c.row_factory = sqlite3.Row
            c.executescript("CREATE TABLE IF NOT EXISTS weekly(job TEXT PRIMARY KEY, email TEXT, company TEXT, domain TEXT, country TEXT, sector TEXT, lang TEXT, last REAL, seen TEXT);"
                            "CREATE TABLE IF NOT EXISTS bait(id TEXT PRIMARY KEY, email TEXT, kind TEXT, name TEXT, token TEXT UNIQUE, made REAL, told REAL NOT NULL DEFAULT 0);"
                            "CREATE TABLE IF NOT EXISTS touch(bait TEXT, ts REAL, ip TEXT, ua TEXT);")
            with c:
                return [dict(r) for r in c.execute(sql, a).fetchall()]
        finally:
            c.close()


def _engine():
    from .campaign import door
    door.path()


def _json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def material(jobdir):
    """(findings, trade, research of the deep pass) of a run: the best version there is."""
    v2 = _json(jobdir / "findings_v2.json")
    geo = _json(jobdir / "deep" / "geopol.json") if v2 else {}
    return v2 or _json(jobdir / "findings.json"), (geo or _json(jobdir / "geopol.json")).get("sector") or "", _json(jobdir / "deep" / "threat_context.json")


# ---------------------------------------------------------------- 1. the cost
def cost(jobdir, raw):
    """-> cbiq.json with these answers. ValueError = one sentence for the person."""
    _engine()
    import losses
    fj, sector, ctx = material(jobdir)
    if not fj.get("target"):
        raise ValueError("this run has no findings file")
    return losses.build(fj, sector, ctx=ctx, answers=losses.clean(raw))


def short(d):
    """What the page needs of it."""
    return {k: d.get(k) for k in ("known", "incomeHow", "currency", "year", "worst", "insured", "scenarios", "fixes", "answers", "duties", "country", "countryName", "runs")}


def cost_deck(jobdir, d, lang, email, run=subprocess.run):
    """The slides with the answers in them. -> file name or ''."""
    _engine()
    import losses

    from . import brand
    src = jobdir / "cbiq_answers.json"
    src.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    name = "Answers_%s_C-BIQ.pptx" % (re.sub(r"[^A-Za-z0-9]+", "-", str(d.get("customer") or "company")).strip("-")[:60] or "company")
    out = jobdir / name
    r = run(["node", os.path.join(os.path.dirname(os.path.abspath(losses.__file__)), "build_cbiq_deck.js"), str(src), str(out)], capture_output=True, timeout=120, env={**os.environ, **brand.env_for(email), "DECK_LANG": lang})
    if r.returncode != 0 or not out.exists():
        print(json.dumps({"evt": "cost_deck", "err": (r.stderr or b"")[:300].decode("utf-8", "replace")}), flush=True)
        return ""
    return name


# ---------------------------------------------------------------- 2. the weekly letter
W = {"en": ("Herkos: new this week around %s", "Hello,\n\nthis is new since %s:\n\n%s\n\nYour report: %s\nStop these letters: open the report and switch off \"Weekly letter\".\n\nHerkos", "Attack nearby", "Attackers use this flaw now, and your report shows this product", "Your name on a public list"),
     "de": ("Herkos: neu in dieser Woche rund um %s", "Hallo,\n\ndas ist neu seit %s:\n\n%s\n\nIhr Bericht: %s\nBriefe abbestellen: Bericht öffnen und \"Wöchentlicher Brief\" ausschalten.\n\nHerkos", "Angriff in Ihrer Nähe", "Angreifer nutzen diese Lücke jetzt, und Ihr Bericht zeigt dieses Produkt", "Ihr Name auf einer öffentlichen Liste"),
     "pt": ("Herkos: novidades desta semana sobre %s", "Olá,\n\nnovidades desde %s:\n\n%s\n\nO seu relatório: %s\nPara parar estas cartas: abrir o relatório e desligar \"Carta semanal\".\n\nHerkos", "Ataque perto de si", "Os atacantes usam agora esta falha, e o seu relatório mostra este produto", "O seu nome numa lista pública"),
     "ru": ("Herkos: новое за неделю вокруг %s", "Здравствуйте!\n\nНовое с %s:\n\n%s\n\nВаш отчёт: %s\nОтключить письма: откройте отчёт и выключите «Еженедельное письмо».\n\nHerkos", "Атака рядом", "Эту уязвимость сейчас используют, и ваш отчёт показывает этот продукт", "Ваше имя в открытом списке")}


def _key(c):
    return "%s|%s" % (str(c.get("day"))[:7], re.sub(r"[^a-z0-9]", "", str(c.get("who") or "").lower())[:12])


def subscribe(job, jobdir, on):
    if not on:
        _q("DELETE FROM weekly WHERE job=?", job["job_id"])
        return
    fj, sector, _ctx = material(jobdir)
    i, geo = fj.get("identity") or {}, _json(jobdir / "geopol.json")
    doms = [d for d in i.get("domains") or [] if "." in str(d)]
    seen = [_key(c) for c in geo.get("cases") or []]
    _q("INSERT OR REPLACE INTO weekly VALUES (?,?,?,?,?,?,?,?,?)", job["job_id"], job["email"], str((fj.get("target") or {}).get("company") or job.get("company") or "")[:120], doms[0] if doms else "",
       str(i.get("seed_country") or ""), sector, job.get("lang") or "en", time.time(), json.dumps(seen))


def news(row, fj, ask, yes, now=None):
    """-> ([lines for the letter], [keys now seen]). Each case has its sentence word for word in a page of the search; Jev throws out what does not
    concern this trade and country; code decides."""
    _engine()
    import leakwatch
    import places
    import products
    import radar
    import threats

    from .campaign import door
    from .deep import research
    now, w, lines = now or time.time(), W.get(row["lang"]) or W["en"], []
    since, today, seen = time.strftime("%Y-%m-%d", time.gmtime(row["last"])), time.strftime("%Y-%m-%d", time.gmtime(now)), set(json.loads(row["seen"] or "[]"))
    q = dict(research.threat_questions(row["company"], row["domain"], places.name(row["country"]), row["sector"], row["lang"]))["cases"].replace("in the last three years", "in the last 30 days")
    door.use(research.ORG)
    a = ask({"kind": "site", "prompt": q, "uses": 2, "item": "weekly"})
    old = time.strftime("%Y-%m-%d", time.gmtime(now - 45 * 86400))
    ctx = research.threat_context({"cases": a}, row["company"], row["domain"], row["sector"], today)
    fresh = [c for c in ctx["cases"] if _key(c) not in seen and (c["day"] + "-28")[:10] >= old]
    if fresh:
        p = yes({"trade": row["sector"], "country": places.name(row["country"]), "cases": {"c%d" % i: {k: c[k] for k in ("day", "who", "what")} for i, c in enumerate(fresh)}},
                {"c%d" % i: "This is a real cyber attack, digital theft or arrest of hackers, and a %s company in %s should know about it" % (row["sector"] or "similar", places.name(row["country"]) or "this country") for i, c in enumerate(fresh)}, "herkos.weekly") or {}
        fresh = [c for i, c in enumerate(fresh) if p.get("c%d" % i) is None or p["c%d" % i] >= 0.5]
    threats.remember(fresh, row["country"], row["sector"])
    lines += ["- %s: %s, %s. %s (%s)" % (w[2], c["who"], c["day"], c["what"], c["url"]) for c in fresh[:5]]
    text = " | ".join("%s %s" % (f.get("title"), " ".join(map(str, f.get("evidence") or []))) for f in fj.get("findings") or [])
    have = {p.key for p in products.TABLE if p.seen.search(text)}
    lines += ["- %s: %s, %s (%s)" % (w[3], r["name"], r["cve"], r["link"] or "https://nvd.nist.gov/vuln/detail/" + r["cve"]) for r in radar.top() if r["since"] > since and r["key"] in have][:5]
    hits = leakwatch.check([row["company"]] if "." not in row["company"] else [row["company"].split(".")[0]], [row["domain"]] if row["domain"] else [])["hits"]
    lines += ["- %s: %s, %s (%s)" % (w[4], h["title"], h["source"], h["url"]) for h in hits if h["day"] > since][:5]
    return lines, sorted(seen | {_key(c) for c in ctx["cases"]})[-400:]


def tick(dir_of, ask=None, yes=None, send=None, now=None):
    """One letter at most for each call. The week counts from the last look, also when nothing was new."""
    now = now or time.time()
    r = _q("SELECT * FROM weekly WHERE last<? ORDER BY last LIMIT 1", now - WEEK_S)
    if not r:
        return ""
    row = r[0]
    from . import leaks
    from .campaign import door
    if leaks.stop_reason(row["company"]):
        _q("UPDATE weekly SET last=? WHERE job=?", now, row["job"])
        return "stopped"
    _engine()
    import jev
    if ask is None and door.no_money(0.02):
        return ""                                               # tomorrow
    lines, seen = news(row, material(dir_of(row["email"], row["job"]))[0], ask or door.ask, yes or jev.yes, now)
    _q("UPDATE weekly SET last=?, seen=? WHERE job=?", now, json.dumps(seen), row["job"])
    print(json.dumps({"evt": "weekly", "job": row["job"], "new": len(lines)}), flush=True)
    if not lines:
        return "nothing new"
    w = W.get(row["lang"]) or W["en"]
    if send is None:
        from . import notify
        send = lambda to, s, b: notify.email(s, b, to=[to])                                   # noqa: E731
    send(row["email"], w[0] % row["company"], w[1] % (time.strftime("%Y-%m-%d", time.gmtime(row["last"])), "\n".join(lines), "%s/app?job=%s" % (SITE, row["job"])))
    return "sent"


# ---------------------------------------------------------------- 3. the bait
def touched(token, ip, ua, now=None, send=None):
    """Somebody asked for a bait address. Writes it down and tells the owner, at most once an hour for each bait."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,48}", str(token or "")):
        return False
    r = _q("SELECT * FROM bait WHERE token=?", token)
    if not r:
        return False
    b, now, ua = r[0], now or time.time(), re.sub(r"[^\x20-\x7e]", "", str(ua or ""))[:160]
    _q("DELETE FROM touch WHERE ts<?", now - KEEP_S)
    if _q("SELECT COUNT(*) n FROM touch WHERE bait=?", b["id"])[0]["n"] < MAX_HITS:
        _q("INSERT INTO touch VALUES (?,?,?,?)", b["id"], now, str(ip or "")[:60], ua)
    print(json.dumps({"evt": "bait_touched", "bait": b["id"]}), flush=True)
    if now - b["told"] >= QUIET_S:
        _q("UPDATE bait SET told=? WHERE id=?", now, b["id"])
        if send is None:
            from . import notify
            send = lambda to, s, t: notify.fire_and_forget(notify.email, s, t, [to])          # noqa: E731
        send(b["email"], "Herkos ALARM: somebody touched your bait \"%s\"" % b["name"],
             "Somebody opened the bait \"%s\".\n\nTime: %s UTC\nAddress: %s\nProgram: %s\n\nNobody has a reason to touch it. Somebody has read the place where you put it.\n\n"
             "Do this now:\n1. Look who opened that folder or server in the last hours.\n2. Change the real passwords that lie near it.\n3. Upload the log of that server: %s/app/attack\n\n"
             "Do not attack the address. It often belongs to a victim.\nMore touches in the next hour stand on the page, without a new mail." % (b["name"], time.strftime("%Y-%m-%d %H:%M", time.gmtime(now)), ip, ua or "no name", SITE))
    return True


def bait_file(b):
    """(file name, type, text) to put somewhere. The keys are made of chance and open nothing."""
    u, r = "%s/t/%s" % (SITE, b["token"]), secrets.token_hex
    if b["kind"] == "page":
        return "admin-login.html", "text/html", ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"robots\" content=\"noindex\"><title>Administration</title>\n<style>body{font:16px sans-serif;display:grid;place-items:center;min-height:90vh}"
                "form{display:grid;gap:10px;width:260px}</style>\n<form action=\"%s\" method=\"get\"><h1>Administration</h1><input placeholder=\"User\" autocomplete=\"off\"><input type=\"password\" placeholder=\"Password\" autocomplete=\"off\">"
                "<button>Sign in</button></form>\n<img src=\"%s\" alt=\"\" width=\"1\" height=\"1\">\n</html>\n" % (u, u))
    return "backup-access.txt", "text/plain", "Backup system, only for administrators\n\nconsole: %s\nuser: svc-backup\nrecovery code: %s-%s\nrestore: curl -H \"X-Code: %s\" %s\n" % (u, r(4), r(4), r(8), u)


def build_router(ready, own_job, job_dir, client_ip, log):
    from fastapi import APIRouter, HTTPException, Request
    from fastapi.responses import PlainTextResponse, Response
    r = APIRouter()

    async def body(request):
        raw = await request.body()
        try:
            d = json.loads(raw) if 0 < len(raw) < 4000 else {}
        except ValueError:
            d = {}
        return d if isinstance(d, dict) else {}

    @r.get("/api/assess/{job_id}/cost")
    def cost_now(job_id: str, request: Request):
        job = own_job(request, job_id)
        d = job_dir(job["email"], job_id)
        try:
            return short(cost(d, _json(d / "cbiq_answers.json").get("answers") or {}))
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))

    @r.post("/api/assess/{job_id}/cost")
    async def cost_new(job_id: str, request: Request):
        import asyncio
        job = own_job(request, job_id)
        q, folder = await body(request), job_dir(job["email"], job_id)
        try:
            d = await asyncio.to_thread(cost, folder, q.get("answers") or {})
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        out = short(d)
        if q.get("deck"):
            name = await asyncio.to_thread(cost_deck, folder, d, job.get("lang") or "en", job["email"])
            out["deck"] = {"name": name, "url": "/api/assess/%s/deck/%s" % (job_id, name)} if name else None
        log(evt="cost_answers", user=job["email"], job=job_id, answered=len(d["answers"]), deck=bool(q.get("deck")))
        return out

    @r.get("/api/assess/{job_id}/weekly")
    def weekly_state(job_id: str, request: Request):
        own_job(request, job_id)
        w = _q("SELECT last FROM weekly WHERE job=?", job_id)
        return {"on": bool(w), "last": w[0]["last"] if w else 0}

    @r.post("/api/assess/{job_id}/weekly")
    async def weekly_set(job_id: str, request: Request):
        job = own_job(request, job_id)
        on = bool((await body(request)).get("on"))
        if on and job.get("status") != "done":
            raise HTTPException(status_code=409, detail="the run is not finished")
        if on and _q("SELECT COUNT(*) n FROM weekly WHERE email=? AND job<>?", job["email"], job_id)[0]["n"] >= 10:
            raise HTTPException(status_code=409, detail="at most 10 weekly letters for one account")
        subscribe(job, job_dir(job["email"], job_id), on)
        log(evt="weekly_letter", user=job["email"], job=job_id, on=on)
        return {"on": on}

    @r.get("/api/bait")
    def baits(request: Request):
        me = ready(request)
        rows = _q("SELECT id, kind, name, token, made FROM bait WHERE email=? ORDER BY made DESC", me)
        for b in rows:
            b["touches"] = _q("SELECT ts, ip, ua FROM touch WHERE bait=? ORDER BY ts DESC LIMIT 20", b["id"])
            b["url"] = "%s/t/%s" % (SITE, b.pop("token"))
        return {"baits": rows}

    @r.post("/api/bait")
    async def bait_new(request: Request):
        me, q = ready(request), await body(request)
        if q.get("kind") not in ("key", "page"):
            raise HTTPException(status_code=422, detail="unknown kind")
        if _q("SELECT COUNT(*) n FROM bait WHERE email=?", me)[0]["n"] >= MAX_BAITS:
            raise HTTPException(status_code=409, detail="at most %d baits. Delete one first" % MAX_BAITS)
        i = "b" + secrets.token_hex(6)
        _q("INSERT INTO bait(id, email, kind, name, token, made) VALUES (?,?,?,?,?,?)", i, me, q["kind"], " ".join(str(q.get("name") or "").split())[:60] or "bait", secrets.token_urlsafe(24), time.time())
        log(evt="bait_made", user=me, bait=i, kind=q["kind"])
        return {"id": i}

    @r.get("/api/bait/{i}/file")
    def bait_get(i: str, request: Request):
        b = _q("SELECT * FROM bait WHERE id=? AND email=?", i, ready(request))
        if not b:
            raise HTTPException(status_code=404, detail="not found")
        name, kind, text = bait_file(b[0])
        return Response(text, media_type=kind + "; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="%s"' % name, "X-Content-Type-Options": "nosniff"})

    @r.delete("/api/bait/{i}")
    def bait_drop(i: str, request: Request):
        me = ready(request)
        if not _q("SELECT id FROM bait WHERE id=? AND email=?", i, me):
            raise HTTPException(status_code=404, detail="not found")
        _q("DELETE FROM touch WHERE bait=?", i)
        _q("DELETE FROM bait WHERE id=?", i)
        return {"ok": True}

    @r.api_route("/t/{token}", methods=["GET", "POST", "HEAD"])
    def touch(token: str, request: Request):
        touched(token, client_ip(request), request.headers.get("user-agent"))
        return PlainTextResponse("access denied", status_code=403, headers={"Cache-Control": "no-store"})

    return r

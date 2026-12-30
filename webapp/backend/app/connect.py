"""connect.py - Herkos for machines: a key for the customer's own tools, and a message when a report is ready.

    GET  /api/v1/assessments                       the runs of this account
    POST /api/v1/assessments {"company": ...}      start one (same rules and limits as on the page)
    GET  /api/v1/assessments/{id}                  state and counts
    GET  /api/v1/assessments/{id}/findings         JSON, or ?format=csv  (findings_export.py, schema herkos.findings/1)

    A webhook is a POST to the customer's https address when a run is finished: company, counts, link. No finding and no address of
    a server is in it. Header X-Herkos-Signature: sha256=<HMAC of "timestamp.body">, X-Herkos-Timestamp: seconds.

A KEY is shown once and stored as a hash. It belongs to one account and can do less than a sign-in: only the four calls above, no
password, no users, no other page. A blocked or removed account blocks its keys in the same moment.

A WEBHOOK ADDRESS IS CHOSEN BY A STRANGER, and this server stands beside databases. So: https only, no redirect is followed, the
name is looked up once, every answer has to be a public address, and the connection goes to exactly that address.
"""
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import ssl
import threading
import time
import urllib.parse

from .settings import DATA_DIR

PREFIX, MAX_KEYS, MAX_HOOKS = "hk_", 5, 3
TRIES = (0, 30, 300)                 # seconds before each try
PER_MIN = 60                         # calls of one key in a minute
_lock, _calls = threading.Lock(), {}


def _con():
    c = sqlite3.connect(os.path.join(str(DATA_DIR), "connect.sqlite"), timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript("CREATE TABLE IF NOT EXISTS keys(id TEXT PRIMARY KEY, email TEXT, name TEXT, hash TEXT UNIQUE, tail TEXT, created REAL, used REAL NOT NULL DEFAULT 0);"
                    "CREATE TABLE IF NOT EXISTS hooks(id TEXT PRIMARY KEY, email TEXT, url TEXT, secret TEXT, created REAL, state TEXT NOT NULL DEFAULT '', at REAL NOT NULL DEFAULT 0);")
    return c


def _q(sql, *a):
    with _lock:
        c = _con()
        try:
            with c:
                return [dict(r) for r in c.execute(sql, a).fetchall()]
        finally:
            c.close()


# ---------------------------------------------------------------- keys
def new_key(email, name):
    if len(_q("SELECT id FROM keys WHERE email=?", email)) >= MAX_KEYS:
        raise ValueError("at most %d keys. Delete one first" % MAX_KEYS)
    key = PREFIX + secrets.token_urlsafe(32)
    _q("INSERT INTO keys(id, email, name, hash, tail, created) VALUES (?,?,?,?,?,?)", "k" + secrets.token_hex(6), email, " ".join(str(name or "").split())[:60] or "key",
       hashlib.sha256(key.encode()).hexdigest(), key[-4:], time.time())
    return key


def owner(header):
    """Whose key is it? '' = nobody's. The hash is compared by the database's index: the key itself has 256 random bits."""
    m = re.fullmatch(r"Bearer (hk_[A-Za-z0-9_-]{40,60})", str(header or "").strip())
    if not m:
        return ""
    r = _q("SELECT id, email, used FROM keys WHERE hash=?", hashlib.sha256(m.group(1).encode()).hexdigest())
    if not r:
        return ""
    if time.time() - r[0]["used"] > 60:
        _q("UPDATE keys SET used=? WHERE id=?", time.time(), r[0]["id"])
    return r[0]["email"]


def too_fast(email, now=None):
    now = now or time.time()
    with _lock:
        xs = [t for t in _calls.get(email, []) if now - t < 60]
        full = len(xs) >= PER_MIN
        _calls[email] = xs if full else xs + [now]
        if len(_calls) > 5000:
            _calls.clear()
    return full


# ---------------------------------------------------------------- webhooks
def target(url, resolve=None):
    """(host, port, path, address) of a webhook, or ValueError with the reason in plain words."""
    p = urllib.parse.urlsplit(str(url or "").strip())
    if p.scheme != "https" or not p.hostname or p.username or p.password or len(str(url)) > 500 or re.search(r"[\x00-\x20\x7f]", str(url).strip()):
        raise ValueError("the address has to start with https:// and hold no user name")
    try:
        port = p.port or 443
        found = {x[4][0] for x in (resolve or socket.getaddrinfo)(p.hostname, port, proto=socket.IPPROTO_TCP)}
    except (OSError, ValueError, UnicodeError):
        raise ValueError("this name can not be found") from None
    for a in found:
        ip = ipaddress.ip_address(a.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise ValueError("this address is not on the public internet")
    if not found:
        raise ValueError("this name can not be found")
    return p.hostname, port, (p.path or "/") + ("?" + p.query if p.query else ""), sorted(found)[0]


def sign(secret, ts, body):
    return "sha256=" + hmac.new(secret.encode(), ("%d." % ts).encode() + body, hashlib.sha256).hexdigest()


class _Pinned(http.client.HTTPSConnection):
    """Connects to the address that was checked, and still asks for the certificate of the name."""
    def __init__(self, host, port, addr):
        super().__init__(host, port, timeout=10, context=ssl.create_default_context())
        self._addr = addr

    def connect(self):
        self.sock = self._context.wrap_socket(socket.create_connection((self._addr, self.port), self.timeout), server_hostname=self.host)


def post(url, secret, doc, now=None, open_=None, resolve=None):
    """-> '' when the customer's server said 2xx, else why not. A redirect is a no."""
    try:
        host, port, path, addr = target(url, resolve)
        body, ts = json.dumps(doc, ensure_ascii=False).encode("utf-8"), int(now or time.time())
        c = (open_ or _Pinned)(host, port, addr)
        try:
            c.request("POST", path, body, {"Content-Type": "application/json", "User-Agent": "Herkos-Webhook/1.0 (+https://herkos.net)", "X-Herkos-Timestamp": str(ts),
                                           "X-Herkos-Signature": sign(secret, ts, body)})
            code = c.getresponse().status
        finally:
            c.close()
        return "" if 200 <= code < 300 else "the server answered %d" % code
    except ValueError as e:
        return str(e)
    except Exception as e:
        return "no connection (%s)" % type(e).__name__


def new_hook(email, url, resolve=None):
    if len(_q("SELECT id FROM hooks WHERE email=?", email)) >= MAX_HOOKS:
        raise ValueError("at most %d webhooks. Delete one first" % MAX_HOOKS)
    target(url, resolve)
    secret = secrets.token_urlsafe(32)
    _q("INSERT INTO hooks(id, email, url, secret, created) VALUES (?,?,?,?,?)", "w" + secrets.token_hex(6), email, str(url).strip(), secret, time.time())
    return secret


def tell(email, doc, sleep=time.sleep, send=None):
    """One finished run to every webhook of this account. Three tries, then the page shows why it failed."""
    for h in _q("SELECT * FROM hooks WHERE email=?", email.lower()):
        why = "not sent"
        for wait in TRIES:
            sleep(wait)
            why = (send or post)(h["url"], h["secret"], doc)
            if not why:
                break
        _q("UPDATE hooks SET state=?, at=? WHERE id=?", why or "ok", time.time(), h["id"])


def finished(email, job_id, company, status, summary):
    """Called at the end of every run. It never holds up or breaks the run."""
    try:
        if not _q("SELECT 1 x FROM hooks WHERE email=? LIMIT 1", email.lower()):
            return
        doc = {"event": "assessment.finished", "id": job_id, "company": company, "status": status, "counts": {k: (summary or {}).get(k) or 0 for k in ("critical", "high", "medium", "low")},
               "findings_url": "https://herkos.net/api/v1/assessments/%s/findings" % job_id}
        threading.Thread(target=tell, args=(email, doc), name="webhook", daemon=True).start()
    except Exception as e:
        print(json.dumps({"evt": "webhook_fault", "err": type(e).__name__}), flush=True)


# ---------------------------------------------------------------- the routes
def build_router(signed_in, allowed, runs, run_of, folder, start, log=lambda **k: None):
    """signed_in(request) -> email of the page's user. allowed(email) -> may this account still work, asked at EVERY call with a key."""
    from fastapi import APIRouter, HTTPException, Request
    from fastapi.responses import FileResponse
    from pydantic import BaseModel
    r = APIRouter(tags=["connect"])

    class KeyReq(BaseModel):
        name: str = ""

    class HookReq(BaseModel):
        url: str = ""

    class StartReq(BaseModel):
        company: str = ""
        lang: str = "en"

    def by_key(request):
        email = owner(request.headers.get("authorization"))
        if not email or not allowed(email):
            raise HTTPException(status_code=401, detail="a valid key is needed: Authorization: Bearer hk_...")
        if too_fast(email):
            raise HTTPException(status_code=429, detail="more than %d calls in a minute" % PER_MIN, headers={"Retry-After": "60"})
        return email

    def mine(email, i):
        j = run_of(i) if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", i) else None
        if not j or j["email"] != email.lower():
            raise HTTPException(status_code=404, detail="not found")
        return j

    @r.get("/api/connect")
    def board(request: Request):
        e = signed_in(request).lower()
        return {"keys": _q("SELECT id, name, tail, created, used FROM keys WHERE email=? ORDER BY created", e), "hooks": _q("SELECT id, url, created, state, at FROM hooks WHERE email=? ORDER BY created", e)}

    @r.post("/api/connect/keys")
    def add_key(q: KeyReq, request: Request):
        e = signed_in(request).lower()
        try:
            key = new_key(e, q.name)
        except ValueError as x:
            raise HTTPException(status_code=400, detail=str(x))
        log(evt="api_key_new", user=e)
        return {"ok": True, "key": key}                       # shown once, never stored

    @r.delete("/api/connect/keys/{i}")
    def drop_key(i: str, request: Request):
        e = signed_in(request).lower()
        _q("DELETE FROM keys WHERE id=? AND email=?", i, e)
        log(evt="api_key_gone", user=e)
        return {"ok": True}

    @r.post("/api/connect/hooks")
    def add_hook(q: HookReq, request: Request):
        e = signed_in(request).lower()
        try:
            secret = new_hook(e, q.url)
        except ValueError as x:
            raise HTTPException(status_code=400, detail=str(x))
        log(evt="webhook_new", user=e)
        return {"ok": True, "secret": secret}

    @r.delete("/api/connect/hooks/{i}")
    def drop_hook(i: str, request: Request):
        _q("DELETE FROM hooks WHERE id=? AND email=?", i, signed_in(request).lower())
        return {"ok": True}

    @r.get("/api/v1/assessments")
    def v1_list(request: Request):
        e = by_key(request)
        return {"assessments": [{"id": j["job_id"], "company": j["company"], "date": time.strftime("%Y-%m-%d", time.gmtime(j.get("created") or 0)), "status": j.get("status")} for j in runs(e)]}

    @r.post("/api/v1/assessments", status_code=202)
    async def v1_start(q: StartReq, request: Request):
        return {"id": (await start(by_key(request), q.company, q.lang, request))["job_id"], "status": "running"}

    @r.get("/api/v1/assessments/{i}")
    def v1_one(i: str, request: Request):
        j = mine(by_key(request), i)
        s = j.get("summary") or {}
        return {"id": i, "company": j["company"], "status": j["status"], "counts": {k: s.get(k) or 0 for k in ("critical", "high", "medium", "low")}}

    @r.get("/api/v1/assessments/{i}/findings")
    def v1_findings(i: str, request: Request, format: str = "json"):
        e = by_key(request)
        mine(e, i)
        if format not in ("json", "csv"):
            raise HTTPException(status_code=400, detail="format is json or csv")
        d = folder(e, i)
        # version 2 of the deep pass is the better one when it is there
        found = [p for a in ("v2_", "") for p in sorted(d.glob(a + "*_Herkos_Findings." + format)) if a or not p.name.startswith("v2_")]
        if not found:
            raise HTTPException(status_code=409, detail="no findings yet: the run is not finished, or it is older than this function")
        return FileResponse(str(found[0]), media_type="application/json" if format == "json" else "text/csv; charset=utf-8", filename=found[0].name)

    return r

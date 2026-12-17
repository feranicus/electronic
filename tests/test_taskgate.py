"""taskgate: herkos.net's sign-in in front of tasks.herkos.net, and the OIDC provider Kaneo uses.

Driven end to end in-process: a fake colt_auth.Auth (the real one mails a code through the Gmail
API), the real router, a real FastAPI app. Every request carries the tasks.herkos.net Host.
"""
import base64
import hashlib
import os
import re
import sys
import urllib.parse

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)

import asyncio                              # noqa: E402
import json as _json                        # noqa: E402

from fastapi import FastAPI                 # noqa: E402

from app import taskgate as G               # noqa: E402

H = {"host": "tasks.herkos.net"}


class FakeAuth:
    """begin -> otp_sent with code 123456 for the right password; verify checks it."""
    def __init__(self):
        self.pending = {}

    def begin(self, uid, email, pw):
        if pw != "pw":
            return "denied", "Access denied."
        self.pending[uid] = "123456"
        return "otp_sent", "sent"

    def verify(self, uid, code):
        ok = self.pending.get(uid) == code
        if ok:
            self.pending.pop(uid)
        return ok, "" if ok else "wrong code"


class _Resp:
    def __init__(self, status, headers, body):
        self.status_code, self.headers, self.content = status, headers, body
        self.text = body.decode("utf-8", "replace")

    def json(self):
        return _json.loads(self.content or b"{}")


class _Cookies(dict):
    def set(self, name, value):
        self[name] = value


class AsgiClient:
    """A raw-ASGI client, NOT starlette.testclient.

    WHY (2026-12-17, CI run #360). TestClient imports httpx, which is NOT a dependency of colt-web
    (webapp/backend/requirements.txt), so the gate image does not have it and this module died at
    COLLECTION - green on the sandbox and the operator's PC, which both happened to carry httpx.
    test_security_headers.py and test_white_label_api.py already drive the app this way for the
    same reason; the receive contract is the one test_white_label_api._receive_for documents
    (deliver the body once, then report a disconnect). Redirects are never followed."""

    def __init__(self, app, host="tasks.herkos.net"):
        self.app, self.host, self.cookies = app, host, _Cookies()

    def _do(self, method, url, headers=None, body=b"", ctype=None):
        path, _, query = url.partition("?")
        hdrs = {"host": self.host}
        hdrs.update({k.lower(): v for k, v in (headers or {}).items()})
        if ctype:
            hdrs["content-type"] = ctype
        hdrs["content-length"] = str(len(body))
        if self.cookies:
            hdrs["cookie"] = "; ".join("%s=%s" % kv for kv in self.cookies.items())
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                 "method": method, "scheme": "https", "path": path, "raw_path": path.encode(),
                 "query_string": query.encode(), "root_path": "",
                 "headers": [(k.encode(), v.encode()) for k, v in hdrs.items()],
                 "client": ("127.0.0.1", 1), "server": (self.host, 443)}
        sent = {"body": False}
        got = {"status": 0, "headers": {}, "body": b""}

        async def receive():
            if sent["body"]:
                return {"type": "http.disconnect"}
            sent["body"] = True
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(msg):
            if msg["type"] == "http.response.start":
                got["status"] = msg["status"]
                for k, v in msg.get("headers", []):
                    k, v = k.decode().lower(), v.decode()
                    got["headers"][k] = v
                    if k == "set-cookie":
                        name, _, rest = v.partition("=")
                        val = rest.split(";", 1)[0]
                        if val and "max-age=0" not in v.lower():
                            self.cookies[name] = val
                        else:
                            self.cookies.pop(name, None)
            elif msg["type"] == "http.response.body":
                got["body"] += msg.get("body") or b""

        asyncio.run(self.app(scope, receive, send))
        return _Resp(got["status"], got["headers"], got["body"])

    def get(self, url, headers=None, follow_redirects=False):
        return self._do("GET", url, headers)

    def post(self, url, data=None, headers=None, follow_redirects=False):
        body = urllib.parse.urlencode(data or {}).encode()
        return self._do("POST", url, headers, body, "application/x-www-form-urlencoded")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(G, "allowed", lambda e: bool(e) and e.endswith("@s4biz.io"))
    app = FastAPI()
    app.include_router(G.build_router(FakeAuth()))
    return AsgiClient(app)


def _sign_in(c, email="anna.k@s4biz.io"):
    r = c.post("/api/gate/begin", data={"email": email, "password": "pw", "next": "/board"},
               headers=H)
    assert "Check your email" in r.text
    r = c.post("/api/gate/verify", data={"email": email, "code": "123456", "next": "/board"},
               headers=H, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/board"
    return r


# ---- the gate -------------------------------------------------------------------------------
def test_an_anonymous_page_request_is_sent_to_the_sign_in_page(client):
    r = client.get("/api/gate/check", headers=dict(H, **{"x-forwarded-uri": "/projects/7"}),
                   follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/api/gate/login?next=" + urllib.parse.quote("/projects/7")


def test_an_anonymous_api_call_is_refused_not_redirected(client):
    r = client.get("/api/gate/check", headers=dict(H, **{"x-forwarded-uri": "/api/tasks"}),
                   follow_redirects=False)
    assert r.status_code == 401


def test_the_code_is_the_way_in_and_the_cookie_is_host_only_secure_httponly(client):
    r = _sign_in(client)
    sc = r.headers["set-cookie"]
    assert sc.startswith("tasks_gate=")
    assert "HttpOnly" in sc and "Secure" in sc and "Domain=" not in sc
    r = client.get("/api/gate/check", headers=dict(H, **{"x-forwarded-uri": "/"}),
                   follow_redirects=False)
    assert r.status_code == 200 and r.headers["x-tasks-user"] == "anna.k@s4biz.io"


def test_a_wrong_code_does_not_open_the_board(client):
    client.post("/api/gate/begin", data={"email": "a@s4biz.io", "password": "pw"}, headers=H)
    r = client.post("/api/gate/verify", data={"email": "a@s4biz.io", "code": "000000"},
                    headers=H, follow_redirects=False)
    assert r.status_code == 200 and "not accepted" in r.text or "wrong code" in r.text
    assert "set-cookie" not in r.headers


def test_only_s4biz_addresses_get_a_code(client):
    r = client.post("/api/gate/begin", data={"email": "eve@gmail.com", "password": "pw"},
                    headers=H)
    assert "@s4biz.io accounts only" in r.text and "Check your email" not in r.text


def test_a_forged_cookie_is_refused(client):
    client.cookies.set("tasks_gate", "eyJlbWFpbCI6ImFAczRiaXouaW8ifQ.forged.sig")
    r = client.get("/api/gate/check", headers=dict(H, **{"x-forwarded-uri": "/"}),
                   follow_redirects=False)
    assert r.status_code == 302


def test_a_person_removed_from_the_allow_list_is_out_at_the_next_click(client, monkeypatch):
    _sign_in(client)
    monkeypatch.setattr(G, "allowed", lambda e: False)
    r = client.get("/api/gate/check", headers=dict(H, **{"x-forwarded-uri": "/"}),
                   follow_redirects=False)
    assert r.status_code == 302


def test_every_browser_route_is_404_on_any_other_host(client):
    other = {"host": "herkos.net"}
    for path in ("/api/gate/check", "/api/gate/login", "/api/gate/oidc/authorize"):
        assert client.get(path, headers=other, follow_redirects=False).status_code == 404, path


def test_next_can_never_leave_the_host():
    for bad in ("https://evil.example/", "//evil.example/x", "/\\evil", "javascript:alert(1)"):
        assert G._safe_next(bad) == "/", bad
    assert G._safe_next("/projects/7?x=1") == "/projects/7?x=1"


# ---- the OIDC provider ----------------------------------------------------------------------
def _authorize(c, verifier="v" * 50, **over):
    ch = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    q = {"client_id": "kaneo", "redirect_uri": G.REDIRECT_URI, "response_type": "code",
         "state": "st1", "code_challenge": ch, "code_challenge_method": "S256"}
    q.update(over)
    return c.get("/api/gate/oidc/authorize?" + urllib.parse.urlencode(q), headers=H,
                 follow_redirects=False)


def _code_of(r):
    return urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).query)["code"][0]


def _token(c, code, verifier="v" * 50, secret=None):
    return c.post("/api/gate/oidc/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": G.REDIRECT_URI,
        "client_id": "kaneo", "client_secret": secret or G.client_secret(),
        "code_verifier": verifier})


def test_one_code_is_the_whole_sign_in(client):
    _sign_in(client)
    r = _authorize(client)
    assert r.status_code == 302 and r.headers["location"].startswith(G.REDIRECT_URI + "?")
    assert "state=st1" in r.headers["location"]
    t = _token(client, _code_of(r))
    assert t.status_code == 200, t.text
    u = client.get("/api/gate/oidc/userinfo",
                   headers={"authorization": "Bearer " + t.json()["access_token"]})
    assert u.json()["email"] == "anna.k@s4biz.io" and u.json()["email_verified"] is True


def test_authorize_without_the_gate_cookie_goes_to_the_sign_in_page(client):
    r = _authorize(client)
    assert r.status_code == 302 and r.headers["location"].startswith("/api/gate/login?next=")


def test_an_unregistered_redirect_uri_never_receives_a_code(client):
    _sign_in(client)
    r = _authorize(client, redirect_uri="https://evil.example/cb")
    assert r.status_code == 400 and "evil" not in r.headers.get("location", "")


def test_the_token_needs_the_secret_the_verifier_and_a_fresh_code(client):
    _sign_in(client)
    code = _code_of(_authorize(client))
    assert _token(client, code, secret="0" * 64).status_code == 401
    assert _token(client, code, verifier="w" * 50).status_code == 400
    assert _token(client, code).status_code == 200
    assert _token(client, code).status_code == 400, "a code must work once"


def test_userinfo_refuses_a_missing_or_forged_bearer(client):
    assert client.get("/api/gate/oidc/userinfo").status_code == 401
    assert client.get("/api/gate/oidc/userinfo",
                      headers={"authorization": "Bearer abc.def"}).status_code == 401


def test_the_client_secret_is_derived_and_stable():
    a, b = G.client_secret(), G.client_secret()
    assert a == b and re.fullmatch(r"[0-9a-f]{64}", a)


def test_this_module_does_not_need_httpx():
    """The gate image has no httpx (not a colt-web dependency). Asserted on the IMPORTS, comments
    and docstrings excluded (class 4), so the TestClient import cannot quietly come back."""
    import ast
    tree = ast.parse(open(__file__, "rb").read().decode("utf-8"))
    mods = {getattr(n, "module", None) or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(m.startswith(("httpx", "starlette.testclient", "fastapi.testclient"))
                   for m in mods), mods


def test_main_mounts_the_gate_before_the_spa_catch_all():
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), "rb").read().decode()
    assert src.index("app.include_router(_taskgate.build_router(") < \
        src.index('@app.get("/{full_path:path}")')

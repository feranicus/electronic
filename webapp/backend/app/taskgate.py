"""taskgate.py - herkos.net's own sign-in, in front of the team task board (tasks.herkos.net).

WHAT THE OPERATOR ASKED FOR (17 Dec 2026): "make a sign in process exactly like to herkos.net, no
need google sign, all emails with @s4biz.io should be able to sign in with zero trust process of
receiving a code to their email and then using this code to continue".

So the board gets NO identity system of its own. Two things, both served by colt-web, both reusing
the herkos.net sign-in (colt_auth.Auth: allow-list, access password, 6-digit code mailed through the
Gmail API - SMTP is blocked on this droplet, so Kaneo could never send its own codes):

  1. THE GATE (zero trust). Caddy asks /api/gate/check before EVERY request to tasks.herkos.net
     (`forward_auth`). No valid gate cookie, no byte of Kaneo is served - not its login page, not
     its API, not its first-run setup screen. The cookie is host-only on tasks.herkos.net, signed
     with colt-web's SESSION_SECRET under its own salt, 12 hours, and re-checked against the
     domain rule on every request, so removing someone from the allow-list ends their access at
     the next click.
  2. AN OIDC PROVIDER FOR KANEO. Kaneo is configured with CUSTOM_OAUTH_AUTO_LOGIN, so after the
     gate it immediately asks /api/gate/oidc/authorize - which sees the gate cookie and answers at
     once. One code, one sign-in: the person never sees a second login. Kaneo creates the account
     from the verified email on first sign-in; local passwords, guests and its own form are off.

WHO MAY ENTER: @s4biz.io addresses only (TASKS_DOMAINS), AND colt_auth.email_allowed - the same
one gate as the bots and herkos.net, so a disabled account is refused here too. Narrower than
herkos.net on purpose: partners and Colt AEs use the assessment platform, the board is internal.

STATELESS. Every artefact (gate cookie, authorization code, access token) is an itsdangerous
token with its own salt and lifetime, so it works with any number of uvicorn workers and survives
a restart. An authorization code is single-use within a process and expires in 60 seconds.

The client secret is DERIVED (HMAC of SESSION_SECRET), so there is one secret, in colt-web's env,
and tasks.py reads the derived value from the running container into Kaneo's .env. Nothing new to
mint, nothing to copy by hand.
"""
import base64
import hashlib
import hmac
import html
import os
import time
import urllib.parse

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from .settings import SESSION_SECRET

TASKS_HOST = os.environ.get("TASKS_HOST", "tasks.herkos.net").lower()
TASKS_DOMAINS = {d.strip().lower() for d in
                 os.environ.get("TASKS_DOMAINS", "s4biz.io").split(",") if d.strip()}
CLIENT_ID = "kaneo"
REDIRECT_URI = "https://%s/api/auth/oauth2/callback/custom" % TASKS_HOST
COOKIE = "tasks_gate"
GATE_MAX_AGE = 12 * 3600
CODE_MAX_AGE = 60
TOKEN_MAX_AGE = 300

try:
    from itsdangerous import URLSafeTimedSerializer
except Exception:                                    # pragma: no cover - a dependency of colt-web
    URLSafeTimedSerializer = None


def _ser(salt):
    return URLSafeTimedSerializer(SESSION_SECRET, salt="tasks-gate-" + salt)


def client_secret():
    """Kaneo's OIDC client secret, derived so it has no second home. tasks.py reads it with
    `docker exec colt-web python3 -c 'from app import taskgate; print(taskgate.client_secret())'`."""
    return hmac.new(SESSION_SECRET.encode(), b"tasks-kaneo-oidc-client", hashlib.sha256).hexdigest()


def allowed(email):
    """(@s4biz.io OR on the Kaneo roster) AND not disabled there AND on the shared allow-list.
    Re-evaluated on every request, never cached, so disabling a person in Admin -> Kaneo locks
    them out at their next request. The roster can only ADD someone outside the domain who
    colt_auth already admits; it can never admit an address the shared gate refuses."""
    e = (email or "").strip().lower()
    if "@" not in e:
        return False
    try:
        from . import taskboard
        state = taskboard.roster_state(e)
        if state == "disabled":
            return False
        if e.rsplit("@", 1)[1] not in TASKS_DOMAINS and state != "member":
            return False
        import colt_auth
        return bool(colt_auth.email_allowed(e))
    except Exception:
        return False                                 # a broken gate (or roster) refuses


def _host(request):
    h = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    return h.split(":", 1)[0].strip().lower()


def _on_tasks_host(request):
    return _host(request) == TASKS_HOST


def gate_email(request):
    tok = request.cookies.get(COOKIE)
    if not tok or URLSafeTimedSerializer is None:
        return None
    try:
        e = (_ser("cookie").loads(tok, max_age=GATE_MAX_AGE) or {}).get("email")
    except Exception:
        return None
    return e if allowed(e) else None


def _safe_next(nxt):
    """Only a path on this host. An absolute URL would make the login page an open redirect."""
    n = str(nxt or "/")
    if not n.startswith("/") or n.startswith("//") or "\\" in n:
        return "/"
    return n


_CSS = ("body{margin:0;min-height:100vh;display:grid;place-items:center;background:#F6F8FC;"
        "color:#0C1428;font-family:Manrope,'Segoe UI',system-ui,Arial,sans-serif}"
        "form{background:#FFFFFF;border:1px solid #E3E9F2;padding:32px 36px;border-radius:20px;width:340px;"
        "box-shadow:0 2px 4px rgba(12,20,40,.06),0 18px 44px rgba(79,70,229,.10)}"
        "h1{font-family:'Space Grotesk','Segoe UI',sans-serif;font-size:20px;margin:0 0 6px}"
        "p{color:#5C6B85;font-size:14px;margin:0 0 18px}"
        "label{display:block;font-size:12px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;"
        "margin:12px 0 4px;color:#5C6B85}"
        "input{width:100%;box-sizing:border-box;padding:12px 14px;border-radius:12px;border:1px solid "
        "#E3E9F2;background:#FFFFFF;color:#0C1428;font-size:16px}"
        "input:focus{outline:none;border-color:#4F46E5;box-shadow:0 0 0 3px rgba(79,70,229,.16)}"
        "button{margin-top:18px;width:100%;padding:12px 20px;border:0;border-radius:999px;"
        "background:#4F46E5;color:#fff;font-size:15px;font-weight:800;cursor:pointer;"
        "box-shadow:0 2px 6px rgba(79,70,229,.22)}button:hover{background:#4338CA}"
        ".err{color:#BE123C;background:#FEECF0;border:1px solid #F6C7D2;border-radius:10px;"
        "padding:10px 12px;font-size:14px;margin-top:10px}")


def _page(title, body, status=200):
    doc = ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
           "<meta name='viewport' content='width=device-width,initial-scale=1'>"
           "<meta name='robots' content='noindex,nofollow'><title>%s</title><style>%s</style>"
           "</head><body>%s</body></html>" % (html.escape(title), _CSS, body))
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-store"})


def _login_form(nxt, email="", err=""):
    return _page("Sign in - Herkos tasks", (
        "<form method='post' action='/api/gate/begin'>"
        "<h1>Herkos tasks</h1><p>Sign in with your @s4biz.io address. A code will be emailed to "
        "you.</p>"
        "<input type='hidden' name='next' value='%s'>"
        "<label for='e'>Email</label><input id='e' name='email' type='email' required "
        "autocomplete='username' value='%s'>"
        "<label for='p'>Access password</label><input id='p' name='password' type='password' "
        "required autocomplete='current-password'>"
        "<button type='submit'>Email me a code</button>%s</form>"
        % (html.escape(nxt, quote=True), html.escape(email, quote=True),
           ("<div class='err'>%s</div>" % html.escape(err)) if err else "")))


def _code_form(nxt, email, err=""):
    return _page("Enter your code - Herkos tasks", (
        "<form method='post' action='/api/gate/verify'>"
        "<h1>Check your email</h1><p>We sent a 6-digit code to %s.</p>"
        "<input type='hidden' name='next' value='%s'><input type='hidden' name='email' value='%s'>"
        "<label for='c'>Code</label><input id='c' name='code' inputmode='numeric' "
        "autocomplete='one-time-code' pattern='[0-9]{6}' maxlength='6' required autofocus>"
        "<button type='submit'>Continue</button>%s</form>"
        % (html.escape(email), html.escape(nxt, quote=True), html.escape(email, quote=True),
           ("<div class='err'>%s</div>" % html.escape(err)) if err else "")))


def _b64url(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def pkce_ok(verifier, challenge, method):
    if not challenge:
        return True                                  # PKCE not used; the client secret still is
    if (method or "plain").upper() == "S256":
        return hmac.compare_digest(_b64url(hashlib.sha256((verifier or "").encode()).digest()),
                                   challenge)
    return hmac.compare_digest(verifier or "", challenge)


def _client_ok(request, form_id, form_secret):
    cid, sec = form_id, form_secret
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("basic "):
        try:
            cid, sec = base64.b64decode(auth[6:]).decode().split(":", 1)
            cid, sec = urllib.parse.unquote(cid), urllib.parse.unquote(sec)
        except Exception:
            return False
    return cid == CLIENT_ID and hmac.compare_digest(sec or "", client_secret())


def build_router(auth, log=lambda **k: None, notify_login=None):
    """`auth` is herkos.net's colt_auth.Auth instance. Codes are keyed `tasks:<email>` so a tasks
    sign-in never clobbers a herkos.net sign-in the same person has in flight."""
    r = APIRouter()
    used_codes = {}

    def not_here():
        return Response(status_code=404)

    @r.get("/api/gate/check")
    def check(request: Request):
        """Caddy forward_auth. 200 = serve Kaneo; anything else is returned to the browser."""
        if not _on_tasks_host(request):
            return not_here()
        e = gate_email(request)
        if e:
            return Response(status_code=200, headers={"X-Tasks-User": e})
        uri = request.headers.get("x-forwarded-uri") or "/"
        if uri.startswith("/api/") and not uri.startswith("/api/auth/oauth2/callback"):
            return JSONResponse({"detail": "sign in at https://%s/" % TASKS_HOST}, status_code=401)
        return RedirectResponse("/api/gate/login?next=" + urllib.parse.quote(_safe_next(uri)),
                                status_code=302)

    @r.get("/api/gate/login")
    def login(request: Request, next: str = "/"):
        if not _on_tasks_host(request):
            return not_here()
        if gate_email(request):
            return RedirectResponse(_safe_next(next), status_code=302)
        return _login_form(_safe_next(next))

    @r.post("/api/gate/begin")
    def begin(request: Request, email: str = Form(""), password: str = Form(""),
              next: str = Form("/")):
        if not _on_tasks_host(request):
            return not_here()
        e, nxt = email.strip().lower(), _safe_next(next)
        if not allowed(e):
            log(evt="tasks_gate", result="denied", email=e[:60])
            return _login_form(nxt, e, "This board is for @s4biz.io accounts only.")
        state, message = auth.begin("tasks:" + e, e, password or "")
        log(evt="tasks_gate", result=state, email=e[:60])
        if state == "otp_sent":
            return _code_form(nxt, e)
        if state == "authed":                        # 2FA switched off on this deployment
            return _issue(e, nxt, request)
        return _login_form(nxt, e, message)

    @r.post("/api/gate/verify")
    def verify(request: Request, email: str = Form(""), code: str = Form(""),
               next: str = Form("/")):
        if not _on_tasks_host(request):
            return not_here()
        e, nxt = email.strip().lower(), _safe_next(next)
        ok, message = auth.verify("tasks:" + e, (code or "").strip())
        if not ok or not allowed(e):
            log(evt="tasks_gate", result="code_refused", email=e[:60])
            return _code_form(nxt, e, message or "That code was not accepted.")
        log(evt="tasks_gate", result="ok", email=e)
        if notify_login:
            try:
                notify_login(e, request)
            except Exception:
                pass
        return _issue(e, nxt, request)

    def _issue(email, nxt, request):
        resp = RedirectResponse(nxt, status_code=303)
        resp.set_cookie(COOKIE, _ser("cookie").dumps({"email": email}), max_age=GATE_MAX_AGE,
                        httponly=True, secure=True, samesite="lax", path="/")
        return resp

    @r.get("/api/gate/logout")
    def logout(request: Request):
        if not _on_tasks_host(request):
            return not_here()
        resp = RedirectResponse("/api/gate/login", status_code=303)
        resp.delete_cookie(COOKIE, path="/")
        return resp

    # ---- the OIDC provider Kaneo signs in through -------------------------------------------
    @r.get("/api/gate/oidc/authorize")
    def authorize(request: Request, client_id: str = "", redirect_uri: str = "",
                  response_type: str = "code", state: str = "", code_challenge: str = "",
                  code_challenge_method: str = ""):
        if not _on_tasks_host(request):
            return not_here()
        if client_id != CLIENT_ID or redirect_uri != REDIRECT_URI or response_type != "code":
            # Never redirect to an unregistered URI: that is how a code is stolen.
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        e = gate_email(request)
        if not e:
            here = str(request.url.path) + ("?" + request.url.query if request.url.query else "")
            return RedirectResponse("/api/gate/login?next=" + urllib.parse.quote(here),
                                    status_code=302)
        code = _ser("code").dumps({"email": e, "cc": code_challenge,
                                   "ccm": code_challenge_method, "ru": redirect_uri,
                                   "n": base64.urlsafe_b64encode(os.urandom(9)).decode()})
        q = {"code": code}
        if state:
            q["state"] = state
        return RedirectResponse(redirect_uri + "?" + urllib.parse.urlencode(q), status_code=302)

    @r.post("/api/gate/oidc/token")
    async def token(request: Request):
        form = await request.form()
        f = {k: str(v) for k, v in form.items()}
        if not _client_ok(request, f.get("client_id", ""), f.get("client_secret", "")):
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        if f.get("grant_type") != "authorization_code":
            return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)
        code = f.get("code", "")
        try:
            data = _ser("code").loads(code, max_age=CODE_MAX_AGE)
        except Exception:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        now = time.time()
        for k in [k for k, t in used_codes.items() if now - t > CODE_MAX_AGE]:
            used_codes.pop(k, None)
        if code in used_codes:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        if f.get("redirect_uri", data.get("ru")) != data.get("ru"):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        if not pkce_ok(f.get("code_verifier", ""), data.get("cc"), data.get("ccm")):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        if not allowed(data.get("email")):
            return JSONResponse({"error": "access_denied"}, status_code=403)
        used_codes[code] = now
        at = _ser("token").dumps({"email": data["email"]})
        return JSONResponse({"access_token": at, "token_type": "Bearer",
                             "expires_in": TOKEN_MAX_AGE, "scope": "profile email"},
                            headers={"Cache-Control": "no-store"})

    @r.get("/api/gate/oidc/userinfo")
    def userinfo(request: Request):
        a = request.headers.get("authorization", "")
        if not a.lower().startswith("bearer "):
            return JSONResponse({"error": "invalid_token"}, status_code=401)
        try:
            e = (_ser("token").loads(a[7:].strip(), max_age=TOKEN_MAX_AGE) or {}).get("email")
        except Exception:
            e = None
        if not allowed(e):
            return JSONResponse({"error": "invalid_token"}, status_code=401)
        local = e.split("@", 1)[0]
        name = " ".join(p.capitalize() for p in local.replace("_", ".").split(".") if p) or local
        return {"sub": e, "email": e, "email_verified": True, "name": name,
                "preferred_username": local}

    return r

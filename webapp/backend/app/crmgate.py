"""crmgate.py - herkos.net's sign-in in front of the CRM (warpdrive, crm.herkos.net).

WHAT THE OPERATOR ASKED FOR (18 Dec 2026): "login with same user and pass as herkos.net, only for
@s4biz emails, and the same SSO with the code sent to email, exactly like we did for tasks".

Same shape as taskgate.py (the Kaneo board), with one difference that is the whole reason this is
a separate module: warpdrive speaks STRICT OpenID Connect (src/features/auth/oidc.ts at the pinned
release). It discovers the provider from `<issuer>/.well-known/openid-configuration`, sends the
client secret as HTTP Basic, sends PKCE S256 and a nonce, and accepts the sign-in only from an
RS256-signed ID token whose issuer, audience and nonce match and whose `groups` claim contains one
of OIDC_ALLOWED_GROUPS (fail-closed). Kaneo was satisfied with a userinfo call; warpdrive is not.

  1. THE GATE. Caddy asks /api/crmgate/check before every request to crm.herkos.net. No gate
     cookie, no byte of the CRM. Exceptions, each one because a stranger legitimately needs it:
     /t/open/* and /t/click/* (warpdrive's email open pixel and click redirect - the RECIPIENT of a
     sales email is not one of us), and /api/health (the stack's own health probe).
  2. AN OIDC PROVIDER. Issuer https://crm.herkos.net/api/crmgate/oidc. The ID token is signed with
     an RSA key generated once and kept on colt-web's persistent /data volume (the same place and the
     same reasoning as the session key: a key that changes on every deploy signs everybody out).

WHO MAY ENTER: @s4biz.io addresses (CRM_DOMAINS) that colt_auth also admits. Checked at the gate on
every request and again when a code is exchanged, so disabling someone in herkos.net ends their CRM
access at their next click.
"""
import base64
import hashlib
import hmac
import html
import json
import os
import time
import urllib.parse

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from .settings import DATA_DIR, SESSION_SECRET
from .taskgate import _host, _page, _safe_next, pkce_ok

CRM_HOST = os.environ.get("CRM_HOST", "crm.herkos.net").lower()
CRM_DOMAINS = {d.strip().lower() for d in
               os.environ.get("CRM_DOMAINS", "s4biz.io").split(",") if d.strip()}
PREFIX = "/api/crmgate"
ISSUER = "https://%s%s/oidc" % (CRM_HOST, PREFIX)
CLIENT_ID = "warpdrive"
REDIRECT_URI = "https://%s/auth/callback/oidc" % CRM_HOST
SIGN_HOST = os.environ.get("SIGN_HOST", "sign.herkos.net").lower()
# Who may sign people in through this provider: client id -> (its one callback address, the label its secret is derived
# from). The second one is the document signing service on the test platform (deploy/sign, 28 Dec 2026).
CLIENTS = {
    CLIENT_ID: (REDIRECT_URI, b"crm-warpdrive-oidc-client"),
    "documenso": ("https://%s/api/auth/callback/oidc" % SIGN_HOST, b"sign-documenso-oidc-client"),
}
GROUP = "herkos-crm"                     # the CRM's OIDC_ALLOWED_GROUPS; the gate already decided
COOKIE = "crm_gate"
GATE_MAX_AGE = 12 * 3600
CODE_MAX_AGE = 60
TOKEN_MAX_AGE = 300
# Paths a person who is NOT signed in to herkos.net must still reach (see the docstring).
PUBLIC_PATHS = ("/t/open/", "/t/click/", "/api/health")

try:
    from itsdangerous import URLSafeTimedSerializer
except Exception:                                    # pragma: no cover - a dependency of colt-web
    URLSafeTimedSerializer = None


def _ser(salt):
    return URLSafeTimedSerializer(SESSION_SECRET, salt="crm-gate-" + salt)


def client_secret(client_id=CLIENT_ID):
    """A client's OIDC secret, derived so it has exactly one home (colt-web's key).
    crm.py and deploy/sign read it from the running container into the client's own .env."""
    return hmac.new(SESSION_SECRET.encode(), CLIENTS[client_id][1], hashlib.sha256).hexdigest()


def sign_backup_key():
    """What the signing service's backups are encrypted with. Derived here, so the key does not die with the server
    the backups are for."""
    return hmac.new(SESSION_SECRET.encode(), b"sign-backup", hashlib.sha256).hexdigest()


def allowed(email):
    e = (email or "").strip().lower()
    if "@" not in e or e.rsplit("@", 1)[1] not in CRM_DOMAINS:
        return False
    try:
        # Locked out in Admin -> CRM: refused at the next request (and the sync ends their
        # warpdrive sessions too). An unreadable roster raises, and the gate refuses.
        from . import crmboard
        if crmboard.is_disabled(e):
            return False
        import colt_auth
        return bool(colt_auth.email_allowed(e))
    except Exception:
        return False                                 # a broken gate refuses


def _on_crm_host(request):
    return _host(request) == CRM_HOST


def gate_email(request):
    tok = request.cookies.get(COOKIE)
    if not tok or URLSafeTimedSerializer is None:
        return None
    try:
        e = (_ser("cookie").loads(tok, max_age=GATE_MAX_AGE) or {}).get("email")
    except Exception:
        return None
    return e if allowed(e) else None


def is_public(uri):
    path = urllib.parse.urlsplit(uri or "/").path
    # "/t/open/" is a PREFIX (it ends in a slash); "/api/health" is one exact path, so that
    # "/api/healthz" or "/api/health-secrets" can never ride on the exemption.
    return any(path.startswith(p) if p.endswith("/") else path == p for p in PUBLIC_PATHS)


# ------------------------------------------------------------------------------------ signing key
_KEY = []


def _key_path():
    return os.path.join(str(DATA_DIR), ".crm_oidc_rsa.pem")


def signing_key():
    """The RSA private key that signs ID tokens: generated once, kept on /data, mode 0600."""
    if _KEY:
        return _KEY[0]
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    p = _key_path()
    if os.path.exists(p):
        with open(p, "rb") as fh:
            key = serialization.load_pem_private_key(fh.read(), password=None)
    else:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        os.makedirs(os.path.dirname(p), exist_ok=True)
        try:
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(pem)
        except FileExistsError:                      # another worker won the race: use its key
            with open(p, "rb") as fh:
                key = serialization.load_pem_private_key(fh.read(), password=None)
    _KEY.append(key)
    return key


def _b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _int_b64u(n):
    return _b64u(n.to_bytes((n.bit_length() + 7) // 8, "big"))


def jwk():
    pub = signing_key().public_key().public_numbers()
    kid = hashlib.sha256(_int_b64u(pub.n).encode()).hexdigest()[:16]
    return {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": kid,
            "n": _int_b64u(pub.n), "e": _int_b64u(pub.e)}


def sign_jwt(claims):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    header = {"alg": "RS256", "typ": "JWT", "kid": jwk()["kid"]}
    signing_input = (_b64u(json.dumps(header, separators=(",", ":")).encode()) + "." +
                     _b64u(json.dumps(claims, separators=(",", ":")).encode()))
    sig = signing_key().sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return signing_input + "." + _b64u(sig)


def _display_name(email):
    local = email.split("@", 1)[0]
    return " ".join(p.capitalize() for p in local.replace("_", ".").split(".") if p) or local


def id_token(email, nonce, now=None, aud=CLIENT_ID):
    now = int(now or time.time())
    return sign_jwt({"iss": ISSUER, "sub": email, "aud": aud, "iat": now, "auth_time": now,
                     "exp": now + TOKEN_MAX_AGE, "nonce": nonce or "", "email": email,
                     "email_verified": True, "name": _display_name(email),
                     "preferred_username": email.split("@", 1)[0], "groups": [GROUP]})


def discovery():
    return {
        "issuer": ISSUER,
        "authorization_endpoint": ISSUER + "/authorize",
        "token_endpoint": ISSUER + "/token",
        "userinfo_endpoint": ISSUER + "/userinfo",
        "jwks_uri": ISSUER + "/jwks",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["RS256"],
        "scopes_supported": ["openid", "email", "profile", "groups"],
        "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
        "code_challenge_methods_supported": ["S256"],
        "claims_supported": ["sub", "email", "email_verified", "name", "preferred_username",
                             "groups"],
    }


def _client(request, form_id, form_secret):
    """The id of the client that proved itself, or None."""
    cid, sec = form_id, form_secret
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("basic "):
        try:
            cid, sec = base64.b64decode(auth[6:]).decode().split(":", 1)
            cid, sec = urllib.parse.unquote_plus(cid), urllib.parse.unquote_plus(sec)
        except Exception:
            return None
    ok = cid in CLIENTS and hmac.compare_digest((sec or "").encode(), client_secret(cid).encode())
    return cid if ok else None


# ------------------------------------------------------------------------------------------ pages
def _service(nxt):
    """Whose door is this? The words only; who gets in is decided by CLIENTS and the code."""
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(nxt).query)
    return "Herkos Sign" if q.get("client_id") == ["documenso"] else "Herkos CRM"


def _login_form(nxt, email="", err=""):
    return _page("Sign in - " + _service(nxt), (
        "<form method='post' action='%s/begin'>"
        "<h1>%s</h1><p>Sign in with your @s4biz.io address. A code will be emailed to "
        "you.</p>"
        "<input type='hidden' name='next' value='%s'>"
        "<label for='e'>Email</label><input id='e' name='email' type='email' required "
        "autocomplete='username' value='%s'>"
        "<label for='p'>Access password</label><input id='p' name='password' type='password' "
        "required autocomplete='current-password'>"
        "<button type='submit'>Email me a code</button>%s</form>"
        % (PREFIX, _service(nxt), html.escape(nxt, quote=True), html.escape(email, quote=True),
           ("<div class='err'>%s</div>" % html.escape(err)) if err else "")))


def _code_form(nxt, email, err=""):
    return _page("Enter your code - " + _service(nxt), (
        "<form method='post' action='%s/verify'>"
        "<h1>Check your email</h1><p>We sent a 6-digit code to %s.</p>"
        "<input type='hidden' name='next' value='%s'><input type='hidden' name='email' value='%s'>"
        "<label for='c'>Code</label><input id='c' name='code' inputmode='numeric' "
        "autocomplete='one-time-code' pattern='[0-9]{6}' maxlength='6' required autofocus>"
        "<button type='submit'>Continue</button>%s</form>"
        % (PREFIX, html.escape(email), html.escape(nxt, quote=True), html.escape(email, quote=True),
           ("<div class='err'>%s</div>" % html.escape(err)) if err else "")))


def build_router(auth, log=lambda **k: None, notify_login=None):
    """`auth` is herkos.net's colt_auth.Auth. Codes are keyed `crm:<email>` so a CRM sign-in never
    clobbers a herkos.net or tasks sign-in the same person has in flight."""
    r = APIRouter()
    used_codes = {}

    def not_here():
        return Response(status_code=404)

    @r.get(PREFIX + "/check")
    def check(request: Request):
        """Caddy forward_auth. 200 = serve the CRM; anything else goes back to the browser."""
        if not _on_crm_host(request):
            return not_here()
        uri = request.headers.get("x-forwarded-uri") or "/"
        if is_public(uri):
            return Response(status_code=200)
        e = gate_email(request)
        if e:
            return Response(status_code=200, headers={"X-Crm-User": e})
        path = urllib.parse.urlsplit(uri).path
        if path.startswith(("/api/", "/_ws", "/trpc")):
            return JSONResponse({"detail": "sign in at https://%s/" % CRM_HOST}, status_code=401)
        return RedirectResponse(PREFIX + "/login?next=" + urllib.parse.quote(_safe_next(uri)),
                                status_code=302)

    @r.get(PREFIX + "/login")
    def login(request: Request, next: str = "/"):
        if not _on_crm_host(request):
            return not_here()
        if gate_email(request):
            return RedirectResponse(_safe_next(next), status_code=302)
        return _login_form(_safe_next(next))

    @r.post(PREFIX + "/begin")
    def begin(request: Request, email: str = Form(""), password: str = Form(""),
              next: str = Form("/")):
        if not _on_crm_host(request):
            return not_here()
        e, nxt = email.strip().lower(), _safe_next(next)
        if not allowed(e):
            log(evt="crm_gate", result="denied", email=e[:60])
            return _login_form(nxt, e, "The CRM is for @s4biz.io accounts only.")
        state, message = auth.begin("crm:" + e, e, password or "")
        log(evt="crm_gate", result=state, email=e[:60])
        if state == "otp_sent":
            return _code_form(nxt, e)
        if state == "authed":                        # 2FA switched off on this deployment
            return _issue(e, nxt)
        return _login_form(nxt, e, message)

    @r.post(PREFIX + "/verify")
    def verify(request: Request, email: str = Form(""), code: str = Form(""),
               next: str = Form("/")):
        if not _on_crm_host(request):
            return not_here()
        e, nxt = email.strip().lower(), _safe_next(next)
        ok, message = auth.verify("crm:" + e, (code or "").strip())
        if not ok or not allowed(e):
            log(evt="crm_gate", result="code_refused", email=e[:60])
            return _code_form(nxt, e, message or "That code was not accepted.")
        log(evt="crm_gate", result="ok", email=e)
        if notify_login:
            try:
                notify_login(e, request)
            except Exception:
                pass
        return _issue(e, nxt)

    def _issue(email, nxt):
        resp = RedirectResponse(nxt, status_code=303)
        resp.set_cookie(COOKIE, _ser("cookie").dumps({"email": email}), max_age=GATE_MAX_AGE,
                        httponly=True, secure=True, samesite="lax", path="/")
        return resp

    @r.get(PREFIX + "/logout")
    def logout(request: Request):
        if not _on_crm_host(request):
            return not_here()
        resp = RedirectResponse(PREFIX + "/login", status_code=303)
        resp.delete_cookie(COOKIE, path="/")
        return resp

    # ---- the OpenID Connect provider warpdrive and the signing service sign in through ------------------------------
    # Discovery and keys are public by nature, but only on the CRM host: anywhere else this app
    # serves nothing for these paths (and authz_audit's anonymous sweep sees a 404, not metadata).
    @r.get(PREFIX + "/oidc/.well-known/openid-configuration")
    def openid_configuration(request: Request):
        if not _on_crm_host(request):
            return not_here()
        return JSONResponse(discovery(), headers={"Cache-Control": "public, max-age=300"})

    @r.get(PREFIX + "/oidc/jwks")
    def jwks(request: Request):
        if not _on_crm_host(request):
            return not_here()
        return JSONResponse({"keys": [jwk()]}, headers={"Cache-Control": "public, max-age=300"})

    @r.get(PREFIX + "/oidc/authorize")
    def authorize(request: Request, client_id: str = "", redirect_uri: str = "",
                  response_type: str = "code", state: str = "", nonce: str = "",
                  code_challenge: str = "", code_challenge_method: str = ""):
        if not _on_crm_host(request):
            return not_here()
        if client_id not in CLIENTS or redirect_uri != CLIENTS[client_id][0] or response_type != "code":
            return JSONResponse({"error": "invalid_request"}, status_code=400)
        if not code_challenge or (code_challenge_method or "").upper() != "S256":
            return JSONResponse({"error": "invalid_request",
                                 "error_description": "PKCE S256 is required"}, status_code=400)
        e = gate_email(request)
        if not e:
            here = str(request.url.path) + ("?" + request.url.query if request.url.query else "")
            return RedirectResponse(PREFIX + "/login?next=" + urllib.parse.quote(here),
                                    status_code=302)
        code = _ser("code").dumps({"email": e, "cc": code_challenge, "ccm": "S256",
                                   "ru": redirect_uri, "nonce": nonce, "cid": client_id,
                                   "n": base64.urlsafe_b64encode(os.urandom(9)).decode()})
        q = {"code": code}
        if state:
            q["state"] = state
        return RedirectResponse(redirect_uri + "?" + urllib.parse.urlencode(q), status_code=302)

    @r.post(PREFIX + "/oidc/token")
    async def token(request: Request):
        form = await request.form()
        f = {k: str(v) for k, v in form.items()}
        cid = _client(request, f.get("client_id", ""), f.get("client_secret", ""))
        if not cid:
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
        # A code belongs to the client it was given to: one client's secret never opens another one's sign-in.
        if data.get("cid") != cid or f.get("redirect_uri") != data.get("ru"):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        if not pkce_ok(f.get("code_verifier", ""), data.get("cc"), data.get("ccm")) \
                or not f.get("code_verifier"):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        if not allowed(data.get("email")):
            return JSONResponse({"error": "access_denied"}, status_code=403)
        used_codes[code] = now
        e = data["email"]
        return JSONResponse({"access_token": _ser("token").dumps({"email": e}),
                             "token_type": "Bearer", "expires_in": TOKEN_MAX_AGE,
                             "id_token": id_token(e, data.get("nonce"), aud=cid),
                             "scope": "openid email profile groups"},
                            headers={"Cache-Control": "no-store"})

    @r.get(PREFIX + "/oidc/userinfo")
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
        return {"sub": e, "email": e, "email_verified": True, "name": _display_name(e),
                "preferred_username": e.split("@", 1)[0], "groups": [GROUP]}

    return r

"""crmgate: herkos.net's code sign-in in front of crm.herkos.net, and the STRICT OpenID Connect
provider warpdrive signs in through (18 Dec 2026).

Warpdrive (src/features/auth/oidc.ts at the pinned release) discovers the provider, sends the client
secret as HTTP Basic, sends PKCE S256 and a nonce, and accepts only an RS256 ID token whose issuer,
audience and nonce match and whose `groups` claim intersects OIDC_ALLOWED_GROUPS. Every one of those
is exercised here end to end, and the ID token's signature is verified against the published JWKS
the way warpdrive's jose library does it.
"""
import base64
import hashlib
import json
import os
import sys
import urllib.parse

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from fastapi import FastAPI             # noqa: E402

from app import crmgate as C            # noqa: E402
from test_taskgate import AsgiClient, FakeAuth   # noqa: E402

H = {"host": "crm.herkos.net"}
VERIFIER = "v" * 50


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(C, "allowed", lambda e: bool(e) and e.endswith("@s4biz.io"))
    monkeypatch.setattr(C, "_key_path", lambda: str(tmp_path / ".crm_oidc_rsa.pem"))
    C._KEY.clear()
    app = FastAPI()
    app.include_router(C.build_router(FakeAuth()))
    yield AsgiClient(app, host="crm.herkos.net")
    C._KEY.clear()


def _sign_in(c, email="anna.k@s4biz.io"):
    r = c.post("/api/crmgate/begin", data={"email": email, "password": "pw", "next": "/deals"},
               headers=H)
    assert "Check your email" in r.text
    r = c.post("/api/crmgate/verify", data={"email": email, "code": "123456", "next": "/deals"},
               headers=H)
    assert r.status_code == 303 and r.headers["location"] == "/deals"
    return r


def _authorize(c, nonce="n-123", **over):
    ch = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
    q = {"client_id": "warpdrive", "redirect_uri": C.REDIRECT_URI, "response_type": "code",
         "state": "st1", "nonce": nonce, "code_challenge": ch, "code_challenge_method": "S256",
         "scope": "openid email profile groups"}
    q.update(over)
    return c.get("/api/crmgate/oidc/authorize?" + urllib.parse.urlencode(q), headers=H)


def _code_of(r):
    return urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).query)["code"][0]


def _basic(cid, secret):
    # warpdrive's clientSecretBasicHeader: form-urlencode each part, then base64 "id:secret"
    raw = "%s:%s" % (urllib.parse.quote_plus(cid), urllib.parse.quote_plus(secret))
    return "Basic " + base64.b64encode(raw.encode()).decode()


def _token(c, code, verifier=VERIFIER, secret=None, redirect=None):
    return c.post("/api/crmgate/oidc/token",
                  data={"grant_type": "authorization_code", "code": code,
                        "redirect_uri": redirect or C.REDIRECT_URI, "code_verifier": verifier},
                  headers=dict(H, authorization=_basic("warpdrive", secret or C.client_secret())))


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _verify_rs256(jwt, jwks):
    """What jose.jwtVerify does with RS256: find the key by kid, check the PKCS#1 v1.5 signature."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    h, p, s = jwt.split(".")
    header = json.loads(_b64d(h))
    assert header["alg"] == "RS256"
    k = [k for k in jwks["keys"] if k["kid"] == header["kid"]][0]
    pub = rsa.RSAPublicNumbers(int.from_bytes(_b64d(k["e"]), "big"),
                               int.from_bytes(_b64d(k["n"]), "big")).public_key()
    pub.verify(_b64d(s), (h + "." + p).encode(), padding.PKCS1v15(), hashes.SHA256())
    return json.loads(_b64d(p))


# ---- the gate ------------------------------------------------------------------------------------
def test_an_anonymous_page_goes_to_the_sign_in_page_and_an_api_call_gets_401(client):
    r = client.get("/api/crmgate/check", headers=dict(H, **{"x-forwarded-uri": "/deals/7"}))
    assert r.status_code == 302 and r.headers["location"].startswith("/api/crmgate/login?next=")
    r = client.get("/api/crmgate/check", headers=dict(H, **{"x-forwarded-uri": "/api/trpc/x"}))
    assert r.status_code == 401


def test_email_recipients_reach_the_tracking_pixel_and_click_redirect(client):
    """The person who OPENS a sales email is not one of us; gating /t/* would break the pixel and
    send every click in every sales email to a login page."""
    for uri in ("/t/open/abc123", "/t/click/abc123?u=x", "/api/health"):
        r = client.get("/api/crmgate/check", headers=dict(H, **{"x-forwarded-uri": uri}))
        assert r.status_code == 200, uri
    for uri in ("/t", "/tracking", "/api/healthz", "/t/opened"):
        r = client.get("/api/crmgate/check", headers=dict(H, **{"x-forwarded-uri": uri}))
        assert r.status_code != 200, "%s slipped past the gate" % uri


def test_the_code_opens_the_gate_and_the_cookie_is_host_only(client):
    sc = _sign_in(client).headers["set-cookie"]
    assert sc.startswith("crm_gate=") and "HttpOnly" in sc and "Secure" in sc and "Domain=" not in sc
    r = client.get("/api/crmgate/check", headers=dict(H, **{"x-forwarded-uri": "/"}))
    assert r.status_code == 200 and r.headers["x-crm-user"] == "anna.k@s4biz.io"


def test_only_s4biz_addresses_get_a_code(client):
    r = client.post("/api/crmgate/begin", data={"email": "eve@gmail.com", "password": "pw"},
                    headers=H)
    assert "@s4biz.io accounts only" in r.text and "Check your email" not in r.text


def test_every_browser_route_is_404_on_another_host(client):
    other = {"host": "tasks.herkos.net"}
    for path in ("/api/crmgate/check", "/api/crmgate/login", "/api/crmgate/oidc/authorize",
                 "/api/crmgate/oidc/.well-known/openid-configuration", "/api/crmgate/oidc/jwks"):
        assert client.get(path, headers=other).status_code == 404, path


def test_the_real_allow_rule_is_domain_and_shared_gate(monkeypatch):
    import types
    monkeypatch.setitem(sys.modules, "colt_auth", types.SimpleNamespace(
        email_allowed=lambda e: e != "gone@s4biz.io"))
    assert C.allowed("anna@s4biz.io")
    assert not C.allowed("gone@s4biz.io"), "a person herkos.net refuses got into the CRM"
    assert not C.allowed("ud@objectale.ch"), "a partner got into the internal CRM"


# ---- the OpenID Connect provider ----------------------------------------------------------------
def test_discovery_names_the_issuer_and_every_endpoint_warpdrive_reads(client):
    d = client.get("/api/crmgate/oidc/.well-known/openid-configuration", headers=H).json()
    assert d["issuer"] == C.ISSUER == "https://crm.herkos.net/api/crmgate/oidc"
    for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        assert d[k].startswith(C.ISSUER + "/"), k
    assert "RS256" in d["id_token_signing_alg_values_supported"]


def test_one_code_is_the_whole_sign_in_and_the_id_token_verifies(client):
    _sign_in(client)
    r = _authorize(client)
    assert r.status_code == 302 and r.headers["location"].startswith(C.REDIRECT_URI + "?")
    assert "state=st1" in r.headers["location"]
    t = _token(client, _code_of(r))
    assert t.status_code == 200, t.text
    body = t.json()
    assert body["token_type"] == "Bearer" and body["access_token"] and body["id_token"]
    jwks = client.get("/api/crmgate/oidc/jwks", headers=H).json()
    claims = _verify_rs256(body["id_token"], jwks)
    assert claims["iss"] == C.ISSUER and claims["aud"] == "warpdrive"
    assert claims["nonce"] == "n-123" and claims["email_verified"] is True
    assert claims["email"] == claims["sub"] == "anna.k@s4biz.io"
    assert C.GROUP in claims["groups"], "warpdrive rejects a token without an allowed group"
    assert claims["exp"] > claims["iat"]


def test_a_tampered_id_token_does_not_verify(client):
    _sign_in(client)
    body = _token(client, _code_of(_authorize(client))).json()
    h, p, s = body["id_token"].split(".")
    forged = json.loads(_b64d(p))
    forged["email"] = "boss@s4biz.io"
    p2 = base64.urlsafe_b64encode(json.dumps(forged).encode()).decode().rstrip("=")
    jwks = client.get("/api/crmgate/oidc/jwks", headers=H).json()
    with pytest.raises(Exception):
        _verify_rs256(h + "." + p2 + "." + s, jwks)


def test_the_key_survives_a_restart(client, tmp_path):
    k1 = client.get("/api/crmgate/oidc/jwks", headers=H).json()["keys"][0]
    C._KEY.clear()                                       # "the next container"
    k2 = client.get("/api/crmgate/oidc/jwks", headers=H).json()["keys"][0]
    assert k1 == k2, "a new signing key per restart breaks every sign-in in flight"
    if os.name == "posix":
        assert os.stat(tmp_path / ".crm_oidc_rsa.pem").st_mode & 0o777 == 0o600


def test_authorize_refuses_without_pkce_or_with_a_foreign_redirect(client):
    _sign_in(client)
    assert _authorize(client, code_challenge="").status_code == 400
    assert _authorize(client, code_challenge_method="plain").status_code == 400
    r = _authorize(client, redirect_uri="https://evil.example/cb")
    assert r.status_code == 400 and "evil" not in r.headers.get("location", "")


def test_authorize_without_the_gate_cookie_goes_to_the_sign_in_page(client):
    r = _authorize(client)
    assert r.status_code == 302 and r.headers["location"].startswith("/api/crmgate/login?next=")


def test_the_token_needs_the_secret_the_verifier_the_redirect_and_a_fresh_code(client):
    _sign_in(client)
    code = _code_of(_authorize(client))
    assert _token(client, code, secret="0" * 64).status_code == 401
    assert _token(client, code, verifier="w" * 50).status_code == 400
    assert _token(client, code, verifier="").status_code == 400
    assert _token(client, code, redirect="https://crm.herkos.net/other").status_code == 400
    assert _token(client, code).status_code == 200
    assert _token(client, code).status_code == 400, "a code must work once"


def test_main_mounts_the_gate_before_the_spa_catch_all():
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), "rb").read().decode()
    assert src.index("app.include_router(_crmgate.build_router(") < \
        src.index('@app.get("/{full_path:path}")')


# ---- the second client: document signing on the test platform (28 Dec 2026)

def _code_for_sign(c, email="anna.k@s4biz.io"):
    _sign_in(c, email)
    r = _authorize(c, client_id="documenso", redirect_uri=C.CLIENTS["documenso"][0])
    assert r.status_code == 302 and r.headers["location"].startswith("https://sign.herkos.net/api/auth/callback/oidc?")
    return urllib.parse.parse_qs(urllib.parse.urlsplit(r.headers["location"]).query)["code"][0]


def _swap(c, code, client, secret_of, uri_of):
    return c.post("/api/crmgate/oidc/token", headers=H, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": C.CLIENTS[uri_of][0], "code_verifier": VERIFIER,
        "client_id": client, "client_secret": C.client_secret(secret_of)})


def test_the_signing_service_gets_a_token_made_for_it(client):
    r = _swap(client, _code_for_sign(client), "documenso", "documenso", "documenso")
    assert r.status_code == 200
    body = r.json()["id_token"].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert claims["aud"] == "documenso" and claims["email"] == "anna.k@s4biz.io"


def test_one_client_never_uses_what_belongs_to_the_other(client):
    assert C.client_secret("documenso") != C.client_secret() != C.sign_backup_key()
    assert _swap(client, _code_for_sign(client), "documenso", "warpdrive", "documenso").status_code == 401
    assert _swap(client, _code_for_sign(client), "warpdrive", "warpdrive", "documenso").status_code == 400
    assert _authorize(client, client_id="documenso").status_code == 400, "the CRM's callback address with the other client"
    assert _authorize(client, client_id="nobody").status_code == 400


def test_the_sign_in_page_names_the_service_it_opens():
    """30 Dec 2026: sign.herkos.net asked people to sign in to "Herkos CRM"."""
    from app import crmgate as g
    sign = g._login_form("/api/crmgate/oidc/authorize?client_id=documenso&state=x").body.decode()
    crm = g._login_form("/").body.decode()
    assert "<h1>Herkos Sign</h1>" in sign and "Herkos CRM" not in sign and "<h1>Herkos CRM</h1>" in crm
    assert "Herkos Sign" in g._code_form("/x?client_id=documenso", "a@s4biz.io").body.decode()

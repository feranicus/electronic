"""A deploy must not sign anybody out (18 Dec 2026).

Two causes, both fixed and both pinned here:
  1. The cookie-signing key came from an env var no deploy path writes, so the container signed
     with a literal default that is also in this PUBLIC repo. The key now lives on the persistent
     /data volume, generated once; an explicit SESSION_SECRET still wins.
  2. The cabinet treated ANY failed /api/me (a 502 while the new container starts) as "signed out"
     and sent the person to /login with a perfectly valid cookie.
"""
import importlib
import os
import re
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)


def _settings(monkeypatch, data, secret=None):
    monkeypatch.setenv("DATA_DIR", str(data))
    if secret is None:
        monkeypatch.delenv("SESSION_SECRET", raising=False)
    else:
        monkeypatch.setenv("SESSION_SECRET", secret)
    import app.settings as S
    return importlib.reload(S)


@pytest.fixture(autouse=True)
def _restore(monkeypatch):
    yield
    monkeypatch.undo()
    # Put BOTH modules back on the real key: main.py imported make_session/read_session by name,
    # so a reloaded auth with a temp key would make every later test's cookie unreadable.
    import app.settings as S
    import app.auth as A
    importlib.reload(S)
    importlib.reload(A)


def test_the_key_survives_a_restart_and_is_never_the_public_default(tmp_path, monkeypatch):
    first = _settings(monkeypatch, tmp_path)
    k1, src1 = first.SESSION_SECRET, first.SESSION_SECRET_SOURCE
    assert src1 == "generated" and k1 != first._INSECURE_DEFAULT and len(k1) >= 64
    second = _settings(monkeypatch, tmp_path)                       # "the next container"
    assert second.SESSION_SECRET == k1 and second.SESSION_SECRET_SOURCE == "file", (
        "a restart produced a new key: every user would be signed out by every ship")
    mode = os.stat(tmp_path / ".session_secret").st_mode & 0o777
    if os.name == "posix":
        assert mode == 0o600, oct(mode)


def test_an_explicit_secret_wins_but_the_public_default_does_not(tmp_path, monkeypatch):
    assert _settings(monkeypatch, tmp_path, "explicit-secret-value").SESSION_SECRET == "explicit-secret-value"
    s = _settings(monkeypatch, tmp_path, "dev-insecure-change-me")
    assert s.SESSION_SECRET != "dev-insecure-change-me", "the key published in this repo still signs"


def test_a_cookie_signed_before_a_restart_still_reads_after_it(tmp_path, monkeypatch):
    _settings(monkeypatch, tmp_path)
    import app.auth as A
    A = importlib.reload(A)
    tok = A.make_session("anna@s4biz.io")
    _settings(monkeypatch, tmp_path)
    A = importlib.reload(A)
    assert A.read_session(tok) == "anna@s4biz.io"


def test_renewal_keeps_the_original_sign_in_time_and_stops_at_the_cap(tmp_path, monkeypatch):
    _settings(monkeypatch, tmp_path)
    import app.auth as A
    A = importlib.reload(A)
    t0 = int(time.time()) - 3600
    tok = A.make_session("anna@s4biz.io", since=t0)
    assert A.session_since(tok) == t0
    assert A.session_since(A.make_session("anna@s4biz.io", since=A.session_since(tok))) == t0

    import types
    from app import main as M
    monkeypatch.setattr(M, "session_since", lambda tok: int(time.time()) - M.SESSION_ABSOLUTE_MAX - 5)
    resp = types.SimpleNamespace(set_cookie=lambda **kw: (_ for _ in ()).throw(AssertionError(kw)))
    req = types.SimpleNamespace(cookies={M.SESSION_COOKIE: "x"})
    assert M._renew_session(req, resp, "anna@s4biz.io") is False, "renewal outlived the hard cap"


def test_api_me_renews_the_cookie():
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), "rb").read().decode()
    body = src[src.index('@app.get("/api/me")'):]
    body = body[:body.index("\n@app.", 10)]
    assert "_renew_session(request, response, email)" in body


def _code(path):
    s = open(path, "rb").read().decode("utf-8")
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return re.sub(r"(^|\s)//[^\n]*", r"\1", s)


def test_the_cabinet_signs_out_only_on_a_401():
    c = _code(os.path.join(ROOT, "webapp", "frontend", "src", "pages", "Cabinet.jsx"))
    assert ".catch(() => { nav(\"/login\"); })" not in c, "any error sends the user to /login again"
    i = c.index("const refresh = useCallback")
    seg = c[i:i + 900]
    assert "status === 401" in seg and "setTimeout" in seg, "non-401 failures are not retried"


def test_the_login_page_returns_a_signed_in_person_to_the_cabinet():
    c = _code(os.path.join(ROOT, "webapp", "frontend", "src", "pages", "Login.jsx"))
    assert re.search(r"getMe\(\)\s*\.then\([^)]*\)\s*=>\s*\{\s*if \(d && d\.email\) nav\(\"/app\"", c)

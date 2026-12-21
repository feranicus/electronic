"""Per-user credentials + the Administration page.

This is authentication code, so the tests assert PROPERTIES rather than the presence of strings:
what a wrong password does, what a disabled account does, what a broken store does, and who is
allowed to call the administrative routes. A test that greps for a variable name would pass against
a version of this feature that lets everybody in.

No httpx, no starlette.testclient (see the note in test_security_headers.py): the ASGI app is
called directly with the standard library so this runs on the operator's Windows Python too.
"""
import ast
import importlib
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


# RELOADING A MODULE OUTLIVES monkeypatch. These fixtures re-import colt_auth and user_store with
# a test environment; monkeypatch then restores the ENV VARIABLES but the modules keep the values
# they read at import time. That polluted test_auth.py: it set its own COLT_BOT_PASSWORD, got the
# one from this file, and two of its cases failed with "denied" - while passing in isolation, which
# is the signature of cross-test pollution. Reload once more on teardown so the next file imports a
# module built from ITS environment.
def _restore_modules():
    import colt_auth
    import user_store
    importlib.reload(user_store)
    importlib.reload(colt_auth)


@pytest.fixture()
def us(tmp_path, monkeypatch):
    """A user_store pointed at a scratch database, never the real one."""
    monkeypatch.setenv("USER_DB", str(tmp_path / "users.sqlite"))
    import user_store
    importlib.reload(user_store)
    yield user_store
    monkeypatch.undo()
    _restore_modules()


# ---------------------------------------------------------------------------------------------
# 1. THE CREDENTIAL STORE
# ---------------------------------------------------------------------------------------------

def test_the_plaintext_password_is_never_stored(us):
    us.set_password("a@s4biz.io", "correct horse battery!xxxxxxxxx")
    raw = open(us.db_path(), "rb").read()
    assert b"correct horse battery!xxxxxxxxx" not in raw, "the password is recoverable from the database file"
    # ...and no listing or lookup can hand it back either.
    assert "password" not in (us.get("a@s4biz.io") or {})
    assert all("password" not in r and "pw_hash" not in r for r in us.list_all())


def test_right_and_wrong_passwords(us):
    us.set_password("a@s4biz.io", "correct horse battery!xxxxxxxxx", must_change=False)
    assert us.check_password("a@s4biz.io", "correct horse battery!xxxxxxxxx") == (True, False)
    assert us.check_password("a@s4biz.io", "Correct horse battery") == (False, False)
    assert us.check_password("a@s4biz.io", "") == (False, False)
    assert us.check_password("nobody@s4biz.io", "correct horse battery!xxxxxxxxx") == (False, False)


def test_must_change_survives_until_the_user_changes_it(us):
    us.set_password("a@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx", must_change=True)
    assert us.check_password("a@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx") == (True, True)
    us.set_password("a@s4biz.io", "chosen-by-the-user!xxxxxxxxxxxx", must_change=False)
    assert us.check_password("a@s4biz.io", "chosen-by-the-user!xxxxxxxxxxxx") == (True, False)
    assert us.check_password("a@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx")[0] is False, "the old one still works"


def test_a_disabled_account_cannot_log_in_and_does_not_fall_back(us):
    us.set_password("a@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx", must_change=False)
    us.set_disabled("a@s4biz.io", True)
    assert us.check_password("a@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx") == (False, False)
    # has_account must stay TRUE while disabled. If it went False, colt_auth would decide there is
    # no assigned password and admit the user on the SHARED one, which would make "disable" a
    # button that does nothing.
    assert us.has_account("a@s4biz.io") is True


def test_password_length_is_enforced(us):
    with pytest.raises(ValueError):
        us.set_password("a@s4biz.io", "short")


def test_generated_passwords_avoid_characters_that_get_misread(us):
    for _ in range(20):
        p = us.generate_password()
        assert len(p) >= us.MIN_PASSWORD_LEN
        assert not (set(p) & set("0O1lI")), "%r contains a character that is misread when relayed" % p


def test_delete_removes_the_credential(us):
    us.set_password("a@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx")
    assert us.delete("a@s4biz.io") is True
    assert us.has_account("a@s4biz.io") is False
    assert us.delete("a@s4biz.io") is False


# ---------------------------------------------------------------------------------------------
# 2. THE GATE — which password wins, and what happens when the store breaks
# ---------------------------------------------------------------------------------------------

@pytest.fixture()
def ca(tmp_path, monkeypatch):
    monkeypatch.setenv("USER_DB", str(tmp_path / "users.sqlite"))
    monkeypatch.setenv("COLT_BOT_PASSWORD", "the-old-shared-secret")
    import user_store
    importlib.reload(user_store)
    import colt_auth
    importlib.reload(colt_auth)
    yield colt_auth
    monkeypatch.undo()
    _restore_modules()


def test_no_assigned_password_means_the_shared_one_still_works(ca):
    """The operator chose backward compatibility: nobody is locked out the moment this deploys."""
    assert ca.password_ok("someone@s4biz.io", "the-old-shared-secret") == (True, False)
    assert ca.password_ok("someone@s4biz.io", "wrong")[0] is False


def test_an_assigned_password_wins_and_the_shared_one_stops_working_for_them(ca):
    """This is what makes the Administration page mean anything: resetting or revoking one person
    cannot be sidestepped by falling back to the secret everybody knows."""
    import user_store
    user_store.set_password("named@s4biz.io", "their-own-password!xxxxxxxxxxxx", must_change=False)
    assert ca.password_ok("named@s4biz.io", "their-own-password!xxxxxxxxxxxx") == (True, False)
    assert ca.password_ok("named@s4biz.io", "the-old-shared-secret")[0] is False


def test_must_change_is_reported_through_the_gate(ca):
    import user_store
    user_store.set_password("named@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx", must_change=True)
    assert ca.password_ok("named@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx") == (True, True)


def test_a_broken_store_refuses_rather_than_promoting_everyone_to_the_shared_password(ca,
                                                                                      monkeypatch):
    """A database problem must not become an authentication bypass."""
    import user_store

    def boom(_e):
        raise RuntimeError("disk gone")

    monkeypatch.setattr(user_store, "has_account", boom)
    assert ca.password_ok("named@s4biz.io", "the-old-shared-secret") == (False, False)


def test_only_the_committed_administrator_is_an_administrator(ca):
    assert ca.is_admin("feranicus@s4biz.io") is True
    assert ca.is_admin("FERANICUS@S4BIZ.IO") is True, "the address is case-folded"
    for other in ("someone.else@s4biz.io", "ud@objectale.ch", "a.b@colt.net", "", None):
        assert ca.is_admin(other) is False, "%r must not be an administrator" % (other,)


def test_an_extra_administrator_can_be_added_without_a_code_change(tmp_path, monkeypatch):
    monkeypatch.setenv("USER_DB", str(tmp_path / "u.sqlite"))
    monkeypatch.setenv("EXTRA_ADMIN_EMAILS", "second@s4biz.io")
    import colt_auth
    importlib.reload(colt_auth)
    try:
        assert colt_auth.is_admin("second@s4biz.io") is True
        assert colt_auth.is_admin("feranicus@s4biz.io") is True, "the committed one still applies"
    finally:
        monkeypatch.undo()
        _restore_modules()          # same reason as the fixtures: a reload outlives monkeypatch


def test_creating_an_account_is_itself_the_authorisation(ca):
    """DELIBERATE REVERSAL, and the old reasoning is kept because deleting it would lose why.

    This test used to assert the opposite — that a credential alone must not make an address
    reachable, because "per-user passwords are a second factor of authorisation, not a replacement
    for the first". That sounded right and was wrong in practice: it meant the Administration page
    could not add anybody who was not ALREADY in a committed Python set, so the operator's first
    real use of it returned "not on the access list — add it to colt_auth.PARTNER_EMAILS first".
    A page whose whole purpose is to grant access cannot require a code change and a deploy to
    grant access. An administrator creating a named account is a stronger and better-audited
    authorisation act than the domain rule sitting next to it.
    """
    import user_store
    assert ca.email_allowed("stranger@example.com") is False, "not authorised before"
    user_store.set_password("stranger@example.com", "a-perfectly-good-password!xxxxx", must_change=False)
    assert ca.email_allowed("stranger@example.com") is True, (
        "an account an administrator created cannot log in; the Administration page would then be "
        "unable to do the only thing it exists for")
    assert ca.password_ok("stranger@example.com", "a-perfectly-good-password!xxxxx")[0] is True


def test_disabling_removes_the_authorisation_not_just_the_password(ca):
    """Otherwise 'disable' would take the password away and leave the identity authorised, and the
    account could come back on the shared password the moment it was deleted."""
    import user_store
    user_store.set_password("stranger@example.com", "a-perfectly-good-password!xxxxx", must_change=False)
    user_store.set_disabled("stranger@example.com", True)
    assert ca.email_allowed("stranger@example.com") is False
    assert ca.password_ok("stranger@example.com", "a-perfectly-good-password!xxxxx")[0] is False
    assert ca.password_ok("stranger@example.com", "the-old-shared-secret")[0] is False


def test_deleting_the_account_withdraws_access_again(ca):
    import user_store
    user_store.set_password("stranger@example.com", "a-perfectly-good-password!xxxxx", must_change=False)
    assert ca.email_allowed("stranger@example.com") is True
    user_store.delete("stranger@example.com")
    assert ca.email_allowed("stranger@example.com") is False, (
        "removing the credential left the address authorised")


def test_an_address_with_no_account_and_no_list_entry_is_still_refused(ca):
    """The new source ADDS; it must not weaken the committed rules."""
    for e in ("attacker@gmail.com", "someone@lancon.de", "r.helle@lancon.de.evil.com", "", "x"):
        assert ca.email_allowed(e) is False, "%r became reachable" % (e,)
    assert ca.email_allowed("anyone@s4biz.io") is True, "the trusted domain still applies"


def test_an_unreadable_store_cannot_grant_access(ca, monkeypatch):
    """Fails CLOSED: a database problem must never become an authorisation source of its own."""
    import user_store

    def boom(_e):
        raise RuntimeError("disk gone")

    monkeypatch.setattr(user_store, "get", boom)
    assert ca.email_allowed("stranger@example.com") is False
    assert ca.email_allowed("anyone@s4biz.io") is True, (
        "a broken store must not take away access that the committed lists grant")


def test_the_admin_create_route_does_not_pre_check_the_allow_list():
    """The pre-check is what produced 'not on the access list' on the operator's first use. It is
    gone deliberately; if it returns, this page stops being able to add anyone new."""
    src = _no_comments(_src("webapp/backend/app/main.py"))
    i = src.find("def admin_create_user(")
    assert i > 0
    body = src[i:src.find("\n@app.", i)]
    assert "email_allowed" not in body, (
        "admin_create_user checks the allow-list again before creating an account; creating the "
        "account is what puts the address ON the list")


# ---------------------------------------------------------------------------------------------
# 3. THE ROUTES — authorisation is server-side, not a hidden menu item
# ---------------------------------------------------------------------------------------------

def _src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def _no_comments(s):
    return "\n".join(ln for ln in s.split("\n") if not ln.lstrip().startswith("#"))


# THE DOCTRINE, AND ITS ONE CORRECTION (class 17: when the rule changes, rewrite the test and
# KEEP THE OLD REASONING, because deleting it loses why).
#
# ORIGINAL RULE, and it still holds for every route it was written for: an /api/admin/* route is
# gated by _require_admin, which checks the committed colt_auth.ADMIN_EMAILS list. Hiding the nav
# item is presentation; anyone can issue the request the menu would have issued.
#
# THE CORRECTION (22 Nov 2026, with the role picker). The point of the rule is "no administrative
# route is reachable without a server-side authorisation decision", and _require_admin was simply
# the only decision that existed. The role endpoint makes a DIFFERENT and strictly narrower one:
# roles.may_grant() refuses every role at or above the actor's own and refuses outright for any
# role holding no invite permission, and roles.may_touch() confines a company administrator to
# their own tenant. A platform administrator passes both, so nothing was opened; what changed is
# that the route can be reached by a company administrator later without that being a code change
# to this rule. Writing _require_admin there as well would make may_grant decoration.
#
# The exception is NAMED, one route at a time, and it must demonstrate its alternative. "This route
# has its own policy" accepted as a free-text claim is how a weak check gets waved through.
_POLICY_GATED = {
    'post("/api/admin/users/{email}/role")': ("_roles.may_grant(", "_roles.may_touch("),
}


def test_every_admin_route_is_gated_server_side():
    """Grep the CODE, not the comments: the prose in this file legitimately discusses the rule."""
    src = _no_comments(_src("webapp/backend/app/main.py"))
    blocks = src.split("@app.")
    admin = [b for b in blocks if '"/api/admin' in b.split("\n")[0]]
    assert len(admin) >= 4, "expected the admin routes; found %d" % len(admin)
    seen = set()
    for b in admin:
        route = b.split("\n")[0]
        alt = _POLICY_GATED.get(route)
        if alt is None:
            assert "_require_admin(request)" in b, "%s is not gated by _require_admin" % route
            continue
        seen.add(route)
        # An authenticated caller at minimum, THEN the policy. Either half alone is a hole:
        # without _require_ready an anonymous caller reaches the policy with no role at all.
        assert "_require_ready(request)" in b, "%s does not authenticate the caller" % route
        # FOLLOW THE CALL (class 4). The policy lives in `_grant_role`, shared with the create-user
        # form so two screens cannot answer the same authorisation question differently. Reading
        # only the route body would report the gate missing from a route that has it.
        i = src.index("def _grant_role(")
        helper = src[i:src.index("\nclass ", i)]
        reachable = b + "\n" + (helper if "_grant_role(" in b else "")
        for frag in alt:
            assert frag in reachable, "%s claims a policy gate but never reaches %s" % (route, frag)
    missing = set(_POLICY_GATED) - seen
    assert not missing, (
        "a named exception no longer matches any route, so it is now a blanket hole: %s"
        % sorted(missing))


def test_the_forced_change_blocks_the_functional_endpoints():
    """_require_ready is the enforcement. Without it on these routes, a user who owes a password
    change could still run assessments with curl and a session cookie."""
    src = _no_comments(_src("webapp/backend/app/main.py"))
    for route in ('"/api/assess"', '"/api/compliance"', '"/api/history"', '"/api/assist"'):
        i = src.find(route)
        assert i > 0, "route %s not found" % route
        body = src[i:i + 1200]
        assert "_require_ready(request)" in body, "%s does not require a settled password" % route


def test_change_password_stays_reachable_while_a_change_is_owed():
    """Otherwise the forced state is a locked door with no handle."""
    src = _no_comments(_src("webapp/backend/app/main.py"))
    i = src.find('"/api/auth/change-password"')
    assert i > 0
    body = src[i:i + 1500]
    assert "_require_email(request)" in body
    assert "_require_ready(request)" not in body, (
        "change-password must NOT require a settled password; that is the state it exists to leave")


def test_must_change_is_read_from_the_store_not_from_the_session_cookie():
    """A flag baked into the cookie at login would survive the change itself."""
    src = _no_comments(_src("webapp/backend/app/main.py"))
    i = src.find("def _must_change(")
    assert i > 0
    body = src[i:i + 700]
    assert "user_store.get(" in body
    assert "read_session" not in body


def _request(path, method="GET", email=None, body=None):
    """Call the ASGI app directly, optionally carrying a real signed session cookie.

    THIS IS THE CHECK THAT MATTERS. The static greps below assert that the gate is WRITTEN; only a
    real request proves it is REACHED. A negative test showed the difference: renaming
    _require_admin's definition left every call site's text intact, so the grep still passed while
    the app would have raised NameError. Behaviour, not text.
    """
    import asyncio
    import json as _json
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import main
    from app.auth import make_session

    raw = _json.dumps(body or {}).encode()
    headers = [(b"host", b"testserver"), (b"content-type", b"application/json")]
    if email:
        headers.append((b"cookie", ("colt_session=" + make_session(email)).encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
             "root_path": "", "headers": headers,
             "client": ("127.0.0.1", 1), "server": ("testserver", 80)}
    got = {"status": 0, "body": b""}

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(msg):
        if msg.get("type") == "http.response.start":
            got["status"] = msg["status"]
        elif msg.get("type") == "http.response.body":
            got["body"] += msg.get("body") or b""

    asyncio.run(main.app(scope, receive, send))
    try:
        got["json"] = _json.loads(got["body"] or b"{}")
    except Exception:
        got["json"] = {}
    return got


def test_a_non_admin_session_is_refused_by_every_admin_route():
    for path, method in (("/api/admin/users", "GET"),
                         ("/api/admin/users", "POST"),
                         ("/api/admin/users/x@y.com/disable", "POST"),
                         ("/api/admin/users/x@y.com", "DELETE")):
        r = _request(path, method, email="someone.else@s4biz.io",
                     body={"email": "new@s4biz.io"})
        assert r["status"] == 403, "%s %s allowed a non-administrator (%d)" % (
            method, path, r["status"])


def test_an_anonymous_caller_is_refused_by_every_admin_route():
    for path, method in (("/api/admin/users", "GET"), ("/api/admin/users", "POST")):
        r = _request(path, method, email=None, body={"email": "new@s4biz.io"})
        assert r["status"] in (401, 403), "%s %s leaked to an anonymous caller" % (method, path)


def test_the_administrator_can_actually_use_the_page(tmp_path, monkeypatch):
    """The mirror image: a gate that refuses everybody is not a gate either."""
    monkeypatch.setenv("USER_DB", str(tmp_path / "u.sqlite"))
    import user_store
    importlib.reload(user_store)
    r = _request("/api/admin/users", "GET", email="feranicus@s4biz.io")
    assert r["status"] == 200, "the administrator cannot open the page (%d)" % r["status"]
    assert "users" in r["json"]


def test_the_administrator_is_not_exempt_from_the_forced_change(tmp_path, monkeypatch):
    """Found by a negative test: _require_admin built on _require_email instead of _require_ready
    would have let an administrator who owes a password change carry on administering. The rule has
    to apply to the person who wrote it, or it is advice."""
    monkeypatch.setenv("USER_DB", str(tmp_path / "u.sqlite"))
    import user_store
    importlib.reload(user_store)
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import main
    monkeypatch.setattr(main, "user_store", user_store, raising=False)
    user_store.set_password("feranicus@s4biz.io", "issued-to-the-admin!xxxxxxxxxxx", must_change=True)
    r = _request("/api/admin/users", "GET", email="feranicus@s4biz.io")
    assert r["status"] == 403 and r["json"].get("detail") == "password_change_required", (
        "an administrator owing a password change still reached the admin page (%d %r)"
        % (r["status"], r["json"]))


def test_a_functional_endpoint_refuses_while_a_password_change_is_owed(tmp_path, monkeypatch):
    """The forced change is enforced by the SERVER, not by which screen the SPA renders."""
    monkeypatch.setenv("USER_DB", str(tmp_path / "u.sqlite"))
    import user_store
    importlib.reload(user_store)
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import main
    importlib.reload(main) if False else None      # module already imported; store is what changes
    _orig_us = main.user_store
    main.user_store = user_store                   # point main at the scratch store
    monkeypatch.setattr(main, "user_store", user_store, raising=False)
    del _orig_us                                    # monkeypatch owns the restore now
    user_store.set_password("owing@s4biz.io", "issued-by-the-admin!xxxxxxxxxxx", must_change=True)
    r = _request("/api/history", "GET", email="owing@s4biz.io")
    assert r["status"] == 403 and r["json"].get("detail") == "password_change_required", (
        "a user who owes a password change reached /api/history (%d %r)" % (r["status"], r["json"]))
    # ...and the change-password route itself must still be reachable, or it is a locked door.
    r2 = _request("/api/auth/change-password", "POST", email="owing@s4biz.io",
                  body={"new_password": "a-password-they-chose!xxxxxxxxx"})
    assert r2["status"] == 200, "change-password is blocked by the state it exists to leave (%d)" % r2["status"]
    assert user_store.check_password("owing@s4biz.io", "a-password-they-chose!xxxxxxxxx") == (True, False)


def test_api_me_reports_admin_and_must_change():
    import asyncio
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import main

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
             "scheme": "http", "path": "/api/me", "raw_path": b"/api/me", "query_string": b"",
             "root_path": "", "headers": [(b"host", b"testserver")],
             "client": ("127.0.0.1", 1), "server": ("testserver", 80)}
    got = {}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        if msg.get("type") == "http.response.start":
            got["status"] = msg["status"]

    asyncio.run(main.app(scope, receive, send))
    assert got["status"] == 401, "anonymous /api/me must stay 401 — the deploy verifiers assert it"


# ---------------------------------------------------------------------------------------------
# 4. WIRING — a shared module reaches three images, not one
# ---------------------------------------------------------------------------------------------

def test_user_store_ships_in_every_image_that_ships_colt_auth():
    """colt_auth and user_store are one gate. An image with only half of it would silently fall
    back to the shared password for users who have their own."""
    for df in ("webapp/Dockerfile", "assess-bot/Dockerfile", "cassandra-bot/Dockerfile"):
        s = _src(df)
        if "colt_auth.py /opt/colt_auth.py" not in s:
            continue
        assert "user_store.py /opt/user_store.py" in s, (
            "%s copies colt_auth.py but not user_store.py" % df)


def test_the_build_context_is_not_filtered_out():
    """.dockerignore starts with `*`, so a file that is not whitelisted never reaches the build and
    the COPY above fails at image-build time."""
    s = _src(".dockerignore")
    assert "!user_store.py" in s, "user_store.py is excluded from the docker build context"


def test_every_root_file_a_dockerfile_copies_is_actually_packed_to_the_droplet():
    """THE FOURTH WIRING POINT, and the one that failed the staging build.

    deploy_web_direct.INCLUDE decides what is packed into the tarball sent to the droplet. It is a
    SEPARATE list from .dockerignore, and adding user_store.py to the Dockerfiles and to
    .dockerignore was not enough: the build died with
        COPY user_store.py /opt/user_store.py -> "/user_store.py": not found
    because the file was never shipped. Derived from the Dockerfiles rather than listed, so the
    next root-level module cannot repeat it.
    """
    import re as _re
    sys.path.insert(0, ROOT)
    import deploy_web_direct

    wanted = set()
    for df in ("webapp/Dockerfile", "assess-bot/Dockerfile", "cassandra-bot/Dockerfile"):
        for src_path in _re.findall(r"^COPY\s+(?:--from=\S+\s+)?(\S+)\s+\S+\s*$",
                                    _src(df), _re.M):
            # Root-level FILES only. Directories and paths inside them are covered by the
            # directory entries already in INCLUDE.
            if "/" not in src_path and os.path.isfile(os.path.join(ROOT, src_path)):
                wanted.add(src_path)
    assert wanted, "no root-level COPY sources found; the regex stopped matching the Dockerfiles"
    missing = sorted(f for f in wanted if f not in deploy_web_direct.INCLUDE)
    assert not missing, (
        "these files are COPYd by a Dockerfile but are NOT in deploy_web_direct.INCLUDE, so they "
        "never reach the droplet and the image build fails: %s" % missing)


def test_every_dockerfile_COPY_survives_BOTH_wiring_points():
    """THE SAME TRAP, ONE LEVEL UP: the test above covers root-level FILES only.

    `COPY perseus /opt/perseus/perseus` is a DIRECTORY, so it was invisible to that check and to the
    hardcoded `!user_store.py` assertion beside it. It was added to deploy_web_direct.INCLUDE and
    the staging build still died:

        COPY perseus /opt/perseus/perseus -> "/perseus": not found

    because `.dockerignore` opens with `*` and is therefore an ALLOW-LIST. A path not named there is
    excluded from the build context. Grepping it for "perseus" returned nothing, and nothing was
    read as "not excluded" -- absence of evidence, in the most literal form available.

    So: derive EVERY COPY source from the Dockerfiles and check it against BOTH wiring points, for
    files and directories alike. Defect class 35 names `.dockerignore` explicitly; this is the check
    that makes the rule enforceable instead of remembered.
    """
    import re as _re
    sys.path.insert(0, ROOT)
    import deploy_web_direct

    ignore = _src(".dockerignore")
    assert _re.search(r"^\*\s*$", ignore, _re.M), (
        "this test assumes .dockerignore is an ALLOW-LIST (a bare `*` then `!path` lines). It is "
        "not any more, so the context reasoning below is wrong - rewrite it, do not delete it.")
    allowed = {l[1:].strip() for l in ignore.splitlines() if l.startswith("!")}

    import deploy as _deploy
    # EACH IMAGE IS PACKED FROM ITS OWN LIST. colt-web ships deploy_web_direct.INCLUDE; the bots
    # ship deploy.BOTS_INCLUDE, and deploy.py says in its own comment that the two are deliberately
    # NOT the same set. Checking every Dockerfile against the web list would fail on `assess-bot`
    # and teach the next reader to widen the wrong list.
    PACKED_BY = (
        ("webapp/Dockerfile", deploy_web_direct.INCLUDE),
        ("assess-bot/Dockerfile", _deploy.BOTS_INCLUDE),
        ("cassandra-bot/Dockerfile", _deploy.BOTS_INCLUDE),
    )

    def packed(s, lst):
        parts = s.split("/")
        return any("/".join(parts[:i]) in lst for i in range(1, len(parts) + 1))

    seen, out, unpacked = 0, [], []
    for df, lst in PACKED_BY:
        for s in _re.findall(r"^COPY\s+(?:--from=\S+\s+)?(\S+)\s+\S+\s*$", _src(df), _re.M):
            top = s.split("/")[0]
            # Skip stage-internal sources (`--from=fe /fe/dist`) and anything whose root is not a
            # real path in this repo: those are not read from the build context.
            if not top or top.startswith("-") or not os.path.exists(os.path.join(ROOT, top)):
                continue
            seen += 1
            if top not in allowed:
                out.append("%s: %s" % (df, s))
            if not packed(s, lst):
                unpacked.append("%s: %s" % (df, s))
    assert seen, "no COPY sources resolved; the regex stopped matching the Dockerfiles"

    assert not out, (
        ".dockerignore starts with `*`, so it is an allow-list: these COPY sources are NOT in the "
        "build context and the image build fails with \"not found\". Add `!<top-level>`: %s"
        % sorted(out))
    assert not unpacked, (
        "these COPY sources never reach the droplet - the pack list decides that, and it is a "
        "SEPARATE list from .dockerignore: %s" % sorted(unpacked))


# ---------------------------------------------------------------------------------------------
# 5. ROLES, THROUGH THE REAL REQUEST PATH. The greps above prove the policy is WRITTEN into the
#    route; only these prove it is REACHED, and that the one thing the operator actually asked for
#    works: assigning a role to the Colt addresses that cannot be removed and have no account here.
# ---------------------------------------------------------------------------------------------
def _role_env(tmp_path, monkeypatch):
    monkeypatch.setenv("USER_DB", str(tmp_path / "u.sqlite"))
    import user_store
    importlib.reload(user_store)
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import main
    monkeypatch.setattr(main, "user_store", user_store, raising=False)
    return user_store


def test_an_administrator_can_give_a_role_to_a_shared_password_user(tmp_path, monkeypatch):
    us = _role_env(tmp_path, monkeypatch)
    who = "armin.hall@colt.net"
    assert not us.has_account(who), "the fixture is not the case under test"

    r = _request("/api/admin/users/%s/role" % who, "POST", email="feranicus@s4biz.io",
                 body={"role": "sales_rep"})
    assert r["status"] == 200, "the administrator could not set a role (%d %r)" % (
        r["status"], r["json"])
    assert us.get_role(who) == "sales_rep"
    # ...and the person did not lose the password they sign in with.
    assert not us.has_account(who), "setting a role created a credential row"

    # The listing now reports it, which is what the picker renders.
    page = _request("/api/admin/users", "GET", email="feranicus@s4biz.io")
    row = [u for u in page["json"]["users"] if u["email"] == who]
    assert row and row[0]["role"] == "sales_rep", "the page does not show the role it just stored"
    assert page["json"]["grantable"], "an administrator is offered no roles to grant"


def test_a_role_nobody_defined_is_refused_through_the_route(tmp_path, monkeypatch):
    _role_env(tmp_path, monkeypatch)
    r = _request("/api/admin/users/x@colt.net/role", "POST", email="feranicus@s4biz.io",
                 body={"role": "wizard"})
    assert r["status"] in (400, 403), "an undefined role was accepted (%d)" % r["status"]


def test_the_administrator_cannot_demote_themselves_or_the_committed_floor(tmp_path, monkeypatch):
    _role_env(tmp_path, monkeypatch)
    r = _request("/api/admin/users/feranicus@s4biz.io/role", "POST", email="feranicus@s4biz.io",
                 body={"role": "user"})
    assert r["status"] == 400, "an administrator demoted themselves (%d)" % r["status"]


def test_an_ordinary_user_cannot_hand_out_a_role(tmp_path, monkeypatch):
    """DENY BY DEFAULT through the real path. This route is gated by the policy rather than by
    _require_admin, so this is the test that proves the policy is doing the refusing."""
    us = _role_env(tmp_path, monkeypatch)
    r = _request("/api/admin/users/victim@colt.net/role", "POST", email="someone.else@s4biz.io",
                 body={"role": "admin"})
    assert r["status"] == 403, "a plain user granted a role (%d %r)" % (r["status"], r["json"])
    assert us.get_role("victim@colt.net") == "", "the refused grant was written anyway"


def test_a_company_administrator_cannot_reach_outside_their_own_tenant(tmp_path, monkeypatch):
    """may_touch, through the request. Same actor, two targets, one difference: the domain."""
    us = _role_env(tmp_path, monkeypatch)
    actor = "boss@colt.net"
    assert us.set_role(actor, "company_admin") is True

    ok = _request("/api/admin/users/colleague@colt.net/role", "POST", email=actor,
                  body={"role": "sales_rep"})
    assert ok["status"] == 200, "a company administrator cannot administer their own people (%d)" % (
        ok["status"])

    out = _request("/api/admin/users/stranger@example.org/role", "POST", email=actor,
                   body={"role": "sales_rep"})
    assert out["status"] == 403, "a company administrator reached another tenant (%d)" % out["status"]
    assert us.get_role("stranger@example.org") == ""


def test_nobody_can_grant_a_role_at_or_above_their_own(tmp_path, monkeypatch):
    us = _role_env(tmp_path, monkeypatch)
    actor = "boss@colt.net"
    us.set_role(actor, "company_admin")
    for want in ("admin", "s4biz_power", "company_admin"):
        r = _request("/api/admin/users/colleague@colt.net/role", "POST", email=actor,
                     body={"role": want})
        assert r["status"] == 403, "a company administrator granted %s (%d)" % (want, r["status"])


# ---------------------------------------------------------------------------------------------
# 6. THE ROLE IS COMMITTED DELIBERATELY, AND THE SERVER SAYS WHAT HAPPENED.
#    Asked for after the first version shipped: the picker saved on every `change` event, so a
#    mis-click was a silent privilege change with nothing on screen to say so, a new account could
#    only be given a role by going back and finding its row, and nothing anywhere said what a role
#    actually allows.
# ---------------------------------------------------------------------------------------------
def test_a_new_account_gets_its_role_in_the_same_request(tmp_path, monkeypatch):
    us = _role_env(tmp_path, monkeypatch)
    r = _request("/api/admin/users", "POST", email="feranicus@s4biz.io",
                 body={"email": "new.person@colt.net", "role": "presales", "note": "partner"})
    assert r["status"] == 200, r["json"]
    assert us.get_role("new.person@colt.net") == "presales"
    # The response says what the role ENDED UP as, so the page can confirm it without guessing.
    assert r["json"].get("role") == "presales"
    assert not r["json"].get("role_error")


def test_a_refused_role_on_create_does_not_pretend_the_account_has_it(tmp_path, monkeypatch):
    """THE ACCOUNT STILL EXISTS - its password was issued and shown once, and pretending otherwise
    would send the administrator looking for a user that is really there. So the account is
    reported as created AND the role failure is named, rather than one of the two being silent."""
    us = _role_env(tmp_path, monkeypatch)
    r = _request("/api/admin/users", "POST", email="feranicus@s4biz.io",
                 body={"email": "someone@colt.net", "role": "wizard"})
    assert r["status"] == 200, r["json"]
    assert r["json"]["password"], "the account was not created"
    assert us.get_role("someone@colt.net") == "", "an undefined role was stored"
    assert r["json"].get("role_error"), "the refusal is silent - the page would show success"
    assert "role was NOT applied" in r["json"]["role_error"]


def test_create_and_the_row_picker_cannot_answer_the_same_question_differently(tmp_path,
                                                                               monkeypatch):
    """ONE HOME. Both paths must refuse an upward grant identically; if they drift, the weaker
    screen is the one an attacker uses."""
    us = _role_env(tmp_path, monkeypatch)
    actor = "boss@colt.net"
    us.set_role(actor, "company_admin")

    row = _request("/api/admin/users/victim@colt.net/role", "POST", email=actor,
                   body={"role": "admin"})
    create = _request("/api/admin/users", "POST", email=actor,
                      body={"email": "victim2@colt.net", "role": "admin"})
    assert row["status"] == 403, "the row picker allowed an upward grant"
    # The create path is gated by _require_admin first, so a company admin never reaches the
    # policy there at all - a STRICTER answer, never a looser one, which is the property that
    # matters. Assert that rather than an identical status code.
    assert create["status"] in (403,), create["json"]
    assert us.get_role("victim@colt.net") == "" and us.get_role("victim2@colt.net") == ""


def test_the_page_is_told_what_each_role_allows(tmp_path, monkeypatch):
    """A screen that shows role NAMES and no verbs asks the operator to trust a label. The
    catalogue and the verb descriptions come from roles.py, so the page cannot describe a
    permission the server does not enforce."""
    _role_env(tmp_path, monkeypatch)
    import roles
    page = _request("/api/admin/users", "GET", email="feranicus@s4biz.io")["json"]
    assert page.get("permissions"), "the verb catalogue is not served"
    assert set(page["permissions"]) == set(roles.PERMISSIONS), (
        "the page would describe a different permission set than the server enforces")
    by_key = {r["key"]: r for r in page["roles"]}
    assert set(by_key) == set(roles.ROLES)
    for key, r in by_key.items():
        assert set(r["perms"]) == set(roles.ROLES[key]["perms"]), (
            "%s is shown with the wrong verbs" % key)
        unknown = set(r["perms"]) - set(page["permissions"])
        assert not unknown, "%s shows verbs with no description: %s" % (key, sorted(unknown))


# ------------------------------------------------------------------ the policy (21 Dec 2026)
# Operator: "minimum 30 items including special characters". ONE HOME: user_store.password_problem.

def test_the_policy_is_thirty_characters_with_a_special_one(tmp_path, monkeypatch):
    monkeypatch.setenv("USER_DB", str(tmp_path / "u.sqlite"))
    monkeypatch.setenv("MIN_PASSWORD_LEN", "12")       # an old .env value must not weaken it
    import user_store as us
    importlib.reload(us)
    assert us.MIN_PASSWORD_LEN == 30
    assert "at least 30" in us.password_problem("A" * 28 + "!")
    assert "special" in us.password_problem("A" * 40)
    assert "special" in us.password_problem("A" * 35 + "     ")   # a space is not a special character
    assert us.password_problem("A" * 29 + "!") is None
    with pytest.raises(ValueError):
        us.set_password("a@s4biz.io", "A" * 40)
    us.set_password("a@s4biz.io", "A" * 29 + "#", must_change=False)
    assert us.check_password("a@s4biz.io", "A" * 29 + "#") == (True, False)


def test_a_generated_password_meets_the_policy_every_time(tmp_path, monkeypatch):
    monkeypatch.setenv("USER_DB", str(tmp_path / "u.sqlite"))
    import user_store as us
    importlib.reload(us)
    for _ in range(200):
        p = us.generate_password()
        assert us.password_problem(p) is None, p
        assert not set(p) & set("0O1lI"), "the read-aloud alphabet still holds"
    assert len({us.generate_password() for _ in range(50)}) == 50


def test_every_door_that_sets_a_password_asks_the_one_policy():
    """The admin reset, the self-service change and the store itself: none may keep its own rule."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    fn = {n.name: ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "password_problem" in fn["change_password"]
    assert "MIN_PASSWORD_LEN" not in fn["change_password"], "a second length rule in the route"
    store = open(os.path.join(ROOT, "user_store.py"), encoding="utf-8").read()
    sp = [ast.unparse(n) for n in ast.walk(ast.parse(store))
          if isinstance(n, ast.FunctionDef) and n.name == "set_password"][0]
    assert "password_problem(" in sp


def test_the_admin_page_offers_reset_on_every_row():
    jsx = open(os.path.join(ROOT, "webapp", "frontend", "src", "pages", "Admin.jsx"), encoding="utf-8").read()
    i = jsx.index('<td className="admin-actions">')
    cell = jsx[i:jsx.index("</td>", i)]
    assert "startReset(u)" in cell
    assert cell.index("startReset(u)") < cell.index("u.has_password && !u.is_admin"), (
        "the reset button must not sit behind the has_password / not-admin condition")
    for lang in ("en", "de", "it", "fr", "es", "pl"):
        loc = open(os.path.join(ROOT, "webapp", "frontend", "src", "locales", lang + ".js"), encoding="utf-8").read()
        assert '"admin.reset"' in loc and '"admin.resetFor"' in loc
        assert "{n}" in loc.split('"pw.hint"')[1].split("\n")[0], lang + ": pw.hint must not restate the number"


def test_reset_owes_a_change_for_others_but_not_for_the_admin_themself(tmp_path, monkeypatch):
    us = _role_env(tmp_path, monkeypatch)
    me = "feranicus@s4biz.io"
    pw = "my-own-chosen-password-2026-dec!"
    r = _request("/api/admin/users", "POST", email=me, body={"email": "dima@s4biz.io", "must_change": True})
    assert r["status"] == 200 and us.password_problem(r["json"]["password"]) is None
    assert us.check_password("dima@s4biz.io", r["json"]["password"]) == (True, True)
    r = _request("/api/admin/users", "POST", email=me, body={"email": "dima@s4biz.io", "password": "short!"})
    assert r["status"] == 400 and "at least 30" in r["json"]["detail"]
    r = _request("/api/admin/users", "POST", email=me, body={"email": me, "password": pw, "must_change": True})
    assert r["status"] == 200, r["json"]
    assert us.check_password(me, pw) == (True, False), "the admin would be forced to type a second one"

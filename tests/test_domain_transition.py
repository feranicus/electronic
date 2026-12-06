"""test_domain_transition.py — the probe followed the redirect off our own estate and said 10/10.

THE OPERATOR, 6 Dec 2026: *"I specifically asked you in some of my previous runs if everything is
ready for our transition from www.jobhuntwow.com to jobhw.org and I see now that nothing is working
and its useless. if I surf to www.jobhw.org it tries to redirect me to www.jobhuntwow.com that we
no longer own."*

He was told it was ready. Two independent faults said so.

FAULT 1 — THE DIRECTION. `jobhuntwow-app/backend/app/hosts.py` holds the canonical host and the
set of aliases that 301 to it. It read:

    CANONICAL      = "jobhuntwow.com"
    REDIRECT_HOSTS = {"jobhw.org", "www.jobhw.org", "www.jobhuntwow.com"}

which was exactly right while jobhuntwow.com was the address and jobhw.org was the short alias.
The transition reverses which name is the address. Nothing reversed these two lines, so every
visitor who typed the NEW domain was sent to the OLD one. `target()` is pure, fully tested, and
computed the wrong destination faithfully: the bug was not a typo, it was an orientation, and an
orientation reads as perfectly reasonable either way round.

Redirecting to a name the company no longer holds is worse than a dead link. Whoever registers it
next inherits our traffic, our referrers and whatever a user had in the URL, under their own
certificate.

FAULT 2 — THE CHECK THAT BLESSED IT. `recover.probe()` used `urllib.request.urlopen`, which
FOLLOWS REDIRECTS, and returned only the final status code. So:

    https://www.jobhw.org/  ->(301)  https://jobhuntwow.com/  ->  200

was reported as `HTTP 200`, counted toward `10/10 endpoints answering`, and printed on every
deploy. The probe discarded the one fact that mattered — the URL it ended on — so it could answer
"did something, somewhere, answer" but never "is this domain serving our site". Defect class 1
(the check could not see its subject) wearing class 26 (it named nothing).

AND THE OBVIOUS REPAIR WOULD NOT HAVE CAUGHT IT. Comparing the landing host against the owned set
derived from `estate.LIVE` passes, because jobhuntwow.com is still in LIVE — it still resolves
here and must, for as long as that is the only way to hand our own visitors over. A guard masked
by another guard measures the other guard (class 13). Hence `estate.DEPARTING`: a name being left
is a legitimate redirect SOURCE and never a legitimate redirect DESTINATION, and that test runs
BEFORE the owned-set test. The ordering is the check.
"""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JHW_HOSTS = os.path.join(ROOT, "jobhuntwow-app", "backend", "app", "hosts.py")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def est():
    return _load("estate_under_test", os.path.join(ROOT, "estate.py"))


@pytest.fixture(scope="module")
def jhw():
    # jobhuntwow-app/ is GITIGNORED in this repo, so it is absent on a CI runner and on a fresh
    # checkout. Asserting its paths there answers "the wiring is wrong" when the truth is "not in
    # this checkout" (class 1) - skip with a reason instead.
    if not os.path.isfile(JHW_HOSTS):
        pytest.skip("jobhuntwow-app/ is not in this checkout (gitignored); nothing to measure")
    return _load("jhw_hosts_under_test", JHW_HOSTS)


# ---------------------------------------------------------------- fault 1: the direction

def test_the_canonical_host_is_the_one_we_still_own(jhw):
    assert jhw.CANONICAL == "jobhw.org", (
        "the canonical host is %r - every visitor typing the live domain is 301'd there"
        % jhw.CANONICAL)


def test_the_departing_names_redirect_inward_not_outward(jhw):
    for h in ("jobhuntwow.com", "www.jobhuntwow.com", "www.jobhw.org"):
        got = jhw.target(h, "/dashboard", "a=1")
        assert got == "https://jobhw.org/dashboard?a=1", "%s -> %r" % (h, got)
    assert jhw.target("jobhw.org", "/") is None, "the canonical host must not redirect to itself"


def test_the_canonical_host_can_never_be_a_departing_name(jhw):
    ok, why = jhw.canonical_is_sane()
    assert ok, why
    # CLASS 12/3: prove the guard can fail, or it measures nothing.
    real = jhw.CANONICAL
    try:
        jhw.CANONICAL = "jobhuntwow.com"
        bad, why2 = jhw.canonical_is_sane()
        assert bad is False, "the guard accepts a departing domain as the canonical host"
        assert "leaving" in why2 and "jobhuntwow.com" in why2, why2
    finally:
        jhw.CANONICAL = real
    assert jhw.canonical_is_sane()[0], "the fixture did not restore the module"


def test_the_acme_challenge_is_never_redirected(jhw):
    """A bounced challenge is a certificate outage for the name being validated."""
    assert jhw.target("jobhuntwow.com", "/.well-known/acme-challenge/tok") is None


def test_an_unknown_host_is_served_not_bounced(jhw):
    """No open redirect: the destination is a constant, and only declared names move at all."""
    assert jhw.target("evil.example", "/") is None


# ---------------------------------------------------------------- fault 2: the probe

def test_a_probe_reports_where_it_landed(monkeypatch):
    """The two-value probe() is kept for its existing callers (class 36); probe_landing() is the
    one that answers the question, and it must come back with a third value."""
    rec = _load("recover_under_test", os.path.join(ROOT, "recover.py"))
    assert hasattr(rec, "probe_landing"), "the landing probe is gone"

    class _R(object):
        status = 200

        def geturl(self):
            return "https://jobhuntwow.com/"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(rec.urllib.request, "urlopen", lambda *a, **k: _R())
    st, note, landed = rec.probe_landing("https://www.jobhw.org/")
    assert (st, landed) == (200, "https://jobhuntwow.com/"), (st, note, landed)
    # And the compatibility shim still unpacks as two.
    assert rec.probe("https://www.jobhw.org/") == (200, "ok")


@pytest.mark.parametrize("start,landed,want_ok", [
    # THE BUG, verbatim. Must FAIL.
    ("https://www.jobhw.org/", "https://jobhuntwow.com/", False),
    # The fix.
    ("https://www.jobhw.org/", "https://jobhw.org/", True),
    # The transition working as intended: the old names hand visitors to the new one.
    ("https://jobhuntwow.com/", "https://jobhw.org/", True),
    ("https://www.jobhuntwow.com/", "https://jobhw.org/", True),
    # Nothing moved.
    ("https://cybergod.ai/", "https://cybergod.ai/", True),
    # A retired domain is not a destination either.
    ("https://jobhw.org/", "https://godeyes.ai/", False),
])
def test_landing_ok_decides_on_where_the_request_ended(est, start, landed, want_ok):
    ok, why = est.landing_ok(start, landed)
    assert ok is want_ok, "%s -> %s : %s" % (start, landed, why)
    if not ok:
        # CLASS 26: the failure must name both ends, or the next person hunts for the source.
        for part in (start.split("//")[1].rstrip("/"), landed.split("//")[1].rstrip("/")):
            assert part in why, why


def test_the_departing_test_runs_before_the_owned_set_test(est):
    """CLASS 13, and the whole reason DEPARTING exists. jobhuntwow.com is still in LIVE, so an
    owned-set test alone passes the exact redirect this file is about. Prove the ordering by
    asserting the departing name IS in the owned set and STILL fails as a destination."""
    assert "jobhuntwow.com" in est.owned_hosts(), (
        "jobhuntwow.com left LIVE - if its DNS is gone, move it to RETIRED and update this test")
    ok, why = est.landing_ok("https://jobhw.org/", "https://jobhuntwow.com/")
    assert ok is False and "LEAVING" in why, why


def test_the_outside_view_folds_an_off_estate_redirect_into_its_verdict():
    """BEHAVIOUR AND WIRING (class 9). A correct landing_ok that nothing calls would have let the
    deploy keep printing 10/10. Anchored on the CALL SITE in caddyguard, comments stripped."""
    src = open(os.path.join(ROOT, "caddyguard.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index("--- OUTSIDE VIEW ---")
    seg = code[i:i + 1400]
    assert "probe_landing(" in seg, "the outside view still uses the status-only probe"
    assert "landing_ok(" in seg, "the landing host is fetched but never judged"
    assert "and land_ok" in seg, "the landing verdict does not reach the healthy/unhealthy count"
    assert "off_estate.append" in seg, "an off-estate redirect is not collected as a warning"
    assert 'warn.append("DOMAIN: "' in code, (
        "an off-estate redirect is printed but not folded into the exit code - which is how the "
        "six-day www.jobhw.org outage stayed unread")


# ---------------------------------------------------------------- class 33: both repos agree

def test_both_repos_agree_on_which_names_are_departing(est, jhw):
    """The app decides the redirect; the estate decides the health verdict. If those two lists
    disagree, one of them is wrong and the other one is the reason nobody notices."""
    assert set(est.DEPARTING) == set(jhw.DEPARTING), (
        "estate.DEPARTING=%s but hosts.DEPARTING=%s"
        % (sorted(est.DEPARTING), sorted(jhw.DEPARTING)))


def test_the_departing_names_are_still_served_while_their_dns_points_here(est):
    """RECALL. Dropping them from LIVE the moment the canonical moves would stop probing them and
    silently end the hand-over - the same shape as www.jobhw.org being absent from the roster for
    six days while it served ERR_SSL_PROTOCOL_ERROR."""
    for h in est.DEPARTING:
        assert h in est.LIVE, "%s is departing but no longer probed at all" % h

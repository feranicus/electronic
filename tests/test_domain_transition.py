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


def test_every_alias_we_still_serve_redirects_inward(jhw):
    """REWRITTEN 6 Dec 2026, ORIGINAL REASONING KEPT.

    This asserted that jobhuntwow.com and www.jobhuntwow.com redirect to jobhw.org, which was the
    point of the hand-over: for as long as the old names still resolved here, bouncing them was
    the only way to carry our own visitors to the new address.

    MEASURED hours later, from the droplet's own probe and from outside: https://jobhuntwow.com/
    answers 114 bytes and 301s apex -> www. Our app serves 259898 and never redirected its own
    apex, so the name does not resolve here any more. The window had already closed, and the
    assertion was describing an intention rather than a reachable state. The names are now in
    estate.RETIRED, out of the proxy block and out of REDIRECT_HOSTS.
    """
    for h in sorted(jhw.REDIRECT_HOSTS):
        got = jhw.target(h, "/dashboard", "a=1")
        assert got == "https://jobhw.org/dashboard?a=1", "%s -> %r" % (h, got)
    assert jhw.target("jobhw.org", "/") is None, "the canonical host must not redirect to itself"
    for gone in ("jobhuntwow.com", "www.jobhuntwow.com"):
        assert gone not in jhw.REDIRECT_HOSTS, (
            "%s is a domain we no longer control; listing it in a redirect table is how it becomes "
            "a destination by accident" % gone)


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
    """CLASS 13, and the whole reason DEPARTING exists.

    REWRITTEN 6 Dec 2026. The original form asserted `"jobhuntwow.com" in est.owned_hosts()` and
    said so for a good reason: while the name sat in LIVE it WAS "ours", so an owned-set test
    alone would pass the exact redirect this file is about, and only the DEPARTING branch running
    first could fail it. That was the real masking (class 13) and it is why the ordering exists.

    The name has since moved to RETIRED, so it is no longer in the owned set and the RETIRED
    branch would also catch it. The ordering property is now proven on a SYNTHETIC departing name
    that IS in the owned set - a throwaway, where proving the negative is free - rather than on
    whichever real domain happens to be mid-transition today.
    """
    ok, why = est.landing_ok("https://jobhw.org/", "https://jobhuntwow.com/")
    assert ok is False, why

    # The ordering itself, on a name that is in BOTH sets. Without the DEPARTING branch running
    # first, owned_hosts() would pass this.
    #
    # REWRITTEN 13 Dec 2026, ORIGINAL REASONING KEPT (class 17). The synthetic name used to be
    # cybergod.ai, chosen because it was owned and NOT departing. On 13 Dec 2026 cybergod.ai
    # became genuinely DEPARTING (not renewed; canonical host herkos.net), so the throwaway moved
    # to herkos.net, which is now the name that is owned and not departing.
    real = dict(est.DEPARTING)
    try:
        est.DEPARTING["herkos.net"] = ("2099-01-01", "synthetic, for this test only")
        assert "herkos.net" in est.owned_hosts(), "sanity: the synthetic name is owned"
        ok2, why2 = est.landing_ok("https://jobhw.org/", "https://herkos.net/")
        assert ok2 is False and "LEAVING" in why2, (
            "a departing name that is ALSO in the owned set was passed - the owned-set test is "
            "running first, which is the masking this ordering exists to prevent: %s" % why2)
    finally:
        est.DEPARTING.clear()
        est.DEPARTING.update(real)
    assert est.landing_ok("https://jobhw.org/", "https://herkos.net/")[0], (
        "the fixture did not restore DEPARTING")


def test_cybergod_ai_hands_over_to_herkos_and_is_never_a_destination(est):
    """13 Dec 2026: cybergod.ai was not renewed. It is still SERVED (a 308 to herkos.net) for as
    long as it resolves here, so it sits in LIVE and in DEPARTING at once - exactly the masking
    case the ordering above exists for. The hand-over direction must pass; the reverse, and any
    sibling redirecting INTO the departing name, must fail and name both ends."""
    assert "cybergod.ai" in est.DEPARTING and "www.cybergod.ai" in est.DEPARTING
    assert "herkos.net" in est.LIVE and "www.herkos.net" in est.LIVE
    assert est.landing_ok("https://cybergod.ai/", "https://herkos.net/")[0]
    assert est.landing_ok("https://www.cybergod.ai/observe/", "https://herkos.net/observe/")[0]
    for start in ("https://herkos.net/", "https://www.herkos.net/", "https://jobhw.org/"):
        ok, why = est.landing_ok(start, "https://cybergod.ai/")
        assert ok is False and "LEAVING" in why and "cybergod.ai" in why, (start, why)
    # Every watched PATH is on the new host: a probe aimed at the departing name would go red
    # the morning the registrar parks it, for a reason no deploy can repair.
    for label, url, _codes in est.watch_list():
        if label.endswith(("/api/me", "/observe")):
            assert "//herkos.net/" in url, (label, url)


def test_the_committed_block_serves_herkos_and_no_longer_claims_cybergod():
    """REWRITTEN 17 Dec 2026 (was ..._and_only_redirects_cybergod), ORIGINAL REASONING KEPT.

    While cybergod.ai still resolved here (13-17 Dec) this asserted the proxy half of the
    hand-over: a block of its own for the departing names, `redir https://herkos.net{uri} 308`,
    and no reverse_proxy, so the old name handed visitors over instead of serving the app.

    PHASE B, measured at the registrar's own nameserver: both names now resolve to its parking
    front. A block for a name we no longer hold only makes Caddy fail ACME for it on every renewal,
    so the property is now that the committed fragment serves herkos.net and nothing for
    cybergod.ai at all (comments stripped, class 4)."""
    import estate as _est
    assert "cybergod.ai" in _est.RETIRED and "www.cybergod.ai" in _est.RETIRED
    assert "cybergod.ai" not in _est.LIVE and "www.cybergod.ai" not in _est.LIVE
    raw = open(os.path.join(ROOT, "deploy", "caddy", "cybergod.caddy"), encoding="utf-8").read()
    src = "\n".join(l.split("#", 1)[0] for l in raw.splitlines())
    assert "herkos.net, www.herkos.net {" in src
    assert "cybergod.ai" not in src, "the committed fragment still claims a retired name"


def test_the_outside_view_folds_an_off_estate_redirect_into_its_verdict():
    """BEHAVIOUR AND WIRING (class 9). A correct landing_ok that nothing calls would have let the
    deploy keep printing 10/10. Anchored on the CALL SITE in caddyguard, comments stripped."""
    src = open(os.path.join(ROOT, "caddyguard.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index("--- OUTSIDE VIEW ---")
    seg = code[i:i + 1400]
    assert "probe_landing(" in seg, "the outside view still uses the status-only probe"
    assert "landing_ok(" in seg, "the landing host is fetched but never judged"
    # CORRECTED 6 Dec 2026, ORIGINAL REASONING KEPT. This asserted `"and land_ok" in seg`, i.e.
    # that the landing verdict was folded into the healthy/unhealthy COUNT - the point being that
    # a correct landing_ok nobody consults would have let the deploy keep printing 10/10.
    #
    # Folding it into that particular number was wrong for two reasons, both found by running it:
    # the count then meant two things at once (class 8), reporting "7/10 endpoints answering" when
    # all ten answered; and it dragged the finding into THIS run's exit code even when only
    # another project could repair it, which stuck cybergod.ai's pipeline. The verdict must still
    # be CONSULTED and must still reach an exit code - just the right one.
    assert "off_estate.append" in seg, "an off-estate redirect is not collected at all"
    assert "repair_command(" in code, "the finding is no longer routed to whoever can fix it"
    assert 'warn.append("DOMAIN: "' in code, (
        "an off-estate redirect is printed but not folded into the exit code - which is how the "
        "six-day www.jobhw.org outage stayed unread")


# ---------------------------------------------------------------- class 33: both repos agree

def test_both_repos_agree_on_which_names_are_departing(est, jhw):
    """The app decides the redirect; the estate decides the health verdict. If those two lists
    disagree, one of them is wrong and the other one is the reason nobody notices."""
    # REWRITTEN 13 Dec 2026, ORIGINAL REASONING KEPT (class 17). This compared the WHOLE of
    # estate.DEPARTING with jhw's list, which was right while jobhuntwow was the only project
    # leaving a name. cybergod.ai -> herkos.net added departing names that belong to THIS repo and
    # are handed over by Caddy (deploy/caddy/cybergod.caddy), not by jhw's app, so the property is
    # per owner: the names estate says jobhuntwow is leaving are exactly the ones its app treats
    # as departing.
    mine = {h for h in est.DEPARTING if est.owner_of(h) == "jobhuntwow"}
    assert mine == set(jhw.DEPARTING), (
        "estate.DEPARTING (jobhuntwow's) = %s but hosts.DEPARTING = %s"
        % (sorted(mine), sorted(jhw.DEPARTING)))


def test_a_departing_name_is_either_probed_or_retired_never_merely_forgotten(est):
    """REWRITTEN 6 Dec 2026, ORIGINAL REASONING KEPT.

    The original asserted every DEPARTING name is still in LIVE, because dropping a name from the
    roster the moment the canonical moves stops probing it and silently ends the hand-over - the
    same shape as www.jobhw.org sitting outside the roster for six days while it served
    ERR_SSL_PROTOCOL_ERROR. That argument holds for a name whose DNS still points here.

    It does NOT hold once the name is gone: probing somebody else's server tells us nothing and
    its 200 would be counted as our own health. So the rule is weaker and still closes the hole -
    a departing name must be accounted for in exactly one of the two rosters, never dropped from
    both, which is the only state nobody would notice.
    """
    for h in est.DEPARTING:
        assert (h in est.LIVE) != (h in est.RETIRED), (
            "%s is departing but is %s - it must be either probed (LIVE) or recorded as gone "
            "(RETIRED), never both and never neither"
            % (h, "in both rosters" if h in est.LIVE else "in neither roster"))


def test_a_retired_name_is_not_served_by_the_proxy_block(jhw):
    """BEHAVIOUR AND WIRING. Retiring a name in estate.py is a declaration; the proxy block is
    what actually serves it. A name in RETIRED that is still a vhost means Caddy holds a
    certificate it cannot renew for a domain somebody else controls."""
    blk = os.path.join(ROOT, "jobhuntwow-app", "deploy", "caddy", "jobhuntwow.caddy")
    if not os.path.isfile(blk):
        pytest.skip("jobhuntwow-app/ is not in this checkout (gitignored)")
    served = []
    for raw in open(blk, encoding="utf-8").read().splitlines():
        ln = raw.strip()
        if ln and not ln.startswith("#") and ln.endswith("{") and "." in ln.split("{")[0]:
            served += [t.strip().lower() for t in ln[:-1].split(",") if "." in t]
    assert "jobhw.org" in served, "the canonical host is not served at all: %s" % served
    for gone in ("jobhuntwow.com", "www.jobhuntwow.com"):
        assert gone not in served, (
            "%s is retired but the proxy still serves it: %s" % (gone, served))


# ------------------------------------------------- who a finding BLOCKS is not who it concerns

def test_a_finding_about_another_project_names_that_project_and_its_command(est):
    """THE STUCK PIPELINE (6 Dec 2026, run 47673817854).

    The landing check fired correctly on jobhw.org and then failed cybergod.ai's `production
    (approval + teamlock)` job - on a CI runner whose own log says `jhw block: the authoritative
    file is NOT on this machine`, because jobhuntwow-app/ is gitignored and not checked out there.
    Nothing in a cybergod.ai release could repair it, so the pipeline would have stayed red until
    somebody shipped a different project, blocking every unrelated change in between.

    The finding keeps its volume. What changes is who it stops."""
    owner, cmd = est.repair_command("https://www.jobhw.org/")
    assert owner == "jobhuntwow" and owner != est.THIS_PROJECT, (owner, cmd)
    assert "jobhuntwow-app" in cmd and "ship.py" in cmd, cmd

    own, own_cmd = est.repair_command("https://cybergod.ai/api/me")
    assert own == est.THIS_PROJECT, own
    assert "ship.py" in own_cmd and "jobhuntwow-app" not in own_cmd, own_cmd


def test_owner_walks_up_from_a_subdomain(est):
    assert est.owner_of("www.cybergod.ai") == est.THIS_PROJECT
    assert est.owner_of("a.b.jobhw.org") == "jobhuntwow"
    assert est.owner_of("nothing.example") is None, "an unclaimed host must not be attributed"


def test_an_unowned_host_still_blocks(est):
    """FAIL CLOSED. A finding nobody owns cannot be delegated, so it must stop the run here
    rather than be printed as somebody else's problem and forgotten."""
    src = open(os.path.join(ROOT, "caddyguard.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    assert "if owner == _est.THIS_PROJECT or not owner:" in code, (
        "an unowned off-estate redirect is no longer treated as this project's problem")


def test_the_endpoint_count_measures_reachability_only(est):
    """ONE NUMBER, ONE MEANING (class 8). `ok = ... and land_ok` made '7/10 endpoints answering'
    claim three dead endpoints when all ten replied - the redirect was the fault, not the reach."""
    src = open(os.path.join(ROOT, "caddyguard.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index("--- OUTSIDE VIEW ---")
    seg = code[i:i + 1200]
    assert "ok = bool(st and st < 500)" in seg, seg[:400]
    assert "and land_ok" not in seg, "the landing verdict is folded back into the reach count"

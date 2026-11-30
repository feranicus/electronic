"""test_recon_denied.py — A REFUSAL IS NOT A MEASURED ZERO.

THE INCIDENT (commerzbank.de, 30 Nov 2026). Every one of the 36 Shodan queries and all 13 pinned
host lookups came back `Access denied (403 Forbidden)`. The key's plan is `oss` with 0 query
credits, so the Search API and the host endpoint both refuse. The run printed:

    [shodan] plan=oss  vuln:=False  tag:=False  credits=0
    [warn] query 'asn:AS16365,AS16107': Access denied (403 Forbidden)        x36
    [auto] host lookup 212.149.50.192: Access denied (403 Forbidden)          x13
    [auto] NO ATTRIBUTABLE ESTATE: every observed record belonged to a co-tenant or a provider.
           ... That is a finding, not a failure.
    ==== ASSESSMENT COMPLETE ====   3 decks

Three decks for a DAX bank, built on a data source that never answered once. The engine's FIRST
non-negotiable is "absence of evidence is never a finding", and its own plumbing broke it: every
`shodan.APIError` was swallowed into one warn line, so "Shodan holds nothing for this clause" and
"Shodan would not answer" arrived at the estate logic as the same empty result set.

The guard for the CLOCK already existed eleven hundred lines away - `not _trunc`, with the comment
"an empty host set says nothing about the estate, only about the clock". This is the identical
sentence about the ACCOUNT, and leaving it out is what produced a clean bill of health.

The earlier Commerzbank deck shows the customer-facing end of it, on the STRENGTHS slide:
"No unauthenticated high-severity service banners were returned in the partial scan, indicating a
baseline of edge hygiene." An absence scored as a strength, three slides after the deck said
absence is not evidence of absence.
"""
import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")


def _recon():
    if ENGINE not in sys.path:
        sys.path.insert(0, ENGINE)
    spec = importlib.util.spec_from_file_location("shodan_recon_t",
                                                  os.path.join(ENGINE, "shodan_recon.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# --------------------------------------------------------------------- the distinction itself

@pytest.mark.parametrize("msg", [
    "Access denied (403 Forbidden)",                 # the commerzbank line, verbatim
    "403 Forbidden",
    "Unauthorized",
    "Invalid API key",
    "This method requires membership",
    "Please upgrade your API plan",
    "Insufficient query credits",
])
def test_a_refusal_is_recognised_as_a_refusal(msg):
    assert _recon()._api_denied(Exception(msg)) is True, msg


@pytest.mark.parametrize("msg", [
    "No information available for that IP.",          # Shodan HAS answered: it has never scanned it
    "Search timed out",
    "502 Bad Gateway",
    "Invalid search query",
])
def test_an_answer_or_a_transient_error_is_not_a_refusal(msg):
    """These need the OPPOSITE handling: other clauses may still answer, so the sweep continues and
    a zero from them is a real measured zero. Treating them as refusals would refuse runs that are
    perfectly measurable."""
    assert _recon()._api_denied(Exception(msg)) is False, msg


def test_no_information_available_is_the_one_that_must_not_regress():
    """Named separately because it is the trap: it is the string Shodan returns for an address it
    has genuinely never scanned, which is EVIDENCE, and the engine already relies on that."""
    assert _recon()._api_denied(Exception("No information available for that IP.")) is False


# --------------------------------------------------------------------- the estate verdict

def _ident(**kw):
    d = {"pinned": ["212.149.50.192"], "domains": ["commerzbank.de"],
         "resolved": {"www.commerzbank.de": ["212.149.50.192"]}, "seed": "commerzbank.de"}
    d.update(kw)
    return d


def test_a_refused_run_must_not_claim_no_attributable_estate():
    """THE HEADLINE THE BANK GOT. The condition is read straight from the source: an empty host set
    plus a refusal must not set the flag. Asserted on the PROPERTY in the code, because the
    function around it needs a live Shodan client to call end to end."""
    src = open(os.path.join(ENGINE, "shodan_recon.py"), encoding="utf-8").read()
    body = "\n".join(l for l in src.split("\n") if not l.strip().startswith("#"))
    i = body.index('ident["no_attributable_estate"] = True')
    cond = body[body.rindex("if not hosts", 0, i):i]
    assert "not _denied_any" in cond, (
        "an empty host set still reads as 'no attributable estate' after Shodan refused every "
        "request - that is the commerzbank headline:\n" + cond)
    assert "not _trunc" in cond, "the clock guard was lost while adding the account guard"


def test_scanner_blind_is_gated_on_the_refusal_too():
    """`scanner_blind` means 'Shodan can see these hosts and holds nothing'. After a 403 storm,
    Shodan's coverage is the one thing we learned nothing about."""
    src = open(os.path.join(ENGINE, "shodan_recon.py"), encoding="utf-8").read()
    body = "\n".join(l for l in src.split("\n") if not l.strip().startswith("#"))
    i = body.index('"scanner_blind"')
    seg = body[i:i + 260]
    assert "not _denied_any" in seg and "not _trunc" in seg, seg


# --------------------------------------------------------------------- the fork

def test_a_total_blackout_refuses_the_run_rather_than_shipping_decks():
    """A refusal is a FORK, not a failure: ScopeRefused -> exit 4 -> an amber panel with the reason
    and the next step. The alternative is three confident decks about nothing."""
    src = open(os.path.join(ENGINE, "shodan_recon.py"), encoding="utf-8").read()
    body = "\n".join(l for l in src.split("\n") if not l.strip().startswith("#"))
    assert 'code="shodan_denied"' in body, "a total blackout does not refuse"
    i = body.index('code="shodan_denied"')
    guard = body[body.rindex("if _denied", 0, i):i]
    assert "not _ok_q" in guard and "not hosts" in guard, (
        "the refusal is not conditioned on NOTHING having answered, so a partially-measured run "
        "would be thrown away: %s" % guard)


def test_a_partially_answered_run_is_recorded_but_not_refused():
    """NARROW ON PURPOSE. Some answer, even zero records, is a measurement. Refusing those would
    make the guard the reason a usable assessment cannot ship - the mistake made with the chain
    head check a week ago."""
    src = open(os.path.join(ENGINE, "shodan_recon.py"), encoding="utf-8").read()
    body = "\n".join(l for l in src.split("\n") if not l.strip().startswith("#"))
    assert 'ident["recon_denied"] = {' in body, "refusals are not recorded at all"
    i = body.index('ident["recon_denied"] = {')
    rec = body[body.rindex("if _denied", 0, i):i]
    assert "not _ok_q" not in rec, (
        "recording the refusals is gated on nothing having answered, so a PARTIAL blackout - the "
        "more likely case - would be recorded nowhere")


def test_the_record_names_the_account_not_the_customer():
    """A diagnostic that does not name its subject sends the next investigation down the wrong road
    (class 26). '403' on its own sends somebody to the firewall; the plan and the credit state send
    them to the Shodan account, which is where the repair is."""
    import re
    src = open(os.path.join(ENGINE, "shodan_recon.py"), encoding="utf-8").read()
    i = src.index('ident["recon_denied"] = {')
    rec = src[i:i + 1400]
    # THE SENTENCE IS THE SUBJECT, NOT ITS LAYOUT. A python string literal wrapped across two
    # source lines ("... and not " "a finding about the customer.") contains the phrase at
    # runtime and not in the raw source, so the first version of this failed on correct code -
    # the same shape as asserting on a position instead of a property (class 4). Join the
    # adjacent literals and collapse whitespace, then look for what the operator will read.
    joined = re.sub(r'"\s*\n\s*"', "", rec)
    joined = re.sub(r"\s+", " ", joined)
    # ANCHOR ON THE KEY, NOT THE WORD (class 13). The first version asserted `'"plan"' in rec`,
    # which `_pl.get("plan")` two lines down satisfies all on its own - so renaming the recorded
    # field to "plan2" left the test green. The colon is what makes it the dict key.
    assert '"plan":' in rec, "the plan is not recorded, so the likely cause is not reported"
    # Same anchoring point: the bare word "answered" appears in the hint prose and in the comment
    # above it, so only the dict key proves the NUMBER is recorded.
    assert '"answered":' in rec, (
        "it does not record how many DID answer, which is the whole distinction between a "
        "partially-measured run and a blackout")
    for phrase in ("ACCOUNT state", "not a finding about the customer"):
        assert phrase in joined, "the hint does not say %r: " % phrase + joined[:300]


def test_the_sweep_stops_early_instead_of_burning_the_budget_on_a_shut_door():
    """36 refusals cost 45 seconds of a 300-second recon budget and taught nothing. It still
    REPORTS - this is an early stop, not a silent shortening."""
    src = open(os.path.join(ENGINE, "shodan_recon.py"), encoding="utf-8").read()
    body = "\n".join(l for l in src.split("\n") if not l.strip().startswith("#"))
    assert "_DENY_STREAK" in body, "nothing stops a sweep that is being refused every time"
    i = body.index("len(_denied) >= _DENY_STREAK")
    seg = body[i:i + 420]
    assert "not _ok_q" in seg, (
        "it would stop early even on a run where queries ARE answering - a few refusals in a "
        "working sweep is normal and must not abort it")
    assert "stopping the sweep" in seg, "it stops without saying so"


def test_host_lookup_refusals_are_counted_too():
    """The host endpoint is the LAST route to an answer about a pinned address. On the commerzbank
    run all 13 were refused and those names were then listed as 'resolves with no observable
    service' - the opposite of what Shodan would have said if asked."""
    src = open(os.path.join(ENGINE, "shodan_recon.py"), encoding="utf-8").read()
    i = src.index("host lookup %s: %s")
    seg = src[i:i + 700]
    assert "_api_denied(e)" in seg, "a refused host lookup is still read as 'never scanned'"
    assert "_denied.append" in seg, seg[:200]

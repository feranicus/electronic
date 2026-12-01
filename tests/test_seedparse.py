"""test_seedparse.py — ONE customer, SEVERAL anchors, and the ownership gates untouched.

THE RUN THAT ASKED FOR THIS (1 Dec 2026). The operator typed `AS37517, alou.cv` into the one box.
The web app passed the whole string as a single `--seed`, so the engine treated it as a COMPANY
NAME: all six ASN sources were asked for an org by that literal string and failed, no brand token
could be derived, and the run finished CRIT 0 / HIGH 0 / MED 0 / LOW 0.

The line that shows what it cost is further down the same log:

    [auto] attribution gate: dropped 8 record(s) on shared/provider infrastructure that name
           someone else (e.g. 102.219.87.2:443=alou.cv, 20.54.133.38:443=alou.cv)

Shodan HAD the customer's hosts. The gate dropped them, CORRECTLY, because nothing in the run said
alou.cv was the customer. The engine was right at every step. Only the input was wrong, and the
engine has accepted `--asn` / `--domain` as repeatable flags all along.

Two properties carry the whole feature and both are asserted here:

  1. A DOMAIN SEED BEATS AN ASN SEED. The seed titles the deck and is where the brand token comes
     from; an ASN number yields neither. Reverse this and the alou.cv run comes straight back.
  2. COMBINING IS AN OPERATOR ASSERTION AND IS SAID OUT LOUD. Nothing verifies that two ASNs and
     three domains are one customer. A quiet merge is how strangers reach a customer's deck, so
     the run log records what was combined, in the same family as `--pin` and
     `--allow-public-suffix`.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

import seedparse as sp  # noqa: E402


# --------------------------------------------------------------------- the failing run

def test_the_alou_cv_input_now_yields_a_domain_seed_and_an_asn_flag():
    """THE INCIDENT, VERBATIM. This exact string produced zero brand tokens and eight dropped
    records that named the customer."""
    p = sp.parse("AS37517, alou.cv")
    assert p["seed"] == "alou.cv", (
        "the seed is %r; with anything but the domain there is no brand token and the ownership "
        "gate drops the customer's own hosts again" % p["seed"])
    assert p["asns"] == ["AS37517"]
    assert sp.engine_args(p) == ["--asn", "AS37517"]


def test_a_domain_always_wins_the_seed_over_an_asn():
    """PROPERTY 1. Asserted on several orderings, because 'the first term' would pass the test
    above by accident and fail the moment somebody types the domain second."""
    for raw in ("AS37517, alou.cv", "alou.cv, AS37517", "AS1, AS2, alou.cv", "alou.cv AS37517"):
        assert sp.parse(raw)["seed"] == "alou.cv", raw


def test_several_asns_and_several_domains_become_one_scope():
    """The operator's actual ask: a few ASNs and a few domains that belong to one customer."""
    p = sp.parse("AS16107, AS16365, commerzbank.de, commerzbank.com")
    assert p["asns"] == ["AS16107", "AS16365"]
    assert p["domains"] == ["commerzbank.de", "commerzbank.com"]
    assert p["seed"] == "commerzbank.de"
    args = sp.engine_args(p)
    assert args.count("--asn") == 2
    # The seed domain is already the seed; only the OTHERS become --domain, or it is passed twice.
    assert args.count("--domain") == 1 and "commerzbank.com" in args
    assert "commerzbank.de" not in args


# --------------------------------------------------------------------- what must NOT change

def test_a_plain_company_name_is_untouched():
    """A multi-word name must not be shredded into seeds. `Bibel TV GmbH` is one customer, and
    splitting on whitespace unconditionally would make it three."""
    p = sp.parse("Bibel TV GmbH")
    assert p["seed"] == "Bibel TV GmbH"
    assert p["asns"] == [] and p["domains"] == [] and sp.engine_args(p) == []
    assert p["multi"] is False


def test_a_single_domain_behaves_exactly_as_before():
    p = sp.parse("commerzbank.de")
    assert p["seed"] == "commerzbank.de" and sp.engine_args(p) == []
    assert sp.corroboration(p) == "", "a single seed must not print an assertion notice"


def test_a_bare_number_alone_is_a_name_not_an_asn():
    """`37517` on its own is far more likely a typo than an autonomous system, and guessing turns
    a mistyped name into a scan of somebody else's address space."""
    assert sp.parse("37517")["asns"] == []
    # ...but alongside a real seed the intent is unambiguous.
    assert sp.parse("alou.cv, 37517")["asns"] == ["AS37517"]


def test_a_pasted_url_becomes_the_apex_not_the_www_host():
    """The seed titles the deck. `https://www.alou.cv/pricing` should not reach a cover slide."""
    p = sp.parse("https://www.alou.cv/pricing, AS37517")
    assert p["seed"] == "alou.cv", p["seed"]


def test_a_net_is_passed_through_as_a_net():
    p = sp.parse("alou.cv, 102.219.87.0/24")
    assert p["nets"] == ["102.219.87.0/24"]
    assert "--net" in sp.engine_args(p)


# --------------------------------------------------------------------- the assertion is spoken

def test_combining_seeds_announces_itself():
    """PROPERTY 2. A merge nobody can see in the output is the thing that puts strangers in a
    customer's deck."""
    note = sp.corroboration(sp.parse("AS37517, alou.cv"))
    assert "operator-asserted" in note, note
    assert "alou.cv" in note and "AS37517" in note, "it does not name WHAT was combined: " + note
    assert "Nothing here verifies" in note, (
        "it implies the engine checked that these are one customer; nothing did")


def test_the_notice_distinguishes_sharing_a_brand_token_from_not():
    """`commerzbank.de + commerzbank.com` and `AS37517 + commerzbank.de` are different situations,
    and the operator deserves to be told which one they are looking at."""
    shared = sp.corroboration(sp.parse("commerzbank.de, commerzbank.com"))
    assert "share a common brand token" in shared, shared
    apart = sp.corroboration(sp.parse("alou.cv, commerzbank.de"))
    assert "share NO common brand token" in apart, apart


def test_corroboration_reports_and_never_refuses():
    """A holding company's ASN legitimately resembles nothing it trades under, so an unrelated-
    looking pair must still run. This is a REPORT, and `parse` has no way to say no."""
    p = sp.parse("AS37517, commerzbank.de")
    assert p["seed"] and p["asns"], "an unrelated-looking pair was dropped instead of reported"
    assert sp.corroboration(p), "...and it was not reported either"


# --------------------------------------------------------------------- wiring

def test_the_web_app_passes_the_parsed_seed_and_flags():
    """BEHAVIOUR AND WIRING (class 9). The parser being right is half of it; main.py actually
    using it is the half that reached the operator."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index('cmd = [ENGINE_PYTHON, "-u", engine, seed_flag,')
    call = code[i:i + 260]
    assert "_seed" in call, "the raw typed string is still passed as the seed"
    assert "_extra" in call, "the parsed --asn/--domain flags never reach the command"
    assert code.index("seedparse") < i, "the parse happens after the command is built"


def test_only_the_security_engine_is_parsed():
    """The compliance engine takes `--company` and ONE legal entity. Splitting a company name
    there would be a different, wrong thing."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index("import seedparse")
    guard = code[max(0, i - 400):i]
    assert 'seed_flag == "--seed"' in guard, (
        "the parser runs for every engine, including compliance: " + guard[-200:])


def test_a_parser_failure_falls_back_to_todays_behaviour():
    """A PARSER THAT FAILS MUST NOT EAT THE RUN. The worst case has to be the old behaviour, said
    out loud (class 37) - not a dead assessment."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    i = src.index("import seedparse")
    seg = src[i:i + 900]
    assert "except Exception" in seg, "a parser crash takes the whole run with it"
    assert "_seed, _extra, _note = company, [], \"\"" in src, (
        "there is no raw-string fallback initialised before the parse")


@pytest.mark.parametrize("raw", ["", "   ", ",,,", None])
def test_junk_input_never_raises(raw):
    """`parse` is on the path of every single assessment. It may return nothing; it may not throw."""
    p = sp.parse(raw)
    assert isinstance(p, dict) and "seed" in p
    assert sp.engine_args(p) == []

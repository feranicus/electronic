#!/usr/bin/env python3
"""
test_brand_rarity.py — the Kenya Airways false-positive regression (1 Dec 2026).

WHAT HAPPENED
Seed `kenya-airways.com`. The organisation name on the seed's certificate and whois was
"Kenya Airways", so _brand_tokens_from() produced three candidates:

    [auto] brand tokens: airways, kenya, kenyaairways

_owns_apex() matches a brand token as a SUBSTRING of a candidate's registrable label, and
`airways` is a substring of the label of every airline on earth. CT adoption therefore claimed

    api-des.atlanticairways.com · api-des.qatarairways.com  · api-des.thaiairways.com
    api-des.kuwaitairways.com   · api-des.iraqiairways.com.iq · api-des.uzairways.com   (9 apexes)

as the customer's own domains. Then it compounded, because every later step trusts the scope:
those hosts' certificates fed cert-name discovery (`ita-airways.com — OWNED, added to scope`),
their whois Organisation fed the org: pivot (`org:"Bamboo Airways": +10 hosts`), and the delivered
deck reported `8 domains ... 55 hostnames`, `CRIT 2 · HIGH 6 · MED 7 · LOW 2` and a portfolio ALE
of EUR 11M-29M — priced over EIGHT COMPETITORS' infrastructure. The operator's own question was
the diagnosis: "how are those other airlines connected to Kenya Airways? Just because they have
also airways in their name?"

Two of the engine's guards DID fire and neither was enough: cert-name discovery refused
fijiairways.com ("a brand-token substring is not ownership") and the per-domain budget rolled
atlanticairways.com back. They cap the blast radius of a bad token; they do not stop one.

THIS IS THE abakus=abacus LESSON, UNAPPLIED. CLAUDE.md has carried the rule since August: "a
brand token is an anchor only if it is RARE. Test rarity against the index, never against
intuition — the engineer who picks the token speaks the language and cannot hear that it is a
dictionary word." It was implemented for certificate ISSUER CNs (_private_ca_ok, PIVOT_MAX_HOSTS)
and never for the brand tokens themselves.

WHY THE OBVIOUS FIX IS THE WRONG ONE, and this file exists to keep it out: `_TOKEN_NOISE` is
sitting right there, and adding "airways" to it would make this run green. It would also leave
`airlines`, `bank`, `banca`, `motors`, `pharma`, `telecom`, `logistics`, `seguros`, `energia` and
every such word in every language we have not seen yet. Worse, it cannot be made complete even in
principle: the S-KON recall depends on `kontor`, an ordinary German noun, so the list would have to
distinguish two dictionary words by which customer we happen to be assessing. Only the index can
do that, which is why the gate MEASURES.

    python test_brand_rarity.py
"""
import os
import sys

os.environ.setdefault("SHODAN_API_KEY", "test")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import shodan_recon as R   # noqa: E402

FAILS = []


def check(cond, label):
    print(("  PASS  " if cond else "  FAIL  ") + label)
    if not cond:
        FAILS.append(label)


def rarity_of(**spread):
    """A stand-in for the measurement: token -> number of distinct apexes, or None for UNKNOWN.

    Numbers only, so the fixture cannot accidentally encode the VERDICT it is supposed to be
    measured against (class 12) — anchor_tokens must still apply TOKEN_MAX_APEXES itself.
    """
    def _r(tok):
        if tok not in spread:
            raise AssertionError("the gate measured %r, which this fixture never set up" % tok)
        n = spread[tok]
        if n is None:
            return None, "not measured (fixture)"
        return n <= R.TOKEN_MAX_APEXES, "%d distinct apex(es)" % n
    return _r


# ======================================================= 1. the incident, with its real numbers
print("== 1. Kenya Airways: 'airways' is a word, 'kenyaairways' is the brand ==")

KQ_ORGS = ["Kenya Airways"]
KQ_SEED = "kenya-airways.com"
KQ_CAND = R._brand_tokens_from(KQ_SEED, KQ_ORGS)

check(KQ_CAND == {"airways", "kenya", "kenyaairways"},
      "the three candidate tokens from the run are reproduced exactly: %s" % sorted(KQ_CAND))

# `airways` is spread across the whole industry; the brand is not. These are the shapes the real
# `hostname:` + domain-facet measurement returns for them.
kq_anchors, kq_words = R.anchor_tokens(
    KQ_CAND, KQ_SEED, KQ_ORGS,
    rarity=rarity_of(airways=100, kenya=100, kenyaairways=2))

check(kq_anchors == {"kenyaairways"},
      "only the brand survives as an ownership anchor (got %s)" % sorted(kq_anchors))
check("airways" in kq_words and "kenya" in kq_words,
      "both industry/geography words are recorded as words, with a reason")
check(all(str(r) for r in kq_words.values()),
      "every refusal carries a reason (a token dropped silently is a recall bug nobody can read)")

print("\n-- and the nine rival airlines are now refused by the ownership gate --")
RIVALS = ["atlanticairways.com", "qatarairways.com", "thaiairways.com", "kuwaitairways.com",
          "iraqiairways.com", "uzairways.com", "bambooairways.com", "ita-airways.com",
          "fijiairways.com"]
for d in RIVALS:
    ok, why = R._owns_apex(d, kq_anchors, KQ_SEED)
    check(not ok, "%-24s refused (%s)" % (d, why[:48]))

# ...and the customer's own estate is untouched. This is the half that makes the gate a fix rather
# than a mute button.
for d in ["kenya-airways.com", "kenyaairways.com", "kenyaairways-cargo.com"]:
    ok, why = R._owns_apex(d, kq_anchors, KQ_SEED)
    check(ok, "%-24s still OWNED (%s)" % (d, why[:48]))

print("\n-- the gate as it was: the same inputs with no rarity test adopt all nine --")
# THE NEGATIVE CONTROL (class 3). If the partition is removed, every rival comes back. A gate whose
# absence changes nothing is not a gate.
_adopted = [d for d in RIVALS if R._owns_apex(d, KQ_CAND, KQ_SEED)[0]]
check(len(_adopted) >= 8,
      "with the raw candidate set %d of the 9 rivals are adopted — the bug, reproduced" % len(_adopted))


# ======================================================= 2. the recall that must not pay for it
print("\n== 2. S-KON keeps 'kontor', which is an ordinary German noun ==")

SK_SEED = "skon.de"
SK_ORGS = ["S-KON Sales Kontor Hamburg GmbH"]
SK_CAND = R._brand_tokens_from(SK_SEED, SK_ORGS)
check(SK_CAND == {"skon", "kontor"}, "candidates unchanged: %s" % sorted(SK_CAND))

sk_anchors, sk_words = R.anchor_tokens(SK_CAND, SK_SEED, SK_ORGS,
                                       rarity=rarity_of(skon=4, kontor=6))
check(sk_anchors == {"skon", "kontor"},
      "a rare dictionary word IS an anchor — rarity is measured, not guessed from the lexicon")
check(not sk_words, "nothing refused, so the S-KON estate is unchanged")

for d in ["praemienkontor.de", "managementkontor.de", "ekontor24.de", "saleskontor.de"]:
    check(R._owns_apex(d, sk_anchors, SK_SEED)[0], "%-22s kept (the S-KON recall)" % d)
for d in ["otto.de", "mediamarkt.de"]:
    check(not R._owns_apex(d, sk_anchors, SK_SEED)[0], "%-22s still EXCLUDED" % d)


# ======================================================= 3. UNKNOWN is never a pass
print("\n== 3. an unmeasured token: a name keeps its benefit, a fragment does not ==")
# Class 1: a check that cannot see its subject must not report a verdict about it. Shodan being
# unreachable, unkeyed or out of plan means we learned NOTHING about the token's spread.

_a, _w = R.anchor_tokens(KQ_CAND, KQ_SEED, KQ_ORGS,
                         rarity=rarity_of(airways=None, kenya=None, kenyaairways=None))
check(_a == {"kenyaairways"},
      "unmeasured: the squashed seed label is still an anchor (it is what the operator typed)")
check("airways" in _w and "kenya" in _w,
      "unmeasured: a word split out of a longer name is REFUSED, not waved through")
check(all("not measured" in r or "not measured".replace(" ", "") in r.replace(" ", "")
          for r in _w.values()),
      "and the reason says the measurement is missing, not that the token was found to be common")

_a2, _w2 = R.anchor_tokens(SK_CAND, SK_SEED, SK_ORGS, rarity=rarity_of(skon=None, kontor=None))
check(_a2 == {"skon", "kontor"},
      "unmeasured: 'kontor' survives because after noise removal it is the whole organisation name")

# A single-word organisation is a name, not a fragment — rightmart must not need the network.
_rm = R._brand_tokens_from("rightmart.de", ["rightmart GmbH"])
_a3, _w3 = R.anchor_tokens(_rm, "rightmart.de", ["rightmart GmbH"],
                           rarity=rarity_of(rightmart=None))
check(_a3 == {"rightmart"} and not _w3, "unmeasured: a one-word org name is an anchor")

# A MEASURED-SHARED verdict overrules the name rule. `kenyaairways` would never measure shared,
# but `apple`, `shell` or `delta` as a SEED LABEL can, and when the index says so we believe it.
_a4, _w4 = R.anchor_tokens({"shell"}, "shell.com", ["Shell"], rarity=rarity_of(shell=100))
check(not _a4 and "shell" in _w4,
      "a measured-shared SEED LABEL is refused too — the name rule only governs the unknown")


print("\n-- a seed whose every candidate is a common word: zero anchors, and it SAYS so --")
# MEASURED, not assumed: a name-only seed yields NO candidate tokens at all, because
# _org_is_the_target() refuses an organisation when there is no apex to corroborate it against.
# So the zero-anchor state is reached the other way — a seed whose own label is a common word.
check(R._brand_tokens_from(None, ["Kenya Airways"]) == set(),
      "a name-only seed contributes no candidates in the first place (so that is not the route)")
_sh = R._brand_tokens_from("shell.com", ["Shell"])
_na, _nw = R.anchor_tokens(_sh, "shell.com", ["Shell"], rarity=rarity_of(shell=100))
check(_na == set() and set(_nw) == {"shell"},
      "every candidate measured shared -> NO anchor survives (got %s)" % sorted(_na))
check(not R._owns_apex("shellfish-co.com", _na, "shell.com")[0],
      "...so nothing is adopted by string match, while shell.com itself stays the seed apex")
check(R._owns_apex("shell.com", _na, "shell.com")[0],
      "the seed apex never depended on a token and is unaffected")
_src0 = open(os.path.join(HERE, "shodan_recon.py"), encoding="utf-8").read()
check('ident["no_anchor_token"] = True' in _src0,
      "the zero-anchor state is recorded, not left as a silent narrowing (class 37)")
check("do not widen the gate" in _src0,
      "...and the message names the remedy, so the next operator does not 'fix' it by loosening")


# ======================================================= 4. the measurement itself
print("\n== 4. the measurement asks the question the gate asks ==")
_calls = []


def _fake_get_json(url, timeout=None):
    _calls.append(url)
    return {"total": 41234, "facets": {"domain": [{"value": "%dairways.com" % i, "count": 3}
                                                  for i in range(100)]}}


_real = R._get_json
try:
    R._get_json = _fake_get_json
    R._RARITY.clear()
    n, hosts, detail = R._token_apex_spread("airways")
    check(n == 100 and hosts == 41234, "distinct apexes are counted from the domain facet (%s)" % detail)
    check("saturated" in detail, "facet saturation is named in the detail, not left implicit")
    # THE THRESHOLD ITSELF, through the real _token_rarity(). Every partition test above injects
    # `rarity=`, so without this the one line that compares a measurement to TOKEN_MAX_APEXES was
    # never executed and `verdict = True` survived the mutation harness (class 3).
    R._RARITY.clear()
    check(R._token_rarity("airways")[0] is False,
          "100 apexes is MORE than TOKEN_MAX_APEXES (%d) -> shared" % R.TOKEN_MAX_APEXES)
    _few = R.TOKEN_MAX_APEXES
    R._get_json = lambda url, timeout=None: {
        "total": 12, "facets": {"domain": [{"value": "x%d.com" % i} for i in range(_few)]}}
    R._RARITY.clear()
    check(R._token_rarity("kenyaairways")[0] is True,
          "exactly TOKEN_MAX_APEXES apexes is still rare — the boundary is inclusive, as written")
    R._get_json = lambda url, timeout=None: {
        "total": 12, "facets": {"domain": [{"value": "x%d.com" % i} for i in range(_few + 1)]}}
    R._RARITY.clear()
    check(R._token_rarity("kenyaairways")[0] is False,
          "one apex past the threshold flips it — so the comparison is real, not decorative")
    # The cache must not let one answer stand in for another token's.
    R._RARITY.clear()
    R._get_json = _fake_get_json
    R._token_rarity("airways")
    R._get_json = lambda url, timeout=None: (_ for _ in ()).throw(AssertionError("re-measured"))
    check(R._token_rarity("airways")[0] is False, "a measured token is cached, not re-queried")
    R._get_json = _fake_get_json
    R._RARITY.clear()
    R._token_apex_spread("airways")
    q = _calls[-1]
    # _owns_apex tests the token as a SUBSTRING of the label, and `hostname:` is Shodan's substring
    # filter. A token-matching field (ssl.cert.subject.cn) would answer a DIFFERENT question and
    # silently under-count, which is the way this gate would fail open.
    check("query=hostname" in q.replace("%3A", "").replace("+", ""),
          "the query is a hostname: substring search — the same operation as the gate")
    check("facets=domain" in q, "faceted by domain, so the answer is apexes and not hosts")
    check("shodan.io/shodan/host/count" in q, "the count endpoint, which costs no query credits")

    # Zero hosts is a MEASUREMENT, not a failure: nothing in the index spells this token, so it
    # cannot drag a stranger in.
    R._get_json = lambda url, timeout=None: {"total": 0, "facets": {}}
    R._RARITY.clear()
    n0, _h0, d0 = R._token_apex_spread("zzqqxbrandzz")
    check(n0 == 0, "an empty index answer is measured as 0 apexes, not as UNKNOWN (%s)" % d0)
    check(R._token_rarity("zzqqxbrandzz")[0] is True, "...and therefore rare")

    # Hosts but NO facet: we measured the host count and NOT the spread. That is the dangerous
    # case, because a plausible default here is exactly how the original bug would come back.
    R._get_json = lambda url, timeout=None: {"total": 41234, "facets": {}}
    R._RARITY.clear()
    nf, hf, df = R._token_apex_spread("airways")
    check(nf is None, "a missing facet is UNKNOWN, never a pass (%s)" % df)
    check(hf == 41234 and "41234" in df, "and it still names what it DID measure (class 26)")

    # A refusal and a transport error are both UNKNOWN, and are named differently because they
    # need different repairs.
    def _boom(url, timeout=None):
        raise Exception("Access denied (403)")
    R._get_json = _boom
    R._RARITY.clear()
    nd, _hd, dd = R._token_apex_spread("airways")
    check(nd is None and "refused" in dd, "a 403 is reported as a refusal (%s)" % dd)

    def _net(url, timeout=None):
        raise Exception("timed out")
    R._get_json = _net
    R._RARITY.clear()
    ne, _he, de = R._token_apex_spread("airways")
    check(ne is None and "refused" not in de, "a timeout is NOT reported as a refusal (%s)" % de)
finally:
    R._get_json = _real
    R._RARITY.clear()

# No key is a known blindness, and it must not reach the network to find out.
_k = os.environ.pop("SHODAN_API_KEY", None)
try:
    R._RARITY.clear()
    R._get_json = lambda url, timeout=None: (_ for _ in ()).throw(AssertionError("asked the network with no key"))
    nk, _hk, dk = R._token_apex_spread("airways")
    check(nk is None and "SHODAN_API_KEY" in dk, "no key -> UNKNOWN, named (%s)" % dk)
finally:
    R._get_json = _real
    if _k is not None:
        os.environ["SHODAN_API_KEY"] = _k
    R._RARITY.clear()

# A token is built by splitting on [^a-z0-9]+, so anything else is an upstream bug and must not be
# quoted into a query.
check(R._token_apex_spread('airways" OR x:"')[0] is None, "a non-token string is refused, not queried")


# ======================================================= 5. every consumer, not just the first
print("\n== 5. the refusal reaches all three consumers of a brand token ==")
# Class 32 / class 9. The three paths that turn a token into an ownership claim read it from
# different places, and the Kenya deck needed only one of them to stay open.

# (a) _corroborates attributes a host whose whois ORGANISATION merely contains a token. Qatar
#     Airways' netblock org is "Qatar Airways", so with `airways` live it corroborated as Kenya's.
_ident_open = {"brand": "kenya-airways.com", "org": "Kenya Airways", "domains": ["kenya-airways.com"]}
_ident_gated = dict(_ident_open, brand_tokens=["kenyaairways"],
                    brand_words={"airways": "shared word", "kenya": "shared word"})
_qatar = {"asn": "AS9009", "org": "Qatar Airways", "isp": "Qatar Airways",
          "hostnames": ["api-des.qatarairways.com"]}
check(R._corroborates(_qatar, _ident_open, set()) is True,
      "the bug: a Qatar Airways netblock corroborates as Kenya Airways' own")
check(R._corroborates(_qatar, _ident_gated, set()) is False,
      "with the refusal recorded on ident it no longer corroborates")
check("kenyaairways" in R._brand_tokens(_ident_gated),
      "...and the real brand token is NOT collateral damage")
# FOUND BY THE LINE ABOVE. _brand_tokens() SPLITS a label where _brand_tokens_from() SQUASHES it,
# so `kenya-airways.com` gives {kenya, airways} in this home and {kenyaairways} in the other.
# Subtracting the refusals without union'ing the anchors emptied this set for EVERY hyphenated
# seed — which disables _private_ca_ok ("no brand token known for the target") and the whole
# corroboration test, i.e. a precision fix quietly becoming a recall collapse.
check(R._brand_tokens(dict(_ident_gated, brand_tokens=[])) == set(),
      "the fixture proves the hole was real: with no anchors published, nothing is left")
check(R._private_ca_ok("Kenya Airways Issuing CA 01", _ident_gated)[0] is not False
      or "no brand token" not in R._private_ca_ok("Kenya Airways Issuing CA 01", _ident_gated)[1],
      "the customer's own private CA is not refused for want of a token")

# (b) _brandish drives the cert-subject-O and whois-org pivots, and reads ident["brand_tokens"].
#     org:"Bamboo Airways" (+10 hosts) came through here.
_bt = {"airways", "kenya", "kenyaairways"}
check(any(t in "bambooairways" for t in _bt), "the bug: 'Bamboo Airways' looked brandish")
check(not any(t in "bambooairways" for t in {"kenyaairways"}),
      "with the anchor set it does not, so the org: pivot is never issued")

# (c) WIRING (class 9): autodiscover must actually PARTITION, and must publish both halves.
#     Anchored on the assignment, not on a comment that explains it — this repo has matched its own
#     explanatory prose five times.
src = open(os.path.join(HERE, "shodan_recon.py"), encoding="utf-8").read()
code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
check("btoks, _bwords = anchor_tokens(" in code,
      "autodiscover partitions the candidates instead of using them raw")
check(code.index("_cand_toks = _brand_tokens_from(") < code.index("btoks, _bwords = anchor_tokens("),
      "the candidates are derived BEFORE the partition (order, not just presence)")
check('ident["brand_words"] = dict(_bwords)' in code,
      "the refused words are published on ident, or consumers (a) cannot see them")
check('ident["brand_tokens"] = sorted(btoks)' in code,
      "ident['brand_tokens'] is the ANCHOR set, which is what _brandish reads")
check('return out - set(ident.get("brand_words") or ())' in code,
      "_brand_tokens() subtracts the refusals, which is what closes consumer (a)")
check('"brand_words": ident["brand_words"]' in code,
      "the narrowing reaches the summary, so the deck can say why the estate is small")

# And the raw candidate set must NOT be what any gate sees.
_i = code.index("btoks, _bwords = anchor_tokens(")
_after = code[_i:_i + 2000]
check("_owns_apex(ap, _cand_toks" not in _after and "_brandish" not in _after.split("def ")[0],
      "no gate downstream of the partition is handed the raw candidates")


print("\n" + ("FAILED: %d" % len(FAILS) if FAILS
              else "ALL BRAND-TOKEN RARITY CHECKS PASSED"))
for f in FAILS:
    print("   - " + f)
sys.exit(1 if FAILS else 0)

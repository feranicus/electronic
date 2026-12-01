#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""seedparse.py — ONE customer, SEVERAL anchors: "AS37517, alou.cv" is one assessment, not two.

WHAT WENT WRONG (1 Dec 2026, AS37517 / alou.cv). The operator typed both into the one box and the
web app passed the whole string as a single `--seed`, so the engine treated `"AS37517, alou.cv"` as
a COMPANY NAME:

    [asn] ripestat AS37517, alou.cv -> -          (and five other sources, all failed)
    [auto] org 'AS37517, alou.cv' contributes NO brand tokens
    [auto] brand tokens: (none)
    [auto] asns=0 nets=0 pinned=0 +ct_domains=0

With no brand token nothing could be corroborated, and the run ended CRIT 0 / HIGH 0 / MED 0 /
LOW 0. The damning line is further down:

    [auto] attribution gate: dropped 8 record(s) ... (e.g. 102.219.87.2:443=alou.cv,
           20.54.133.38:443=alou.cv, 20.238.120.29:443=alou.cv)

Shodan HAD the customer's hosts. The ownership gate dropped them, correctly, because nothing in
the run said `alou.cv` was the customer. The engine was right at every step; the input never told
it what it was looking at.

The engine has taken `--asn`, `--domain`, `--org` and `--brand` as repeatable flags all along.
Only the single box in front of it could not say so.

**COMBINING SEEDS IS A SCOPE-WIDENING ACT, SO IT IS AN OPERATOR ASSERTION AND IT IS LABELLED.**
Two ASNs and three domains in one deck says "these are one customer". Nothing verifies that, and
nothing here pretends to: a wide scope is how strangers end up in a customer's deck, and the
engine's own rule is that a discovered domain may ENLARGE an estate but may never BE it. So this
module sits in the same family as `--pin` and `--allow-public-suffix` - the operator asserts the
fact, the engine records who asserted it, and the deck says so. What it must NEVER become is a
quiet merge nobody can see in the output.

It also **CORROBORATES AND REPORTS**, without blocking. If the seeds share no brand token and no
holder - `AS37517, commerzbank.de`, say - that is a real signal they may be two customers, and the
run says so out loud while still doing what it was asked. Refusing would be wrong: a holding
company's ASN legitimately carries no resemblance to its trading domain.
"""
import re

# An ASN as a person types it. `AS37517`, `as37517`, `37517` when it stands alone among other
# seeds. A bare number is accepted ONLY alongside something else, because "12345" on its own is far
# more likely to be a typo than an autonomous system.
_AS = re.compile(r"^(?:as)?(\d{1,10})$", re.I)
# A domain: at least one dot, no scheme, no path. Deliberately permissive about the TLD (`.cv`
# is real, so is `.group`); `_apex()` in the engine does the authoritative work later.
_DOM = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$", re.I)
# A CIDR or bare address the operator pasted in. Passed through as a net.
_NET = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2})?$")


def split_terms(raw):
    """The typed box -> individual terms. Commas, semicolons, whitespace and newlines all separate.

    A company name with spaces still works: it survives as one term only if the operator used a
    separator between seeds, which is why a bare multi-word string is returned whole rather than
    shredded into words.
    """
    s = (raw or "").strip()
    if not s:
        return []
    if re.search(r"[,;\n]", s):
        parts = re.split(r"[,;\n]+", s)
    else:
        # No explicit separator. Split on whitespace ONLY when every piece is itself a seed
        # (`AS37517 alou.cv`); otherwise this is a company name like "Bibel TV GmbH" and must not
        # become three seeds.
        bits = s.split()
        parts = bits if len(bits) > 1 and all(_classify_one(b)[0] != "name" for b in bits) else [s]
    return [p.strip().strip(".,;") for p in parts if p.strip().strip(".,;")]


def _classify_one(term, with_others=False):
    """(kind, value). kind is asn | domain | net | name."""
    t = (term or "").strip()
    if not t:
        return "name", ""
    low = t.lower()
    if _NET.match(low):
        return "net", low
    m = _AS.match(low)
    if m:
        # A bare number needs company. `AS37517` is unambiguous on its own; `37517` is not.
        if low.startswith("as") or with_others:
            return "asn", "AS" + m.group(1)
        return "name", t
    # Strip a scheme/path if somebody pasted a URL.
    host = re.sub(r"^[a-z]+://", "", low).split("/")[0].split("?")[0].split("@")[-1]
    host = host.split(":")[0].strip(".")
    if _DOM.match(host):
        # `www.` is a host, not a customer. The seed becomes the deck's title and the source of
        # the brand token, so a pasted `https://www.alou.cv/pricing` should title the deck
        # `alou.cv`. The engine's own `_apex()` would reach the same apex later; this only stops
        # the WWW form reaching the cover slide.
        if host.startswith("www.") and _DOM.match(host[4:]):
            host = host[4:]
        return "domain", host
    return "name", t


def parse(raw):
    """The typed box -> {seed, asns, domains, nets, name, multi, terms, why}.

    `seed` is what the deck is titled and what the brand token is derived from, so it is the first
    DOMAIN when there is one: a domain carries a name a human recognises and a brand token the
    ownership gate can use, which an ASN number does not. That choice is the whole fix for the
    alou.cv run.
    """
    terms = split_terms(raw)
    multi = len(terms) > 1
    kinds = [_classify_one(t, with_others=multi) for t in terms]
    asns = [v for k, v in kinds if k == "asn"]
    domains = [v for k, v in kinds if k == "domain"]
    nets = [v for k, v in kinds if k == "net"]
    names = [v for k, v in kinds if k == "name"]

    # SEED PRECEDENCE: a domain, else a free-text name, else the first ASN. The engine resolves a
    # domain into brand tokens, certificates and DNS; it can do none of that with a number.
    seed = domains[0] if domains else (names[0] if names else (asns[0] if asns else ""))
    return {"seed": seed, "asns": asns, "domains": domains, "nets": nets, "names": names,
            "terms": terms, "multi": multi,
            "label": label(asns, domains, nets, names)}


def label(asns, domains, nets, names):
    """What the deck and the log call this scope. Names every part, so a reader can see exactly
    what was combined rather than inferring it from a title."""
    bits = []
    if names:
        bits.append(", ".join(names))
    if domains:
        bits.append(", ".join(domains))
    if asns:
        bits.append(", ".join(asns))
    if nets:
        bits.append("%d net(s)" % len(nets))
    return " + ".join(bits) or "(nothing)"


def _tokens(domain):
    """Brand-ish tokens from a domain, for the corroboration REPORT only. Never an ownership
    decision: `shodan_recon` owns that, with the rarity gate this deliberately does not have."""
    host = (domain or "").lower().split(".")
    skip = {"com", "net", "org", "de", "co", "uk", "io", "ai", "cv", "group", "www"}
    return {p for p in host if len(p) > 2 and p not in skip}


def corroboration(p):
    """Do the seeds look like ONE customer? A REPORT, never a gate.

    Two domains sharing a token, or one domain and one ASN, tell us nothing conclusive either way -
    a holding company's ASN often resembles nothing it trades under. So this NAMES what it found
    and the operator decides, which is the same shape as every other assertion in the engine.
    """
    if not p["multi"]:
        return ""
    toks = [t for d in p["domains"] for t in _tokens(d)]
    shared = {t for t in toks if toks.count(t) > 1}
    parts = []
    if len(p["domains"]) > 1:
        parts.append("%d domains %s"
                     % (len(p["domains"]),
                        ("share a common brand token (%s)" % ", ".join(sorted(shared)))
                        if shared else "share NO common brand token"))
    if p["asns"]:
        parts.append("%d ASN(s) asserted alongside them" % len(p["asns"]))
    return ("operator-asserted scope: %s. %s. Nothing here verifies they are one customer - "
            "the ownership gates still judge every record on its own evidence."
            % (p["label"], "; ".join(parts) or "single kind of seed"))


def engine_args(p):
    """The flags run_assessment.py should be given. The seed stays `--seed`; everything else
    becomes the repeatable flag the engine already understands, which is why this is a parsing fix
    and not an engine change."""
    args = []
    for a in p["asns"]:
        args += ["--asn", a]
    for n in p["nets"]:
        args += ["--net", n]
    # The seed domain is already the seed; the REST are additional owned domains.
    for d in p["domains"]:
        if d != p["seed"]:
            args += ["--domain", d]
    return args


if __name__ == "__main__":             # LAST STATEMENT IN THE FILE (class 48)
    import json
    import sys
    for raw in (sys.argv[1:] or ["AS37517, alou.cv"]):
        p = parse(raw)
        print(json.dumps({"in": raw, **p, "args": engine_args(p),
                          "corroboration": corroboration(p)}, indent=2))

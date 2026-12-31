#!/usr/bin/env python3
"""
audit_fp.py — independent false-positive audit with a DIFFERENT vendor's model.

A second opinion on the findings, by a model from a different vendor than the one that authored the
decks (a 429/blind-spot is provider-wide, so the auditor must not share a failure domain with the
author). It reviews every finding + its evidence hosts against the target's identity and flags any
that look like they belong to a THIRD PARTY (client / hoster / CDN tenant) rather than the target —
the skon.de / bibeltv.de failure mode.

    python audit_fp.py findings.json            # prints a JSON verdict, exit 0
    python audit_fp.py findings.json --apply     # also REWRITE findings.json with flagged findings removed

Auto-fix (`--apply`): flagged findings are dropped and the summary counts recomputed, so the decks
rebuilt afterwards are clean. Conservative: only drops a finding the auditor marks false with a
reason AND that the deterministic owned-host check agrees is off-estate. Never raises.
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))

# vendor of a model id, so we can pick an auditor from a DIFFERENT vendor than the author.
def _vendor(m):
    m = (m or "").lower()
    for v in ("deepseek", "llama", "gemma", "google", "glm", "zhipu", "kimi", "moonshot",
              "qwen", "mistral", "minimax", "nvidia", "gpt-oss", "openai"):
        if v in m:
            return {"google": "google", "gemma": "google", "glm": "zhipu", "zhipu": "zhipu",
                    "kimi": "moonshot", "moonshot": "moonshot"}.get(v, v)
    return "other"


PROMPT = """You are an INDEPENDENT reviewer auditing a cyber attack-surface report for FALSE POSITIVES.
The report is about ONE target company. A false positive is any finding whose evidence host does NOT
belong to the target — e.g. a client's white-label site, a shared-hoster tenant, a CDN edge, or an
unrelated look-alike domain. Be strict: a host only belongs to the target if it is on the target's
own netblock/ASN, resolves from the target's own domain, or presents the target's certificate.

Return ONLY strict JSON:
{"verdict":"clean|dirty",
 "false_positives":[{"id":"<finding id>","reason":"<why this host is not the target's>"}],
 "notes":"<one line>"}

TARGET: %(company)s
KNOWN-OWNED identity: domains=%(domains)s · brand_tokens=%(tokens)s · owned_asns=%(asns)s · cert_org=%(certorg)s
RELATED-BUT-NOT-OWNED (client/third-party apexes already excluded upstream): %(unscoped)s

FINDINGS (id · sev · title · evidence hosts):
%(findings)s
"""


def _slim(fj):
    rows = []
    for f in (fj.get("findings") or []):
        ev = " ; ".join(map(str, (f.get("evidence") or [])[:4]))
        rows.append("%s · %s · %s · %s" % (f.get("id", ""), f.get("sev", ""), f.get("title", ""), ev))
    return "\n".join(rows)


def authors_of(tgt, chain):
    """EVERY model that wrote prose for this deck, newest knowledge first.

    THE AUTHOR IS A SET, NOT A MODEL. The serial chain yields one winner, recorded as
    target.qwen.model — but most large estates are enriched by the SHARDS, where three or four
    models each write a slice, and where the whole-estate call is skipped as infeasible there is
    no serial winner at all. Reading only target.qwen.model then returns None, and "never
    self-audit" degrades to a comparison against nothing. [verint, 11 Nov 2026: the auditor had
    authored three of the nine findings it was reviewing]

    Falls back to the chain head only when NOTHING recorded an author, which is what the field
    meant before the shards existed.
    """
    out = [m for m in (tgt.get("enrich_authors") or []) if m]
    one = (tgt.get("qwen") or {}).get("model")
    if one and one not in out:
        out.append(one)
    return out or ([chain[0]] if chain else [])


# The vendors of last resort, when the chain itself cannot supply an independent auditor. Two
# names, two vendors, and they must stay different from each other or the fallback is one model
# twice. tests/test_model_chain.py asserts they track the live chain.
LAST_RESORT = ("deepseek-v4.1-flash-1214", "kimi-k2.6")


def _audit_parts(fj, chain, author, prompt, E):
    groups, used, fps = {}, set(), []
    for f in fj["findings"]:
        m = next((x for x in chain if x != f["_author"] and _vendor(x) != _vendor(f["_author"])), None)
        groups.setdefault(m, []).append(f)
    if None in groups:
        return {"auditor": None, "author": author, "verdict": "unaudited", "false_positives": [], "notes": "no second vendor"}
    for m, part in groups.items():
        txt, _ = E._call(prompt(part), model=m, timeout=int(os.environ.get("FP_AUDIT_TIMEOUT", "90")))
        ids = {f["id"] for f in part}
        fps += [x for x in ((E._json(txt) or {}).get("false_positives") or []) if isinstance(x, dict) and x.get("id") in ids]
        used.add(m)
    print("[fp-audit] every finding was read by a model that did not write it: %s" % ", ".join(sorted(used)), file=sys.stderr)
    return {"auditor": ", ".join(sorted(used)), "author": author, "verdict": "dirty" if fps else "clean",
            "false_positives": fps, "notes": "per finding"}


def _pick_auditor(authors, chain):
    """Return a model GUARANTEED to differ from EVERY deck author — different vendor if possible,
    but at minimum a different model id. An audit by a model that wrote part of the deck is not an
    independent second opinion; it shares every blind spot and failure mode.

    `authors` is a list. It used to be a single model id, and a list silently passed the old
    `m != author` test for every model in the chain (class 36: read the signature), so the
    parameter was renamed rather than widened.
    """
    # A BARE STRING WOULD ITERATE AS CHARACTERS and every `m not in authors` test would then pass,
    # which is the silent-success shape this function exists to prevent. Coerce, do not assume.
    if isinstance(authors, str):
        authors = [authors]
    authors = [a for a in (authors or []) if a]
    avs = {_vendor(a) for a in authors}
    ok = lambda m: m not in authors                                             # noqa: E731
    forced = os.environ.get("FP_AUDIT_MODEL")
    if forced and ok(forced):
        return forced                                  # operator override (never an author)
    # 1) prefer a chain model from a vendor that authored NOTHING
    for m in chain:
        if ok(m) and _vendor(m) not in avs:
            return m
    # 2) else any chain model that is at least a different id
    for m in chain:
        if ok(m):
            return m
    # 3) last resort: a hard-coded alternative from another vendor.
    # The last resort used to be a literal naming two retired models, so on the bancobic.ao run
    # the auditor resolved to nothing and the deck shipped with verdict "unaudited". It was then
    # written out TWICE in this function, which is the same defect one scale smaller: the 22 Nov
    # deepseek deprecation changed one copy, the test that exhausts this list kept the other, and
    # "every model authored -> refuse" started finding an auditor. ONE HOME, and the test reads it.
    for m in (list(chain or []) + list(LAST_RESORT)):
        if ok(m) and _vendor(m) not in avs:
            return m
    for m in LAST_RESORT:
        if ok(m):
            return m
    return None                                        # the caller REFUSES rather than fakes it


def jev_flags(fj, yes=None):
    """The judge that wrote nothing (jev.py): is this evidence somebody else's? -> (flags, asked).

    One question per finding, all in as few calls as possible. A clear yes is a flag, the middle is an
    abstention. A flag is a vote like the one of the other model: _host_is_off_estate still decides."""
    import jev
    if yes is None and not jev.enabled():
        return [], 0
    t = fj.get("target") or {}
    o = t.get("owned") or {}
    fs = [f for f in fj.get("findings") or [] if f.get("id")]
    flags, asked = [], 0
    for i in range(0, len(fs), 12):
        part = fs[i:i + 12]
        state = {"company": t.get("company"), "its_domains": (o.get("domains") or [])[:30],
                 "its_networks": (o.get("asns") or [])[:10],
                 "findings": {f["id"]: {"title": f.get("engine_title") or f.get("title"),
                                        "registered_holders": (f.get("holders") or [])[:6],
                                        "evidence": [str(e)[:160] for e in (f.get("evidence") or [])[:6]]} for f in part}}
        got = (yes or jev.yes)(state, {f["id"]: "The servers in the evidence of finding %s belong to a company "
                                       "other than %s" % (f["id"], t.get("company")) for f in part}, "herkos.audit")
        asked += len(got)
        flags += [{"id": k, "reason": "judge: %.0f%% sure that it is another company's" % (p * 100)}
                  for k, p in got.items() if p >= jev.SURE]
    return flags, asked


def audit(fj):
    """The other model, and the judge. Either may flag; code decides. When every model has written a
    part of the deck, the judge alone is the independent reviewer; when neither answered the deck is
    'unaudited', and that word reaches the cover."""
    v = _audit_model(fj)
    try:
        flags, asked = jev_flags(fj)
    except Exception as e:
        print("[fp-audit] judge failed: %s" % type(e).__name__, file=sys.stderr)
        flags, asked = [], 0
    if asked:
        have = {x["id"] for x in v["false_positives"]}
        v["false_positives"] += [x for x in flags if x["id"] not in have]
        v["auditor"] = " + ".join(x for x in (v.get("auditor"), "jev") if x)
        v["verdict"] = "dirty" if v["false_positives"] else "clean"
        print("[fp-audit] judge jev read %d finding(s), flagged %d" % (asked, len(flags)), file=sys.stderr)
    return v


def _audit_model(fj):
    tgt = fj.get("target") or {}
    owned = tgt.get("owned") or {}                     # written by run_assessment (real ownership data)
    company = tgt.get("company", "Target")
    prompt = lambda part: PROMPT % {
        "company": company,
        "domains": ",".join(owned.get("domains", []) or tgt.get("domains", []))[:300],
        "tokens": ",".join(owned.get("brand_tokens", []))[:200],
        "asns": ",".join(map(str, owned.get("asns", [])))[:120],
        "certorg": owned.get("cert_org", "") or "",
        "unscoped": ",".join(owned.get("related_unscoped", []))[:400],
        "findings": _slim({"findings": part}),
    }
    try:
        sys.path.insert(0, HERE)
        import enrich as E
        chain = E._chain() or ["deepseek-v4.1-flash-1214"]
        # the ACTUAL deck author — the model that WON enrichment after any failover, not the chain
        # head. run_assessment records it as target.qwen.model.
        authors = authors_of(tgt, chain)
        author = ", ".join(authors) if authors else None
        auditor = _pick_auditor(authors, chain)
        by = {f.get("id"): f.get("_author") for f in fj.get("findings") or []}
        if not auditor and len(set(by.values())) > 1 and all(by.values()):
            # Every model wrote a part, none wrote all of it: each part is read by a model that did
            # not write THAT part. This is how a deck written by all four used to ship unread.
            return _audit_parts(fj, chain, author, prompt, E)
        if not auditor or auditor in authors:          # must never happen — refuse rather than fake independence
            print("[fp-audit] every available model authored part of this deck (%s) — skipping "
                  "the audit rather than letting a model review its own prose" % (author or "?"),
                  file=sys.stderr)
            return {"auditor": None, "author": author, "verdict": "unaudited",
                    "false_positives": [], "notes": "no distinct auditor available"}
        txt, usage = E._call(prompt(fj.get("findings") or []), model=auditor, timeout=int(os.environ.get("FP_AUDIT_TIMEOUT", "90")))
        j = E._json(txt) or {}
        fps = [x for x in (j.get("false_positives") or []) if isinstance(x, dict) and x.get("id")]
        # NAME EVERY AUTHOR (class 26). "deck-author=?" sent the reader nowhere; the whole point of
        # the line is to let a human confirm the auditor is not one of them.
        print("[fp-audit] auditor=%s (vendor=%s) vs deck author(s)=%s verdict=%s flagged=%d"
              % (auditor, _vendor(auditor),
                 ", ".join("%s (%s)" % (a, _vendor(a)) for a in authors) or "?",
                 j.get("verdict", "?"), len(fps)),
              file=sys.stderr)
        return {"auditor": auditor, "author": author, "verdict": j.get("verdict", "clean"),
                "false_positives": fps, "notes": j.get("notes", "")}
    except Exception as e:
        print("[fp-audit] failed (%s) — no findings dropped" % type(e).__name__, file=sys.stderr)
        return {"auditor": None, "verdict": "unaudited", "false_positives": [], "notes": str(e)[:120]}


import re as _re


def _host_is_off_estate(ev, owned):
    """True only if EVERY IP/host in this evidence is provably NOT the target's.

    The auditor (an LLM) over-rejects hosts on shared hosting (Google/M365) — it destroyed the
    skon.de deck by flagging every legit S-KON host. So a drop is only applied when the DETERMINISTIC
    owned-set agrees the host is off-estate: not a pinned IP, not under an owned domain, no brand
    token. Fail closed toward KEEPING the finding — a missing owned-set means we cannot corroborate,
    so we do not drop."""
    # scanned_ips = every host recon's ownership gate already vetted and KEPT. Recon is the ownership
    # authority; the LLM auditor is a backstop. A host recon scanned is owned by definition, so the
    # auditor may NOT drop it (this is what wrongly deleted skon.de's real nginx-CVE critical).
    #
    # ...BUT ONLY WHERE RECON HAD OWNERSHIP EVIDENCE TO BE AUTHORITATIVE WITH (aminagroup.com,
    # 2026-08). On a target owning no ASN and no prefix, recon's gate had nothing to attribute by:
    # it kept a nameless FortiGate belonging to PERI LLC on Etisalat, wrote it into scanned_ips, and
    # that entry then made the host IMMUNE to the auditor. llama-4-maverick returned
    # `verdict=dirty flagged=4 dropped=0 refused=4` -- it flagged the false positives correctly and
    # every single flag was refused by this line. A backstop that inherits the premise of the thing
    # it is backstopping is not a backstop.
    # Pins keep their immunity unconditionally: the customer's own DNS resolving there IS evidence.
    _has_space = bool(owned.get("asns") or owned.get("nets"))
    vetted = set(owned.get("scanned_ips") or []) if _has_space else set()
    pins = set(owned.get("pinned") or [])
    doms = [str(d).lower().lstrip(".") for d in (owned.get("domains") or [])]
    toks = [t for t in (owned.get("brand_tokens") or []) if t]
    if not (vetted or pins or doms or toks):
        return False                       # no ownership data -> never corroborated -> keep
    blob = " ".join(str(e) for e in (ev or [])).lower()
    ips = _re.findall(r"\d{1,3}(?:\.\d{1,3}){3}", blob)
    for ip in ips:
        if ip in vetted or ip in pins:
            return False                   # recon scanned/pinned this host -> ours by definition
    if any(d and d in blob for d in doms):
        return False                       # references an owned domain
    if any(t in _re.sub(r"[^a-z0-9]", "", blob) for t in toks):
        return False                       # carries a brand token
    # nothing tied it to the target — but only call it off-estate if there was SOMETHING to check
    return bool(ips or "." in blob)


def apply_fixes(fj, fps):
    """Drop flagged findings — but only those the OWNED-SET corroborates as off-estate, and NEVER
    into an empty or decimated deck. Returns (new_fj, dropped_ids, refused_ids)."""
    owned = (fj.get("target") or {}).get("owned") or {}
    all_f = fj.get("findings") or []
    flagged = {x["id"] for x in fps}
    # corroborate each flag against the deterministic owned-set
    drop_ids, refused = [], []
    for f in all_f:
        if f.get("id") in flagged:
            # THE FINDING'S OWN PROOF COUNTS. "ip:port" lines carry no name, so without a network of its own every such finding looked
            # foreign: on 30 Dec 2026 three true findings of one country fell out, whose certificates named the customer.
            theirs = bool((f.get("proof") or {}).get("owner"))
            (drop_ids if not theirs and _host_is_off_estate(f.get("evidence"), owned) else refused).append(f.get("id"))
    # HARD GUARDRAILS: an audit must never empty or gut the deck. If it would drop everything, or
    # more than 40% of findings, refuse the whole auto-fix and keep them all (flag-only).
    if drop_ids and (len(drop_ids) >= len(all_f) or len(drop_ids) > max(1, int(0.4 * len(all_f)))):
        return fj, [], list(flagged)       # too aggressive -> keep everything, report as refused
    if not drop_ids:
        return fj, [], list(flagged)
    kept = [f for f in all_f if f.get("id") not in set(drop_ids)]
    fj["findings"] = kept
    sm = fj.setdefault("summary", {})
    for k in ("critical", "high", "medium", "low"):
        sm[k] = sum(1 for f in kept if str(f.get("sev", "")).lower() == k)
    sm["audited_false_positives"] = sm.get("audited_false_positives", 0) + len(drop_ids)
    return fj, drop_ids, refused


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("findings")
    ap.add_argument("--apply", action="store_true", help="rewrite findings.json with FPs removed")
    a = ap.parse_args()
    try:
        fj = json.load(open(a.findings, encoding="utf-8"))
    except Exception as e:
        print(json.dumps({"verdict": "error", "error": str(e)})); return
    res = audit(fj)
    res["dropped"] = []
    res["refused"] = []
    if a.apply and res["false_positives"]:
        fj, dropped, refused = apply_fixes(fj, res["false_positives"])
        if dropped:
            json.dump(fj, open(a.findings, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        res["dropped"] = dropped
        res["refused"] = refused
        if refused and not dropped:
            print("[fp-audit] REFUSED all %d flag(s): not corroborated by the owned-set, or would "
                  "gut the deck — findings kept unchanged." % len(refused), file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()

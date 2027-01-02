#!/usr/bin/env python3
"""
run_assessment.py — ONE command, full autonomous pipeline, NO LLM in the data path.

seed -> identity+Shodan (findings.json) -> DERIVE cbiq.json + geopol.json deterministically
     -> build all 3 Colt decks. Hermes calls this once and attaches the 3 .pptx.

This exists so the agent NEVER hand-writes JSON (that caused broken JSON + rate-limits).

Usage:
    python3 run_assessment.py --seed "keb.de" --outdir /root/work
    python3 run_assessment.py --seed "Company" --asn AS123 --net 1.2.3.0/24 --outdir /root/work
    python3 run_assessment.py --from-findings /root/work/findings.json --company keb.de --outdir /root/work
"""
import os, re, sys, json, argparse, subprocess, datetime, time
HERE = os.path.dirname(os.path.abspath(__file__))

# THE DOCUMENT LANGUAGE, resolved in ONE place. `"de" if lang.startswith("de") else "en"` was
# repeated five times in this file alone; a third language meant finding every one of them, and
# missing a single line ships an English artifact inside a translated set. deck_langs.supported()
# is the authority — it derives the answer from the dictionaries actually on disk, so a code we
# cannot genuinely render can never reach a builder.
import deck_langs as _DL


def _doc_lang(lang):
    """The 2-letter code the builders should use. Anything unrenderable becomes 'en'."""
    return _DL.supported(lang)


def _suffix(lang):
    """Filename suffix per language. English keeps today's exact filenames (no suffix), so
    existing links, tests and the web deck-collector are unaffected."""
    c = _doc_lang(lang)
    return "" if c == "en" else "_" + c.upper()
sys.path.insert(0, HERE)
import shodan_recon as R
import places
import trades

# ---------------- finding-type inference ----------------
def ftype(title):
    t = title.lower()
    if "rdp" in t: return "rdp"
    if "database" in t: return "db"
    if "ics" in t or "ot protocol" in t or "scada" in t: return "ics"
    if "vpn" in t or "firewall mgmt" in t: return "vpn"
    if "vulnerabilit" in t or "cve" in t: return "vuln"
    if "panel" in t or "owa" in t or "login" in t or "admin" in t: return "panel"
    if "remote-admin" in t or "telnet" in t or "vnc" in t or "winrm" in t or "smb" in t: return "remote"
    if "tls" in t or "certificate" in t: return "tls"
    if "banner" in t: return "banner"
    return "other"

def _pert(b): return (b[0] + 4*b[1] + b[2]) / 6.0

# For Russian/CIS/adversary-aligned targets the threat model INVERTS: Russian state APTs are
# aligned (not hostile); the real adversaries are pro-Ukraine hack-and-leak/DDoS crews.
RU_MARKERS = ("rosatom","rosenergoatom","greenatom","armz","tvel","atomstroyexport","rosneft",
              "gazprom","sberbank","russia","russian","kremlin","kalashnikov","lukoil","transneft")
def _adversary_aligned(ident):
    txt = " ".join(str(ident.get(k) or "") for k in ("asn_holder","brand","org","seed")).lower()
    txt += " " + " ".join(str(d) for d in (ident.get("domains") or [])).lower()
    if any(m in txt for m in RU_MARKERS): return True
    if any(str(d).lower().endswith((".ru",".by",".su")) for d in (ident.get("domains") or [])): return True
    return False

# infer the customer's SECTOR (drives sector-keyed actor selection, e.g. APT41 for automotive)
_SECTOR_MARKERS = {
 "automotive": ("automotive","automobil","vehicle","volkswagen","audi","porsche","bmw","mercedes","daimler","bosch","continental","zf ","powertrain"),
 "manufacturing": ("manufactur","industrial","werk","gmbh","carbon","chemical","chemie","material","factory","machine","engineering"),
 "energy": ("energy","energie","oil","gas","petro","refin","utility","kraftwerk","grid","rosneft","gazprom"),
 "finance": ("bank","financ","capital","invest","insur","versicherung"),
 "healthcare": ("health","medic","pharma","hospital","klinik","care"),
}
def _infer_sector(fj, ident, ctx=None):
    hay = " ".join(str(ident.get(k) or "") for k in ("asn_holder","brand","org","seed")).lower()
    hay += " " + str(fj.get("target",{}).get("company") or "").lower()
    hay += " " + str(fj.get("target",{}).get("sector") or "").lower()
    hay += " " + " ".join(str(d) for d in (ident.get("domains") or [])).lower()
    # "gmbh" and "industrial" say little: what the company publishes about itself (outside.py) goes before them
    for sec, markers in _SECTOR_MARKERS.items():
        if sec != "manufacturing" and any(m in hay for m in markers): return sec
    told = str(((ctx or {}).get("books") or {}).get("sector") or "") or trades.of(hay)
    if told: return told
    if any(m in hay for m in _SECTOR_MARKERS["manufacturing"]): return "manufacturing"
    if any(ftype(f["title"])=="ics" for f in fj["findings"]): return "energy"
    return "manufacturing"   # default for the industrial pursuit base

def derive_geopol(fj, ident, ctx=None):
    """Who would attack this company in this country, and why (threats.py)."""
    import threats
    fj = dict(fj, identity=dict(fj.get("identity") or {}, seed_country=(fj.get("identity") or {}).get("seed_country") or ident.get("seed_country") or ""))
    ctx = threats.context() if ctx is None else ctx
    return threats.build(fj, _infer_sector(fj, ident, ctx), _adversary_aligned(ident), ctx)


def derive_cbiq(fj, ident, ctx=None):
    """What it would cost this company in this country (losses.py)."""
    import losses
    fj = dict(fj, identity=dict(fj.get("identity") or {}, seed_country=(fj.get("identity") or {}).get("seed_country") or ident.get("seed_country") or ""))
    import threats
    ctx = threats.context() if ctx is None else ctx
    return losses.build(fj, _infer_sector(fj, ident, ctx), ctx)


# ---------------- orchestration ----------------
def _node_build(script, in_json, out_pptx, lang="en"):
    # DECK_LANG is read by scripts/i18n/deck_i18n.js, which is installed on the pptx object inside
    # every builder. en -> the builders behave exactly as before (zero-diff); de -> Hoch-Deutsch.
    env = dict(os.environ, DECK_LANG=_doc_lang(lang))
    r = subprocess.run(["node", os.path.join(HERE, script), in_json, out_pptx],
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        print(f"[warn] {script}: {r.stderr.strip()[:300]}", file=sys.stderr); return False
    return True

def _audit(outdir, fj, tag, ev, pg):
    """FALSE-POSITIVE AUDIT by a model that did not write the text, and by the judge (jev.py).
    -> the findings as they stand afterwards. target.audit carries the result to the cover:
    "unaudited" must never look like "clean"."""
    v = {}
    try:
        p = os.path.join(outdir, "findings.json")
        au = subprocess.run([sys.executable, os.path.join(HERE, "audit_fp.py"), p, "--apply"],
                            capture_output=True, text=True, timeout=240, env=dict(os.environ, OUTDIR=outdir))
        for ln in (au.stderr or "").splitlines():
            if ln.startswith("[fp-audit]"):
                print(ln, file=sys.stderr)
        try:
            v = json.loads((au.stdout or "{}").strip().splitlines()[-1])
        except Exception:
            v = {}
        dropped, refused = v.get("dropped") or [], v.get("refused") or []
        # ONE HOME for "who wrote the prose": audit_fp decides it and reports it back.
        author, auditor, flagged = v.get("author"), v.get("auditor"), len(v.get("false_positives") or [])
        print("FP-AUDIT: auditor=%s  vs  deck-author=%s  ->  verdict=%s  flagged=%d  dropped=%d  refused=%d"
              % (auditor or "none", author or "?", v.get("verdict", "?"), flagged, len(dropped), len(refused)))
        ev(evt="fp_audit", company=tag, auditor=auditor, author=author, verdict=v.get("verdict"),
           flagged=flagged, dropped=len(dropped), refused=len(refused))
        pg("FP audit: %s reviewed the findings (author %s), verdict %s" % (auditor or "none", author or "?", v.get("verdict", "?")), 89)
        if dropped:
            pg("FP audit removed %d finding(s)" % len(dropped), 90)
        if refused and not dropped:
            pg("FP audit flagged %d but none corroborated as off-estate, findings kept" % len(refused), 90)
        fj = json.load(open(p, encoding="utf-8"))
    except Exception as e:
        print("[warn] fp audit: %s" % e, file=sys.stderr)
    doubt = {x.get("id"): x.get("reason") for x in v.get("false_positives") or []}
    for f in fj.get("findings") or []:
        if f.get("id") in doubt:
            f["confirm"] = str(doubt[f["id"]])[:200]
    fj.setdefault("target", {})["audit"] = {"by": v.get("auditor"), "verdict": v.get("verdict") or "unaudited",
                                            "flagged": len(doubt), "dropped": len(v.get("dropped") or [])}
    json.dump(fj, open(os.path.join(outdir, "findings.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return fj

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed"); ap.add_argument("--asn", action="append", default=[])
    ap.add_argument("--net", action="append", default=[])
    ap.add_argument("--org", action="append", default=[]); ap.add_argument("--brand", action="append", default=[])
    ap.add_argument("--domain", action="append", default=[])
    ap.add_argument("--acquired", action="append", default=[],
                    help="domain of a company they took over: searched like --domain, and its old devices weigh more")
    ap.add_argument("--service-host", dest="service_host", action="append", default=[],
                    help="a service of theirs on somebody else's domain, confirmed by a person: exactly this name, nothing above it")
    ap.add_argument("--country", default="", help="ISO code, when the seed itself does not say it")
    ap.add_argument("--favicon", action="append", default=[])
    ap.add_argument("--issuer", "--internal-ca", dest="issuer", action="append", default=[])
    ap.add_argument("--cert-org", dest="cert_org", action="append", default=[])
    ap.add_argument("--jarm", action="append", default=[]); ap.add_argument("--cpe", action="append", default=[])
    ap.add_argument("--from-findings"); ap.add_argument("--company")
    # REFINE overrides — fed by the post-run clarification loop (clarify.py + web /refine). They are
    # the ONE sanctioned way scope changes after the first run; the operator asserts the fact so the
    # zero-false-positive ownership gate stays intact.
    ap.add_argument("--exclude-domain", dest="exclude", action="append", default=[],
                    help="apex/host/IP the operator says is NOT theirs — force out of scope")
    ap.add_argument("--pin", action="append", default=[],
                    help="exact host IP to scan directly (VPN/mail/GitLab edge the auto-recon missed)")
    # EXPLICIT OPERATOR ASSERTION, the only sanctioned way scope widens (same doctrine as --pin and
    # --domain): "yes, I know gov.ru is a shared zone and I want all of it".
    ap.add_argument("--allow-public-suffix", dest="allow_public_suffix", action="store_true",
                    help="survey a whole shared zone (gov.ru, co.uk) — the report is labelled a "
                         "ZONE SURVEY of many independent organisations, not one customer")
    ap.add_argument("--platform-operator", dest="platform_operator", action="store_true",
                    help="operator runs sites for clients — keep client domains out of scope")
    ap.add_argument("--notes", default="", help="free-text operator context for the LLM prose + GEOPOL")
    ap.add_argument("--outdir", default="."); ap.add_argument("--audience")
    # CHOICES ARE DERIVED, NOT LISTED. A hardcoded ["en","de"] here is a SIXTH home for the language
    # set: the UI offered Russian, the API passed it through, and argparse then killed the run with
    # "invalid choice: 'ru'". Ask deck_langs what can actually be rendered — the same authority the
    # selector and the API use — so adding a dictionary lights the flag up with no edit here.
    _langs = _DL.doc_langs()
    ap.add_argument("--lang", default=os.environ.get("DECK_LANG", "en"),
                    choices=_langs, help="language of the generated decks (%s)" % "|".join(_langs))
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    import time as _t
    def _ev(**k):
        """Emit a structured event to BOTH stdout (the SSE stream / telegram) AND the shared
        events.log that promtail tails into Loki.
        WHY: promtail reads /logs/events.log — NOT stdout. When the engine ran inside colt-assessbot
        its docker stdout happened to be scraped, so events reached Grafana by accident. Now that
        colt-web runs the engine as a background task its stdout is a PIPE (read by the SSE viewer),
        so print-only events never reached Loki and live assessments vanished from the dashboard.
        Write to the log explicitly — never depend on who happens to own our stdout."""
        k.setdefault("ts", _t.time())
        k.setdefault("company", _tag)
        # WHO ordered this run. colt-web/bot set COLT_USER; without it Grafana shows a company with
        # no requester and you cannot tell which AE or partner ran what.
        k.setdefault("user", os.environ.get("COLT_USER", ""))
        k.setdefault("service", os.environ.get("SERVICE", "engine"))
        k.setdefault("bot", os.environ.get("SERVICE", "engine"))
        line = json.dumps(k)
        print(line, flush=True)
        try:
            with open(os.environ.get("EVENTS_LOG", "/var/log/colt/events.log"), "a") as fh:
                fh.write(line + "\n")
        except Exception:
            pass
    # PROGRESS lines carry an explicit percentage so the web UI can draw a real bar instead of a
    # spinner. Weights are wall-clock-proportional from real runs (recon dominates: ~60-80s of a
    # ~2min job; enrichment ~30-60s; deck rendering ~10s). The bot ignores the [nn%] prefix.
    def _pg(m, pct=None):
        print(("PROGRESS: [%d%%] " % pct if pct is not None else "PROGRESS: ") + m, flush=True)
        try:
            _ev(evt="progress", pct=(pct if pct is not None else -1), msg=str(m)[:300])
        except Exception:
            pass
    _t0 = _t.time(); _tag = a.company or a.seed or "?"
    _ev(evt="assess_start", company=_tag)

    # 1) findings.json (live recon, or reuse)
    _ts = _t.time()
    if a.from_findings:
        _pg("Loading findings", 4)
        fj = json.load(open(a.from_findings))
        json.dump(fj, open(os.path.join(a.outdir,"findings.json"),"w"), indent=2, ensure_ascii=False)
        ident = fj.get("identity", {})
    else:
        if not a.seed: ap.error("need --seed or --from-findings")
        # THE RECON WALL-CLOCK BUDGET (caixabank.es, 22 minutes at 55%). Started before identity
        # resolution so the whole recon phase is one bounded interval; shodan_recon checks it at
        # every loop boundary and records exhaustion on ident["recon_truncated"].
        import leakwatch
        import names
        names.steady()
        _leaks = leakwatch.Ahead()                   # beside the search: the report never waits long for a list
        _rb = R.recon_budget(reset=True).start()
        _pg("Identity + certificate discovery (recon budget %ds)" % int(_rb.budget_s), 3)
        ident = R.resolve_identity(a.seed, allow_public_suffix=a.allow_public_suffix)
        if places.name(a.country):
            ident["seed_country"] = R._SEED_CC[0] = a.country.upper()
        ident["acquired"] = [d.lower().strip() for d in a.acquired]
        ident["service_hosts"] = sorted({d.lower().strip(". ") for d in a.service_host if re.fullmatch(r"([a-z0-9-]+\.){1,8}[a-z]{2,24}", d.lower().strip(". "))})
        a.domain += [d for d in ident["acquired"] if d not in a.domain]
        for asn in a.asn:
            asn = "AS"+asn.lstrip("ASas")
            if asn not in ident["asns"]:
                ident["asns"].append(asn); ident["asn_holder"]=ident.get("asn_holder") or R._ripe_holder(asn)
                ident["org_is_cdn"]=False
                for p in R._ripe_prefixes(asn):
                    if p not in ident["nets"]: ident["nets"].append(p)
        for n in a.net:
            if n not in ident["nets"]: ident["nets"].append(n)
            ident["org_is_cdn"]=False
        R.autodiscover(ident, a.org, a.brand, a.domain, a.favicon,
                       issuers=a.issuer, cert_orgs=a.cert_org, jarms=a.jarm, cpes=a.cpe,
                       excludes=a.exclude, pins=a.pin, platform_operator=a.platform_operator)
        F = R.build_filters(ident)
        open(os.path.join(a.outdir,"filters.md"),"w").write(R.filters_md(ident,F))
        if not os.environ.get("SHODAN_API_KEY"):
            print("SHODAN_API_KEY not set", file=sys.stderr); sys.exit(2)
        _pg("Shodan recon + Top-10 super-filters (%ds of %ds recon budget)"
            % (int(_rb.elapsed()), int(_rb.budget_s)), 8)
        # Recon owns the 8% -> 55% span of the bar. Each query/pivot reports elapsed against the
        # budget, so the operator can SEE the phase is bounded instead of watching 55% for 22 min.
        fj = R.run(ident, F, a.audience,
                   progress=lambda msg, frac: _pg(msg, 8 + int(47 * max(0.0, min(1.0, frac)))))
        _trunc = ident.get("recon_truncated")
        if _trunc:
            _ev(evt="recon_truncated", company=_tag, budget_s=_trunc.get("budget_s"),
                elapsed_s=_trunc.get("elapsed_s"), phase=_trunc.get("phase"),
                done=_trunc.get("done"), pending=_trunc.get("pending"),
                hosts_queried=_trunc.get("hosts_queried"))
            _pg("Recon stopped at the %ds time budget during %s: %d of %d %s completed; the "
                "estate is PARTIAL and the deck will say so"
                % (_trunc.get("budget_s") or 0, _trunc.get("phase"), _trunc.get("done") or 0,
                   _trunc.get("total") or 0, _trunc.get("unit") or "steps"), 55)
        # SCOPE BLOW-OUT GUARD (bibeltv.de, 2026-07): an over-matching pivot once adopted ~998
        # strangers' hosts as the customer's estate — 1003 IPs in the findings against 5 on the
        # asset-inventory slide — and NOTHING in the pipeline objected. A wrong estate is not a
        # cosmetic defect: every euro in C-BIQ and every actor in GEOPOL is derived from it.
        _blow = ident.get("scope_blowout")
        if _blow:
            _ev(evt="scope_blowout", company=_tag, **_blow)
            # Reaching here now means the per-pivot budget ALREADY rolled back whatever it could and
            # the estate is still unverifiable — so the remedy is an operator-supplied anchor, not
            # another guard. Say which pivots were discarded: on lotto24.de the single most useful
            # fact was that one org: phrase had contributed 381 of the 404 hosts, and the old message
            # never mentioned pivots at all.
            print("[FATAL] scope blow-out: identity queries proved %d hosts but the sweep produced "
                  "%d (pivots added %d; %d pivot(s) already rolled back automatically).\n"
                  "        Refusing to build decks from an unverified estate.\n"
                  "        Re-run with explicit anchors, e.g.  --domain <their-domain> --org \"<Legal Name>\"\n"
                  "        or raise PIVOT_MAX_ADD / PIVOT_MAX_HOSTS only if you have verified the "
                  "anchor by hand."
                  % (_blow["identity_hosts"], _blow["total_hosts"], _blow["pivot_added"],
                     _blow.get("pivots_rolled_back", 0)),
                  file=sys.stderr)
            _pg("FAILED — scope blow-out: estate could not be verified", 100)
            sys.exit(3)
        try:                                         # names only our own side ever sees: whole lists are compared here
            _doms = sorted({R._apex(x) for x in ident.get("domains") or []} - {""})
            _nm = [x for x in {(fj.get("target") or {}).get("company"), ident.get("cert_org_seen"), ident.get("org")} | {d.split(".")[0] for d in _doms} if x and len(re.sub(r"[^a-z0-9]", "", x.lower())) >= 6]
            fj["leaks"] = _leaks.result(_nm, _doms)
        except Exception as e:
            print("[warn] leak lists not compared (%s)" % type(e).__name__, file=sys.stderr)
        # Persist the OWNED-ESTATE set so the FP auditor can corroborate its flags against real
        # ownership data (the skon.de deck went empty because the auditor had none and blindly
        # rejected the legitimate S-KON hosts on Google/M365 shared IPs).
        fj.setdefault("target", {})["owned"] = {
            "domains": list(ident.get("domains") or []),
            "pinned": list(ident.get("pinned") or []),
            "scanned_ips": list(ident.get("scanned_ips") or []),   # every host recon's gate kept = owned
            "brand_tokens": list(ident.get("brand_tokens") or []),
            "asns": list(ident.get("asns") or []),
            # nets matters on its own: on a target whose ASN is refused as carrier space (S-KON's
            # hosts sit on a Colt /29, and Colt is a carrier) `asns` can be empty while the customer
            # demonstrably owns address space. audit_fp needs both to answer "does recon actually
            # have ownership evidence here, or only the fact that it scanned the host".
            "nets": list(ident.get("nets") or []),
            "cert_org": ident.get("cert_org_seen"),
            "related_unscoped": list(ident.get("related_unscoped") or []),
            "cert_names": list(ident.get("cert_names_found") or []),
            "group_domains": list(ident.get("group_domains") or []),
            "cotenants_dropped": list(ident.get("cotenants_dropped") or []),
            # Names that resolve with no observable service, and records on shared infrastructure
            # that named someone else. Both feed clarify.py: the first as a question the operator
            # answers, the second so a reviewer can see WHY the estate is smaller than the DNS.
            "resolved_no_service": list(ident.get("resolved_no_service") or []),
            # A name of theirs pointing at an address with an OPEN PORT that nothing
            # attributes to the customer. Different answer from "no service", and the
            # one the operator can act on: confirm the address and it becomes a finding.
            "resolved_unattributable": list(ident.get("resolved_unattributable") or []),
            "owner_to_confirm": list(ident.get("owner_to_confirm") or []),
            "owner_cards": list(ident.get("owner_cards") or []),
            "domain_candidates": list(ident.get("domain_candidates") or []),
            "site_links": list(ident.get("site_links") or []),
            "records_unattributable": list(ident.get("records_unattributable") or []),
            "cert_siblings": list(ident.get("cert_sibling_apexes") or []),
            "excluded": (list(ident.get("exclude_apexes") or []) + list(ident.get("exclude_ips") or [])),
            "platform_operator": bool(ident.get("platform_operator")),
        }
        # REFINE provenance — record what the operator asserted so the deck can state it, the next
        # clarify round knows what was already answered, and enrichment/GEOPOL get the free-text notes.
        if a.notes or a.exclude or a.pin or a.platform_operator:
            fj["target"]["refine"] = {"notes": a.notes, "excluded": list(a.exclude),
                                      "pinned": list(a.pin), "platform_operator": bool(a.platform_operator)}
        if a.notes:
            fj["target"]["operator_notes"] = a.notes
        json.dump(fj, open(os.path.join(a.outdir,"findings.json"),"w"), indent=2, ensure_ascii=False)
        open(os.path.join(a.outdir,"findings.md"),"w").write(R.findings_md(fj))

    _ev(evt="phase", name="recon", status=("truncated" if ident.get("recon_truncated") else "ok"),
        company=_tag, ms=int((_t.time()-_ts)*1000))

    # --- BGP / ASN resilience -> NIS2 Art 21 continuity exposure (additive, non-fatal) ---
    try:
        _pg("BGP/ASN resilience + NIS2 Art 21 exposure", 56)
        import bgp_resilience as BGP
        # Tell the module whether ASN AUTODISCOVERY actually worked. If bgpview/crt.sh were
        # unreachable (container DNS down, 502), an empty ASN list means "we could not look it up",
        # NOT "this org has no routing autonomy" — the latter is a false CRITICAL in a customer deck.
        _disc_ok = bool(ident.get("asns")) or bool(ident.get("nets")) or bool(ident.get("ct_domains"))
        _bgp = BGP.assess(ident.get("asns", []), a.org or ident.get("org") or a.seed,
                          discovery_ok=_disc_ok)
        fj.setdefault("target", {})["bgp"] = _bgp
        json.dump(_bgp, open(os.path.join(a.outdir, "bgp.json"), "w"), indent=2, ensure_ascii=False)
        json.dump(fj, open(os.path.join(a.outdir, "findings.json"), "w"), indent=2, ensure_ascii=False)
        _md = ["# BGP / ASN resilience — " + str(_bgp.get("org") or ""),
               "",
               "**Homing:** %s (%s) — %s" % (_bgp.get("rag"), _bgp.get("homing_status"), _bgp.get("why")),
               "**Origin ASNs:** %s   |   **Distinct upstreams:** %d   |   **IX presence:** %d" % (
                   (", ".join("AS%d" % x for x in _bgp.get("origin_asns", [])) or "none (uses ISP ASN)"),
                   _bgp.get("homing_degree", 0), _bgp.get("ix_presence", 0)),
               "",
               "## NIS2 exposure",
               "- Control: " + _bgp["nis2"]["control"],
               "- " + _bgp["nis2"]["finding"],
               "- Fine band: essential up to EUR 10M / 2%% turnover; important up to EUR 7M / 1.4%% (group turnover).",
               "",
               "## remediation",
               ] + ["- " + r for r in _bgp.get("colt_remediation", [])]
        open(os.path.join(a.outdir, "bgp_resilience.md"), "w", encoding="utf-8").write("\n".join(_md) + "\n")
        _ev(evt="bgp", company=_tag, homing=_bgp.get("homing_status"), rag=_bgp.get("rag"),
            upstreams=_bgp.get("homing_degree"), data_ok=_bgp.get("data_ok"),
            lookup_errors=len(_bgp.get("lookup_errors") or []))
        if not _bgp.get("data_ok"):
            print("[warn] BGP resilience NOT determined (lookup failed) — reported as UNKNOWN, "
                  "no NIS2 gap claimed. Fix container DNS / retry before using this slide.",
                  file=sys.stderr)
    except Exception as _e:
        print("[warn] bgp_resilience: %s" % _e, file=sys.stderr)
    # The engine's own words are kept beside the model's: the claim check falls back to them.
    for _f in fj.get("findings") or []:
        _f.setdefault("engine_title", _f.get("title"))
        for _k in ("what", "why"):
            _f.setdefault("engine_" + _k, list(_f.get(_k) or []))
    json.dump(fj, open(os.path.join(a.outdir, "findings.json"), "w"), indent=2, ensure_ascii=False)
    # optional LLM prose polish + audit (safe: falls back to templated text on any failure)
    if os.environ.get("OPENAI_API_KEY"):
        _pg("AI enrichment: improving prose + auditing vs methodology", 62)
        # snapshot the pre-QWEN (raw templated) findings so the DELTAS deck can diff against it
        try:
            import shutil as _sh
            _sh.copyfile(os.path.join(a.outdir, "findings.json"), os.path.join(a.outdir, "findings_raw.json"))
        except Exception as e:
            print(f"[warn] findings_raw snapshot failed: {e}", file=sys.stderr)
        try:
            # NO capture_output: enrich must stream. Its PROGRESS/failover lines are useless if they
            # only appear after the step finishes — the operator needs to see "deepseek timed out,
            # switching to gemma" WHILE it happens, not in a post-mortem dump.
            _t0_enrich = time.time()     # the enrichment PHASE clock: chain + top-up share it
            r = subprocess.run(["python3", "-u", os.path.join(HERE, "enrich.py"),
                                os.path.join(a.outdir, "findings.json"), a.lang],
                               timeout=430,   # must exceed ENRICH_BUDGET_S (380) or we
                                              # kill the chain mid-answer
                               env={**os.environ, "OUTDIR": a.outdir, "DECK_LANG": a.lang,
                                    "COLT_NOTES": a.notes or "", "PYTHONUNBUFFERED": "1"})
            # (stdout/stderr already streamed straight through to the caller)
            if r.returncode != 0:
                print(f"[warn] enrich exit={r.returncode}: {r.stderr.strip()[-500:]}", file=sys.stderr)
            fj = json.load(open(os.path.join(a.outdir, "findings.json")))

            # ---- COVERAGE CONTRACT + MAP-REDUCE TOP-UP -------------------------------------
            # The single whole-estate call returns prose for whichever findings the model felt
            # like. Un-rewritten findings fall back to canned TEMPLATES text and are visually
            # indistinguishable in the deck — "AI added something to the first critical and then
            # bubkes". Measure it, and if the model under-delivered, fill the gaps with parallel
            # per-finding shards (independent sub-problems -> map-reduce is the topology the
            # research supports; see enrich_parallel.py header).
            try:
                import enrich_parallel as _MR
                _all = [f for f in (fj.get("findings") or [])
                        if isinstance(f, dict) and f.get("id")]
                _done = [f for f in _all if (f.get("what") or f.get("why")) and f.get("_enriched")]
                # a finding counts as enriched only if enrich.py marked it, or it carries prose
                # that is demonstrably not the canned template
                # COVERAGE MUST MEASURE DEPTH, NOT JUST PRESENCE. llama-4-maverick rewrote all six
                # findings — coverage 100% — but wrote 2,367 output tokens TOTAL, roughly a third of
                # what deepseek produces. Every finding was "enriched" and the deck was still thin,
                # so the top-up never fired. A finding only counts if it carries SUBSTANTIVE prose.
                def _depth(f):
                    n = len(str(f.get("what") or "")) + len(str(f.get("why") or ""))
                    for r in (f.get("rem") or []):
                        if isinstance(r, dict):
                            n += len(str(r.get("body") or "")) + len(str(r.get("title") or ""))
                        else:
                            n += len(str(r))
                    return n
                _THIN = int(os.environ.get("ENRICH_MIN_CHARS", "420"))
                _rich = [f for f in _all if f.get("_enriched") and _depth(f) >= _THIN]
                _cov0 = (len(_rich) / float(len(_all))) if _all else 1.0
                _thin_n = len([f for f in _all if f.get("_enriched") and _depth(f) < _THIN])
                if _thin_n:
                    print("[enrich] %d/%d finding(s) rewritten but THIN (<%d chars of prose) — "
                          "they will render like templates" % (_thin_n, len(_all), _THIN),
                          file=sys.stderr)
                if _all and _cov0 < float(os.environ.get("ENRICH_MIN_COVERAGE", "0.8")):
                    print("[enrich] coverage %.0f%% after the single call — topping up with "
                          "parallel shards" % (_cov0 * 100), file=sys.stderr)
                    # BOUNDED: the top-up gets what is left of the phase, never a fresh clock.
                    _dl = _MR.phase_deadline(_t0_enrich)
                    print("[enrich] top-up has %ds left of the %ds enrichment phase"
                          % (max(0, int(_dl - time.time())), _MR.wall_s()), file=sys.stderr)
                    _merged, _rep = _MR.run(fj, a.lang, deadline=_dl)
                    fj = _MR.apply(fj, _merged)
                    _cov0 = _rep["coverage"]
                    # Carry WHO WROTE IT to the auditor. On the sharded path there is no single
                    # author, so target.qwen.model cannot answer the question audit_fp has to ask.
                    if _rep.get("authors"):
                        fj.setdefault("target", {})["enrich_authors"] = list(_rep["authors"])
                    if _rep.get("deadline_hit"):
                        fj.setdefault("target", {})["enrich_truncated"] = {
                            "wall_s": _MR.wall_s(), "missing": _rep.get("missing") or []}
                        print("[warn] enrichment phase hit its %ds wall: %d finding(s) keep "
                              "template text" % (_MR.wall_s(), len(_rep.get("missing") or [])),
                              file=sys.stderr)
                fj.setdefault("target", {})["enrich_coverage"] = round(_cov0, 3)
                _ev(evt="enrich_coverage", company=fj.get("target", {}).get("company"),
                    coverage=round(_cov0, 3), findings=len(_all))
                json.dump(fj, open(os.path.join(a.outdir, "findings.json"), "w"),
                          indent=2, ensure_ascii=False)
            except Exception as _e:
                print("[warn] coverage top-up skipped: %s" % type(_e).__name__, file=sys.stderr)
        except subprocess.TimeoutExpired:
            print("[warn] enrich TIMED OUT (430s subprocess kill) — kept templated text", file=sys.stderr)
        except Exception as e:
            print(f"[warn] enrich skipped: {e}", file=sys.stderr)

    # CHECKED BEFORE ANY SLIDE IS DRAWN, so that all decks come from one list. First the code compares
    # what the models wrote with the evidence, then a model that did not write it (and the judge) looks
    # for servers of strangers. It used to run after the decks, and only one of the five was rebuilt.
    try:
        import claims as _CL2
        _gone = _CL2.check(fj)
        json.dump(fj, open(os.path.join(a.outdir, "findings.json"), "w"), indent=2, ensure_ascii=False)
        print("[auto] claim check: %d sentence(s) removed that the evidence does not carry%s"
              % (len(_gone), "".join("; %s: %s" % (g["id"], g["why"]) for g in _gone[:6])), file=sys.stderr)
        _ev(evt="claim_check", company=_tag, removed=len(_gone))
    except Exception as _e:
        print("[warn] claim check: %s: %s" % (type(_e).__name__, _e), file=sys.stderr)
    _pg("Auditing findings for false positives (independent model)", 88)
    fj = _audit(a.outdir, fj, _tag, _ev, _pg)
    # A server the audit took out of the findings leaves the radar slide too: two slides must not disagree.
    _left = {h for f in fj.get("findings") or [] for h in f.get("hosts") or []}
    for _r in (fj.get("radar") or {}).get("rows") or []:
        _r["hosts"], _r["maybe"] = ([h for h in _r.get(k) or [] if h in _left] for k in ("hosts", "maybe"))
    if fj.get("radar"):
        fj["radar"]["rows"] = [r for r in fj["radar"].get("rows") or [] if r["hosts"]]
    try:
        import clouds
        clouds.after_audit(fj)
    except Exception as _e:
        print("[warn] clouds: %s: %s" % (type(_e).__name__, _e), file=sys.stderr)
    # AI attack agents (ARTEX): in every report, and after the audit, so it names only what the report still names.
    try:
        import agents
        fj["agents"] = agents.block(fj)
        import attacked
        fj["attacked"] = attacked.signs(fj)
        import duties                       # a law stands on a finding only where it applies: in the country of the report, or where the server stands
        _cc = str((fj.get("identity") or {}).get("seed_country") or ident.get("seed_country") or "").upper()
        for _f in list(fj.get("findings") or []) + list(((fj.get("target") or {}).get("owned") or {}).get("owner_cards") or []):
            if _cc and isinstance(_f.get("refs"), list):
                _f["refs"] = [x for x in _f["refs"] if duties.fits(x, [_cc] + [str(o.get("cc") or "").upper() for o in _f.get("observed") or []])]
    except Exception as _e:
        print("[warn] AI attack agents: %s: %s" % (type(_e).__name__, _e), file=sys.stderr)
    with open(os.path.join(a.outdir, "findings.json"), "w", encoding="utf-8") as _fh:
        json.dump(fj, _fh, ensure_ascii=False, indent=2)

    co = a.company or fj["target"]["company"]
    safe = "".join(c if c.isalnum() or c in ".-" else "_" for c in co)

    _pg("Building the decks (Herkos Findings / C-BIQ / GEOPOL / Quantum Readiness)", 91)
    # 2) DERIVE cbiq + geopol (deterministic — no LLM)
    cj = derive_cbiq(fj, ident); gj = derive_geopol(fj, ident)
    json.dump(cj, open(os.path.join(a.outdir,"cbiq.json"),"w"), indent=2, ensure_ascii=False)
    json.dump(gj, open(os.path.join(a.outdir,"geopol.json"),"w"), indent=2, ensure_ascii=False)
    # REPORT 5: PKI, crypto exposure and quantum readiness. Passive, deterministic, from the TLS/SSH
    # fields of the owned hosts recon already fetched (fj["crypto_services"]). Writes quantum.json,
    # quantum_cbom.json (CycloneDX 1.6) and quantum_findings.csv. An addition: a fault here is
    # printed and never costs the customer Reports 1-4.
    _r5_ok = False
    try:
        from report5 import build as _r5
        print(_r5.summary_line(_r5.write(a.outdir, fj, prefix=safe)), file=sys.stderr)
        _r5_ok = True
    except Exception as _e:
        print("[warn] report5 skipped: %s: %s" % (type(_e).__name__, _e), file=sys.stderr)

    # 3) build all 3 decks
    _L = _suffix(a.lang)
    d1=os.path.join(a.outdir,f"{safe}_Herkos_Findings{_L}.pptx")
    d2=os.path.join(a.outdir,f"{safe}_C-BIQ{_L}.pptx")
    d3=os.path.join(a.outdir,f"{safe}_GEOPOL{_L}.pptx")
    # DE: translate the engine's own deterministic English (finding titles, controls, bucket
    # names) BEFORE the decks render. LLM prose is already German (enrich.py); deck chrome is done
    # by deck_i18n.js. All three streams read the SAME committed dictionary, so terms never diverge.
    if _doc_lang(a.lang) != "en":
        try:
            sys.path.insert(0, os.path.join(HERE, "i18n"))
            import i18n as _I18N
            for _f in ("findings.json", "cbiq.json", "geopol.json"):
                _I18N.translate_file(os.path.join(a.outdir, _f), _doc_lang(a.lang))
            _pg("Document language: %s — translating engine prose" % _doc_lang(a.lang).upper(), 89)
        except Exception as _e:
            print(f"[warn] i18n pass: {_e}", file=sys.stderr)

    # FIT THE TEXT TO THE BOX — LAST, after enrichment AND after translation.
    #
    # The budgets used to be applied only where the MODEL's prose was merged, so any finding it did
    # not rewrite went in with the engine's own TEMPLATES text — which is 3-4x the box (ot_exposed
    # 1069 chars into a 258-char `why`), and German adds ~30% on top. That is why the delivered
    # bottomline.com deck still had 28 boxes ending in an ellipsis. Text is final HERE, so the
    # budget belongs HERE; every producer upstream is then just being tidy, not load-bearing.
    # RE-READ FROM DISK. `translate_file` rewrote findings.json in place, so the in-memory `fj` is
    # the PRE-translation copy — fitting that and dumping it would silently throw the German away.
    _fpath = os.path.join(a.outdir, "findings.json")
    try:
        sys.path.insert(0, HERE)
        import enrich as _EN
        _fj = json.load(open(_fpath, encoding="utf-8"))
        _fitn = _EN.fit_for_deck(_fj)
        if _fitn:
            print("[auto] deck fit: %d field(s) trimmed to the slide box (whole sentences only)"
                  % _fitn, file=sys.stderr)
            json.dump(_fj, open(_fpath, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    except Exception as _e:
        print("[warn] deck fit skipped: %s: %s" % (type(_e).__name__, _e), file=sys.stderr)

    # The same findings for machines: JSON and CSV. Read from disk: this is the text the slides show.
    try:
        import findings_export as _FE
        with open(_fpath, encoding="utf-8") as _fh:
            _FE.write(a.outdir, safe + "_Herkos", json.load(_fh))
    except Exception as _e:
        print("[warn] findings export: %s: %s" % (type(_e).__name__, _e), file=sys.stderr)

    ok1=_node_build("build_findings_deck.js", os.path.join(a.outdir,"findings.json"), d1, a.lang)
    ok2=_node_build("build_cbiq_deck.js",     os.path.join(a.outdir,"cbiq.json"),     d2, a.lang)
    ok3=_node_build("build_geopol_deck.js",   os.path.join(a.outdir,"geopol.json"),   d3, a.lang)
    # REPORT 5 deck: Crypto Exposure and Quantum Readiness. English layout for now (deck_i18n
    # translates the strings it knows); built from quantum.json only, never from model prose.
    d6=os.path.join(a.outdir,f"{safe}_Quantum_Readiness{_L}.pptx")
    ok6=bool(_r5_ok) and _node_build("build_quantum_deck.js", os.path.join(a.outdir,"quantum.json"), d6, a.lang)

    # 3b) 4th deck — DELTAS (raw scan vs QWEN pursuit) — only when QWEN actually ran
    d4=os.path.join(a.outdir,f"{safe}_DELTAS{_L}.pptx")
    ok4=False
    if fj.get("target",{}).get("qwen",{}).get("status")=="ok":
        _pg("Building DELTAS deck (raw scan vs QWEN pursuit)", 97)
        raw_fp=os.path.join(a.outdir,"findings_raw.json")
        r=subprocess.run(["node", os.path.join(HERE,"build_deltas_deck.js"),
                          raw_fp, os.path.join(a.outdir,"findings.json"), d4,
                          os.path.join(a.outdir,"cbiq.json"), os.path.join(a.outdir,"geopol.json")],
                         capture_output=True, text=True,
                         env=dict(os.environ, DECK_LANG=_doc_lang(a.lang)))
        ok4=(r.returncode==0)
        if not ok4: print(f"[warn] build_deltas_deck.js: {r.stderr.strip()[:300]}", file=sys.stderr)

    # 3d) 5th deliverable — the bespoke animated GEOPOL HTML (Scene 01/02 authored by a DO model into
    # the fixed animated shell). Non-fatal: an HTML failure must never sink the decks.
    d5=os.path.join(a.outdir,f"{safe}_GEOPOL_Animated{_L}.html")
    ok5=False
    try:
        _pg("Authoring the animated GEOPOL report (HTML artifact)", 97)
        r=subprocess.run([sys.executable, os.path.join(HERE,"author_geopol.py"),
                          os.path.join(a.outdir,"findings.json"),
                          os.path.join(a.outdir,"geopol.json"), d5, "--company", co],
                         capture_output=True, text=True,
                         env=dict(os.environ, OUTDIR=a.outdir,
                                  DECK_LANG=_doc_lang(a.lang)))
        ok5=(r.returncode==0 and os.path.exists(d5))
        if not ok5: print(f"[warn] author_geopol.py: {(r.stderr or '').strip()[:300]}", file=sys.stderr)
    except Exception as _e:
        print(f"[warn] GEOPOL HTML: {_e}", file=sys.stderr)

    # CLARIFY (post-run, jobhuntwow gap->answer model): deliver the artifacts FIRST, then surface
    # what recon could NOT resolve as machine-actionable questions. The web /refine endpoint turns
    # the operator's answers into the override flags above and re-runs — the sanctioned way scope
    # changes while keeping the zero-false-positive ownership gate intact.
    try:
        import clarify as _CLAR
        _clar = _CLAR.build(fj)
        json.dump(_clar, open(os.path.join(a.outdir, "clarify.json"), "w"),
                  indent=2, ensure_ascii=False)
        _ev(evt="clarify", company=_tag, questions=len(_clar.get("questions") or []),
            excluded_related=_clar.get("summary", {}).get("excluded_related", 0))
    except Exception as _e:
        print(f"[warn] clarify: {_e}", file=sys.stderr)

    s=fj["summary"]
    if fj.get("target",{}).get("qa_note"): print(fj["target"]["qa_note"])
    q = fj.get("target", {}).get("qwen", {}) or {}
    # On a large estate the whole-estate call is skipped and parallel shards write the prose
    # (microsoft.com, 28 Dec 2026: 16 of 16 findings written by four models, reported "not used").
    _authors = [str(m) for m in fj.get("target", {}).get("enrich_authors") or []]
    _ms = int((_t.time()-_t0)*1000)
    _ev(evt="assess_done", company=co, lang=a.lang, crit=s["critical"], high=s["high"], med=s["medium"], low=s["low"],
        decks=sum(1 for x in (ok1, ok2, ok3, ok6) if x), qwen_used=bool(q.get("status") == "ok" or _authors),
        qwen_model=q.get("model") or (", ".join(_authors) or None), qwen_cost_usd=q.get("cost_usd", 0), total_ms=_ms)
    # --- persistent cost ledger (survives Loki retention) + lifetime snapshot for Grafana ---
    try:
        import cost_ledger as _CL
        _tot = _CL.record(company=co, cost_usd=q.get("cost_usd", 0),
                          tokens_in=q.get("tokens_in", 0), tokens_out=q.get("tokens_out", 0),
                          model=q.get("model"), crit=s["critical"], high=s["high"],
                          med=s["medium"], low=s["low"], total_ms=_ms,
                          user=os.environ.get("COLT_USER"), source=os.environ.get("SERVICE", "bot"))
        if _tot:
            # cumulative values -> a single snapshot line lets Grafana show TRUE lifetime totals
            # (last_over_time) no matter how much history Loki has already aged out.
            _ev(evt="cost_snapshot", ledger=_CL.LEDGER, **_tot)
    except Exception as _e:
        print(f"[warn] cost ledger: {_e}", file=sys.stderr)
    _pg("AI enrichment: " + (f"{q.get('status')} - {q.get('model')} - {q.get('tokens_in',0)+q.get('tokens_out',0)} tok - ~${q.get('cost_usd',0):.4f}" if q.get("status") == "ok"
                              else "used - " + ", ".join(_authors) if _authors else "not used"), 99)
    # Who did what, each by name. Until 2 Jan 2027 this line named only the writers, and the owner asked why the auditor and the judge were not used.
    _au = (fj.get("target") or {}).get("audit") or {}
    print("[models] writers: %s | auditor (never the writer): %s | judge: %s" % (", ".join(_authors) or "none", _au.get("by") or "no answer", "typesafe-jev" if "jev" in str(_au).lower() else "no answer"))
    print("==== ASSESSMENT COMPLETE ====")
    print(f"Company: {co}   scope: {fj['target']['scope']}")
    print(f"Findings: CRIT {s['critical']} · HIGH {s['high']} · MED {s['medium']} · LOW {s['low']}  (IPs {s['unique_ips']}, dropped {s.get('dropped_false_positives',0)} FP)")
    print("C-BIQ: %s, %d of %d simulated years without a loss" % ("own numbers of the company" if cj["known"] else "no published numbers, parts of a year's income", round(cj["year"]["none"] * cj["runs"] / 100), cj["runs"]))
    print(f"Threat actors (GEOPOL): {len(gj['actors'])}")
    print("DECKS:")
    _decks=[(ok1,d1),(ok2,d2),(ok3,d3)]
    if _r5_ok: _decks.append((ok6,d6))      # Report 5: quantum readiness
    if fj.get("target",{}).get("qwen",{}).get("status")=="ok": _decks.append((ok4,d4))
    if ok5: _decks.append((ok5,d5))          # the combined HTML report (5th deliverable)
    for ok,p in _decks: print(("  OK  " if ok else "  FAIL")+p)

if __name__ == "__main__":
    # OBSERVABILITY GAP (found on the Yamaha crash): an unhandled exception killed the engine before
    # `assess_done` was ever emitted, so Grafana showed "11 requested / 1 completed" and NOTHING about
    # WHY. A crash must be as visible as a success. Emit a structured error event, then re-raise so
    # the exit code and traceback still reach the caller/logs unchanged.
    try:
        main()
    except SystemExit:
        raise
    except BaseException as _e:
        import traceback as _tb, time as _t
        _co = "?"
        try:
            for _i, _a in enumerate(sys.argv):
                if _a == "--seed" and _i + 1 < len(sys.argv): _co = sys.argv[_i + 1]
        except Exception:
            pass
        # A REFUSAL IS NOT A CRASH. `ScopeRefused` means the request was understood and deliberately
        # declined (e.g. seeding a public suffix like gov.ru). Rendering it as `assess_error` with a
        # traceback and a red "assessment failed" tells the operator the tool broke, when in fact it
        # protected them from a deck full of strangers' infrastructure. Say so, give the next step,
        # and exit with a DISTINCT code so the web app can style it as guidance.
        if type(_e).__name__ == "ScopeRefused":
            _r = {"evt": "assess_refused", "company": _co, "code": getattr(_e, "code", "refused"),
                  "reason": getattr(_e, "reason", str(_e)), "hint": getattr(_e, "hint", ""),
                  "ts": _t.time(), "user": os.environ.get("COLT_USER", ""),
                  "bot": os.environ.get("SERVICE", "engine"),
                  "service": os.environ.get("SERVICE", "engine")}
            print(json.dumps(_r), flush=True)
            try:
                with open(os.environ.get("EVENTS_LOG", "/var/log/colt/events.log"), "a") as _fh:
                    _fh.write(json.dumps(_r) + "\n")
            except Exception:
                pass
            print("NOT ASSESSED: %s" % _r["reason"], flush=True)
            if _r["hint"]:
                print("WHAT TO DO: %s" % _r["hint"], flush=True)
            print("PROGRESS: [100%%] NOT ASSESSED — %s" % _r["reason"][:150], flush=True)
            raise SystemExit(4)                 # 4 = declined on purpose, not a failure

        _rec = {"evt": "assess_error", "company": _co, "error": type(_e).__name__,
                "message": str(_e)[:300], "ts": _t.time(),
                "bot": os.environ.get("SERVICE", "engine"),
                "service": os.environ.get("SERVICE", "engine"),
                "where": (_tb.format_tb(_e.__traceback__)[-1].strip()[:200] if _e.__traceback__ else "?")}
        print(json.dumps(_rec), flush=True)                 # -> SSE stream / telegram
        try:                                                # -> events.log -> promtail -> Loki
            with open(os.environ.get("EVENTS_LOG", "/var/log/colt/events.log"), "a") as _fh:
                _fh.write(json.dumps(_rec) + "\n")
        except Exception:
            pass
        print("PROGRESS: [100%%] FAILED — %s: %s" % (type(_e).__name__, str(_e)[:160]), flush=True)
        raise

"""Report 5 entry point. build() is pure; write() puts three files beside findings.json.

    quantum.json          the report (findings, pillars, score, cover numbers, clock, unknowns)
    quantum_cbom.json     CycloneDX 1.6 CBOM
    quantum_findings.csv  one row per finding, for ticketing / CMDB

INPUT is `fj["crypto_services"]`, written by shodan_recon.run() from the hosts that passed the
ownership gate (spec principle 3), so no neighbour's server can enter Report 5.

    python -m report5.build <outdir>      # rebuild from an existing findings.json
"""
import datetime
import json
import os
import re as _re
import sys

import duties
import places

from . import checks as C
from . import export as X
from . import rules as R
from . import score as S

VERSION = "r5-1.0"


def clock(findings, today, cc=""):
    """Section 1 as data: every deadline from today on, with the customer's own count pinned."""
    out = []
    for key, d in sorted(R.DEADLINES.items(), key=lambda kv: kv[1]["date"]):
        if d["date"] < today or not duties.fits(d["label"], [cc]) or (key == "eu_2030" and cc and cc not in places.EU):
            continue
        n = sum(1 for f in findings if (f.get("deadline") or {}).get("date") == d["date"].isoformat()
                and f.get("scored", True))
        out.append({"key": key, "date": d["date"].isoformat(), "label": d["label"] if not cc or cc in places.EU else d["label"].replace("; EU target", ""), "findings": n})
    return out


def estate(services, today):
    """Slide 4: the certificate estate, counted per DISTINCT leaf certificate."""
    certs = {}
    for s in services:
        c = s.get("cert") or {}
        if c.get("sha256"):
            certs.setdefault(c["sha256"], c)
    keys, issuers, validity = {}, {}, {"<= 100 days": 0, "101-200 days": 0, "201-398 days": 0,
                                      "> 398 days": 0, "unknown": 0}
    for c in certs.values():
        t, b = str(c.get("key_type") or "?").upper(), c.get("key_bits")
        k = ("ECDSA P-%s" % b) if t in ("EC", "ECDSA") else ("%s-%s" % (t, b) if b else t)
        keys[k] = keys.get(k, 0) + 1
        iss = c.get("issuer") or "unknown"
        issuers[iss] = issuers.get(iss, 0) + 1
        try:
            d = (datetime.date.fromisoformat(c["expires"]) - datetime.date.fromisoformat(c["issued"])).days
            band = ("<= 100 days" if d <= 100 else "101-200 days" if d <= 200
                    else "201-398 days" if d <= 398 else "> 398 days")
        except Exception:
            band = "unknown"
        validity[band] += 1
    top = lambda d, n: [{"name": k, "count": v} for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:n]]
    return {"certificates": len(certs), "key_types": top(keys, 8), "issuers": top(issuers, 6),
            "validity": [{"name": k, "count": v} for k, v in validity.items() if v]}


def _kind(s):
    h = " ".join(s.get("hostnames") or []) + " " + str(s.get("title") or "")
    if s.get("ssh"):
        return "SSH"
    if C_RE["vpn"].search(h + " " + str(s.get("product") or "")):
        return "VPN portal"
    if C_RE["api"].search(h):
        return "API"
    if C_RE["mail"].search(h) or s.get("port") in (25, 465, 587, 993, 995):
        return "Mail"
    return "Web"


C_RE = {"vpn": _re.compile(r"(?i)vpn|globalprotect|fortinet|pulse|citrix|anyconnect"),
        "api": _re.compile(r"(?i)(^|[.\-])api([.\-0-9]|$)"),
        "mail": _re.compile(r"(?i)(^|[.\-])(mail|smtp|imap|owa|webmail|autodiscover)([.\-]|$)")}
STATUSES = ("hybrid PQ", "classical only", "no TLS 1.3", "not tested")


def transport_grid(services):
    """Slide 5: every service by kind and post-quantum status."""
    grid = {}
    for s in services:
        if s.get("ssh"):
            st = {True: "hybrid PQ", False: "classical only", None: "not tested"}[C.has_pq_ssh(s)]
        else:
            t = s.get("tls") or {}
            if t.get("versions_tested") and "TLSv1.3" not in (t.get("versions") or []):
                st = "no TLS 1.3"
            else:
                st = {True: "hybrid PQ", False: "classical only", None: "not tested"}[C.has_pq_tls(s)]
        row = grid.setdefault(_kind(s), {k: 0 for k in STATUSES})
        row[st] += 1
    return [{"kind": k, **v} for k, v in sorted(grid.items())]


def compliance(findings, cc=""):
    """Slide 7: each regulation's worst severity among the findings that cite it -> red/amber/green."""
    order = {k: i for i, k in enumerate(R.SEVERITIES)}
    worst = {}
    for f in findings:
        if not f.get("scored", True):
            continue
        for r in f["regulation"]:
            if r not in worst or order[f["severity"]] < order[worst[r]]:
                worst[r] = f["severity"]
    rag = lambda sev: "red" if sev in ("critical", "high") else "amber" if sev == "medium" else "green"
    row = lambda name, label: {"regulation": name, "worst": worst.get(label), "rag": rag(worst.get(label)) if label in worst else "green",      # noqa: E731
                               "findings": sum(1 for f in findings if label in f["regulation"] and f.get("scored", True))}
    # The laws of THIS country first, then the European ones where they apply, then the worldwide rules (duties.py, one home).
    return [row(n, R.REG["nis2_h"]) for n in duties.CRYPTO.get(cc, ())] + [row(label, label) for label in R.REG.values() if duties.fits(label, [cc])]


def by_check(findings):
    out = {}
    for f in findings:
        o = out.setdefault(f["check"], {"check": f["check"], "title": f["title"], "count": 0,
                                        "worst": f["severity"]})
        o["count"] += 1
        if R.SEVERITIES.index(f["severity"]) < R.SEVERITIES.index(o["worst"]):
            o["worst"] = f["severity"]
    return sorted(out.values(), key=lambda o: (R.SEVERITIES.index(o["worst"]), -o["count"]))


def top10(findings):
    """Slide 3: sorted by deadline then severity (spec 8), then sensitive services first."""
    order = {k: i for i, k in enumerate(R.SEVERITIES)}
    pick = [f for f in findings if f.get("scored", True) and f["severity"] in ("critical", "high", "medium")]
    pick.sort(key=lambda f: (order[f["severity"]], not f["asset"].get("sensitive"),
                             (f["deadline"] or {}).get("date") or "9999"))
    return pick[:10]


def build(fj, services=None, now=None):
    today = now or datetime.date.today()
    svcs = list(services if services is not None else (fj or {}).get("crypto_services") or [])
    findings = C.run(svcs, today)
    pills = S.pillars(findings, len(svcs))
    tot = S.total(pills)
    tgt = (fj or {}).get("target") or {}
    cc = str(((fj or {}).get("identity") or {}).get("seed_country") or tgt.get("country") or "").upper()
    cc = cc if len(cc) == 2 and places.name(cc) else ""
    return {
        "version": VERSION, "generated": today.isoformat(),
        "title": "Crypto Exposure and Quantum Readiness",
        "target": {k: tgt.get(k) for k in ("company", "country", "scope", "date")},
        "mode": "passive",
        "services": len(svcs),
        "score": tot, "grade": S.grade(tot) if tot is not None else None,
        "pillars": pills,
        "pillars_not_measured": sorted(k for k, p in pills.items() if not p["measured"]),
        "cover": S.headline(findings, svcs),
        "findings": [dict(f, regulation=[r for r in f["regulation"] if duties.fits(r, [cc])]) for f in findings],
        "by_check": by_check(findings),
        "top10": top10(findings),
        "estate": estate(svcs, today),
        "transport_grid": transport_grid(svcs),
        "compliance": compliance(findings, cc),
        "law_unknown": bool(cc) and cc not in places.EU and cc not in duties.CRYPTO,
        "effort": S.effort(findings),
        "clock": clock(findings, today, cc),
        "unknowns": C.unknowns(svcs),
        "not_yet_checked": C.NOT_YET,
        "not_visible": [{"area": a, "question": q} for a, q in R.NOT_VISIBLE],
        # Spec 6.3: no euro figure without the customer's data values or the C-BIQ sector table
        # wired to this report. Absent, never zero (an invented number is worse than none).
        "euro": None,
    }


def names(prefix=None):
    """The two customer files. With a prefix they carry the company name and are what the web app
    offers for download (`*_Quantum_CBOM.json`, `*_Quantum_Findings.csv`, ONE HOME for the suffix)."""
    if prefix:
        return prefix + CBOM_SUFFIX, prefix + CSV_SUFFIX
    return "quantum_cbom.json", "quantum_findings.csv"


CBOM_SUFFIX = "_Quantum_CBOM.json"
CSV_SUFFIX = "_Quantum_Findings.csv"


def write(outdir, fj, now=None, prefix=None):
    """Build and write quantum.json plus the CBOM and CSV. Returns the report."""
    rep = build(fj, now=now)
    svcs = (fj or {}).get("crypto_services") or []
    cbom_name, csv_name = names(prefix)
    _atomic(os.path.join(outdir, "quantum.json"), json.dumps(rep, indent=2, ensure_ascii=False, default=str))
    _atomic(os.path.join(outdir, cbom_name),
            json.dumps(X.cbom(rep["target"].get("company"), svcs, rep["generated"]), indent=2,
                       ensure_ascii=False, default=str))
    _atomic(os.path.join(outdir, csv_name), X.findings_csv(rep["findings"]))
    return rep


def _atomic(path, text):
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def summary_line(rep):
    c = rep["cover"]
    return ("[report5] %d service(s) - score %s/%s - %d cert(s) break before %s - %d sensitive "
            "service(s) open to harvest-now - %d finding(s)%s"
            % (rep["services"], rep["score"] if rep["score"] is not None else "n/a", rep["grade"] or "-",
               c["certs_breaking"], c["certs_break_before"], c["hndl_sensitive_services"],
               len(rep["findings"]),
               ("; not measured: " + ", ".join(rep["pillars_not_measured"])) if rep["pillars_not_measured"] else ""))


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    fj = json.load(open(os.path.join(d, "findings.json"), encoding="utf-8"))
    print(summary_line(write(d, fj)))

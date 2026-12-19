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
import sys

from . import checks as C
from . import export as X
from . import rules as R
from . import score as S

VERSION = "r5-1.0"


def clock(findings, today):
    """Section 1 as data: every deadline from today on, with the customer's own count pinned."""
    out = []
    for key, d in sorted(R.DEADLINES.items(), key=lambda kv: kv[1]["date"]):
        if d["date"] < today:
            continue
        n = sum(1 for f in findings if (f.get("deadline") or {}).get("date") == d["date"].isoformat()
                and f.get("scored", True))
        out.append({"key": key, "date": d["date"].isoformat(), "label": d["label"], "findings": n})
    return out


def build(fj, services=None, now=None):
    today = now or datetime.date.today()
    svcs = list(services if services is not None else (fj or {}).get("crypto_services") or [])
    findings = C.run(svcs, today)
    pills = S.pillars(findings, len(svcs))
    tot = S.total(pills)
    tgt = (fj or {}).get("target") or {}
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
        "findings": findings,
        "effort": S.effort(findings),
        "clock": clock(findings, today),
        "unknowns": C.unknowns(svcs),
        "not_yet_checked": C.NOT_YET,
        "not_visible": [{"area": a, "question": q} for a, q in R.NOT_VISIBLE],
        # Spec 6.3: no euro figure without the customer's data values or the C-BIQ sector table
        # wired to this report. Absent, never zero (an invented number is worse than none).
        "euro": None,
    }


def write(outdir, fj, now=None):
    """Build and write the three files. Returns the report. Raises only on a write fault."""
    rep = build(fj, now=now)
    svcs = (fj or {}).get("crypto_services") or []
    _atomic(os.path.join(outdir, "quantum.json"), json.dumps(rep, indent=2, ensure_ascii=False, default=str))
    _atomic(os.path.join(outdir, "quantum_cbom.json"),
            json.dumps(X.cbom(rep["target"].get("company"), svcs, rep["generated"]), indent=2,
                       ensure_ascii=False, default=str))
    _atomic(os.path.join(outdir, "quantum_findings.csv"), X.findings_csv(rep["findings"]))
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

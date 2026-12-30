"""Quantum Readiness Score, grade and the three cover numbers (spec section 6). Deterministic.

A PILLAR WITH NO CHECK THAT RAN IS NOT A PERFECT PILLAR. "Automation readiness" is driven by C05
(CT renewal history), which this build does not run yet. Scoring it 100 because nothing was found
would be a check reporting its own blindness as a finding (class 1). It is reported as
`measured: false` and the remaining weights are renormalised, and the cover says so.
"""
from . import checks as C
from . import rules as R

# Which pillars have at least one implemented check. DERIVED from the catalogue and the checks that
# actually run, never typed (class 35).
_RUNNING = {fn.__name__.split("_")[0].upper() for fn in C.ALL}
MEASURED = {p for p in R.PILLARS
            if any(m["pillar"] == p and cid in _RUNNING for cid, m in R.CHECKS.items())}


def grade(score):
    for floor, g in R.GRADES:
        if score >= floor:
            return g
    return "E"


def pillars(findings, n_services):
    n = max(1, int(n_services or 0))
    out = {}
    for key, meta in R.PILLARS.items():
        pen = sum(R.PENALTY[f["severity"]] for f in findings
                  if f["pillar"] == key and f.get("scored", True))
        if key not in MEASURED or not n_services:        # no service seen = nothing to grade, not an A (30 Dec 2026)
            out[key] = {"label": meta["label"], "weight": meta["weight"], "score": None,
                        "measured": False, "penalty": 0}
            continue
        out[key] = {"label": meta["label"], "weight": meta["weight"], "measured": True,
                    "penalty": pen, "score": int(round(max(0.0, 100.0 - pen / n * R.SCALE)))}
    return out


def total(pills):
    w = sum(p["weight"] for p in pills.values() if p["measured"])
    if not w:
        return None
    return int(round(sum(p["score"] * p["weight"] for p in pills.values() if p["measured"]) / w))


def headline(findings, services):
    """The three cover numbers. Counts are of distinct certificates / services, never of findings."""
    breaking = {f["evidence"].get("leaf_sha256") or (f["asset"]["ip"], f["asset"]["port"])
                for f in findings if f["check"] in ("C01", "C06", "C07")
                and (f["check"] != "C01" or (f["deadline"] and f["deadline"]["date"] < R.COVER_CUTOFF.isoformat()))}
    hndl = set()
    for s in services:
        if not s.get("sensitive") and not s.get("ssh"):
            continue
        no_pq = (C.has_pq_ssh(s) is False if s.get("ssh") else
                 ("TLSv1.3" not in ((s.get("tls") or {}).get("versions") or [])
                  and (s.get("tls") or {}).get("versions_tested"))
                 or C.has_pq_tls(s) is False)
        if no_pq:
            hndl.add((s.get("ip"), s.get("port")))
    return {"certs_break_before": R.COVER_CUTOFF.isoformat(), "certs_breaking": len(breaking),
            "hndl_sensitive_services": len(hndl)}


def effort(findings):
    """First sizing for a PKI project manager: work items by effort band (spec 6.3). No euro rate
    is applied here, because a rate we did not measure would be invented."""
    out = {"S": 0, "M": 0, "L": 0}
    for f in findings:
        if f.get("scored", True):
            out[f["effort"]] = out.get(f["effort"], 0) + 1
    return out

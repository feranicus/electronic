"""findings_export.py - the findings of one run for machines: JSON and CSV, for a security team's own tools.

<company>_Findings.json   schema "herkos.findings/1": one object for each finding, with its proof
<company>_Findings.csv    one line for each address and port, opens in Excel, for tickets

Only the fields below leave. findings.json itself holds what our engine needs inside (scope work, audit, models) and is never
offered. The text in a CSV cell can come from a stranger's server: a cell that Excel would run as a formula gets a leading '.
"""
import csv
import io
import json
import os

SCHEMA = "herkos.findings/1"
COLS = ("id", "severity", "title", "country", "address", "port", "service", "last_seen", "proof", "proof_text", "fix", "references", "company", "report_date")
STATES = {"tested": "The scanner tested this flaw on the server and it answered as open",
          "version": "The server shows a version that is affected; it was not tested",
          "observed": "The condition itself was seen",
          "visible": "The service is visible; that alone does not prove a flaw"}


def _plain(v):
    """A step of the repair is {"tag", "title", "body"}. The tag is ours and goes nowhere; the customer gets one sentence, never program text."""
    if isinstance(v, dict):
        return ": ".join(str(v[k]).strip() for k in ("title", "body") if str(v.get(k) or "").strip())
    return str(v)


def _list(x):
    return [y for y in (_plain(v) for v in x if v) if y.strip()] if isinstance(x, (list, tuple)) else [str(x)] if x else []


def document(fj):
    t, out = fj.get("target") or {}, []
    for f in fj.get("findings") or []:
        p = f.get("proof") or {}
        out.append({"id": f.get("id"), "severity": f.get("sev"), "kind": f.get("ft"), "country": f.get("country") or "", "title": f.get("title"),
                    "proof": {"state": p.get("state") or "", "meaning": STATES.get(p.get("state"), ""), "sources": _list(p.get("sources")),
                              "last_seen": p.get("last") or "", "oldest_seen": p.get("first") or "", "owner": _list(p.get("owner"))},
                    "observed": [{k: o.get(k) for k in ("address", "port", "service", "last_seen", "state", "cc")} for o in f.get("observed") or []],
                    "evidence": _list(f.get("evidence_all") or f.get("evidence")), "hosts": _list(f.get("hosts")),
                    "what": _list(f.get("what")), "why": _list(f.get("why")), "fix": _list(f.get("rem")), "references": _list(f.get("refs"))})
    s, ask = fj.get("summary") or {}, (t.get("owned") or {}).get("owner_cards") or []
    look = fj.get("outlook") or {}
    return {"schema": SCHEMA, "company": t.get("company"), "report_date": t.get("date"), "scope": t.get("scope"),
            "method": "Public sources and the public website. No scan, no login, no attack.",
            "counts": {k: s.get(k) or 0 for k in ("critical", "high", "medium", "low")}, "complete": not s.get("partial_estate"), "findings": out,
            "doors_to_check_first": [{k: x.get(k) for k in ("product", "hosts", "countries", "tier", "evidence", "against", "owner", "proves", "clears")} for x in look.get("doors") or []],
            "ai_attack_agents": [{k: x.get(k) for k in ("step", "name", "does", "hosts", "findings", "spot", "protect")} for x in (fj.get("agents") or {}).get("rows") or []],
            "cloud": {"providers": [{k: x.get(k) for k in ("name", "kind", "countries", "regions", "services", "names", "hosts")} for x in (fj.get("cloud") or {}).get("rows") or []],
                      "dead_names": [dict({k: x.get(k) for k in ("name", "to", "service")}, provider=x.get("provider_name"), others_can_order_it=bool(x.get("free"))) for x in (fj.get("cloud") or {}).get("gone") or []],
                      "online_services": [{k: x.get(k) for k in ("group", "name", "how")} for x in (fj.get("cloud") or {}).get("services") or []],
                      "pages_load_from": [{k: x.get(k) for k in ("name", "provider", "service", "on")} for x in (fj.get("cloud") or {}).get("loads") or []],
                      "microsoft_organisation": (fj.get("cloud") or {}).get("tenant") or {},
                      "through_suppliers": [{k: x.get(k) for k in ("supplier", "provider", "names")} for x in (fj.get("cloud") or {}).get("through") or []]},
            "changes": [{k: x.get(k) for k in ("host", "cc", "kind", "what", "day")} for x in (look.get("history") or {}).get("rows") or []],
            "lookalike_names": [{k: x.get(k) for k in ("name", "ip", "mail", "parked")} for x in (look.get("lookalikes") or {}).get("rows") or []],
            "leaks": {"sources": [{k: x.get(k) for k in ("name", "url", "asof")} for x in (fj.get("leaks") or {}).get("sources") or []],
                      "hits": [{k: x.get(k) for k in ("kind", "how", "title", "by", "day", "url")} for x in (fj.get("leaks") or {}).get("hits") or []]},
            "owner_to_confirm": [{"id": a.get("id"), "severity_if_yours": a.get("sev"), "kind": a.get("ft"), "country": a.get("country") or "", "title": a.get("title"), "evidence": _list(a.get("evidence_all")),
                                  "why": _list(a.get("why")), "fix": _list(a.get("rem"))} for a in ask]}


def _cell(v):
    v = " ".join(str(v if v is not None else "").split())
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


def table(doc):
    fh = io.StringIO()
    w = csv.writer(fh, lineterminator="\r\n")
    w.writerow(COLS)
    for f in doc["findings"]:
        base = {"id": f["id"], "severity": f["severity"], "title": f["title"], "fix": " | ".join(f["fix"]), "references": " | ".join(f["references"]), "company": doc["company"],
                "report_date": doc["report_date"]}
        rows = f["observed"] or [{"address": h, "last_seen": f["proof"]["last_seen"], "state": f["proof"]["state"]} for h in f["hosts"]] or [
            {"address": "", "service": f["evidence"][0] if f["evidence"] else "", "last_seen": f["proof"]["last_seen"], "state": f["proof"]["state"]}]
        for o in rows:
            st = o.get("state") or f["proof"]["state"]
            w.writerow([_cell(dict(base, country=o.get("cc") or f["country"], address=o.get("address"), port=o.get("port"), service=o.get("service"), last_seen=o.get("last_seen"), proof=st, proof_text=STATES.get(st, "")).get(c))
                        for c in COLS])
    return fh.getvalue()


def write(outdir, safe, fj):
    """-> the two paths. The BOM makes Excel read the accents right."""
    doc = document(fj)
    a, b = os.path.join(outdir, safe + "_Findings.json"), os.path.join(outdir, safe + "_Findings.csv")
    with open(a, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    with open(b, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(table(doc))
    return a, b

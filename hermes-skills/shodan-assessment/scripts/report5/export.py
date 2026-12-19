"""Machine-readable outputs (spec section 9): CycloneDX 1.6 CBOM and a findings CSV.

CBOM mapping (spec 9): every leaf certificate is a `cryptographic-asset` of assetType certificate,
every key/signature algorithm an `algorithm` asset, every TLS/SSH service a `protocol` asset, and
`dependencies` link service -> certificate -> algorithms. Deterministic: the serial number is a
UUID5 of the content, so a re-run on the same estate produces the same document (DELTAS-friendly).
"""
import csv
import io
import json
import uuid

_NS = uuid.UUID("6f1c2a4e-8b0d-4a51-9e3c-5e2b7d4f9a10")


def _algo(name, primitive):
    ref = "algo:" + name.lower()
    return ref, {"type": "cryptographic-asset", "bom-ref": ref, "name": name,
                 "cryptoProperties": {"assetType": "algorithm",
                                      "algorithmProperties": {"primitive": primitive}}}


def cbom(company, services, generated):
    comps, deps, seen = {}, [], set()

    def add(ref, comp):
        if ref not in seen:
            seen.add(ref)
            comps[ref] = comp

    for s in services:
        svc_ref = "svc:%s:%s" % (s.get("ip"), s.get("port"))
        svc_deps = []
        c = s.get("cert")
        if c and c.get("sha256"):
            cref = "cert:" + c["sha256"]
            cdeps = []
            if c.get("sig_alg"):
                r, a = _algo(c["sig_alg"], "signature")
                add(r, a)
                cdeps.append(r)
            if c.get("key_type"):
                r, a = _algo("%s-%s" % (str(c["key_type"]).upper(), c.get("key_bits") or "?"), "pke")
                add(r, a)
                cdeps.append(r)
            add(cref, {"type": "cryptographic-asset", "bom-ref": cref,
                       "name": c.get("subject") or c["sha256"][:16],
                       "cryptoProperties": {"assetType": "certificate", "certificateProperties": {
                           "subjectName": c.get("subject"), "issuerName": c.get("issuer"),
                           "notValidBefore": c.get("issued"), "notValidAfter": c.get("expires"),
                           "signatureAlgorithmRef": cdeps[0] if cdeps else None,
                           "subjectPublicKeyRef": cdeps[-1] if cdeps else None,
                           "certificateFormat": "X.509"}}})
            deps.append({"ref": cref, "dependsOn": cdeps})
            svc_deps.append(cref)
        t = s.get("tls")
        if t:
            groups = list(t.get("kex_groups") or []) + ([t["group"]] if t.get("group") else [])
            for g in groups:
                r, a = _algo(g, "kem" if "mlkem" in g.lower() or "kyber" in g.lower() else "key-agree")
                add(r, a)
                svc_deps.append(r)
            add(svc_ref, {"type": "cryptographic-asset", "bom-ref": svc_ref,
                          "name": "%s:%s" % ((s.get("hostnames") or [s.get("ip")])[0], s.get("port")),
                          "cryptoProperties": {"assetType": "protocol", "protocolProperties": {
                              "type": "tls", "version": ",".join(t.get("versions") or []),
                              "cipherSuites": ([{"name": t["cipher"]}] if t.get("cipher") else [])}}})
        if s.get("ssh"):
            for k in (s["ssh"].get("kex") or [])[:12]:
                r, a = _algo(k, "kem" if ("mlkem" in k or "sntrup" in k) else "key-agree")
                add(r, a)
                svc_deps.append(r)
            add(svc_ref, {"type": "cryptographic-asset", "bom-ref": svc_ref,
                          "name": "%s:%s" % ((s.get("hostnames") or [s.get("ip")])[0], s.get("port")),
                          "cryptoProperties": {"assetType": "protocol",
                                               "protocolProperties": {"type": "ssh"}}})
        if svc_ref in comps:
            deps.append({"ref": svc_ref, "dependsOn": sorted(set(svc_deps))})
    body = {"components": [comps[k] for k in sorted(comps)], "dependencies": deps}
    serial = uuid.uuid5(_NS, json.dumps(body, sort_keys=True, default=str))
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "serialNumber": "urn:uuid:%s" % serial,
            "version": 1,
            "metadata": {"timestamp": generated,
                         "tools": {"components": [{"type": "application", "name": "Herkos Report 5"}]},
                         "component": {"type": "application", "name": company or "estate",
                                       "description": "External cryptographic inventory, outside-in "
                                                      "(passive). Not the whole CBOM: internal PKI, "
                                                      "HSMs and code signing are not visible."}},
            **body}


CSV_COLUMNS = ("id", "check", "severity", "title", "host", "ip", "port", "detail", "deadline",
               "fix", "effort", "mode", "banner_timestamp")


def findings_csv(findings):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for f in findings:
        a = f.get("asset") or {}
        w.writerow([f["id"], f["check"], f["severity"], f["title"], a.get("host") or "", a.get("ip") or "",
                    a.get("port") or "", f.get("detail") or "", (f.get("deadline") or {}).get("date") or "",
                    f["fix"], f["effort"], f["mode"], (f.get("evidence") or {}).get("banner_timestamp") or ""])
    return buf.getvalue()

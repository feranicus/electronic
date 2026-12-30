"""The Report 5 check catalogue (spec section 5), as pure functions over service records.

Every check: (services, now) -> [finding]. A finding carries the raw field it came from (spec
principle 4) and the mode that produced it (always "passive" in this build). A check that cannot
decide from the data it has says so through `unknowns()`; it never guesses (principle 6).

Implemented passively here: C01 C03 C04 C06 C07 C08 C10 T01 T02 T03 T04 S01 S02.
Not yet: C02 C05 C09 C11 C12 C13 (CT history / CCADB / DNS), T05 T06 T07, D01 D02 M01, and the
verification mode. Listed in report["not_yet_checked"] so the deck never implies they ran.
"""
import datetime
import hashlib

from . import rules as R

_LEGACY = ("SSLv2", "SSLv3", "TLSv1", "TLSv1.0", "TLSv1.1")


def _date(s):
    try:
        return datetime.date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _asset(s):
    return {"host": (s.get("hostnames") or [None])[0], "ip": s.get("ip"), "port": s.get("port"),
            "sensitive": bool(s.get("sensitive"))}


def _finding(check, s, severity, evidence, detail, deadline=None):
    meta = R.CHECKS[check]
    a = _asset(s) if s is not None else {}
    fid = hashlib.sha256(("%s|%s|%s|%s" % (check, a.get("ip"), a.get("port"), detail)).encode()).hexdigest()[:6]
    dl_key = deadline or meta.get("deadline")
    dl = R.DEADLINES.get(dl_key) if dl_key else None
    ev = {"source": "shodan", "banner_timestamp": (s or {}).get("timestamp")}
    ev.update({k: v for k, v in (evidence or {}).items() if v not in (None, "", [])})
    return {"id": "R5-%s-%s" % (check, fid), "check": check, "title": meta["title"],
            "pillar": meta["pillar"], "asset": a, "detail": detail, "evidence": ev,
            "mode": "passive", "severity": severity,
            "deadline": ({"date": dl["date"].isoformat(), "label": dl["label"]} if dl else None),
            "regulation": [R.REG[k] for k in meta["reg"]], "fix": meta["fix"],
            "effort": meta["effort"]}


def _leaf_ev(s):
    c = s.get("cert") or {}
    return {"leaf_sha256": c.get("sha256"), "issuer": c.get("issuer")}


# ------------------------------------------------------------------ certificates
def c01_p256_ca(services, now):
    """A CA certificate in the served chain (index >= 1) holds an ECDSA P-256 key, and the leaf is
    valid past the browser warning date. chain None = could not be read -> no claim."""
    out, cut = [], R.DEADLINES["chrome_p256"]["date"]
    for s in services:
        chain, cert = s.get("chain"), s.get("cert") or {}
        if not chain or len(chain) < 2:
            continue
        p256 = [c for c in chain[1:] if c.get("key") == "ec" and c.get("curve") == "secp256r1"]
        exp = _date(cert.get("expires"))
        if p256 and exp and exp > cut:
            ev = dict(_leaf_ev(s), ca_key="ECDSA P-256", ca_subject=p256[0].get("subject"),
                      leaf_expires=exp.isoformat())
            out.append(_finding("C01", s, "high", ev,
                                "CA %s uses ECDSA P-256; leaf valid until %s"
                                % (p256[0].get("subject"), exp.isoformat())))
    return out


def c03_leaf_key(services, now):
    out = []
    for s in services:
        c = s.get("cert") or {}
        t, b = str(c.get("key_type") or "").lower(), c.get("key_bits")
        if not t or not b:
            continue
        if t == "rsa" and b < 3072:
            sev, what = "medium", "RSA-%d" % b
        elif t in ("ec", "ecdsa") and b <= 256:
            sev, what = "medium", "ECDSA P-%d" % b
        elif (t == "rsa" and b >= 3072) or (t in ("ec", "ecdsa") and b >= 384):
            sev, what = "low", "%s-%d (deprecated after 2030, plan the move)" % (t.upper(), b)
        else:
            continue
        out.append(_finding("C03", s, sev, dict(_leaf_ev(s), leaf_key=what), "Leaf key %s" % what))
    return out


def c04_validity(services, now):
    """Issued on or after 15 Mar 2027 with > 100 days, or on or after 15 Mar 2026 with > 200."""
    out = []
    for s in services:
        c = s.get("cert") or {}
        i, e = _date(c.get("issued")), _date(c.get("expires"))
        if not i or not e:
            continue
        days = (e - i).days
        cap = None
        if i >= R.DEADLINES["cabf_100"]["date"] and days > 100:
            cap = 100
        elif i >= R.DEADLINES["cabf_200"]["date"] and days > 200:
            cap = 200
        if cap:
            out.append(_finding("C04", s, "high", dict(_leaf_ev(s), issued=i.isoformat(),
                                                       expires=e.isoformat(), validity_days=days),
                                "Validity %d days against a %d-day cap" % (days, cap)))
    return out


def c06_expiry(services, now):
    out = []
    for s in services:
        c = s.get("cert") or {}
        e = _date(c.get("expires"))
        # Same fact, same severity as in the findings deck (expired_tls, cert_expiring). It used to be
        # Critical here and Medium there, and a customer holding both saw two truths.
        if c.get("expired") is True or (e and e < now):
            out.append(_finding("C06", s, "medium", dict(_leaf_ev(s), expires=str(e or "")),
                                "Expired %s" % (e or "")))
        elif e and (e - now).days < 30:
            out.append(_finding("C06", s, "medium", dict(_leaf_ev(s), expires=e.isoformat()),
                                "Expires in %d days" % (e - now).days))
    return out


def c07_weak_sig(services, now):
    out = []
    for s in services:
        alg = str((s.get("cert") or {}).get("sig_alg") or "").lower()
        if "sha1" in alg or "md5" in alg:
            out.append(_finding("C07", s, "high", dict(_leaf_ev(s), sig_alg=alg), "Signature %s" % alg))
    return out


def c08_private_ca(services, now):
    """Self-signed, or every browser trust store refuses it. `trusted` missing = unknown -> only the
    self-signed half can decide."""
    out = []
    for s in services:
        c = s.get("cert") or {}
        tr = c.get("trusted")
        untrusted = isinstance(tr, dict) and tr and not any(tr.values())
        if c.get("self_signed") or untrusted:
            sev = "high" if s.get("sensitive") else "medium"
            out.append(_finding("C08", s, sev, dict(_leaf_ev(s), self_signed=bool(c.get("self_signed")),
                                                     browser_trust=tr),
                                "%s certificate from %s" % ("Self-signed" if c.get("self_signed")
                                                            else "Untrusted", c.get("issuer") or "?")))
    return out


def c10_key_reuse(services, now):
    """One leaf public key on more than one host address."""
    by = {}
    for s in services:
        ch = s.get("chain") or []
        k = ch[0].get("spki_sha256") if ch else None
        if k:
            by.setdefault(k, []).append(s)
    out = []
    for k, ss in by.items():
        ips = sorted({x.get("ip") for x in ss if x.get("ip")})
        if len(ips) > 1:
            out.append(_finding("C10", ss[0], "medium", {"spki_sha256": k, "hosts": ips[:20]},
                                "One key on %d addresses" % len(ips)))
    return out


# ------------------------------------------------------------------ transport
def t01_legacy(services, now):
    out = []
    for s in services:
        t = s.get("tls") or {}
        old = [v for v in t.get("versions") or [] if v in _LEGACY]
        if old:
            out.append(_finding("T01", s, "high", {"tls_versions": t.get("versions")},
                                "Offers %s" % ", ".join(old)))
    return out


def t02_no_tls13(services, now):
    out = []
    for s in services:
        t = s.get("tls") or {}
        if t.get("versions_tested") and "TLSv1.3" not in (t.get("versions") or []):
            out.append(_finding("T02", s, "high", {"tls_versions": t.get("versions")},
                                "Highest version %s" % ((t.get("versions") or ["none"])[-1])))
    return out


def _weak_cipher(name, bits):
    n = str(name or "").upper()
    if not n:
        return None
    if n.startswith("TLS_AES") or n.startswith("TLS_CHACHA20"):
        return None                                   # TLS 1.3 suites
    if any(w in n for w in ("RC4", "DES", "NULL", "EXPORT", "MD5")):
        return "broken cipher"
    if bits and int(bits) < 128:
        return "%s-bit" % bits
    if "DHE" not in n:                                # covers ECDHE and DHE
        return "RSA key transport (no forward secrecy)"
    if "GCM" not in n and "CHACHA20" not in n and "CCM" not in n:
        return "CBC mode"
    return None


def t03_weak_cipher(services, now):
    out = []
    for s in services:
        t = s.get("tls") or {}
        why = _weak_cipher(t.get("cipher"), t.get("cipher_bits"))
        if why:
            out.append(_finding("T03", s, "medium", {"cipher": t.get("cipher")},
                                "%s (%s)" % (t.get("cipher"), why)))
    return out


def has_pq_tls(s):
    """True / False / None (not tested). Shodan's kex_groups, then its `pqc` tag."""
    t = s.get("tls") or {}
    groups = t.get("kex_groups")
    if groups:
        return any(str(g).lower() in R.PQ_TLS_GROUPS for g in groups)
    if "pqc" in (s.get("tags") or []):
        return True
    if groups == []:
        return False
    return None


def t04_no_pq_kex(services, now):
    """Tested and no hybrid PQ group accepted. Not tested -> an unknown, not a finding. A service
    without TLS 1.3 is T02's finding (PQ is impossible below 1.3) and is not counted twice."""
    out = []
    for s in services:
        t = s.get("tls")
        if not t or "TLSv1.3" not in (t.get("versions") or []):
            continue
        if has_pq_tls(s) is False:
            sev = "high" if s.get("sensitive") else "medium"
            out.append(_finding("T04", s, sev, {"kex_groups": t.get("kex_groups"), "group": t.get("group")},
                                "TLS 1.3 without a hybrid PQ group (negotiated %s)" % (t.get("group") or "?")))
    return out


# ------------------------------------------------------------------ SSH
def has_pq_ssh(s):
    kex = [k.lower() for k in ((s.get("ssh") or {}).get("kex") or [])]
    if not kex:
        return None
    return any(k in R.PQ_SSH_KEX for k in kex)


def s01_ssh_no_pq(services, now):
    out = []
    for s in services:
        if has_pq_ssh(s) is False:
            out.append(_finding("S01", s, "high", {"ssh_kex": (s.get("ssh") or {}).get("kex")[:8]},
                                "SSH offers no mlkem768x25519 / sntrup761x25519 key exchange"))
    return out


def s02_ssh_exposed(services, now):
    out = []
    for s in services:
        if s.get("ssh"):
            f = _finding("S02", s, "high", {"ssh_type": (s.get("ssh") or {}).get("type")},
                         "SSH answers on port %s" % s.get("port"))
            f["scored"] = False            # counted in Report 1; cross-linked, not double counted
            out.append(f)
    return out


ALL = (c01_p256_ca, c03_leaf_key, c04_validity, c06_expiry, c07_weak_sig, c08_private_ca,
       c10_key_reuse, t01_legacy, t02_no_tls13, t03_weak_cipher, t04_no_pq_kex,
       s01_ssh_no_pq, s02_ssh_exposed)

NOT_YET = {"C02": "CCADB root programme lookup", "C05": "CT renewal history",
           "C09": "CT SAN history", "C11": "CT wildcard history", "C12": "CT issuer vs CAA",
           "C13": "CAA (reported in Report 1)", "T05": "verification mode",
           "T06": "Cloudflare Radar handshake bug flags", "T07": "vendor PQC support table",
           "D01": "DNSSEC algorithms", "D02": "DNSSEC algorithms", "M01": "MTA-STS / DANE"}


# A CERTIFICATE IS ONE FIX, HOWEVER MANY HOSTS SERVE IT. verint.com (19 Dec 2026) produced 1,030
# findings from 376 services because one RSA-2048 certificate behind a load balancer was a finding on
# every address. Certificate checks collapse to one finding per (check, leaf), carrying every host.
CERT_CHECKS = ("C01", "C03", "C04", "C06", "C07", "C08")


def _collapse(findings):
    out, by = [], {}
    for f in findings:
        leaf = f["evidence"].get("leaf_sha256")
        if f["check"] not in CERT_CHECKS or not leaf:
            out.append(f)
            continue
        k = (f["check"], leaf)
        a = f["asset"]
        where = "%s:%s" % (a.get("host") or a.get("ip"), a.get("port"))
        if k in by:
            g = by[k]
            g["asset"]["hosts_n"] += 1
            if len(g["asset"]["hosts"]) < 25:
                g["asset"]["hosts"].append(where)
            if a.get("sensitive") and not g["asset"]["sensitive"]:
                g["asset"]["sensitive"] = True
            continue
        f["asset"] = dict(a, hosts=[where], hosts_n=1)
        by[k] = f
        out.append(f)
    return out


def run(services, now):
    out = []
    for fn in ALL:
        out.extend(fn(services, now))
    out = _collapse(out)
    order = {k: i for i, k in enumerate(R.SEVERITIES)}
    out.sort(key=lambda f: ((f["deadline"] or {}).get("date") or "9999", order[f["severity"]]))
    return out


def unknowns(services):
    """Services where the PQ question could not be answered passively (principle 6)."""
    out = []
    for s in services:
        t = s.get("tls")
        if t and "TLSv1.3" in (t.get("versions") or []) and has_pq_tls(s) is None:
            out.append(dict(_asset(s), why="TLS 1.3 offered; PQ groups not tested by the scanner"))
        if s.get("chain") is None and s.get("cert"):
            out.append(dict(_asset(s), why="certificate chain could not be parsed"))
    return out

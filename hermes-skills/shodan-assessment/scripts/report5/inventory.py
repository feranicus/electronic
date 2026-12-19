"""Shodan banner -> Report 5 service record. Pure: no network, no clock.

Field names are Shodan's own (datapedia.shodan.io, banner schema v42, read 19 Dec 2026):
  ssl.versions      every version tested; UNSUPPORTED ones carry a leading "-" (the adpolice lesson:
                    filter on the sign, never on membership)
  ssl.cipher        {name, bits, version, group}  group = key-exchange group of the connection
  ssl.kex_groups    PQ groups accepted in TLS 1.3. [] = tested, none. MISSING = not tested.
  ssl.cert          {sig_alg, pubkey{type,bits}, issued, expires, expired, fingerprint{sha256},
                     serial, issuer{}, subject{}, extensions[]}
  ssl.chain         PEM list, leaf first. The CA keys (C01) are read from here.
  ssh.kex           {kex_algorithms[], server_host_key_algorithms[], ...}
The record keeps only what Report 5 uses, so it can be written beside findings.json.
"""
import datetime
import hashlib
import re

# A service a harvest-now attacker most wants: logins, payments, APIs, VPN and admin portals.
_SENSITIVE_RE = re.compile(r"(?i)(^|[.\-])(vpn|sslvpn|remote|login|signin|sso|auth|idp|adfs|okta|"
                           r"api|pay|payment|checkout|admin|portal|owa|webmail|mail|citrix|gateway)"
                           r"($|[.\-0-9])")
_SENSITIVE_TITLE = re.compile(r"(?i)login|sign in|anmeld|vpn|portal|admin|outlook|webmail|"
                              r"checkout|payment|citrix|globalprotect|fortinet|pulse")
_VPN_PRODUCT = re.compile(r"(?i)fortinet|fortigate|pulse|ivanti|palo alto|globalprotect|sonicwall|"
                          r"citrix|netscaler|cisco asa|anyconnect|openvpn|sophos|checkpoint")


def _asn1_time(s):
    """Shodan's '20271231235959Z' -> date, or None."""
    try:
        return datetime.datetime.strptime(str(s)[:14], "%Y%m%d%H%M%S").date()
    except Exception:
        return None


def _name(d):
    if isinstance(d, dict):
        return str(d.get("CN") or d.get("O") or "")
    return str(d or "")


def _sans(cert):
    """DNS names from the subjectAltName extension as Shodan stores it (escaped DER text)."""
    for ext in cert.get("extensions") or []:
        if ext.get("name") == "subjectAltName":
            raw = str(ext.get("data") or "")
            return sorted({n.lower() for n in re.findall(r"[A-Za-z0-9*][A-Za-z0-9*.\-]*\.[A-Za-z]{2,}", raw)})
    return []


def ca_keys(chain):
    """[{subject, key, curve, bits, self_signed, spki_sha256}] for every cert in the PEM chain.

    Uses `cryptography` when present (it is in the engine image). When it is not, the chain is
    reported as UNKNOWN (None) - never as "no P-256 CA", which would be a confident wrong answer.
    """
    if not chain:
        return []
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec, rsa
    except Exception:
        return None
    out = []
    for pem in chain:
        try:
            c = x509.load_pem_x509_certificate(str(pem).encode())
        except Exception:
            continue
        pk = c.public_key()
        rec = {"subject": c.subject.rfc4514_string()[:160],
               "self_signed": c.subject == c.issuer}
        if isinstance(pk, ec.EllipticCurvePublicKey):
            rec.update(key="ec", curve=pk.curve.name, bits=pk.curve.key_size)
        elif isinstance(pk, rsa.RSAPublicKey):
            rec.update(key="rsa", curve=None, bits=pk.key_size)
        else:
            rec.update(key=type(pk).__name__.lower(), curve=None, bits=None)
        try:
            spki = pk.public_bytes(serialization.Encoding.DER,
                                   serialization.PublicFormat.SubjectPublicKeyInfo)
            rec["spki_sha256"] = hashlib.sha256(spki).hexdigest()
        except Exception:
            rec["spki_sha256"] = None
        out.append(rec)
    return out


def service(m):
    """One Shodan banner -> one Report 5 service record, or None when it carries no crypto."""
    ssl = m.get("ssl") or {}
    ssh = m.get("ssh") or {}
    if not ssl and not ssh:
        return None
    hostnames = [str(h).lower() for h in (m.get("hostnames") or [])]
    title = str(((m.get("http") or {}).get("title")) or "")
    product = str(m.get("product") or "")
    rec = {
        "ip": m.get("ip_str"), "port": m.get("port"), "transport": m.get("transport") or "tcp",
        "hostnames": hostnames, "product": product, "version": str(m.get("version") or ""),
        "title": title[:120], "timestamp": m.get("timestamp"),
        "tags": [str(t) for t in (m.get("tags") or [])],
    }
    _host = (hostnames[0] if hostnames else "") or ""
    rec["sensitive"] = bool(_SENSITIVE_RE.search(_host) or _SENSITIVE_TITLE.search(title)
                            or _VPN_PRODUCT.search(product))
    if ssl:
        cert = ssl.get("cert") or {}
        versions = [str(v) for v in (ssl.get("versions") or [])]
        cipher = ssl.get("cipher") or {}
        pub = cert.get("pubkey") or {}
        rec["tls"] = {
            "versions": [v for v in versions if not v.startswith("-")],
            "versions_tested": bool(versions),
            "cipher": cipher.get("name"), "cipher_bits": cipher.get("bits"),
            "group": cipher.get("group"),
            # None = Shodan did not test PQ (e.g. no TLS 1.3); [] = tested, none accepted.
            "kex_groups": (None if "kex_groups" not in ssl
                           else [str(g) for g in (ssl.get("kex_groups") or [])]),
            "jarm": ssl.get("jarm"),
        }
        chain = ssl.get("chain") or []
        rec["cert"] = {
            "sig_alg": cert.get("sig_alg"), "key_type": pub.get("type"), "key_bits": pub.get("bits"),
            "issued": str(_asn1_time(cert.get("issued")) or "") or None,
            "expires": str(_asn1_time(cert.get("expires")) or "") or None,
            "expired": cert.get("expired"),
            "sha256": (cert.get("fingerprint") or {}).get("sha256"),
            "issuer": _name(cert.get("issuer")), "issuer_o": (cert.get("issuer") or {}).get("O") if isinstance(cert.get("issuer"), dict) else None,
            "subject": _name(cert.get("subject")),
            "self_signed": bool(cert.get("issuer")) and cert.get("issuer") == cert.get("subject"),
            "sans": _sans(cert),
            "trusted": ((ssl.get("trust") or {}).get("browser")) or None,
        }
        keys = ca_keys(chain)
        rec["chain"] = keys            # None = could not be parsed here; [] = no chain in the banner
    if ssh:
        kex = ssh.get("kex") or {}
        rec["ssh"] = {"type": ssh.get("type"),
                      "kex": [str(k) for k in (kex.get("kex_algorithms") or [])],
                      "host_keys": [str(k) for k in (kex.get("server_host_key_algorithms") or [])],
                      "fingerprint": ssh.get("fingerprint")}
    return rec


def services(records):
    """Every banner with TLS or SSH, as service records. Order kept, duplicates (ip, port) dropped."""
    out, seen = [], set()
    for m in records or []:
        s = service(m)
        if not s:
            continue
        k = (s["ip"], s["port"], s["transport"])
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out

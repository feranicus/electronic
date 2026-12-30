"""kev.py - which flaws are being used by attackers today, from CISA's own list.

The list used to be four CVEs typed by hand in 2024, while the slides cited CISA. Now the free file
is loaded once a day and kept on disk. When the download fails the last copy is used and its date is
shown: "not checked" must never look like "clean". No packet goes to the assessed company.
"""
import json
import os
import sys
import tempfile
import time
import urllib.request

URL = "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json"
MAX_AGE_S = 86400
_MEM = {}


def _path():
    return os.environ.get("KEV_CACHE") or os.path.join(
        os.environ.get("DATA_DIR") or tempfile.gettempdir(), "kev.json")


def _fetch():
    with urllib.request.urlopen(URL, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def load(fetch=None, now=None):
    """{'date', 'cves': {CVE: row}} - empty when there is neither a download nor a copy."""
    now = now or time.time()
    p = _path()
    if _MEM.get("path") == p and now - _MEM.get("at", 0) < MAX_AGE_S:
        return _MEM["v"]
    raw = None
    try:
        fresh = now - os.path.getmtime(p) < MAX_AGE_S
        with open(p, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        fresh = False
    if not fresh and os.environ.get("SHIP_GATES_OFFLINE") != "1" or fetch:
        try:
            got = (fetch or _fetch)()
            if len(got.get("vulnerabilities") or []) >= (1 if fetch else 1000):
                raw = got
                tmp = p + ".%d.tmp" % os.getpid()
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(got, fh)
                os.replace(tmp, p)
        except Exception as e:
            print("[warn] CISA KEV list not loaded (%s)%s" % (
                type(e).__name__, ", the copy of %s is used" % str((raw or {}).get("dateReleased"))[:10]
                if raw else ", no copy on disk: nothing is called 'exploited' in this run"), file=sys.stderr)
    v = {"date": str((raw or {}).get("dateReleased") or "")[:10],
         "cves": {str(x.get("cveID")).upper(): x for x in (raw or {}).get("vulnerabilities") or []}}
    _MEM.update(path=p, at=now, v=v)
    return v


def row(cve):
    return load()["cves"].get(str(cve or "").upper())


# What a banner calls the device -> (vendor, words in the product) in the KEV file.
FAMILY = (("forti", "fortinet", ("forti",)), ("check point", "check point", ("",)),
          ("asa", "cisco", ("adaptive security", "asa")), ("anyconnect", "cisco", ("adaptive security", "asa")),
          ("citrix", "citrix", ("netscaler", "adc", "gateway")), ("netscaler", "citrix", ("netscaler", "adc")),
          ("ivanti", "ivanti", ("connect secure", "policy secure")), ("pulse", "ivanti", ("connect secure",)),
          ("palo alto", "palo alto", ("pan-os",)), ("globalprotect", "palo alto", ("pan-os",)),
          ("sonicwall", "sonicwall", ("sma", "sonicos")), ("watchguard", "watchguard", ("",)),
          ("sophos", "sophos", ("firewall", "utm")), ("barracuda", "barracuda", ("",)), ("big-ip", "f5", ("big-ip",)),
          ("zyxel", "zyxel", ("",)))


def for_product(text):
    """The newest known-exploited flaw of this kind of device, or None. A reason to look, never a
    claim that THIS device is open."""
    t = str(text or "").lower()
    best = None
    for word, vendor, products in FAMILY:
        if word not in t:
            continue
        for r in load()["cves"].values():
            if vendor in str(r.get("vendorProject")).lower() and \
                    any(p in str(r.get("product")).lower() for p in products) and \
                    (best is None or str(r.get("dateAdded")) > str(best.get("dateAdded"))):
                best = r
    return best

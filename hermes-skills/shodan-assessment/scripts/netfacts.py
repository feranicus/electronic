"""netfacts.py - who announces an address, who is behind a network number, and over which carriers is it reached?

THE SECOND ROAD. RIPEstat and PeeringDB stay and are asked first (decision of the owner, 1 January 2027: the platform is in test, nobody pays). This module answers
when they are silent, and it is ready for the day the owner decides about their terms. Three sources:

    IPtoASN      the whole table of addresses and network numbers, renewed once a day by clouds.renew()     public domain (PDDL 1.0)
    RouteViews   the routes as collectors around the world see them: networks of an AS, carriers in front    CC BY 4.0, also in sold reports, WITH THE CREDIT LINE below
    CAIDA        AS Rank: the organisation behind a number, and who is its provider and who only a peer      free to use, cite it (public AUA)

One question a second to RouteViews, that is its rule for guests. No answer is None, never an empty list that looks like "there is nothing".
"""
import array
import bisect
import functools
import gzip
import ipaddress
import json
import os
import re
import sys
import threading
import time
import urllib.request

CREDIT = "This report utilizes data provided by RouteViews (www.routeviews.org). Use of this data is subject to the CC BY 4.0 license. AS relationships and names: CAIDA AS Rank (asrank.caida.org). Address table: IPtoASN (iptoasn.com)."
UA = {"User-Agent": "Herkos/1.0 (+https://herkos.net)", "Accept": "application/json"}
RV, CA = "https://api.routeviews.org", "https://api.asrank.caida.org/v2/restful"
COLLECTOR = 6447                     # RouteViews itself stands first in some paths
ERRORS = []
_lock, _last, _mem = threading.Lock(), {"rv": 0.0}, {}


def shelf():
    import leakwatch
    return os.path.join(leakwatch._dir(), "ip2asn-v4.tsv.gz")


def _get(url, timeout=25):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read(40_000_000).decode("utf-8", "replace"))


def _ask(url):
    """None = nobody could say."""
    for n in (0, 1):
        try:
            if url.startswith(RV):
                with _lock:
                    wait = 1.1 - (time.time() - _last["rv"])
                    if wait > 0:
                        time.sleep(wait)
                    _last["rv"] = time.time()
            return _get(url)
        except Exception as e:
            err = "%s: %s" % (type(e).__name__, str(e)[:80])
            if getattr(e, "code", 0) in (400, 404):
                break
    ERRORS.append({"url": url.split("?")[0], "error": err})
    print("[warn] netfacts %s: %s" % (url.split("?")[0], err), file=sys.stderr)
    return None


def num(asn):
    m = re.fullmatch(r"(?:AS)?\s*(\d{1,10})", str(asn or "").strip().upper())
    return int(m.group(1)) if m else None


# ---------------------------------------------------------------- the table
def read_table(raw):
    """-> (starts, ends, numbers, {number: name}). About 500,000 lines in some 10 MB of memory. PURE"""
    a, b, n, names = array.array("I"), array.array("I"), array.array("I"), {}
    for ln in gzip.decompress(raw).decode("utf-8", "replace").splitlines():
        f = ln.split("\t", 4)
        if len(f) == 5 and f[0].isdigit() and f[1].isdigit() and f[2].isdigit() and f[2] != "0":
            a.append(int(f[0]))
            b.append(int(f[1]))
            n.append(int(f[2]))
            names.setdefault(int(f[2]), f[4].strip())
    return a, b, n, names


def table():
    """The newest table, read once for each state of the file. Empty until the web app has loaded it the first time."""
    try:
        k = (shelf(), os.path.getmtime(shelf()))
    except OSError:
        return array.array("I"), array.array("I"), array.array("I"), {}
    with _lock:
        if k not in _mem:
            with open(k[0], "rb") as fh:
                got = read_table(fh.read())
            _mem.clear()
            _mem[k] = got
        return _mem[k]


def of_ip(ip):
    """(network number, network) of an address, or (None, None)."""
    try:
        x = ipaddress.ip_address(str(ip))
    except ValueError:
        return None, None
    if not x.is_global:
        return None, None
    if x.version == 4:
        a, b, n, _names = table()
        i = bisect.bisect_right(a, int(x)) - 1
        if i >= 0 and b[i] >= int(x):
            net = next(c for c in ipaddress.summarize_address_range(ipaddress.ip_address(a[i]), ipaddress.ip_address(b[i])) if x in c)
            return n[i], str(net)
        if len(a):
            return None, None                      # the table is there and says: not announced
    for r in _ask("%s/prefix/%s/%d" % (RV, x, x.max_prefixlen)) or []:
        if isinstance(r, dict) and r.get("origin_asn") and not str(r.get("prefix")).endswith("/0"):
            return int(r["origin_asn"]), str(r.get("prefix"))
    return None, None


@functools.lru_cache(maxsize=4000)
def _caida(n):
    d = _ask("%s/asns/%d" % (CA, n))
    return (((d or {}).get("data") or {}).get("asn") or {}) if isinstance(d, dict) else {}


def holder(asn):
    """"HANDLE - Organisation", like before: the ownership rules compare both words. None = nobody knows it."""
    n = num(asn)
    if not n:
        return None
    short, org = table()[3].get(n, ""), " ".join(str(((_caida(n).get("organization") or {}).get("orgName")) or "").split())
    short = short or str(_caida(n).get("asnName") or "")
    return " - ".join(dict.fromkeys(x for x in (short, org) if x and x != "-")) or None


def prefixes(asn):
    """[networks] an AS announces, IPv4 first. None = nobody could say. The table knows IPv4 only and joins neighbours."""
    n = num(asn)
    if not n:
        return None
    d = _ask("%s/asn/%d" % (RV, n))
    if isinstance(d, list):
        good = []
        for p in d:
            try:
                good.append(ipaddress.ip_network(str(p)))
            except ValueError:
                continue
        return [str(p) for p in sorted(good, key=lambda p: (p.version, int(p.network_address), p.prefixlen))]
    a, b, ns, _names = table()
    if not len(a):
        return None
    return [str(c) for i, x in enumerate(ns) if x == n for c in ipaddress.summarize_address_range(ipaddress.ip_address(a[i]), ipaddress.ip_address(b[i]))]


def size(nets):
    """IPv4 addresses, each counted once: a /24 inside an announced /16 is no new address. PURE"""
    return sum(c.num_addresses for c in ipaddress.collapse_addresses([x for x in map(ipaddress.ip_network, nets) if x.version == 4]))


def carriers_in(paths, asn):
    """(carriers, other neighbours) out of AS paths. A carrier hands the routes on to others. Somebody who speaks to the collector himself and is seen
    only there can be a peer on an exchange: he is no proof of a second line. PURE"""
    on, direct = set(), set()
    for p in paths:
        hops = []
        for h in re.findall(r"\d+", str(p)):
            if (not hops or hops[-1] != int(h)) and int(h) != COLLECTOR:
                hops.append(int(h))
        if len(hops) > 1 and hops[-1] == asn:
            (on if len(hops) > 2 else direct).add(hops[-2])
    return on, direct - on


def carriers(asn, most=4):
    """{"upstreams": [...], "others": [...], "from": "..."} or None. CAIDA knows who is a provider and who a peer; the routes of today decide whether he is still there."""
    n = num(asn)
    if not n:
        return None
    seen, peers, asked = set(), set(), False
    nets = [p for p in prefixes(n) or []]
    four = [p for p in nets if ":" not in p]
    for p in (four[:: max(1, len(four) // most)] if four else nets)[:most]:
        d = _ask("%s/prefix/%s" % (RV, p))
        for r in d if isinstance(d, list) else []:
            if isinstance(r, dict) and r.get("origin_asn") == n:
                asked = True
                u, o = carriers_in([x.get("as_path") for x in r.get("reporting_peers") or [] if isinstance(x, dict)], n)
                seen |= u
                peers |= o
    d = _ask("%s/asnLinks/%d" % (CA, n))
    rel = {}
    for e in (((d or {}).get("data") or {}).get("asnLinks") or {}).get("edges") or [] if isinstance(d, dict) else []:
        x = (e or {}).get("node") or {}
        other = num((x.get("asn1") or {}).get("asn")) or 0
        if other and other != n:
            rel[other] = str(x.get("relationship") or "")
    up = {a for a, r in rel.items() if r == "provider"}
    if asked:
        ups = {a for a in seen if rel.get(a, "provider") == "provider"}
        return {"upstreams": sorted(ups), "others": sorted((seen | peers) - ups), "from": "RouteViews and CAIDA" if rel else "RouteViews"}
    if rel:
        return {"upstreams": sorted(up), "others": sorted(set(rel) - up), "from": "CAIDA"}
    return None


def by_name(words, relevant):
    """[numbers] whose name in the table fits. `relevant(name)` is the caller's own strict rule."""
    low = [w.lower() for w in words if len(w) > 2]
    return [n for n, name in table()[3].items() if any(w in name.lower() for w in low) and relevant(name)]

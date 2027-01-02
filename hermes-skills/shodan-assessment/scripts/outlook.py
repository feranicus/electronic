"""outlook.py - what a forensic look adds to EVERY report, not only after an attack.

Learned by hand on one large incident (30 Dec 2026) and then built for all:

    doors()      which of the visible services an attacker would try first, with the counter-argument, the test that proves or clears it and
                 the team that can answer. The same rules as after an incident (entry_point.py), with today as the day.          FIRST RESULT
    scripts      pages that load or allow scripts from domains that served bad code (entry_point.scripts)                          FIRST RESULT
    history()    three months of stored records: what appeared, went silent, became a maintenance page, was updated                DEEP PASS
    lookalikes() names that look like the customer's own and are alive, with mail or without                                      DEEP PASS

STORED DATA ONLY, except lookalikes(): it asks DNS for names that are not the customer's.
A door is an order of work. It never says "they came in here", and there is no percent.
"""
import datetime
import os
import re
import sys
import time

import entry_point as EP
import places

NEW_DAYS = 45
HISTORY_S, LOOK_S = int(os.environ.get("HISTORY_S") or 420), int(os.environ.get("LOOK_S") or 150)     # seconds. Version 1 takes a short look only (deep/runner.py QUICK)


def _at(m):
    try:
        return EP.when(m.get("timestamp"))
    except ValueError:
        return None


def doors(hosts, country, focus="", now=None, most=12):
    """hosts: {ip: [records]}. country(m) -> ISO code. -> the rows of the slide, the best first, the chosen country before the others."""
    now, found, cc = now or datetime.datetime.now(EP.UTC), [], {}
    for ip, ms in (hosts or {}).items():
        by = {}
        for m in ms:
            t = _at(m)
            if t:
                by.setdefault((ip, m.get("port"), m.get("transport") or "tcp"), []).append(dict(m, _at=t))
        for k, rows in by.items():
            rows.sort(key=lambda m: m["_at"])
            d = EP.door(k, rows, now, now, False, today=True)
            if d:
                found.append(d)
                cc[d["host"]] = country(rows[-1])
    out = []
    for d in EP.rank(found):
        c = sorted({cc.get(h, "") for h in d["hosts"]} - {""}, key=lambda x: (x != focus, x))
        out.append(dict({k: d[k] for k in ("product", "owner", "evidence", "against", "proves", "clears", "flaw", "tier", "sum")}, hosts=sorted(d["hosts"], key=lambda h: (cc.get(h) != focus, h)), countries=c))
    seen = [d for d in out if d["hosts"]]
    rank = {"check first": 0, "check next": 1, "low": 2}
    seen.sort(key=lambda d: (rank.get(d["tier"], 3), bool(focus) and focus not in d["countries"], -d["sum"], d["product"]))
    return (seen[:most] + [d for d in out if not d["hosts"]]) if seen else []


# ---------------------------------------------------------------- three months back
_BUILD = re.compile(r"(?im)^last-modified:\s*(.+)$")


def _build(m):
    x = _BUILD.search(str(m.get("data") or ""))
    return " ".join(x.group(1).split())[:40] if x else ""


def changes(rows, now, first_of_ip, quiet_day=False):
    """One service over time -> [(kind, words, day)]. Words are fixed sentences, so that the packs can translate them. PURE."""
    out, a, z = [], rows[0], rows[-1]
    if (now - a["_at"]).days <= NEW_DAYS and (a["_at"] - first_of_ip).days >= 21:
        out.append(("new", "This port was not seen before %s, the server itself was" % a["_at"].date(), a["_at"]))
    q = EP.silence([m["_at"] for m in rows], now)
    if q["label"] == "clear" and not quiet_day:
        out.append(("silent", "It stopped answering after %s, longer than ever before" % z["_at"].date(), z["_at"]))
    for x, y in zip(rows, rows[1:]):
        if not EP._CLOSED.search(EP._title(x)) and EP._CLOSED.search(EP._title(y)):
            out.append(("maintenance", "Its page became a maintenance page between %s and %s" % (x["_at"].date(), y["_at"].date()), y["_at"]))
        b, c = _build(x), _build(y)
        if b and c and b != c and re.search(r"\d{4}", b) and not re.search(r"\d\d:\d\d:\d\d", b) is None and (y["_at"] - x["_at"]).days >= 1 and not _live_page(rows):
            out.append(("updated", "It was probably updated between %s and %s" % (x["_at"].date(), y["_at"].date()), y["_at"]))
    last = {}
    for k, w, t in out:
        last[k] = (k, w, t)                 # the newest of each kind
    return sorted(last.values(), key=lambda x: x[2], reverse=True)


def _live_page(rows):
    """A page made fresh for each visit has a new date each time. That says nothing about an update."""
    ds = [d for d in map(_build, rows) if d]
    return len(set(ds)) > max(3, len(ds) // 2)


def history(ips, country, get=None, now=None, cap=None, wall=None, clock=time.monotonic):
    """The stored past of the most interesting servers. -> {"rows", "checked", "of", "oldest", "scripts", "why"}. cap 0 = switched off."""
    cap = int(os.environ.get("HISTORY_CAP") or 0) if cap is None else cap
    if not cap or not ips:
        return {}
    now, get, t0 = now or datetime.datetime.now(EP.UTC), get or EP._shodan, clock()
    out, use, recs, quiet, many = {"rows": [], "checked": 0, "of": len(ips), "oldest": "", "scripts": [], "why": ""}, list(ips)[:cap], [], [], 0
    by_ip = {}
    for n, ip in enumerate(use):
        if clock() - t0 > (wall or HISTORY_S):
            out["why"] = "the time was over"
            break
        r = EP.fetch(ip, get)
        if r["state"] in ("refused", "error"):
            out["why"] = "the source refused or failed"
            if r["state"] == "refused" and n >= 2 and not out["checked"]:
                break
            continue
        out["checked"] += 1
        if r["records"]:
            by_ip[ip] = r["records"]
            recs += r["records"]
    svc = EP.services(recs)
    for rows in svc.values():
        if len({m["_at"] for m in rows}) >= EP.MIN_SEEN:
            many += 1
            if EP.silence([m["_at"] for m in rows], now)["label"] == "clear":
                quiet.append(rows[-1]["_at"].date())
    paused = many >= 4 and any(quiet.count(d) >= many / 2 for d in set(quiet))      # half of all on one day: Shodan paused, not the company
    for (ip, port, _t), rows in svc.items():
        for kind, words, day in changes(rows, now, min(m["_at"] for m in by_ip[ip]), paused):
            out["rows"].append({"host": "%s:%s" % (ip, port), "cc": country(rows[-1]), "kind": kind, "what": words, "day": str(day.date())})
    order = {"maintenance": 0, "silent": 1, "new": 2, "updated": 3}
    out["rows"].sort(key=lambda r: r["day"], reverse=True)
    out["rows"].sort(key=lambda r: order[r["kind"]])
    out["oldest"] = str(min(m["_at"] for m in recs).date()) if recs else ""
    out["scripts"] = EP.scripts(recs)
    return out


# ---------------------------------------------------------------- names that look like theirs
def candidates(domain, focus="", make=None):
    """dnstwist's typing and look-alike errors, plus the words fraud really uses: brand + country, login, online."""
    lab, _, end = domain.partition(".")
    out = []
    try:
        if make:
            out = list(make(domain))
        else:
            import dnstwist
            f = dnstwist.Fuzzer(domain)
            f.generate()
            out = [x["domain"] for x in f.domains if x["fuzzer"] not in ("*original", "bitsquatting", "subdomain")]
    except ImportError:
        pass
    cc, nm = focus.lower(), re.sub(r"[^a-z]", "", places.name(focus).lower()) if focus else ""
    words = [w for w in ("login", "online", "secure", "pay", "bank", "support", nm, cc) if w]
    ends = ["com", "net", "org", "info", "online", "site", "shop", "app"] + ([cc] if cc else [])
    mine = ["%s%s%s.%s" % (lab, s, w, e) for w in words for s in ("", "-") for e in ends] + ["%s.%s" % (lab, e) for e in ends]
    return [x for x in dict.fromkeys(mine + out) if x != domain and len(x) < 80]


def lookalikes(domain, owned, focus="", resolve=None, mx=None, make=None, cap=None, clock=time.monotonic):
    """-> {"rows": [{name, mail, ip}], "asked", "alive"}. A name of the customer's own is left out; whether another one is theirs, only they know."""
    cap = int(os.environ.get("LOOKALIKE_CAP") or 0) if cap is None else cap
    if not cap or not domain:
        return {}
    import shodan_recon as R
    t0, own = clock(), {R._apex(x) for x in owned or []} | {domain}
    names = [n for n in candidates(domain, focus, make) if R._apex(n) not in own][:cap]
    alive = (resolve or (lambda ns: R._resolve_many(ns, stop=lambda d, t: clock() - t0 > LOOK_S)))(names)
    # One address that answers for very many of them belongs to an ending that answers for everything, or to a parking service.
    ips = {}
    for n, a in alive.items():
        ips.setdefault(a[0], []).append(n)
    rows = []
    for n in sorted(alive, key=lambda n: (len(ips[alive[n][0]]) > 5, len(n), n))[:60]:
        if clock() - t0 > LOOK_S * 1.4:
            break
        rows.append({"name": n, "ip": alive[n][0], "mail": bool((mx or R._mx)(n)), "parked": len(ips[alive[n][0]]) > 5})
    rows.sort(key=lambda r: (r["parked"], not r["mail"], r["name"]))
    print("[auto] look-alike names: %d asked, %d alive, %d can receive mail" % (len(names), len(alive), sum(r["mail"] for r in rows)), file=sys.stderr)
    return {"rows": rows, "asked": len(names), "alive": len(alive)}

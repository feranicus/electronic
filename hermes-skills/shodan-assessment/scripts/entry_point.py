"""entry_point.py - "this company was attacked on day D. Which doors were open, and what do you check first?"

    python entry_point.py --incident-at 2026-12-17T08:00:00Z --scope scope.json --out DIR

STORED DATA ONLY. The first call is egress.arm(): nothing is opened, looked up or scanned at the company, and the result
carries the receipt that proves it. The scope is a list of addresses a person confirmed; nothing is discovered here.

IT NEVER SAYS "THIS WAS THE ENTRY POINT". Stored scans can not show that, logs can. It says what to check first and why, with
a counter-argument, one test that proves a door and one that clears it. A door without these three is refused. No percent:
there is nothing to calibrate a percentage with. The order is points, and the points stand beside each door.

The dates of the attacks come from CISA's list through kev.py and products.py, one home for both.
"""
import datetime
import ipaddress
import json
import os
import re
import sys

ADDRESS_CAP, MIN_SEEN, WINDOW_DAYS = 150, 10, 365
UTC = datetime.timezone.utc
# Libraries that were taken over and served bad code to visitors. A way to attack visitors, not servers.
SCRIPT_WATCH = ("polyfill.io", "polyfill.com", "bootcdn.net", "bootcss.com", "staticfile.org", "staticfile.net")
_CLOSED = re.compile(r"maintenance|wartung|przerwa techniczna|техническ\w+ работ|[uú]dr[zž]ba|manuten[cç]|under construction|temporarily unavailable", re.I)

# who looks after it, how far it reaches (3 = many computers, 2 = network or identity, 1 = one server), what proves, what clears
KINDS = {
    "Firewall and VPN": ("network team", 2, "VPN sessions or administrator logins without a known user since {since}, and changes of its configuration",
                         "The repaired version was installed before {since}, and its log since then is complete and clean"),
    "Virtualisation": ("platform team", 3, "New administrators, tasks or virtual machines nobody asked for since {since}",
                       "The management page could not be reached from the internet, and the log since {since} is clean"),
    "Mail and office": ("messaging team", 2, "New files in the web folders of the server and unusual child processes of the web service since {since}",
                        "The update was installed before {since}, and the web folders hold no file nobody knows"),
    "Storage and backup": ("backup team", 3, "Deleted or encrypted backups, new administrators, logins at unusual hours since {since}",
                           "The backups before {since} can be restored and the login log is complete"),
    "Remote access": ("server team", 2, "Logins from unknown addresses and many failed logins before one that worked, since {since}",
                      "Every login since {since} belongs to a known person with a second factor"),
    "": ("owner of the application", 1, "Requests to unusual paths and new files on the server since {since}", "The update was installed before {since}, and the log is complete and clean"),
}
WIDE = {"fortimanager", "ivanti_mobile", "trellix_hx"}            # these steer many computers
REMOTE = {3389: "Remote Desktop", 3390: "Remote Desktop", 5985: "Windows remote management", 5986: "Windows remote management", 445: "Windows file sharing", 5900: "VNC"}


def when(x):
    s = str(x or "").strip().replace("Z", "+00:00")
    d = datetime.datetime.fromisoformat(re.sub(r"\.\d+", "", s))
    return d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)


def silence(seen, as_of):
    """How long has a service been quiet, measured in its own longest earlier gap? Shodan comes back at irregular times, so
    "not seen for 12 days" means nothing by itself. Between 1 and 2 it is a hint, only from 2 on it is clear."""
    t = sorted(set(seen))
    if len(t) < MIN_SEEN:
        return {"score": None, "label": "too few records", "seen": len(t)}
    longest = max(b - a for a, b in zip(t, t[1:]))
    if longest <= datetime.timedelta(0) or as_of < t[-1]:
        return {"score": None, "label": "bad input", "seen": len(t)}
    score = (as_of - t[-1]) / longest
    return {"score": round(score, 2), "label": "clear" if score >= 2 else "hint" if score > 1 else "normal", "seen": len(t), "last": t[-1].isoformat()}


def fetch(ip, get):
    """{'state': 'ok'|'empty'|'refused'|'error', 'records': [...]}. Refused and error never become "empty"."""
    try:
        code, d = get("/shodan/host/%s" % ip, {"history": "true"})
    except Exception as e:
        return {"state": "error", "records": [], "why": type(e).__name__}
    if code == 404:
        return {"state": "empty", "records": []}
    if code != 200:
        return {"state": "refused" if code in (401, 402, 403, 429) else "error", "records": [], "why": "HTTP %s" % code}
    import shodan_recon
    out = []
    for m in shodan_recon.host_to_matches(d):
        try:
            m["_at"] = when(m.get("timestamp"))
        except ValueError:
            continue
        out.append(m)
    return {"state": "ok" if out else "empty", "records": out}


def services(records):
    by = {}
    for m in records:
        by.setdefault((m["ip_str"], m.get("port"), m.get("transport") or "tcp"), []).append(m)
    return {k: sorted(v, key=lambda m: m["_at"]) for k, v in by.items()}


def _title(m):
    return " ".join(str((m.get("http") or {}).get("title") or "").split())[:80]


def page_change(ms, at):
    """The page became a maintenance page near the incident. It happened BETWEEN two records."""
    for a, b in zip(ms, ms[1:]):
        if not _CLOSED.search(_title(a)) and _CLOSED.search(_title(b)) and abs((b["_at"] - at).days) <= 60:
            return "its page changed to a maintenance page between %s and %s" % (a["_at"].date(), b["_at"].date())
    return ""


def windows(key, at):
    """Flaws of this product that were on CISA's list around the day. [{cve, since, known_before}] newest first."""
    import kev
    import products
    p = products.BY_KEY.get(key)
    out = []
    for c, r in (kev.load()["cves"] if p else {}).items():
        if p.concerns(r.get("vendorProject"), r.get("product")):
            try:
                d = when(r["dateAdded"])
            except (KeyError, ValueError):
                continue
            if at - datetime.timedelta(days=WINDOW_DAYS) <= d <= at + datetime.timedelta(days=30):
                out.append({"cve": c, "since": str(d.date()), "known_before": d <= at, "ransomware": str(r.get("knownRansomwareCampaignUse")).lower() == "known"})
    return sorted(out, key=lambda x: x["since"], reverse=True)


def door(key3, ms, at, as_of, quiet_day, today=False):
    """One service -> one door, or None. The points are simple and visible."""
    import products
    import radar
    before = [m for m in ms if m["_at"] <= at]
    if not before:
        return None
    last = before[-1]
    ip, port, _t = key3
    keys = products.match(last)
    p = products.BY_KEY.get(keys[0]) if keys else None
    if not p and port not in REMOTE:
        return None
    age = (at - last["_at"]).days
    gap = max((b["_at"] - a["_at"] for a, b in zip(before, before[1:])), default=datetime.timedelta(0)).days
    if age > max(60, 2 * gap):
        return None
    group = p.group if p else "Remote access"
    owner, reach, proves, clears = KINDS.get(group) or KINDS[""]
    if p and p.key in WIDE:
        reach = 3
    pts, ev = {"exposed": 3 if age <= max(14, gap) else 1, "reach": reach}, ["Shodan saw it open on %s" % last["_at"].date() if today else "Shodan saw it open on %s, %d day(s) before the incident" % (last["_at"].strftime("%Y-%m-%d %H:%M UTC"), age)]
    against, since = [], str((at - datetime.timedelta(days=30)).date())
    ws, out_of = [], []
    for w in windows(p.key, at) if p else []:
        lev = radar.evidence(last, {"cve": w["cve"], "key": p.key, "ranges": (radar.find(w["cve"]) or {}).get("ranges") or []})
        (ws if lev else out_of).append(dict(w, seen=lev))
    if out_of and not ws:
        against.append("the version it showed is not one of the affected versions")
    best = max(ws, key=lambda w: (w["seen"] != "product", w["known_before"], w["since"]), default=None)
    if best:
        pts["attacked"] = 3 if best["known_before"] else 1
        pts["condition"] = 0 if best["seen"] == "product" else 2
        since = best["since"] if best["known_before"] else since
        ev.append("%s in this product was on CISA's list of attacked flaws since %s%s" % (best["cve"], best["since"], "" if best["known_before"] else ", after the incident: attackers may have known it earlier"))
        ev.append("the version it showed is affected" if best["seen"] != "product" else "version not visible: this is the first question to the company")
        days = (at - when(best["since"])).days
        if days > 60:
            against.append("the repair has been public for %d days, it may be installed" % days if today else "the repair was public %d days before the incident, it may have been installed" % days)
            pts["against"] = -1
    import shodan_recon
    if shodan_recon._ike_v1(last):
        ev.append("the gateway still answers the old IKEv1; whether people or only sites use it is not visible")
    q, ch = silence([m["_at"] for m in ms], as_of), page_change(ms, at)
    if q["label"] == "clear" and not quiet_day and abs((ms[-1]["_at"] - at).days) <= 14:
        pts["change"] = 1
        ev.append("it stopped answering Shodan after %s, longer than ever before" % ms[-1]["_at"].strftime("%Y-%m-%d %H:%M UTC"))
        against.append("somebody may have switched it off on purpose")
    elif ch:
        pts["change"] = 1
        ev.append(ch)
        against.append("a planned change looks the same from outside")
    if not against:
        against.append("being visible is normal for this kind of service, and nothing here shows a break-in")
    return {"product": p.name if p else REMOTE[port], "host": "%s:%s" % (ip, port), "owner": owner, "evidence": ev, "against": "; ".join(against), "flaw": (best or {}).get("cve") or "",
            "proves": proves.format(since=since), "clears": clears.format(since=since), "points": pts, "sum": sum(pts.values())}


OUTSIDE = (
    {"product": "Stolen, valid accounts", "host": "", "owner": "identity team", "evidence": ["can not be seen from outside, so it can not be ruled out here"],
     "against": "nothing in this data speaks for it", "proves": "A login from a new country or device before the first damage", "clears": "Every remote login of the last 30 days has a second factor and a known device", "flaw": ""},
    {"product": "A supplier or subsidiary with access", "host": "", "owner": "purchasing and network team", "evidence": ["can not be seen from outside, so it can not be ruled out here"],
     "against": "nothing in this data speaks for it", "proves": "Traffic from a supplier's connection to systems it never used", "clears": "All supplier connections were closed or their logs are clean", "flaw": ""},
)


def rank(doors):
    """Highest sum first. A door without a counter-argument and its two tests is refused: that is the guard against confident nonsense."""
    for d in doors:
        for k in ("against", "proves", "clears", "owner", "evidence"):
            if not d.get(k):
                raise ValueError("a door without '%s'" % k)
    # One product on many hosts is one door with many hosts, not ten doors that fill the list.
    by = {}
    for d in sorted(doors, key=lambda d: (-d["sum"], d["product"], d["host"])):
        k = (d["product"], d["flaw"], d["sum"])
        if k in by:
            by[k]["hosts"].append(d["host"])
        else:
            by[k] = dict(d, hosts=[d["host"]])
    out = list(by.values())
    for d in out:
        d.pop("host", None)
        d["tier"] = "check first" if d["sum"] >= 8 else "check next" if d["sum"] >= 5 else "low"
    return out + [dict({k: v for k, v in o.items() if k != "host"}, hosts=[], points={}, sum=0, tier="always check") for o in OUTSIDE]


def scripts(records):
    """Two facts that are never mixed: the page ALLOWS scripts from there, the page LOADS them."""
    out = {}
    for m in records:
        h = m.get("http") or {}
        policy = " ".join(re.findall(r"(?im)^content-security-policy:.*$", str(m.get("data") or "")))
        loads = " ".join(re.findall(r"<script[^>]+src=[\"']?([^\"' >]+)", str(h.get("html") or ""), re.I))
        for w in SCRIPT_WATCH:
            rx = r"(?<![\w-])%s(?![\w.-])" % re.escape(w)
            how = "loads" if re.search(rx, loads) else "allows" if re.search(rx, policy) else ""
            if how:
                out[(m["ip_str"], w)] = "%s: the page %s scripts from %s, a domain that served bad code. It endangers visitors, it is no way into the server" % (m["ip_str"], how, w)
    return sorted(set(out.values()))


def run(incident_at, addresses, get, as_of=None):
    at, as_of = when(incident_at), as_of or datetime.datetime.now(UTC)
    if at > as_of:
        raise ValueError("the incident lies in the future")
    ips = expand(addresses)
    use, cov, recs = ips[:ADDRESS_CAP], {"addresses": len(ips), "skipped": max(0, len(ips) - ADDRESS_CAP), "ok": 0, "empty": 0, "refused": 0, "error": 0}, []
    for n, ip in enumerate(use):
        r = fetch(ip, get)
        cov[r["state"]] += 1
        recs += r["records"]
        if r["state"] == "refused" and n >= 2 and not cov["ok"]:
            cov["skipped"] += len(use) - n - 1
            break
    svc = services(recs)
    cov["oldest"] = str(min((m["_at"] for m in recs), default=as_of).date()) if recs else ""
    # Many services quiet since the same day: Shodan paused, not the company.
    last = [ms[-1]["_at"].date() for ms in svc.values() if silence([m["_at"] for m in ms], as_of)["label"] == "clear"]
    many = [ms for ms in svc.values() if len({m["_at"] for m in ms}) >= MIN_SEEN]
    quiet_day = len(many) >= 4 and any(last.count(d) >= len(many) / 2 for d in set(last))
    doors = [d for d in (door(k, ms, at, as_of, quiet_day) for k, ms in svc.items()) if d]
    notes = []
    if quiet_day:
        notes.append("Half of all services went quiet on one day. That is a pause of Shodan, so silence counts for nothing here.")
    if cov["refused"] or cov["error"]:
        notes.append("%d address(es) were NOT CHECKED: the source refused or failed." % (cov["refused"] + cov["error"]))
    if cov["skipped"]:
        notes.append("%d address(es) were left out (at most %d in one run)." % (cov["skipped"], ADDRESS_CAP))
    if cov["oldest"] and when(cov["oldest"]) > at - datetime.timedelta(days=30):
        notes.append("The stored history begins on %s. What was there before is not known." % cov["oldest"])
    return {"incident_at": at.isoformat(), "as_of": as_of.isoformat(), "coverage": cov, "doors": rank(doors), "scripts": scripts([m for m in recs if m["_at"] <= at]), "notes": notes,
            "not_checked": ["live names, pages and mail records: nothing was opened or looked up at the company"]}


def expand(addresses):
    out = []
    for a in addresses:
        net = ipaddress.ip_network(str(a).strip(), strict=False)
        if net.version != 4 or net.num_addresses > 1024 or not net.is_global:
            raise ValueError("%s: public IPv4 addresses, at most a /22 in one line" % a)
        out += [str(x) for x in (net.hosts() if net.num_addresses > 2 else net)]
    if not out:
        raise ValueError("no address: a stored-only run discovers nothing by itself")
    return list(dict.fromkeys(out))


def _shodan(path, q):
    import requests
    try:
        r = requests.get("https://api.shodan.io" + path, params=dict(q, key=os.environ.get("SHODAN_API_KEY", "")), timeout=60, allow_redirects=False)
        return r.status_code, r.json() if r.status_code == 200 else {}
    except (requests.RequestException, ValueError) as e:
        raise RuntimeError(type(e).__name__) from None          # the text of the fault holds the key


def main(argv=None):
    import egress
    a = argv or sys.argv[1:]
    opt = dict(zip(a[::2], a[1::2]))
    import kev
    kev.load()                       # the list of attacked flaws, before the door closes
    egress.arm()
    out = os.path.join(opt["--out"], "entry_points.json")
    try:
        with open(opt["--scope"], encoding="utf-8") as fh:
            scope = json.load(fh)
        d = run(opt["--incident-at"], scope, _shodan)
        d["receipt"] = egress.receipt()
        d["nothing_sent"] = not d["receipt"]["blocked"] and set(d["receipt"]["contacted"]) <= egress.PROVIDERS
    except ValueError as e:
        d = {"error": str(e)[:200]}
    except Exception as e:
        d = {"error": "a fault: %s" % type(e).__name__}
    with open(out + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(out + ".tmp", out)
    return 1 if d.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())

"""threats.py - who would attack THIS company in THIS country, and why. The brain of the GEOPOL report.

Until 31 Dec 2026 the report took its groups from a fixed list of five: a bank in Angola got the same four names, points and sentences as a
factory in Germany, and the only number in it came from servers in other countries. Now every name has to earn its place:

    place   3 a case in this country, 2 in this part of the world, 1 anywhere
    trade   3 it goes for this kind of company, 1 it takes everybody
    door    3 its way in stands open in this country, 2 open but the owner must be confirmed, 1 open in another country of the group, or the
              way goes through people and can not be seen from outside, 0 not seen
    fresh   1 it was active in the last 12 months
    minus 2 when the police broke it up

8 to 10 = CRITICAL, 6 and 7 = HIGH, 4 and 5 = MEDIUM. Below that, or when the group does not work in this part of the world: "left out", with the
reason. PURE: cases and groups come from threat_library.json and from the deep research of this run (THREAT_CONTEXT, each with its
source). No model decides here, and nothing says "will": the report says who could, and why.
"""
import datetime
import json
import os
import re
import time

import groupfacts
import places

HERE = os.path.dirname(os.path.abspath(__file__))
AFRICA = set("AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG ER ET GA GH GM GN GQ GW KE KM LR LS LY MA MG ML MR MU MW MZ NA NE NG RW SC SD SL SN SO SS ST SZ TD TG TN TZ UG ZA ZM ZW".split())
AMERICAS = set("AR BO BR CA CL CO CR CU DO EC GT HN JM MX NI PA PE PY SV US UY VE".split())
ASIA = set("AE AM AZ BD BH CN GE HK ID IL IN IQ IR JO JP KG KH KR KW KZ LA LB LK MM MN MY NP OM PH PK QA SA SG TH TJ TM TR TW UZ VN YE".split())
EUROPE = places.EU | set("AL BA CH GB IS LI MC MD ME MK NO RS UA".split())
# ways in -> the kinds of findings (`ft`) that open them
WAYS = {"remote": ("vpn_appliance", "edge_appliance", "remote_admin", "rdp", "ike_v1", "exposed_panel", "exchange_onprem", "snmp_exposed", "control_plane"),
        "flaw": ("vuln_tagged", "eol_software", "edge_appliance", "exchange_onprem"),
        "web": ("nonprod_exposed", "exposed_panel", "open_listing", "control_plane", "ops_console", "ai_exposed"),
        "data": ("db_exposed", "nas_exposed", "backup_console", "open_listing", "bucket_open", "key_in_page"),
        "ot": ("ot_exposed", "ics")}
UNSEEN = {"people": "people", "supplier": "supplier", "flood": "flood"}
WAY_NAME = {"remote": "Remote access and network devices", "flaw": "Software with a known flaw", "web": "Test systems, admin pages and web programs", "data": "Databases, backups and file shares", "ot": "Control systems",
            "people": "People: false mails, stolen codes, helpers inside", "supplier": "Suppliers and telephone networks", "flood": "Floods of requests"}
RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def region(cc):
    for name, s in (("AFRICA", AFRICA), ("AMERICAS", AMERICAS), ("ASIA", ASIA), ("EUROPE", EUROPE), ("OCEANIA", {"AU", "NZ"}), ("RUSSIA", {"RU", "BY"})):
        if cc in s:
            return name
    return ""


def library():
    with open(os.path.join(HERE, "threat_library.json"), encoding="utf-8") as fh:
        return json.load(fh)


_waited = set()


def _wait_for(path):
    """In version 1 the web is asked beside the engine (webapp outside.py). The last pages wait for it, once and only so long (THREAT_WAIT_S)."""
    end = time.monotonic() + float(os.environ.get("THREAT_WAIT_S") or 0)
    while path and path not in _waited and not os.path.exists(path) and time.monotonic() < end:
        time.sleep(1)
    _waited.add(path)


def context(path=None):
    """What the deep research of this run proved: {"cases": [...], "money": {...}}. {} for a first result."""
    path = path or os.environ.get("THREAT_CONTEXT") or ""
    _wait_for(path)
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _shelf(cc, sector):
    import leakwatch
    return os.path.join(leakwatch._dir(), "cases_%s_%s.json" % (re.sub(r"\W", "", cc or "xx"), re.sub(r"\W", "", sector or "all")))


def remember(cases, cc, sector):
    """Public cases that one deep research found help the next company in the same country and trade. What concerns the customer himself stays in his run."""
    try:
        old = recall(cc, sector)
        new = {(c["day"], c["who"]): c for c in old + [c for c in cases if not c.get("own")]}
        p = _shelf(cc, sector)
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(sorted(new.values(), key=lambda c: c["day"], reverse=True)[:60], fh, ensure_ascii=False)
        os.replace(p + ".tmp", p)
    except (OSError, KeyError, TypeError, ValueError):
        pass


def recall(cc, sector):
    try:
        with open(_shelf(cc, sector), encoding="utf-8") as fh:
            return [c for c in json.load(fh) if isinstance(c, dict) and c.get("day") and c.get("who")]
    except (OSError, ValueError):
        return []


def _once(cases):
    """The same case from two sources stands once: same month, same first word of the victim."""
    out, seen = [], set()
    for c in cases:
        k = (str(c.get("day"))[:7], re.sub(r"[^a-z0-9]", "", str(c.get("who") or "").lower())[:6])
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def _age(day, today):
    m = re.match(r"(\d{4})-(\d\d)(?:-(\d\d))?$", str(day or ""))
    return (today - datetime.date(int(m.group(1)), min(12, max(1, int(m.group(2)))), min(28, int(m.group(3) or 28)))).days if m else 99999


# ---------------------------------------------------------------- the findings by country
def by_country(fj):
    """{cc: {"findings": [{id, sev, ft, title, hosts}], "ask": [...]}}. A finding with servers in three countries stands in all three, each time
    only with the servers of that country. "" = no country known (names, mail and DNS of the whole company)."""
    out = {}

    def put(cc, key, f, hosts):
        out.setdefault(cc, {"findings": [], "ask": []})[key].append({"id": f.get("id"), "sev": f.get("sev"), "ft": f.get("ft") or "", "title": str(f.get("title") or ""), "hosts": hosts})
    for f in fj.get("findings") or []:
        if f.get("ask"):
            continue
        per = {}
        for o in f.get("observed") or []:
            a = str(o.get("address") or "")
            if a:
                per.setdefault(str(o.get("cc") or "").upper(), []).append(a + (":%s" % o["port"] if o.get("port") else ""))
        for cc, hosts in (per or {str(f.get("country") or "").upper(): []}).items():
            put(cc, "findings", f, list(dict.fromkeys(hosts)))
    for q in ((fj.get("target") or {}).get("owned") or {}).get("owner_cards") or []:
        hosts = [str(o.get("address")) + (":%s" % o["port"] if o.get("port") else "") for o in q.get("observed") or [] if o.get("address")]
        put(str(q.get("country") or "").upper(), "ask", q, list(dict.fromkeys(hosts or [str(e).split()[0] for e in q.get("evidence") or [] if str(e).split()])))
    for v in out.values():
        for k in v:
            v[k].sort(key=lambda f: RANK.get(f["sev"], 4))
    return out


def view(fj, focus):
    """The findings by country. When nobody named a country the whole company is one view: there is nothing to put second."""
    split = by_country(fj)
    if focus:
        return split
    one, seen = {"findings": [], "ask": []}, {}
    for v in split.values():
        for k in one:
            for f in v[k]:
                if (k, f["id"]) in seen:
                    seen[(k, f["id"])]["hosts"] += f["hosts"]
                else:
                    seen[(k, f["id"])] = dict(f, hosts=list(f["hosts"]))
                    one[k].append(seen[(k, f["id"])])
    for k in one:
        one[k].sort(key=lambda f: RANK.get(f["sev"], 4))
    return {"": one}


def serious(rows):
    return [f for f in rows if f["sev"] in ("CRITICAL", "HIGH")]


def doors(split, focus):
    """{way: {"here": [...], "ask": [...], "group": [...]}} - what stands open for each way in."""
    out = {}
    for way, kinds in WAYS.items():
        pick = lambda rows: [f for f in rows if f["ft"] in kinds and f["hosts"]]                          # noqa: E731,B023
        here = split.get(focus) or {"findings": [], "ask": []}
        out[way] = {"here": pick(here["findings"]), "ask": pick(here["ask"]), "group": [dict(f, cc=cc) for cc, v in split.items() if cc and cc != focus for f in pick(v["findings"])]}
    return out


# ---------------------------------------------------------------- the points
def activity(today, rows=None):
    """{letters of a group's name: posts in the last 90 days} from the list of RansomLook that we collect. {} = we do not have the list."""
    if rows is None:
        try:
            import leakwatch
            rows = list(leakwatch._rows("RansomLook"))
        except Exception:
            rows = []
    since = datetime.datetime(today.year, today.month, today.day, tzinfo=datetime.timezone.utc).timestamp() - 90 * 86400
    out = {}
    for r in rows:
        if (r.get("seen") or 0) >= since:
            k = re.sub(r"[^a-z0-9]", "", str(r.get("by") or "").lower())
            out[k] = out.get(k, 0) + 1
    return out


def score(g, focus, sector, dr, cases, today, posts=0):
    """-> {"place", "trade", "door", "fresh", "sum", "out": reason or "", "way", "hosts", "find"}. PURE."""
    reg = region(focus)
    if focus and g.get("only") and reg not in g["only"] and focus not in g["countries"]:
        return {"out": "It works in other parts of the world. We know no case near you"}
    if g.get("must_sector") and sector not in g["sectors"]:
        return {"out": "It goes for other kinds of companies"}
    mine = [c for c in cases if c.get("group") == g["id"]]
    place = 3 if focus and (focus in g["countries"] or any(focus in [c["cc"]] + c.get("also", []) for c in mine)) else 2 if reg and reg in g["regions"] and not g.get("world") else 1
    trade = 3 if sector in g["sectors"] or any(c.get("sector") == sector for c in mine) else 1 if not g["sectors"] else 0
    door, way, rows = 0, "", []
    for w in g["ways"] or ["unknown"]:
        d = dr.get(w)
        n = 1 if d is None else 3 if d["here"] else 2 if d["ask"] else 1 if d["group"] else 0
        if n > door:
            door, way, rows = n, w, [] if d is None else d["here"] or d["ask"] or d["group"]
    last = max([str(g.get("last") or "")] + [str(c.get("day") or "") for c in mine])
    fresh = int(posts > 0 or _age(last, today) <= 365)
    s = place + trade + door + fresh - (2 if g.get("broken") else 0)
    return {"place": place, "trade": trade, "door": door, "fresh": fresh, "sum": max(0, s), "out": "" if s >= 4 else "Too little speaks for it",
            "way": way, "hosts": [h for r in rows for h in r["hosts"]][:6], "find": [r["id"] for r in rows if r["id"]][:4], "cases": mine}


def tier(n):
    return "CRITICAL" if n >= 8 else "HIGH" if n >= 6 else "MEDIUM"


def near(cases, focus, sector, today, own=()):
    """Cases for the page "what happened around you", the nearest first: own group, own country, same trade in the region, same trade anywhere."""
    reg, out = region(focus), []
    for c in cases:
        ccs = [c.get("cc")] + (c.get("also") or [])
        trade = sector in [c.get("sector")] + (c.get("hits") or [])
        n = 9 if c.get("own") else 0
        n = n or (8 if focus in ccs and trade else 6 if focus in ccs else 5 if trade and reg and region(c.get("cc")) == reg else 3 if trade else 0)
        if n and _age(c.get("day"), today) < (4 * 365 if n >= 6 else 550):
            out.append(dict(c, near=n))
    return sorted(out, key=lambda c: (-c["near"], _age(c["day"], today)))


def from_list(focus, sector, known):
    """More groups to choose from: the public list names victims of this trade in this very country. No case of the last year stands behind it, so such
    a group never gets more than MEDIUM. Its ways in come from its methods."""
    out = []
    for t in groupfacts.more(places.name(focus) if focus else "", sector, known):
        how = groupfacts.methods(t["name"], 6)
        ids = {m["id"] for m in how}
        ways = [w for w, i in (("remote", {"T1133", "T1078"}), ("flaw", {"T1190"}), ("people", {"T1566", "T1621", "T1111"}), ("supplier", {"T1195", "T1199"})) if ids & i]
        out.append({"id": "list-" + groupfacts.squash(t["name"]), "name": t["name"], "kind": "Group from the public list", "from": places.name(t["state"]) or "Unknown", "countries": [focus], "regions": [], "sectors": [sector], "ways": ways, "last": "",
                    "does": "The public list names victims of your trade in your country. We know no case of the last year.", "stops": list(dict.fromkeys(m["stops"] for m in how))[:3] or ["Install updates of edge devices first"], "src": "MISP galaxy", "url": "https://github.com/MISP/misp-galaxy", "top": 5})
    return out


# ---------------------------------------------------------------- the report
def yours(fj, focus, actors, ask=()):
    """The products that were really seen at this company, the chosen country first, and which of its groups come in through such a product. Nothing seen = no row."""
    import products
    way = lambda g: "flaw" if g in ("Web", "Development") else "data" if g == "Storage and backup" else "remote"             # noqa: E731
    group = {p.name: p.group for p in products.BY_KEY.values()}
    flaws = {}
    for r in (fj.get("radar") or {}).get("rows") or []:
        for h in list(r.get("hosts") or []) + list(r.get("maybe") or []):
            flaws.setdefault(str(h), []).append(r)
    out = []
    for d in (fj.get("outlook") or {}).get("doors") or []:
        hosts = [str(h) for h in d.get("hosts") or []]
        hit = [r for h in hosts for r in flaws.get(h.rsplit(":", 1)[0], []) if str(r.get("vendor") or "-").split()[0].lower() in str(d.get("product") or "").lower()]
        cve = str(d.get("flaw") or "") or (hit[0]["cve"] if hit else "")
        who = [a["name"] for a in actors if a["way"] in (way(group.get(d.get("product"), "")), "flaw" if cve else "")][:3]
        out.append({"product": str(d.get("product") or ""), "hosts": hosts[:3], "more": max(0, len(hosts) - 3), "countries": list(d.get("countries") or [])[:4], "here": not focus or focus in (d.get("countries") or []), "flaw": cve, "who": who, "why": str((d.get("evidence") or [""])[0])[:120]})
    for f in ask:                                              # a server beside theirs, in the chosen country: what it is, and the question whose it is
        ways = [w for w, k in WAYS.items() if f["ft"] in k]
        if ways and f["hosts"]:
            out.append({"product": str(f["title"]).split(" \u2014 ")[-1][:60], "hosts": f["hosts"][:3], "more": max(0, len(f["hosts"]) - 3), "countries": [focus] if focus else [], "here": True, "ask": True, "flaw": "", "who": [a["name"] for a in actors if a["way"] in ways][:3], "why": ""})
    out.sort(key=lambda r: (not r["here"], not r["flaw"], bool(r.get("ask"))))
    return out[:9]


def build(fj, sector, aligned=False, ctx=None, today=None, acts=None):
    """findings.json -> geopol.json."""
    today, ctx, lib = today or datetime.date.today(), context() if ctx is None else ctx, library()
    t, i = fj.get("target") or {}, fj.get("identity") or {}
    focus = str(i.get("seed_country") or t.get("country") or "").upper()
    split = view(fj, focus)
    dr = doors(split, focus)
    cases = _once((ctx.get("cases") or []) + lib["cases"] + recall(focus, sector))
    actors, left, act = [], [], activity(today) if acts is None else acts
    pool = lib["aligned"] if aligned else lib["groups"] + from_list(focus, sector, [n for g in lib["groups"] for n in (g["name"], g.get("mitre") or "")])
    for g in pool:
        n = act.get(re.sub(r"[^a-z0-9]", "", g["name"].lower()), 0)
        s = score(g, focus or ("RU" if aligned else ""), sector, dr, cases, today, n)
        row = {k: g.get(k) for k in ("id", "name", "kind", "from", "does", "stops", "src", "url")}
        if s["out"]:
            left.append(dict(row, why=s["out"]))
            continue
        s["sum"] = min(s["sum"], g.get("top") or 10)
        actors.append(dict(row, tier=tier(s["sum"]), title=g["name"], band=g["kind"], points={k: s[k] for k in ("place", "trade", "door", "fresh", "sum")}, broken=bool(g.get("broken")), posts=n, methods=groupfacts.methods(g.get("mitre") or g["name"], 3),
                           way=s["way"], wayName=WAY_NAME.get(s["way"], ""), hosts=s["hosts"], findings=s["find"], linkedFindingId=(s["find"] or [None])[0],
                           cases=[{k: c.get(k) for k in ("day", "cc", "who", "what", "src", "claim")} for c in s["cases"]][:3]))
    actors.sort(key=lambda a: (-a["points"]["sum"], -a["points"]["place"], -a["points"]["door"], a["name"]))
    left += [dict(a, why="It has fewer points than the others") for a in actors[6:]]
    actors = actors[:6]
    here = split.get(focus) or {"findings": [], "ask": []}
    ways = [{"way": w, "name": WAY_NAME[w], "here": [h for f in d["here"] for h in f["hosts"]][:6], "ask": [h for f in d["ask"] for h in f["hosts"]][:6], "group": len({h for f in d["group"] for h in f["hosts"]}),
             "ids": [f["id"] for f in d["here"] + d["ask"]][:5], "who": [a["name"] for a in actors if a["way"] == w]} for w, d in dr.items() if d["here"] or d["ask"] or d["group"]]
    ways += [{"way": w, "name": WAY_NAME[w], "here": [], "ask": [], "group": 0, "ids": [], "unseen": True, "who": [a["name"] for a in actors if a["way"] == w]} for w in ("people", "supplier")]
    others = [{"cc": cc, "name": places.name(cc) or cc, "critical": sum(f["sev"] == "CRITICAL" for f in v["findings"]), "high": sum(f["sev"] == "HIGH" for f in v["findings"]), "medium": sum(f["sev"] == "MEDIUM" for f in v["findings"]),
               "ask": len(v["ask"]), "first": (v["findings"] or v["ask"])[0]["title"], "hosts": (v["findings"] or v["ask"])[0]["hosts"][:2]} for cc, v in split.items() if cc and cc != focus and (v["findings"] or v["ask"])]
    others.sort(key=lambda o: (-o["critical"], -o["high"], -o["medium"], o["name"]))
    show = near(cases, focus, sector, today)
    return {"schema": "herkos.geopol/2", "customer": t.get("company"), "date": today.isoformat(), "country": focus, "countryName": places.name(focus), "sector": sector,
            "here": {"findings": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in here["findings"]], "ask": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in here["ask"]]},
            "actors": actors, "left": left, "cases": [{k: c.get(k) for k in ("day", "cc", "who", "what", "src", "url", "claim", "own", "near")} for c in show][:9], "ways": ways, "path": path(actors, ways),
            "others": others, "news": ctx.get("country") or {}, "signs": fj.get("attacked") or {}, "deep": bool(ctx.get("cases")), "searched": bool(ctx.get("cases")) or "thrown" in ctx, "yours": yours(fj, focus, actors, here["ask"]), "version": 2 if os.environ.get("HERKOS_VERSION") == "2" else 1, "sectorContext": ""}


def path(actors, ways):
    """The most likely way through THIS company: the best group whose way in is visible here, with real servers. {} = none."""
    a = next((a for a in actors if a["hosts"] and a["points"]["door"] >= 2 and not a["broken"]), None) or next((a for a in actors if a["points"]["door"]), None)
    return {"who": a["name"], "way": a["wayName"], "hosts": a["hosts"], "ids": a["findings"], "sure": a["points"]["door"] == 3, "does": a["does"], "stops": a["stops"]} if a else {}

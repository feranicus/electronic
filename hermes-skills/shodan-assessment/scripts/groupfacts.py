"""groupfacts.py - what the public lists know about attacker groups: how they work, and whom they went for.

    MITRE ATT&CK   the methods of about 180 groups and many blackmail programs. Commercial use is allowed with this notice:
                   "(c) 2026 The MITRE Corporation. This work is reproduced and distributed with the permission of The MITRE Corporation."
    MISP galaxy    about 860 groups, for some of them countries and trades of their victims (CC0 1.0, CIRCL and contributors)

Both come from one place, the MISP galaxy files on GitHub. The web app renews them once a week (renew), a copy lies beside this file for the
first start and for a day without network. Only the methods in PLAIN are kept: 22 that a manager understands and can do something
against, of about 700. NOTHING HERE SAYS THAT A GROUP WORKS NEAR THE CUSTOMER: that is threats.py, with cases.
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = "https://raw.githubusercontent.com/MISP/misp-galaxy/main/clusters/"
FILES = ("threat-actor.json", "mitre-intrusion-set.json", "mitre-malware.json", "mitre-attack-pattern.json")
WEEK_S = 7 * 86400
NOTICE = "(c) 2026 The MITRE Corporation. This work is reproduced and distributed with the permission of The MITRE Corporation."
# id -> (rank: small = more useful to know first, in plain words, what stops it)
PLAIN = {
    "T1190": (1, "Breaks in through a flaw in a public server", "Install updates of edge devices first"),
    "T1133": (1, "Comes in through VPN and remote access", "Take management ports and old VPN off the internet"),
    "T1078": (2, "Signs in with stolen passwords", "Passkeys instead of SMS codes"),
    "T1110": (2, "Guesses passwords in large numbers", "Lock an account after ten wrong tries"),
    "T1566": (2, "Sends false mails with a file or a link", "Mark mails from outside and train with real examples"),
    "T1621": (2, "Asks for the second factor until somebody says yes", "Passkeys instead of SMS codes"),
    "T1111": (2, "Catches one-time codes", "Passkeys instead of SMS codes"),
    "T1195": (3, "Comes in through a supplier's software", "Know which supplier may enter, and when"),
    "T1199": (3, "Comes in through a partner's access", "Know which supplier may enter, and when"),
    "T1189": (3, "Puts a trap on a website people visit", "Keep browsers up to date by force"),
    "T1003": (4, "Steals passwords from the memory of a computer", "No administrator rights for daily work"),
    "T1021": (4, "Moves from computer to computer inside", "Separate the office network from the servers"),
    "T1505.003": (4, "Leaves a hidden door on a web server", "Watch for new files on web servers"),
    "T1219": (4, "Uses normal remote help programs", "Allow one remote help program and block the others"),
    "T1562": (5, "Switches the protection off", "An alarm when protection goes silent"),
    "T1657": (5, "Moves money away", "A second person approves large payments inside the payment system"),
    "T1486": (5, "Encrypts the data", "A backup that nobody can delete, tested"),
    "T1490": (5, "Deletes the backups first", "A backup that nobody can delete, tested"),
    "T1485": (5, "Destroys data for good", "A backup that nobody can delete, tested"),
    "T1567": (6, "Carries data away through cloud storage", "Limit which servers may talk to the outside"),
    "T1048": (6, "Carries data away through hidden channels", "Limit which servers may talk to the outside"),
    "T1498": (6, "Floods the network until it stops", "Agree on flood protection with the network provider"),
}
_mem = {}


def squash(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _meta(v):
    m = v.get("meta")
    return m if isinstance(m, dict) else {}


def _names(v):
    n = re.sub(r" - [GS]\d{4}$", "", str(v.get("value") or ""))
    syn = _meta(v).get("synonyms")
    return [n] + [str(x) for x in (syn if isinstance(syn, list) else [])]


def distil(actors, sets, malware, patterns, day=""):
    """The four files -> {"date", "methods": {name: [ids]}, "targets": [{name, countries, sectors, state}]}. PURE."""
    ext = {}
    for p in patterns.get("values") or []:
        i = str(_meta(p).get("external_id") or "")
        ext[p.get("uuid")] = i if i in PLAIN else i.split(".")[0] if i.split(".")[0] in PLAIN else ""
    methods = {}
    for v in (sets.get("values") or []) + (malware.get("values") or []):
        ids = {ext.get(r.get("dest-uuid")) for r in v.get("related") or [] if isinstance(r, dict) and r.get("type") == "uses"} - {"", None}
        program = bool(re.search(r" - S\d{4}$", str(v.get("value") or "")))
        if program and "T1486" not in ids:                       # of the programs only those that encrypt: they give their group the name
            continue
        for n in _names(v) if ids else []:
            k = squash(n)
            if len(k) >= 4:
                methods[k] = sorted(set(methods.get(k, [])) | ids, key=lambda i: (PLAIN[i][0], i))
    targets = []
    for v in actors.get("values") or []:
        m = _meta(v)
        lands = [str(x) for k in ("cfr-suspected-victims", "suspected-victims") for x in (m.get(k) if isinstance(m.get(k), list) else [])]
        trades = [str(x) for k in ("cfr-target-category", "targeted-sector") for x in (m.get(k) if isinstance(m.get(k), list) else [])]
        if lands and trades:
            targets.append({"name": str(v.get("value"))[:60], "syn": sorted({squash(x) for x in _names(v)} - {""})[:12], "countries": sorted(set(lands))[:80], "sectors": sorted(set(trades))[:20], "state": str(m.get("country") or "")[:2].upper()})
    return {"date": day, "methods": methods, "targets": targets}


def _shelf():
    import leakwatch
    return os.path.join(leakwatch._dir(), "group_facts.json")


def load():
    """The renewed copy, or the one beside this file. Read once for each file state."""
    for p in (_shelf(), os.path.join(HERE, "group_facts.json")):
        try:
            k = (p, os.path.getmtime(p))
            if k not in _mem:
                with open(p, encoding="utf-8") as fh:
                    d = json.load(fh)
                if len(d["methods"]) < 50 or not d["targets"]:
                    continue
                _mem.clear()
                _mem[k] = d
            return _mem[k]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {"date": "", "methods": {}, "targets": []}


def renew(get=None, now=None):
    """Once a week, in the web app. A half answer never replaces a good copy. -> True when there is a new one."""
    now, p = now or time.time(), _shelf()
    try:
        if now - os.path.getmtime(p) < WEEK_S:
            return False
    except OSError:
        pass
    if get is None:
        if os.environ.get("SHIP_GATES_OFFLINE") == "1":
            return False
        import leakwatch
        get = leakwatch._get
    try:
        d = distil(*[get(RAW + f) for f in FILES], day=time.strftime("%Y-%m-%d", time.gmtime(now)))
        old = load()
        if len(d["methods"]) < 0.7 * len(old["methods"]) or len(d["targets"]) < 0.7 * len(old["targets"]):
            raise ValueError("smaller than the old copy")
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        os.replace(p + ".tmp", p)
        return True
    except Exception as e:
        print(json.dumps({"evt": "group_facts", "err": type(e).__name__}), file=sys.stderr)
        return False


def methods(name, most=4):
    """[{id, does, stops}] of a group, the way in first. [] = the lists do not know it, and then nothing is said."""
    ids = load()["methods"].get(squash(name)) or []
    return [{"id": i, "does": PLAIN[i][1], "stops": PLAIN[i][2]} for i in ids if i in PLAIN][:most]


# ---------------------------------------------------------------- more groups to choose from
TRADES = {"finance": r"financ|bank|insur", "telecom": r"telecom", "energy": r"energ|electric|oil|gas|utilit", "government": r"government|administration|diplom|military", "defence": r"defen[cs]e|military|aerospace",
          "healthcare": r"health|pharma|hospital|medical", "manufacturing": r"manufactur|industr|engineering", "automotive": r"automot", "transport": r"transport|aviation|shipping|logist", "technology": r"tech|software", "retail": r"retail|e-?commerce",
          "education": r"educat|universit"}


def more(country_name, sector, known=()):
    """Groups of the public list that hit this trade in this very country and are not in our library. Both must be named there."""
    rx, land = TRADES.get(sector or ""), str(country_name or "").lower()
    if not rx or not land:
        return []
    have = {squash(k) for k in known}
    return [t for t in load()["targets"] if any(c.lower() == land for c in t["countries"]) and any(re.search(rx, s, re.I) for s in t["sectors"]) and not have & (set(t["syn"]) | {squash(t["name"])})]


if __name__ == "__main__":                # python groupfacts.py <folder with the four files> <day>  -> group_facts.json beside this file
    d = distil(*[json.load(open(os.path.join(sys.argv[1], f), encoding="utf-8")) for f in FILES], day=sys.argv[2])
    with open(os.path.join(HERE, "group_facts.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(dict({"_notice": NOTICE + " MISP galaxy: CC0 1.0."}, **d), fh, ensure_ascii=False, separators=(",", ":"))
    print(len(d["methods"]), "names with methods,", len(d["targets"]), "groups with victims")

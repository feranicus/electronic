"""losses.py - what an attack would cost THIS company in THIS country. The brain of the C-BIQ report.

Until 31 Dec 2026 each kind of finding had a fixed price: "exposed VPN = 25 to 90 million euros", the same for a small bank in Angola and for a
car maker. The report said "10,000 Monte-Carlo runs" and none was made; both charts were drawn numbers. Servers of other
countries were priced too. Now:

    size        from the company's own published numbers of THIS country (deep research, with the source). Unknown = no money in the
                report, only parts of a year's income, and the questions to ask
    three cases money stolen, standstill, data stolen. Not one price for each finding: ten open ports are one break-in, not ten
    chance      our assumption, written in the report, higher when doors of this country stand open
    simulation  RUNS years are really rolled, always with the same start number, so the same input gives the same report
    repairs     each one rolled again; the difference is what it is worth in a year

A model with open assumptions, not a measurement. Every assumption is in ASSUME and is printed.
"""
import hashlib
import math
import random

import threats

RUNS = 10000
# yearly chance of each case with no open door, and what one case costs (low, likely, high). Parts of a year's income, except for theft from a bank.
ASSUME = {"theft": {"chance": 0.10, "part": (0.0005, 0.003, 0.03), "bank_usd": (370000, 1000000, 10000000)},
          "stop": {"chance": 0.08, "days": (1, 4, 14), "lost": 0.6, "repair": (0.003, 0.01, 0.03)},
          "data": {"chance": 0.08, "part": (0.003, 0.015, 0.06)}}
INCOME_OF_ASSETS = 0.10          # a bank's yearly income when only its total assets are known
NAMES = {"theft": "Money is stolen", "stop": "The business stands still", "data": "Customer data is stolen"}
TELL = {"theft": "Transfers through the business app, stolen codes or a helper inside", "stop": "Encryption, a flood of requests or a supplier that fails", "data": "Copies of customer files, then blackmail"}
# which open doors make which case more likely
FEEDS = {"theft": ("web",), "stop": ("remote", "flaw", "ot"), "data": ("remote", "flaw", "data", "web")}
REPAIRS = (("A second person approves large payments inside the payment system", {"theft": 0.4}, "always"),
           ("Passkeys instead of SMS codes", {"theft": 0.6, "data": 0.9}, "always"),
           ("Take management ports, clusters and old VPN off the internet", {"stop": 0.6, "data": 0.6}, "remote"),
           ("Install the open security updates", {"stop": 0.7, "data": 0.7}, "flaw"),
           ("A backup that nobody can delete, tested", {"stop": 0.45}, "always"),
           ("A limit on how many records one visitor can read", {"data": 0.7}, "always"))
ASK = ("Income of one day in this country", "Largest payment one person can send alone", "Hours without the main system until it hurts", "Number of customers in this country", "What the cyber insurance pays, and what it excludes")


def income(money, sector):
    """(yearly income or None, how we know it)."""
    if money.get("income"):
        return float(money["income"]), "published"
    if sector == "finance" and money.get("total_assets"):
        return float(money["total_assets"]) * INCOME_OF_ASSETS, "estimated from the total assets"
    return None, ""


def open_doors(split, focus):
    dr, out = threats.doors(split, focus), {}
    for case, ways in FEEDS.items():
        here = {f["id"] for w in ways for f in dr[w]["here"] if f["sev"] in ("CRITICAL", "HIGH")}
        ask = {f["id"] for w in ways for f in dr[w]["ask"] if f["sev"] in ("CRITICAL", "HIGH")}
        out[case] = {"here": sorted(here), "ask": sorted(ask), "times": round(min(2.0, 1 + (0.5 if here else 0) + 0.25 * max(0, len(here) - 1) + (0.25 if ask else 0) + 0.1 * max(0, len(ask) - 1)), 2)}
    return out


def cost(case, year, bank, cap=None):
    """(low, likely, high) of one event. year = income of a year (1.0 when nothing is known, then the result is a part of it)."""
    a = ASSUME[case]
    if case == "stop":
        return tuple(d / 365.0 * a["lost"] * year + r * year for d, r in zip(a["days"], a["repair"]))
    if case == "theft" and bank:
        r = a["bank_usd"]
        return tuple(min(x, cap) for x in r) if cap else r
    return tuple(p * year for p in a["part"])


def _draw(rnd, lo, li, hi):
    if hi <= lo:
        return lo
    a, b = 1 + 4 * (li - lo) / (hi - lo), 1 + 4 * (hi - li) / (hi - lo)
    return lo + rnd.betavariate(a, b) * (hi - lo)


def roll(cases, seed, runs=RUNS, less=None):
    """`runs` years, really rolled. cases: {name: (chance, (low, likely, high))}. less: {name: factor on the chance}. -> sorted yearly losses."""
    out, less = [], less or {}
    for n, (name, (chance, c)) in enumerate(sorted(cases.items())):
        rnd = random.Random(int(hashlib.sha256(("%s|%s" % (seed, name)).encode()).hexdigest()[:12], 16))      # its own dice, so that a repair changes only its own case
        lam = chance
        for y in range(runs):
            u, p = rnd.random(), math.exp(-lam)
            hits, acc = 0, p
            while u > acc and hits < 12:
                hits += 1
                p *= lam / hits
                acc += p
            keep = [(_draw(rnd, *c), rnd.random()) for _ in range(hits)]
            loss = sum(v for v, q in keep if q < less.get(name, 1.0))
            if n == 0:
                out.append(loss)
            else:
                out[y] += loss
    return sorted(out)


def mean(v):
    return sum(v) / len(v) if v else 0.0


def pct(v, q):
    return v[min(len(v) - 1, int(q * len(v)))] if v else 0.0


def build(fj, sector, ctx=None, runs=RUNS):
    """findings.json -> cbiq.json."""
    ctx = threats.context() if ctx is None else ctx
    t, i, money = fj.get("target") or {}, fj.get("identity") or {}, ctx.get("money") or {}
    focus = str(i.get("seed_country") or t.get("country") or "").upper()
    split = threats.view(fj, focus)
    here = split.get(focus) or {"findings": [], "ask": []}
    year, how = income(money, sector)
    known, bank = year is not None, sector == "finance" and year is not None
    y = year if known else 1.0
    od, cap = open_doors(split, focus), (float(money["cash"]) * 0.2 if money.get("cash") else None)
    cases = {c: (ASSUME[c]["chance"] * od[c]["times"], cost(c, y, bank, cap)) for c in NAMES}
    seed = "%s|%s" % (t.get("company"), focus)
    now = roll(cases, seed, runs)
    one = {c: {"chance": round(ch, 3), "cost": list(k), "mean": mean(roll({c: (ch, k)}, seed, runs))} for c, (ch, k) in cases.items()}
    all_less, fixes = {}, []
    dr = threats.doors(split, focus)
    for name, less, need in REPAIRS:
        if need != "always" and not (dr[need]["here"] or dr[need]["ask"]):
            continue
        fixes.append({"name": name, "saves": max(0.0, mean(now) - mean(roll(cases, seed, runs, less))), "cases": sorted(less)})
        for c, f in less.items():
            all_less[c] = all_less.get(c, 1.0) * f
    after = roll(cases, seed, runs, all_less)
    fixes.sort(key=lambda f: -f["saves"])
    top = max(k[2] for _c, k in cases.values())
    steps = [top * x for x in (0.01, 0.03, 0.1, 0.2, 0.4, 0.7, 1.0)]
    over = lambda v, s: round(100.0 * sum(x > s for x in v) / len(v), 2)                                       # noqa: E731
    lib = [c for c in (ctx.get("cases") or []) + threats.library()["cases"] if c.get("loss_usd") and c.get("sector") == sector]
    big = max(cases, key=lambda c: cases[c][1][2])
    fund = float(money.get("own_funds") or 0)
    return {"schema": "herkos.cbiq/2", "customer": t.get("company"), "country": focus, "countryName": threats.places.name(focus), "sector": sector, "known": known,
            "currency": {"code": money.get("currency") or "USD", "symbol": {"USD": "$", "EUR": "€", "GBP": "£"}.get(money.get("currency") or "USD", str(money.get("currency") or "") + " ")},
            "money": {k: money.get(k) for k in ("name", "total_assets", "own_funds", "income", "profit", "cash", "deposits", "customers", "asof", "source", "url") if money.get(k)}, "incomeUsed": year, "incomeHow": how,
            "scenarios": [{"id": c, "name": NAMES[c], "tell": TELL[c], "chance": one[c]["chance"], "cost": one[c]["cost"], "mean": one[c]["mean"], "doors": od[c]} for c in NAMES],
            "year": {"mean": mean(now), "none": round(100.0 * sum(x == 0 for x in now) / len(now), 1), "p95": pct(now, .95), "p99": pct(now, .99), "after": mean(after), "afterP95": pct(after, .95)},
            "worst": {"id": big, "name": NAMES[big], "cost": cases[big][1][2], "ofFunds": round(100.0 * cases[big][1][2] / fund, 1) if fund else None},
            "curve": {"steps": steps, "before": [over(now, s) for s in steps], "after": [over(after, s) for s in steps]}, "runs": runs, "fixes": fixes, "real": sorted(lib, key=lambda c: c["day"], reverse=True)[:5],
            "priced": {"findings": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in threats.serious(here["findings"])], "ask": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in threats.serious(here["ask"])]},
            "others": [{"cc": cc, "name": threats.places.name(cc) or cc, "serious": len(threats.serious(v["findings"])), "all": len(v["findings"]), "ask": len(v["ask"])}
                       for cc, v in sorted(split.items(), key=lambda x: (-len(threats.serious(x[1]["findings"])), x[0])) if cc and cc != focus],
            "ask": list(ASK), "assume": ASSUME, "findings": []}

"""losses.py - what an attack would cost THIS company in THIS country. The brain of the C-BIQ report.

Until 31 Dec 2026 each kind of finding had a fixed price: "exposed VPN = 25 to 90 million euros", the same for a small bank in Angola and for a
car maker. The report said "10,000 Monte-Carlo runs" and none was made; both charts were drawn numbers. Servers of other
countries were priced too. Now:

    size        from the company's own published numbers of THIS country (deep research, with the source). Unknown = no money in the
                report, only parts of a year's income, and the questions to ask
    four cases  money stolen, standstill, a supplier that fails, data stolen. Not one price for each finding: ten open ports are one break-in, not ten
    chance      our assumption, written in the report, higher when doors of this country stand open
    simulation  RUNS years are really rolled, always with the same start number, so the same input gives the same report
    repairs     each one rolled again; the difference is what it is worth in a year

    answers     five answers of the company replace our assumptions: income of a day, largest payment of one person, hours until it hurts, number of
                customers, insurance (what it pays, what the company bears itself, what it excludes)
    pay days    on days with wages or pensions a standstill costs three times as much. How many such days a month has is an answer too

A model with open assumptions, not a measurement. Every assumption is in ASSUME and is printed.
"""
import hashlib
import math
import random

import duties
import threats
import trades

RUNS = 10000
# yearly chance of each case with no open door, and what one case costs (low, likely, high). Parts of a year's income, except for theft from a bank.
ASSUME = {"theft": {"chance": 0.10, "part": (0.0005, 0.003, 0.03), "bank_usd": (370000, 1000000, 10000000)},
          "stop": {"chance": 0.08, "days": (1, 4, 14), "lost": 0.6, "repair": (0.003, 0.01, 0.03)},
          "supplier": {"chance": 0.10, "days": (0.3, 1, 3), "lost": 0.4, "repair": (0, 0, 0)},
          "data": {"chance": 0.08, "part": (0.003, 0.015, 0.06), "head_usd": (1, 3, 10)}}
PAY_X, PAY_DAYS = 3.0, 2         # a pay day costs three times as much; two such days a month when nobody told us
INCOME_OF_ASSETS = 0.10          # a bank's yearly income when only its total assets are known
SHOWN = (("total_assets", "Total assets"), ("own_funds", "Own funds"), ("income", "Income"), ("profit", "Profit"), ("cash", "Cash at hand"), ("deposits", "Money of customers"), ("loans", "Loans"))
NAMES = {"theft": "Money is stolen", "stop": "The business stands still", "supplier": "A supplier fails", "data": "Customer data is stolen"}
TELL = {"theft": "Transfers through the business app, stolen codes or a helper inside", "stop": "Encryption or a flood of requests", "supplier": "Telephone network, data centre or payment service is down", "data": "Copies of customer files, then blackmail"}
# which open doors make which case more likely
FEEDS = {"theft": ("web",), "stop": ("remote", "flaw", "ot"), "supplier": (), "data": ("remote", "flaw", "data", "web")}
REPAIRS = (("A second person approves large payments inside the payment system", {"theft": 0.4}, "always"),
           ("Passkeys instead of SMS codes", {"theft": 0.6, "data": 0.9}, "always"),
           ("Take management ports, clusters and old VPN off the internet", {"stop": 0.6, "data": 0.6}, "remote"),
           ("Install the open security updates", {"stop": 0.7, "data": 0.7}, "flaw"),
           ("A backup that nobody can delete, tested", {"stop": 0.45}, "always"),
           ("A second line to the network and a plan for work without it", {"supplier": 0.5}, "always"),
           ("A limit on how many records one visitor can read", {"data": 0.7}, "always"))
ASK = ("Income of one day in this country", "Largest payment one person can send alone", "Hours without the main system until it hurts, and pay days in a month", "Number of customers in this country", "What the cyber insurance pays, and what it excludes")
KEYS = ("day_income", "max_payment", "hours", "customers", "pay_days", "cover", "own_part")


def clean(a):
    """The answers of a person -> only known fields, only sensible numbers. Raises ValueError with one plain sentence."""
    out, top = {}, {"day_income": 1e11, "max_payment": 1e11, "hours": 2000, "customers": 2e9, "pay_days": 31, "cover": 1e11, "own_part": 1e11}
    for k in KEYS:
        v = (a or {}).get(k)
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError("%s is not a number" % k)
        if not 0 <= v <= top[k]:                              # also stops nan
            raise ValueError("%s is too large or below zero" % k)
        out[k] = v
    out["excluded"] = [c for c in NAMES if c in ((a or {}).get("excluded") or [])]
    return out


def income(money, sector, answers=None):
    """(yearly income or None, how we know it)."""
    if (answers or {}).get("day_income"):
        return float(answers["day_income"]) * 365, "your answer"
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


def pay_factor(days, per_month):
    """How much more a standstill of so many days costs because a pay day can fall into it. 1 day and 2 pay days a month: 2 of 30 days cost 3 times."""
    return 1 + (PAY_X - 1) * min(1.0, per_month / 30.0) if days > 0 else 1.0


def cost(case, year, bank, cap=None, answers=None, rate=1.0, days=None):
    """(low, likely, high) of one event. year = income of a year (1.0 when nothing is known, then the result is a part of it). rate = how much of
    the company's money one dollar is: the ranges known in dollars have to speak the same money. days = the standstill of this trade (trades.py)."""
    a, w = dict(ASSUME[case]), answers or {}
    if case == "stop" and days:
        a["days"] = days
    if case in ("stop", "supplier"):
        free, pay = w.get("hours", 0) / 24.0, w.get("pay_days", PAY_DAYS)
        return tuple(max(0.0, d - free) / 365.0 * a["lost"] * year * pay_factor(d, pay) + r * year for d, r in zip(a["days"], a["repair"]))
    if case == "theft" and w.get("max_payment"):               # one payment got through; a clumsy one a tenth, a patient thief five
        return tuple(min(x, cap) if cap else x for x in (0.1 * w["max_payment"], w["max_payment"], 5 * w["max_payment"]))
    if case == "data" and w.get("customers"):
        return tuple(max(p * year, h * rate * w["customers"]) for p, h in zip(a["part"], a["head_usd"]))
    if case == "theft" and bank:
        r = tuple(x * rate for x in a["bank_usd"])
        return tuple(min(x, cap) for x in r) if cap else r
    return tuple(p * year for p in a["part"])


def _draw(rnd, lo, li, hi):
    if hi <= lo:
        return lo
    a, b = 1 + 4 * (li - lo) / (hi - lo), 1 + 4 * (hi - li) / (hi - lo)
    return lo + rnd.betavariate(a, b) * (hi - lo)


def left_over(loss, case, answers):
    """What stays with the company after its insurance has paid for one event."""
    w = answers or {}
    if not w.get("cover") or case in (w.get("excluded") or []):
        return loss
    return loss - min(w["cover"], max(0.0, loss - w.get("own_part", 0)))


def roll(cases, seed, runs=RUNS, less=None, answers=None):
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
            loss = sum(left_over(v, name, answers) for v, q in keep if q < less.get(name, 1.0))
            if n == 0:
                out.append(loss)
            else:
                out[y] += loss
    return sorted(out)


def mean(v):
    return sum(v) / len(v) if v else 0.0


def pct(v, q):
    return v[min(len(v) - 1, int(q * len(v)))] if v else 0.0


def rate_of(cur, books):
    """Units of this money for one dollar. None = not known, then no range in dollars is used at all."""
    if (cur or "USD") == "USD":
        return 1.0
    return float((((books or {}).get("fx") or {}).get(cur) or {}).get("per_usd") or 0) or None


def numbers(books):
    """The table "the numbers behind this report": each figure with its day, its source and, beside it, the group."""
    b, out = books or {}, []
    u, g = b.get("unit") or {}, b.get("group") or {}
    cell = lambda r: {k: r.get(k) for k in ("value", "currency", "end", "period", "src", "url", "readers")} if r else None                 # noqa: E731
    for k, label in SHOWN:
        c = [cell((x.get(y) or {}).get(k)) for x, y in ((u, "year"), (u, "fresh"), (g, "year"))]
        if any(c):
            out.append({"key": k, "label": label, "year": c[0], "fresh": c[1], "group": c[2]})
    return out


def one_day(year, money, books, sector):
    """What one day of this company is, in its own figures. Only what is published, divided by 365."""
    out = [{"label": "Income of one day", "value": year / 365.0, "money": True}] if year else []
    rows = dict(((books or {}).get("unit") or {}).get("year") or {})
    for k, label, flow in trades.KPI.get(sector) or trades.KPI["other"]:
        r = rows.get(k)
        if r and k not in ("deposits", "loans"):
            out.append({"label": label, "value": r["value"] / 365.0 if flow else r["value"], "money": False, "day": bool(flow), "end": r.get("end"), "src": r.get("src")})
    if money.get("deposits") and money.get("customers"):
        out.append({"label": "Money of one customer, on average", "value": money["deposits"] / money["customers"], "money": True})
    return out[:6]


def build(fj, sector, ctx=None, runs=RUNS, answers=None):
    """findings.json -> cbiq.json. answers = clean(...) of what the company told us; without them our assumptions stand."""
    answers = answers or {}
    ctx = threats.context() if ctx is None else ctx
    t, i, money = fj.get("target") or {}, fj.get("identity") or {}, ctx.get("money") or {}
    focus = str(i.get("seed_country") or t.get("country") or "").upper()
    split = threats.view(fj, focus)
    here = split.get(focus) or {"findings": [], "ask": []}
    year, how = income(money, sector, answers)
    books = ctx.get("books") or {}
    rate = rate_of(money.get("currency"), books)
    known, bank = year is not None, sector == "finance" and year is not None and rate is not None
    if not known:                                              # without an income all numbers are parts of a year: an amount of money can not stand beside them
        answers = {k: answers[k] for k in ("hours", "pay_days") if k in answers}
    days, tell = trades.STOP.get(sector, ASSUME["stop"]["days"]), trades.tell(sector, TELL)
    y = year if known else 1.0
    od, cap = open_doors(split, focus), (float(money["cash"]) * 0.2 if money.get("cash") else None)
    cases = {c: (ASSUME[c]["chance"] * od[c]["times"], cost(c, y, bank, cap, answers, rate or 0.0, days)) for c in NAMES}
    seed = "%s|%s" % (t.get("company"), focus)
    now = roll(cases, seed, runs)
    net = roll(cases, seed, runs, None, answers) if answers.get("cover") else None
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
            "currency": {"code": money.get("currency") or "USD", "symbol": {"USD": "$", "EUR": "€", "GBP": "£"}.get(money.get("currency") or "USD", str(money.get("currency") or "") + " "), "perUsd": rate,
                         "rateYear": ((books.get("fx") or {}).get(money.get("currency")) or {}).get("year", "")},
            "numbers": numbers(books), "groupName": books.get("groupName") or "", "day": one_day(year, money, books, sector), "trade": trades.NAME.get(sector, ""), "stopDays": list(days),
            "looked": [{k: x.get(k) for k in ("what", "pages", "found")} for x in books.get("looked") or []], "docs": [{k: x.get(k) for k in ("url", "pages", "numbers", "why")} for x in books.get("docs") or []], "fights": books.get("fights") or [],
            "money": {k: money.get(k) for k in ("name", "total_assets", "own_funds", "income", "profit", "cash", "deposits", "customers", "asof", "source", "url") if money.get(k)}, "incomeUsed": year, "incomeHow": how,
            "scenarios": [{"id": c, "name": NAMES[c], "tell": tell[c], "chance": one[c]["chance"], "cost": one[c]["cost"], "mean": one[c]["mean"], "doors": od[c]} for c in NAMES],
            "year": {"mean": mean(now), "none": round(100.0 * sum(x == 0 for x in now) / len(now), 1), "p95": pct(now, .95), "p99": pct(now, .99), "after": mean(after), "afterP95": pct(after, .95)},
            "worst": {"id": big, "name": NAMES[big], "cost": cases[big][1][2], "ofFunds": round(100.0 * cases[big][1][2] / fund, 1) if fund else None},
            "curve": {"steps": steps, "before": [over(now, s) for s in steps], "after": [over(after, s) for s in steps]}, "runs": runs, "fixes": fixes, "real": sorted(lib, key=lambda c: c["day"], reverse=True)[:5],
            "priced": {"findings": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in threats.serious(here["findings"])], "ask": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in threats.serious(here["ask"])]},
            "mine": {"findings": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in here["findings"]], "ask": [{k: f[k] for k in ("id", "sev", "title", "hosts")} for f in here["ask"]],
                     "services": len({h for f in here["ask"] for h in f["hosts"]}), "feeds": {f: [c for c in NAMES if f in od[c]["here"] + od[c]["ask"]] for c0 in od.values() for f in c0["here"] + c0["ask"]}},
            "others": [{"cc": cc, "name": threats.places.name(cc) or cc, "serious": len(threats.serious(v["findings"])), "all": len(v["findings"]), "ask": len(v["ask"])}
                       for cc, v in sorted(split.items(), key=lambda x: (-len(threats.serious(x[1]["findings"])), x[0])) if cc and cc != focus],
            "self": {"cc": focus, "name": threats.places.name(focus), "serious": len(threats.serious(here["findings"])), "all": len(here["findings"]), "ask": len(here["ask"])} if focus else None,
            "ask": list(ASK), "assume": ASSUME, "findings": [], "answers": {k: v for k, v in answers.items() if v not in ([], None)},
            "insured": {"mean": mean(net), "p95": pct(net, .95), "p99": pct(net, .99), "cover": answers.get("cover"), "own_part": answers.get("own_part", 0)} if net else None,
            "duties": duties.rows(focus, sector)}

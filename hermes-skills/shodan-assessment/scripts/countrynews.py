"""countrynews.py - what the newspapers of one country wrote about attacks, outages and unrest, week by week.

Source: GDELT Project, newspapers in 65 languages, free with its name. Asked by country only: the source never learns which company we look at.
It counts ARTICLES, not attacks: ten papers about one attack are ten. So the slide says "how much was written", never "how many attacks".
The search words are English on purpose: GDELT translates every article before it searches, the headline comes in its own language.
"""
import datetime
import json
import re
import sys
import time
import urllib.parse

import places

API = "https://api.gdeltproject.org/api/v2/doc/doc?format=json&timespan=13weeks&query="
THEMES = (("attacks", '(cyberattack OR ransomware OR hackers OR "data breach" OR "online fraud")'),
          ("outages", '("power outage" OR blackout OR "internet outage" OR "network outage")'),
          ("unrest", '(protest OR strike OR riot OR election)'))
GAP_S = 6                       # one question in five seconds is their rule


def url(cc, words, mode):
    land = re.sub(r"[^a-z]", "", places.name(cc).lower())
    return API + urllib.parse.quote("sourcecountry:%s %s" % (land, words)) + "&mode=" + mode + ("&maxrecords=25&sort=hybridrel" if mode == "artlist" else "")


def weeks(d, today):
    """timelinevolraw -> [13 numbers of articles, the oldest week first]. PURE."""
    out, rows = [0] * 13, ((d or {}).get("timeline") or [{}])[0].get("data") or []
    for r in rows:
        m = re.match(r"(\d{4})(\d\d)(\d\d)", str(r.get("date") or ""))
        if m:
            back = (today - datetime.date(*map(int, m.groups()))).days // 7
            if 0 <= back < 13:
                out[12 - back] += int(r.get("value") or 0)
    return out


def heads(d, most=3):
    """Headlines, one of a newspaper and none twice. PURE."""
    out, seen = [], set()
    for a in (d or {}).get("articles") or []:
        t, link = " ".join(str(a.get("title") or "").split()), str(a.get("url") or "")
        k = re.sub(r"\W", "", t.lower())[:40]
        m = re.match(r"(\d{4})(\d\d)(\d\d)", str(a.get("seendate") or ""))
        if len(t) >= 20 and re.match(r"https?://", link) and m and k not in seen and a.get("domain") not in seen:
            seen |= {k, a.get("domain")}
            out.append({"day": "-".join(m.groups()), "title": t[:160], "src": str(a.get("domain") or "")[:60], "url": link[:400]})
        if len(out) >= most:
            break
    return out


def collect(cc, get=None, sleep=time.sleep, today=None, have=()):
    """-> {"cc", "asof", "themes": [{key, weeks, heads}]} or {}. A theme that did not answer is missing, it never stands there as zero."""
    if not re.match(r"^[A-Z]{2}$", str(cc or "")) or not places.name(cc):
        return {}
    if get is None:
        import os
        if os.environ.get("SHIP_GATES_OFFLINE") == "1":
            return {}
        import leakwatch
        get = leakwatch._get
    today, out = today or datetime.datetime.now(datetime.timezone.utc).date(), []

    def ask(words, mode):
        for wait in (GAP_S, 20, 45):                    # "too many questions" from an address that many people share: wait longer, then give up
            sleep(wait)
            try:
                return get(url(cc, words, mode))
            except Exception as e:
                why = type(e).__name__
        print(json.dumps({"evt": "country_news", "cc": cc, "err": why}), file=sys.stderr)
        return None
    for key, words in THEMES:
        if key in have:
            continue
        line = ask(words, "timelinevolraw")
        if not isinstance(line, dict) or not line.get("timeline"):
            continue
        out.append({"key": key, "weeks": weeks(line, today), "heads": heads(ask(words, "artlist"))})
    return {"cc": cc, "asof": today.isoformat(), "themes": out} if out else {}


def nearby(cc, **k):
    """collect(), but one country is asked at most every three days. Themes that did not answer are asked again after an hour, the others are kept."""
    import os

    import leakwatch
    p = os.path.join(leakwatch._dir(), "country_%s.json" % re.sub(r"[^A-Z]", "", str(cc or ""))[:2])
    old, age = {}, 1e9
    try:
        age = time.time() - os.path.getmtime(p)
        with open(p, encoding="utf-8") as fh:
            old = json.load(fh) if age < 30 * 86400 else {}
    except (OSError, ValueError):
        pass
    full = len(old.get("themes") or []) == len(THEMES)
    if old and age < (3 * 86400 if full else 3600):
        return old
    keep = (old.get("themes") or []) if age < 3 * 86400 else []
    new = collect(cc, have=[t["key"] for t in keep], **k)
    if keep:
        got = {t["key"]: t for t in keep + (new.get("themes") or [])}
        new = dict(old, **{k2: v for k2, v in new.items() if k2 != "themes"}, themes=[got[n] for n, _w in THEMES if n in got])
    if len(new.get("themes") or []) < len(old.get("themes") or []):
        return old
    if new:
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(new, fh, ensure_ascii=False)
        os.replace(p + ".tmp", p)
    return new

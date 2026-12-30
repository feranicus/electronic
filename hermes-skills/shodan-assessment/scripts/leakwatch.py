"""leakwatch.py - is this company's name on the public lists of criminals, breaches and fake sites?  One home for the lists and the match.

    RansomLook          posts of ransomware groups                      CC BY 4.0, name and link the source
    Have I Been Pwned   the public list of breached services            CC BY 4.0, name and link the source
    CERT Polska         warning list of fake sites (Polish users)       free, also for commercial use

COLLECT WHOLE LISTS, COMPARE HERE. The name of a customer is never sent to a source: a search there would tell a stranger who our customers
are. No criminal page is opened, no stolen file is loaded; of a post only title, group and date are kept.
"Claimed by", never "hacked by". "No claim found in these lists", never "not leaked". A list that did not answer is "not checked".

Used by the report (check) and by the daily watch of the web app (app/leaks.py).
"""
import calendar
import json
import os
import re
import threading
import time
import unicodedata

POSTS = "https://www.ransomlook.io/api/posts?days=7"
BREACHES = "https://haveibeenpwned.com/api/v3/breaches"
FAKES = "https://hole.cert.pl/domains/v2/domains.json"
UA = {"User-Agent": "Herkos-LeakWatch/1.0 (+https://herkos.net)"}
SOURCES = {"RansomLook": "https://www.ransomlook.io", "Have I Been Pwned": "https://haveibeenpwned.com", "CERT Polska": "https://cert.pl/en/warning-list/"}
LEGAL = {"sa", "ag", "gmbh", "ltd", "inc", "plc", "spa", "as", "sro", "spzoo", "group", "holding", "limited", "lda", "se", "kg"}
EVERY_S, KEEP_S = 86400, 400 * 86400


# ---------------------------------------------------------------- the match. PURE, on our side only.
def _words(text):
    t = unicodedata.normalize("NFKD", str(text or "").replace("ł", "l").replace("Ł", "L").replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", re.sub(r"(?<=\b[a-z])\.(?=[a-z]\b)", "", t))


def match(post_text, names, domains):
    """'domain' = strong, 'name' = many companies share a name, None = no match."""
    text = str(post_text or "").lower()
    for d in domains:
        if d and re.search(r"(?<![a-z0-9-])(?:[a-z0-9-]+\.)*%s(?![a-z0-9-]|\.[a-z0-9])" % re.escape(d.lower()), text):
            return "domain"
    hay = _words(post_text)
    for n in names:
        w = [x for x in _words(n) if x not in LEGAL]
        if w and len("".join(w)) >= 4 and any(hay[i:i + len(w)] == w for i in range(len(hay))):
            return "name"
    return None


def fake(host, names, domains):
    """A foreign name that carries the brand as its own word: acme-login.shop, acme.random.cfd. Not acmeville.com."""
    host = str(host or "").lower().strip(".")
    if any(host == d or host.endswith("." + d) for d in domains):
        return False
    parts = re.split(r"[.-]", host)
    for n in names:
        w = [x for x in _words(n) if x not in LEGAL]
        if w and len("".join(w)) >= 5 and any(parts[i:i + len(w)] == w or p == "".join(w) for i, p in enumerate(parts)):
            return True
    return False


# ---------------------------------------------------------------- the sources, whole lists
def _get(url, stream=False):
    import requests
    r = requests.get(url, headers=UA, timeout=90, stream=stream)
    if r.status_code != 200:
        raise RuntimeError("HTTP %d" % r.status_code)
    return r.iter_lines(decode_unicode=True) if stream else r.json()


def _ts(text):
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d))?", str(text or ""))
    if not m:
        return 0.0
    y, mo, d, h, mi = (int(x or 0) for x in m.groups())
    try:
        return float(calendar.timegm((y, mo, d, h, mi, 0)))
    except (ValueError, OverflowError):
        return 0.0


def posts(get):
    d = get(POSTS)
    return [{"title": str(p.get("post_title") or "")[:200], "by": str(p.get("group_name") or "")[:60], "seen": _ts(p.get("discovered")), "url": SOURCES["RansomLook"]}
            for p in (d.get("posts") if isinstance(d, dict) else d) or [] if isinstance(p, dict)]


def breaches(get):
    return [{"title": str(b.get("Title") or "")[:200], "domain": str(b.get("Domain") or "").lower(), "seen": _ts(b.get("AddedDate")),
             "url": SOURCES["Have I Been Pwned"] + "/Breach/" + re.sub(r"[^\w.-]", "", str(b.get("Name") or ""))}
            for b in get(BREACHES) if isinstance(b, dict) and not b.get("IsFabricated") and not b.get("IsSpamList") and not b.get("IsSensitive")]


def fakes(get):
    """The list has hundreds of thousands of names, one value in a line. It is read as it comes and never held whole."""
    host = ""
    for ln in get(FAKES, True):
        m = re.search(r'"(DomainAddress|InsertDate|DeleteDate)":\s*(?:"([^"]*)"|null)', str(ln or ""))
        if not m:
            continue
        if m.group(1) == "DomainAddress":
            host, day = m.group(2) or "", 0.0
        elif m.group(1) == "InsertDate":
            day = _ts(m.group(2))
        elif host and not m.group(2):
            yield {"title": host[:200], "seen": day, "url": SOURCES["CERT Polska"]}


# ---------------------------------------------------------------- the lists on our disk, renewed once a day
LISTS = (("RansomLook", "claim", posts), ("Have I Been Pwned", "breach", breaches), ("CERT Polska", "fake", fakes))


def _dir():
    d = os.environ.get("LEAK_LISTS") or os.path.join(os.environ.get("DATA_DIR") or ("/data" if os.path.isdir("/data") else os.path.join(os.path.expanduser("~"), ".cache")), "leaklists")
    os.makedirs(d, exist_ok=True)
    return d


def _file(name):
    return os.path.join(_dir(), re.sub(r"\W", "", name).lower() + ".jsonl")


def renew(get=None, now=None):
    """Each list at most once a day. A list that does not answer keeps its old copy and its old date. RansomLook only gives the last days,
    so its posts are collected: after a year we have a year."""
    get, now = get or _get, now or time.time()
    for f in os.listdir(_dir()):                   # what a run that ended too early left behind
        q = os.path.join(_dir(), f)
        if f.endswith(".tmp") and now - os.path.getmtime(q) > 3600:
            os.unlink(q)
    for name, _k, fn in LISTS:
        p = _file(name)
        try:
            if now - os.path.getmtime(p) < EVERY_S:
                continue
        except OSError:
            pass
        try:
            seen, n = set(), 0
            tmp = "%s.%d.tmp" % (p, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                for x in fn(get):
                    n += 1
                    seen.add((x["title"], x.get("by", "")))
                    fh.write(json.dumps(x, ensure_ascii=False) + "\n")
                if name == "RansomLook":
                    for x in _rows(name):
                        if (x["title"], x.get("by", "")) not in seen and now - x["seen"] < KEEP_S:
                            fh.write(json.dumps(x, ensure_ascii=False) + "\n")
            if n:
                os.replace(tmp, p)
            else:
                os.unlink(tmp)
        except Exception as e:
            print(json.dumps({"evt": "leak_list", "list": name, "err": type(e).__name__}), flush=True)


def _rows(name):
    try:
        with open(_file(name), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    yield json.loads(ln)
                except ValueError:
                    continue
    except OSError:
        return


def check(names, domains, now=None):
    """-> {"sources": [{name, kind, asof, n}], "hits": [...]}. asof "" = not checked."""
    now, out = now or time.time(), {"sources": [], "hits": []}
    for name, kind, _fn in LISTS:
        n, got, newest = 0, [], 0.0
        for x in _rows(name):
            n, newest = n + 1, max(newest, x.get("seen") or 0)
            how = match(x["title"], names, domains) if kind == "claim" else ("domain" if x.get("domain") and x["domain"] in domains else None) if kind == "breach" else ("name" if fake(x["title"], names, domains) else None)
            if how:
                got.append({"kind": kind, "how": how, "title": x["title"], "by": x.get("by", ""), "day": time.strftime("%Y-%m-%d", time.gmtime(x["seen"])) if x.get("seen") else "", "url": x["url"], "source": name})
        try:
            asof = time.strftime("%Y-%m-%d", time.gmtime(os.path.getmtime(_file(name)))) if n else ""
        except OSError:
            asof = ""
        out["sources"].append({"name": name, "url": SOURCES[name], "kind": kind, "asof": asof, "n": n, "found": len(got)})
        out["hits"] += sorted(got, key=lambda h: h["day"], reverse=True)[:25]
    return out


class Ahead:
    """The lists are renewed beside the search, so a report never waits for them longer than `most` seconds."""
    def __init__(self, get=None):
        self.t = None
        if os.environ.get("SHIP_GATES_OFFLINE") != "1" or get:
            self.t = threading.Thread(target=renew, args=(get,), name="leaklists", daemon=True)
            self.t.start()

    def result(self, names, domains, most=20):
        if self.t:
            self.t.join(most)
        return check(names, domains)

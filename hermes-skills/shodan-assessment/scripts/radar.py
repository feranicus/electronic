"""radar.py - the 30 flaws that matter in the world today, and which of them our eyes can see from outside.

    CISA KEV        used by attackers, date, ransomware yes/no, link to the vendor      public domain, no key
    ENISA EUVD      the same question answered in Europe                                 free, no key
    FIRST EPSS      how likely an attack is in the next 30 days                          free, no key
    NIST NVD        affected versions, severity                                          free, no key, 5 questions in 30 s
    BSI CERT-Bund   German warnings, by product                                          free RSS, no key
    CISA Vulnrichment  can the attack run by itself, does it give full control           CC0, no key
    GitHub advisories  new serious flaws in building blocks of websites (WATCH)          CC BY 4.0, no key

TWO LISTS. `rows` = used by attackers, on an official list. `watch` = serious, new, in a part that very many websites are made of, and on no
official list yet: React Router belongs there. Never mixed: "talked about" is not "used".

NO MODEL RANKS ANYTHING. The points are arithmetic and stand beside each row (`why`). A source that did not answer is
named in `sources`; the last good copy is used and its date is shown. Nothing here asks the assessed company anything.

    refresh()   the network part, once every 6 hours in colt-web (campaign/worker.py). Atomic file, one home.
    top()       the list, from the file.
    seen(hosts) which of the 30 an estate shows, with the words for the customer.
"""
import csv
import datetime
import gzip
import io
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request

import kev
import products

EUVD = "https://euvdservices.enisa.europa.eu/api/exploitedvulnerabilities"
EPSS = "https://epss.empiricalsecurity.com/epss_scores-current.csv.gz"
NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0?cveId="
BSI = "https://wid.cert-bund.de/content/public/securityAdvisory/rss"
ADP = "https://raw.githubusercontent.com/cisagov/vulnrichment/develop/%s/%sxxx/%s.json"
UA = "Herkos-Radar/1.0 (+https://herkos.net)"
GHSA = "https://api.github.com/advisories?per_page=60&sort=published&severity=%s&affects="
WATCH = ("react-router", "@react-router/node", "@remix-run/node", "next", "react-server-dom-webpack", "vite", "nuxt", "vue", "@angular/core", "@angular/ssr", "svelte", "@sveltejs/kit", "astro", "express", "axios", "jsonwebtoken", "ws",
         "laravel/framework", "symfony/http-foundation", "symfony/symfony", "livewire/livewire", "phpmailer/phpmailer", "django", "flask", "fastapi", "starlette", "werkzeug", "jinja2", "rails", "rack",
         "org.springframework:spring-web", "org.springframework:spring-webmvc", "org.springframework.security:spring-security-core", "org.apache.logging.log4j:log4j-core", "org.apache.struts:struts2-core", "golang.org/x/crypto")
WATCH_DAYS, WATCH_MOST, OLD_DAYS, OLD_MOST = 120, 12, 365, 8
TOP, PER_PRODUCT, MAX_AGE_S, NVD_GAP_S = 30, 2, 6 * 3600, 6.5
_CVE = re.compile(r"CVE-\d{4}-\d{4,7}")


def path():
    return os.environ.get("RADAR_CACHE") or os.path.join(os.environ.get("DATA_DIR") or tempfile.gettempdir(), "radar.json")


def _get(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return r.read()


def _day(text):
    """'2026-12-16' or 'Dec 16, 2026, 12:00:00 AM' -> date or None."""
    t = str(text or "").strip()
    for cut, form in ((10, "%Y-%m-%d"), (None, "%b %d, %Y, %I:%M:%S %p")):
        try:
            return datetime.datetime.strptime(t[:cut] if cut else t, form).date()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- reading each source. PURE.
def read_euvd(rows):
    out = {}
    for r in rows if isinstance(rows, list) else []:
        ven = [str((v.get("vendor") or {}).get("name") or "") for v in r.get("enisaIdVendor") or [] if isinstance(v, dict)]
        link = next((u for u in str(r.get("references") or "").split() if u.startswith("https://")), "")
        for c in _CVE.findall(str(r.get("aliases") or "")):
            out[c] = {"vendor": ven[0] if ven else str(r.get("assigner") or ""), "text": " ".join(str(r.get("description") or "").split()),
                      "since": str(_day(r.get("exploitedSince")) or ""), "cvss": r.get("baseScore"), "link": link}
    return out


def read_epss(raw):
    text = gzip.decompress(raw).decode("utf-8") if raw[:2] == b"\x1f\x8b" else raw.decode("utf-8")
    rows = csv.DictReader(io.StringIO("\n".join(x for x in text.splitlines() if not x.startswith("#"))))
    return {r["cve"]: float(r["epss"]) for r in rows if r.get("cve") and r.get("epss")}


def read_bsi(xml):
    """[(title, link)] of the warnings called high or critical. Titles carry a product, never a CVE."""
    import xml.etree.ElementTree as ET
    t = xml if isinstance(xml, str) else xml.decode("utf-8")
    if "<!DOCTYPE" in t or "<!ENTITY" in t:
        raise ValueError("a feed has no DTD")
    return [(str(i.findtext("title") or ""), str(i.findtext("link") or "")) for i in ET.fromstring(t.encode("utf-8")).iter("item")
            if str(i.findtext("category") or "").strip().lower() in ("hoch", "kritisch")]


def read_nvd(d, cve):
    """{'cvss', 'ranges': [{vendor, product, from, below, upto, exact}]} of one CVE."""
    v = next((x["cve"] for x in (d or {}).get("vulnerabilities") or [] if (x.get("cve") or {}).get("id") == cve), None)
    if v is None:
        return None
    score = next((m["cvssData"]["baseScore"] for k in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30") for m in (v.get("metrics") or {}).get(k) or []), None)
    out = []
    for c in v.get("configurations") or []:
        for n in c.get("nodes") or []:
            for m in n.get("cpeMatch") or []:
                p = str(m.get("criteria") or "").split(":")
                if m.get("vulnerable") and len(p) > 6:
                    out.append({"vendor": p[3], "product": p[4], "exact": "" if p[5] in ("*", "-") else p[5],
                                "from": m.get("versionStartIncluding") or "", "below": m.get("versionEndExcluding") or "",
                                "upto": m.get("versionEndIncluding") or ""})
    return {"cvss": score, "ranges": out[:200]}


def read_adp(d):
    """{'auto': bool, 'total': bool} from CISA's own enrichment of one CVE, or None. "poc" and "partial" are no plus."""
    for c in ((d or {}).get("containers") or {}).get("adp") or []:
        for m in c.get("metrics") or []:
            o = m.get("other") or {}
            if o.get("type") == "ssvc":
                v = {k.lower(): str(x).lower() for r in (o.get("content") or {}).get("options") or [] if isinstance(r, dict) for k, x in r.items()}
                return {"auto": v.get("automatable") == "yes", "total": v.get("technical impact") == "total"}
    return None


def read_ghsa(rows, today):
    """{key: row} of advisories for the parts in WATCH, not older than WATCH_DAYS."""
    out = {}
    for a in rows if isinstance(rows, list) else []:
        d = _day(a.get("published_at"))
        if not d or not 0 <= (today - d).days <= WATCH_DAYS or a.get("withdrawn_at") or a.get("severity") not in ("critical", "high"):
            continue
        v = [x for x in a.get("vulnerabilities") or [] if ((x.get("package") or {}).get("name") or "").lower() in WATCH]
        link = str(a.get("html_url") or "")
        if v and link.startswith("https://github.com/"):
            k = a.get("cve_id") or a.get("ghsa_id")
            out[k] = {"cve": a.get("cve_id") or "", "id": k, "name": v[0]["package"]["name"], "kind": v[0]["package"].get("ecosystem") or "", "since": str(d), "severity": a["severity"],
                      "text": " ".join(str(a.get("summary") or "").split())[:240], "epss": round(float((a.get("epss") or {}).get("percentage") or 0), 4), "link": link,
                      "fixed": sorted({str(x.get("first_patched_version")) for x in v if x.get("first_patched_version")})[:6]}
    return out


def watch(found, used):
    """What is serious and new but on no list of used flaws. Two of one part at most, the critical and likely ones first."""
    out, per = [], {}
    for r in sorted((x for x in (found or {}).values() if x["cve"] not in used), key=lambda x: (x["severity"] != "critical", -x["epss"], x["since"] and -int(x["since"].replace("-", "")), x["id"])):
        if per.get(r["name"], 0) < PER_PRODUCT and len(out) < WATCH_MOST:
            per[r["name"]] = per.get(r["name"], 0) + 1
            out.append(r)
    return out


def adp_url(cve):
    _c, year, n = cve.split("-")
    return ADP % (year, n[:-3] or "0", cve)


# ---------------------------------------------------------------- the ranking. PURE arithmetic.
def _link(row):
    """The vendor's own page. CISA writes it first in the notes; its own pages and NVD are no repair guide."""
    for u in re.findall(r"https://[^\s;]+", str((row or {}).get("notes") or "")):
        if not re.search(r"//(www\.)?(cisa\.gov|nvd\.nist\.gov)/", u):
            return u.rstrip(".,)")
    return ""


def points(age, ransom, epss, eu, visible, bsi, adp=None, reach=0):
    """(points, [why]) of 100. New, visible and on very many servers beats old, hidden and rare."""
    adp = adp or {}
    new = 30 if age <= 14 else 25 if age <= 45 else 20 if age <= 120 else 10 if age <= OLD_DAYS else 0
    wide = 10 if reach >= 500 else 6 if reach >= 100 else 3 if reach >= 10 else 0
    got = [(new, "used by attackers since %d days" % age if age < 9999 else "date not known"), (10 if ransom else 0, "used by ransomware groups"),
           (round(15 * epss), "%d %% chance of an attack in the next 30 days (EPSS)" % round(100 * epss)),
           (5 if eu else 0, "also on the European list (ENISA)"), (15 if visible else 0, "can be seen from outside"), (wide, "about %s servers in the world run this product" % format(reach * 1000, ",")),
           (5 if bsi else 0, "the BSI warns about this product now"), (5 if adp.get("auto") else 0, "the attack can run by itself (CISA)"),
           (5 if adp.get("total") else 0, "it gives full control (CISA)")]
    return sum(n for n, _ in got), [w for n, w in got if n]


def rank(kev_rows, eu, epss, bsi, nvd, today, adp=None, most=TOP):
    """The 30 rows. At most 2 of one product, so one bad week of one vendor does not hide the rest, and at most 8 that are older than a year."""
    rows = []
    for cve in sorted(set(kev_rows) | set(eu)):
        k, e = kev_rows.get(cve), eu.get(cve) or {}
        vendor, name = (k["vendorProject"], k["product"]) if k else (e.get("vendor") or "", "")
        p = products.of_flaw(vendor, name if k else e.get("text"))
        d = _day(k["dateAdded"] if k else e.get("since"))
        warned = next((b for b in bsi if p and p.seen.search(b[0])), None)
        n, why = points((today - d).days if d else 9999, bool(k) and str(k.get("knownRansomwareCampaignUse")).lower() == "known",
                        float(epss.get(cve) or 0), bool(e), bool(p and p.find), bool(warned), (adp or {}).get(cve), p.reach if p else 0)
        text = " ".join(str(k["shortDescription"] if k else e.get("text") or "").split())
        rows.append({"cve": cve, "vendor": vendor, "product": name or (p.name if p else ""), "key": p.key if p else "",
                     "name": p.name if p else ("%s %s" % (vendor, name)).strip(), "group": p.group if p else "Other",
                     "visible": bool(p and p.find), "since": str(d or ""), "old": not d or (today - d).days > OLD_DAYS, "score": n, "why": why, "text": text[:600],
                     "ransomware": "used by ransomware groups" in why, "epss": round(float(epss.get(cve) or 0), 4), "eu": bool(e),
                     "link": _link(k) or e.get("link") or "", "bsi": warned[1] if warned else "", "auto": bool(((adp or {}).get(cve) or {}).get("auto")), "total": bool(((adp or {}).get(cve) or {}).get("total")),
                     "cvss": (nvd.get(cve) or {}).get("cvss") or e.get("cvss"), "ranges": (nvd.get(cve) or {}).get("ranges") or []})
    rows.sort(key=lambda r: (-r["score"], r["since"] and -int(r["since"].replace("-", "")), r["cve"]))
    out, per, old = [], {}, 0
    for r in rows:
        k = r["key"] or r["name"]
        if per.get(k, 0) < PER_PRODUCT and len(out) < most and (not r["old"] or old < OLD_MOST * most // TOP):
            per[k] = per.get(k, 0) + 1
            old += r["old"]
            out.append(r)
    return out


# ---------------------------------------------------------------- the file
def load():
    try:
        with open(path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d.get("rows"), list) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def _save(d):
    p = path()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    tmp = "%s.%d.tmp" % (p, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, p)


def refresh(get=None, now=None, nvd=True, sleep=time.sleep, force=False):
    """Ask every source, keep the last copy of one that does not answer. -> the new content. Never raises for a source."""
    now, old = now or time.time(), load()
    if not force and old and now - old.get("at", 0) < MAX_AGE_S and (old.get("full") or not nvd):
        return old
    if get is None and os.environ.get("SHIP_GATES_OFFLINE") == "1":
        return old
    ask, src, raw = get or _get, dict(old.get("sources") or {}), dict(old.get("raw") or {})
    day = time.strftime("%Y-%m-%d", time.gmtime(now))

    def take(name, fn):
        try:
            v = fn()
            if not v:
                raise ValueError("empty")
            raw[name], src[name] = v, {"ok": True, "date": day}
        except Exception as e:
            src[name] = {"ok": False, "date": (src.get(name) or {}).get("date") or "", "why": type(e).__name__}
            print("[radar] %s did not answer (%s), the copy of %s is used" % (name, type(e).__name__, src[name]["date"] or "never"), file=sys.stderr)
    known = kev.load(fetch=(lambda: json.loads(ask(kev.URL))) if get else None, now=now)
    cves = {c: r for c, r in known["cves"].items()}
    src["CISA"] = {"ok": bool(cves), "date": known["date"]}
    take("ENISA", lambda: read_euvd(json.loads(ask(EUVD))))
    want = set(cves) | set(raw.get("ENISA") or {})
    take("EPSS", lambda: {c: v for c, v in read_epss(ask(EPSS)).items() if c in want})
    take("BSI", lambda: read_bsi(ask(BSI)))
    have = {c: v for c, v in (raw.get("NVD") or {}).items()}
    day_of = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date()
    part = ",".join(urllib.parse.quote(x, safe="") for x in WATCH)
    take("GitHub", lambda: {k: v for sev in ("critical", "high") for k, v in read_ghsa(json.loads(ask(GHSA % sev + part)), day_of).items()})
    adp = dict(raw.get("ADP") or {})
    today = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date()

    def ranked():
        return rank(cves, raw.get("ENISA") or {}, raw.get("EPSS") or {}, raw.get("BSI") or [], have, today, adp)
    # CISA's enrichment is one small file for each flaw: asked for the 150 that lead without it (with 60, PHP2Shell was
    # number 61 and never got its ten points), then ranked again.
    bad = 0
    lead = rank(cves, raw.get("ENISA") or {}, raw.get("EPSS") or {}, raw.get("BSI") or [], have, today, adp, 150)
    for r in (x for x in lead if x["cve"] not in adp):
        try:
            adp[r["cve"]] = read_adp(json.loads(ask(adp_url(r["cve"])))) or {"auto": False, "total": False}
        except Exception:
            bad += 1
            if bad > 8:
                break
    if lead:
        src["Vulnrichment"] = {"ok": bad <= 8, "date": day}
    rows = ranked()
    if nvd and rows:
        bad = 0
        for i, r in enumerate(x for x in rows if x["cve"] not in have):
            if i:
                sleep(NVD_GAP_S)
            try:
                v = read_nvd(json.loads(ask(NVD + r["cve"])), r["cve"])
                if v:
                    have[r["cve"]] = v
            except Exception:
                bad += 1
                if bad > 3:
                    break
        src["NVD"] = {"ok": not bad, "date": day, **({"why": "%d not answered" % bad} if bad else {})}
        rows = ranked()
    if not rows:
        return old
    raw["NVD"] = {r["cve"]: have[r["cve"]] for r in rows if r["cve"] in have}
    raw["ADP"] = {r["cve"]: adp[r["cve"]] for r in lead if r["cve"] in adp}
    d = {"at": now, "date": day, "rows": rows, "watch": watch(raw.get("GitHub"), want), "sources": src, "raw": raw, "known": len(cves), "full": bool(nvd)}
    _save(d)
    return d


def top():
    return load().get("rows") or []


def find(cve, key=""):
    return next((r for r in top() if r["cve"] == cve and (not key or r["key"] == key)), None)


# ---------------------------------------------------------------- does this service have it?
def _v(text):
    m = re.match(r"\D{0,2}(\d+(?:\.\d+)*)", str(text or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def _less(a, b):
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) < b + (0,) * (n - len(b))


def inside(version, r):
    """Is this version in one range of NVD? A version we cannot read is never inside."""
    v = _v(version)
    if not v:
        return False
    if r["exact"]:
        return v == _v(r["exact"]) and not re.search(r"[a-z]", r["exact"], re.I)
    if not (r["below"] or r["upto"]):
        return False
    return not (r["from"] and _less(v, _v(r["from"]))) and not (r["below"] and not _less(v, _v(r["below"]))) \
        and not (r["upto"] and _less(_v(r["upto"]), v))


def evidence(m, row):
    """How much one scan record says about one flaw:
        'tested'   Shodan itself tested this flaw on this service
        'version'  the version it shows is one of the affected versions
        'product'  the product answers on the internet, its version is not visible
        ''         not this product, or the version shown is NOT affected"""
    vulns = m.get("vulns") or {}
    if row["cve"] in vulns:
        v = vulns.get(row["cve"]) if isinstance(vulns, dict) else {}
        return "tested" if isinstance(v, dict) and v.get("verified") else "version"
    keys = products.match(m)
    if not row["key"] or row["key"] not in keys:
        return ""
    shown = []
    for c in m.get("cpe23") or []:
        p = str(c).split(":")
        if len(p) > 5 and p[5] not in ("*", "-", ""):
            shown.append((p[3], p[4], p[5]))
    same = [(v, r) for ven, pro, v in shown for r in row["ranges"] if (ven, pro) == (r["vendor"], r["product"])]
    if same:
        return "version" if any(inside(v, r) for v, r in same) else ""
    return "product"


WORDS = {"tested": "Shodan tested this flaw on the server and it answered as open.",
         "version": "The version the server shows is one of the affected versions.",
         "product": "The product answers on the internet. Its version is not visible from outside."}
DO = {"tested": "Install the vendor's update now. Then look for signs of a break-in since the date in the first column.",
      "version": "Confirm the version, install the vendor's update, and look for signs of a break-in since the date in the first column.",
      "product": "Check the version against the vendor's page today. If it is affected, install the update and look for signs of a break-in."}
HELP = "We can help: confirm the affected servers with you, plan the update, check the logs for a break-in, and watch the servers until it is closed."
_ORDER = ("tested", "version", "product")


def seen(hosts, rows=None):
    """[{cve, name, ..., level, because, do, help, hosts}] for an estate {ip: [records]}. One row per flaw, strongest proof first."""
    out = []
    for r in top() if rows is None else rows:
        by = {}
        for ip, ms in (hosts or {}).items():
            got = {evidence(m, r) for m in ms} - {""}
            if got:
                by[ip] = min(got, key=_ORDER.index)
        if by:
            lev = min(by.values(), key=_ORDER.index)
            out.append({k: r[k] for k in ("cve", "name", "vendor", "since", "ransomware", "link", "text", "score")}
                       | {"level": lev, "because": WORDS[lev], "do": DO[lev], "help": HELP, "hosts": sorted(ip for ip in by if by[ip] == lev),
                          "maybe": sorted(ip for ip in by if by[ip] != lev)})
    return sorted(out, key=lambda x: (_ORDER.index(x["level"]), -x["score"]))


def report(hosts):
    """The block of findings.json. Without a list it says so: "not checked" must never look like "clean"."""
    d = load()
    return {"date": d.get("date") or "", "checked": len(d.get("rows") or []), "rows": seen(hosts, d.get("rows") or []),
            "sources": {k: v.get("date") for k, v in (d.get("sources") or {}).items() if v.get("date")}}


if __name__ == "__main__":
    got = refresh(force="--force" in sys.argv)
    for i, r in enumerate(got.get("rows") or [], 1):
        print("%2d %3d %-17s %-10s %s %s" % (i, r["score"], r["cve"], r["since"], "*" if r["visible"] else " ", r["name"]))
    print("sources: %s" % json.dumps(got.get("sources") or {}))

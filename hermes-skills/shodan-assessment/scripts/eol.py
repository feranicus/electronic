"""eol.py - is this version still supported by its maker? From endoflife.date (MIT, free, no key).

Software out of support gets no repair for the next flaw. The engine knew a handful of such versions by hand; now the dates of
a whole table of products are loaded once a week and kept. A version we can not read, a product not in the table, a list that
did not load: no statement. Asked is endoflife.date only, with the name of a product, never of a customer.
"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.request

API = "https://endoflife.date/api/v1/products/%s/"
MAX_AGE_S = 7 * 86400
# (vendor, product) as Shodan writes it in cpe23 -> the name at endoflife.date
CPE = {("php", "php"): "php", ("apache", "tomcat"): "tomcat", ("drupal", "drupal"): "drupal", ("typo3", "typo3"): "typo3", ("grafana", "grafana"): "grafana",
       ("gitlab", "gitlab"): "gitlab", ("atlassian", "confluence"): "confluence", ("atlassian", "confluence_server"): "confluence", ("openssl", "openssl"): "openssl",
       ("mysql", "mysql"): "mysql", ("oracle", "mysql"): "mysql", ("mariadb", "mariadb"): "mariadb", ("postgresql", "postgresql"): "postgresql", ("mongodb", "mongodb"): "mongodb",
       ("redis", "redis"): "redis", ("elastic", "elasticsearch"): "elasticsearch", ("vmware", "esxi"): "esxi", ("vmware", "vcenter_server"): "vcenter",
       ("fortinet", "fortios"): "fortios", ("paloaltonetworks", "pan-os"): "panos", ("nodejs", "node.js"): "nodejs", ("vercel", "next.js"): "nextjs", ("python", "python"): "python",
       ("jquery", "jquery"): "jquery", ("angularjs", "angular.js"): "angularjs", ("joomla", "joomla\\!"): "joomla", ("liferay", "liferay_portal"): "liferay"}
_MEM = {}


def path():
    return os.environ.get("EOL_CACHE") or os.path.join(os.environ.get("DATA_DIR") or tempfile.gettempdir(), "eol.json")


def read(d):
    """[[cycle, end]] of one product. `end` = the day support ended, "" when it goes on. PURE."""
    return [[str(r.get("name") or ""), str(r.get("eolFrom") or "") if r.get("isEol") else ""] for r in ((d or {}).get("result") or {}).get("releases") or [] if r.get("name")]


def load(get=None, now=None):
    now = now or time.time()
    if _MEM.get("path") == path() and now - _MEM.get("at", 0) < 86400:
        return _MEM["v"]
    try:
        with open(path(), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {"at": 0, "p": {}}
    if now - d.get("at", 0) > MAX_AGE_S and (get or os.environ.get("SHIP_GATES_OFFLINE") != "1"):
        def _get(u):
            req = urllib.request.Request(u, headers={"User-Agent": "Herkos-Radar/1.0 (+https://herkos.net)"})
            with urllib.request.urlopen(req, timeout=8) as r:
                return json.loads(r.read().decode("utf-8"))
        bad = 0
        for name in sorted(set(CPE.values())):
            try:
                d["p"][name] = read((get or _get)(API % name))
            except Exception:
                bad += 1                           # the last copy of this product stays
                if bad > 4:
                    break
        print("[eol] %d products, %d did not answer" % (len(d["p"]), bad), file=sys.stderr)
        d["at"] = now if bad <= 4 else now - MAX_AGE_S + 6 * 3600
        try:
            with open(path() + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            os.replace(path() + ".tmp", path())
        except OSError as e:
            print("[eol] not kept on disk (%s)" % type(e).__name__, file=sys.stderr)
    _MEM.update(path=path(), at=now, v=d["p"])
    return d["p"]


def ended(name, version, table=None):
    """("8.1", "2025-12-31") when support of this version ended, else None. The longest cycle that fits decides."""
    v = re.match(r"\d+(?:\.\d+)*", str(version or ""))
    if not v:
        return None
    v = v.group(0).split(".")
    fits = [(c, e) for c, e in (load() if table is None else table).get(name) or [] if re.fullmatch(r"[\d.]+", c) and c.split(".") == v[:len(c.split("."))]]
    c = max(fits, key=lambda x: len(x[0]), default=None)
    return c if c and c[1] else None


def hit(m):
    """(product, version, day) of one scan record, or None."""
    for c in m.get("cpe23") or []:
        p = str(c).split(":")
        if len(p) > 5 and (p[3], p[4]) in CPE:
            e = ended(CPE[(p[3], p[4])], p[5])
            if e:
                return p[4].replace("\\", ""), p[5], e[1]
    return None

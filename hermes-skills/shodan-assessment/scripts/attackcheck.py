"""attackcheck.py - reads a log of the company's own web server or firewall and says whether a machine attacked it, and which kind.

Built from two things: what we saw on our own servers (18 September 2026: 803 requests in 38 minutes with 537 false sender addresses, looking for
key files) and what Microsoft, Shadowserver and the FBI wrote about ARTEX in November 2026. The most reliable sign of an AI attack agent is
its BEHAVIOUR: many different requests in a short time, and variations of the same trick at machine speed. Names are the weakest sign, because every program can lie about them.

    names     programs that say who they are: artex-enrich/, norma/, sqlmap, nuclei ...            certain tool, not certain attacker
    keys      asks for files that hold passwords: /.env, /.git/config ...
    variety   one sender asks for 25 or more different pages within a minute and most do not exist
    ladder    after a page exists, variations of attacks on exactly this page within minutes
    mask      one sender behind many false addresses: the same program, the same list, one request for each address
    guess     logins in a steady rhythm

A FREE DAILY REPORT OF SHADOWSERVER (a .csv table) is read too: what their sensors saw of the own network. verdict "sensor".

PURE: text in, answer out. Nothing is stored, nothing is sent, no address is looked up and nobody is contacted.
A clean answer means "not in this log", never "not attacked".
"""
import collections
import datetime
import json
import re

SEV = ("critical", "high", "medium", "low", "info")
MOST = 400000                    # lines
TOOLS = re.compile(r"artex-enrich/|\bnorma/\d|sqlmap|nuclei|nikto|gobuster|\bffuf|feroxbuster|dirsearch|wpscan|masscan|zgrab|\bnmap|hydra|cyberstrike|pentagi|openvas|acunetix|nessus", re.I)
AGENT = re.compile(r"artex-enrich/|\bnorma/\d|cyberstrike|pentagi", re.I)
KEYS = re.compile(r"/\.(?:env|git|aws|ssh|svn|npmrc|netrc|htpasswd|docker|kube)|id_rsa|credentials|wp-config|\.(?:sql|bak|pem|key)(?:$|\?)|/(?:config|secrets?|settings)\.(?:json|ya?ml|php|ini)|phpinfo|actuator/env", re.I)
TRICK = re.compile(r"union(?:\+|%20|\s)+select|\.\./|%2e%2e|<script|%3cscript|\$\{jndi|/etc/passwd|\{\{.{0,20}\}\}|%7b%7b|\bor(?:\+|%20)1=1|sleep\(|cmd=|xp_cmdshell|169\.254\.169\.254", re.I)
LOGIN = re.compile(r"log-?in|sign-?in|/auth|/owa/|/token|/session|wp-login|xmlrpc", re.I)
_CLF = re.compile(r'^(?:\S+:\d+\s+)?(\S+) \S+ \S+ \[([^\]]+)\] "([A-Z]{3,10}) (\S+)[^"]*" (\d{3}) \S+(?: "[^"]*" "([^"]*)")?')
_MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def _clf_time(s):
    m = re.match(r"(\d+)/(\w{3})/(\d{4}):(\d+):(\d+):(\d+)(?: ([+-])(\d\d)(\d\d))?", s)
    if not m or m.group(2) not in _MON:
        return None
    t = datetime.datetime(int(m.group(3)), _MON[m.group(2)], int(m.group(1)), int(m.group(4)), int(m.group(5)), int(m.group(6)), tzinfo=datetime.timezone.utc).timestamp()
    off = (int(m.group(8)) * 3600 + int(m.group(9)) * 60) if m.group(7) else 0
    return t - off if m.group(7) == "+" else t + off


def _iso(v):
    if isinstance(v, (int, float)):
        return float(v) / (1000 if v > 1e11 else 1)
    try:
        d = datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).timestamp()
    except ValueError:
        return None


def _pick(d, *names):
    for n in names:
        v = d
        for part in n.split("."):
            v = v.get(part) if isinstance(v, dict) else None
        if v not in (None, "", "-"):
            return v
    return None


def lines(text):
    """-> (rows [(time, address, method, path, status, program)], lines not understood). Apache, nginx, Caddy and other JSON, IIS (W3C)."""
    rows, bad, cols = [], 0, None
    for n, ln in enumerate(text.splitlines()):
        if n >= MOST:
            break
        ln = ln.strip("\ufeff \t")
        if not ln:
            continue
        if ln.startswith("#"):
            if ln.lower().startswith("#fields:"):
                cols = [c.lower() for c in ln.split()[1:]]
            continue
        r = None
        if ln.startswith("{"):
            try:
                d = json.loads(ln)
                uri = _pick(d, "path", "request_uri", "uri", "request.uri", "url", "cs-uri-stem")
                t = _iso(_pick(d, "ts", "time", "timestamp", "@timestamp", "time_iso8601"))
                ua = _pick(d, "ua", "user_agent", "http_user_agent", "request.headers.User-Agent", "agent")
                if uri and t:
                    r = (t, str(_pick(d, "ip", "remote_addr", "client_ip", "request.client_ip", "request.remote_ip", "src") or "?"), str(_pick(d, "method", "request_method", "request.method") or "GET"),
                         str(uri), int(str(_pick(d, "status", "status_code") or 0)[:3] or 0), str(ua[0] if isinstance(ua, list) and ua else ua or ""))
            except (ValueError, TypeError, AttributeError):
                r = None
        elif cols:
            v = dict(zip(cols, ln.split()))
            t = _iso("%sT%s+00:00" % (v.get("date"), v.get("time")))
            if t and v.get("cs-uri-stem"):
                q = v.get("cs-uri-query", "-")
                r = (t, v.get("c-ip", "?"), v.get("cs-method", "GET"), v["cs-uri-stem"] + ("?" + q if q != "-" else ""), int(re.sub(r"\D", "", v.get("sc-status", "0")) or 0), v.get("cs(user-agent)", "").replace("+", " "))
        else:
            m = _CLF.match(ln)
            t = _clf_time(m.group(2)) if m else None
            if t:
                r = (t, m.group(1), m.group(3), m.group(4), int(m.group(5)), m.group(6) or "")
        if r:
            rows.append(r)
        else:
            bad += 1
    rows.sort(key=lambda r: r[0])
    return rows, bad


def _bare(p):
    return p.split("?")[0].rstrip("/").lower() or "/"


def _windows(rs, span):
    """The densest stretch of `span` seconds of one sender: (different pages, not found, requests, start)."""
    best, a, seen, miss = (0, 0, 0, 0.0), 0, collections.Counter(), 0
    for b, r in enumerate(rs):
        seen[_bare(r[3])] += 1
        miss += r[4] >= 400
        while r[0] - rs[a][0] > span:
            k = _bare(rs[a][3])
            seen[k] -= 1
            if not seen[k]:
                del seen[k]
            miss -= rs[a][4] >= 400
            a += 1
        if len(seen) > best[0]:
            best = (len(seen), miss, b - a + 1, rs[a][0])
    return best


def _utc(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M") if t else ""


BAD = re.compile(r"sinkhole|infect|botnet|malware|compromis|brute|scan|attack|drone|webshell|backdoor|ransom|c2|honeypot", re.I)


def shadow(text):
    """A table of Shadowserver -> {"verdict": "sensor", ...} or None when it is another file. One row = one thing seen at one address of the own network."""
    import csv
    import io
    rd = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    head = {str(h or "").strip().lower(): h for h in rd.fieldnames or []}
    ip = next((head[k] for k in ("src_ip", "ip", "dst_ip") if k in head), None)
    if "timestamp" not in head or not ip or not {"asn", "src_asn", "tag", "infection", "severity"} & set(head):
        return None
    kinds, n, days = {}, 0, []
    for r in rd:
        if n >= MOST:
            break
        g = lambda k: str(r.get(head.get(k)) or "").strip()                                          # noqa: E731,B023
        n += 1
        what = next((g(k) for k in ("infection", "tag", "protocol", "type") if g(k)), "not named")[:80]
        port = next((g(k) for k in ("port", "src_port", "dst_port") if g(k)), "")
        k = kinds.setdefault(what, {"name": what, "count": 0, "hosts": set(), "bad": bool(BAD.search(what + " " + g("type"))) or "infection" in head or "src_ip" in head, "sev": ""})
        k["count"] += 1
        k["sev"] = min((x for x in (k["sev"], g("severity").lower()) if x in SEV), key=SEV.index, default="")
        if len(k["hosts"]) < 200:
            k["hosts"].add(str(r.get(ip) or "") + (":" + port if port and "ip" == str(ip).lower() else ""))
        days.append(g("timestamp")[:16])
    if not n:
        return None
    rows = sorted(kinds.values(), key=lambda k: (not k["bad"], SEV.index(k["sev"]) if k["sev"] in SEV else 9, -k["count"]))[:20]
    return {"verdict": "sensor", "signs": [], "senders": [], "lines": n, "unread": 0, "from": min(days), "to": max(days), "kinds": [dict(k, hosts=sorted(k["hosts"])[:8], servers=len(k["hosts"])) for k in rows]}


def check(text):
    """-> {"verdict", "signs": [...], "senders": [...], "lines", "unread", "from", "to"}.
    verdict: agent = behaves like an AI attack agent, attack = automatic attack, scan = looking around, clean, unread = we could not read this file."""
    if "timestamp" in text[:400].lower() and "," in text[:400]:
        got = shadow(text)
        if got:
            return got
    rows, bad = lines(text)
    if len(rows) < 5 or bad > 4 * len(rows):
        return {"verdict": "unread", "signs": [], "senders": [], "lines": len(rows), "unread": bad, "from": "", "to": ""}
    by, signs, who = collections.defaultdict(list), [], {}
    for r in rows:
        by[r[1]].append(r)

    def sign(key, n, addrs, first, sample):
        signs.append({"key": key, "count": n, "senders": len(set(addrs)), "first": _utc(first), "sample": [str(s)[:120] for s in sample][:4]})
        for a in addrs:
            who.setdefault(a, set()).add(key)

    named = [r for r in rows if TOOLS.search(r[5])]
    if named:
        sign("names", len(named), [r[1] for r in named], named[0][0], sorted({TOOLS.search(r[5]).group(0) for r in named}))
    keys = [r for r in rows if KEYS.search(r[3])]
    got = [r for r in keys if r[4] == 200]
    if len(keys) >= 3:
        sign("keys", len(keys), [r[1] for r in keys], keys[0][0], sorted({_bare(r[3]) for r in keys}))
    fast, ladder = [], []
    for a, rs in by.items():
        w = _windows(rs, 60)
        if w[0] >= 25 and w[1] >= 0.5 * w[2]:
            fast.append((a, w))
        hits = {}
        for r in rs:
            if TRICK.search(r[3]):
                hits.setdefault(_bare(r[3]), []).append(r)
        for page, h in hits.items():
            if len({x[3] for x in h}) >= 5 and any(h[i + 4][0] - h[i][0] <= 300 for i in range(len(h) - 4)):
                ladder.append((a, page, h))
    if fast:
        sign("variety", max(w[0] for _a, w in fast), [a for a, _w in fast], min(w[3] for _a, w in fast), ["%d pages in one minute" % w[0] for _a, w in sorted(fast, key=lambda x: -x[1][0])])
    if ladder:
        sign("ladder", sum(len(h) for _a, _p, h in ladder), [a for a, _p, _h in ladder], min(h[0][0] for _a, _p, h in ladder), [p for _a, p, _h in ladder])
    # one program behind many addresses: in one hour, one program name, 20+ senders with 1 or 2 requests each, nearly all pages different and missing
    groups = collections.defaultdict(list)
    for r in rows:
        groups[(r[5], int(r[0] // 3600))].append(r)
    for (ua, _h), g in groups.items():
        c = collections.Counter(r[1] for r in g)
        few = [r for r in g if c[r[1]] <= 3]
        if len({r[1] for r in few}) >= 20 and sum(r[4] >= 400 or bool(KEYS.search(r[3])) for r in few) >= 0.6 * len(few) and len({_bare(r[3]) for r in few}) >= 0.3 * len(few):
            sign("mask", len(few), [r[1] for r in few], few[0][0], [ua or "no program name"])
            break
    logins = collections.defaultdict(list)
    for r in rows:
        if r[2] == "POST" and LOGIN.search(r[3]) and (r[4] in (400, 401, 403, 422, 429) or r[4] in (200, 302)):
            logins[(r[5], _bare(r[3]))].append(r)
    for (_ua, page), g in logins.items():
        gaps = sorted(b[0] - a[0] for a, b in zip(g, g[1:]))
        if len(g) >= 30 and gaps[len(gaps) // 2] <= 5 and sum(r[4] in (400, 401, 403, 422, 429) for r in g) >= 0.7 * len(g):
            sign("guess", len(g), [r[1] for r in g], g[0][0], [page])
            break
    have = {s["key"] for s in signs}
    agent = any(AGENT.search(r[5]) for r in named) or ("ladder" in have and "variety" in have and any({"ladder", "variety"} <= k for k in who.values()))
    verdict = "agent" if agent else "attack" if have & {"ladder", "mask", "guess", "variety"} or (named and len(named) >= 20) else "scan" if have else "clean"
    top = sorted(who, key=lambda a: (-len(who[a]), -len(by[a])))[:10]
    return {"verdict": verdict, "signs": signs, "senders": [{"address": a, "requests": len(by[a]), "signs": sorted(who[a]), "first": _utc(by[a][0][0]), "last": _utc(by[a][-1][0])} for a in top],
            "answered": sorted({_bare(r[3]) for r in got})[:10], "lines": len(rows), "unread": bad, "from": _utc(rows[0][0]), "to": _utc(rows[-1][0])}

"""inside.py - K10: what stands in a cloud account that nobody can see from outside.

Two ways in, and in both of them no password and no key of a customer ever reaches us:

    FILE   the customer runs Prowler (open source, Apache 2.0) in the shell of his own cloud, with his own read-only login, and gives us the result file
    OWN    our own DigitalOcean account, read with the token the server has anyway. Only questions (GET), nothing is changed

    permit -> read -> group -> compare -> explain -> publish          a LangGraph graph (steps.py)

PERMIT   without the name of the company, who allowed it and until when, nothing is read. Accounts can be named; another one in the file is refused
READ     one finding after the other. The raw file holds settings of servers, also passwords in plain text: this part is dropped here and the file is not kept
COMPARE  with the last look at the same accounts: new, and repaired
EXPLAIN  three sentences by a model, checked by code; without a model our own sentence stands there
"""
import base64
import gzip
import html
import io
import json
import os
import re
import time
import uuid

from . import steps
from . import joblog
from .settings import DATA_DIR

PROWLER = "5.55.0"                                     # PyPI, 1 Jan 2027; the format of its file was read in this version and with 153 checks on a test account
HOUSE, MAX_FILE, MAX_OPEN, MAX_ROWS, MOST = "s4biz.io", 60 * 1024 * 1024, 1500 * 1024 * 1024, 200000, 400
SEV = ("Critical", "High", "Medium", "Low", "Informational")
TAIL = "--status FAIL -M json-ocsf -F herkos"
GET_IT = "curl -LsSf https://astral.sh/uv/install.sh | sh && . $HOME/.local/bin/env && uv tool install --python 3.12 prowler==%s" % PROWLER
# What the customer pastes into the shell of his own cloud. From docs.prowler.com, read on 1 Jan 2027.
COMMANDS = [
    {"cloud": "AWS", "where": "AWS CloudShell", "right": "a role with the AWS policies SecurityAudit and ViewOnlyAccess", "run": "cd /tmp && export HOME=/tmp && %s && prowler aws %s" % (GET_IT, TAIL), "file": "/tmp/output/herkos.ocsf.json"},
    {"cloud": "Microsoft Azure", "where": "Azure Cloud Shell (Bash)", "right": "the role Reader on the subscription", "run": "%s && prowler azure --az-cli-auth %s" % (GET_IT, TAIL), "file": "output/herkos.ocsf.json"},
    {"cloud": "Google Cloud", "where": "Google Cloud Shell", "right": "the role Viewer on the project", "run": "gcloud auth application-default login && %s && prowler gcp --project-ids PROJECT %s" % (GET_IT, TAIL), "file": "output/herkos.ocsf.json"},
    {"cloud": "GitHub", "where": "your own computer", "right": "a fine-grained token, read only, in GITHUB_PERSONAL_ACCESS_TOKEN", "run": "%s && prowler github --organization NAME %s" % (GET_IT, TAIL), "file": "output/herkos.ocsf.json"},
]
NAME = {"aws": "AWS", "azure": "Microsoft Azure", "gcp": "Google Cloud", "github": "GitHub", "m365": "Microsoft 365", "digitalocean": "DigitalOcean", "kubernetes": "Kubernetes", "oraclecloud": "Oracle Cloud", "cloudflare": "Cloudflare",
        "googleworkspace": "Google Workspace", "alibabacloud": "Alibaba Cloud", "openstack": "OpenStack"}


class No(ValueError):
    """Refused, with a reason a person can read."""


# ---------------------------------------------------------------- permission
def permit(p, now=None):
    """{company, by, ref, until, accounts} -> the same, tidy. Raises No."""
    now = now or time.time()
    t = lambda k, n=160: " ".join(str(p.get(k) or "").split())[:n]                         # noqa: E731
    out = {"company": t("company"), "by": t("by"), "ref": t("ref"), "until": t("until", 10), "accounts": [a for a in re.split(r"[\s,;]+", str(p.get("accounts") or "").strip()) if a][:50]}
    if len(out["company"]) < 2:
        raise No("Name the company the account belongs to.")
    if len(out["by"]) < 5 or " " not in out["by"]:
        raise No("Name the person at the company who allowed it: first name, last name, role.")
    if len(out["ref"]) < 4:
        raise No("Name the paper: contract, letter or mail, with its date.")
    try:
        end = time.mktime(time.strptime(out["until"], "%Y-%m-%d")) + 86400
    except (ValueError, OverflowError):
        raise No("Until when is it allowed? Write the day like 2027-01-31.")
    if end < now:
        raise No("The permission ended on %s." % out["until"])
    return out


# ---------------------------------------------------------------- the file of Prowler
def rows(raw):
    """Each finding of a json-ocsf file, one at a time. Plain or .gz. What a server's settings say (resources.data) never leaves this function."""
    if raw[:2] == b"\x1f\x8b":
        fh = io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(raw)), encoding="utf-8", errors="replace")
    else:
        fh = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", errors="replace")
    dec, buf, opened, n = json.JSONDecoder(), "", 0, 0
    while True:
        part = fh.read(1 << 20)
        opened += len(part)
        if opened > MAX_OPEN:
            raise No("The file is larger than we read at once.")
        buf = (buf + part).lstrip("[, \r\n\t")
        at = 0
        while at < len(buf) and buf[at] == "{":
            try:
                o, end = dec.raw_decode(buf, at)
            except ValueError:
                break
            n += 1
            if n > MAX_ROWS:
                raise No("More than %d lines." % MAX_ROWS)
            yield o
            at = end
            while at < len(buf) and buf[at] in ", \r\n\t]":
                at += 1
        buf = buf[at:]
        if len(buf) > 30_000_000 or (buf and buf[0] != "{"):
            raise No("This is not a result file of Prowler. Use the file that ends with .ocsf.json.")
        if not part:
            return


def _text(x, n):
    return " ".join(str(x or "").split())[:n]


def line(o):
    """One finding in our words, or None when it is no finding of Prowler. PURE"""
    try:
        m, f = o["metadata"], o["finding_info"]
        if str((m.get("product") or {}).get("name")) != "Prowler":
            return None
        r = (o.get("resources") or [{}])[0]
        c = o.get("cloud") or {}
        un = o.get("unmapped") or {}
        sev = str(o.get("severity") or "Low")
        comp = un.get("compliance") or {}
        return {"check": _text(m["event_code"], 120), "title": _text(f.get("title"), 200), "sev": sev if sev in SEV else "Low", "fail": o.get("status_code") == "FAIL" and o.get("status") != "Suppressed", "detail": _text(o.get("status_detail") or o.get("message"), 300),
                "why": _text(o.get("risk_details"), 500), "fix": _text((o.get("remediation") or {}).get("desc"), 500), "link": next((u for u in (o.get("remediation") or {}).get("references") or [] if str(u).startswith("https://")), ""),
                "service": _text((r.get("group") or {}).get("name"), 40), "resource": _text(r.get("name") or r.get("uid"), 120), "region": _text(r.get("region") or c.get("region") or r.get("namespace"), 40),
                "provider": _text(c.get("provider") or un.get("provider"), 30).lower(), "account": _text((c.get("account") or {}).get("uid") or un.get("provider_uid"), 80), "iso": sorted({str(x) for k, v in comp.items() if "ISO27001" in k.replace("-", "").replace(" ", "") and "2022" in k for x in v})[:6],
                "day": _text(o.get("time_dt"), 10)}
    except (KeyError, TypeError, AttributeError, IndexError):
        return None


def group(lines):
    """One card for each check, the worst first. -> {"cards", "accounts", "providers", "seen"}. PURE"""
    cards, acc, seen = {}, {}, 0
    for x in lines:
        seen += 1
        if x["account"]:
            acc[x["account"]] = x["provider"]
        if not x["fail"]:
            continue
        c = cards.setdefault((x["provider"], x["check"]), dict({k: x[k] for k in ("check", "title", "sev", "why", "fix", "link", "service", "provider", "detail", "iso")}, n=0, where=[], regions=[]))
        c["n"] += 1
        if SEV.index(x["sev"]) < SEV.index(c["sev"]):
            c["sev"] = x["sev"]
        if len(c["where"]) < 12 and x["resource"] and x["resource"] not in c["where"]:
            c["where"].append(x["resource"])
        if x["region"] and x["region"] not in c["regions"]:
            c["regions"].append(x["region"])
    return {"cards": sorted(cards.values(), key=lambda c: (SEV.index(c["sev"]), -c["n"], c["check"])), "accounts": [{"id": a, "provider": p} for a, p in sorted(acc.items())], "seen": seen}


# ---------------------------------------------------------------- our own DigitalOcean
DATA_PORTS = {3306, 5432, 6379, 27017, 9200, 1433, 11211, 2375, 9000, 5601}


def _opens(ports, port):
    """Does "22", "8000-9000", "all", "0" open this port? PURE"""
    p = str(ports or "")
    if p in ("all", "0", ""):
        return True
    a, _s, b = p.partition("-")
    return a.isdigit() and (b or a).isdigit() and int(a) <= port <= int(b or a)


def digitalocean(get):
    """`get(path)` -> (status, dict). Questions only. -> (lines like `line()`, [what could not be read]). No answer is "not checked", never "fine"."""
    out, blind = [], []

    def ask(path, key):
        try:
            code, d = get(path)
        except Exception as e:
            code, d = type(e).__name__, {}
        if code != 200 or not isinstance(d, dict):
            blind.append("%s (%s)" % (key, code))
            return None
        return d.get(key) or []
    st, me = get("/v2/account")
    acc = str(((me or {}).get("account") or {}).get("uuid") or ((me or {}).get("account") or {}).get("email") or "digitalocean") if st == 200 else "digitalocean"

    def say(ok, check, sev, title, resource, detail, why, fix, service, region="", iso=()):
        out.append({"check": "do_" + check, "title": title, "sev": sev, "fail": not ok, "detail": detail, "why": why, "fix": fix, "link": "https://docs.digitalocean.com/", "service": service, "resource": str(resource)[:120], "region": str(region or ""), "provider": "digitalocean", "account": acc,
                    "iso": list(iso), "day": time.strftime("%Y-%m-%d", time.gmtime())})
    drops, walls = ask("/v2/droplets?per_page=200", "droplets"), ask("/v2/firewalls?per_page=200", "firewalls")
    for d in drops or []:
        reg, f = (d.get("region") or {}).get("slug", ""), d.get("features") or []
        if walls is not None:
            own = [w for w in walls if d.get("id") in (w.get("droplet_ids") or []) or set(w.get("tags") or []) & set(d.get("tags") or [])]
            say(bool(own), "droplet_firewall", "High", "Server without a cloud firewall", d.get("name"), "No cloud firewall is connected to this server.", "Every port a program opens is open to the whole internet at once. A forgotten test page or database is found within hours.",
                "Create a cloud firewall that lets in only the web ports and the access of the team, and connect the server to it.", "server", reg, ("8.20", "8.22"))
        say("backups" in f, "droplet_backup", "Medium", "Server without backups of the provider", d.get("name"), "The backup function is off.", "After a broken disk, an error or an attack the server must be built by hand.", "Switch on backups, or name the other backup that was restored as a test.", "server", reg, ("8.13",))
        say("monitoring" in f, "droplet_monitoring", "Low", "Server without the monitoring agent", d.get("name"), "The agent for memory and disk is not installed.", "A full disk or memory is noticed only when the site is down.", "Install the agent and set an alarm for memory, disk and load.", "server", reg, ("8.16",))
    for w in walls or []:
        bad = [(r.get("ports"), r.get("protocol")) for r in w.get("inbound_rules") or [] if {"0.0.0.0/0", "::/0"} & set((r.get("sources") or {}).get("addresses") or []) and r.get("protocol") in ("tcp", "udp")]
        say(not any(_opens(p, 22) for p, x in bad if x == "tcp"), "ssh_open", "Medium", "Remote login open to the whole internet", w.get("name"), "Port 22 is open to every address.", "Machines try stolen and guessed logins on it all day, and a flaw in the login program would be open to everybody.",
            "Let in only the addresses of the team or a VPN.", "firewall", "", ("8.20", "8.5"))
        db = sorted({q for p, x in bad if x == "tcp" for q in DATA_PORTS if _opens(p, q)})
        say(not db, "data_port_open", "Critical", "Database or admin port open to the whole internet", w.get("name"), "Open to every address: " + ", ".join(map(str, db)) if db else "", "Databases are found by scanners within hours and emptied for ransom.", "Close these ports. Programs reach the database over the private network.", "firewall", "", ("8.20", "8.22"))
    for d in ask("/v2/databases?per_page=200", "databases") or []:
        rules = ask("/v2/databases/%s/firewall" % d.get("id"), "rules")
        if rules is not None:
            say(bool(rules), "database_sources", "High", "Managed database that accepts connections from everywhere", d.get("name"), "The list of trusted sources is empty.", "Only the password stands between the internet and the data.", "Name the servers that may connect under trusted sources.", "database", d.get("region"), ("8.20", "8.3"))
        say(int(d.get("num_nodes") or 1) > 1, "database_standby", "Low", "Database without a standby", d.get("name"), "One node only.", "When the node fails, the data is not reachable until it is repaired.", "Add a standby node for everything customers use.", "database", d.get("region"), ("8.14",))
    for k in ask("/v2/kubernetes/clusters?per_page=200", "kubernetes_clusters") or []:
        say(bool(k.get("auto_upgrade")), "cluster_upgrade", "Medium", "Kubernetes cluster without automatic updates", k.get("name"), "Version %s, automatic updates are off." % k.get("version"), "Security updates of the cluster wait for a person.", "Switch on automatic updates and name the hour.", "kubernetes", k.get("region"), ("8.8",))
    for b in ask("/v2/load_balancers?per_page=200", "load_balancers") or []:
        enc = any(r.get("entry_protocol") in ("https", "http2", "http3") for r in b.get("forwarding_rules") or [])
        say(bool(b.get("redirect_http_to_https")) or not any(r.get("entry_protocol") == "http" for r in b.get("forwarding_rules") or []), "balancer_plain", "Medium", "Load balancer that serves pages without encryption", b.get("name"),
            "Plain http is not sent on to https%s." % ("" if enc else ", and there is no https at all"), "Logins can be read on the way.", "Switch on the redirect to https.", "network", (b.get("region") or {}).get("slug", ""), ("8.24",))
    for k in ask("/v2/spaces/keys?per_page=200", "keys") or []:
        g = k.get("grants") or []
        full = not g or any(x.get("permission") == "fullaccess" or not x.get("bucket") for x in g)
        say(not full, "storage_key", "Medium", "Storage key that can read and delete everything", k.get("name"), "The key has full access to all file stores.", "One leaked key is enough to copy and delete all files, backups too.", "Make one key for each program, for its own store only, and delete this one.", "storage", "", ("5.15", "8.3"))
    al = ask("/v2/monitoring/alerts?per_page=200", "policies")
    if al is not None:
        say(any(p.get("enabled") for p in al), "no_alarm", "Medium", "No alarm is set in the account", "account", "No active alarm rule.", "Nobody is told when a server is full or down.", "Set alarms for memory, disk, load and for each site.", "monitoring", "", ("8.16",))
    return out, blind


def _do_get(path):
    import requests
    r = requests.get("https://api.digitalocean.com" + path, headers={"Authorization": "Bearer " + os.environ.get("DO_API_TOKEN", "").strip()}, timeout=30)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {}


# ---------------------------------------------------------------- the graph
def _home():
    p = os.path.join(str(DATA_DIR), "inside")
    os.makedirs(p, exist_ok=True)
    return p


def _place(i):
    """The folder of one result, or None. The name comes from our own list of folders, never from the address the browser asked for."""
    return next((os.path.join(_home(), n) for n in os.listdir(_home()) if n == i and re.fullmatch(r"[0-9a-f]{16}", n)), None)


def every():
    out = []
    for n in os.listdir(_home()):
        try:
            with open(os.path.join(_home(), n, "result.json"), encoding="utf-8") as fh:
                out.append(json.load(fh))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda r: -r["ts"])


def compare(old, cards):
    """(new checks, repaired checks) against the last look at the same accounts. PURE"""
    a, b = {(c["provider"], c["check"]) for c in (old or {}).get("cards") or []}, {(c["provider"], c["check"]) for c in cards}
    return [c for c in cards if (c["provider"], c["check"]) not in a] if old else [], [c for c in (old or {}).get("cards") or [] if (c["provider"], c["check"]) not in b]


def count(cards):
    return {s: sum(1 for c in cards if c["sev"] == s) for s in SEV}


STEPS = [("permit", "Check the permission", 1), ("read", "Read the settings", 25), ("group", "Put the same findings together", 1), ("compare", "Compare with the last time", 1), ("explain", "Say it in plain words", 20), ("publish", "Write the report", 1)]

# The process in words, for the architecture picture and the white paper (archflow.flows). One entry for each step above.
FLOW = {"title": "INSIDE THE CLOUD IN DETAIL - one look into a cloud account", "about": "the customer runs an open source check (Prowler) with his own login and gives us the result file; our own DigitalOcean account is read with questions of our own. No login of a customer comes to us",
        "before": [["PERMISSION", ["who has allowed it, for which accounts, on which paper, until when"], "no AI", "the customer, with his name"], ["CHECK RUNS THERE", ["the command runs in the shell of the customer's own cloud"], "no AI", "the customer"]],
        "who": {"permit": [["without company, person, paper and end date nothing is read"], "no AI", "code"], "read": [["failed checks only; settings and passwords in the file are not read", "the file is thrown away"], "no AI", "code"],
                "group": [["the same finding at many places becomes one card; the account must stand in the permission"], "no AI", "code"], "compare": [["new and repaired since the last look"], "no AI", "code"],
                "explain": [["three sentences for the manager"], "DeepSeek writes", "code refuses what is not in the findings"], "publish": [["report with way to repair and the point of ISO 27001"], "no AI", "code"]},
        "after": [["REPAIR TOGETHER", ["the customer repairs, we explain; then the same look once more"], "no AI", "the customer"]]}


def look(permission, source, user, own=False, write=None, now=None, log=None):
    """source = the bytes of the file, or for our own account a function like _do_get. -> the result, stored"""
    now, s = now or time.time(), {"ts": now or time.time()}

    def allow(s):
        s["permit"] = permit(permission, now)

    def read(s):
        if own:
            s["lines"], s["blind"] = digitalocean(source)
            if not any(x for x in s["lines"]) and s["blind"]:
                raise No("DigitalOcean gave no answer: " + ", ".join(s["blind"][:4]))
        else:
            s["lines"], s["blind"] = [x for x in map(line, rows(source)) if x], []
            if not s["lines"]:
                raise No("This is not a result file of Prowler, or it holds no finding. Use the file that ends with .ocsf.json.")

    def sort(s):
        if log:
            log.say("%d findings read%s" % (len(s["lines"]), ", not answered: " + ", ".join(s["blind"][:6]) if s["blind"] else ""))
        s.update(group(s.pop("lines")))
        if log:
            log.say("%d kinds of findings in %d accounts" % (len(s["cards"]), len(s["accounts"])))
        want = set(s["permit"]["accounts"])
        other = [a["id"] for a in s["accounts"] if want and a["id"] not in want]
        if other:
            raise No("The permission does not name this account: %s" % ", ".join(other[:3]))

    def last(s):
        ids = sorted(a["id"] for a in s["accounts"])
        s["old"] = next((r for r in every() if sorted(a["id"] for a in r["accounts"]) == ids), None)
        new, fixed = compare(s["old"], s["cards"])
        s["new"], s["repaired"] = [c["check"] for c in new], [{"title": c["title"], "check": c["check"]} for c in fixed]

    def explain(s):
        n = count(s["cards"])
        s["said"] = "%d kinds of findings in %d account%s: %s." % (len(s["cards"]), len(s["accounts"]), "" if len(s["accounts"]) == 1 else "s", ", ".join("%d %s" % (v, k.lower()) for k, v in n.items() if v) or "nothing open")
        top = s["cards"][:5]
        if write and top:
            from .campaign import door
            from .redalerts import BANNED, fits
            facts = "\n".join("- %s (%s, %d places). %s" % (c["title"], c["sev"], c["n"], c["why"]) for c in top)
            t = " ".join(door.plain(write("Write 3 short sentences for the manager of a company: what is the most important thing in this cloud account and what comes first. Plain words, only from these facts, no other number, no dash, no name of a tool.\n" + facts)).split())
            if 40 < len(t) < 700 and not BANNED.search(t) and fits(t, facts):
                s["said"] += " " + t

    def publish(s):
        i = uuid.uuid4().hex[:16]
        r = {"id": i, "ts": now, "user": user, "own": bool(own), "company": s["permit"]["company"], "permit": s["permit"], "accounts": s["accounts"], "cards": s["cards"][:MOST], "count": count(s["cards"]), "seen": s["seen"], "blind": s["blind"], "new": s["new"], "repaired": s["repaired"],
             "before": (s["old"] or {}).get("ts") or 0, "said": s["said"]}
        d = os.path.join(_home(), i)
        os.makedirs(d, exist_ok=True)
        for name, text in (("report.html", page(r)), ("result.json", json.dumps(r, ensure_ascii=False))):
            with open(os.path.join(d, name + ".tmp"), "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(os.path.join(d, name + ".tmp"), os.path.join(d, name))
        s["result"] = r
    return steps.run([("permit", allow), ("read", read), ("group", sort), ("compare", last), ("explain", explain), ("publish", publish)], s, log=log)["result"]


def page(r):
    """The report as one page, ready to print. PURE"""
    e, day = lambda x: html.escape(str(x if x is not None else ""), quote=True), lambda t: time.strftime("%d %b %Y", time.gmtime(t))                                   # noqa: E731
    col = {"Critical": "#b91c1c", "High": "#d9480f", "Medium": "#a16207", "Low": "#3b5b8c", "Informational": "#64748b"}
    card = lambda c: ("<section><h3><span class='s' style='background:%s'>%s</span> %s%s</h3><p class='m'>%s, %s. %d place%s%s</p><p>%s</p><p><b>What to do:</b> %s%s</p><p class='m w'>%s%s</p></section>") % (                # noqa: E731
        col[c["sev"]], e(c["sev"]), e(c["title"]), " <span class='n'>new</span>" if c["check"] in r["new"] else "", e(NAME.get(c["provider"], c["provider"])), e(c["service"]), c["n"], "" if c["n"] == 1 else "s", (", region " + e(", ".join(c["regions"][:4]))) if c["regions"] else "",
        e(c["why"] or c["detail"]), e(c["fix"]), " <a href='%s'>Guide</a>" % e(c["link"]) if c["link"] else "", e(", ".join(c["where"][:12])) + (" and %d more" % (c["n"] - len(c["where"][:12])) if c["n"] > len(c["where"][:12]) else ""), "<br>ISO 27001:2022: " + e(", ".join(c["iso"])) if c["iso"] else "")
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'><title>Inside the cloud: %s</title><style>*{box-sizing:border-box}body{margin:0;font:15px/1.55 system-ui,Segoe UI,Arial,sans-serif;color:#1b2340;background:#f4f5fb}"
            "header{background:#17153b;color:#fff;padding:36px 20px}header div,main{max-width:940px;margin:auto}h1{margin:0 0 6px;font-size:28px}header p{margin:4px 0;color:#cfd0ea}main{padding:18px 20px 50px}section,.box{background:#fff;border:1px solid #dfe2f0;border-radius:12px;padding:14px 20px;margin:12px 0;break-inside:avoid}"
            "h2{margin:26px 0 4px;font-size:20px}h3{margin:0 0 4px;font-size:16px}.s{color:#fff;border-radius:6px;padding:2px 9px;font-size:12px;margin-right:6px}.n{background:#ede9fe;color:#4c1d95;border-radius:6px;padding:2px 8px;font-size:12px}.m{color:#5a6280;font-size:13px}.w{overflow-wrap:anywhere}p{margin:5px 0}"
            ".c{display:flex;gap:10px;flex-wrap:wrap}.c div{flex:1;min-width:110px;background:#fff;border:1px solid #dfe2f0;border-radius:12px;padding:10px 16px}.c b{display:block;font-size:26px}a{color:#4338ca}</style></head><body><header><div><h1>Inside the cloud</h1><p>%s, %s</p><p>%s</p></div></header><main>"
            "<div class='c'>%s</div><div class='box'><p>%s</p>%s%s</div>%s%s<div class='box m'><p><b>Permission:</b> %s, %s, until %s.</p><p>%s Questions only: nothing was changed in the account. %s</p></div></main></body></html>") % (
        e(r["company"]), e(r["company"]), day(r["ts"]), e(", ".join("%s %s" % (NAME.get(a["provider"], a["provider"]), a["id"]) for a in r["accounts"][:6])), "".join("<div><b style='color:%s'>%d</b>%s</div>" % (col[k], r["count"][k], k) for k in SEV[:4]), e(r["said"]),
        "<p>Since %s: %d new, %d repaired.</p>" % (day(r["before"]), len(r["new"]), len(r["repaired"])) if r["before"] else "", "<p><b>Not checked:</b> %s</p>" % e(", ".join(r["blind"])) if r["blind"] else "", "".join(map(card, r["cards"])) or "<section>No open finding.</section>",
        "<h2>Repaired since the last look</h2><section>%s</section>" % "<br>".join(e(c["title"]) for c in r["repaired"]) if r["repaired"] else "", e(r["permit"]["by"]), e(r["permit"]["ref"]), e(r["permit"]["until"]),
        "Read with our own read-only questions to DigitalOcean." if r["own"] else "Checks by Prowler %s (open source, Apache 2.0), run by the company itself with its own login." % PROWLER, "Settings and passwords in the result file were not read into this report, and the file was not kept." if not r["own"] else "")


def build_router(view, admin, log=lambda **k: None):
    from fastapi import APIRouter, Depends, HTTPException, Request
    from fastapi.responses import HTMLResponse
    from fastapi.concurrency import run_in_threadpool
    from pydantic import BaseModel
    from .campaign.store import org_of
    r = APIRouter(prefix="/api/inside", tags=["inside"])

    def house(user):
        if org_of(user) != HOUSE:
            raise HTTPException(status_code=404, detail="not found")

    def writer(prompt):
        from .campaign import door
        door.use("herkos-inside")
        return door.write(prompt, caller="inside")

    def go(job, *a, **k):
        m = re.fullmatch(r"in-([0-9a-f]{16})", str(job or ""))                                    # the page chose the number, so it can watch. It is written anew from its value
        job = "in-%016x" % (int(m.group(1), 16) if m else 0)
        if not m or joblog.has(job):
            job = "in-" + uuid.uuid4().hex[:16]
        live = joblog.start(job, a[2], "Inside the cloud: " + str((a[0] or {}).get("company") or "")[:80], STEPS, kind="inside")
        try:
            x = look(*a, log=live, **k)
        except No as e:
            live.fail(str(e))
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            live.fail("A fault stopped it: " + type(e).__name__)
            raise
        live.done("The report is ready.")
        log(evt="cloud_inside", own=x["own"], accounts=len(x["accounts"]), cards=len(x["cards"]))
        return {"id": x["id"]}

    class OwnReq(BaseModel):
        job: str = ""

    @r.get("")
    def board(user=Depends(view)):
        house(user)
        keep = ("id", "ts", "company", "accounts", "count", "own", "new", "repaired", "user", "blind")
        return {"runs": [{k: x[k] for k in keep} for x in every()[:60]], "commands": COMMANDS, "own": bool(os.environ.get("DO_API_TOKEN", "").strip())}

    @r.post("/file")
    async def file(request: Request, user=Depends(view)):
        """The result file as the body, the permission in the header X-Permit (base64 of JSON: names do not belong in an address that every log writes down).
        The file is read in memory and thrown away: a form would have written it to the disk."""
        house(user)
        try:
            p = json.loads(base64.b64decode(request.headers.get("x-permit", "")[:4000]).decode("utf-8"))
            permit(p if isinstance(p, dict) else {})
        except No as e:
            raise HTTPException(status_code=400, detail=str(e))
        except ValueError:
            raise HTTPException(status_code=400, detail="The permission is missing.")
        raw = bytearray()
        async for part in request.stream():
            raw += part
            if len(raw) > MAX_FILE:
                raise HTTPException(status_code=413, detail="The file is larger than 60 MB. Pack it with gzip first.")
        return await run_in_threadpool(go, request.headers.get("x-job", ""), p, bytes(raw), user, write=writer)

    @r.post("/own")
    def own(q: OwnReq, user=Depends(admin)):
        """Our own DigitalOcean account. The permission is ours: an administrator of the house presses the button."""
        house(user)
        if not os.environ.get("DO_API_TOKEN", "").strip():
            raise HTTPException(status_code=409, detail="This server has no DO_API_TOKEN.")
        p = {"company": "S4Biz Group", "by": "Administrator " + user, "ref": "own account, by button", "until": time.strftime("%Y-%m-%d", time.gmtime(time.time() + 86400))}
        return go(q.job, p, _do_get, user, own=True, write=writer)

    @r.get("/{i}/report")
    def report(i: str, user=Depends(view)):
        house(user)
        p = _place(i)
        if not p or not os.path.exists(os.path.join(p, "report.html")):
            raise HTTPException(status_code=404, detail="not found")
        with open(os.path.join(p, "report.html"), encoding="utf-8") as fh:
            return HTMLResponse(fh.read(), headers={"Cache-Control": "no-store"})

    @r.post("/{i}/delete")
    def delete(i: str, user=Depends(view)):
        house(user)
        p = _place(i)
        if not p:
            raise HTTPException(status_code=404, detail="not found")
        import shutil
        shutil.rmtree(p)
        log(evt="cloud_inside_deleted", user=user)
        return {"ok": True}
    return r

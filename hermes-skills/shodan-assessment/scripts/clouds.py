"""clouds.py - which clouds does this company use, where do they stand, and which names still point to a service that is gone?

    WHO     three large clouds (AWS, Microsoft Azure, Google Cloud), ten AI clouds (NEO) and six others
    HOW     1. the alias of a public name ends in a provider's own domain   shop.acme.example -> acme.azurewebsites.net
            2. the address stands in the list which the provider itself publishes (AWS, Azure, Google, Oracle): with the region
            3. the address belongs to the provider's network number (IPtoASN, public domain licence PDDL 1.0)
    NEVER   no login, no request to the company's cloud, no guessing of storage names. Only names and addresses this run knows already

A DEAD NAME is an alias to a service that no longer exists. For some services anybody can order the same service name again and then speaks
with the company's name. Said only when two public resolvers agree, and never "was taken over": nobody tried it.
The lists are renewed once a day by the web app (renew). Without a list the region is missing and nothing is invented.
"""
import gzip
import io
import ipaddress
import json
import os
import re
import sys
import time

DAY_S = 86400
# key -> (name, kind, network numbers, its own domains). Network numbers read at RIPE and ARIN on 1 Jan 2027. AS8075 and AS15169 are left out on
# purpose: they carry Microsoft 365 and Google search too, and that is not "a server in the cloud".
WHO = {
    "aws": ("AWS", "large", (16509, 14618), ("amazonaws.com", "awsapprunner.com", "amplifyapp.com", "elasticbeanstalk.com", "cloudfront.net", "awsglobalaccelerator.com")),
    "azure": ("Microsoft Azure", "large", (), ("azurewebsites.net", "cloudapp.azure.com", "cloudapp.net", "azurefd.net", "azureedge.net", "trafficmanager.net", "azure-api.net", "azurecontainer.io",
              "azurecontainerapps.io", "azurestaticapps.net", "core.windows.net", "database.windows.net", "azurecr.io")),
    "gcp": ("Google Cloud", "large", (396982,), ("run.app", "appspot.com", "cloudfunctions.net", "storage.googleapis.com", "bc.googleusercontent.com", "web.app", "firebaseapp.com")),
    "coreweave": ("CoreWeave", "neo", (33425, 46992), ("coreweave.com", "coreweave.cloud", "coreweave.app", "cwobject.com")),
    "nebius": ("Nebius", "neo", (200632, 203326, 210560, 211318, 213291, 214415), ("nebius.cloud", "nebius.com")),
    "lambda": ("Lambda", "neo", (398090, 401713), ("lambda.ai", "lambdalabs.com")),
    "crusoe": ("Crusoe", "neo", (26356, 399507, 401405), ("crusoe.ai", "crusoecloud.com")),
    "together": ("Together AI", "neo", (), ("together.ai", "together.xyz")),
    "firmus": ("Firmus", "neo", (149446,), ("firmus.co",)),
    "gmi": ("GMI Cloud", "neo", (131632, 131675, 131676), ("gmicloud.ai",)),
    "tensorwave": ("TensorWave", "neo", (401319,), ("tensorwave.com",)),
    "runpod": ("RunPod", "neo", (402980,), ("runpod.net", "runpod.io", "runpod.ai")),
    "nscale": ("Nscale", "neo", (214659, 215682), ("nscale.com",)),
    "oracle": ("Oracle Cloud", "other", (31898,), ("oraclecloud.com", "oraclecloudapps.com")),
    "vultr": ("Vultr", "other", (20473,), ("vultr.com", "vultrusercontent.com", "vultrobjects.com")),
    "digitalocean": ("DigitalOcean", "other", (14061,), ("ondigitalocean.app", "digitaloceanspaces.com")),
    "ibm": ("IBM Cloud", "other", (36351,), ("appdomain.cloud",)),
    "alibaba": ("Alibaba Cloud", "other", (45102,), ("aliyuncs.com", "alicloudapi.com")),
    "akamai": ("Akamai Cloud (Linode)", "other", (63949, 48337), ("linode.com", "linodeusercontent.com", "linodeobjects.com")),
}
NEO = [k for k, v in WHO.items() if v[1] == "neo"]
# The first line that fits wins. True = the name of a deleted service can be ordered by others (Microsoft's own table, and Elastic Beanstalk).
SERVICE = [(re.compile(rx), s, free) for rx, s, free in (
    (r"\.elasticbeanstalk\.com$", "Web app", True), (r"\.cloudfront\.net$", "Content network", False), (r"\.awsglobalaccelerator\.com$", "Traffic control", False),
    (r"\.elb\.[a-z0-9-]+\.amazonaws\.com$|\.elb\.amazonaws\.com$", "Load balancer", False), (r"(^|\.)s3[.-][a-z0-9.-]*amazonaws\.com$|\.s3\.amazonaws\.com$", "File storage", False),
    (r"\.execute-api\.", "Programming interface", False), (r"\.rds\.", "Database", False), (r"\.(awsapprunner|amplifyapp)\.com$", "Web app", False), (r"\.compute(-1)?\.amazonaws\.com$", "Server", False),
    (r"\.azurewebsites\.net$", "Web app", True), (r"\.(cloudapp\.azure\.com|cloudapp\.net)$", "Server", True), (r"\.(azurefd|azureedge)\.net$", "Content network", True),
    (r"\.trafficmanager\.net$", "Traffic control", True), (r"\.azure-api\.net$", "Programming interface", True), (r"\.azurecontainer\.io$", "Container", True), (r"\.(azurecontainerapps\.io|azurecr\.io)$", "Container", False),
    (r"\.blob\.core\.windows\.net$", "File storage", True), (r"\.(web|file|dfs)\.core\.windows\.net$", "File storage", False), (r"\.azurestaticapps\.net$", "Web app", False), (r"\.database\.windows\.net$", "Database", False),
    (r"\.(run\.app|cloudfunctions\.net)$", "Container", False), (r"\.(appspot\.com|web\.app|firebaseapp\.com|ondigitalocean\.app)$", "Web app", False), (r"(^|\.)storage\.googleapis\.com$", "File storage", False),
    (r"\.bc\.googleusercontent\.com$", "Server", False), (r"\.(vultrobjects|digitaloceanspaces|linodeobjects|cwobject)\.com$|(^|\.)storage\.[a-z0-9-]+\.nebius\.cloud$", "File storage", False))]
NEW_STYLE = re.compile(r"-[a-z0-9]{16}\.[a-z]+-\d\d\.azurewebsites\.net$")          # Azure's new names carry a random part: nobody gets the same one again
AWS_KIND = {"CLOUDFRONT": "Content network", "S3": "File storage", "GLOBALACCELERATOR": "Traffic control", "API_GATEWAY": "Programming interface", "EC2": "Server"}
LAND = [(re.compile(rx), cc) for rx, cc in (
    # AWS, and what Oracle and IBM name alike
    (r"^eu-west-1$", "IE"), (r"^eu-west-2$", "GB"), (r"^eu-west-3$", "FR"), (r"^(eu-central-1|eusc-de-.*)$", "DE"), (r"^eu-central-2$", "CH"), (r"^eu-north-1$", "SE"), (r"^eu-south-1$", "IT"), (r"^eu-south-2$", "ES"),
    (r"^af-south-1$", "ZA"), (r"^me-south-1$", "BH"), (r"^me-central-1$", "AE"), (r"^il-central-1$", "IL"), (r"^ap-south-[12]$", "IN"), (r"^ap-southeast-1$", "SG"), (r"^ap-southeast-[24]$", "AU"), (r"^ap-southeast-3$", "ID"),
    (r"^ap-southeast-5$", "MY"), (r"^ap-southeast-6$", "NZ"), (r"^ap-southeast-7$", "TH"), (r"^ap-east-1$", "HK"), (r"^ap-east-2$", "TW"), (r"^ap-northeast-[13]$", "JP"), (r"^ap-northeast-2$", "KR"), (r"^sa-east-1$", "BR"),
    (r"^mx-central-1$", "MX"), (r"^ca-(central|west)-1$", "CA"), (r"^us-(gov-)?(east|west)-\d$", "US"), (r"^cn-", "CN"),
    # Google
    (r"^africa-south1$", "ZA"), (r"^asia-east1$", "TW"), (r"^asia-east2$", "HK"), (r"^asia-northeast[12]$", "JP"), (r"^asia-northeast3$", "KR"), (r"^asia-south[12]$", "IN"), (r"^asia-southeast1$", "SG"), (r"^asia-southeast2$", "ID"),
    (r"^australia-", "AU"), (r"^europe-central2$", "PL"), (r"^europe-north1$", "FI"), (r"^europe-north2$", "SE"), (r"^europe-southwest1$", "ES"), (r"^europe-west1$", "BE"), (r"^europe-west2$", "GB"), (r"^europe-west(3|10)$", "DE"),
    (r"^europe-west4$", "NL"), (r"^europe-west6$", "CH"), (r"^europe-west(8|12)$", "IT"), (r"^europe-west9$", "FR"), (r"^me-central1$", "QA"), (r"^me-central2$", "SA"), (r"^me-west1$", "IL"),
    (r"^northamerica-northeast[12]$", "CA"), (r"^northamerica-south1$", "MX"), (r"^southamerica-east1$", "BR"), (r"^southamerica-west1$", "CL"), (r"^us-(central|east|west|south)\d+$", "US"),
    # Azure
    (r"^westeurope$", "NL"), (r"^northeurope$", "IE"), (r"^uk(south|west|north)\d?$", "GB"), (r"^(centralfrance|southfrance|france(central|south))$", "FR"), (r"^germany", "DE"), (r"^switzerland", "CH"), (r"^norway", "NO"), (r"^sweden", "SE"),
    (r"^italy", "IT"), (r"^poland", "PL"), (r"^spain", "ES"), (r"^austria", "AT"), (r"^belgium", "BE"), (r"^denmark", "DK"), (r"^southafrica", "ZA"), (r"^uae", "AE"), (r"^qatar", "QA"), (r"^israel", "IL"),
    (r"^(central|south|west)india$|^jioindia", "IN"), (r"^japan", "JP"), (r"^korea", "KR"), (r"^southeastasia$", "SG"), (r"^eastasia$", "HK"), (r"^malaysia", "MY"), (r"^indonesia", "ID"), (r"^newzealand", "NZ"), (r"^brazil", "BR"), (r"^chile", "CL"),
    (r"^mexico", "MX"), (r"^canada", "CA"), (r"^(central|east|west|north|south|northcentral|southcentral|westcentral)us\d?(euap)?$", "US"),
    # Oracle names the town
    (r"-(frankfurt)-\d$", "DE"), (r"-(amsterdam)-\d$", "NL"), (r"-zurich-\d$", "CH"), (r"-(london|cardiff)-\d$", "GB"), (r"-(paris|marseille)-\d$", "FR"), (r"-(madrid)-\d$", "ES"), (r"-(milan|turin)-\d$", "IT"), (r"-stockholm-\d$", "SE"),
    (r"-johannesburg-\d$", "ZA"), (r"-casablanca-\d$", "MA"), (r"-(dubai|abudhabi)-\d$", "AE"), (r"-(jeddah|riyadh)-\d$", "SA"), (r"-jerusalem-\d$", "IL"), (r"-(mumbai|hyderabad)-\d$", "IN"), (r"-singapore-\d$", "SG"), (r"-(tokyo|osaka)-\d$", "JP"), (r"-(seoul|chuncheon)-\d$", "KR"),
    (r"-(sydney|melbourne)-\d$", "AU"), (r"-(saopaulo|vinhedo)-\d$", "BR"), (r"-(santiago|valparaiso)-\d$", "CL"), (r"-(bogota)-\d$", "CO"), (r"-(queretaro|monterrey)-\d$", "MX"), (r"-(toronto|montreal)-\d$", "CA"), (r"-(ashburn|phoenix|sanjose|chicago)-\d$", "US"))]
SOURCES = {"aws": "https://ip-ranges.amazonaws.com/ip-ranges.json", "gcp": "https://www.gstatic.com/ipranges/cloud.json", "azure": "https://www.microsoft.com/en-us/download/details.aspx?id=56519",
           "oracle": "https://docs.oracle.com/en-us/iaas/tools/public_ip_ranges.json", "networks": "https://iptoasn.com/data/ip2asn-v4-u32.tsv.gz"}
LEARN = "https://learn.microsoft.com/en-us/azure/security/fundamentals/subdomain-takeover"
MAX_NAMES, MAX_DEAD = 300, 60
_mem = {}


def land(region):
    """The country of a region, '' = this table does not know it. Never guessed."""
    return next((cc for rx, cc in LAND if rx.search(str(region or "").lower())), "")


# ---------------------------------------------------------------- the lists, each -> [[net, provider, region, service]]. PURE
def _aws(d):
    best = {}
    for p in json.loads(d).get("prefixes") or []:
        k, reg = p.get("ip_prefix"), str(p.get("region") or "")
        s = AWS_KIND.get(p.get("service"), "")
        if k and (k not in best or (s and not best[k][3])):
            best[k] = [k, "aws", "" if reg.upper() == "GLOBAL" else reg, s]
    return list(best.values())


def _gcp(d):
    return [[p["ipv4Prefix"], "gcp", "" if p.get("scope") == "global" else str(p.get("scope") or ""), ""] for p in json.loads(d).get("prefixes") or [] if p.get("ipv4Prefix")]


def _azure(d):
    out = []
    for v in json.loads(d).get("values") or []:
        m = re.match(r"^AzureCloud(?:\.(\w+))?$", str(v.get("name") or ""))
        if m:
            out += [[a, "azure", (m.group(1) or "").lower(), ""] for a in (v.get("properties") or {}).get("addressPrefixes") or [] if ":" not in a]
    return sorted(out, key=lambda r: bool(r[2]))             # the line with a region is written last and stays


def _oracle(d):
    return [[c["cidr"], "oracle", str(r.get("region") or ""), ""] for r in json.loads(d).get("regions") or [] for c in r.get("cidrs") or [] if c.get("cidr")]


def _networks(raw):
    own, out = {n: k for k, v in WHO.items() for n in v[2]}, []
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            f = ln.split("\t", 3)
            if len(f) > 2 and f[2].isdigit() and int(f[2]) in own:
                out += [[str(n), own[int(f[2])], "", ""] for n in ipaddress.summarize_address_range(ipaddress.ip_address(int(f[0])), ipaddress.ip_address(int(f[1])))]
    return out


READ = {"aws": _aws, "gcp": _gcp, "azure": _azure, "oracle": _oracle, "networks": _networks}
LEAST = {"aws": 1000, "gcp": 200, "azure": 1000, "oracle": 100, "networks": 200}


def _shelf():
    import leakwatch
    return os.path.join(leakwatch._dir(), "clouds.json")


def _get(url):
    import requests
    r = requests.get(url, headers={"User-Agent": "Herkos-Clouds/1.0 (+https://herkos.net)"}, timeout=120)
    if r.status_code != 200:
        raise RuntimeError("HTTP %d" % r.status_code)
    return r.content


def _raw():
    try:
        with open(_shelf(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) and isinstance(d.get("lists"), dict) else {"lists": {}}
    except (OSError, ValueError):
        return {"lists": {}}


def renew(get=None, now=None):
    """Once a day, in the web app. Each list for itself: one that is silent or suddenly half as long leaves yesterday's copy in place. -> the lists that are new"""
    now, p = now or time.time(), _shelf()
    if get is None:
        if os.environ.get("SHIP_GATES_OFFLINE") == "1":
            return []
        get = _get
    d, new, bad = _raw(), [], {}
    if now - float(d.get("asked") or 0) < DAY_S:
        return []
    for k, url in SOURCES.items():
        try:
            if k == "azure":                                 # the file has a new name each week, the page knows it
                m = re.search(r"https://download\.microsoft\.com/download/[\w/.-]+/ServiceTags_Public_\d+\.json", get(url).decode("utf-8", "replace"))
                url = m.group(0)
            raw = get(url)
            rows = READ[k](raw)
            old = len((d["lists"].get(k) or {}).get("rows") or [])
            if len(rows) < max(LEAST[k], old // 2):
                raise ValueError("only %d lines" % len(rows))
            if k == "networks":                              # the whole table too: netfacts.py answers from it who announces an address
                import netfacts
                with open(netfacts.shelf() + ".tmp", "wb") as fh:
                    fh.write(raw)
                os.replace(netfacts.shelf() + ".tmp", netfacts.shelf())
            d["lists"][k] = {"day": time.strftime("%Y-%m-%d", time.gmtime(now)), "rows": rows}
            new.append(k)
        except Exception as e:
            bad[k] = "%s: %s" % (type(e).__name__, str(e)[:80])
    d["asked"] = now if new else now - DAY_S + 4 * 3600      # everything silent: again in four hours, not in a day
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)
    print(json.dumps({"evt": "cloud_lists", "new": new, "silent": bad}), file=sys.stderr, flush=True)
    return new


def load():
    """{length of the net: {net: [provider, region, service]}} and the day of each list. Read once for each state of the file."""
    try:
        k = (_shelf(), os.path.getmtime(_shelf()))
    except OSError:
        return {}, {}
    if k not in _mem:
        nets, lists = {}, _raw()["lists"]
        for name in ("networks", "oracle", "gcp", "azure", "aws"):         # the provider's own list is written over the network number
            for net, who, region, service in (lists.get(name) or {}).get("rows") or []:
                n = ipaddress.ip_network(net, strict=False)
                nets.setdefault(n.prefixlen, {})[int(n.network_address)] = [who, region, service]
        _mem.clear()
        _mem[k] = nets, {n: v.get("day") or "" for n, v in lists.items()}
    return _mem[k]


def where(ip):
    """(provider, region, service) of an address, the smallest net first. ('', '', '') = in no list."""
    try:
        a = ipaddress.ip_address(str(ip))
    except ValueError:
        return "", "", ""
    if a.version != 4:
        return "", "", ""
    nets = load()[0]
    for bits in sorted(nets, reverse=True):
        hit = nets[bits].get(int(a) >> (32 - bits) << (32 - bits))
        if hit:
            return tuple(hit)
    return "", "", ""


def alias(chain):
    """(provider, region, service, others can order this name, the alias) of the first alias that is a provider's. Give it `direct(chain)`."""
    for c in chain or []:
        c = str(c).lower().rstrip(".")
        who = next((k for k, v in WHO.items() for s in v[3] if c.endswith("." + s)), "")
        if who:
            s = next(((n, free) for rx, n, free in SERVICE if rx.search(c)), ("", False))
            region = next((p for p in re.split(r"[.]", c) for p in [re.sub(r"^s3-(website-)?", "", p)] if land(p)), "")
            return who, region, s[0], s[1] and not NEW_STYLE.search(c), c
    return "", "", "", False, ""


def direct(name, chain, mine):
    """(aliases, supplier). The first name outside the company decides: shop.acme.example -> acme.helpdesk.example -> cloudfront.net is the
    helpdesk's cloud, not the company's. Then the aliases are empty and the supplier is named."""
    import psl
    for i, c in enumerate(chain or []):
        if not mine(c):
            return (chain[i:], "") if alias([c])[0] else ([], psl.registrable(c) or c)
    return [], ""


# ---------------------------------------------------------------- one company
def ask(name, https=None):
    """What two public resolvers say NOW, without any memory. 'none' only when both say so. -> (state, addresses, aliases)"""
    import names
    got = []
    for k in (0, 1):
        try:
            got.append(names.read(name, (https or names._https)(k, name)))
        except Exception:
            got.append(("unknown", [], []))
    found = [g for g in got if g[0] == "found"]
    if found:
        return found[0]
    return max(got, key=lambda g: len(g[2])) if all(g[0] == "none" for g in got) else ("unknown", [], [])


def guarded(name, get=None):
    """True = a TXT record asuid.<name> ties the name to one Azure customer. None = nobody could say."""
    try:
        if get is None:
            import requests
            d = requests.get("https://dns.google/resolve", params={"name": "asuid." + name, "type": "TXT"}, timeout=8).json()
        else:
            d = get("asuid." + name)
        return any(a.get("type") == 16 for a in d.get("Answer") or []) if d.get("Status") in (0, 3) else None
    except Exception:
        return None


def block(found, dead, hosts, mine, ask=ask, guarded=guarded):
    """PURE but for `ask` and `guarded`.  found {name: (addresses, aliases)}, dead {name: aliases}, hosts {address: [records]} of the company, mine(name) -> bool"""
    rows, watch, seen, through = {}, [], set(), {}

    def put(who, region, service, name="", ip=""):
        r = rows.setdefault(who, {"provider": who, "name": WHO[who][0], "kind": WHO[who][1], "names": [], "hosts": [], "regions": [], "services": [], "countries": []})
        for k, v in (("names", name), ("hosts", ip), ("regions", region), ("services", service), ("countries", land(region))):
            if v and v not in r[k]:
                r[k].append(v)

    for n in sorted(found):
        if not mine(n):
            continue
        ips, chain = found[n]
        chain, supplier = direct(n, chain, mine)
        if supplier:                                          # the address belongs to the supplier's cloud
            w = next((where(i)[0] for i in ips if where(i)[0]), "")
            if w:
                through.setdefault((supplier, w), []).append(n)
            seen.update(ips)
            continue
        who, region, service, _free, target = alias(chain)
        hit = False
        for ip in ips:
            w = where(ip)
            if not w[0] or (who and w[0] != who):
                continue
            hit = True
            seen.add(ip)
            put(w[0], region or w[1], service or w[2], n, ip)
        if who and not hit:
            put(who, region, service, n)
        if who or hit:
            watch.append({"name": n, "to": target, "provider": who or next(where(i)[0] for i in ips if where(i)[0])})
    own = {n: k for k, v in WHO.items() for n in v[2]}
    for ip, recs in (hosts or {}).items():
        if ip in seen:
            continue
        who, region, service = where(ip)
        if not who:
            num = re.sub(r"\D", "", str(next((m.get("asn") for m in recs or [] if m.get("asn")), "")))
            who = own.get(int(num), "") if num else ""
        if who:
            put(who, region, service, "", ip)
    gone = []
    for n in sorted(dead)[:MAX_DEAD]:
        who = alias(direct(n, dead[n], mine)[0])[0]
        if not who or not mine(n):
            continue
        st, _i, chain = ask(n)
        who2, _r2, service, free, target = alias(direct(n, chain, mine)[0])
        if st != "none" or not who2:                          # it lives, it moved, or nobody could say
            continue
        if free and target.endswith(".azurewebsites.net") and guarded(n):
            free = False
        gone.append({"name": n, "to": target, "provider": who2, "provider_name": WHO[who2][0], "service": service, "free": bool(free)})
        watch.append({"name": n, "to": target, "provider": who2, "dead": True})
    order = {"large": 0, "neo": 1, "other": 2}
    out = sorted(rows.values(), key=lambda r: (order[r["kind"]], -len(r["names"]) - len(r["hosts"]), r["name"]))
    days = load()[1]
    return {"rows": out, "gone": sorted(gone, key=lambda g: (not g["free"], g["name"])), "lists": days, "neo_checked": [WHO[k][0] for k in NEO],
            "through": [{"supplier": s, "provider": WHO[w][0], "names": ns} for (s, w), ns in sorted(through.items(), key=lambda x: (-len(x[1]), x[0]))], "watch": watch[:MAX_NAMES]}


def of_run(ident, hosts):
    """Everything from what this run has looked up already (names.py keeps the answers)."""
    import names
    import psl
    apex = {psl.registrable(str(d).lower()) for d in ident.get("domains") or [] if "." in str(d)} - {"", None}
    apex -= {psl.registrable(str(d).lower()) for d in ident.get("related_unscoped") or []}

    def mine(n):
        return psl.registrable(n) in apex
    known = dict(names._cache)
    found = {n: (v, (known.get(n) or ("", [], []))[2]) for n, v in (ident.get("resolved") or {}).items()}
    dead = {n: chain for n, (st, _ips, chain) in known.items() if st == "none" and chain and mine(n)}
    return block(found, dead, hosts, mine)


def finding(b):
    """[(severity, title end, evidence, observed names)] for the dead names. One line: other people can order the name, or only tidy up."""
    out = []
    for free, sev in ((True, "HIGH"), (False, "LOW")):
        g = [x for x in b["gone"] if x["free"] == free]
        if g:
            out.append((sev, g))
    return out


def after_audit(fj):
    """A server the audit took out of the findings leaves the cloud slide too. Names stay: they are in the company's own DNS."""
    c = fj.get("cloud")
    if not c:
        return
    left = {h for f in fj.get("findings") or [] for h in f.get("hosts") or []}
    for r in c["rows"]:
        r["hosts"] = [h for h in r["hosts"] if h in left or r["names"]]
    c["rows"] = [r for r in c["rows"] if r["names"] or r["hosts"]]


def changes(old, look, guarded=guarded):
    """Yesterday's list and `look(name)` -> (today's list, [what changed]). 'unknown' changes nothing. PURE but for look."""
    import psl
    new, out = [], []
    for w in old:
        st, ips, chain = look(w["name"])
        if st == "unknown":
            new.append(w)
            continue
        home = psl.registrable(w["name"])
        who, _r, _s, free, target = alias(direct(w["name"], chain, lambda c: psl.registrable(c) == home)[0])
        who = who or next((where(i)[0] for i in ips if where(i)[0]), "")
        if st == "none":
            if not chain:                                     # the record itself was removed: tidy, nothing to follow any more
                continue
            if not w.get("dead"):
                free = free and not (target.endswith(".azurewebsites.net") and guarded(w["name"]))
                out.append({"what": "gone", "name": w["name"], "to": target or w["to"], "provider": w["provider"], "free": bool(free)})
            new.append(dict(w, to=target or w["to"], dead=True))
            continue
        if who and who != w["provider"]:
            out.append({"what": "moved", "name": w["name"], "from": w["provider"], "to": target or (ips or [""])[0], "provider": who})
        new.append({"name": w["name"], "to": target, "provider": who or w["provider"]})
    return new, out

"""claims.py - what a model wrote is compared with the evidence, by code, before a slide is drawn.

Every rule here stopped a false sentence that once reached a deck: a cloud named in the title that no
address belonged to, malware named without a source, "code execution" for a flaw that only leaks
memory. The sentence is removed. The finding, its evidence and its severity are never touched.
"""
import re

import kev

CLOUDS = {"aws": ("aws", "amazon"), "azure": ("azure", "microsoft"), "google cloud": ("google", "gcp"),
          "oracle cloud": ("oracle",), "alibaba": ("alibaba", "aliyun"), "cloudflare": ("cloudflare",),
          "akamai": ("akamai",), "hetzner": ("hetzner",), "digitalocean": ("digitalocean",)}
# A named exploit is a claim about one product. It stands only beside that product or that CVE.
EXPLOITS = {"proxyshell": ("exchange", "cve-2021-34473"), "proxylogon": ("exchange", "cve-2021-26855"),
            "eternalblue": ("smb", ":445", "ms17"), "bluekeep": ("rdp", ":3389", "remote desktop"),
            "log4shell": ("log4", "cve-2021-44228"), "heartbleed": ("cve-2014-0160",),
            "citrix bleed": ("citrix", "netscaler"), "citrixbleed": ("citrix", "netscaler"),
            "zerologon": ("cve-2020-1472",), "shellshock": ("cve-2014-6271",)}
ACTORS = re.compile(r"\b(qakbot|qbot|emotet|trickbot|icedid|lockbit|blackcat|alphv|cl0p|conti|ryuk|revil|akira|"
                    r"black basta|scattered spider|lazarus|fin7|fin12|apt ?\d+|volt typhoon|salt typhoon|sandworm|"
                    r"cozy bear|fancy bear|ransomhub|medusa)\b", re.I)
_RCE = re.compile(r"(remote |arbitrary )?code execution|\bRCE\b|execute (arbitrary )?code|codeausf[üu]hrung|"
                  r"execu[çc][ãa]o (remota )?de c[óo]digo|выполнени\w* (произвольного )?кода", re.I)
_LEAK = re.compile(r"disclos|information leak|memory (over)?read|out-of-bounds read", re.I)
_CVE = re.compile(r"CVE-\d{4}-\d{4,7}", re.I)
_SPLIT = re.compile(r"(?<=[.!?;])\s+")


def _bad(s, ev, cves):
    """Why this sentence may not stand, or ''."""
    low = s.lower()
    for word, seen in CLOUDS.items():
        if re.search(r"\b" + re.escape(word) + r"\b", low) and not any(x in ev for x in seen):
            return "names %s, no evidence does" % word
    for word, seen in EXPLOITS.items():
        if word in low and not any(x in ev for x in seen):
            return "names %s, the product is not in the evidence" % word
    m = ACTORS.search(s)
    if m and m.group(0).lower() not in ev:
        return "names %s without a source" % m.group(0)
    for c in _CVE.findall(s):
        if c.lower() not in ev:
            return "%s is not in the evidence" % c.upper()
    if cves and _RCE.search(s):
        rows = [kev.row(c) for c in cves]
        said = [str(r.get("vulnerabilityName")) + " " + str(r.get("shortDescription")) for r in rows if r]
        if said and len(said) == len(cves) and not any(_RCE.search(t) for t in said) and any(_LEAK.search(t) for t in said):
            return "says code execution, the record says information leak"
    return ""


def _text(v, ev, cves, out):
    v = re.sub(r"\*\*|__(?=\S)|(?<=\S)__", "", str(v))
    keep = []
    for s in _SPLIT.split(v):
        why = _bad(s, ev, cves)
        if why:
            out.append({"why": why, "text": s[:140]})
        else:
            keep.append(s)
    return " ".join(keep).strip()


def check(fj):
    """Cleans fj in place. -> [{id, why, text}]. Only findings a model has touched are read."""
    gone = []
    inv = " ".join(str(r.get("holder")) for r in ((fj.get("summary") or {}).get("inventory") or [])).lower()
    for f in fj.get("findings") or []:
        if not f.get("_enriched"):
            continue
        ev = (" ".join(map(str, (f.get("evidence_all") or []) + (f.get("evidence") or []))) + " "
              + str(f.get("engine_title") or "") + " " + " ".join(map(str, f.get("holders") or []))).lower()
        cves = sorted({c.upper() for c in _CVE.findall(ev)})
        out = []
        if f.get("engine_title") and f.get("title") != f["engine_title"]:
            t = _text(f["title"], ev, cves, out)
            f["title"] = t if t and t == re.sub(r"\*\*", "", str(f["title"])) else f["engine_title"]
        for k in ("what", "why"):
            v = f.get(k)
            if isinstance(v, list):
                f[k] = [x for x in (_text(x, ev, cves, out) for x in v) if x] or v[:0]
            elif isinstance(v, str):
                f[k] = _text(v, ev, cves, out)
        for k in ("realComparable", "lossScenario"):
            if isinstance(f.get(k), str):
                f[k] = re.sub(r"\*\*", "", f[k])
        rem = f.get("rem")
        if isinstance(rem, list):
            for r in rem:
                if isinstance(r, dict):
                    for k in ("title", "body"):
                        if isinstance(r.get(k), str):
                            r[k] = re.sub(r"\*\*", "", r[k])
        # Never leave a finding without a reason: the engine's own words come back.
        for k in ("what", "why"):
            if not f.get(k) and f.get("engine_" + k):
                f[k] = list(f["engine_" + k]) if isinstance(f["engine_" + k], list) else f["engine_" + k]
        gone += [dict(x, id=f.get("id")) for x in out]
    t = fj.get("target") or {}
    if isinstance(t.get("exec_summary"), str):
        ev = (inv + " " + " ".join(" ".join(map(str, (f.get("evidence_all") or f.get("evidence") or [])))
                                   + " " + str(f.get("engine_title") or f.get("title")) for f in fj.get("findings") or [])).lower()
        out = []
        s = _text(t["exec_summary"], ev, [], out)
        t["exec_summary"] = s
        gone += [dict(x, id="summary") for x in out]
    if gone:
        t["claims_removed"] = gone[:40]
    return gone

"""attacked.py - is somebody attacking this company right now? What can be known from outside, and what only its own logs can tell.

THE LIMIT, SAID FIRST. Shodan and every other outside source see what a server SHOWS, never who KNOCKS. Nobody can read from outside that
a scanner or ARTEX runs against a company. What is left from outside are the traces: a server that attacks others itself, a page that
went away, a console of an attack program on the company's own address, new false names. So four ways, in every report:

    1 outside   the traces, looked up by this module for each run. "Nothing found" is never "not attacked"
    2 log       the company's own web or firewall log, read by attackcheck.py. The only way that shows the attack itself
    3 sensors   Shadowserver's free daily report. Only the owner of a network gets it, and since November 2026 it names 15 AI attack programs
    4 bait      false keys and a false page. Nobody has a reason to touch them, so the first touch is the alarm

The list of attacking machines is loaded WHOLE and compared here: no source learns who our customer is.
"""
import json
import os
import re
import sys
import time

ATTACKERS = "https://lists.blocklist.de/lists/all.txt"
PANELS = re.compile(r"\b(ARTEX|AntiFox|BugTraceAI|CyberStrikeAI|Decepticon|LuaN1ao|PentAGI|PentestCode|PentestGPT|RedAmon|ScopeWeaver|T3MP3ST|Xalgorix)\b", re.I)
SHADOW = "https://www.shadowserver.org/what-we-do/network-reporting/get-reports/"


def _file():
    import leakwatch
    return os.path.join(leakwatch._dir(), "attackers.txt")


def renew(get=None, now=None):
    """The whole list, at most once in 12 hours. -> True when a list of today is there."""
    p, now = _file(), now or time.time()
    try:
        if now - os.path.getmtime(p) < 43200:
            return True
    except OSError:
        pass
    try:
        if get is None:
            if os.environ.get("SHIP_GATES_OFFLINE") == "1":
                return False
            import requests
            r = requests.get(ATTACKERS, headers={"User-Agent": "Herkos-LeakWatch/1.0 (+https://herkos.net)"}, timeout=25)
            text = r.text if r.status_code == 200 else ""
        else:
            text = get(ATTACKERS)
        if text.count("\n") < 1000:                 # an error page is not a list
            return False
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(p + ".tmp", p)
        return True
    except Exception as e:
        print(json.dumps({"evt": "attacker_list", "err": type(e).__name__}), file=sys.stderr)
        return False


def on_list(ips, get=None, now=None):
    """-> (addresses of the company on the list, date of the list or "" = not checked)."""
    renew(get, now)
    try:
        p = _file()
        if (now or time.time()) - os.path.getmtime(p) > 3 * 86400:
            return [], ""
        with open(p, encoding="utf-8") as fh:
            bad = {ln.strip() for ln in fh}
        return sorted(set(ips) & bad), time.strftime("%Y-%m-%d", time.gmtime(os.path.getmtime(p)))
    except OSError:
        return [], ""


def panels(hosts):
    """Consoles of attack programs on the company's own addresses: {ip: [records]} -> ["ip:port name"]. Its own testers, or somebody who moved in."""
    out = []
    for ip, ms in (hosts or {}).items():
        for m in ms or []:
            h = m.get("http") if isinstance(m.get("http"), dict) else {}
            x = PANELS.search("%s %s" % (h.get("title") or "", m.get("product") or ""))
            if x:
                out.append("%s:%s %s" % (ip, m.get("port"), x.group(1)))
    return sorted(set(out))


def signs(fj, get=None, now=None):
    """The outside traces of one run. state: "look" = somebody should look today, "clear" = looked, nothing found, "open" = not looked."""
    look, leaks = fj.get("outlook") or {}, fj.get("leaks") or {}
    ips = {str(o.get("address")) for f in fj.get("findings") or [] for o in f.get("observed") or [] if re.match(r"^\d+\.\d+\.\d+\.\d+$", str(o.get("address") or ""))}
    bad, day = on_list(ips, get, now)
    row = lambda k, hit, checked, src: {"key": k, "state": "look" if hit else "clear" if checked else "open", "found": [str(x) for x in hit][:5], "source": src}      # noqa: E731
    hist = look.get("history") or {}
    gone = ["%s  %s" % (r.get("host"), r.get("day")) for r in hist.get("rows") or [] if r.get("kind") in ("maintenance", "silent")]
    fresh = [r.get("name") for r in (look.get("lookalikes") or {}).get("rows") or [] if r.get("mail") and not r.get("parked")] + [h.get("title") for h in leaks.get("hits") or [] if h.get("kind") == "fake"]
    claims = ["%s  %s" % (h.get("title"), h.get("day")) for h in leaks.get("hits") or [] if h.get("kind") == "claim"]
    return {"rows": [row("attacks", bad, bool(day), "blocklist.de"), row("panel", look.get("panels") or [], "panels" in look, "Shodan"), row("gone", gone, bool(hist.get("checked")), "Shodan"),
                     row("names", fresh, "asked" in (look.get("lookalikes") or {}), "DNS"), row("claims", claims, any(s.get("asof") for s in leaks.get("sources") or []), "RansomLook")],
            "day": day, "servers": len(ips), "shadowserver": SHADOW}

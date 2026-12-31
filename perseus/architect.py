"""perseus.architect -- the security audit after every release and once a day.

31 Dec 2026: two holes had been open for months. The log held the answer the whole time (an address nobody can have, strangers
reading the route list) and nobody asked it. This pass asks.

    1. CODE looks       signs(): fixed questions to the log of the last days, to the live doors (authz_audit, sent in by ship.py)
                        and to the list of flaws in use (CISA). It also remembers: what was never seen before is a sign too
    2. FOUR MODELS think what could explain the signs, how to test it, what to change. Each idea must name its sign
    3. JEV judges       does the evidence carry the idea? a vote, never a decision
    4. CODE decides     an idea without a real sign is dropped. "agreed" needs two vendors; Jev can take it down, never lift it up
    5. A PERSON acts    by mail and Telegram. This file changes nothing: no rule, no block, no server

Blind is not clean: a project without log lines is named, and a quiet result says what was looked at.
"""
import collections
import ipaddress
import json
import os
import re
import sys
import time

STATE = os.environ.get("PERSEUS_ARCHITECT", "/var/log/colt/perseus_architect.json")
KEEP, KNOWN_MOST, SHOW, EVIDENCE_CHARS = 60, 4000, 6, 6000
SERIOUS = ("CRITICAL", "HIGH")
# What our own estate is made of. A flaw in use counts only when it names one of these.
STACK = ("caddy", "grafana", "loki", "prometheus", "alloy", "postgres", "redis", "docker", "containerd", "runc", "openssl", "openssh", "linux", "ubuntu", "node.js", "nodejs",
         "fastapi", "starlette", "uvicorn", "python", "react", "vite", "tailscale", "joplin", "kaneo", "garage", "chromium", "chrome", "playwright", "trivy", "github", "langgraph")
API_LIST = re.compile(r"^/(openapi\.json|docs|redoc|swagger(-ui)?(\.json|/.*)?)$", re.I)
SECRET = re.compile(r"/\.(env|git|aws|ssh|npmrc|netrc)|id_rsa|\.(sql|bak|pem|key)$|docker-compose", re.I)
# How an AI attack agent works (ARTEX and its relatives): the question for a page that cannot exist, a token without signature,
# our own source map, the runtime settings. No visitor and no search engine asks for these.
AGENT = re.compile(r"zzz[-_]?nonexist|not-?exist-?[a-z0-9]{3,}|eyJhbGciOiJub25l|\.js\.map$|^/env\.js$|/assets/config\.json$", re.I)
AGENT_NAME = re.compile(r"artex|scopeweaver|antifox|cyberstrike|pentagi|hexstrike|xalgorix|redamon|\bstrix\b|\bcairn\b", re.I)


def _sev(rank):
    return ("CRITICAL", "HIGH", "MEDIUM", "LOW").index(rank)


def nobody(ip):
    """Why this can not be the address of a visitor, or ''. Loopback and Docker's own range are our health checks."""
    try:
        a = ipaddress.ip_address(str(ip).strip())
    except ValueError:
        return "" if str(ip or "-").strip() in ("", "-") or str(ip).startswith("h:") else "no address at all"
    if a.is_loopback or a in ipaddress.ip_network("172.16.0.0/12") if a.version == 4 else a.is_loopback:
        return ""
    return "" if a.is_global else "an address that does not exist on the internet"


def shape(path):
    """/api/assess/9f3c.../deck -> /api/assess/*/deck, so that one more customer is not 'new'."""
    out = []
    for s in str(path).split("?")[0].split("/"):
        out.append("*" if len(s) > 24 or re.search(r"\d", s) and len(s) > 5 or re.fullmatch(r"\d+", s) else s)
    return "/".join(out)[:120]


def _sign(rows, kind, sev, text, evidence, project="", **k):
    rows.append(dict({"id": "S%d" % (len(rows) + 1), "kind": kind, "sev": sev, "project": project, "text": text, "evidence": [str(e)[:200] for e in evidence][:SHOW]}, **k))


def _who(e):
    return str(e.get("project") or e.get("service") or "?")


def signs(events, known, doors=None, flaws=None, blind=(), now=None):
    """The questions. PURE. `known`: what earlier passes saw; {} on the first pass, which learns and does not cry 'new'."""
    now, rows = now or time.time(), []
    by = collections.defaultdict(list)
    for e in events:
        by[_who(e)].append(e)
    for d in doors or []:
        _sign(rows, "open_door", "HIGH", "A page that must refuse strangers answers them", ["%s%s -> %s" % (d.get("host"), d.get("path"), d.get("status"))], str(d.get("host") or ""))
    for p, ev in sorted(by.items()):
        fake = [(e, nobody(e.get("ip"))) for e in ev]
        fake = [(e, w) for e, w in fake if w]
        if fake:
            _sign(rows, "false_address", "HIGH", "Requests with an address no visitor can have. Somebody chooses his own address", ["%s %s %s (%s)" % (e.get("ip"), e.get("path"), e.get("status"), w) for e, w in fake], p, n=len(fake))
        claim = [e for e in ev if e.get("claim")]
        if claim:
            _sign(rows, "claimed_address", "MEDIUM", "Somebody sent the header with which a visitor could choose his address. It is ignored now, the attempt is the sign", ["%s says it is %s: %s" % (e.get("ip"), e["claim"], e.get("path")) for e in claim], p, n=len(claim))
        got = [e for e in ev if e.get("status") == 200 and SECRET.search(str(e.get("path") or ""))]
        if got:
            _sign(rows, "secret_file", "HIGH", "A file name that holds secrets was answered with 200. It may be the empty start page: look at it", ["%s from %s" % (e.get("path"), e.get("ip")) for e in got], p, n=len(got))
        api = [e for e in ev if e.get("status") == 200 and API_LIST.match(str(e.get("path") or ""))]
        if api:
            _sign(rows, "api_list_read", "MEDIUM", "Somebody asked for the list of our routes and got an answer", ["%s from %s" % (e.get("path"), e.get("ip")) for e in api], p, n=len(api))
        ag = [e for e in ev if AGENT.search(str(e.get("path") or "")) or AGENT_NAME.search(str(e.get("ua") or ""))]
        if ag:
            _sign(rows, "ai_agent", "HIGH" if len({e.get("path") for e in ag}) > 2 else "MEDIUM", "Questions that only an AI attack agent asks", ["%s %s from %s" % (e.get("path"), e.get("status"), e.get("ip")) for e in ag], p, n=len(ag))
        minute, crew = collections.defaultdict(set), collections.defaultdict(lambda: collections.defaultdict(set))
        for e in ev:
            if int(e.get("status") or 0) >= 400:
                m = int((e.get("_ts") or now) // 60)
                minute[(e.get("ip"), m)].add(e.get("path"))
                crew[(str(e.get("ua") or "")[:160], m // 10)][e.get("ip")].add(e.get("path"))
        fast = sorted(((len(v), k[0]) for k, v in minute.items() if len(v) >= 50), reverse=True)
        if fast:
            _sign(rows, "machine_speed", "HIGH", "Fifty or more different missing pages in one minute from one address", ["%s: %d pages" % (ip, n) for n, ip in fast], p, n=len(fast))
        # ONE ACTOR, MANY ADDRESSES: the same program name, within ten minutes, a new address for almost every question.
        gang = [(len(ips), ua, len({q for s in ips.values() for q in s})) for (ua, _w), ips in crew.items() if len(ips) >= 12 and sum(len(s) for s in ips.values()) <= 2 * len(ips)]
        gang = [g for g in gang if g[2] >= 8]
        if gang:
            _sign(rows, "changing_address", "HIGH", "One program with a new address for almost every question. A block by address does not stop it", ["%d addresses, %d pages: %s" % (n, q, ua[:80]) for n, ua, q in sorted(gang, reverse=True)], p, n=len(gang))
        bad = [e for e in ev if int(e.get("status") or 0) >= 500]
        if len(bad) >= 10 and len(bad) > .02 * len(ev):
            _sign(rows, "errors", "MEDIUM", "Many internal errors. An attack or a fault of ours", ["%s %s x%d" % (k[0], k[1], n) for k, n in collections.Counter((shape(e.get("path")), e.get("status")) for e in bad).most_common(SHOW)], p, n=len(bad))
        old = set((known.get("open") or {}).get(p) or [])
        new = sorted({shape(e.get("path")) for e in ev if e.get("status") == 200 and not e.get("user")} - old)
        if old and new:
            _sign(rows, "new_open_page", "LOW", "Pages that answered strangers for the first time. After a release this is often right", new, p, n=len(new))
    for f in flaws or []:
        _sign(rows, "flaw_in_use", "MEDIUM", "A flaw that is used in attacks names a product we run. Check version and exposure", ["%s %s (since %s)" % (f.get("cve"), f.get("name"), f.get("since"))], "estate")
    for p in blind or ():
        _sign(rows, "blind", "MEDIUM", "No log line from this project. It was not checked, it is not clean", [p], str(p))
    return sorted(rows, key=lambda r: _sev(r["sev"]))


def flaws(known, load=None):
    """New entries of CISA's list of used flaws that name a part of our stack. [] when the list is not there."""
    try:
        if load is None:
            for p in ("/opt/shodan-skill/scripts", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hermes-skills", "shodan-assessment", "scripts")):
                if os.path.isdir(p) and p not in sys.path:
                    sys.path.append(p)
            import kev
            load = kev.load
        seen, out = set(known.get("flaws") or []), []
        for cve, r in (load().get("cves") or {}).items():
            words = " %s %s " % (r.get("vendorProject") or "", r.get("product") or "")
            if cve not in seen and any(re.search(r"(?i)(?<![a-z])%s(?![a-z])" % re.escape(s), words) for s in STACK):
                out.append({"cve": cve, "name": words.strip()[:70], "since": str(r.get("dateAdded") or "")[:10]})
        return sorted(out, key=lambda r: r["since"], reverse=True)
    except Exception as e:
        print("[architect] list of used flaws not read: %s" % type(e).__name__, file=sys.stderr)
        return []


ASK = """
You are the security architect of a small company. Code has read our logs and found the signs below. Think like the attacker and like the
person on duty. Look for what the signs mean TOGETHER, and for the question nobody has asked yet.

Rules: use only the signs. Every idea names the id of at least one sign. Write short, plain English. If a harmless reason fits better, say so.

Answer with JSON only:
{"ideas":[{"signs":["S1"],"what":"what happens, one sentence","harmless":"the best harmless reason","test":"the one check that decides it","fix":"what to change","sev":"CRITICAL|HIGH|MEDIUM|LOW"}],
 "unasked":"one question about our security that these signs raise and that nobody checks"}
At most 4 ideas.

SIGNS
%s
"""


def think(rows, call=None, models=None, fence=None):
    """Four vendors, one after the other. -> [{model, ok, ideas, unasked}]"""
    if call is None:
        import incident as INC
        E, G = INC._enrich(), INC._guard()
        if E is None or G is None:
            return [{"model": "-", "ok": False, "error": "the model chain or the text guard is not there, so nobody is asked"}]
        models = models or INC.panel_models()
        os.environ["LLM_CALLER"] = "perseus-architect"

        def fence(lines):
            return G.fence(lines, cap=700, max_lines=40)

        def call(m, prompt):
            raw, _u = E._call(prompt, model=m, max_tokens=1200, timeout=90)
            if G.answer_is_suspicious(raw):
                raise ValueError("the answer held something like a secret")
            return E._json(raw)
        head = G.GUARD_PREAMBLE
    else:
        head = ""
    lines = ["%s [%s] %s %s: %s | %s" % (r["id"], r["sev"], r["project"], r["kind"], r["text"], " ; ".join(r["evidence"])) for r in rows if r["kind"] != "blind"]
    if not lines:
        return []
    prompt, out = head + ASK % str((fence or "\n".join)(lines))[:EVIDENCE_CHARS], []
    for m in models or []:
        try:
            j = call(m, prompt)
            if not isinstance(j, dict):
                raise ValueError("no object")
            out.append({"model": m, "ok": True, "ideas": [i for i in j.get("ideas") or [] if isinstance(i, dict)][:4], "unasked": str(j.get("unasked") or "")[:300]})
        except Exception as e:
            out.append({"model": m, "ok": False, "error": ("%s: %s" % (type(e).__name__, e))[:160]})
    return out


def decide(rows, answers, judge=None):
    """Ideas about the same signs are one idea. CODE: no real sign, no idea. Jev: below 0.2 it is 'doubted'."""
    real, groups = {r["id"]: r for r in rows}, {}
    for a in answers:
        for i in a.get("ideas") or [] if a.get("ok") else []:
            ids = sorted({str(s) for s in (i.get("signs") if isinstance(i.get("signs"), list) else []) if str(s) in real})
            if not ids or not str(i.get("what") or "").strip():
                continue
            top = min(ids, key=lambda s: _sev(real[s]["sev"]))
            g = groups.setdefault(top, {"signs": set(), "by": [], "ideas": []})
            g["signs"] |= set(ids)
            if a["model"] not in g["by"]:
                g["by"].append(a["model"])
            g["ideas"].append({k: str(i.get(k) or "")[:300] for k in ("what", "harmless", "test", "fix")})
    out = []
    for top, g in groups.items():
        # The words of the first vendor that gave a test. The severity is the one of the SIGN, never the one a model wished for.
        best = next((i for i in g["ideas"] if i["test"] and i["fix"]), g["ideas"][0])
        out.append(dict(best, signs=sorted(g["signs"]), by=g["by"], sev=real[top]["sev"], state="agreed" if len(g["by"]) >= 2 else "one voice"))
    if judge and out:
        said = judge([{"id": r["id"], "text": r["text"], "evidence": r["evidence"]} for r in rows if r["kind"] != "blind"][:20],
                     {"i%d" % n: "The signs %s support this explanation: %s" % (", ".join(o["signs"]), o["what"]) for n, o in enumerate(out)}) or {}
        for n, o in enumerate(out):
            o["jev"] = said.get("i%d" % n)
            if o["jev"] is not None and o["jev"] < .2:
                o["state"] = "doubted"
    return sorted(out, key=lambda o: (("agreed", "one voice", "doubted").index(o["state"]), _sev(o["sev"])))


def _load():
    try:
        with open(STATE, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    tmp = STATE + ".%d.tmp" % os.getpid()
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(tmp, STATE)
        return True
    except OSError as e:
        print("[architect] memory not written: %s" % type(e).__name__, file=sys.stderr)
        return False


def fresh(rows, last):
    """What changed since the last pass. The same sign from the same project does not ring twice in a week."""
    return [r for r in rows if "%s|%s|%s" % (r["kind"], r["project"], r["evidence"][0] if r["kind"] in ("open_door", "flaw_in_use") else "") not in last]


def _keys(rows):
    return ["%s|%s|%s" % (r["kind"], r["project"], r["evidence"][0] if r["kind"] in ("open_door", "flaw_in_use") else "") for r in rows]


def run(why, collect, doors=None, ask=True, dry_run=False, think_=think, judge=None, now=None, load=None):
    now, st = now or time.time(), _load()
    known = st.get("known") or {}
    events, blind, err = collect(2)
    first = not known
    fl = flaws(known, load)
    rows = signs(events, known, doors, [] if first else fl[:8], blind, now)
    rung = {k: t for k, t in (st.get("rung") or {}).items() if now - t < 7 * 86400}
    new = fresh(rows, rung)
    # The panel is asked when there is something new or serious. A quiet day costs nothing.
    answers = think_(rows) if ask and [r for r in new if r["kind"] != "blind"] else []
    if judge is None and answers:
        try:
            import jev
            judge = lambda state, q: jev.yes(state, q, caller="perseus-architect")      # noqa: E731
        except ImportError:
            judge = None
    rep = {"why": why, "ts": int(now), "first": first, "events": len(events), "blind": list(blind or []), "error": err or "", "signs": rows, "new": [r["id"] for r in new],
           "ideas": decide(rows, answers, judge), "models": {a["model"]: "ok" if a.get("ok") else a.get("error") for a in answers},
           "unasked": [a["unasked"] for a in answers if a.get("ok") and a.get("unasked")][:4], "doors_checked": doors is not None}
    if not dry_run:
        op = known.get("open") or {}
        for p in {_who(e) for e in events}:
            op[p] = sorted(set(op.get(p) or []) | {shape(e.get("path")) for e in events if _who(e) == p and e.get("status") == 200 and not e.get("user")})[-KNOWN_MOST:]
        # A flaw counts as seen only when it was shown, or on the first pass, which learns the past.
        shown = [f["cve"] for f in (fl if first else fl[:8])]
        rung.update({k: now for k in _keys(new)})
        _save({"known": {"open": op, "flaws": sorted(set(known.get("flaws") or []) | set(shown))}, "rung": rung, "runs": ((st.get("runs") or []) + [rep])[-KEEP:]})
    return rep


def loud(rep):
    """Is this worth a message? A new serious sign, or an open door every time until it is shut."""
    return any(r["sev"] in SERIOUS and (r["id"] in rep["new"] or r["kind"] == "open_door") for r in rep["signs"])


def render(rep):
    L = ["SECURITY AUDIT after %s" % rep["why"], "%d requests of two days read. %s" % (rep["events"], "Live doors checked." if rep["doors_checked"] else "Live doors NOT checked in this pass.")]
    if rep["error"]:
        L.append("The log could not be read completely: %s" % rep["error"][:160])
    if rep["first"]:
        L.append("First pass: it learned what is normal. From the next one on it also reports what is new.")
    n = collections.Counter(r["sev"] for r in rep["signs"])
    L += ["", "SIGNS: " + (", ".join("%d %s" % (n[s], s) for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW") if n[s]) or "none")]
    for r in rep["signs"]:
        L += ["%s %s %s%s: %s%s" % (r["id"], r["sev"], r["project"], " NEW" if r["id"] in rep["new"] else "", r["text"], " (%d)" % r["n"] if r.get("n") else "")] + ["     " + e for e in r["evidence"][:3]]
    if rep["ideas"]:
        L += ["", "WHAT IT COULD MEAN (four models propose, Jev judges, nothing was changed)"]
        for o in rep["ideas"]:
            j = "" if o.get("jev") is None else ", Jev %d %%" % round(100 * o["jev"])
            L += ["%s [%s, %d of %d%s] %s" % (o["sev"], o["state"], len(o["by"]), max(len(rep["models"]), 1), j, o["what"]), "     harmless reason: %s" % o["harmless"], "     test: %s" % o["test"], "     change: %s" % o["fix"], "     signs: %s" % ", ".join(o["signs"])]
    if rep["unasked"]:
        L += ["", "NOBODY CHECKS THIS YET"] + ["- " + u for u in rep["unasked"]]
    down = ["%s (%s)" % (m, w) for m, w in rep["models"].items() if w != "ok"]
    if down:
        L += ["", "No answer from: " + "; ".join(down)[:400]]
    return "\n".join(L)


def counts(rep):
    """For a public log: numbers only."""
    n = collections.Counter(r["sev"] for r in rep["signs"])
    return {"evt": "architect_audit", "why": rep["why"], "events": rep["events"], "blind": len(rep["blind"]), "doors_checked": rep["doors_checked"], "open_doors": sum(r["kind"] == "open_door" for r in rep["signs"]),
            "signs": {s: n[s] for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW")}, "new": len(rep["new"]), "ideas": len(rep["ideas"]), "agreed": sum(o["state"] == "agreed" for o in rep["ideas"]),
            "models_ok": sum(w == "ok" for w in rep["models"].values()), "models_asked": len(rep["models"])}

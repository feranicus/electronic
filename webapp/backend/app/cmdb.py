"""cmdb.py - one list of everything we run, made new every day by itself, and after each release.

    read -> join -> compare -> explain -> publish          five steps of a LangGraph graph

READ     two files in /data/cmdb: code.json (from the release) and live.json (from the server, every hour). deploy/estate/cmdb.py writes both
JOIN     things and how they hang together: site -> container -> image -> server, container -> volume -> backup, workflow -> key name
COMPARE  with the day before: new, gone, changed. And the gaps: runs but stands in no code, no memory limit, no backup, open to the internet, old copy
EXPLAIN  one sentence for what nobody described. Written by a model and marked so. It changes nothing else, and without a model the list is complete
PUBLISH  cmdb.cdx.json in CycloneDX 1.6 (OWASP, ECMA-424), which Dependency-Track and others read, a page to look at, and one letter when something
         important changed

An old half is never shown as today's: each half carries its time, and what could not be measured is named.
"""
import hashlib
import html
import json
import os
import re
import threading
import time

from .settings import DATA_DIR

DAY_S, OLD_S = 86400, 2 * 86400
STEPS = ("read", "join", "compare", "explain", "publish")
# The process in words, for the architecture picture and the white paper (archflow.flows). One entry for each step above.
FLOW = {"title": "THE LIST OF EVERYTHING WE RUN (CMDB) IN DETAIL", "about": "once a day and after each release, by itself", "before": [["SENSORS", ["each release writes what stands in the code, the server writes every hour what runs"], "no AI", "code"]],
        "who": {"read": [["both halves; a silent sensor is named and never reads as \"everything is gone\""], "no AI", "code"], "join": [["what hangs on what: site, container, image, key, database, backup"], "no AI", "code"],
                "compare": [["new, gone, changed, and what runs but stands in no code"], "no AI", "code"], "explain": [["one sentence for a part without a description"], "DeepSeek writes", "code: only known parts"], "publish": [["page for administrators and a CycloneDX file"], "no AI", "code"]},
        "after": [["CLOSE THE GAP", ["a new unknown thing goes out by email and Telegram"], "no AI", "a person"]]}
DATABASE = re.compile(r"(?i)(postgres|mysql|mariadb|redis|mongo|garage)")
# Who looks after it. One home. A project that is not here is a gap, not a guess.
OWNER = {"colt-stack": "Herkos", "videodead": "Shared proxy and logs", "crm": "CRM", "crm-warpdrive": "CRM", "tasks": "Tasks", "kaneo": "Tasks", "jobhuntwow": "jobhw.org", "jhw": "jobhw.org", "jobhuntwow-app": "jobhw.org", "s4biz": "s4biz.io", "joplin": "Notes", "caddyguard": "Shared proxy and logs"}
IMPORTANT = ("open to the internet", "runs, but stands in no code", "is down")


def folder():
    d = os.path.join(str(DATA_DIR), "cmdb")
    os.makedirs(d, exist_ok=True)
    return d


def _json(name):
    try:
        with open(os.path.join(folder(), name), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name, text):
    p = os.path.join(folder(), name)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(p + ".tmp", p)


# ---------------------------------------------------------------- join. PURE
def join(code, live):
    """-> {id: {id, type, name, owner, version, facts, to: [[id, how]]}}"""
    out = {}

    def put(typ, name, owner="", version="", to=(), **facts):
        i = "%s:%s" % (typ, name)
        r = out.setdefault(i, {"id": i, "type": typ, "name": name, "owner": "", "version": "", "facts": {}, "to": []})
        r["owner"], r["version"] = r["owner"] or owner, str(version or r["version"] or "")
        r["facts"].update({k: v for k, v in facts.items() if v not in (None, "", [], {})})
        r["to"] += [list(t) for t in to if list(t) not in r["to"]]
        return i
    h = live.get("host") or {}
    srv = put("server", h.get("name") or "production", "Operations", h.get("os", ""), kernel=h.get("kernel"), docker=h.get("docker"), system_packages=h.get("packages"), disk="%s of %s GB free" % (h.get("disk_free_gb"), h.get("disk_total_gb")) if h.get("disk_total_gb") else None) if h else ""
    for d in live.get("droplets") or []:
        if d.get("droplet") != h.get("name"):
            put("server", d["droplet"], "Operations", active="yes" if d.get("active") else "no")
    baks = {b["what"]: b for b in live.get("backups") or []}
    for c in live.get("containers") or []:
        own = OWNER.get(c["project"], "")
        img = put("image", c["image"], own, c.get("version") or c.get("image_id"), id=c.get("image_id"), source=c.get("source"), critical=c.get("critical"), high=c.get("high"))
        put("container", c["name"], own, "", [(img, "made from")] + ([(srv, "runs on")] if srv else []) + [(put("network", n), "in") for n in c.get("networks") or []] + [(put("volume", v, own), "stores in") for v in c.get("volumes") or []]
            + [(put("key", k, own), "holds") for k in c.get("secrets") or []], project=c["project"], about=c.get("about"), ports=c.get("ports"), memory_mb=c.get("memory_mb") or None, user=c.get("user"), state="up" if c.get("up") else "down", restart=c.get("restart"))
        if DATABASE.search(c["image"]):
            put("database", c["name"], own, c.get("version"), [("container:" + c["name"], "is")])
    for s in live.get("sites") or []:
        host = re.sub(r"[\s/].*$", "", s["site"])
        t = (live.get("proxied") or {}).get(host)
        put("site", s["site"], out.get("container:%s" % t, {}).get("owner", ""), "", [("container:" + t, "served by")] if t and "container:" + t in out else [], state="up" if s.get("up") else "down", certificate_days=s.get("tls_days"))
    for b in baks.values():
        put("backup", b["what"], "Operations", "", age_hours=b.get("age_h"), size_mb=b.get("mb"))
    for p in live.get("listeners") or []:
        put("open port", "%s/%s" % (p["port"], p["proto"]), "Operations", "", [(srv, "on")] if srv else [], program=p.get("program"))
    for t in code.get("timers") or []:
        put("timer", t["name"], "Operations", "", when=t["when"], code=t["where"])
    for t in live.get("timers") or []:
        put("timer", t, "Operations", running="yes")
    for w in code.get("workflows") or []:
        put("workflow", w["name"], "Herkos", "", [(put("key", k, "Herkos"), "uses") for k in w.get("secrets") or []], title=w.get("title"), when=", ".join(w.get("cron") or []))
    for m in code.get("models") or []:
        put("model", m["name"], "Herkos")
    for s in code.get("services") or []:
        put("outside service", s["name"], "Herkos", code=s.get("where"))
    for p in code.get("packages") or []:
        r = out[put("package", "%s %s" % (p["kind"], p["name"]), "Herkos")]
        vs = sorted(set(r["facts"].get("versions") or []) | {p["version"]})
        r["facts"]["versions"], r["facts"]["code"] = vs, sorted(set(r["facts"].get("code") or []) | {p["where"]})
        r["version"] = ", ".join(vs)
    return out


def gaps(items, code, live, now=None):
    """[(item id, what is wrong)]. Only what the two halves prove; a half that is missing or old proves nothing. PURE"""
    now, out = now or time.time(), []
    fresh = now - float(live.get("ts") or 0) < OLD_S
    known = {t["name"] for t in code.get("timers") or []}
    for i, r in sorted(items.items()):
        f = r["facts"]
        if not fresh and r["type"] in ("container", "site", "timer", "open port", "backup"):
            continue
        if r["type"] == "container":
            if f.get("state") == "down":
                out.append((i, "is down"))
            if any(p.startswith(("0.0.0.0:", "::")) and p.rsplit(":", 1)[-1] not in ("80", "443") for p in f.get("ports") or []):
                out.append((i, "open to the internet: " + ", ".join(p for p in f["ports"] if p.startswith(("0.0.0.0:", "::")))))
            if not f.get("memory_mb"):
                out.append((i, "no memory limit: one fault can stop the whole server"))
            if not r["owner"]:
                out.append((i, "runs, but stands in no code and has no owner here (project %s)" % f.get("project")))
        if r["type"] == "image" and re.search(r":(latest|main|master)$|^[^:@]+$", r["name"]) and not r["name"].startswith("sha256"):
            out.append((i, "no fixed version: tomorrow it can be another program"))
        if r["type"] == "site" and f.get("state") == "down":
            out.append((i, "is down"))
        if r["type"] == "site" and isinstance(f.get("certificate_days"), (int, float)) and f["certificate_days"] < 14:
            out.append((i, "certificate ends in %d days" % f["certificate_days"]))
        if r["type"] == "backup" and (f.get("age_hours") or 0) > 48:
            out.append((i, "last backup is %d days old" % (f["age_hours"] // 24)))
        if r["type"] == "timer" and known and live.get("timers") is not None:
            if f.get("running") and r["name"] not in known:
                out.append((i, "runs, but stands in no code"))
            elif r["name"] in known and not f.get("running"):
                out.append((i, "stands in the code, but does not run on this server"))
        if r["type"] == "package" and len(f.get("versions") or []) > 1:
            out.append((i, "two versions at once: " + ", ".join(f["versions"])))
    return out


def compare(old, new):
    """{"new", "gone", "changed": [[id, what, before, now]]}. Numbers that move every hour are left out. PURE"""
    still = ("age_hours", "size_mb", "disk", "certificate_days", "critical", "high", "running")
    ch = []
    for i in sorted(set(old) & set(new)):
        a, b = old[i], new[i]
        if a.get("version") != b.get("version"):
            ch.append([i, "version", a.get("version"), b.get("version")])
        for k in sorted((set(a["facts"]) | set(b["facts"])) - set(still)):
            if k not in ("id", "versions") and a["facts"].get(k) != b["facts"].get(k):
                ch.append([i, k, a["facts"].get(k), b["facts"].get(k)])
    return {"new": sorted(set(new) - set(old)) if old else [], "gone": sorted(set(old) - set(new)), "changed": ch}


def cyclonedx(items, now):
    """CycloneDX 1.6. Things that run or are installed are components, what answers over a network is a service."""
    kind = {"server": "device", "container": "container", "image": "container", "package": "library", "model": "machine-learning-model", "database": "application", "timer": "application", "workflow": "application", "volume": "data", "backup": "data"}
    comp, serv = [], []
    for i, r in sorted(items.items()):
        props = [{"name": "s4biz:type", "value": r["type"]}] + ([{"name": "s4biz:owner", "value": r["owner"]}] if r["owner"] else []) + [{"name": "s4biz:" + k, "value": ", ".join(map(str, v)) if isinstance(v, list) else str(v)} for k, v in sorted(r["facts"].items())]
        if r["type"] in ("site", "outside service", "open port"):
            serv.append({"bom-ref": i, "name": r["name"], "x-trust-boundary": r["type"] != "open port", "properties": props})
        elif r["type"] in kind:
            c = {"bom-ref": i, "type": kind[r["type"]], "name": r["name"], "properties": props}
            if r["type"] == "package":
                eco, name = r["name"].split(" ", 1)
                c.update(name=name, version=r["version"])
                if "," not in r["version"] and r["version"]:
                    c["purl"] = "pkg:%s/%s@%s" % (eco, name.replace("@", "%40"), r["version"])
            elif r["version"]:
                c["version"] = r["version"]
            comp.append(c)
    refs = {c["bom-ref"] for c in comp + serv}
    dep = [{"ref": i, "dependsOn": sorted({t for t, _h in r["to"] if t in refs})} for i, r in sorted(items.items()) if i in refs]
    h = hashlib.sha256(json.dumps([comp, serv], sort_keys=True).encode()).hexdigest()
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "serialNumber": "urn:uuid:%s-%s-4%s-8%s-%s" % (h[:8], h[8:12], h[13:16], h[17:20], h[20:32]), "version": 1,
            "metadata": {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "component": {"type": "platform", "name": "S4Biz estate", "bom-ref": "s4biz"}}, "components": comp, "services": serv, "dependencies": dep}


def page(s):
    e, items, by = lambda x: html.escape(str(x)), s["items"], {}
    for r in items.values():
        by.setdefault(r["type"], []).append(r)
    bad = {}
    for i, w in s["gaps"]:
        bad.setdefault(i, []).append(w)
    when = lambda t: time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t)) if t else "never"                                        # noqa: E731
    o = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>CMDB</title><style>body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#f5f6f8;color:#1b2430}main{max-width:1150px;margin:auto;padding:24px 16px}h1{margin:0 0 4px}"
         ".c{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0}.c div{background:#fff;border:1px solid #dde2e8;border-radius:10px;padding:10px 16px}.c b{display:block;font-size:24px}details{background:#fff;border:1px solid #dde2e8;border-radius:10px;margin:8px 0;padding:8px 14px}summary{cursor:pointer;font-weight:600}"
         "table{border-collapse:collapse;width:100%%;font-size:13px}td,th{border-top:1px solid #e6eaef;padding:5px 8px;text-align:left;vertical-align:top;overflow-wrap:anywhere}.r{color:#b3261e}.m{color:#5b6675;font-size:13px}</style><main><h1>What we run</h1>"
         "<p class=m>Made by itself. From the code: %s (commit %s). From the server: %s. Internal, no key values.</p>" % (when(s["code"].get("ts")), e(s["code"].get("commit") or "unknown"), when(s["live"].get("ts")))]
    o += ["<p class=r>Not measured this time: %s</p>" % e(", ".join(s["blind"]))] if s["blind"] else []
    d = s["diff"]
    o.append("<div class=c>" + "".join("<div><b>%d</b>%s</div>" % x for x in [(len(items), "things")] + [(len(v), k) for k, v in sorted(by.items(), key=lambda x: -len(x[1]))[:7]] + [(len(s["gaps"]), "gaps")]) + "</div>")
    o.append("<details open><summary>Gaps: %d</summary><table>%s</table></details>" % (len(s["gaps"]), "".join("<tr><td>%s<td class=r>%s" % (e(i), e(w)) for i, w in s["gaps"]) or "<tr><td>none found"))
    o.append("<details open><summary>Since the last list: %d new, %d gone, %d changed</summary><table>%s</table></details>" % (len(d["new"]), len(d["gone"]), len(d["changed"]), "".join(
        ["<tr><td>new<td>%s" % e(x) for x in d["new"][:200]] + ["<tr><td>gone<td>%s" % e(x) for x in d["gone"][:200]] + ["<tr><td>changed<td>%s: %s, %s &rarr; %s" % tuple(map(e, x)) for x in d["changed"][:200]])))
    for t, rows in sorted(by.items()):
        o.append("<details><summary>%s: %d</summary><table><tr><th>Name<th>Owner<th>Version<th>Facts<th>Belongs to" % (e(t), len(rows)))
        for r in sorted(rows, key=lambda r: r["name"]):
            note = s["words"].get(r["id"])
            o.append("<tr><td>%s%s%s<td>%s<td>%s<td>%s<td>%s" % (e(r["name"]), "<br><span class=m>%s (written by a model)</span>" % e(note) if note else "", "".join("<br><span class=r>%s</span>" % e(w) for w in bad.get(r["id"], [])), e(r["owner"]), e(r["version"]),
                     "<br>".join("%s: %s" % (e(k), e(", ".join(map(str, v)) if isinstance(v, list) else v)) for k, v in sorted(r["facts"].items())), "<br>".join("%s %s" % (e(h), e(i)) for i, h in r["to"][:12])))
        o.append("</table></details>")
    return "".join(o) + "</main></html>"


# ---------------------------------------------------------------- the five steps
def _model(prompt):
    from .campaign import door
    from .deep import research
    door.use(research.ORG)
    return door.write(prompt, "cmdb")


def steps(s, ask, send, now):
    def read():
        s["code"], s["live"], s["old"] = _json("code.json"), _json("live.json"), _json("items.json")
        s["words"] = _json("words.json")
        s["blind"] = (["the server, last seen more than two days ago" if s["live"] else "the server, it has not written yet"] if now - float(s["live"].get("ts") or 0) > OLD_S else []) + ([] if s["code"] else ["the code, no release has written it yet"]) + list(s["live"].get("blind") or [])

    def joined():
        s["items"] = join(s["code"], s["live"])

    def compared():
        s["gaps"] = gaps(s["items"], s["code"], s["live"], now)
        # A sensor that was blind today must not read as "everything is gone".
        s["diff"] = compare(s["old"], s["items"]) if not s["blind"] else {"new": [], "gone": [], "changed": []}

    def explain():
        todo = [r for r in s["items"].values() if r["type"] in ("container", "timer") and not r["facts"].get("about") and r["id"] not in s["words"]][:25]
        if not todo:
            return
        try:
            t = ask("You describe parts of an IT estate for its list. For each id one plain English sentence of at most 15 words: what is it for? Use only the facts given. If they do not say it, leave the id out. "
                    "Answer with one JSON object {id: sentence}.\n" + json.dumps([{"id": r["id"], "made_from": [x for x, h in r["to"] if h == "made from"], "facts": {k: r["facts"].get(k) for k in ("project", "when", "code")}} for r in todo]))
            got = json.loads(t[t.index("{"):t.rindex("}") + 1]) if "{" in (t or "") else {}
        except Exception as e:
            print(json.dumps({"evt": "cmdb_words", "err": type(e).__name__}), flush=True)
            return
        ids = {r["id"] for r in todo}
        s["words"].update({i: str(w)[:160] for i, w in got.items() if i in ids and isinstance(w, str) and w.strip()})
        _write("words.json", json.dumps(s["words"]))

    def publish():
        _write("cmdb.cdx.json", json.dumps(cyclonedx(s["items"], now), indent=1))
        _write("cmdb.html", page(s))
        was = {tuple(x) for x in _json("gaps.json").get("gaps") or []}
        fresh = [x for x in s["gaps"] if tuple(x) not in was and any(w in x[1] for w in IMPORTANT)]
        _write("gaps.json", json.dumps({"ts": now, "gaps": s["gaps"]}))
        if not s["blind"]:
            _write("items.json", json.dumps(s["items"]))
        if fresh and was:
            send("CMDB: %d new thing(s) to look at" % len(fresh), "\n".join("- %s: %s" % x for x in fresh[:20]) + "\n\nThe whole list: https://herkos.net/api/admin/cmdb")
        print(json.dumps({"evt": "cmdb", "things": len(s["items"]), "gaps": len(s["gaps"]), "new": len(s["diff"]["new"]), "gone": len(s["diff"]["gone"]), "changed": len(s["diff"]["changed"]), "blind": len(s["blind"])}), flush=True)
    return dict(zip(STEPS, (read, joined, compared, explain, publish)))


def run(ask=None, send=None, now=None):
    """The graph. -> the state after the last step"""
    now, s = now or time.time(), {}
    if send is None:
        from . import notify
        send = notify.both
    do = steps(s, ask or _model, send, now)
    try:
        from typing import TypedDict

        from langgraph.graph import END, StateGraph
    except ImportError:
        for k in STEPS:
            do[k]()
        return s

    class S(TypedDict, total=False):
        n: int
    g = StateGraph(S)
    for k in STEPS:
        def node(st, k=k):
            do[k]()
            return {"n": int(st.get("n") or 0) + 1}
        g.add_node(k, node)
    g.set_entry_point(STEPS[0])
    for a, b in zip(STEPS, STEPS[1:]):
        g.add_edge(a, b)
    g.add_edge(STEPS[-1], END)
    g.compile().invoke({"n": 0})
    return s


def due(now=None):
    """Once a day, and when a release brought a new code half."""
    now = now or time.time()
    try:
        last = os.path.getmtime(os.path.join(folder(), "cmdb.html"))
    except OSError:
        last = 0
    try:
        code = os.path.getmtime(os.path.join(folder(), "code.json"))
    except OSError:
        code = 0
    return bool(code or _json("live.json")) and (now - last > DAY_S or code > last)


def start():
    def loop():
        while True:
            time.sleep(300)
            try:
                if due():
                    run()
            except Exception as e:
                print(json.dumps({"evt": "cmdb", "err": "%s: %s" % (type(e).__name__, str(e)[:160])}), flush=True)
    t = threading.Thread(target=loop, name="cmdb", daemon=True)
    t.start()
    return t

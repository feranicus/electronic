"""assure.py - the shoemaker's own shoes: how good is our own house, and the road to an ISO 27001 certificate. Made new every day by itself.

    read -> measure -> compare -> draft -> plan -> publish          a LangGraph graph (steps.py)

READ     what the release wrote about the code (practices.py in code.json), what the server sees (live.json of the CMDB), and the papers in the store
MEASURE  each of the 93 controls: proven by a machine, a gap, a paper, or a word of a person. Nothing is green because nobody looked
COMPARE  with yesterday: what was lost, what was won. Something lost is told at once
DRAFT    one missing paper a day is drafted by a model from OUR facts and waits for a person. A draft is never a rule: it counts when a name stands under it
PLAN     the next sprint: the gaps by value for effort, at most five, the same order the Deep Research board uses
PUBLISH  a page for us, the Statement of Applicability as a table (for CISO Assistant, Excel or the auditor), a letter when something was lost

It gives no certificate. An accredited auditor does, and he wants to see some months of it running. The system of record later: CISO Assistant (AGPL,
200 frameworks) on a server of its own; this file stays the one that collects the proof.
"""
import csv
import html
import io
import json
import os
import re
import threading
import time

from . import cmdb, steps
from .iso27001 import CONTROLS, PAPERS
from .settings import DATA_DIR

DAY_S = 86400
STEP_NAMES = ("read", "measure", "compare", "draft", "plan", "publish")
# The process in words, for the architecture picture and the white paper (archflow.flows). One entry for each step above.
FLOW = {"title": "OUR OWN HOUSE IN DETAIL - good practice and the road to ISO 27001", "about": "every day by itself: what we sell to others is measured at ourselves",
        "before": [], "who": {"read": [["answers from the code, the server and the papers"], "no AI", "code"], "measure": [["the 93 controls of ISO 27001 and our points for good practice"], "no AI", "code"], "compare": [["what was lost since yesterday? That goes out by email"], "no AI", "code"],
                              "draft": [["one missing paper a day as a draft, open questions marked"], "DeepSeek writes", "a person; a draft counts only with a name under it"], "plan": [["the next sprint, best points first"], "no AI", "code"], "publish": [["page and table for the auditor"], "no AI", "code"]},
        "after": [["SIGN", ["a person reads the draft and puts a name under it"], "no AI", "the person responsible"]]}


def folder():
    d = os.path.join(str(DATA_DIR), "assure")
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


def live_signals(live, now):
    """What the server proves, in the same shape as a line of practices.py. An old or missing half proves nothing. PURE"""
    if now - float(live.get("ts") or 0) > 2 * DAY_S:
        return []
    out = []

    def say(i, title, ok, proof, iso, value=4, effort=1, fix=""):
        out.append({"id": i, "title": title, "ok": ok, "proof": str(proof)[:200], "std": "our own server", "iso": iso.split(), "value": value, "effort": effort, "fix": fix})
    cs, baks, sites, drops = live.get("containers"), live.get("backups"), live.get("sites"), live.get("droplets")
    if cs:
        bad = [c["name"] for c in cs if not c.get("memory_mb")]
        say("srv_memory", "Each running container has a memory limit", not bad, ", ".join(bad[:5]) or "all", "8.6", 4, 1, "Set mem_limit in the compose file.")
        bad = [c["name"] for c in cs if str(c.get("user") or "root").split(":")[0] in ("root", "0", "")]
        say("srv_root", "No running container works as root", not bad, "%d of %d as root: %s" % (len(bad), len(cs), ", ".join(bad[:4])) if bad else "none", "8.2 8.9", 4, 3, "Give the image a user of its own.")
        bad = [c["name"] for c in cs if (c.get("critical") or 0) > 0]
        say("srv_flaws", "No running image with a known critical flaw", not bad, ", ".join(bad[:5]) or "none", "8.8", 5, 2, "critfix runs every night; look why this one is left.")
        say("srv_logs", "Logs are collected in one place", any("loki" in c["name"] for c in cs), "Loki", "8.15 8.16", 5, 2, "Start the log store.")
        bad = [c["name"] for c in cs for p in c.get("ports") or [] if p.startswith(("0.0.0.0:", "::")) and p.rsplit(":", 1)[-1] not in ("80", "443")]
        say("srv_ports", "Only the web ports are open to the internet", not bad, ", ".join(sorted(set(bad))[:5]) or "80 and 443", "8.20 8.21 8.22", 5, 1, "Bind the port to 127.0.0.1.")
    if baks is not None:
        old = [b["what"] for b in baks if (b.get("age_h") or 0) > 48]
        say("srv_backups", "Each database has a backup from the last two days", bool(baks) and not old, ", ".join(old[:5]) or ("%d backups" % len(baks) if baks else "none found"), "8.13 5.30", 5, 1, "Look at the backup timer.")
    if sites:
        bad = [s["site"] for s in sites if s.get("up") and isinstance(s.get("tls_days"), (int, float)) and s["tls_days"] < 10]
        say("srv_tls", "All sites are encrypted with a valid certificate", not bad, ", ".join(bad[:5]) or "%d sites" % len(sites), "8.24", 5, 1, "Renew the certificate.")
    if drops is not None:
        say("srv_twin", "There is a second server to test on", len(drops) > 1, "%d servers" % len(drops), "8.31 8.14", 4, 3, "Keep the test platform.")
    say("srv_list", "The list of everything we have renews itself", bool(cs), "CMDB, every day", "5.9", 4, 1, "")
    return out


# Things that run by themselves in this very application. Each names the file, and the test asks whether it is there.
BUILT = [("5.7", "threat news, CVE radar and alarm watch run every day", "sentinel.py"), ("5.16 5.17 8.5 8.3", "one account for one person, a code by mail at each login, passwords as scrypt", "auth.py"), ("5.18 8.18", "rights hang on roles and are asked at the server for every action", "main.py"),
         ("5.37 5.36", "this page", "assure.py"), ("8.16", "attack watch and alarms by Telegram", "attack_digest.py"), ("8.26", "checks for AI input and output", "llm_guard.py"), ("5.23", "our own cloud account is read by the button Inside the cloud", "inside.py")]


def measure(rows, papers, words):
    """{control: {"how", "name", "state", "proof": [...], "gaps": [...]}}. state: proven | gap | paper | draft | person | out | said. PURE"""
    out = {}
    done = {k: p for k, p in papers.items() if p.get("by")}
    covers = {}
    for key, _t, clause, _w in PAPERS:
        for a, b in re.findall(r"(\d+\.\d+)(?: to (\d+\.\d+))?", clause.split("control", 1)[1]) if "control" in clause else []:
            s, n, m = a.split(".")[0], int(a.split(".")[1]), int((b or a).split(".")[1])
            for x in range(n, m + 1):
                covers.setdefault("%s.%d" % (s, x), []).append(key)
    for no, how, name in CONTROLS:
        mine = [r for r in rows if no in r["iso"]]
        proof = [r["title"] for r in mine if r["ok"]] + [t for nos, t, _f in BUILT if no in nos.split()]
        gaps = [r["title"] for r in mine if r["ok"] is False]
        ps = covers.get(no, [])
        word = words.get(no) or {}
        if word.get("state") == "out":
            st = "out"
        elif gaps:
            st = "gap"
        elif how == "m":
            st = "proven" if proof else "person"
        elif how == "d":
            st = "proven" if any(k in done for k in ps) else "draft" if any(k in papers for k in ps) else "paper"
        else:
            st = "person"
        if st in ("person", "paper") and word.get("state") == "yes":
            st = "said"
        out[no] = {"how": how, "name": name, "state": st, "proof": proof, "gaps": gaps, "papers": ps, "word": word}
    return out


def plan(rows, papers, controls, most=5):
    """The next sprint. Gaps by value for effort; one paper a sprint, because somebody has to read it. PURE"""
    bad = sorted([r for r in rows if r["ok"] is False], key=lambda r: (-r["value"] / r["effort"], r["effort"], r["id"]))
    out = [{"what": r["fix"] or r["title"], "why": "%s: %s" % (r["title"], r["proof"]), "std": r["std"], "iso": r["iso"], "value": r["value"], "effort": r["effort"]} for r in bad[:most - 1]]
    wait = [t for k, t, _c, _w in PAPERS if k in papers and not papers[k].get("by")]
    if wait:
        out.append({"what": "Read and sign: " + wait[0], "why": "%d drafts wait for a name" % len(wait), "std": "ISO 27001", "iso": [], "value": 4, "effort": 1})
    return out


def score(rows):
    known = [r for r in rows if r["ok"] is not None]
    return round(100.0 * sum(r["value"] for r in known if r["ok"]) / max(1, sum(r["value"] for r in known)))


def _model(prompt):
    from .campaign import door
    door.use("herkos-assure")
    return door.write(prompt, "assure")


def table(controls):
    """The Statement of Applicability, one line for each control."""
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["control", "name (our words)", "applies", "state", "proof", "gaps", "reason or person"])
    for no, c in controls.items():
        safe = lambda x: ("'" + x) if x[:1] in "=+-@" else x                                     # noqa: E731
        w.writerow([no, c["name"], "no" if c["state"] == "out" else "yes", {"said": "a person says yes", "person": "nobody said yet", "paper": "paper is missing", "draft": "draft waits for a name"}.get(c["state"], c["state"]), "; ".join(c["proof"]), "; ".join(c["gaps"]),
                    safe(" ".join(str(c["word"].get(k) or "") for k in ("why", "by")).strip())])
    return f.getvalue()


def page(s):
    e = lambda x: html.escape(str(x), quote=True)                                                # noqa: E731
    n = lambda st: sum(c["state"] == st for c in s["controls"].values())                         # noqa: E731
    name = {"proven": "proven", "gap": "gap", "paper": "paper missing", "draft": "draft, waits for a name", "person": "nobody said yet", "said": "a person says yes", "out": "does not apply"}
    css = ("body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#f5f6f8;color:#1b2430}main{max-width:1150px;margin:auto;padding:24px 16px}h1{margin:0 0 4px}.c{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0}.c div{background:#fff;border:1px solid #dde2e8;border-radius:10px;padding:10px 16px}"
           ".c b{display:block;font-size:24px}details,section{background:#fff;border:1px solid #dde2e8;border-radius:10px;margin:8px 0;padding:8px 14px}summary{cursor:pointer;font-weight:600}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-top:1px solid #e6eaef;padding:5px 8px;text-align:left;"
           "vertical-align:top;overflow-wrap:anywhere}.gap{color:#b3261e}.proven,.said{color:#1b6e3c}.m{color:#5b6675;font-size:13px}pre{white-space:pre-wrap;font:14px/1.5 system-ui,sans-serif}input,select,button{font:inherit;padding:4px 8px;margin:2px}")
    o = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Our own house</title><style>", css, "</style><main><h1>Our own house</h1><p class=m>Made by itself on %s. Internal.</p>" % e(time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(s["now"])))]
    o += ["<p class=gap>Not seen this time: %s</p>" % e(", ".join(s["blind"]))] if s["blind"] else []
    o.append("<div class=c>" + "".join("<div><b>%s</b>%s</div>" % (a, b) for a, b in [("%d / 100" % s["score"], "good practice"), ("%d / 93" % (n("proven") + n("said") + n("out")), "ISO controls answered"), (n("gap"), "gaps"), ("%d / %d" % (sum(1 for p in s["papers"].values() if p.get("by")), len(PAPERS)), "papers signed")]) + "</div>")
    if s["lost"] or s["won"]:
        o.append("<section><b>Since yesterday</b><br>%s%s</section>" % ("".join("<span class=gap>lost: %s</span><br>" % e(x) for x in s["lost"]), "".join("<span class=proven>won: %s</span><br>" % e(x) for x in s["won"])))
    o.append("<details open><summary>Next sprint</summary><table><tr><th>What<th>Why<th>Standard<th>Value / effort%s</table></details>" % "".join("<tr><td><b>%s</b><td>%s<td>%s<td>%d / %d" % (e(p["what"]), e(p["why"]), e(p["std"]), p["value"], p["effort"]) for p in s["plan"]))
    o.append("<details><summary>Good practice: %d questions</summary><table>%s</table></details>" % (len(s["rows"]), "".join("<tr><td class=%s>%s<td>%s<td>%s<td class=m>%s" % ("proven" if r["ok"] else "gap" if r["ok"] is False else "m", {True: "yes", False: "no", None: "a person must say"}[r["ok"]], e(r["title"]), e(r["proof"]), e(r["std"])) for r in s["rows"])))
    o.append("<details><summary>Papers</summary>" + "".join("<details><summary>%s <span class=m>clause %s</span> %s</summary>%s</details>" % (e(t), e(c), "<span class=proven>signed by %s, %s</span>" % (e(s["papers"][k]["by"]), e(s["papers"][k].get("day"))) if s["papers"].get(k, {}).get("by") else "draft" if k in s["papers"] else "<span class=m>comes, one a day</span>",
             "<p class=m>Written by a model from our facts. Read it, correct it, then sign. Lines with OPEN need your answer.</p><form method=post action=/api/admin/assure/paper><input type=hidden name=key value=%s><textarea name=text rows=18 style='width:100%%'>%s</textarea><input name=by placeholder='first and last name' required><button>Sign</button></form>" % (e(k), e(s["papers"][k]["text"])) if k in s["papers"] else "") for k, t, c, _w in PAPERS) + "</details>")
    o.append("<details><summary>The 93 controls</summary><p><a href='/api/admin/assure?form=csv'>Statement of Applicability as a table</a></p><table><tr><th>No.<th>Control<th>State<th>Proof, gaps<th>Your word" + "".join("<tr><td>%s<td>%s<td class=%s>%s<td>%s%s<td>%s" % (
        no, e(c["name"]), c["state"], name[c["state"]], e("; ".join(c["proof"][:4])), " <span class=gap>%s</span>" % e("; ".join(c["gaps"][:4])) if c["gaps"] else "",
        ("%s (%s)" % (e(c["word"].get("why")), e(c["word"].get("by"))) if c["word"] else "") + ("<form method=post action=/api/admin/assure/word><input type=hidden name=no value=%s><select name=state><option value=yes>it is so<option value=out>does not apply</select><input name=why placeholder='how, or why not' required><button>Save</button></form>" % no if c["state"] in ("person", "paper", "said", "out") else "")) for no, c in s["controls"].items()) + "</table></details>")
    return "".join(o) + "</main></html>"


def jobs(s, ask, send, now):
    def read(s):
        code, live = cmdb._json("code.json"), cmdb._json("live.json")
        s["now"], s["code"], s["live"] = now, code.get("practices") or [], live_signals(live, now)
        s["papers"], s["words"], s["old"] = _json("papers.json"), _json("words.json"), _json("last.json")
        s["facts"] = {"servers": [d.get("droplet") for d in live.get("droplets") or []], "containers": [c["name"] for c in live.get("containers") or []][:40], "sites": [x["site"] for x in live.get("sites") or []], "suppliers": [x["name"] for x in code.get("services") or []][:30],
                      "backups": [b["what"] for b in live.get("backups") or []]}
        s["blind"] = ([] if s["code"] else ["the code, no release has written it yet"]) + ([] if s["live"] else ["the server"])

    def measured(s):
        s["rows"] = s["code"] + s["live"]
        s["controls"], s["score"] = measure(s["rows"], s["papers"], s["words"]), score(s["rows"])

    def compared(s):
        was, now_ = s["old"].get("rows") or {}, {r["id"]: r["ok"] for r in s["rows"]}
        title = {r["id"]: r["title"] for r in s["rows"]}
        s["lost"] = [title[i] for i, ok in now_.items() if ok is False and was.get(i) is True]
        s["won"] = [title[i] for i, ok in now_.items() if ok is True and was.get(i) is False]

    def draft(s):
        k = next(((k, t, c, w) for k, t, c, w in PAPERS if k not in s["papers"]), None)
        if not k or not s["rows"]:
            return
        have = [r["title"] + (": yes" if r["ok"] else ": no" if r["ok"] is False else ": nobody knows") for r in s["rows"]]
        text = str(ask("Write the paper '%s' for the information security management system of a small cyber security company, for ISO 27001:2022, %s. It must contain: %s.\nPlain words, short sentences, at most 450 words, headings allowed, no dash, no praise. Use ONLY the facts below. "
                       "Where a decision or a name is missing write a line that starts with OPEN: and asks the question. Never claim something is done when the facts do not say it. Do not quote the standard.\nFACTS\n%s\n%s" % (k[1], k[2], k[3], json.dumps(s["facts"])[:3000], "\n".join(have)[:4000])) or "").replace("\u2014", ",").strip()
        if len(text) >= 400:
            s["papers"][k[0]] = {"text": text[:9000], "made": time.strftime("%Y-%m-%d", time.gmtime(now))}
            _write("papers.json", json.dumps(s["papers"], ensure_ascii=False))
            s["controls"] = measure(s["rows"], s["papers"], s["words"])

    def planned(s):
        s["plan"] = plan(s["rows"], s["papers"], s["controls"])

    def publish(s):
        _write("index.html", page(s))
        _write("soa.csv", table(s["controls"]))
        _write("last.json", json.dumps({"ts": now, "score": s["score"], "rows": {**(s["old"].get("rows") or {}), **{r["id"]: r["ok"] for r in s["rows"]}}, "plan": s["plan"]}))
        if s["lost"]:
            send("Our own house: something was lost", "\n".join("- " + x for x in s["lost"]) + "\n\nhttps://herkos.net/api/admin/assure")
    return list(zip(STEP_NAMES, (read, measured, compared, draft, planned, publish)))


def run(ask=None, send=None, now=None):
    now, s = now or time.time(), {}
    if send is None:
        from . import notify
        send = notify.both
    return steps.run(jobs(s, ask or _model, send, now), s)


def due(now=None):
    now, last = now or time.time(), _json("last.json").get("ts") or 0
    try:
        code = os.path.getmtime(os.path.join(cmdb.folder(), "code.json"))
    except OSError:
        return False
    return now - last > DAY_S or code > last


def start():
    def loop():
        while True:
            time.sleep(420)
            try:
                if due():
                    run()
            except Exception as e:
                print(json.dumps({"evt": "assure", "err": "%s: %s" % (type(e).__name__, str(e)[:160])}), flush=True)
    t = threading.Thread(target=loop, name="assure", daemon=True)
    t.start()
    return t


def build_router(admin):
    from fastapi import APIRouter, Depends, Form, HTTPException
    from fastapi.responses import RedirectResponse, Response
    r = APIRouter(prefix="/api/admin/assure", tags=["assure"])

    @r.get("")
    def show(form: str = "page", user=Depends(admin)):
        name = "soa.csv" if form == "csv" else "index.html"
        try:
            with open(os.path.join(folder(), name), encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            raise HTTPException(status_code=404, detail="The first page is made within an hour after a release.")
        return Response(text, media_type="text/csv" if form == "csv" else "text/html", headers={"Cache-Control": "no-store", **({"Content-Disposition": 'attachment; filename="S4Biz_SoA.csv"'} if form == "csv" else {})})

    def again():
        """The page new at once, without a model call."""
        run(ask=lambda p: "", send=lambda a, b: None)
        return RedirectResponse("/api/admin/assure", status_code=303)

    @r.post("/paper")
    def sign(key: str = Form(""), text: str = Form(""), by: str = Form(""), user=Depends(admin)):
        ps = _json("papers.json")
        if key not in ps or len(by.split()) < 2 or len(text) < 200:
            raise HTTPException(status_code=400, detail="A signature needs the text and a first and last name.")
        if "OPEN:" in text:
            raise HTTPException(status_code=400, detail="There are still lines with OPEN. Answer them first.")
        ps[key] = {"text": text[:20000], "made": ps[key].get("made"), "by": " ".join(by.split())[:80], "user": user, "day": time.strftime("%Y-%m-%d", time.gmtime())}
        _write("papers.json", json.dumps(ps, ensure_ascii=False))
        return again()

    @r.post("/word")
    def word(no: str = Form(""), state: str = Form(""), why: str = Form(""), user=Depends(admin)):
        if no not in {c[0] for c in CONTROLS} or state not in ("yes", "out") or len(why.strip()) < 5:
            raise HTTPException(status_code=400, detail="Say in a few words how it is done, or why it does not apply.")
        ws = _json("words.json")
        ws[no] = {"state": state, "why": why.strip()[:300], "by": user, "day": time.strftime("%Y-%m-%d", time.gmtime())}
        _write("words.json", json.dumps(ws, ensure_ascii=False))
        return again()
    return r

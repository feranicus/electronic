"""devtasks.py - the project DEV on tasks.herkos.net: everything that is open, and the door between the board and the AI developers.

    docker exec -i colt-web python3 -m app.devtasks seed   < backlog.json     rows of SPRINTS.md and BACKLOG.md -> tasks, each once; a changed state moves the card
    docker exec -i colt-web python3 -m app.devtasks export [--public]         the next tasks an AI developer may take, as JSON
    docker exec -i colt-web python3 -m app.devtasks report < report.json      what became of them: the card moves, the tokens go into our ledger

His order of 2 January 2027: nothing falls between the chairs. So the board is filled by a program from the files where the open points are written, and nothing is typed twice.

WHAT LEAVES THE BOARD (export). Only cards in the first open column whose line "Who:" says AI, and a card somebody typed by hand without that line. A card about security, or one that
names a customer, an address, a mail or something like a key never goes to a public repository: clean() says why it stays. The log of GitHub is public too, so only counts are printed.

No model in this file. Never deletes a card. Uses the key and the address of mom_tasks.py.
"""
import json
import os
import re
import sys
import time

from . import mom_tasks as MT

NAME, SLUG = "Herkos development", "dev"
BATCH = 25
PRIO = {"SPRINT": "high", "BUILT": "medium", "IDEA": "low", "BLOCKED": "medium"}
DONE = ("LIVE", "DROPPED", "DONE")
OURS = ("herkos.net", "jobhw.org", "s4biz.io", "github.com", "digitalocean.com", "localhost", "example.com")


def ledger_path():
    return os.path.join(os.path.dirname(MT.ledger_path()), "dev_ledger.json")


# ---------------------------------------------------------------- what may leave the house
def customers():
    """The names of the companies somebody has assessed. They never leave. Short and everyday words are left out of this list."""
    try:
        from . import store
        with store._conn() as c:
            rows = [str(r[0]) for r in c.execute("SELECT DISTINCT company FROM jobs")]
    except Exception as e:
        print("devtasks: the list of companies could not be read (%s), so nothing leaves" % type(e).__name__, file=sys.stderr)
        return None
    out = set()
    for r in rows:
        for part in re.split(r"[\s,;/]+", r.lower()):
            label = part.split("@")[-1].removeprefix("www.").split(".")[0] if "." in part else part
            if len(label) >= 5 and label not in ("herkos", "jobhw", "s4biz", "group", "holding", "international", "company", "limited", "google", "microsoft", "github", "digitalocean"):
                out.add(re.sub(r"[^a-z0-9]", "", label))
    return out - {""}


def clean(text, names):
    """PURE. '' when this text may stand in a public place, else the reason."""
    t = str(text or "")
    flat = re.sub(r"[^a-z0-9]", "", t.lower())
    if names is None:
        return "the list of customers could not be read"
    if any(n in flat for n in names if len(n) >= 7) or any(re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(n), t.lower()) for n in names):
        return "names a company we assessed"
    if re.search(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", t):
        return "holds an address of a server"
    if re.search(r"[\w.+-]+@[\w-]+\.\w", t):
        return "holds a mail address"
    if re.search(r"(?<![\w/.-])[A-Za-z0-9_\-]{32,}(?![\w/.-])", t):
        return "holds something like a key"
    hosts = [h.lower() for h in re.findall(r"https?://([^/\s)>\"']+)", t)]
    if any(not any(h == o or h.endswith("." + o) for o in OURS) for h in hosts):
        return "holds a link to somebody else"
    return ""


def field(desc, name):
    m = re.search(r"(?im)^%s:[ \t]*(.+)$" % re.escape(name), str(desc or ""))
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------- the board
def project(call, ws):
    code, body = call("GET", "/project?workspaceId=%s" % ws)
    if code != 200:
        raise RuntimeError("cannot list projects: HTTP %s" % code)
    for p in MT._list(body, "projects", "data"):
        if str(p.get("slug", "")).lower() == SLUG or str(p.get("name", "")).strip().lower() == NAME.lower():
            return p["id"]
    code, body = call("POST", "/project", {"name": NAME, "workspaceId": ws, "icon": "Code", "slug": SLUG})
    if code != 200 or not isinstance(body, dict) or not body.get("id"):
        raise RuntimeError("cannot create the project: HTTP %s %s" % (code, str(body)[:160]))
    return body["id"]


def board(call, pid):
    """-> (columns in order, all cards with their column). Each page of the board is read."""
    cols, cards, page = [], [], 1
    while page <= 50:
        code, body = call("GET", "/task/tasks/%s?limit=100&page=%d" % (pid, page))
        d = (body or {}).get("data") if isinstance(body, dict) else None
        if code != 200 or not isinstance(d, dict):
            raise RuntimeError("cannot read the board: HTTP %s" % code)
        if page == 1:
            cols = sorted([{k: c.get(k) for k in ("slug", "name", "isFinal", "position")} for c in d.get("columns") or []], key=lambda c: c.get("position") or 0)
        for c in d.get("columns") or []:
            cards += [dict(t, column=c.get("slug")) for t in c.get("tasks") or []]
        cards += [dict(t, column="planned") for t in d.get("plannedTasks") or []]
        pages = ((body.get("pagination") or d.get("pagination") or {}).get("totalPages")) or 1
        if page >= pages:
            break
        page += 1
    return cols, cards


def places(cols):
    """Which column is which. open = the first one, doing = the second, review = one that says so, done = the final one."""
    opened, final = [c for c in cols if not c.get("isFinal")], [c for c in cols if c.get("isFinal")]
    if not opened or not final:
        raise RuntimeError("the board has no open or no final column")
    review = next((c for c in opened if "review" in str(c.get("name") or c["slug"]).lower()), opened[-1])
    return {"open": opened[0]["slug"], "doing": opened[1]["slug"] if len(opened) > 1 else opened[0]["slug"], "review": review["slug"], "done": final[-1]["slug"], "later": "planned"}


def where(state, at):
    return at["done"] if state in DONE else at["review"] if state == "BUILT" else at["later"] if state == "IDEA" else at["open"]


def card(row):
    lines = [row.get("proof") or "", "", "Project: %s" % (row.get("project") or "Herkos"), "Who: %s" % (row.get("who") or "Team"), "Kind: %s" % (row.get("kind") or "feat"), "State on the sprint board: %s" % row["state"],
             "From: %s" % (row.get("source") or ""), "dev-key: %s" % row["key"]]
    return {"title": ("%s %s" % (row["key"], row["title"]))[:240], "description": "\n".join(lines).strip(), "priority": PRIO.get(row["state"], "low")}


def seed(payload, call, led=None, save=None, out=print):
    """-> exit code. Each row once; afterwards only its state moves the card, and never a card that a person has moved on."""
    led = MT.load_ledger(ledger_path()) if led is None else led
    save = save or (lambda d: MT.save_ledger(d, ledger_path()))
    rows = [r for r in payload.get("rows") or [] if r.get("key") and r.get("title") and r.get("state")]
    if not rows:
        out("devtasks: FAILED the list is empty")
        return 1
    try:
        pid = project(call, MT.workspace(call))
        cols, cards = board(call, pid)
        at = places(cols)
    except RuntimeError as e:
        out("devtasks: FAILED %s" % e)
        return 1
    have = {field(c.get("description"), "dev-key"): c for c in cards if field(c.get("description"), "dev-key")}
    for k, c in have.items():                                  # a lost ledger never makes a second card
        led.setdefault(k, {"task_id": c.get("id"), "state": field(c.get("description"), "State on the sprint board")})
    new, made, moved, failed = [r for r in rows if r["key"] not in led and r["state"] not in DONE], 0, 0, 0
    for i in range(0, len(new), BATCH):
        part = new[i:i + BATCH]
        code, body = call("POST", "/task/import/%s" % pid, {"tasks": [dict(card(r), status=where(r["state"], at)) for r in part]})
        res = ((body or {}).get("results") or {}).get("tasks") or [] if isinstance(body, dict) else []
        for r, x in zip(part, res if len(res) == len(part) else [{}] * len(part)):
            if code == 200 and x.get("success"):
                led[r["key"]] = {"task_id": (x.get("task") or {}).get("id"), "state": r["state"], "ts": int(time.time())}
                made += 1
            else:
                failed += 1
        save(led)
    col = {c.get("id"): c["column"] for c in cards}
    for r in rows:
        e = led.get(r["key"])
        if not e or not e.get("task_id") or e.get("state") == r["state"]:
            continue
        target, now = where(r["state"], at), col.get(e["task_id"])
        if now is not None and target != now and not (target in (at["open"], at["later"]) and now not in (at["later"], at["open"])):
            code, _b = call("PUT", "/task/status/%s" % e["task_id"], {"status": target})
            if code != 200:
                failed += 1
                continue
            moved += 1
        e["state"] = r["state"]
    save(led)
    out("devtasks: %s created %d, moved %d, already there %d, failed %d, project %s" % ("FAILED" if failed else "ok", made, moved, len(rows) - len(new), failed, SLUG.upper()))
    return 1 if failed else 0


def export(call, public, names, most=10):
    """-> {"tasks": [...], "held": {reason: how many}, "waiting": n}. The most urgent first."""
    pid = project(call, MT.workspace(call))
    cols, cards = board(call, pid)
    at, out, held = places(cols), [], {}
    rank = {"urgent": 0, "high": 1, "medium": 2, "low": 3}
    mine = [c for c in cards if c["column"] == at["open"] and (field(c.get("description"), "Who") or ("AI" if not c.get("userId") else "person")) == "AI"]
    for c in sorted(mine, key=lambda c: (rank.get(c.get("priority"), 4), c.get("number") or 0)):
        d = str(c.get("description") or "")
        kind, proj = field(d, "Kind") or "feat", field(d, "Project") or "Herkos"
        text = re.sub(r"(?im)^(from|state on the sprint board|who|kind|project|dev-key):.*$", "", d).strip()
        why = "another repository" if proj.lower() not in ("herkos", "perseus") else "security" if public and kind == "sec" else clean(c.get("title", "") + "\n" + text, names) if public else ""
        if why:
            held[why] = held.get(why, 0) + 1
            continue
        out.append({"ticket": "%s-%s" % (SLUG.upper(), c.get("number")), "id": c.get("id"), "title": str(c.get("title") or "")[:200], "body": text[:4000], "kind": kind, "priority": c.get("priority") or "low"})
    return {"tasks": out[:most], "held": held, "waiting": len(out)}


def report(payload, call, out=print):
    """{"cards": [{"id", "state": doing|review|done|open}], "usage": [{model, tin, tout, usd, ms}]}"""
    pid = project(call, MT.workspace(call))
    cols, cards = board(call, pid)
    at, now, n = places(cols), {c.get("id"): c["column"] for c in cards}, 0
    order = [at["later"], at["open"], at["doing"], at["review"], at["done"]]
    for c in payload.get("cards") or []:
        to = at.get(c.get("state"))
        if not to or c.get("id") not in now or now[c["id"]] == to or (c["state"] != "open" and order.index(to) < order.index(now[c["id"]]) if now[c["id"]] in order else False):
            continue                                           # never backwards, except when the agent gives a task back
        code, _b = call("PUT", "/task/status/%s" % c["id"], {"status": to})
        n += code == 200
    used = payload.get("usage") or []
    if used:
        from .campaign import door
        door.path()
        import llm_meter
        for u in used:
            llm_meter.record("dev-agent", str(u.get("model"))[:60], int(u.get("tin") or 0), int(u.get("tout") or 0), float(u.get("usd") or 0), int(u.get("ms") or 0), "ok", "dev-agent")
    out("devtasks: ok %d card(s) moved, %d model call(s) written into the ledger" % (n, len(used)))
    return 0


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    key = os.environ.get("KANEO_API_KEY", "").strip()
    if not key:
        print("devtasks: FAILED no KANEO_API_KEY in colt-web")
        return 1
    call = lambda m, p, b=None: MT.http(m, p, b, key=key)                                   # noqa: E731
    try:
        if a[:1] == ["export"]:
            print(json.dumps(export(call, "--public" in a, customers() if "--public" in a else set()), ensure_ascii=False))
            return 0
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
        if a[:1] == ["seed"]:
            return seed(payload, call)
        if a[:1] == ["report"]:
            return report(payload, call)
    except (RuntimeError, ValueError) as e:
        print("devtasks: FAILED %s" % str(e)[:200])
        return 1
    print("devtasks: FAILED say seed, export or report")
    return 1


if __name__ == "__main__":
    sys.exit(main())

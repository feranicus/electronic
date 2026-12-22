"""mom_tasks.py - create Kaneo tasks from MOM action items, once each.

    docker exec -i colt-web python3 -m app.mom_tasks [--dry-run] < items.json

Fed by momtasks.py on the operator's PC (it reads the decks; see its docstring). Runs INSIDE
colt-web because that is where KANEO_API_KEY lives (set once with `python set_secret.py
KANEO_API_KEY`) and because colt-web shares a docker network with tasks-kaneo, so Kaneo is called
directly at http://tasks-kaneo:5173/api and never through the public gate.

WHAT IT DOES, deterministically (no model):
  1. the workspace: the only one the key can see, or KANEO_WORKSPACE (id or name) when several;
  2. the project "MOM" in it, created if missing (slug "mom", so tasks read MOM-1, MOM-2 ...);
  3. the first open column of that project, read from the board, never assumed;
  4. every item whose key is not in the ledger is imported, assigned to MOM_ASSIGNEE or, by
     default, the first committed administrator (colt_auth.ADMIN_EMAILS): "for now assigned to
     myself". Kaneo's import route accepts the assignee by EMAIL, so no user id is guessed.
  5. the ledger (DATA_DIR/tasks/mom_ledger.json, beside roster.json) records each key Kaneo
     confirmed. A key is written only after Kaneo said success, so a failed run retries next hour
     and a successful one never duplicates.

Never deletes or edits a task. Never prints the key. Exit 0 only with "mom_tasks: ok".
"""
import argparse
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

API = os.environ.get("KANEO_API_URL", "http://tasks-kaneo:5173/api").rstrip("/")
PROJECT_NAME = "MOM"
PROJECT_SLUG = "mom"
BATCH = 25                     # Kaneo allows 100 requests a minute per key; one import per batch


def ledger_path():
    try:
        from .settings import DATA_DIR
        base = str(DATA_DIR)
    except Exception:
        base = os.environ.get("DATA_DIR", "/data")
    return os.path.join(base, "tasks", "mom_ledger.json")


def load_ledger(path=None):
    p = path or ledger_path()
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}


def save_ledger(led, path=None):
    p = path or ledger_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(led, fh, indent=1, sort_keys=True)
    os.replace(tmp, p)


def assignee():
    if os.environ.get("MOM_ASSIGNEE"):
        return os.environ["MOM_ASSIGNEE"].strip().lower()
    sys.path.insert(0, "/opt")
    try:
        import colt_auth
        return sorted(colt_auth.ADMIN_EMAILS)[0]
    except Exception:
        return ""


def http(method, path, body=None, key=None, timeout=30):
    """-> (status, parsed json or text). Never raises on an HTTP status."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Authorization": "Bearer " + (key or ""),
                                          "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, code = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read(), e.code
    try:
        return code, json.loads(raw.decode("utf-8") or "null")
    except ValueError:
        return code, raw.decode("utf-8", "replace")[:300]


def _list(x, *names):
    if isinstance(x, list):
        return x
    for n in names:
        if isinstance(x, dict) and isinstance(x.get(n), list):
            return x[n]
    return []


def workspace(call):
    code, body = call("GET", "/workspace")
    if code != 200:
        raise RuntimeError("cannot list workspaces: HTTP %s %s" % (code, str(body)[:200]))
    ws = _list(body, "workspaces", "data")
    want = (os.environ.get("KANEO_WORKSPACE") or "").strip().lower()
    if want:
        ws = [w for w in ws if want in (str(w.get("id", "")).lower(), str(w.get("name", "")).lower(),
                                        str(w.get("slug", "")).lower())]
    if len(ws) != 1:
        names = ", ".join("%s (%s)" % (w.get("name"), w.get("id")) for w in _list(body, "workspaces", "data"))
        raise RuntimeError("need exactly one workspace, the key sees: %s - set KANEO_WORKSPACE" % (names or "none"))
    return ws[0]["id"]


def project(call, ws_id, dry_run=False):
    code, body = call("GET", "/project?workspaceId=%s" % ws_id)
    if code != 200:
        raise RuntimeError("cannot list projects: HTTP %s %s" % (code, str(body)[:200]))
    for p in _list(body, "projects", "data"):
        if str(p.get("name", "")).strip().upper() == PROJECT_NAME or str(p.get("slug", "")).lower() == PROJECT_SLUG:
            return p["id"], False
    if dry_run:
        return None, True
    code, body = call("POST", "/project", {"name": PROJECT_NAME, "workspaceId": ws_id,
                                            "icon": "Presentation", "slug": PROJECT_SLUG})
    if code != 200 or not isinstance(body, dict) or not body.get("id"):
        raise RuntimeError("cannot create project %s: HTTP %s %s" % (PROJECT_NAME, code, str(body)[:200]))
    return body["id"], True


def first_column(call, project_id):
    code, body = call("GET", "/task/tasks/%s?limit=1" % project_id)
    cols = (body or {}).get("data", {}).get("columns", []) if isinstance(body, dict) else []
    open_cols = sorted([c for c in cols if not c.get("isFinal")], key=lambda c: c.get("position", 0))
    if code != 200 or not open_cols:
        raise RuntimeError("cannot read the MOM board columns: HTTP %s" % code)
    return open_cols[0]["slug"]


def task_for(deck, it, who, folder):
    owner = (it.get("owner") or "").strip()
    title = ("%s: %s" % (owner, it["action"]) if owner else it["action"])[:240]
    lines = [
        "From the Minutes of Meeting with %s on %s." % (deck.get("client") or "?", deck.get("date") or "?"),
        "",
        "Owner on the slide: %s" % (owner or "not stated"),
        "Due on the slide: %s" % (it.get("due_text") or "not stated"),
        "Deck: %s (slide %s)" % (deck.get("deck"), it.get("slide")),
        "MOM folder: %s" % folder if folder else "",
        "",
        "Assigned to %s for now; reassign to the owner when they are on the board." % who,
        "mom-key: %s" % it["key"],
    ]
    t = {"title": title, "description": "\n".join(ln for ln in lines if ln is not None),
         "priority": "medium", "userId": who}
    if it.get("due"):
        t["dueDate"] = it["due"] + "T09:00:00.000Z"
    return t


def run(payload, key, call=None, ledger=None, save=save_ledger, dry_run=False, who=None, out=print):
    """-> exit code. `call(method, path, body)` is the Kaneo client (injected in tests)."""
    call = call or (lambda m, p, b=None: http(m, p, b, key=key))
    led = load_ledger() if ledger is None else ledger
    who = who or assignee()
    decks = payload.get("decks") or []
    todo = [(d, it) for d in decks for it in d.get("items", []) if it.get("key") and it["key"] not in led]
    seen = sum(len(d.get("items", [])) for d in decks) - len(todo)
    if not who:
        out("mom_tasks: FAILED no assignee (MOM_ASSIGNEE unset and colt_auth.ADMIN_EMAILS unreadable)")
        return 1
    if not todo:
        out("mom_tasks: ok nothing new (%d action item(s) already on the board)" % seen)
        return 0
    if dry_run or not key:
        for d, it in todo:
            out("  would create: [%s %s] %s" % (d.get("client"), d.get("date"), task_for(d, it, who, "")["title"][:120]))
        if not key:
            out("mom_tasks: FAILED no KANEO_API_KEY in colt-web - %d task(s) waiting. Kaneo: Settings -> "
                "Account -> API Keys -> create, then `python set_secret.py KANEO_API_KEY`" % len(todo))
            return 1
        out("mom_tasks: ok dry run, %d new, %d already on the board" % (len(todo), seen))
        return 0
    try:
        ws = workspace(call)
        pid, created = project(call, ws)
        status = first_column(call, pid)
    except RuntimeError as e:
        out("mom_tasks: FAILED %s" % e)
        return 1
    if created:
        out("  created Kaneo project %s (tasks read %s-n)" % (PROJECT_NAME, PROJECT_SLUG.upper()))
    made, failed = 0, []
    for i in range(0, len(todo), BATCH):
        chunk = todo[i:i + BATCH]
        tasks = [dict(task_for(d, it, who, payload.get("drive_folder", "")), status=status) for d, it in chunk]
        code, body = call("POST", "/task/import/%s" % pid, {"tasks": tasks})
        results = (body or {}).get("results", {}).get("tasks", []) if isinstance(body, dict) else []
        if code != 200 or len(results) != len(chunk):
            failed += ["%s: HTTP %s %s" % (it["key"], code, str(body)[:160]) for _, it in chunk]
            continue
        for (d, it), res in zip(chunk, results):
            if isinstance(res, dict) and res.get("success"):
                task = res.get("task") if isinstance(res.get("task"), dict) else res
                led[it["key"]] = {"deck": d.get("deck"), "action": it["action"][:120],
                                  "task_id": task.get("id"), "created_ts": int(time.time())}
                made += 1
            else:
                failed.append("%s: %s" % (it["key"], str(res)[:160]))
        save(led)
    for f in failed:
        out("  [!] not created %s" % f)
    out("mom_tasks: %s created %d, already %d, failed %d, assignee %s, project %s, column %s"
        % ("ok" if not failed else "FAILED", made, seen, len(failed), who, PROJECT_NAME, status))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except ValueError as e:
        print("mom_tasks: FAILED input is not JSON (%s)" % e)
        return 1
    return run(payload, os.environ.get("KANEO_API_KEY", "").strip(), dry_run=a.dry_run)


if __name__ == "__main__":
    sys.exit(main())

"""backlog.py - the open points of SPRINTS.md and BACKLOG.md (private folder `innersource` on the owner's PC) go to https://tasks.herkos.net, project DEV.

A building block: momtasks.py calls it each hour and ship.py after each release. Both files are private and stay private: their rows travel through ssh to colt-web
(app/devtasks.py), never through GitHub. A row is found by its number (K4, FX12). The same number twice in the two files is said aloud, because then one of them would be lost.
"""
import json
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FOLDER = os.environ.get("INNERSOURCE") or os.path.join(os.path.dirname(ROOT), "innersource")
STATES = ("IDEA", "SPRINT", "BUILT", "LIVE", "BLOCKED", "DROPPED", "NEXT", "DONE")
HIS = re.compile(r"^\|[^|]*\| *remove|\bhis (decision|click|sign-in|yes)|needs (him|his)|costs money|needs a lawyer|ask him|lawyer's look", re.I)
# a server, a console, a licence or a signature: no AI developer can do that from a repository
HANDS = re.compile(r"\b(server|droplet|kernel|nexus|loki|suricata|crowdsec|coraza|signed|policy|licen[cs]e|permission|contract|letter to|console|postmaster|account|lab\b|lab only|cartography|terms)", re.I)
PROJECT = (("jobhw", "jobhw.org"), ("s4biz.io", "s4biz.io"), ("perseus", "Perseus"), ("herkos", "Herkos"), ("mail of", "jobhw.org"))


def _cells(ln):
    return [re.sub(r"\*\*|`", "", c).strip() for c in ln.strip().strip("|").split("|")]


def state_of(cell):
    """The state stands at the beginning of the last cell, sometimes with words behind it. Unknown words = IDEA, never lost."""
    m = re.match(r"\W*([A-Z]{4,8})\b", cell or "")
    s = m.group(1) if m and m.group(1) in STATES else ""
    return {"NEXT": "SPRINT", "DONE": "LIVE"}.get(s, s) or ("LIVE" if re.search(r"(?i)^released|seen live", cell or "") else "BLOCKED" if re.search(r"(?i)^his ", cell or "") else "IDEA")


def rows_of(text, source):
    """PURE. Each table line that begins with a number like K4 or FX12."""
    out, project, head = [], "Herkos", []
    for ln in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"^(#+ |\*\*)", ln):
            low = ln.lower()
            near = sorted((low.find(k), p) for k, p in PROJECT if 0 <= low.find(k) < 45)       # the first name near the beginning says whose chapter it is
            project = near[0][1] if near else "Herkos" if ln.startswith("#") else project
            head = []
            continue
        if not ln.startswith("|"):
            continue
        c = _cells(ln)
        if not re.match(r"^[A-Z]{1,3}\d{1,3}$", c[0]):
            head = [x.lower() for x in c] if "state" in ln.lower() or "who" in ln.lower() else head
            continue
        if len(c) < 3:
            continue
        col = {h: c[i] for i, h in enumerate(head) if i < len(c)}
        named = next((col[h] for h in head if h in ("project", "where") and h in col), "")
        low = c[1].lower()
        p = next((v for k, v in PROJECT if k in named.lower()), "") or ("jobhw.org" if "jobhw" in low and "herkos" not in low else "s4biz.io" if re.search(r"\bs4biz\.io\b", low) and "herkos" not in low else project)
        st = state_of(c[-1])
        rest = " | ".join(x for i, x in enumerate(c[2:-1], 2) if x and not re.match(r"^\d$", x) and (head[i] if i < len(head) else "") not in ("who", "kind"))
        who = col.get("who") or ("Jev" if st == "BLOCKED" or HIS.search(ln) else "AI" if st in ("IDEA", "SPRINT") and p == "Herkos" and not HANDS.search(ln) else "Team")
        out.append({"key": c[0], "title": c[1][:230], "proof": (rest + (" | " + c[-1] if len(c[-1]) > 12 else ""))[:1500], "project": p, "who": who, "kind": col.get("kind") or ("sec" if p == "Perseus" else "feat"), "state": st, "source": source})
    return out


def read(folder=FOLDER):
    rows, said = [], []
    for n in ("SPRINTS.md", "BACKLOG.md"):
        try:
            with open(os.path.join(folder, n), encoding="utf-8") as fh:
                rows += rows_of(fh.read(), n)
        except OSError:
            said.append("%s was not found in %s" % (n, folder))
    seen = {}
    for r in rows:
        if r["key"] in seen and seen[r["key"]]["title"] != r["title"]:
            said.append("number %s stands on two different points, the second one is called %s-b" % (r["key"], r["key"]))
            r["key"] += "-b"
        seen[r["key"]] = r
    return list(seen.values()), said


def push(rows, runner=subprocess.run, ssh_cmd=None, target=None):
    if ssh_cmd is None:
        import cvewatch
        ssh_cmd, target = cvewatch.default_ssh()
    try:
        r = runner(list(ssh_cmd) + [target, "docker exec -i colt-web python3 -m app.devtasks seed"], input=json.dumps({"rows": rows}, ensure_ascii=False).encode("utf-8"), capture_output=True, timeout=300)
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)
    said = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
    return r.returncode == 0 and "devtasks: ok" in said, said


def run(runner=subprocess.run, folder=FOLDER, ssh_cmd=None, target=None):
    rows, said = read(folder)
    for s in said:
        print("    [?] " + s)
    if not rows:
        print("  BACKLOG -> TASKS: nothing to read on this computer")
        return 0
    n = {s: sum(r["state"] == s for r in rows) for s in STATES}
    print("  BACKLOG -> TASKS: %d points (%s)" % (len(rows), ", ".join("%d %s" % (v, k) for k, v in n.items() if v)))
    ok, words = push(rows, runner, ssh_cmd, target)
    print("    " + "\n    ".join(words.splitlines()[-6:]))
    return 0 if ok else 2

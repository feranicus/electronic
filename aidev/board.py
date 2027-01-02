"""board.py - between the board (tasks.herkos.net) and GitHub. Runs in a GitHub job, talks to GitHub through its own `gh`.

    python -m aidev.board take EXPORT.json         new tasks become issues, each once
    python -m aidev.board pick TASK.json           the next issue for the AI developer -> TASK.json. Nothing to do = no file
    python -m aidev.board tell REPORT.json TASK.json     a comment with the result, the labels
    python -m aidev.board state CARDS.json         which card stands where -> for the board

Only issues that THIS program has made count, never one of a stranger: the repository is public, anybody can write an issue. Comments are never read.
No customer, no address and nothing about security arrives here: devtasks.clean() on our server holds it back.
"""
import json
import os
import re
import subprocess
import sys

REPO = os.environ.get("GITHUB_REPOSITORY", "")
BOT = ("github-actions", "github-actions[bot]", "app/github-actions")
LABELS = {"agent": ("5319e7", "a task from the board for an AI developer"), "agent-works": ("fbca04", "an AI developer works on it"), "agent-ready": ("0e8a16", "a change is ready, a person reads it"), "needs-person": ("d93f0b", "the AI developer gave it back")}


def gh(*a, data=None, runner=subprocess.run):
    r = runner(["gh"] + list(a), input=data.encode("utf-8") if data else None, capture_output=True, timeout=120)
    return r.returncode, (r.stdout or b"").decode("utf-8", "replace"), (r.stderr or b"").decode("utf-8", "replace")


def issues(call=gh):
    rc, out, err = call("issue", "list", "--repo", REPO, "--label", "agent", "--state", "all", "--limit", "500", "--json", "number,title,body,labels,state,author,createdAt")
    if rc:
        raise RuntimeError("the issues could not be read: " + err[:200])
    got = []
    for i in json.loads(out or "[]"):
        m = re.search(r"<!-- dev-card: ([\w-]+) -->", i.get("body") or "")
        if m and str((i.get("author") or {}).get("login")) in BOT:
            got.append(dict(i, card=m.group(1), labels=[x["name"] for x in i.get("labels") or []]))
    return got


def body_of(t):
    return "%s\n\nKind: %s\n\nThis task came from our board. An AI developer takes it by itself, a person reads the result before it goes anywhere.\n<!-- dev-card: %s -->\n" % (t.get("body") or "", t.get("kind") or "feat", t["id"])


def take(tasks, call=gh, most=10):
    for n, (c, d) in LABELS.items():
        call("label", "create", n, "--repo", REPO, "--color", c, "--description", d, "--force")
    have, new = {i["card"] for i in issues(call)}, 0
    for t in tasks:
        if t["id"] in have or new >= most or not re.fullmatch(r"[\w-]{6,64}", str(t["id"])):
            continue
        rc, _o, err = call("issue", "create", "--repo", REPO, "--title", "[%s] %s" % (t["ticket"], t["title"]), "--label", "agent", "--body-file", "-", data=body_of(t))
        if rc:
            print("not made: %s" % err[:160])
            continue
        new += 1
    return new


def pick(call=gh):
    """The oldest one nobody works on. At most 3 changes wait for a reader: a pile nobody reads helps nobody."""
    all_ = [i for i in issues(call) if str(i["state"]).upper() == "OPEN"]
    if sum("agent-ready" in i["labels"] for i in all_) >= int(os.environ.get("AGENT_WAITING") or 3):
        print("3 changes wait for a reader, so nothing new is started")
        return None
    free = sorted((i for i in all_ if not {"agent-works", "agent-ready", "needs-person"} & set(i["labels"])), key=lambda i: i["number"])
    if not free:
        return None
    i = free[0]
    m, k = re.match(r"\[(DEV-\d+)\]\s*(.*)", i["title"]), re.search(r"(?m)^Kind: (\w+)", i["body"])
    call("issue", "edit", str(i["number"]), "--repo", REPO, "--add-label", "agent-works")
    return {"ticket": m.group(1) if m else "DEV-0", "title": (m.group(2) if m else i["title"])[:200], "body": re.sub(r"(?s)\n\nKind: .*$", "", i["body"])[:4000], "kind": k.group(1) if k else "feat", "issue": i["number"], "id": i["card"]}


def tell(rep, task, call=gh):
    n = str(task["issue"])
    if rep.get("ok"):
        words = "**Ready.** %s\n\nFiles: %s\n\nIt passed the rules, its tests, a second model and the whole gate. A person reads it now." % (rep.get("what") or "", ", ".join("`%s`" % f for f in rep.get("files") or []))
        if rep.get("notes"):
            words += "\n\nPlease look at:\n" + "\n".join("- " + str(x) for x in rep["notes"])
        label = "agent-ready"
    else:
        words, label = "**Given back** after %s steps and %s plans: %s" % (rep.get("steps"), rep.get("plans"), rep.get("why") or "no reason was written"), "needs-person"
    call("issue", "comment", n, "--repo", REPO, "--body-file", "-", data=words[:6000])
    call("issue", "edit", n, "--repo", REPO, "--remove-label", "agent-works", "--add-label", label)


def state(call=gh):
    out = []
    for i in issues(call):
        s = "review" if "agent-ready" in i["labels"] or str(i["state"]).upper() == "CLOSED" else "doing" if "agent-works" in i["labels"] else "open" if "needs-person" in i["labels"] else ""
        if s:
            out.append({"id": i["card"], "state": s})
    return out


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if a[0] == "take":
        with open(a[1], encoding="utf-8") as fh:
            d = json.loads(fh.read().strip().splitlines()[-1])
        print("%d new issue(s). On the board: %d could go, %d are held back" % (take(d.get("tasks") or []), d.get("waiting", 0), sum((d.get("held") or {}).values())))
    elif a[0] == "pick":
        t = pick()
        if t:
            with open(a[1], "w", encoding="utf-8") as fh:
                json.dump(t, fh)
        print("next: %s" % (t["ticket"] if t else "nothing"))
    elif a[0] == "tell":
        with open(a[1], encoding="utf-8") as f1, open(a[2], encoding="utf-8") as f2:
            tell(json.load(f1), json.load(f2))
    elif a[0] == "state":
        with open(a[1], "w", encoding="utf-8") as fh:
            json.dump({"cards": state()}, fh)
    return 0


if __name__ == "__main__":
    sys.exit(main())

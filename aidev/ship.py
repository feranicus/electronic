"""ship.py of the agents - puts a finished change on a branch of its own. Called by the workflow after policy.py has looked again. Never main, never a merge.

    python -m aidev.ship TASK.json REPORT.json WORK
"""
import json
import os
import re
import shutil
import subprocess
import sys

from . import policy


def branch(task):
    return "agent/%s-%s" % (re.sub(r"[^A-Z0-9-]", "", task["ticket"]), re.sub(r"[^a-z0-9]+", "-", task["title"].lower()).strip("-")[:40].strip("-") or "task")


def main(argv=None, runner=subprocess.run):
    a = argv if argv is not None else sys.argv[1:]
    with open(a[0], encoding="utf-8") as f1, open(a[1], encoding="utf-8") as f2:
        task, rep = json.load(f1), json.load(f2)
    here, name = os.getcwd(), branch(task)
    went = sorted(policy.changes(here, a[2]))
    for p, (_old, new) in policy.changes(here, a[2]).items():
        if new is None or p.startswith("../"):
            raise SystemExit("a removed file never leaves")
        os.makedirs(os.path.dirname(os.path.join(here, p)) or ".", exist_ok=True)
        shutil.copyfile(os.path.join(a[2], p), os.path.join(here, p))
    env = dict(os.environ)
    repo, token = env.get("GITHUB_REPOSITORY", ""), env.get("GH_TOKEN", "")
    text = "%s: %s\n\n%s\n\nMade by an AI developer, issue #%s.\n%s" % (task["ticket"], task["title"][:120], str(rep.get("what") or "")[:1200], task["issue"], "\n".join("Look at: " + str(n) for n in rep.get("notes") or []))

    def git(*args, data=None):
        r = runner(["git"] + list(args), input=data, capture_output=True, timeout=180, env=dict(env, GIT_TERMINAL_PROMPT="0"))
        if r.returncode:
            raise SystemExit("git %s failed: %s" % (args[0], re.sub(re.escape(token) if token else r"$^", "***", (r.stderr or b"").decode("utf-8", "replace"))[-300:]))
    git("config", "user.name", "herkos-agent")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    git("switch", "-C", name)
    git("add", "--", *went)
    git("commit", "-F", "-", data=text.encode("utf-8"))
    # The token goes to git through a helper that reads the environment, never into the address or the arguments.
    git("-c", "credential.helper=!f() { echo username=x-access-token; echo \"password=$GH_TOKEN\"; }; f", "push", "--force", "https://github.com/%s.git" % repo, "HEAD:refs/heads/" + name)
    print("pushed %s" % name)
    return 0


if __name__ == "__main__":
    sys.exit(main())

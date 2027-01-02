#!/usr/bin/env python3
"""shipflow.py - the pull-request path to main, as a building block ship.py drives.

WHY THIS EXISTS, and why it is not optional any more.

GitHub's rules reference: required status checks must pass "before collaborators can make changes
to a branch targeted by your ruleset". A freshly pushed commit has NO check runs yet, so a required
check can never be satisfied by a DIRECT push - which is why every ship printed

    remote: Bypassed rule violations for refs/heads/main:
    remote: - Required status check "quality-and-secrets" is expected.

The operator is an admin and bypasses it. A collaborator cannot, so their first `python ship.py`
would run 1069 tests, deploy to staging, and then be REJECTED at the push - after the staging gate,
before the safe-point. That is not a configuration wrinkle; it is the flow being wrong for two
people.

AFTER THE MERGE this follows pipeline.yml to the end and approves production for the owner (follow, approve), and it
keeps the repository's own rules as code (governance): who may merge, who may deploy, who can read the server key.

THE SHAPE: branch -> push -> PR -> WAIT for the gate -> merge. main only ever receives commits a
green `quality-and-secrets` has already seen, for everybody, with no bypass and no admin exception.

WHAT THIS DELIBERATELY DOES NOT DO:
  * It does not deploy. Merging to main triggers pipeline.yml, which is the ONE automatic path to
    production. If this merged AND ship.py then deployed directly, that would re-create the exact
    two-paths-one-droplet defect the pipeline was built to remove.
  * It never merges on an UNKNOWN check state. Pending, missing, cancelled and errored are all "not
    green", and a probe that cannot see its subject must not answer (defect class 1).
  * It does not invent a second command. ship.py calls this; the operator still types one thing.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
from ci_key import REPO  # noqa: E402  one home
BASE = os.environ.get("SHIP_BASE_BRANCH", "main")
GATE = os.environ.get("SHIP_GATE_CHECK", "quality-and-secrets")

# A ship's whole round trip: the gate builds the toolchain image and runs 37 engine gates plus the
# unit suite. Measured locally at 3-6 minutes; 25 gives headroom for a cold layer cache without
# letting a wedged run hold the operator's terminal forever.
GATE_TIMEOUT_S = int(os.environ.get("SHIP_GATE_TIMEOUT_S", "1500"))
POLL_S = int(os.environ.get("SHIP_GATE_POLL_S", "15"))


# --------------------------------------------------------------------------- plumbing
def _git(*args, **kw):
    return subprocess.run(["git"] + list(args), cwd=HERE, text=True, capture_output=True,
                          encoding="utf-8", errors="replace", timeout=kw.get("timeout", 180))


def _gh(args, timeout=120, check=False):
    """One place that shells out to gh, so the failure message is written once."""
    if not shutil.which("gh"):
        sys.exit("[X] the GitHub CLI 'gh' is not installed, and the PR flow needs it.\n"
                 "    Install:  winget install GitHub.cli    then:  gh auth login")
    r = subprocess.run(["gh"] + args, cwd=HERE, text=True, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if check and r.returncode != 0:
        sys.exit("[X] gh %s failed: %s" % (" ".join(args[:2]), (r.stderr or r.stdout).strip()[:300]))
    return r


def slug(message, limit=28):
    s = re.sub(r"[^a-z0-9]+", "-", (message or "").lower()).strip("-")
    return (s[:limit].rstrip("-") or "change")


def branch_name(message, who=None, now=None):
    """ship/<user>-<stamp>-<slug>. The user is in the name because with two developers the first
    question about any branch is whose it is, and the stamp keeps a re-run from colliding with the
    branch its own previous attempt left behind."""
    who = who or os.environ.get("USER") or os.environ.get("USERNAME") or "dev"
    who = re.sub(r"[^A-Za-z0-9]+", "", who).lower() or "dev"
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now if now is not None else time.time()))
    return "ship/%s-%s-%s" % (who, stamp, slug(message))


# --------------------------------------------------------------------------- the gate verdict
def check_state(sha, runner=None):
    """(state, detail) for the required check on one commit.

    states: 'pass' | 'fail' | 'pending' | 'missing' | 'unknown'

    EVERYTHING THAT IS NOT GREEN IS NOT GREEN. 'missing' is its own state rather than being folded
    into pending, because "the gate has not started" and "the gate does not exist for this repo"
    look identical from here and only one of them is worth waiting for - so the caller gets to say
    so out loud instead of hanging on a check that will never arrive.
    """
    runner = runner or (lambda a: _gh(a))
    r = runner(["api", "repos/%s/commits/%s/check-runs" % (REPO, sha),
                "-H", "Accept: application/vnd.github+json"])
    if getattr(r, "returncode", 1) != 0:
        return "unknown", (getattr(r, "stderr", "") or getattr(r, "stdout", "") or "").strip()[:200]
    try:
        runs = json.loads(r.stdout or "{}").get("check_runs") or []
    except ValueError:
        return "unknown", "the check-runs response was not JSON"
    mine = [c for c in runs if c.get("name") == GATE]
    if not mine:
        return "missing", "no check run named %r on %s yet" % (GATE, sha[:12])
    # Newest first; a re-run supersedes its predecessor.
    mine.sort(key=lambda c: c.get("started_at") or "", reverse=True)
    c = mine[0]
    if c.get("status") != "completed":
        return "pending", "%s is %s" % (GATE, c.get("status"))
    concl = c.get("conclusion")
    if concl == "success":
        return "pass", c.get("html_url") or ""
    return "fail", "%s concluded %s  %s" % (GATE, concl, c.get("html_url") or "")


def wait_for_gate(sha, timeout_s=None, poll_s=None, runner=None, sleep=time.sleep, now=time.time):
    """Block until the gate is green. (ok, detail). Never returns ok on an unknown state."""
    timeout_s = GATE_TIMEOUT_S if timeout_s is None else timeout_s
    poll_s = POLL_S if poll_s is None else poll_s
    deadline = now() + timeout_s
    last = None
    while now() < deadline:
        state, detail = check_state(sha, runner)
        if state == "pass":
            return True, detail
        if state == "fail":
            return False, detail
        if detail != last:
            print("  gate: %s (%s)" % (state, detail))
            last = detail
        sleep(poll_s)
    return False, ("timed out after %ds waiting for %s on %s - the commit is pushed and the PR is "
                   "open, so re-run to pick it up where it stopped" % (timeout_s, GATE, sha[:12]))


# --------------------------------------------------------------------------- the flow
def current_sha():
    return (_git("rev-parse", "HEAD").stdout or "").strip()


def open_pr(branch, message, base=None):
    """Create the PR, or return the one that already exists for this branch. (number, url)."""
    base = base or BASE
    ex = _gh(["pr", "list", "--head", branch, "--state", "open",
              "--json", "number,url", "--repo", REPO])
    if ex.returncode == 0 and (ex.stdout or "").strip() not in ("", "[]"):
        try:
            d = json.loads(ex.stdout)[0]
            return d["number"], d["url"]
        except (ValueError, KeyError, IndexError):
            pass
    body = ("Opened by `python ship.py`.\n\n"
            "`main` is reached only through this path, because a required status check cannot be "
            "satisfied by a direct push: a fresh commit has no check runs yet. Merging triggers "
            "`pipeline.yml`, which is the one automatic path to production.\n")
    r = _gh(["pr", "create", "--repo", REPO, "--base", base, "--head", branch,
             "--title", message, "--body", body], check=True)
    url = (r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else ""
    num = _gh(["pr", "view", branch, "--repo", REPO, "--json", "number", "-q", ".number"])
    return ((num.stdout or "").strip() or "?"), url


def is_admin():
    """May this account change the repository's rules? Unknown is no: a developer's run then simply skips that part."""
    r = _gh(["api", "repos/%s" % REPO, "--jq", ".permissions.admin"])
    return r.returncode == 0 and (r.stdout or "").strip() == "true"


def merge_pr(number, method="squash"):
    """Merge, and DELETE the branch. (ok, detail).

    --squash keeps main linear, which is what makes `--rollback <tag>` mean one thing. The branch
    is deleted because a ship/ branch that outlives its merge is a stale pointer two developers
    will eventually both think is current.
    """
    cmd = ["pr", "merge", str(number), "--repo", REPO, "--%s" % method, "--delete-branch"]
    r = _gh(cmd, timeout=180)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    # GitHub's words are "the base branch policy prohibits the merge". They name no reason, so the reason is asked for.
    if r.returncode != 0 and "polic" in out.lower():
        ok, words = may_waive_review(number)
        if not ok:
            return False, words
        # Nobody can approve his own pull request. Every check is green at this point (run() saw to it); only the review
        # is waived, and GitHub writes that down. A developer's change still needs the owner's review.
        print("  merging the owner's own change without a second review (every check is green)")
        r = _gh(cmd + ["--admin"], timeout=180)
        out = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 0:
        return False, out[:300]
    return True, out[:200] or "merged"


def may_waive_review(number):
    """-> (ok, why not). Only the owner, only for his own change, never over somebody's "no" or open question."""
    d = _json(["pr", "view", str(number), "--repo", REPO, "--json", "author,reviewDecision"])
    me = _json(["api", "user"])
    if not d or not me:
        return False, "GitHub refused the merge and did not say why"
    if d.get("reviewDecision") == "CHANGES_REQUESTED":
        return False, "a reviewer asked for changes"
    if not is_admin() or (d.get("author") or {}).get("login") != me.get("login"):
        return False, "it waits for a review by the owner; run python ship.py again after that"
    owner, name = REPO.split("/")
    t = _json(["api", "graphql", "-f", "query=query{repository(owner:\"%s\",name:\"%s\"){pullRequest(number:%d){reviewThreads(first:100)"
               "{nodes{isResolved comments(first:1){nodes{author{login __typename}}}}}}}}" % (owner, name, int(number))])
    try:
        threads = t["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
        people = sorted({c["author"]["login"] for x in threads if not x["isResolved"] for c in x["comments"]["nodes"]
                         if c.get("author") and c["author"]["__typename"] != "Bot"})
    except (KeyError, TypeError):
        return False, "the open questions on the pull request could not be read"
    return (False, "open question by %s on the pull request" % ", ".join(people)) if people else (True, "")


def other_checks(sha, sleep=time.sleep, now=time.time, wait=900):
    """-> [(name, url)] of every OTHER check that said no, after all of them answered. 24 Dec 2026: the gate was green
    and CodeQL had 5 high findings; the ship did not look, and an owner's merge would have gone over them."""
    end, told = now() + wait, False
    while True:
        d = _json(["api", "repos/%s/commits/%s/check-runs?per_page=100" % (REPO, sha)])
        runs = [c for c in (d or {}).get("check_runs") or [] if c.get("name") != GATE]
        busy = [c["name"] for c in runs if c.get("status") != "completed"]
        # CodeQL's verdict is a check of its own that appears only after its analysis has ended.
        if any(c["name"].startswith("analyze (") for c in runs) and not any(c["name"] == "CodeQL" for c in runs):
            busy.append("CodeQL")
        if d is not None and not busy:
            return [(c["name"], c.get("html_url") or "") for c in runs if c.get("conclusion") not in ("success", "neutral", "skipped")]
        if now() >= end:
            return [("no answer from: " + (", ".join(sorted(set(busy))) or "GitHub"), "")]
        if not told:
            told = True
            print("  waiting for the other checks: %s" % (", ".join(sorted(set(busy))) or "?"))
        sleep(POLL_S)


def reasons(url):
    """What a red check says, with file and line. 28 Dec 2026: "[X] CodeQL" and a link named nothing, and the finding was one line."""
    n = url.rstrip("/").rsplit("/", 1)[-1]
    notes = _json(["api", "repos/%s/check-runs/%s/annotations" % (REPO, n)]) if n.isdigit() else None
    return ["%s:%s  %s" % (a.get("path"), a.get("start_line"), " ".join("{} {}".format(a.get("title") or "", a.get("message") or "").split())[:300])
            for a in (notes or [])[:10]]


def land():
    """Stand on main exactly as GitHub has it, and keep every file that was changed meanwhile. (ok, why not).

    31 Dec 2026: files were edited while release #44 was on its way. `git checkout main` refused, because the old local main
    differs in those files, nobody read the refusal, and the next run met its own release as "another developer pushed".
    After a squash merge GitHub's main has the same content as this branch, so going there directly touches no changed file."""
    f = _git("fetch", "origin", BASE)
    if f.returncode != 0:
        return False, "GitHub could not be reached: %s" % (f.stderr or "").strip()[:200]
    if _git("rev-parse", "--verify", "-q", "refs/heads/" + BASE).returncode == 0 and _git("merge-base", "--is-ancestor", BASE, "origin/" + BASE).returncode != 0:
        return False, "the local %s holds commits that GitHub does not have. They are not thrown away" % BASE
    c = _git("checkout", "-B", BASE, "origin/" + BASE)
    if c.returncode != 0:
        return False, (c.stderr or "").strip()[:600]
    return True, ""


def leave_merged_branch():
    """A ship/ branch whose pull request is merged is finished: go to main with the open work, never "resume" it. (ok, why not)."""
    cur = (_git("rev-parse", "--abbrev-ref", "HEAD").stdout or "").strip()
    if not cur.startswith("ship/"):
        return True, ""
    d = _json(["pr", "view", cur, "--repo", REPO, "--json", "state,headRefOid,number"])
    if not isinstance(d, dict) or d.get("state") != "MERGED":
        return True, ""                      # still open, or nobody knows: run() resumes it
    if d.get("headRefOid") != current_sha():
        return False, "pull request #%s is merged, but this branch has newer commits. They would be lost" % d.get("number")
    ok, why = land()
    if ok:
        print("  release #%s is finished: back on %s, with the files you changed since" % (d.get("number"), BASE))
    return ok, why


def run(message, dry=False):
    """branch -> push -> PR -> wait for the gate -> merge. (ok, info).

    RESUMABLE BY CONSTRUCTION. Every step is idempotent or already-done-is-fine: the branch is
    created from the current HEAD, the PR is reused if it exists, and the gate is re-read rather
    than remembered. A laptop that dies mid-flow is recovered by running the same command again.
    """
    info = {}
    if not dry:
        ok, why = leave_merged_branch()
        if not ok:
            return False, {"error": "the last release is finished, but this folder cannot go back to %s: %s" % (BASE, why)}
    base_before = (_git("rev-parse", "--abbrev-ref", "HEAD").stdout or "").strip()

    # RESUME, RATHER THAN BRANCH OFF A BRANCH.
    #
    # A red gate deliberately leaves the branch and the PR in place - they are the evidence. The
    # first version of this then tried to cut a NEW ship/ branch from the old one on the next run,
    # which is wrong twice over: it orphans the open PR, and the second branch carries the first
    # one's history. "Resumable by construction" was a claim with nothing asserting it, which is
    # the same defect as a check that cannot fail. Being on a ship/ branch now MEANS resume.
    cur = base_before
    resuming = cur.startswith("ship/")

    st = (_git("status", "--porcelain").stdout or "").strip()
    if not st and not resuming:
        ahead = (_git("rev-list", "--count", "origin/%s..HEAD" % BASE).stdout or "0").strip()
        if ahead in ("0", ""):
            print("  (nothing to ship: the tree is clean and %s is not ahead of origin)" % BASE)
            _git("fetch", "origin", BASE)
            return True, {"noop": True, "merge_sha": (_git("rev-parse", "origin/%s" % BASE).stdout or "").strip()}

    br = cur if resuming else branch_name(message)
    info["branch"] = br
    if dry:
        print("  DRY RUN: would %s %s, open a PR, wait for %s, then merge"
              % ("resume" if resuming else "branch", br, GATE))
        return True, info

    if resuming:
        print("  resume : %s (a previous run left it open; its PR is reused)" % br)
    else:
        print("  branch : %s" % br)
        r = _git("checkout", "-b", br)
        if r.returncode != 0:
            return False, {"error": "could not create %s: %s" % (br, (r.stderr or "").strip()[:200])}

    _git("add", "-A")
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=HERE).returncode != 0:
        c = _git("commit", "-m", message)
        if c.returncode != 0:
            return False, {"error": "commit failed: %s" % (c.stderr or "")[:200]}

    p = _git("push", "-u", "origin", br, timeout=300)
    if p.returncode != 0:
        return False, {"error": "push failed: %s" % (p.stderr or "")[:300]}
    sha = current_sha()
    info["sha"] = sha
    print("  pushed : %s" % sha[:12])

    num, url = open_pr(br, message)
    info["pr"], info["url"] = num, url
    print("  PR     : #%s  %s" % (num, url))

    print("  waiting for %s (all tests, on GitHub, 5 to 10 minutes)..." % GATE)
    ok, detail = wait_for_gate(sha)
    info["gate"] = detail
    if not ok:
        # LEAVE IT OPEN. The branch and the PR are the evidence, and deleting them would destroy
        # the only artefact that says what failed.
        return False, dict(info, error="gate not green: %s" % detail)
    print("  gate   : PASS")
    red = other_checks(sha)
    if red and os.environ.get("SHIP_ALLOW_CHECKS") != "1":
        for name, url_ in red:
            print("  [X] %s   %s" % (name, url_))
            for r in reasons(url_):
                print("      " + r)
        return False, dict(info, error="another check says no: %s. Looked at it and it is wrong? Dismiss it on GitHub, or SHIP_ALLOW_CHECKS=1"
                           % ", ".join(n for n, _ in red))
    print("  others : %s" % ("OVERRIDDEN by SHIP_ALLOW_CHECKS=1" if red else "PASS"))

    ok, detail = merge_pr(num)
    info["merge"] = detail
    if not ok:
        return False, dict(info, error="merge refused: %s" % detail)
    print("  merged : #%s (branch deleted)" % num)

    # Back to the base branch, fast-forwarded, so the next command starts where GitHub is.
    landed, why = land()
    if not landed:
        print("  [!] this PC is still on %s: %s" % (br, why))
    late = [ln.split(None, 1)[-1] for ln in (_git("status", "--porcelain").stdout or "").splitlines() if ln.strip()]
    if late:
        print("  [!] %d file(s) were changed here while the release was on its way. They are NOT in it, run ship.py again for them: %s" % (
            len(late), ", ".join(late[:5]) + (" ..." if len(late) > 5 else "")))
    # GitHub's own answer, not this PC's HEAD: another developer's merge may already be on top.
    v = _gh(["pr", "view", str(num), "--repo", REPO, "--json", "mergeCommit", "-q", ".mergeCommit.oid"])
    info["merge_sha"] = (v.stdout or "").strip() or (_git("rev-parse", "origin/%s" % BASE).stdout or "").strip()
    return True, info


# ------------------------------------------------------------------------- after the merge: follow the pipeline
PIPELINE = "pipeline.yml"
FOLLOW_S = int(os.environ.get("SHIP_FOLLOW_S", "7200"))


def _json(args):
    r = _gh(args)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout or "null")
    except ValueError:
        return None


def _write(path, method, body=None):
    """One GitHub API write, the body on stdin. (ok, words)"""
    r = subprocess.run(["gh", "api", "-X", method, path] + (["--input", "-"] if body is not None else []), cwd=HERE,
                       input=json.dumps(body) if body is not None else None, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    return r.returncode == 0, ((r.stderr or r.stdout) or "").strip()[:200]


# ------------------------------------------------------------------------- the owner's yes in a PRIVATE repository
# 1 Jan 2027. "Required reviewers" of an environment exist in public repositories and in GitHub Enterprise only. In a private repository on
# the Team or Pro plan GitHub drops the rule WITHOUT A WORD and every merge would go straight to production. So in a private repository the
# yes is a run of its own: `python ship.py` of an owner starts pipeline.yml with `yes=<image tag>`, and may_release() checks who and what.
def owners(path=None):
    """Who may release: the code owners of ship*.py. One home, .github/CODEOWNERS."""
    with open(path or os.path.join(HERE, ".github", "CODEOWNERS"), encoding="utf-8") as fh:
        for ln in fh:
            f = ln.split("#")[0].split()
            if f and f[0] == "/ship*.py":
                return [x.lstrip("@").lower() for x in f[1:]]
    return []


def may_release(event, env=None):
    """-> (go, words). event = the JSON GitHub gives to the job. Unknown is never a yes."""
    env = env if env is not None else os.environ
    private = (event.get("repository") or {}).get("private")
    if private is False:
        return True, "public repository: the environment 'production' asked the owner"
    if private is None:
        return False, "GitHub did not say if this repository is private"
    inp = event.get("inputs") or {}
    tag = str(inp.get("yes") or inp.get("tag") or "")
    who = str(env.get("GITHUB_TRIGGERING_ACTOR") or "").lower()
    if env.get("GITHUB_EVENT_NAME") != "workflow_dispatch" or not tag:
        return False, "tested and ready. Production waits for the owner: python ship.py"
    if env.get("GITHUB_REF") != "refs/heads/%s" % BASE:
        return False, "a yes counts on %s only" % BASE
    if who not in owners():
        return False, "%s may not release. Owners: %s" % (who or "nobody", ", ".join(owners()))
    if inp.get("tag"):
        return True, "%s goes back to %s" % (who, tag)
    sha = str(env.get("GITHUB_SHA") or "")
    if not re.fullmatch(r"[0-9a-f]{12}", tag) or not sha.startswith(tag):
        return False, "the yes is for %s, main is at %s: an old yes deploys nothing" % (tag[:12], sha[:12])
    runs = (_json(["api", "repos/%s/actions/workflows/%s/runs?head_sha=%s&per_page=30" % (REPO, PIPELINE, sha)]) or {}).get("workflow_runs") or []
    for r in runs:
        jobs = (_json(["api", "repos/%s/actions/runs/%s/jobs?per_page=50" % (REPO, r["id"])]) or {}).get("jobs") or []
        if any(j.get("name") == "test platform + reboot" and j.get("conclusion") == "success" for j in jobs):
            return True, "%s said yes, the test platform passed in run %s" % (who, r["id"])
    return False, "no run of this commit passed the test platform"


def say_yes(sha):
    """The owner's yes for a tested commit of a private repository. -> True when the release run was started"""
    me = ((_json(["api", "user"]) or {}).get("login") or "").lower()
    if me not in owners():
        return False
    ok, words = _write("repos/%s/actions/workflows/%s/dispatches" % (REPO, PIPELINE), "POST", {"ref": BASE, "inputs": {"yes": sha[:12]}})
    if not ok:
        print("  [!] the yes was not accepted: %s" % words)
    return ok


def approve(run_id):
    """Say yes to production for THIS run, when this account is the reviewer. Whoever runs `python ship.py` as the owner
    asked for exactly this commit to go live, and staging has passed at this point. -> True, False (not the reviewer)"""
    todo = _json(["api", "repos/%s/actions/runs/%s/pending_deployments" % (REPO, run_id)]) or []
    mine = [d["environment"]["id"] for d in todo if d.get("current_user_can_approve")]
    if not mine:
        return False
    ok, words = _write("repos/%s/actions/runs/%s/pending_deployments" % (REPO, run_id), "POST",
                       {"environment_ids": mine, "state": "approved", "comment": "python ship.py, after the test platform said GO"})
    if not ok:
        print("  [!] the approval was not accepted: %s" % words)
    return ok


LIVE_NOT_CLEAN = 3      # production runs the new version, something after it failed


def _after_notes(jobs):
    """What the aftercare wants repaired. Its job is green, so without this line nobody would know."""
    job = next((j for j in jobs if j["name"].startswith("aftercare") and j.get("id")), None)
    got = _json(["api", "repos/%s/check-runs/%s/annotations" % (REPO, job["id"])]) if job else []
    return [n["message"] for n in got if n.get("title") == "aftercare"] if isinstance(got, list) else []


def follow(sha, sleep=time.sleep, now=time.time):
    """Print every stage of the pipeline for one commit until production answers. 0 live, 1 failed, 2 unknown,
    LIVE_NOT_CLEAN."""
    t0, told, asked, started, queued, watched, said = now(), {}, False, False, {}, False, 0
    print("\n  GitHub now deploys %s. Closing this window stops nothing; `python ship.py` picks it up again." % sha[:7])
    while now() - t0 < FOLLOW_S:
        runs = (_json(["api", "repos/%s/actions/workflows/%s/runs?head_sha=%s&per_page=5" % (REPO, PIPELINE, sha)]) or {}).get("workflow_runs")
        run = (runs or [None])[0]
        if said and run and run["id"] == said:              # the release run is not listed yet
            sleep(10)
            continue
        stale = run and run["status"] == "completed" and run["conclusion"] != "success" and not watched
        if (runs == [] and now() - t0 > 90 or stale) and not started:
            # Nothing ran for this commit, or it failed before: one new run, once.
            ok, words = _write("repos/%s/actions/workflows/%s/dispatches" % (REPO, PIPELINE), "POST", {"ref": BASE})
            print("  no good run for this commit yet - started one%s" % ("" if ok else ": " + words))
            started = True
            sleep(20)
            continue
        if not run or (stale and started):
            sleep(10)
            continue
        watched = True
        jobs = (_json(["api", "repos/%s/actions/runs/%s/jobs?per_page=50" % (REPO, run["id"])]) or {}).get("jobs") or []
        for j in jobs:
            state = j.get("conclusion") or j.get("status")
            if told.get(j["name"]) != state and state not in ("queued", "pending"):
                told[j["name"]] = state
                print("  [%4dm] %-46s %s" % ((now() - t0) // 60, j["name"][:46], state), flush=True)
            # 24 Dec 2026: the test platform waited 15 minutes and this window said nothing.
            if state in ("queued", "pending") and now() - queued.setdefault(j["name"], now()) > 120:
                queued[j["name"]] = float("inf")
                print("  [%4dm] %-46s waits in GitHub's queue (one job at a time on the servers)" % ((now() - t0) // 60, j["name"][:46]), flush=True)
        if run["status"] == "waiting" and not asked:
            asked = True
            print("  production: %s" % ("approved" if approve(run["id"]) else "waits for the owner's approval: %s" % run["html_url"]))
        if run["status"] == "completed":
            if run["conclusion"] == "success" and not any(j["name"].startswith("production") and j.get("conclusion") == "success" for j in jobs) \
                    and (_json(["api", "repos/%s" % REPO]) or {}).get("private") is True:
                # Private repository: this run tested, the release is a run of its own (may_release).
                if said:
                    print("\n  [X] the release run ended without a deploy: %s" % run["html_url"])
                    return 1
                if not say_yes(sha):
                    print("\n  READY, not live. %s is tested. An owner (%s) runs python ship.py." % (sha[:7], ", ".join(owners())))
                    return 0
                print("  production: the owner said yes, the release starts")
                said, told, queued = run["id"], {}, {}
                sleep(20)
                continue
            if run["conclusion"] == "success":
                print("\n  LIVE. %s is on production, checked there, and the aftercare is done (%dm)." % (sha[:7], (now() - t0) // 60))
                for note in _after_notes(jobs):
                    print("  [!] %s" % note)
                return 0
            print("\n  [X] the pipeline ended with: %s   %s" % (run["conclusion"], run["html_url"]))
            for j in jobs:
                for st in j.get("steps") or []:
                    if st.get("conclusion") == "failure":
                        print("      %s: %s" % (j["name"], st["name"]))
            live = next((j for j in jobs if j["name"].startswith("production")), {})
            print("      Production: %s" % {"success": "the new version IS live; what failed came after it",
                                            "failure": "went back to the version before, or was never touched - the step above says which"}.get(
                                                live.get("conclusion"), "not touched"))
            return LIVE_NOT_CLEAN if live.get("conclusion") == "success" else 1
        sleep(POLL_S)
    print("  [!] still running after %d minutes: run python ship.py again to pick it up" % (FOLLOW_S // 60))
    return 2


# --------------------------------------------------------------------------- the rules of the repository, as code
def protection(collaborators):
    """What main demands. One person cannot review himself; from the second developer on, a review is needed."""
    team = collaborators > 1
    return {"required_status_checks": {"strict": False, "checks": [{"context": GATE}]},
            "enforce_admins": False,                        # the owner's emergency road (--direct) stays open
            "required_pull_request_reviews": {"required_approving_review_count": 1 if team else 0,
                                              "require_code_owner_reviews": team, "dismiss_stale_reviews": True},
            "restrictions": None, "allow_force_pushes": False, "allow_deletions": False,
            "required_conversation_resolution": team}


def _protection_now(d):
    """GitHub's answer in the shape of protection(), to compare like with like."""
    rev = d.get("required_pull_request_reviews")
    return None if rev is None else {
        "required_status_checks": {"strict": (d.get("required_status_checks") or {}).get("strict", False),
                                   "checks": [{"context": c} for c in (d.get("required_status_checks") or {}).get("contexts") or []]},
        "enforce_admins": (d.get("enforce_admins") or {}).get("enabled", False),
        "required_pull_request_reviews": {k: rev.get(k, 0 if k.startswith("required") else False) for k in
                                          ("required_approving_review_count", "require_code_owner_reviews", "dismiss_stale_reviews")},
        "restrictions": d.get("restrictions"), "allow_force_pushes": (d.get("allow_force_pushes") or {}).get("enabled", False),
        "allow_deletions": (d.get("allow_deletions") or {}).get("enabled", False),
        "required_conversation_resolution": (d.get("required_conversation_resolution") or {}).get("enabled", False)}


def governance():
    """The repository's rules, applied from here by the owner's own run and only where they differ:
      main           a pull request and a green gate; from two people on also a review, code owners for the critical paths
      production     waits for the owner, and only a commit on main can ask
      droplets       holds the server key. Only main may use it, so a developer's branch never sees it"""
    import ci_key
    changed = []

    def put(what, path, method, body):
        ok, words = _write(path, method, body)
        changed.append(what)
        print("  %s rules: %s%s" % ("[ok]" if ok else "[!] ", what, "" if ok else " - NOT set: " + words))
        return ok
    people = _json(["api", "repos/%s/collaborators?per_page=100" % REPO])
    if people is None:
        print("  [!] rules: the list of collaborators could not be read - nothing changed")
        return changed
    # Said on every ship: who can change this repository. A name nobody expects is the finding.
    print("  people with access: %s" % ", ".join(sorted(p.get("login", "?") for p in people)))
    want = protection(len(people))
    if _protection_now(_json(["api", "repos/%s/branches/%s/protection" % (REPO, BASE)]) or {}) != want:
        put("main needs a pull request and a green gate" + (", and a review" if len(people) > 1 else ""),
            "repos/%s/branches/%s/protection" % (REPO, BASE), "PUT", want)
    envs = {e["name"]: e for e in (_json(["api", "repos/%s/environments" % REPO]) or {}).get("environments") or []}
    only_main = {"protected_branches": True, "custom_branch_policies": False}
    me = _json(["api", "user"]) or {}
    private = (_json(["api", "repos/%s" % REPO]) or {}).get("private")
    print("  repository: %s, %s" % (REPO, "private, the owner's yes is a run of its own" if private else "PUBLIC: everybody can read the code" if private is False else "private or public could not be read"))
    for name in ("production", ci_key.ENV, AGENTS_ENV):
        have = envs.get(name) or {}
        reviewers = [{"type": r["type"], "id": r["reviewer"]["id"]} for rule in have.get("protection_rules") or []
                     if rule.get("type") == "required_reviewers" for r in rule.get("reviewers") or []]
        if name == "production" and not private and not reviewers and me.get("id"):
            reviewers = [{"type": "User", "id": me["id"]}]
            have = {}
        if have.get("deployment_branch_policy") != only_main:
            put("%s: only from main%s" % (name, ", after the owner's yes" if reviewers else ""),
                "repos/%s/environments/%s" % (REPO, name), "PUT",
                {"deployment_branch_policy": only_main, "reviewers": (reviewers or None) if not private else None})
    have = ci_key.secret_names(env=ci_key.ENV) or set()
    if ci_key.SECRET not in have:
        # Proven on both servers before it is written: nobody can read it back afterwards.
        key = ci_key.find_key()
        usable = bool(key) and ci_key.check(key)
        ok, answer = ci_key.push(key, env=ci_key.ENV) if usable else (False, "")
        changed.append("server key")
        print("  %s rules: the server key lives in 'droplets'%s" % ("[ok]" if ok else "[!] ", "" if ok else
              " - NOT set: " + (ci_key.why(answer) if usable else "no key here that GitHub could use. This ship goes on with the "
                                "old copy; python ship.py --fix-ci-key repairs it")))
    if "DO_API_TOKEN" not in have:
        import cost_report
        tok, _src = cost_report._do_token(allow_remote=False)
        if tok:
            ok, answer = ci_key.push_value("DO_API_TOKEN", tok, env=ci_key.ENV)
            changed.append("billing token")
            print("  %s rules: the billing token lives in 'droplets'%s" % ("[ok]" if ok else "[!] ", "" if ok else " - NOT set: " + ci_key.why(answer)))
    changed += agent_keys(ci_key)
    if not changed:
        print("  rules: main, production and the server key are protected as written in shipflow.py")
    return changed


#: The AI developers (aidev/, .github/workflows/agents.yml). Their room holds the key for the models and nothing that reaches a server.
AGENTS_ENV = "agents"


def agent_keys(ci_key, folder=None):
    """The key for the models goes into the agents' own room, once, from this PC. The server key must never stand there: that is checked each time."""
    have = ci_key.secret_names(env=AGENTS_ENV)
    if have is None:
        print("  [!] rules: the room of the AI developers could not be read - nothing changed")
        return []
    if ci_key.SECRET in have:
        r = _gh(["secret", "delete", ci_key.SECRET, "--env", AGENTS_ENV, "--repo", REPO])
        print("  %s rules: the server key stood in the room of the AI developers and was taken out" % ("[ok]" if r.returncode == 0 else "[X] NOT done -"))
        return ["server key out of agents"]
    vals, done = {}, []
    try:
        with open(os.path.join(folder or HERE, "assess-bot", ".env"), encoding="utf-8") as fh:
            vals = {k.strip(): v.strip().strip('"\'') for k, _s, v in (ln.partition("=") for ln in fh if "=" in ln and not ln.lstrip().startswith("#"))}
    except OSError:
        pass
    # A changed key has to arrive there too, and GitHub never shows what it holds: so the day of the file is remembered here, nothing of the key itself.
    mark = os.path.join(folder or HERE, ".git", "agents_keys")
    try:
        day = str(os.path.getmtime(os.path.join(folder or HERE, "assess-bot", ".env")))
    except OSError:
        day = ""
    try:
        with open(mark, encoding="utf-8") as fh:
            same = fh.read() == day
    except OSError:
        same = False
    good = True
    for name, v in (("DO_INFERENCE_KEY", vals.get("OPENAI_API_KEY") or vals.get("DO_INFERENCE_KEY")), ("JEV_API_KEY", vals.get("JEV_API_KEY"))):
        if v and (name not in have or not same):
            good = ci_key.push_value(name, v, env=AGENTS_ENV)[0] and good
            done.append(name)
    if done:
        print("  %s rules: the room of the AI developers holds the key for the models, only main may use it" % "[ok]" if good else "  [!] rules: the key for the models could not be put into the room of the AI developers")
        if good:
            try:
                with open(mark, "w", encoding="utf-8") as fh:
                    fh.write(day)
            except OSError:
                pass
    if "DO_INFERENCE_KEY" not in have and not done:
        print("  [!] AI developers: no key for the models on this PC (assess-bot/.env), so they can not work yet")
    return done


def open_agent_prs(call=None, most=3):
    """A change that an AI developer has finished lies on a branch agent/... Here it becomes a pull request, in the name of the person whose PC this is. So no robot needs the right
    to open or approve one, and the gate and CodeQL start as for everybody. Nothing is merged here. -> how many are new"""
    call = call or _gh
    r = call(["api", "repos/%s/git/matching-refs/heads/agent/" % REPO, "--jq", ".[].ref"])
    if r.returncode != 0:
        print("  AI DEVELOPERS: GitHub did not answer")
        return 0
    names = [x.strip()[len("refs/heads/"):] for x in (r.stdout or "").splitlines() if x.strip().startswith("refs/heads/agent/")]
    p = call(["pr", "list", "--repo", REPO, "--state", "all", "--limit", "200", "--json", "number,headRefName,state,url,title"])
    try:
        prs = json.loads(p.stdout or "[]") if p.returncode == 0 else None
    except ValueError:
        prs = None
    if prs is None:
        print("  AI DEVELOPERS: the pull requests could not be read")
        return 0
    known, waiting, new = {x["headRefName"] for x in prs}, [x for x in prs if x["state"] == "OPEN" and x["headRefName"].startswith("agent/")], 0
    for b in names:
        if b in known or len(waiting) + new >= most:
            continue
        c = call(["api", "repos/%s/commits/%s" % (REPO, b), "--jq", ".commit.message"])
        words = (c.stdout or "").strip()
        if c.returncode != 0 or not words:
            continue
        d = call(["pr", "create", "--repo", REPO, "--base", BASE, "--head", b, "--title", words.splitlines()[0][:200],
                  "--body", words + "\n\nAn AI developer wrote this. It passed our rules (aidev/policy.py), its tests, a second model and the whole gate. Please read it before you merge."])
        new += d.returncode == 0
    if names or waiting:
        print("  AI DEVELOPERS: %d new pull request(s), %d wait for your eyes%s" % (new, len(waiting) + new, "".join("\n    #%s %s  %s" % (x["number"], x["title"][:80], x["url"]) for x in waiting)))
    return new


def isolate_keys():
    """After a run that deployed WITH the environment's key: take the copies every branch could read out of the
    repository. Never before such a run, and never while a job still reads the repository's copy."""
    import ci_key
    repo, env = ci_key.secret_names(), ci_key.secret_names(env=ci_key.ENV)
    if repo is None or env is None or ci_key.jobs_without_environment():
        return []
    gone = []
    for label, name in (("the server key", ci_key.SECRET), ("the billing token", "DO_API_TOKEN")):
        if name in repo and name in env:
            r = _gh(["secret", "delete", name, "--repo", REPO])
            gone += [name] if r.returncode == 0 else []
            print("  %s rules: %s is no longer readable by other branches" % ("[ok]" if r.returncode == 0 else "[!] NOT done -", label))
    return gone


# ------------------------------------------------------------------------- from public to private
def go_private(ask=input):
    """python ship.py --go-private. Looks first, changes the visibility only after a typed yes, then applies the rules again."""
    r = _json(["api", "repos/%s" % REPO]) or {}
    if "private" not in r:
        print("  [X] %s could not be read. gh auth login first" % REPO)
        return 2
    if r["private"]:
        print("  %s is private already" % REPO)
        governance()
        return 0
    if not (r.get("permissions") or {}).get("admin"):
        print("  [X] only an owner can do this")
        return 2
    kind = (r.get("owner") or {}).get("type")
    plan = ((_json(["api", "orgs/%s" % r["owner"]["login"]]) if kind == "Organization" else _json(["api", "user"])) or {}).get("plan") or {}
    name = str(plan.get("name") or "").lower()
    print("  owner %s (%s), plan: %s" % (r["owner"]["login"], kind, name or "could not be read"))
    if name in ("", "free"):
        print("  [X] On the free plan a private repository loses branch protection, code owners and the locked server key. Buy the plan first:\n"
              "      company:  https://github.com/organizations/plan   GitHub Team\n      person:   https://github.com/settings/billing/plans   GitHub Pro")
        return 2
    forks = _json(["api", "repos/%s/forks?per_page=100" % REPO])
    print("  copies by other people (forks): %s. A copy stays public, also afterwards" % ("could not be read" if forks is None else len(forks)))
    busy = (_json(["api", "repos/%s/actions/workflows/%s/runs?per_page=5" % (REPO, PIPELINE)]) or {}).get("workflow_runs")
    if busy is None or any(x.get("status") != "completed" for x in busy):
        print("  [X] a release is running, or that could not be read. Again when it is finished")
        return 2
    print("  What changes: the code is no longer public. CodeQL and the signature of GitHub end (not part of the plan), our own checks stay.\n"
          "  The owner's yes moves into the pipeline. Minutes of GitHub's machines are counted from now on.")
    if ask("  Type PRIVATE to go on: ").strip() != "PRIVATE":
        print("  nothing changed")
        return 1
    ok, words = _write("repos/%s" % REPO, "PATCH", {"private": True})
    now_ = (_json(["api", "repos/%s" % REPO]) or {}).get("private")
    if not ok or now_ is not True:
        print("  [X] not changed: %s" % (words if not ok else "GitHub still says public"))
        return 2
    print("  [ok] private, read back from GitHub")
    governance()
    who = r["owner"]["login"]
    base = "https://github.com/%s/%s/packages" % (("orgs" if kind == "Organization" else "users"), who)
    print("  ONE THING BY HAND: the finished images hold our code too, and GitHub has no command for them. Open %s,\n"
          "  for colt-web, colttechbot and cassandra: Package settings, Change visibility, Private. The servers sign in with a key already." % base)
    return 0


def add_developer(login):
    """Invite one developer, then apply the rules again: from two people on a change needs a review."""
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", login or ""):
        print("  [X] %r is not a GitHub user name" % login)
        return 2
    if not is_admin():
        print("  [X] only the owner of %s can invite" % REPO)
        return 2
    ok, words = _write("repos/%s/collaborators/%s" % (REPO, login), "PUT", {"permission": "push"})
    if not ok:
        print("  [X] not invited: %s" % words)
        return 2
    print("  invited: %s. GitHub sends the mail; the rules below apply once it is accepted and on your next ship." % login)
    governance()
    print("  What the new developer does: docs/CONTRIBUTING.md (clone, gh auth login, python ship.py). No server key, no secrets.")
    return 0


def main():
    ap = argparse.ArgumentParser(description="open a gated PR to %s and merge it when green" % BASE)
    ap.add_argument("-m", "--message", default="ship: update")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--may-release", action="store_true", help="(pipeline) is this run allowed to touch production?")
    a = ap.parse_args()
    if a.may_release:
        try:
            with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
                go, words = may_release(json.load(fh))
        except (OSError, KeyError, ValueError) as e:
            go, words = False, "the event could not be read: %s" % type(e).__name__
        print("  %s: %s" % ("GO" if go else "NOT YET", words))
        with open(os.environ.get("GITHUB_OUTPUT") or os.devnull, "a", encoding="utf-8") as fh:
            fh.write("go=%s\n" % ("true" if go else "false"))
        return 0
    ok, info = run(a.message, dry=a.dry_run)
    if not ok:
        print("\n[X] %s" % info.get("error", "the PR flow did not complete"))
        if info.get("url"):
            print("    The PR is open and the work is safe: %s" % info["url"])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

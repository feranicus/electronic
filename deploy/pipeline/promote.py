"""promote - put one scanned image set on production, prove it, and go back by itself when it does not work.

A BUILDING BLOCK: pipeline.yml runs `python ship.py --promote TAG`. Under the deploy lock:

  1. the images that run now are kept as colt-rollback/<name>:previous, with their compose files
  2. colt-web, then the bots, from GHCR: the bytes that were scanned and that ran on the test platform
  3. ship.do_verify() on the live site
  4. anything wrong: the kept images start again and are checked, and the job fails with both facts

An approval can be old. On 23 Dec 2026 a run from the day before was still waiting for one: pressing "approve" would
have put yesterday's version over today's. newest() refuses that.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IMAGES = {"colt-web": "colt-web", "colt-assessbot": "colttechbot", "colt-cassandra": "cassandra"}   # container -> image name
KEEP = "colt-rollback"

REMEMBER = "\n".join(["set -e", "cd /opt/colt-stack", "mkdir -p .previous"] + [
    "id=$(docker inspect -f '{{.Image}}' %s 2>/dev/null || true); [ -z \"$id\" ] || docker tag \"$id\" %s/%s:previous" % (c, KEEP, i)
    for c, i in IMAGES.items()] + [
    "for f in docker-compose.web.yml docker-compose.ghcr.yml; do [ ! -f $f ] || cp -p $f .previous/$f; done",
    "docker images --format '{{.Repository}}:{{.Tag}}' | grep '^%s/' | sort" % KEEP, "echo KEPT_OK"])

BACK = "\n".join(["set -e", "cd /opt/colt-stack",
    "export WEB_IMAGE=%s/colt-web WEB_TAG=previous IMAGE_OWNER=%s IMAGE_TAG=previous" % (KEEP, KEEP),
    "w=.previous/docker-compose.web.yml; [ -f $w ] || w=docker-compose.web.yml",
    "g=.previous/docker-compose.ghcr.yml; [ -f $g ] || g=docker-compose.ghcr.yml",
    "docker compose -p colt-stack --project-directory /opt/colt-stack -f $w up -d --no-build --pull never --force-recreate web",
    "docker compose -p colt-stack --project-directory /opt/colt-stack -f $g up -d --no-build --pull never "
    "--no-deps --force-recreate colttechbot cassandra",
    "for i in $(seq 1 24); do code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8090/api/me || true); "
    "[ \"$code\" = 401 ] && break; sleep 5; done",
    "echo \"app answers $code\"", "[ \"$code\" = 401 ] && echo BACK_OK"])


def newest(run=subprocess.run):
    """-> (True | False, words). Unknown is not a yes."""
    def out(*a):
        r = run(["git"] + list(a), cwd=ROOT, capture_output=True, text=True, timeout=60)
        return (r.stdout or "").split()[0] if r.returncode == 0 and (r.stdout or "").strip() else ""
    here, main = out("rev-parse", "HEAD"), out("ls-remote", "origin", "refs/heads/main")
    if not here or not main:
        return False, "it could not be read which commit is the newest"
    return here == main, "this is commit %s, main is at %s" % (here[:7], main[:7])


def go(tag, owner, verify, ssh, rollback=False, run=subprocess.run, lock=None):
    """-> 0 live, 1 went back, 2 not started, 3 broken and the way back failed too."""
    if not rollback:
        ok, words = newest(run)
        if not ok:
            print("  [X] NOT DEPLOYED: %s. A newer version exists; approve that one." % words)
            return 2
    if lock is None:
        sys.path.insert(0, ROOT)
        import teamlock
        lock = teamlock.held("production deploy")
    if not lock.__enter__():
        return 2
    try:
        kept = ssh(REMEMBER, timeout=120)
        if "KEPT_OK" not in kept:
            print("  [X] NOT DEPLOYED: the running version could not be kept, so there would be no way back.")
            return 2
        env = dict(os.environ, WEB_IMAGE="%s/colt-web" % owner)
        steps = [("web", [sys.executable, "deploy_web_direct.py", "--ghcr", tag]),
                 ("bots", [sys.executable, "deploy.py", "--ghcr", tag, "--image-owner", owner, "--yes"])]
        broken = next((n for n, cmd in steps if run(cmd, cwd=ROOT, env=env).returncode != 0), "")
        if not broken:
            try:
                broken = "" if verify() else "verify"
            except SystemExit as e:                    # do_verify stops the process when a model id is unknown
                broken = "verify (%s)" % str(e)[:120]
        if not broken:
            print("  LIVE: %s" % tag)
            return 0
        print("  [X] %s failed - going back to the version that ran before" % broken)
        back = "BACK_OK" in ssh(BACK, timeout=400)
        print("  %s" % ("the previous version runs again and answers" if back else
                        "[X] THE WAY BACK FAILED TOO. Run on the operator's PC: python ship.py --rollback"))
        return 1 if back else 3
    finally:
        lock.__exit__(None, None, None)

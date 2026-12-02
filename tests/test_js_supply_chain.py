"""test_js_supply_chain.py — the JS half of "a package name on a RUN line is a version nobody
wrote down", and the file shapes the React2Keys payload went looking for.

WHY THIS EXISTS (1 Dec 2026). The operator read that React2Keys (CVE-2025-55182, "React2Shell")
had exploited React Server Components on 19,000 Next.js hosts to steal 50,000 credentials, and
asked whether it affects us because we use React. It does not: every project here is React 18.3.1
on Vite, the RCE is in `react-server-dom-*` on React 19.0.0-19.2.0, and nothing in the tree imports
RSC or Next.js. That is asserted below, because "we checked once" is not a control.

Looking properly turned up two things that ARE ours, neither of them the CVE:

  1. FIVE images ran `npm install pptxgenjs@^4` while Dockerfile.ci pinned pptxgenjs 4.0.1 from a
     COMMITTED lockfile. The quality gate therefore rendered every deck with 4.0.1 and the
     internet-facing image rendered them with whatever `^4` meant on the day its layer was built,
     then cached that answer. This is the identical class the repo already paid for with pip in run
     #12 (certifi 2026.7.22 in colttechbot, 2026.10.19 in colt-web, same commit) - the rule was
     written down for Python and never applied to npm. assess-bot/Dockerfile had the rule in a
     comment TWO LINES BELOW its own violation.
  2. Nothing asserted that an `.env` cannot be served. The RCE was only the door; what React2Keys
     actually DID was read `.env`, `.git`, cloud credential files and SSH keys - and that payload
     needs no CVE, only one reachable file. main.py's SPA catch-all serves ANY file that exists
     under dist/, and Vite copies public/ into dist/ verbatim, so a dotfile dropped in public/
     ships and is served. shipped_shell.mjs read the CONTENT of .js/.css/.html/.json files and so
     could not see a file named `.env` at all - a different question, previously unasked.

Both are guarded here. The sets are DERIVED (class 35) so a sixth image or a new secret shape
cannot be added without this test seeing it, and the Dockerfile text is stripped of comments
before being searched, because a check in this repo has matched its own explanatory prose five
separate times (class 4) - and would have again here, since the fix's comment quotes the string it
forbids.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _dockerfiles():
    """Every Dockerfile in the repo, DERIVED by walking it — never a hand-written list."""
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs
                   if d not in ("node_modules", ".git", "venv", ".venv", "dist", "__pycache__")]
        for f in files:
            if f == "Dockerfile" or f.startswith("Dockerfile."):
                out.append(os.path.join(base, f))
    return sorted(out)


def _code(path):
    """Dockerfile text with comments removed.

    CLASS 4, SIXTH TIME. The fix in webapp/Dockerfile explains itself with the sentence "This used
    to read `npm install pptxgenjs@^4`", so a naive grep for that string finds the comment that
    forbids it and reports the defect as still present. Measured: without this strip the test below
    fails on the very commit that fixes the problem.
    """
    raw = open(path, "rb").read().decode("utf-8", "replace")
    return "\n".join(l for l in raw.split("\n") if not l.lstrip().startswith("#"))


# --------------------------------------------------------------- 1. no unpinned npm in any image

# `npm install <name>` installs whatever the registry serves now. `npm install` with no package
# name resolves every range in package.json the same way. Only `npm ci` is bound to a lockfile.
_NAMED = re.compile(r"npm\s+install\s+(?!-)[a-zA-Z@]")
_BARE = re.compile(r"npm\s+install\b(?!\s+[a-zA-Z@])")


@pytest.mark.parametrize("dockerfile", _dockerfiles(), ids=lambda p: os.path.relpath(p, ROOT))
def test_no_image_installs_an_npm_package_by_name(dockerfile):
    """A version nobody wrote down. Five images did this with pptxgenjs@^4."""
    rel = os.path.relpath(dockerfile, ROOT).replace(os.sep, "/")
    if rel.startswith("jobhuntwow-app/") or rel.startswith("jobhuntwow.com/"):
        pytest.skip("sibling project, gitignored here and shipped by its own ship.py (class 33)")
    hits = [l.strip() for l in _code(dockerfile).split("\n") if _NAMED.search(l)]
    assert not hits, (
        "%s installs an npm package BY NAME, so the version is whatever the registry served when "
        "that layer was built and the cache then freezes it. Copy the committed package.json + "
        "package-lock.json and run `npm ci` instead (see Dockerfile.ci). Offending line(s): %s"
        % (rel, hits))


@pytest.mark.parametrize("dockerfile", _dockerfiles(), ids=lambda p: os.path.relpath(p, ROOT))
def test_no_image_resolves_a_dependency_tree_without_a_lockfile(dockerfile):
    """`npm install` with no package name still re-resolves every caret in package.json."""
    rel = os.path.relpath(dockerfile, ROOT).replace(os.sep, "/")
    if rel.startswith("jobhuntwow-app/") or rel.startswith("jobhuntwow.com/"):
        pytest.skip("sibling project, gitignored here and shipped by its own ship.py (class 33)")
    hits = [l.strip() for l in _code(dockerfile).split("\n") if _BARE.search(l)]
    assert not hits, (
        "%s runs a bare `npm install`, which resolves every version range afresh inside the image "
        "and can rewrite the lockfile there. Use `npm ci` so the image is built from the committed "
        "tree the quality gate tested. Offending line(s): %s" % (rel, hits))


def test_the_pin_is_the_engines_own_committed_lockfile():
    """ONE HOME. The gate and every shipping image must install from the SAME two files, or we are
    back to two trees that merely look alike."""
    lock = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "package-lock.json")
    pkg = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "package.json")
    assert os.path.exists(lock) and os.path.exists(pkg), "the engine's manifest is missing"
    d = json.load(open(lock, encoding="utf-8"))
    pinned = (d.get("packages") or {}).get("node_modules/pptxgenjs", {}).get("version")
    assert pinned, "the lockfile does not pin pptxgenjs at all"
    assert re.fullmatch(r"\d+\.\d+\.\d+", pinned), (
        "pptxgenjs is pinned to %r, which is a range and not a version" % pinned)

    # Every image that provides NODE_PATH for the deck builders must copy that lockfile. DERIVED
    # from the Dockerfiles themselves (class 35): the question is "which images give node a module
    # path", not "which images did I remember".
    for p in _dockerfiles():
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        if rel.startswith(("jobhuntwow-app/", "jobhuntwow.com/")):
            continue
        code = _code(p)
        if "NODE_PATH=/opt/node/node_modules" not in code:
            continue
        assert "shodan-assessment/package-lock.json" in code, (
            "%s sets NODE_PATH for the deck builders but never copies the engine's lockfile, so "
            "whatever it installed there is unpinned" % rel)
        assert "npm ci" in code, "%s does not install from the lockfile it copies" % rel


# ------------------------------------------------- 2. React2Shell: the exposure, asserted not assumed

def _frontend_locks():
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs
                   if d not in ("node_modules", ".git", "venv", ".venv", "dist", "__pycache__")]
        if "package-lock.json" in files:
            out.append(os.path.join(base, "package-lock.json"))
    return sorted(out)


# CVE-2025-55182 (React2Shell): unauthenticated RCE in React Server Components.
# Affected: react-server-dom-webpack / -parcel / -turbopack on React 19.0.0-19.2.0; downstream,
# Next.js 15.x/16.x App Router, react-router 7 RSC, waku, @parcel/rsc, @vitejs/plugin-rsc, rwsdk.
# Fixed in 19.0.1 / 19.1.2 / 19.2.1. Not affected: Pages Router, Next 13/14 stable, Edge Runtime.
_RSC_PACKAGES = ("react-server-dom-webpack", "react-server-dom-parcel", "react-server-dom-turbopack",
                 "@vitejs/plugin-rsc", "@parcel/rsc", "waku", "rwsdk", "next")


@pytest.mark.parametrize("lockfile", _frontend_locks(), ids=lambda p: os.path.relpath(p, ROOT))
def test_no_lockfile_pulls_in_react_server_components(lockfile):
    """THE ARCHITECTURAL ANSWER, and the durable one: we are not exposed because we do not run RSC,
    not merely because today's React is 18. A lockfile that acquires any of these — directly or
    transitively — puts us in scope and must be a deliberate, reviewed decision."""
    d = json.load(open(lockfile, encoding="utf-8"))
    names = {k.split("node_modules/")[-1] for k in (d.get("packages") or {})}
    bad = sorted(names & set(_RSC_PACKAGES))
    assert not bad, (
        "%s now depends on %s. React Server Components / Next.js is the attack surface of "
        "CVE-2025-55182 (React2Shell, exploited in the wild Nov 2026: 19,000 hosts, 50,000 "
        "credentials). If this is intended, React must be >= 19.2.1 and this test updated "
        "deliberately." % (os.path.relpath(lockfile, ROOT), bad))


@pytest.mark.parametrize("lockfile", _frontend_locks(), ids=lambda p: os.path.relpath(p, ROOT))
def test_react_is_not_in_the_react2shell_window(lockfile):
    """The VERSION answer, which is the one that goes stale — hence the architectural test above.
    19.0.0-19.2.0 are vulnerable; 19.0.1 / 19.1.2 / 19.2.1 are the fixes."""
    d = json.load(open(lockfile, encoding="utf-8"))
    v = ((d.get("packages") or {}).get("node_modules/react") or {}).get("version")
    if not v:
        pytest.skip("no react in this tree")
    major, minor, patch = (int(x) for x in v.split(".")[:3])
    if major != 19:
        return                                   # 18.x is outside the window entirely
    vulnerable = {(19, 0, 0), (19, 1, 0), (19, 1, 1), (19, 2, 0)}
    assert (major, minor, patch) not in vulnerable, (
        "%s pins react %s, which is inside the React2Shell window. Fixes: 19.0.1, 19.1.2, 19.2.1."
        % (os.path.relpath(lockfile, ROOT), v))


def test_nothing_in_the_tree_uses_a_server_component():
    """Source, not just manifests. A `"use server"` directive or a next/* import would mean React
    is being EXECUTED on a server, which is the precondition for the whole bug class."""
    offenders = []
    pat = re.compile(r'^\s*["\']use server["\']|from\s+["\']next/|require\(["\']next/'
                     r'|react-server-dom')
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs
                   if d not in ("node_modules", ".git", "venv", ".venv", "dist", "__pycache__",
                                "jobhuntwow-app", "jobhuntwow.com")]
        for f in files:
            if not f.endswith((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")):
                continue
            p = os.path.join(base, f)
            try:
                s = open(p, "rb").read().decode("utf-8", "replace")
            except OSError:
                continue
            if pat.search(s):
                offenders.append(os.path.relpath(p, ROOT))
    assert not offenders, (
        "React Server Components / Next.js appear in source: %s. That is the CVE-2025-55182 "
        "surface; it must be a deliberate decision with a patched React." % offenders)


# ------------------------------------------------- 3. the payload's targets must not be servable

def test_the_shipped_bundle_gate_refuses_secret_shaped_files():
    """BEHAVIOUR AND WIRING (class 9). The catch-all in main.py serves any file under dist/, so the
    control is shipped_shell.mjs refusing to let such a file into dist/ in the first place — and it
    only works if the image actually runs it."""
    gate = os.path.join(ROOT, "webapp", "frontend", "tools", "shipped_shell.mjs")
    src = open(gate, encoding="utf-8").read()
    assert "SECRET_SHAPES" in src, "the secret-file-shape check is gone from the shipped-shell gate"

    # RUN IT, do not grep it. The first version of this test asserted the literal string
    # "_sa.json" and failed on the correct implementation, which spells it `_sa\.json$` — class 4,
    # asserting a string the subject merely contains rather than the property. Executing the gate
    # against a throwaway dist/ measures the property itself, and costs nothing.
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not on PATH; the image and the CI gate both have it")
    with tempfile.TemporaryDirectory() as tmp:
        dist = os.path.join(tmp, "dist")
        os.makedirs(os.path.join(dist, ".well-known"))
        # A dist/ minimal enough to satisfy the gate's OTHER four checks, so a failure below is
        # about secret shapes and nothing else (class 13: defeat the other guards on the path).
        with open(os.path.join(dist, "index.html"), "w", encoding="utf-8") as fh:
            fh.write('<!doctype html><html><head><title>t</title>'
                     '<meta name="description" content="d">'
                     '<meta property="og:title" content="t">'
                     '<script type="application/ld+json">{}</script></head><body></body></html>')
        with open(os.path.join(dist, ".well-known", "security.txt"), "w", encoding="utf-8") as fh:
            fh.write("Contact: mailto:security@s4biz.io\n")

        def run_gate():
            return subprocess.run([node, os.path.join("tools", "shipped_shell.mjs")], cwd=tmp,
                                  capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=120)

        os.makedirs(os.path.join(tmp, "tools"))
        shutil.copy(gate, os.path.join(tmp, "tools", "shipped_shell.mjs"))

        # PROVE THE FIXTURE FIRST (class 12/14): a clean dist/ with a published .well-known must
        # PASS, or every planted file below would score as "caught" for the wrong reason.
        base = run_gate()
        assert base.returncode == 0, (
            "the baseline dist/ already fails, so nothing below proves anything:\n%s\n%s"
            % (base.stdout, base.stderr))

        for rel, label in [(".env", "an environment file"),
                           (".env.production.local", "an environment file nobody enumerated"),
                           (".git/HEAD", "a git directory"),
                           (".htaccess", "a dotfile the list never named"),
                           ("id_rsa", "an SSH private key"),
                           ("gmail_sa.json", "a service-account key"),
                           ("docker-compose.yml", "a deploy file"),
                           ("app.key", "a key file")]:
            target = os.path.join(dist, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as fh:
                fh.write("x\n")
            r = run_gate()
            os.remove(target)
            assert r.returncode == 1, (
                "dist/%s (%s) did NOT fail the gate, yet the SPA catch-all would serve it. "
                "exit=%s\n%s%s" % (rel, label, r.returncode, r.stdout, r.stderr))
    # It must RUN, in the image, or it is a file nobody executes (class 2 / class 9).
    dockerfile = _code(os.path.join(ROOT, "webapp", "Dockerfile"))
    assert "shipped_shell.mjs" in dockerfile, (
        "webapp/Dockerfile no longer runs the shipped-shell gate, so nothing measures what the "
        "world can read")
    # ...and it must run AFTER the build, or it measures an empty or stale dist/.
    assert dockerfile.index("npm run build") < dockerfile.index("shipped_shell.mjs"), (
        "the shipped-shell gate runs BEFORE `npm run build`, so it measures the previous dist/")


def test_the_live_audit_sweeps_the_payloads_paths():
    """authz_audit.py is already wired into ship.py, so this is the one home for 'what does the
    internet get when it asks'. The API sweep was there; the file sweep was not."""
    src = open(os.path.join(ROOT, "authz_audit.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    assert "SECRET_SWEEP" in code, "the secret-path sweep is gone"
    for p in ("/.env", "/.git/config", "/.aws/credentials", "/gmail_sa.json"):
        assert '"%s"' % p in code, "the sweep no longer asks for %s" % p
    # DEFINED is not SWEPT. The list has to reach the probe loop.
    assert "+ SECRET_SWEEP" in code or "SECRET_SWEEP +" in code, (
        "SECRET_SWEEP is defined but never added to the probed paths — a list nobody asks for")

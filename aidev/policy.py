"""policy.py - what an AI developer may change. Code decides this, never a model, and never the working copy: the rules are read from the clean checkout of main.

The agent proposes, this file and the tests check, a person merges. An agent that may change the rules, the release road, the keys or its own limits would be a door, so none of these
files can be in its change. His law of 1 January 2027 is in here too: nothing is removed without his yes.

    python -m aidev.policy BASE WORK        prints each reason and ends with 1 when the change may not leave
"""
import ast
import fnmatch
import os
import re
import sys

MOST_FILES, MOST_LINES = 12, 900
# beside the critical paths of .github/CODEOWNERS, which are read from there (one home)
CLOSED = ("aidev/*", "deploy/*", "*.env", "*.env.*", "*requirements*.txt", "*package.json", "*package-lock.json", "*docker-compose*", "*Dockerfile*", ".git*", ".dockerignore", "*CLAUDE.md", "rca-reports/*", "release-logs/*",
          "webapp/backend/app/taskgate.py", "webapp/backend/app/crmgate.py", "webapp/backend/app/shield*.py", "webapp/backend/app/settings.py", "webapp/backend/app/devtasks.py", "webapp/backend/app/perseus_client.py",
          "tests/conftest.py", "docs/architecture/*", "*.pem", "*.key", "momtasks.py", "tasks.py", "crm.py", "recover.py", "caddyguard.py", "cvewatch.py", "authz_audit.py", "ci_gate_report.py")
SKIP = {".git", "node_modules", "__pycache__", ".pytest_cache", "dist", ".ruff_cache"}
SECRET = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:sk|ghp|gho|ghs|github_pat|dop_v1|xox[bap])[-_][A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b")
RISK = re.compile(r"(?<![.\w])(eval|exec|__import__)\s*\(|os\.(system|popen)\s*\(|shell\s*=\s*True|pickle\.loads?\s*\(|verify\s*=\s*False|dangerouslySetInnerHTML")


def closed(base):
    """The patterns of CODEOWNERS and the list above."""
    out = list(CLOSED)
    try:
        with open(os.path.join(base, ".github", "CODEOWNERS"), encoding="utf-8") as fh:
            for ln in fh:
                p = ln.split("#")[0].split()
                if p:
                    out.append(p[0].lstrip("/") + ("*" if p[0].endswith("/") else ""))
    except OSError:
        out.append("*")                                        # no rules readable = nothing may be changed
    return out


def files(root):
    out = {}
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for n in names:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            if os.path.islink(p):
                out[rel] = b"LINK " + os.readlink(p).encode()
            else:
                with open(p, "rb") as fh:
                    out[rel] = fh.read().replace(b"\r\n", b"\n")
    return out


def changes(base, work):
    """-> {path: (before or None, after or None)}"""
    a, b = files(base), files(work)
    return {p: (a.get(p), b.get(p)) for p in sorted(set(a) | set(b)) if a.get(p) != b.get(p)}


def _tests(src):
    """{name of a test: how many checks are in it}"""
    try:
        t = ast.parse(src)
    except (SyntaxError, ValueError):
        return {}
    return {n.name: sum(isinstance(x, ast.Assert) for x in ast.walk(n)) + sum(isinstance(x, ast.Attribute) and x.attr == "raises" for x in ast.walk(n)) for n in ast.walk(t) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")}


def _imports(src):
    try:
        t = ast.parse(src)
    except (SyntaxError, ValueError):
        return set()
    return {(a.name if isinstance(n, ast.Import) else n.module or "").split(".")[0] for n in ast.walk(t) if isinstance(n, (ast.Import, ast.ImportFrom)) and not getattr(n, "level", 0) for a in n.names} - {""}


def check(base, work, kind="feat"):
    """-> (reasons why this change may not leave, notes for the person who reads it)"""
    ch, no, notes, shut = changes(base, work), [], [], closed(base)
    if not ch:
        return ["nothing was changed"], []
    if len(ch) > MOST_FILES:
        no.append("%d files, at most %d. Make the change smaller" % (len(ch), MOST_FILES))
    lines = 0
    known = set(sys.stdlib_module_names)
    for p, b in files(base).items():
        if p.endswith(".py"):
            known |= _imports(b) | {p.rsplit("/", 1)[-1][:-3]} | set(p.split("/")[:-1])          # our own folders are no foreign package
    for p, (old, new) in ch.items():
        if new is None:
            no.append("%s was removed. Nothing is removed without the owner's yes" % p)
            continue
        if any(fnmatch.fnmatch(p, s) for s in shut):
            no.append("%s belongs to the rules, the release road or the keys. An agent may not change it" % p)
        if new.startswith(b"LINK ") or (b"\0" in new and not (old and b"\0" in old)):
            no.append("%s is a link or a binary file" % p)
            continue
        o, n = (old or b"").decode("utf-8", "replace"), new.decode("utf-8", "replace")
        was, now = o.split("\n"), n.split("\n")
        fresh = [x for x in now if x not in set(was)]
        lines += len(fresh) + len([x for x in was if x not in set(now)])
        add = "\n".join(fresh)
        if SECRET.search(add):
            no.append("%s holds something like a key" % p)
        if RISK.search(add):
            no.append("%s uses a dangerous call: %s" % (p, RISK.search(add).group(0).strip()))
        hosts = sorted({h.lower() for h in re.findall(r"https?://([\w.-]+)", add)} - {h.lower() for h in re.findall(r"https?://([\w.-]+)", o)})
        if hosts:
            notes.append("%s names a new address: %s" % (p, ", ".join(hosts[:5])))
        if p.endswith(".py"):
            try:
                ast.parse(n)
            except SyntaxError as e:
                no.append("%s line %s can not be read by Python: %s" % (p, e.lineno, e.msg))
            strange = _imports(n) - known - {q.rsplit("/", 1)[-1][:-3] for q, (_a, b) in ch.items() if b and q.endswith(".py")}
            if strange:
                no.append("%s needs a package we do not have: %s. New packages are a decision of a person" % (p, ", ".join(sorted(strange))))
        if p.startswith("tests/") and p.endswith(".py") and old is not None:
            a, b = _tests(o), _tests(n)
            lost = [t for t in a if t not in b]
            weak = [t for t in a if t in b and b[t] < a[t]]
            if lost or weak:
                no.append("%s: a test was %s: %s. A red test is answered in the code" % (p, "taken out" if lost else "made weaker", ", ".join((lost + weak)[:4])))
            if re.search(r"pytest\.(skip|mark\.(skip|xfail))|importorskip", add):
                no.append("%s: a test is skipped" % p)
    if lines > MOST_LINES:
        no.append("%d changed lines, at most %d. Make the change smaller" % (lines, MOST_LINES))
    if kind not in ("docs",) and not any(p.startswith("tests/test_") and p.endswith(".py") and new is not None for p, (_o, new) in ch.items()):
        no.append("no test. Add one in tests/ that is red without the change")
    return no, notes


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    no, notes = check(a[0], a[1], a[2] if len(a) > 2 else "feat")
    print("\n".join(["NO   " + x for x in no] + ["NOTE " + x for x in notes]) or "the change may leave")
    return 1 if no else 0


if __name__ == "__main__":
    sys.exit(main())

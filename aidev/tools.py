"""tools.py - the hands of the AI developer. A closed list: what is not here, the agent can not do.

It works in a copy of the repository. It can look, search, change, create and run tests. It has no shell, no network and no key. Tests run in the container of our gate: no network,
no rights, limits for memory, processes and time, the copy mounted read-only. So code that a model wrote never runs beside a key.
"""
import fnmatch
import os
import re
import subprocess

from . import policy

IMAGE = os.environ.get("AGENT_IMAGE", "colt-gates:ci")
BIG = 400_000


class Refused(Exception):
    """A tool says no. The words go back to the agent, they are its feedback."""


class Workspace:
    def __init__(self, base, work, runner=subprocess.run):
        self.base, self.work, self.runner, self.shut = base, os.path.realpath(work), runner, policy.closed(base)

    def _p(self, path, write=False):
        rel = str(path or "").strip().replace("\\", "/").lstrip("/")
        p = os.path.realpath(os.path.join(self.work, rel))
        if not (p == self.work or p.startswith(self.work + os.sep)) or any(x in rel.split("/") for x in policy.SKIP) or re.search(r"(^|/)\.env|\.(pem|key)$", rel):
            raise Refused("%s is outside of your workspace" % rel[:120])
        if write and any(fnmatch.fnmatch(rel, s) for s in self.shut):
            raise Refused("%s is closed for agents. Solve the task without it, or call give_back" % rel)
        return p, rel

    def _read(self, p):
        if not os.path.isfile(p) or os.path.getsize(p) > BIG:
            raise Refused("no readable file there")
        with open(p, encoding="utf-8", errors="replace", newline="") as fh:
            return fh.read()

    def list(self, path=".", **_k):
        p, rel = self._p(path)
        if not os.path.isdir(p):
            raise Refused("%s is no folder" % rel)
        return "\n".join(sorted(n + ("/" if os.path.isdir(os.path.join(p, n)) else "") for n in os.listdir(p) if n not in policy.SKIP)[:300])

    def search(self, pattern="", glob="*", **_k):
        """Lines with this text (or simple pattern) in files that fit glob."""
        try:
            rx = re.compile(pattern[:200])
        except re.error:
            rx = re.compile(re.escape(pattern[:200]))
        out = []
        for d, dirs, names in os.walk(self.work):
            dirs[:] = sorted(x for x in dirs if x not in policy.SKIP and x != "versions")
            for n in sorted(names):
                rel = os.path.relpath(os.path.join(d, n), self.work).replace(os.sep, "/")
                if not (fnmatch.fnmatch(rel, glob) or fnmatch.fnmatch(n, glob)) or os.path.getsize(os.path.join(d, n)) > BIG or re.search(r"(^|/)\.env", rel):
                    continue
                with open(os.path.join(d, n), encoding="utf-8", errors="replace") as fh:
                    for i, ln in enumerate(fh, 1):
                        if len(ln) < 2000 and rx.search(ln):
                            out.append("%s:%d: %s" % (rel, i, ln.strip()[:200]))
                            if len(out) >= 60:
                                return "\n".join(out) + "\n(more, make the search narrower)"
        return "\n".join(out) or "nothing found"

    def read(self, path="", start=1, lines=220, **_k):
        p, rel = self._p(path)
        t = self._read(p).replace("\r\n", "\n").split("\n")
        s, n = max(1, int(start or 1)), min(400, max(1, int(lines or 220)))
        return "%s, %d lines\n" % (rel, len(t)) + "\n".join("%5d  %s" % (i, x[:400]) for i, x in enumerate(t[s - 1:s - 1 + n], s))

    def edit(self, path="", old="", new="", **_k):
        """Replaces a text that stands exactly once."""
        p, rel = self._p(path, True)
        t = self._read(p)
        crlf = "\r\n" in t
        t, old, new = t.replace("\r\n", "\n"), str(old).replace("\r\n", "\n"), str(new).replace("\r\n", "\n")
        n = t.count(old) if old else 0
        if n != 1:
            raise Refused("the old text stands %d times in %s, it must stand exactly once. Read the file and take more lines around it" % (n, rel))
        t = t.replace(old, new)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(t.replace("\n", "\r\n") if crlf else t)
        return "changed %s" % rel

    def create(self, path="", text="", **_k):
        p, rel = self._p(path, True)
        if os.path.exists(p):
            raise Refused("%s exists, use edit" % rel)
        if "/" not in rel and rel.endswith(".py"):
            raise Refused("no new program in the main folder. Put it into an existing module or package")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(str(text))
        return "created %s, %d lines" % (rel, str(text).count("\n") + 1)

    def _box(self, command, seconds):
        cmd = ["docker", "run", "--rm", "--network", "none", "--user", "10001:10001", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "5g", "--pids-limit", "1024",
               "-v", self.work + ":/src:ro", "-e", "SHIP_GATES_OFFLINE=1", "-e", "PYTHONIOENCODING=utf-8", IMAGE, "sh", "-ec", 'cp -a /src/. "$GATE_WORKDIR"/ && cd "$GATE_WORKDIR" && ' + command]
        try:
            r = self.runner(cmd, capture_output=True, timeout=seconds)
        except subprocess.TimeoutExpired:
            return 124, "the tests did not end within %d seconds" % seconds
        return r.returncode, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")

    def test(self, files=(), **_k):
        """Runs test files. Without names: those that speak of the changed files."""
        names = [f for f in ([files] if isinstance(files, str) else files or []) if re.fullmatch(r"tests/test_\w+\.py", str(f))] or self.near()
        names = [n for n in names if os.path.isfile(os.path.join(self.work, n))][:12]
        if not names:
            raise Refused("there is no such test file")
        rc, out = self._box("python -m pytest -q -x " + " ".join(names), 600)
        return ("GREEN " if rc == 0 else "RED ") + " ".join(names) + "\n" + out[-5000:]

    def near(self):
        ch = policy.changes(self.base, self.work)
        words = {p.rsplit("/", 1)[-1].rsplit(".", 1)[0] for p in ch} - {"__init__", "main", "README"}
        out = [p for p in ch if p.startswith("tests/test_")]
        for n in sorted(os.listdir(os.path.join(self.work, "tests"))):
            if n.startswith("test_") and n.endswith(".py") and "tests/" + n not in out:
                with open(os.path.join(self.work, "tests", n), encoding="utf-8", errors="replace") as fh:
                    t = fh.read()
                if any(re.search(r"\b%s\b" % re.escape(w), t) for w in words):
                    out.append("tests/" + n)
        return out[:12]

    def gate(self):
        """The whole gate, the same command as on GitHub."""
        rc, out = self._box("python ship.py --test", 1500)
        bad = [ln for ln in out.splitlines() if re.search(r"FAILED|\[X\]|Error\b|assert ", ln)]
        return rc == 0, "\n".join(bad[-40:])[-5000:] or out[-3000:]


SAY = """list {"path"}                      names in a folder
search {"pattern","glob"}          lines with this text, glob like "*.py" or "webapp/backend/app/*.py"
read {"path","start","lines"}      a part of a file with line numbers, at most 400 lines
edit {"path","old","new"}          replaces a text that stands EXACTLY ONCE in the file
create {"path","text"}             a new file, whole text
test {"files":["tests/test_x.py"]} runs tests, without names those near your change
done {"what","proof"}              the task is finished and its test is green
give_back {"why"}                  you can not do it with these tools, or it needs a decision of a person"""
NAMES = ("list", "search", "read", "edit", "create", "test")

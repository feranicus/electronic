"""fits.py - do the files of this release fit together? One second, no server, no package needed. Runs on the PC BEFORE the push.

2 Jan 2027, release #56: a new file asked its neighbour for a name, and the neighbour had gone up in its old version. Every test had been run in a work copy where
both were new. GitHub found it after minutes, as "a route served content to an anonymous caller". Now each name that one of our files takes from another one is
looked up in the file that really lies in the folder, without running anything.
"""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TREES = (("webapp", "backend", "app"), ("hermes-skills", "shodan-assessment", "scripts"), ("perseus",), ("aidev",))


def _names(tree):
    """(every name a module has after loading, True when it can have more than we can see)"""
    out, more = set(), False
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
            more = more or n.name == "__getattr__"
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                more = more or a.name == "*"
                out.add((a.asname or a.name).split(".")[0])
    return out, more


def check(root=ROOT, trees=TREES):
    """-> ["file:line takes NAME from FILE, and it is not there"]"""
    faults = []
    for parts in trees:
        mods = {}
        for d, dirs, files in os.walk(os.path.join(root, *parts)):
            dirs[:] = [x for x in dirs if x not in ("__pycache__", "node_modules") and not x.startswith(".")]      # a .venv holds the files of others
            for p in (os.path.join(d, f) for f in files if f.endswith(".py")):
                try:
                    with open(p, "rb") as fh:
                        mods[p] = ast.parse(fh.read())
                except SyntaxError as e:
                    faults.append("%s:%s can not be read: %s" % (os.path.relpath(p, root), e.lineno, e.msg))
        known = {p: _names(t) for p, t in mods.items()}

        def find(folder, dotted, mods=mods):
            p = os.path.join(folder, *dotted.split(".")) if dotted else folder
            return next((c for c in (p + ".py", os.path.join(p, "__init__.py")) if c in mods), "")
        for p, tree in mods.items():
            for n in (x for x in ast.walk(tree) if isinstance(x, ast.ImportFrom)):
                folder = os.path.dirname(p)
                if not n.level and os.path.join(folder, "__init__.py") in mods:          # inside a package "from logging import x" means Python's own, not a neighbour
                    continue
                for _ in range(max(0, n.level - 1)):
                    folder = os.path.dirname(folder)
                here, target = "%s:%d" % (os.path.relpath(p, root), n.lineno), find(folder, n.module or "")
                if not target:
                    if n.level and not os.path.isdir(os.path.join(folder, *(n.module or "").split("."))):
                        faults.append("%s needs %s, and this file is not there" % (here, n.module))
                    continue
                have, more = known[target]
                pack = os.path.dirname(target) if target.endswith("__init__.py") else ""
                for a in n.names:
                    if a.name != "*" and a.name not in have and not more and not (pack and (find(pack, a.name) or os.path.isdir(os.path.join(pack, a.name)))):
                        faults.append("%s takes %s from %s, and it is not there" % (here, a.name, os.path.relpath(target, root)))
    return faults


if __name__ == "__main__":
    bad = check()
    print("\n".join(bad) or "  all files fit together")
    raise SystemExit(1 if bad else 0)

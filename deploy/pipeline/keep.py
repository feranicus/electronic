#!/usr/bin/env python3
"""keep.py - NOTHING LEAVES OUR PRODUCTS WITHOUT JEV'S OWN YES. The law in code.

On 1 January 2027 two data sources (RIPEstat, PeeringDB) were taken out because their terms were read as a problem. Nobody had asked him. He decides what leaves a
product, also when the reason is good. So every release compares what is there with the list of what was there:

    keep.json       everything a customer, a colleague or a report can notice: routes, pages, menu entries, data sources, kinds of findings, engine parts, languages,
                    workflows, timers, tests. It only grows. ship.py adds what is new (record)
    removed.json    what he allowed to go: the item, his own words, the day. Written only after he said yes to exactly this item

Something missing without his yes: the gate is red, the release stops. The repair is to bring it back, or to ask him. Never to edit the list.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
KEEP, GONE = os.path.join(HERE, "keep.json"), os.path.join(HERE, "removed.json")
SKIP = re.compile(r"(^|/)(node_modules|dist|\.git|versions|__pycache__|tests|docs|jobhuntwow-app|preview|archive|release-logs|rca-reports|shodan-out)(/|$)")
ENG = "hermes-skills/shodan-assessment/scripts/"


def files(root):
    out = {}
    for d, dirs, names in os.walk(root):
        rel = os.path.relpath(d, root).replace(os.sep, "/")
        rel = "" if rel == "." else rel + "/"
        dirs[:] = [x for x in dirs if not SKIP.search(rel + x)]
        for n in names:
            p = rel + n
            if p.endswith((".py", ".js", ".jsx", ".yml", ".json")) and not n.startswith("test_") and p.startswith((ENG, "webapp/", "assess-bot/", "cassandra-bot/", "perseus/", "deploy/", "patchwatch/", ".github/workflows/")):
                try:
                    with open(os.path.join(d, n), encoding="utf-8", errors="replace") as fh:
                        out[p] = fh.read()
                except OSError:
                    continue
    for n in sorted(os.listdir(os.path.join(root, "tests"))) if os.path.isdir(os.path.join(root, "tests")) else []:
        if re.fullmatch(r"test_\w+\.py", n):
            with open(os.path.join(root, "tests", n), encoding="utf-8", errors="replace") as fh:
                out["tests/" + n] = fh.read()
    return out


def _code(t):
    return "\n".join(ln for ln in t.splitlines() if not ln.lstrip().startswith(("#", "//", "*")))


def _said(raw):
    """The strings a Python file works with. Stories in docstrings are no data source."""
    import ast
    try:
        tree = ast.parse(raw)
    except SyntaxError:
        return raw
    story = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return "\n".join(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in story)


def inventory(fs):
    """{kind: {items}}. PURE"""
    k = {x: set() for x in ("route", "page", "menu", "source", "finding", "engine", "report", "language", "workflow", "timer", "test")}
    for p, raw in fs.items():
        if p.startswith("tests/"):
            k["test"] |= {p[6:] + "::" + d for d in re.findall(r"(?m)^\s*(?:async )?def (test_\w+)", raw) or ["*"]}
            continue
        if p.startswith("deploy/pipeline/keep"):
            continue
        t = _code(raw)
        if p.startswith("webapp/backend/app/") and p.endswith(".py"):
            pre = (re.findall(r'APIRouter\(prefix="([^"]*)"', t) or [""])[0]
            for m, path in re.findall(r'@(?:app|r|router)\.(get|post|put|patch|delete)\(\s*"([^"]*)"', t):
                k["route"].add("%s %s%s" % (m.upper(), pre, path))
        if p.startswith("webapp/frontend/src/") and p.endswith(".jsx"):
            k["page"] |= set(re.findall(r'<Route\s+path="([^"]+)"', t))
            if p.endswith("Sidebar.jsx"):
                k["menu"] |= set(re.findall(r'\["(/app[^"]*)"', t))
        if p.endswith((".py", ".js")) and not p.startswith("webapp/frontend/"):
            k["source"] |= {h.lower() for h in re.findall(r"https?://([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+)", _said(raw) if p.endswith(".py") else t) if not re.search(r"(?i)(^|\.)(example(\.\w+)?|test|invalid|local)$|^[\d.]+$|(^|\.)w3\.org$|schemas\.", h)}
        if p == ENG + "shodan_recon.py":
            m = re.search(r"(?ms)^TEMPLATES\s*=\s*\{(.*?)^\}", t)
            k["finding"] |= set(re.findall(r'(?m)^ {1,4}"([a-z0-9_]+)"\s*:\s*\(', m.group(1))) if m else set()
        if p.startswith(ENG) and re.fullmatch(r"[\w-]+\.(py|js)", p[len(ENG):]):
            (k["report"] if p[len(ENG):].startswith("build_") else k["engine"]).add(p[len(ENG):])
        m = re.fullmatch(r"(?:webapp/frontend/src/locales|%si18n)/([a-z]{2})\.(js|json)" % re.escape(ENG), p)
        if m:
            k["language"].add(("screen " if m.group(2) == "js" else "report ") + m.group(1))
        if p.startswith(".github/workflows/"):
            k["workflow"].add(os.path.basename(p))
        k["timer"] |= set(re.findall(r"/etc/systemd/system/([a-z0-9-]+)\.timer", t))
    return k


def _load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except OSError:
        return {}


def missing(now, kept, gone):
    """["kind: item"] that were there, are not there, and have no yes. PURE"""
    ok = {(g.get("kind"), g.get("item")) for g in gone if len(str(g.get("his_words") or "")) >= 3 and re.match(r"20\d\d-\d\d-\d\d$", str(g.get("day") or ""))}
    out = ["%s: %s" % (kind, i) for kind, items in sorted(kept.items()) if kind != "test" for i in items if i not in now.get(kind, set()) and (kind, i) not in ok]
    # A single test may be renamed or rewritten. A whole file may not vanish, and not be written over by another one: on 2 January 2027 a new file took the name of an old one and seven tests were gone.
    have = {}
    for i in kept.get("test") or []:
        have.setdefault(i.split("::")[0], set()).add(i)
    return out + ["test: %s (all %d tests in it)" % (f, len(names)) for f, names in sorted(have.items()) if not names & set(now.get("test") or ()) and ("test", f) not in ok]


def check(root=ROOT):
    return missing(inventory(files(root)), _load(KEEP), _load(GONE).get("removed") or [])


def record(root=ROOT):
    """Adds what is new. Takes nothing away. -> how many"""
    kept, now, n = _load(KEEP), inventory(files(root)), 0
    for kind, items in now.items():
        new = items - set(kept.get(kind) or [])
        n += len(new)
        kept[kind] = sorted(set(kept.get(kind) or []) | items)
    if n:
        with open(KEEP + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(kept, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(KEEP + ".tmp", KEEP)
    return n


if __name__ == "__main__":
    bad = check(sys.argv[1] if len(sys.argv) > 1 else ROOT)
    print("\n".join("  GONE WITHOUT HIS YES  " + b for b in bad) or "  nothing is missing")
    sys.exit(1 if bad else 0)

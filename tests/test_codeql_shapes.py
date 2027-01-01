"""Three rules of CodeQL, said here before the push.

1 Jan 2027, pull request 48: our gate was green, CodeQL said no seven times, and the release stopped. It was the fifth stop of this kind
(24, 28, 30, 31 December). CodeQL exists only on GitHub, so each rule that stopped us gets a small reader here. test_log_names.py is the
first one. KNOWN holds older places that GitHub did not stop: a number may only go down."""
import ast
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = re.compile(r"(?i)([a-z]*:?//)?\.?([a-z0-9-]+\.)+(com|org|net|io|ai|de|edu|gov|uk|eu|dev|app)(:\d+)?/?")
KNOWN = {
    "hermes-skills/shodan-assessment/scripts/test_drift.py": 2,
    "hermes-skills/shodan-assessment/scripts/test_recall.py": 5,
    "hermes-skills/shodan-assessment/scripts/test_scope_abakus.py": 8,
    "linkedin_verifier.py": 1,
    "marketing/campaign/messages.py": 1,
    "roles.py": 1,
    "tests/test_decommission.py": 6,
    "tests/test_domain_transition.py": 14,
    "tests/test_domainmove.py": 2,
    "tests/test_fleet.py": 1,
    "tests/test_fleet_cli.py": 3,
    "tests/test_jhw_vhost_authority.py": 1,
    "tests/test_momtasks.py": 1,
    "tests/test_proteus.py": 1,
    "tests/test_seedparse.py": 2,
    "webapp/backend/app/main.py": 1,
}


def _name(f):
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def _routes(tree):
    for f in ast.walk(tree):
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                isinstance(d, ast.Call) and _name(d.func) in ("get", "post", "put", "patch", "delete") and d.args for d in f.decorator_list):
            yield f


def paths(tree):
    """py/path-injection: a text from the address goes straight into a file name."""
    for f in _routes(tree):
        given = {a.arg for a in f.args.args if getattr(a.annotation, "id", "") == "str"}
        for c in ast.walk(f):
            if isinstance(c, ast.Call) and (_name(c.func) in ("open", "rmtree") or ast.unparse(c.func) == "os.path.join"):
                if given & {n.id for a in c.args for n in ast.walk(a) if isinstance(n, ast.Name)}:
                    yield c.lineno, "a name from the address in a path"


def hosts(tree):
    """py/incomplete-url-substring-sanitization: "host.net" in something."""
    for c in ast.walk(tree):
        if isinstance(c, ast.Compare) and isinstance(c.ops[0], (ast.In, ast.NotIn)) and isinstance(c.left, ast.Constant):
            if isinstance(c.left.value, str) and HOST.fullmatch(c.left.value):
                yield c.lineno, '"%s" in ...' % c.left.value


def slow(tree):
    """py/polynomial-redos: no fixed start, and the repeated part at the end can eat the start again. (".*$" always fits at once.)"""
    for c in ast.walk(tree):
        if not (isinstance(c, ast.Call) and ast.unparse(c.func) in ("re.match", "re.search", "re.sub", "re.compile", "re.findall")):
            continue
        p = c.args[0].value if c.args and isinstance(c.args[0], ast.Constant) else None
        m = re.match(r"(?![\^]|\\[Ab])(.+?)(\[[^\]]+\]|\\[wSD])[+*]\$\Z", p) if isinstance(p, str) else None
        if m:
            start = re.sub(r"\\(.)", r"\1", m.group(1)).replace("?", "")
            if re.fullmatch("(?:%s)+" % m.group(2), start):
                yield c.lineno, "slow pattern " + p


def read(text):
    tree = ast.parse(text)
    return sorted([*paths(tree), *hosts(tree), *slow(tree)])


def test_the_reader_finds_what_codeql_found_on_pull_request_48():
    bad = '''
@r.get("/{i}/report")
def report(i: str, user=1):
    p = os.path.join(home(), i, "report.html")
@r.post("/add")
def add(q):
    m = re.match(r"https?://[^\\\\s]+$", q.what)
assert "stat.ripe.net" in url
'''.replace("\\\\", "\\")
    assert [n for n, _ in read(bad)] == [4, 7, 8]
    good = '''
@r.get("/{i}/report")
def report(i: str, user=1):
    p = place(i)
    q = os.path.join(p, "report.html")
m = re.match(r"^https?://[^\\\\s]+$", x)
n = re.sub(r"\\\\.\\\\w+$", "", x)
assert url.startswith("https://stat.ripe.net/") and {"herkos.net"} <= names
'''.replace("\\\\", "\\")
    assert read(good) == []


def test_no_file_of_ours_has_more_of_them_than_before():
    files = subprocess.run(["git", "ls-files", "-z", "--", "*.py"], cwd=ROOT, capture_output=True).stdout.decode("utf-8").split("\0")
    files = [f for f in files if f and os.path.exists(os.path.join(ROOT, f))]
    assert len(files) > 200, "the reader sees no files"
    bad = []
    for f in files:
        with open(os.path.join(ROOT, f), encoding="utf-8-sig") as fh:
            got = read(fh.read())
        if len(got) > KNOWN.get(f, 0):
            bad += ["%s:%d  %s" % (f, n, why) for n, why in got]
    assert not bad, "CodeQL may stop the release for one of these (%d files looked at):\n  " % len(files) + "\n  ".join(bad)


def test_a_long_text_from_outside_costs_no_time_and_a_link_is_still_a_link():
    import sys
    import time
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import redalerts as A
    assert A._link("https://a.example/x?y=1") and A._link("http://a.example")
    assert not any(A._link(x) for x in ("", "ftp://a.example", "https://a b", "https://a.example/\n", 'https://a"b', "see https://a.example"))
    t = time.perf_counter()
    assert A._link("http://" * 200000 + " ") is False
    assert time.perf_counter() - t < 5


def test_only_a_name_from_our_own_list_opens_a_folder(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import inside as I
    monkeypatch.setattr(I, "_home", lambda: str(tmp_path / "inside"))
    (tmp_path / "inside" / ("a" * 16)).mkdir(parents=True)
    (tmp_path / "inside" / "other").mkdir()
    assert I._place("a" * 16) == str(tmp_path / "inside" / ("a" * 16))
    assert [I._place(x) for x in ("b" * 16, "..", "other", "", "../inside/" + "a" * 16, "A" * 16)] == [None] * 6
